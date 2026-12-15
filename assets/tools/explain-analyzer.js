/* 미니데이터 — PostgreSQL 실행계획 병목 분석기 (/tools/explain-analyzer/)
 * EXPLAIN / EXPLAIN ANALYZE 텍스트를 파싱해 Seq Scan, 추정 오차, 필터 낭비,
 * work_mem 부족, 반복 조인 같은 병목 노드를 짚는다.
 * 서버 없이 브라우저에서만 동작한다. 테스트용으로 window.MiniDataExplain.analyze(text) 노출.
 */
(function () {
  "use strict";

  var NODE_TYPES = [
    "Parallel Seq Scan", "Seq Scan", "Index Only Scan", "Index Backward Scan", "Index Scan",
    "Bitmap Heap Scan", "Bitmap Index Scan", "Tid Scan", "Tid Range Scan",
    "Nested Loop Left Join", "Nested Loop", "Merge Join", "Hash Join", "Hash",
    "Incremental Sort", "Sort", "GroupAggregate", "HashAggregate", "Finalize Aggregate", "Partial Aggregate", "Aggregate",
    "Gather Merge", "Gather", "Merge Append", "Append", "Materialize", "Memoize",
    "CTE Scan", "Subquery Scan", "Function Scan", "Values Scan", "WorkTable Scan", "Result",
    "WindowAgg", "Recursive Union", "LockRows", "Unique", "SetOp", "Foreign Scan", "Sample Scan"
  ];

  function num(s) { return parseFloat(s); }
  function low(s) { return (s || "").toLowerCase(); }
  function norm(s) { return (s || "").replace(/\s+/g, " ").trim(); }
  function esc(s) {
    return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }
  function fmtMs(ms) {
    if (ms == null || isNaN(ms)) return "—";
    if (ms >= 1000) return (ms / 1000).toFixed(2) + " s";
    if (ms >= 10) return ms.toFixed(1) + " ms";
    return ms.toFixed(3) + " ms";
  }
  function fmtInt(n) {
    if (n == null || isNaN(n)) return "—";
    return String(Math.round(n)).replace(/\B(?=(\d{3})+(?!\d))/g, ",");
  }

  function nodeTypeOf(label) {
    var s = norm(label);
    for (var i = 0; i < NODE_TYPES.length; i++) {
      if (low(s).indexOf(low(NODE_TYPES[i])) === 0) return NODE_TYPES[i];
    }
    return s.split(" ").slice(0, 2).join(" ");
  }

  /* ── 파싱 ────────────────────────────────────────────────────── */

  function parsePlan(text) {
    var lines = String(text || "").replace(/\r/g, "").split("\n");
    var root = { children: [], details: {}, indent: -1, depth: 0, id: "root" };
    var stack = [{ node: root, indent: -1 }];
    var meta = { planning: null, execution: null, analyze: false };
    var last = null;
    var seq = 0;

    for (var li = 0; li < lines.length; li++) {
      var raw = lines[li];
      if (!norm(raw)) continue;

      var pm = /^\s*Planning Time:\s*([\d.]+)\s*ms/i.exec(raw);
      if (pm) { meta.planning = num(pm[1]); continue; }
      var em = /^\s*Execution Time:\s*([\d.]+)\s*ms/i.exec(raw);
      if (em) { meta.execution = num(em[1]); meta.analyze = true; continue; }
      var tm = /^\s*Trigger\s+([^:]+):\s*time=([\d.]+)\s*ms/i.exec(raw);
      if (tm) { meta.trigger = { name: norm(tm[1]), ms: num(tm[2]) }; continue; }

      var m = /^(\s*)(->\s+)?(.+?)\s+\(cost=([\d.]+)\.\.([\d.]+)\s+rows=(\d+)\s+width=(\d+)\)(.*)$/.exec(raw);
      if (m) {
        var indent = m[1].length + (m[2] ? 0 : 0);
        var label = norm(m[3]);
        var rest = m[8] || "";
        var am = /\(actual time=([\d.]+)\.\.([\d.]+)\s+rows=([\d.]+)\s+loops=([\d.]+)\)/.exec(rest);
        var node = {
          id: "n" + (++seq),
          type: nodeTypeOf(label),
          label: label,
          costStart: num(m[4]),
          costTotal: num(m[5]),
          planRows: num(m[6]),
          width: num(m[7]),
          actualStart: am ? num(am[1]) : null,
          actualTotal: am ? num(am[2]) : null,
          actualRows: am ? num(am[3]) : null,
          loops: am ? num(am[4]) : 1,
          details: {},
          children: [],
          parallel: /parallel/i.test(label) || /Workers Launched/i.test(rest)
        };
        if (am) meta.analyze = true;
        while (stack.length > 1 && stack[stack.length - 1].indent >= indent) stack.pop();
        var parent = stack[stack.length - 1].node;
        node.parent = parent;
        parent.children.push(node);
        node.depth = parent.depth ? parent.depth + 1 : (parent === root ? 1 : parent.depth + 1);
        stack.push({ node: node, indent: indent });
        last = node;
        continue;
      }

      var dm = /^\s*([A-Za-z][A-Za-z0-9 ]*?):\s*(.*)$/.exec(raw);
      if (dm && last) {
        var key = norm(dm[1]);
        var val = norm(dm[2]);
        if (last.details[key] && key !== "Buffers") last.details[key] += " " + val;
        else last.details[key] = val;
      }
    }

    return { root: root, meta: meta };
  }

  function walk(node, fn) {
    fn(node);
    for (var i = 0; i < node.children.length; i++) walk(node.children[i], fn);
  }

  function bufferSum(detail) {
    if (!detail) return { hit: 0, read: 0 };
    var hit = 0, read = 0, m;
    var hre = /hit=(\d+)/g, rre = /read=(\d+)/g;
    while ((m = hre.exec(detail))) hit += parseInt(m[1], 10);
    while ((m = rre.exec(detail))) read += parseInt(m[1], 10);
    return { hit: hit, read: read };
  }

  function analysis(res) {
    var root = res.root, meta = res.meta;
    var nodes = [];
    walk(root, function (n) { if (n !== root) nodes.push(n); });

    var totalMs = meta.execution;
    if (totalMs == null) {
      var top = nodes.length === 1 ? nodes[0] : nodes.reduce(function (a, b) {
        return (b.costTotal > a.costTotal ? b : a);
      }, nodes[0]);
      totalMs = top ? top.costTotal : 0;
    }

    nodes.forEach(function (n) {
      var childMs = 0;
      n.children.forEach(function (c) {
        if (c.actualTotal != null) childMs += c.actualTotal * (c.loops || 1);
      });
      n.nodeMs = n.actualTotal != null ? n.actualTotal * (n.loops || 1) : null;
      n.selfMs = n.nodeMs != null ? Math.max(0, n.nodeMs - childMs) : null;
      n.share = n.selfMs != null && totalMs > 0 ? n.selfMs / totalMs : (totalMs > 0 ? (n.costTotal - (n.costStart || 0)) / totalMs : 0);
      n.rowFactor = n.planRows > 0 && n.actualRows > 0
        ? Math.max(n.actualRows / n.planRows, n.planRows / n.actualRows)
        : 0;
      var buf = bufferSum(n.details["Buffers"]);
      n.hit = buf.hit;
      n.read = buf.read;
      n.removed = parseInt(String(n.details["Rows Removed by Filter"] || "0").replace(/[^\d]/g, ""), 10) || 0;
      n.removedJoin = parseInt(String(n.details["Rows Removed by Join Filter"] || "0").replace(/[^\d]/g, ""), 10) || 0;
      n.issues = [];
    });

    var issues = [];
    function add(n, level, code, title, why, fix) {
      var it = { node: n, level: level, code: code, title: title, why: why, fix: fix };
      n.issues.push(it);
      issues.push(it);
    }

    nodes.forEach(function (n) {
      var rowsScanned = (n.actualRows != null ? n.actualRows * (n.loops || 1) : n.planRows || 0) + n.removed;
      var isSeq = n.type === "Seq Scan" || n.type === "Parallel Seq Scan";
      if (isSeq && rowsScanned >= 1000) {
        var lvl = rowsScanned >= 50000 || n.share >= 0.3 ? "critical" : "warn";
        add(n, lvl, "SEQ", "Seq Scan " + fmtInt(rowsScanned) + "행 전체 스캔",
          "테이블을 처음부터 끝까지 읽었습니다. Filter 는 인덱스로 좁히지 못했습니다.",
          n.details["Filter"] ? "Filter 의 열(" + n.details["Filter"] + ")을 복합 인덱스 앞자리 후보로 검토하세요. 조건이 좁으면 부분 인덱스가 더 쌉니다." : "WHERE 조건의 열을 인덱스로 검토하세요.");
      }
      if (n.rowFactor >= 10 && (n.actualRows * (n.loops || 1) >= 500 || n.share >= 0.05)) {
        var lvl2 = n.rowFactor >= 100 ? "critical" : "warn";
        add(n, lvl2, "EST", "행 수 추정 오차 ×" + n.rowFactor.toFixed(n.rowFactor >= 100 ? 0 : 1),
          "계획은 " + fmtInt(n.planRows) + "행으로 봤는데 실제 " + fmtInt(n.actualRows) + "행(회차당)이 나왔습니다. 조인 방식·스캔 방식 선택이 틀어지는 원인입니다.",
          "ANALYZE 후에도 남으면 통계 목표를 올리고(ALTER TABLE … SET STATISTICS 200), 서로 상관된 열에는 CREATE STATISTICS (dependencies) 를 만드세요.");
      }
      var passRate = ((n.actualRows || 0) + n.removed) > 0 ? (n.actualRows || 0) / ((n.actualRows || 0) + n.removed) : 1;
      if (n.removed >= 1000 && (passRate <= 0.3 || n.removed >= (n.actualRows || 0) * 5)) {
        add(n, passRate <= 0.05 ? "critical" : "warn", "FILTER", "Filter 에서 " + fmtInt(n.removed) + "행 버림",
          "읽은 행 대부분이 조건에 걸리지 않아 I/O 만 쓰고 버렸습니다(통과율 " + Math.round(passRate * 100) + "%).",
          "Filter 열을 인덱스에 넣거나, 조건을 인덱스 술어로 옮기세요. 여러 열이 함께 걸리면 복합 인덱스 순서가 중요합니다.");
      }
      var sm = n.details["Sort Method"] || "";
      if (/external|disk/i.test(sm)) {
        add(n, "warn", "SORTMEM", "정렬이 디스크로 넘어감 (" + sm + ")",
          "work_mem 을 넘겨 임시 파일을 썼습니다. 정렬 대상이 메모리에 다 담기지 않았습니다.",
          "세션 work_mem 을 올리거나, 정렬을 인덱스 순서로 대체하세요(ORDER BY 열을 인덱스 뒤쪽에).");
      }
      var allDet = Object.keys(n.details).map(function (k) { return k + ": " + n.details[k]; }).join(" | ");
      var bm = /Batches:\s*(\d+)/.exec(allDet);
      var batches = bm ? parseInt(bm[1], 10) : 0;
      if (batches > 1) {
        add(n, "warn", "HASHMEM", "Hash 가 " + batches + "배치로 쪼개짐",
          "Hash 테이블이 work_mem 을 넘어 배치 단위로 다시 읽었습니다. 배치가 늘면 반복 I/O 가 생깁니다.",
          "work_mem 을 올리거나, 조인 순서·조인 열을 바꿔 안쪽 Hash 크기를 줄이세요.");
      }
      var hf = parseInt(String(n.details["Heap Fetches"] || "0").replace(/[^\d]/g, ""), 10) || 0;
      if (hf >= 1000 && /index only scan/i.test(n.type)) {
        add(n, "warn", "VACUUM", "Index Only Scan 인데 힙 조회 " + fmtInt(hf) + "회",
          "Visibility Map 이 오래돼 인덱스만으로 끝나지 못했습니다.",
          "VACUUM (또는 autovacuum) 을 돌려 Visibility Map 을 갱신하세요.");
      }
      if ((n.loops || 1) >= 100 && n.nodeMs != null && totalMs > 0 && n.nodeMs / totalMs >= 0.15) {
        add(n, "warn", "LOOP", fmtInt(n.loops) + "회 반복 실행 (총 " + fmtMs(n.nodeMs) + ")",
          "Nested Loop 안쪽에서 같은 노드를 반복 실행했습니다. 회차당 시간이 작아도 곱해지면 커집니다.",
          "안쪽 조인 열에 인덱스가 있는지 확인하세요. 반복이 많고 바깥 집합이 크면 Hash Join 이 유리합니다.");
      }
      if (n.removedJoin >= 1000 && n.removedJoin >= Math.max(1000, (n.actualRows || 0) * 0.2)) {
        add(n, n.removedJoin >= (n.actualRows || 0) ? "warn" : "info", "JOINFILTER", "조인 필터에서 " + fmtInt(n.removedJoin) + "행 버림",
          "조인 조건이 인덱스 접근 조건으로 쓰이지 못하고 조인 후 필터로 남았습니다.",
          "조인 열 타입이 같은지(암묵적 형변환), 인덱스가 있는지 확인하세요.");
      }
      if (n.read >= 5000 && n.read / Math.max(1, n.read + n.hit) >= 0.3) {
        add(n, "info", "CACHE", "디스크 읽기 " + fmtInt(n.read) + "블록",
          "버퍼 캐시 미스가 많습니다(적중 " + fmtInt(n.hit) + " / 읽기 " + fmtInt(n.read) + ").",
          "첫 실행·콜드 캐시일 수 있습니다. 반복 실행에서도 같으면 공유 버퍼·인덱스 크기를 함께 보세요.");
      }
      var wp = parseInt(String(n.details["Workers Planned"] || "0").replace(/[^\d]/g, ""), 10) || 0;
      var wl = parseInt(String(n.details["Workers Launched"] || "0").replace(/[^\d]/g, ""), 10) || 0;
      if (wp > 0 && wl < wp) {
        add(n, "info", "WORKER", "병렬 워커 " + wl + "/" + wp + "만 기동",
          "계획한 병렬도보다 적게 떠서 예상보다 느려질 수 있습니다.",
          "max_parallel_workers·동시 실행 부하를 확인하세요.");
      }
      var bufs = n.details["Buffers"] || "";
      if (/temp read=/i.test(bufs)) {
        add(n, "warn", "TEMPFILE", "임시 파일 사용 (" + bufs + ")",
          "정렬·해시가 메모리에 담기지 않아 임시 파일을 썼습니다.",
          "work_mem 또는 정렬 제거(인덱스)를 검토하세요.");
      }
    });

    if (meta.planning != null && meta.execution != null && meta.execution > 0 && meta.planning / meta.execution >= 0.25) {
      issues.push({
        node: null, level: "info", code: "PLAN", title: "계획 시간이 실행 시간의 " + Math.round((meta.planning / meta.execution) * 100) + "%",
        why: "Planning " + fmtMs(meta.planning) + " / Execution " + fmtMs(meta.execution) + " — 파싱·플랜 작성 비용이 큽니다.",
        fix: "짧은 쿼리를 초당 여러 번 실행한다면 prepared statement(서버 측 플랜 캐시)나 파라미터화를 검토하세요."
      });
    }

    var order = { critical: 0, warn: 1, info: 2 };
    issues.sort(function (a, b) { return (order[a.level] - order[b.level]) || ((b.node ? b.node.share : 0) - (a.node ? a.node.share : 0)); });

    var withTime = nodes.filter(function (n) { return n.selfMs != null && n.selfMs > 0; });
    withTime.sort(function (a, b) { return b.selfMs - a.selfMs; });
    var top = withTime[0] || nodes[0] || null;
    var worstEst = null;
    nodes.forEach(function (n) { if (n.rowFactor > 1.9 && (!worstEst || n.rowFactor > worstEst.rowFactor)) worstEst = n; });
    var seqCount = nodes.filter(function (n) { return /Seq Scan/.test(n.type); }).length;
    var totalRows = nodes.reduce(function (a, n) { return a + (n.actualRows != null ? n.actualRows * (n.loops || 1) : 0); }, 0);

    return {
      nodes: nodes,
      issues: issues,
      totalMs: totalMs,
      meta: meta,
      top: top,
      worstEst: worstEst,
      seqCount: seqCount,
      totalRows: totalRows
    };
  }

  function analyze(text) {
    var parsed = parsePlan(text);
    var nodes = [];
    walk(parsed.root, function (n) { if (n !== parsed.root) nodes.push(n); });
    if (!nodes.length) {
      return { ok: false, message: "계획 노드를 찾지 못했습니다. psql 에서 EXPLAIN (ANALYZE, BUFFERS) 실행 결과를 그대로 붙여넣어 주세요." };
    }
    var a = analysis(parsed);
    a.ok = true;
    a.root = parsed.root;
    return a;
  }

  /* ── 화면 ────────────────────────────────────────────────────── */

  function $(id) { return document.getElementById(id); }
  function sevClass(level) { return level === "critical" ? "sev-critical" : level === "warn" ? "sev-warn" : level === "info" ? "sev-info" : "sev-ok"; }
  function sevText(level) { return level === "critical" ? "치명" : level === "warn" ? "주의" : level === "info" ? "참고" : "양호"; }

  function nodeRow(n, res) {
    var worst = "info";
    n.issues.forEach(function (i) {
      if (i.level === "critical") worst = "critical";
      else if (i.level === "warn" && worst !== "critical") worst = "warn";
    });
    var sharePct = Math.max(0, Math.min(100, Math.round((n.share || 0) * 100)));
    var title = n.type + (n.label.replace(n.type, "").trim() ? " " + n.label.replace(n.type, "").trim() : "");
    var html = '<div class="ex-node lvl' + Math.min(n.depth, 4) + " " + (n.issues.length ? "has-" + worst : "") + '">';
    html += '<div class="ex-line">';
    html += '<span class="ex-name">' + esc(title) + "</span>";
    if (n.actualTotal != null) {
      html += '<span class="ex-ms">' + fmtMs(n.selfMs) + (n.loops > 1 ? " ×" + fmtInt(n.loops) : "") + "</span>";
      html += '<span class="ex-share"><i style="width:' + sharePct + '%"></i></span>';
    } else {
      html += '<span class="ex-ms muted">cost ' + (n.costStart === 0 ? "" : n.costStart.toFixed(2) + "..") + n.costTotal.toFixed(2) + "</span>";
    }
    html += "</div>";
    html += '<div class="ex-meta">';
    html += "<span>rows 계획 " + fmtInt(n.planRows) + (n.actualRows != null ? " → 실제 " + fmtInt(n.actualRows) : "") + "</span>";
    if (n.rowFactor >= 2) html += '<span class="ex-bad">오차 ×' + n.rowFactor.toFixed(n.rowFactor >= 100 ? 0 : 1) + "</span>";
    if (n.removed) html += "<span>버림 " + fmtInt(n.removed) + "</span>";
    html += "</div>";
    if (n.issues.length) {
      html += '<div class="ex-flags">';
      n.issues.forEach(function (i) {
        html += '<span class="sev ' + sevClass(i.level) + '">' + esc(i.title) + "</span>";
      });
      html += "</div>";
    }
    var det = [];
    ["Filter", "Index Cond", "Recheck Cond", "Hash Cond", "Merge Cond", "Join Filter", "Sort Key", "Sort Method", "Batches", "Heap Fetches", "Buffers"].forEach(function (k) {
      if (n.details[k]) det.push('<span class="ex-d"><b>' + esc(k) + "</b> " + esc(n.details[k]) + "</span>");
    });
    if (det.length) html += '<div class="ex-details">' + det.join("") + "</div>";
    html += "</div>";
    return html;
  }

  function render(res) {
    var out = $("ex-out");
    if (!res) {
      out.innerHTML = '<div class="res-empty">EXPLAIN (ANALYZE, BUFFERS) 결과를 붙여넣으면<br>병목 노드를 시간·추정 오차·스캔 방식으로 짚어 줍니다.</div>';
      return;
    }
    if (!res.ok) {
      out.innerHTML = '<div class="res-empty">' + esc(res.message) + "</div>";
      return;
    }
    var html = '<div class="stats">';
    html += '<div class="stat hero"><span>총 실행 시간</span><b>' + fmtMs(res.totalMs) + "</b><small>" + (res.meta.analyze ? "Execution Time" : "cost 기준 추정 — ANALYZE 옵션 없음") + "</small></div>";
    html += '<div class="stat"><span>가장 무거운 노드</span><b style="font-size:15px">' + esc(res.top ? res.top.type : "—") + "</b><small>" + (res.top ? Math.round((res.top.share || 0) * 100) + "% · " + fmtMs(res.top.selfMs) : "") + "</small></div>";
    html += '<div class="stat"><span>최대 추정 오차</span><b>' + (res.worstEst ? "×" + res.worstEst.rowFactor.toFixed(res.worstEst.rowFactor >= 100 ? 0 : 1) : "없음") + "</b><small>" + (res.worstEst ? esc(res.worstEst.type) : "1.9배 이내") + "</small></div>";
    html += '<div class="stat"><span>Seq Scan</span><b>' + res.seqCount + "</b><small>노드 " + res.nodes.length + "개</small></div>";
    html += "</div>";

    if (res.issues.length) {
      html += '<div class="out-head" style="margin-top:16px"><strong>먼저 볼 것</strong><span class="hint">' + res.issues.length + "건</span></div><div class=\"diags\">";
      res.issues.slice(0, 8).forEach(function (i) {
        html += '<div class="diag c-' + i.level + '"><div class="diag-top"><span class="sev ' + sevClass(i.level) + '">' + sevText(i.level) + "</span><h3>" + esc(i.title) + "</h3>";
        if (i.node) html += '<span class="diag-rule">' + esc(i.node.type) + "</span>";
        html += "</div><p>" + esc(i.why) + "</p>";
        html += '<div class="fix"><span>할 일</span><div>' + esc(i.fix) + "</div></div></div>";
      });
      html += "</div>";
    } else {
      html += '<div class="note" style="margin-top:16px">눈에 띄는 병목을 찾지 못했습니다. 노드별 시간과 추정 오차를 아래 트리에서 확인하세요.</div>';
    }

    html += '<div class="out-head" style="margin-top:18px"><strong>계획 트리</strong><span class="hint">시간 막대는 self time 비중</span></div>';
    html += '<div class="ex-tree">';
    walkTree(res.root, "", function (n) {
      if (n === res.root) return;
      html += nodeRow(n, res);
    });
    html += "</div>";

    var notes = [];
    if (!res.meta.analyze) notes.push("ANALYZE 옵션이 없어 실제 시간·행 수가 없습니다. EXPLAIN (ANALYZE, BUFFERS) 로 다시 실행하면 추정 오차까지 짚어 줍니다.");
    if (res.meta.planning != null) notes.push("Planning Time " + fmtMs(res.meta.planning) + " · Execution Time " + fmtMs(res.meta.execution));
    if (notes.length) {
      html += '<div class="note" style="margin-top:14px">' + notes.map(esc).join("<br>") + "</div>";
    }

    out.innerHTML = html;
  }

  function walkTree(node, prefix, fn) {
    fn(node);
    for (var i = 0; i < node.children.length; i++) walkTree(node.children[i], prefix, fn);
  }

  var SAMPLE = [
    "Sort  (cost=1842.61..1842.86 rows=100 width=64) (actual time=41.882..41.931 rows=100 loops=1)",
    "  Sort Key: o.created_at DESC",
    "  Sort Method: top-N heapsort  Memory: 41kB",
    "  Buffers: shared hit=742 read=318",
    "  ->  Nested Loop  (cost=1.14..1839.06 rows=100 width=64) (actual time=0.121..41.317 rows=100 loops=1)",
    "        ->  Seq Scan on customers c  (cost=0.00..1025.00 rows=12 width=36) (actual time=0.038..19.847 rows=8421 loops=1)",
    "              Filter: ((signup_at > '2026-11-01'::date) AND (grade = 'A'::text))",
    "              Rows Removed by Filter: 91579",
    "              Buffers: shared hit=96 read=512",
    "        ->  Index Scan using orders_customer_id_idx on orders o  (cost=0.43..67.72 rows=8 width=44) (actual time=0.0019..0.0023 rows=0 loops=8421)",
    "              Index Cond: (customer_id = c.id)",
    "              Filter: ((status = 'PAID'::text) AND (created_at >= '2026-11-01'::date))",
    "              Rows Removed by Filter: 11",
    "              Buffers: shared hit=646",
    "Planning Time: 0.412 ms",
    "Execution Time: 42.204 ms"
  ].join("\n");

  function init() {
    var input = $("ec-in");
    if (!input) return;
    var run = function () { render(analyze(input.value)); };
    var btn = $("ec-run");
    if (btn) btn.addEventListener("click", run);
    var sample = $("ec-sample");
    if (sample) sample.addEventListener("click", function () { input.value = SAMPLE; run(); });
    var clear = $("ec-clear");
    if (clear) clear.addEventListener("click", function () { input.value = ""; render(null); });
    input.addEventListener("keydown", function (e) {
      if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) { e.preventDefault(); run(); }
    });
    render(null);
  }

  if (typeof window !== "undefined") {
    window.MiniDataExplain = { analyze: analyze, parse: parsePlan, SAMPLE: SAMPLE };
  }
  if (typeof document !== "undefined") {
    if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init);
    else init();
  }
})();
