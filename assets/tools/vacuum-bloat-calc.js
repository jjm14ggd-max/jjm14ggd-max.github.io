/* 미니데이터 — PostgreSQL Autovacuum 임계값 · Bloat 계산기 (/tools/vacuum-bloat-calc/)
 * reltuples·sizes·churn 으로 autovacuum 발동 지점, 파일 bloat 추정, XID 시계를 한 화면에서 계산한다.
 * 모든 값은 브라우저에서만 계산한다(서버 전송 없음). 테스트용으로 window.MiniDataVacuum.calc(inputs) 노출.
 * 근거: PostgreSQL 16 문서 25.1.2(공간 회수)·25.1.5(XID 랩어라운드)·25.1.6(autovacuum), pgstattuple 문서.
 */
(function () {
  "use strict";

  var PAGE = 8192;
  var HEADER = 24;      /* HeapTupleHeaderData 23B — 정렬 포함 24B 로 본다 */
  var ITEM = 4;         /* ItemIdData */
  var ALIGN = 8;
  var XID_MAX = 2147483648;
  var XID_WARN_REMAIN = 40000000;  /* 남은 XID 4천만 미만이면 경고 로그 */
  var XID_BLOCK_REMAIN = 3000000;  /* 남은 XID 300만 미만이면 새 트랜잭션 차단 */

  function num(v, d) {
    if (v === "" || v === null || v === undefined) return d;
    var n = parseFloat(String(v).replace(/,/g, ""));
    return isNaN(n) ? d : n;
  }
  function align(n) { return Math.ceil(n / ALIGN) * ALIGN; }
  function esc(s) {
    return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }
  function fmtInt(n) {
    if (n == null || isNaN(n)) return "—";
    return String(Math.round(n)).replace(/\B(?=(\d{3})+(?!\d))/g, ",");
  }
  function fmtBytes(b) {
    if (b == null || isNaN(b)) return "—";
    if (b < 1024) return Math.round(b) + " B";
    if (b < 1024 * 1024) return (b / 1024).toFixed(1) + " KB";
    if (b < 1024 * 1024 * 1024) return (b / 1024 / 1024).toFixed(1) + " MB";
    return (b / 1024 / 1024 / 1024).toFixed(2) + " GB";
  }
  function pct(n) {
    if (n == null || isNaN(n) || !isFinite(n)) return "—";
    return (n >= 10 ? Math.round(n) : n.toFixed(1)) + "%";
  }
  /* 남은 양을 하루 소비량으로 나눠 "3.2일" / "7시간" 처럼 */
  function fmtSpan(days) {
    if (days == null || isNaN(days) || !isFinite(days)) return "계산 불가";
    if (days < 0) return "이미 지남";
    if (days >= 365) return (days / 365).toFixed(1) + "년";
    if (days >= 10) return Math.round(days) + "일";
    if (days >= 1) return days.toFixed(1) + "일";
    var h = days * 24;
    if (h >= 1) return h.toFixed(1) + "시간";
    return Math.max(1, Math.round(h * 60)) + "분";
  }

  /* ── 계산 ──────────────────────────────────────────────────────── */

  function calc(i) {
    i = i || {};
    var g = i.global || {};
    var live = Math.max(0, num(i.liveTuples, 0));
    var tableMB = Math.max(0, num(i.tableMB, 0));
    var sizeBytes = tableMB * 1024 * 1024;
    var rowWidth = Math.max(1, num(i.avgRowWidth, 120));
    var dead = Math.max(0, num(i.deadTuples, 0));
    var churn = Math.max(0, num(i.churnPerDay, 0));
    var tps = Math.max(0, num(i.tps, 0));
    var xidAge = Math.max(0, num(i.xidAge, 0));
    var freezeMax = Math.max(1, num(g.freezeMaxAge, 200000000));

    /* autovacuum 발동 지점 — 테이블 storage parameter 가 있으면 그 값이 이긴다 */
    var useTable = !!i.useTableOptions;
    var vacTh = useTable ? num(i.vacThreshold, num(g.vacThreshold, 50)) : num(g.vacThreshold, 50);
    var vacScale = useTable ? num(i.vacScale, num(g.vacScale, 0.2)) : num(g.vacScale, 0.2);
    var anaTh = useTable ? num(i.anaThreshold, num(g.anaThreshold, 50)) : num(g.anaThreshold, 50);
    var anaScale = useTable ? num(i.anaScale, num(g.anaScale, 0.1)) : num(g.anaScale, 0.1);
    var insTh = num(g.insThreshold, 1000);
    var insScale = num(g.insScale, 0.2);

    var vacTrigger = vacTh + vacScale * live;
    var anaTrigger = anaTh + anaScale * live;
    var insTrigger = insTh + insScale * live;

    var vacPct = vacTrigger > 0 ? (dead / vacTrigger) * 100 : 0;
    var toTrigger = vacTrigger - dead;
    var daysToTrigger = churn > 0 ? toTrigger / churn : null;

    /* bloat 추정 — 행 폭으로 "정상이면 이만큼" 을 만들고 실제 파일과 비교 */
    var rowBytes = align(HEADER + rowWidth) + ITEM;
    var expectedBytes = live * rowBytes;
    /* 행이 적거나 파일이 작으면 페이지 최소 단위(8KB)·확장 단위 때문에 늘 부풀어 보인다. 그 구간은 계산하지 않는다. */
    var enoughForBloat = expectedBytes >= 1024 * 1024 && sizeBytes >= 4 * 1024 * 1024;
    var bloatBytes = sizeBytes > 0 && enoughForBloat ? Math.max(0, sizeBytes - expectedBytes) : null;
    var bloatPct = sizeBytes > 0 && bloatBytes != null ? (bloatBytes / sizeBytes) * 100 : null;
    var perRow = live > 0 && sizeBytes > 0 ? sizeBytes / live : null;
    var deadShareBytes = live + dead > 0 && sizeBytes > 0 ? (sizeBytes * dead) / (live + dead) : 0;

    /* XID 시계 — 테이블 크기와 무관하게 흐른다 */
    var pctFreeze = (xidAge / freezeMax) * 100;
    var toForce = freezeMax - xidAge;
    var toWarn = XID_MAX - XID_WARN_REMAIN - xidAge;
    var toBlock = XID_MAX - XID_BLOCK_REMAIN - xidAge;
    var xidPerDay = tps > 0 ? tps * 86400 : 0;

    /* 진단 */
    var diags = [];
    function add(level, title, why, fix) {
      diags.push({ level: level, title: title, why: why, fix: fix });
    }

    if (toBlock <= 0) {
      add("critical", "XID 랩어라운드 차단 구간입니다",
        "남은 XID 가 " + fmtInt(Math.max(0, toBlock)) + "개입니다. 이 상태에서는 새 트랜잭션이 거부됩니다.",
        "즉시 horizon 을 잡는 세션을 찾아 종료하고 VACUUM (FREEZE) 을 완료하세요. 서비스 쓰기를 멈추는 판단이 필요한 단계입니다.");
    } else if (toWarn <= 0) {
      add("critical", "XID 경고 구간(남은 4천만 미만)",
        "age " + fmtInt(xidAge) + " — 경고 임계값을 지났습니다. anti-wraparound vacuum 이 따라오지 못하고 있습니다.",
        "pg_stat_activity 의 idle in transaction, pg_prepared_xacts, 복제 슬롯, standby 피드백에서 horizon 을 잡는 대상을 먼저 제거하세요.");
    } else if (pctFreeze >= 100) {
      add("critical", "XID 나이가 강제 vacuum 지점을 넘었습니다 (" + pct(pctFreeze) + ")",
        "age " + fmtInt(xidAge) + " 가 autovacuum_freeze_max_age " + fmtInt(freezeMax) + " 를 넘었습니다. 지금쯤 anti-wraparound vacuum 이 강제로 떠 있어야 하고, 큰 테이블에서는 그 자체가 부하가 됩니다.",
        "pg_stat_progress_vacuum 과 워커 수를 확인하고, horizon 을 잡는 세션(idle in transaction·prepared xact·복제 슬롯)을 먼저 정리하세요.");
    } else if (pctFreeze >= 80) {
      add("warn", "XID 나이가 autovacuum_freeze_max_age 의 " + pct(pctFreeze),
        "age " + fmtInt(xidAge) + " / " + fmtInt(freezeMax) + ". 이 값을 넘기면 autovacuum 이 강제로 anti-wraparound vacuum 을 띄웁니다(부하가 큰 테이블에서는 그 자체가 장애가 됩니다).",
        "강제 발동 전에 horizon 범인을 정리하고, 큰 테이블은 autovacuum_freeze_max_age 를 테이블별로 낮춰 미리 돌리세요.");
    }

    if (vacTrigger > 0 && dead >= vacTrigger * 1.5) {
      add("critical", "dead tuple 이 발동 지점의 " + (dead / vacTrigger).toFixed(1) + "배 — vacuum 이 밀리고 있습니다",
        "n_dead_tup " + fmtInt(dead) + " / 발동 지점 " + fmtInt(vacTrigger) + ". 발동했는데도 안 줄었다면 워커 부족·cost 설정·horizon 중 하나입니다.",
        "pg_stat_progress_vacuum 으로 진행 여부를 보고, autovacuum_max_workers·autovacuum_vacuum_cost_limit 을 확인하세요. 급하면 해당 테이블만 VACUUM (VERBOSE).");
    } else if (vacTrigger > 0 && dead >= vacTrigger) {
      add("warn", "autovacuum 발동 지점을 넘겼습니다",
        "n_dead_tup " + fmtInt(dead) + " ≥ " + fmtInt(vacTrigger) + ". 다음 naptime(" + fmtInt(num(g.naptimeSec, 60)) + "초) 점검에서 워커가 잡아야 정상입니다.",
        "last_autovacuum 이 갱신되는지 확인하세요. 갱신되는데 dead 가 줄지 않으면 2.2의 horizon 문제입니다.");
    } else if (daysToTrigger != null && daysToTrigger < 1) {
      add("info", "하루 안에 다시 발동 지점에 닿습니다",
        "지금 부하(" + fmtInt(churn) + "행/일)면 " + fmtSpan(daysToTrigger) + " 뒤 발동 지점입니다. 갱신이 잦은 테이블은 기본 20% 스케일 팩터가 너무 큽니다.",
        "아래 권장 설정에서 5%·2% 안을 비교해 테이블별 storage parameter 로 낮추세요.");
    }

    if (bloatPct != null && bloatPct >= 40) {
      add("warn", "파일이 정상 크기의 " + (expectedBytes > 0 ? (sizeBytes / expectedBytes).toFixed(1) : "?") + "배로 부풀었습니다",
        "추정 정상 " + fmtBytes(expectedBytes) + " / 실제 " + fmtBytes(sizeBytes) + ". VACUUM 은 이 공간을 재사용할 뿐 파일을 줄이지 않습니다.",
        "한 번 줄이려면 pg_repack(온라인) 또는 VACUUM FULL·CLUSTER(잠금) 중에서 골라야 합니다. 추정은 pgstattuple_approx 로 확정하세요.");
    } else if (bloatPct != null && bloatPct >= 20) {
      add("info", "bloat 추정 " + pct(bloatPct),
        "행 폭·행 수로 본 정상 크기보다 " + fmtBytes(bloatBytes) + " 큽니다. 추정 오차(정렬 패딩·fillfactor·통계 신선도)를 감안해 20~30% 는 흔합니다.",
        "pgstattuple_approx 의 dead_tuple_percent·free_percent 로 확정한 뒤 교체 여부를 정하세요.");
    }

    if (!enoughForBloat && live > 0) {
      add("info", "행이 적어 bloat 추정을 보류했습니다",
        "정상 크기 추정이 " + fmtBytes(expectedBytes) + " 로 1MB 미만입니다. 작은 테이블은 페이지·확장 단위 때문에 늘 몇 배로 보입니다.",
        "bloat 는 행 1만 이상·파일 8MB 이상인 테이블에서 의미가 있습니다. 그 아래는 pgstattuple 로 직접 보세요.");
    }

    if (live + dead > 0 && dead / (live + dead) >= 0.3 && dead >= 1000) {
      add("warn", "살아 있는 행보다 dead 비중이 큽니다 (" + pct((dead / (live + dead)) * 100) + ")",
        "dead tuple 이 " + fmtInt(dead) + "개로, 파일에서 " + fmtBytes(deadShareBytes) + " 정도가 회수 대기 중입니다.",
        "발동 지점·워커·horizon 을 함께 보세요. 갱신이 몰리는 시간대에는 테이블별로 더 자주 돌게 하는 편이 낫습니다.");
    }

    if (xidPerDay > 0 && toWarn > 0) {
      var dWarn = toWarn / xidPerDay;
      if (dWarn < 30) {
        add("warn", "지금 트랜잭션 속도면 " + fmtSpan(dWarn) + " 뒤 XID 경고 구간",
          "초당 " + fmtInt(tps) + " 트랜잭션이면 하루 " + fmtInt(xidPerDay) + " XID 를 씁니다. 남은 여유는 " + fmtInt(toWarn) + "개입니다.",
          "경고까지의 시간이 짧을수록 VACUUM 이 제때 도는지(horizon·워커) 먼저 확인해야 합니다.");
      }
    }

    if (vacScale >= 0.1 && live >= 10000000) {
      add("info", "큰 테이블에 기본 스케일 팩터(20%)를 쓰고 있습니다",
        "행 " + fmtInt(live) + " 기준 발동 지점이 " + fmtInt(vacTrigger) + "개입니다. 그만큼 dead 가 쌓인 뒤에야 돌기 시작합니다.",
        "autovacuum_vacuum_scale_factor 를 0.02~0.05 로 낮추고 threshold 를 함께 올리는 조합이 일반적입니다(아래 표).");
    }

    if (!diags.length) {
      add("ok", "지금 입력값 기준으로는 급한 신호가 없습니다",
        "dead " + fmtInt(dead) + "(발동 지점의 " + pct(vacPct) + "), bloat 추정 " + (bloatPct == null ? "—" : pct(bloatPct)) + ".",
        "그래도 last_autovacuum·age(datfrozenxid) 는 주기적으로 보세요. 이 도구는 입력값을 계산할 뿐 실시간 상태를 읽지 않습니다.");
    }

    var order = { critical: 0, warn: 1, info: 2, ok: 3 };
    diags.sort(function (a, b) { return order[a.level] - order[b.level]; });

    var worst = diags[0] ? diags[0].level : "ok";
    var headline = worst === "critical" ? "지금 조치가 필요합니다"
      : worst === "warn" ? "확인이 필요한 신호가 있습니다"
        : worst === "info" ? "설정을 다듬을 여지가 있습니다"
          : "입력값 기준 양호";

    /* 권장 설정 비교 */
    var table = String(i.tableName || "").trim() || "public.t";
    var presets = [
      { key: "default", label: "기본값 (전역 그대로)", th: 50, scale: 0.2, anaTh: 50, anaScale: 0.1 },
      { key: "busy", label: "갱신 많은 OLTP", th: 1000, scale: 0.05, anaTh: 1000, anaScale: 0.05 },
      { key: "hot", label: "핫 테이블 (분 단위 갱신)", th: 500, scale: 0.02, anaTh: 500, anaScale: 0.02 },
      { key: "bulk", label: "대용량 배치·append", th: 5000, scale: 0.01, anaTh: 2000, anaScale: 0.02 }
    ];
    var presetRows = presets.map(function (p) {
      var trig = p.th + p.scale * live;
      var days = churn > 0 ? trig / churn : null;
      var first = churn > 0 ? (trig - dead) / churn : null;
      var sql = "ALTER TABLE " + table + " SET (\n" +
        "  autovacuum_vacuum_threshold = " + p.th + ",\n" +
        "  autovacuum_vacuum_scale_factor = " + p.scale + ",\n" +
        "  autovacuum_analyze_threshold = " + p.anaTh + ",\n" +
        "  autovacuum_analyze_scale_factor = " + p.anaScale + ");";
      return {
        key: p.key, label: p.label, th: p.th, scale: p.scale,
        triggerAt: trig, everyDays: days, daysToNext: first, sql: sql
      };
    });

    return {
      ok: true,
      inputs: {
        live: live, sizeBytes: sizeBytes, rowWidth: rowWidth, dead: dead,
        churn: churn, tps: tps, xidAge: xidAge, freezeMax: freezeMax,
        vacTh: vacTh, vacScale: vacScale, anaTh: anaTh, anaScale: anaScale
      },
      vac: { triggerAt: vacTrigger, pct: vacPct, toTrigger: toTrigger, daysToTrigger: daysToTrigger, dead: dead },
      analyze: { triggerAt: anaTrigger },
      insertTrigger: { triggerAt: insTrigger },
      bloat: {
        rowBytes: rowBytes, expectedBytes: expectedBytes, bloatBytes: bloatBytes,
        bloatPct: bloatPct, perRow: perRow, deadShareBytes: deadShareBytes,
        ratio: expectedBytes > 0 && sizeBytes > 0 ? sizeBytes / expectedBytes : null
      },
      xid: {
        age: xidAge, freezeMax: freezeMax, pctFreeze: pctFreeze,
        toForce: toForce, daysToForce: xidPerDay > 0 ? toForce / xidPerDay : null,
        toWarn: toWarn, daysToWarn: xidPerDay > 0 ? toWarn / xidPerDay : null,
        toBlock: toBlock, daysToBlock: xidPerDay > 0 ? toBlock / xidPerDay : null
      },
      diags: diags,
      worst: worst,
      headline: headline,
      presets: presetRows
    };
  }

  /* ── 화면 ──────────────────────────────────────────────────────── */

  function $(id) { return document.getElementById(id); }
  function val(id, d) { var el = $(id); return el ? el.value : d; }
  function checked(id) { var el = $(id); return el ? !!el.checked : false; }

  function sevText(l) {
    return l === "critical" ? "치명" : l === "warn" ? "주의" : l === "info" ? "참고" : "양호";
  }

  function gauge(label, ratio, right, level) {
    var r = Math.max(0, Math.min(100, Math.round((ratio || 0) * 100)));
    var color = level === "critical" ? "#b02a2a" : level === "warn" ? "#b7791f" : "";
    return '<div class="bar-row"><span>' + esc(label) + "</span>" +
      '<span class="bar-track"><i class="bar-fill" style="display:block;width:' + r + '%' +
      (color ? ";background:" + color : "") + '"></i></span>' +
      "<span>" + esc(right) + "</span></div>";
  }

  function render(res) {
    var out = $("vb-out");
    if (!out) return;
    if (!res || !res.ok) {
      out.innerHTML = '<div class="res-empty">행 수와 테이블 크기를 넣으면 autovacuum 발동 지점과 bloat 가 여기에 나옵니다.</div>';
      return;
    }
    var b = res.bloat, v = res.vac, x = res.xid;
    var html = '<div class="stats">';
    html += '<div class="stat hero"><span>bloat 추정</span><b>' + (b.bloatPct == null ? "—" : pct(b.bloatPct)) + "</b><small>" +
      (b.bloatPct == null ? "테이블 크기를 넣으면 계산합니다" :
        (b.ratio ? "파일 / 정상 크기 ≈ ×" + b.ratio.toFixed(2) : "") + " · 회수 가능 " + fmtBytes(b.bloatBytes)) + "</small></div>";
    html += '<div class="stat"><span>autovacuum 발동 지점</span><b>' + fmtInt(v.triggerAt) + "</b><small>dead " + fmtInt(v.dead) + " · " + pct(v.pct) + "</small></div>";
    html += '<div class="stat"><span>발동까지</span><b>' + (v.daysToTrigger == null ? "—" : fmtSpan(v.daysToTrigger)) + "</b><small>" +
      (v.toTrigger <= 0 ? "이미 넘김" : fmtInt(v.toTrigger) + "행 더") + "</small></div>";
    html += '<div class="stat"><span>XID 나이</span><b>' + pct(x.pctFreeze) + "</b><small>age " + fmtInt(x.age) + " / " + fmtInt(x.freezeMax) + "</small></div>";
    html += '<div class="stat"><span>예상 정상 크기</span><b style="font-size:16px">' + fmtBytes(b.expectedBytes) + "</b><small>행당 " + fmtInt(b.rowBytes) + "B 기준</small></div>";
    html += "</div>";

    html += '<div class="bars">';
    html += gauge("vacuum 트리거", Math.min(v.pct / 100, 1), pct(v.pct) + " / 100%", v.pct >= 150 ? "critical" : v.pct >= 100 ? "warn" : "");
    html += gauge("bloat 추정", b.bloatPct == null ? 0 : b.bloatPct / 100, b.bloatPct == null ? "—" : pct(b.bloatPct), b.bloatPct >= 40 ? "warn" : "");
    html += gauge("XID (freeze_max 대비)", x.pctFreeze / 100, pct(x.pctFreeze), x.pctFreeze >= 80 ? "critical" : x.pctFreeze >= 50 ? "warn" : "");
    html += "</div>";

    html += '<div class="out-head" style="margin-top:16px"><strong>' + esc(res.headline) + '</strong><span class="hint">' + res.diags.length + "건</span></div>";
    html += '<div class="diags">';
    res.diags.forEach(function (d) {
      html += '<div class="diag c-' + d.level + '"><div class="diag-top"><span class="sev sev-' +
        (d.level === "critical" ? "critical" : d.level === "warn" ? "warn" : d.level === "info" ? "info" : "ok") + '">' +
        sevText(d.level) + "</span><h3>" + esc(d.title) + "</h3></div>";
      html += "<p>" + esc(d.why) + "</p>";
      html += '<div class="fix"><span>할 일</span><div>' + esc(d.fix) + "</div></div></div>";
    });
    html += "</div>";

    html += '<div class="out-head" style="margin-top:18px"><strong>XID 시계</strong><span class="hint">테이블 크기와 무관하게 흐릅니다</span></div>';
    html += '<div class="tbl-wrap"><table class="tbl"><thead><tr><th>지점</th><th>남은 XID</th><th>지금 속도면</th></tr></thead><tbody>';
    html += '<tr><td>강제 anti-wraparound vacuum (' + fmtInt(x.freezeMax) + ')</td><td class="num">' + fmtInt(Math.max(0, x.toForce)) + "</td><td>" + (x.daysToForce == null ? "—" : fmtSpan(x.daysToForce)) + "</td></tr>";
    html += '<tr><td>경고 로그 (남은 4천만)</td><td class="num">' + fmtInt(Math.max(0, x.toWarn)) + "</td><td>" + (x.daysToWarn == null ? "—" : fmtSpan(x.daysToWarn)) + "</td></tr>";
    html += '<tr><td>새 트랜잭션 차단 (남은 300만)</td><td class="num">' + fmtInt(Math.max(0, x.toBlock)) + "</td><td>" + (x.daysToBlock == null ? "—" : fmtSpan(x.daysToBlock)) + "</td></tr>";
    html += "</tbody></table></div>";

    html += '<div class="out-head" style="margin-top:18px"><strong>테이블별 설정안</strong><span class="hint">' + esc(val("vb-table", "") || "public.t") + "</span></div>";
    html += '<div class="tbl-wrap"><table class="tbl"><thead><tr><th>설정</th><th>발동 지점</th><th>발동 주기</th><th>다음 발동까지</th></tr></thead><tbody>';
    res.presets.forEach(function (p) {
      html += '<tr><td>' + esc(p.label) + '<br><span style="color:var(--muted);font-size:12px">threshold ' + fmtInt(p.th) + " · scale " + p.scale + "</span></td>" +
        '<td class="num">' + fmtInt(p.triggerAt) + "</td>" +
        "<td>" + (p.everyDays == null ? "—" : fmtSpan(p.everyDays)) + "</td>" +
        "<td>" + (p.daysToNext == null ? "—" : p.daysToNext <= 0 ? "이미 넘김" : fmtSpan(p.daysToNext)) + "</td></tr>";
    });
    html += "</tbody></table></div>";

    html += '<div class="tp-bar" style="margin-top:12px">';
    html += '<button class="btn btn-ghost btn-sm" type="button" data-copy-preset="busy">OLTP 설정 복사</button>';
    html += '<button class="btn btn-ghost btn-sm" type="button" data-copy-preset="hot">핫 테이블 설정 복사</button>';
    html += '<button class="btn btn-ghost btn-sm" type="button" data-copy-preset="bulk">배치 설정 복사</button>';
    html += "</div>";
    html += '<pre class="code" id="vb-sql" style="margin-top:10px;display:none"></pre>';

    html += '<div class="note" style="margin-top:14px">경고: 발동 지점은 <b>n_dead_tup</b> 기준입니다. 이 도구의 bloat 는 행 폭과 행 수로 만든 <b>추정</b>이고, ' +
      "확정은 <code>pgstattuple_approx</code> 입니다. XID 남은 양은 <code>age(datfrozenxid)</code> 를 직접 넣어야 계산됩니다(실시간 조회 아님).</div>";

    out.innerHTML = html;
  }

  function inputs() {
    return {
      liveTuples: val("vb-rows", 0),
      tableMB: val("vb-size", 0),
      avgRowWidth: val("vb-rowwidth", 120),
      deadTuples: val("vb-dead", 0),
      churnPerDay: val("vb-churn", 0),
      tps: val("vb-tps", 0),
      xidAge: val("vb-xidage", 0),
      tableName: val("vb-table", ""),
      useTableOptions: checked("vb-use-table"),
      vacThreshold: val("vb-th", 50),
      vacScale: val("vb-scale", 0.2),
      anaThreshold: val("vb-anath", 50),
      anaScale: val("vb-anascale", 0.1),
      global: {
        vacThreshold: val("vb-g-th", 50),
        vacScale: val("vb-g-scale", 0.2),
        anaThreshold: val("vb-g-anath", 50),
        anaScale: val("vb-g-anascale", 0.1),
        insThreshold: val("vb-g-insth", 1000),
        insScale: val("vb-g-insscale", 0.2),
        freezeMaxAge: val("vb-freeze", 200000000),
        naptimeSec: val("vb-naptime", 60),
        maxWorkers: val("vb-workers", 3),
        costDelay: val("vb-costdelay", 2),
        costLimit: val("vb-costlimit", 200)
      }
    };
  }

  var SAMPLE = {
    liveTuples: 2000000, tableMB: 480, avgRowWidth: 118,
    deadTuples: 320000, churnPerDay: 180000, tps: 420,
    xidAge: 141000000, tableName: "public.orders"
  };

  function copyText(text) {
    if (navigator.clipboard && navigator.clipboard.writeText) {
      return navigator.clipboard.writeText(text);
    }
    var ta = document.createElement("textarea");
    ta.value = text;
    document.body.appendChild(ta);
    ta.select();
    try { document.execCommand("copy"); } catch (e) { /* noop */ }
    document.body.removeChild(ta);
    return Promise.resolve();
  }

  function init() {
    var out = $("vb-out");
    if (!out) return;
    var timer = null;
    function run() {
      var res = calc(inputs());
      render(res);
      sortPresets = res.presets;
    }
    var sortPresets = [];

    var fields = ["vb-rows", "vb-size", "vb-rowwidth", "vb-dead", "vb-churn", "vb-tps", "vb-xidage",
      "vb-table", "vb-th", "vb-scale", "vb-anath", "vb-anascale",
      "vb-g-th", "vb-g-scale", "vb-g-anath", "vb-g-anascale", "vb-g-insth", "vb-g-insscale",
      "vb-freeze", "vb-naptime", "vb-workers", "vb-costdelay", "vb-costlimit"];
    fields.forEach(function (id) {
      var el = $(id);
      if (!el) return;
      el.addEventListener("input", function () {
        if (timer) clearTimeout(timer);
        timer = setTimeout(run, 180);
      });
    });
    var useT = $("vb-use-table");
    if (useT) useT.addEventListener("change", function () {
      var box = $("vb-table-opts");
      if (box) box.hidden = !useT.checked;
      run();
    });

    var sample = $("vb-sample");
    if (sample) sample.addEventListener("click", function () {
      Object.keys(SAMPLE).forEach(function (k) {
        var map = { liveTuples: "vb-rows", tableMB: "vb-size", avgRowWidth: "vb-rowwidth", deadTuples: "vb-dead", churnPerDay: "vb-churn", tps: "vb-tps", xidAge: "vb-xidage", tableName: "vb-table" };
        var el = $(map[k]);
        if (el) el.value = SAMPLE[k];
      });
      run();
    });
    var clear = $("vb-clear");
    if (clear) clear.addEventListener("click", function () {
      ["vb-rows", "vb-size", "vb-rowwidth", "vb-dead", "vb-churn", "vb-tps", "vb-xidage", "vb-table"].forEach(function (id) {
        var el = $(id);
        if (el) el.value = "";
      });
      render(null);
    });

    out.addEventListener("click", function (e) {
      var btn = e.target.closest ? e.target.closest("[data-copy-preset]") : null;
      if (!btn) return;
      var key = btn.getAttribute("data-copy-preset");
      var p = null;
      for (var i = 0; i < sortPresets.length; i++) if (sortPresets[i].key === key) p = sortPresets[i];
      if (!p) return;
      var pre = $("vb-sql");
      if (pre) { pre.textContent = p.sql; pre.style.display = "block"; }
      copyText(p.sql);
      btn.textContent = "복사됨";
      setTimeout(function () { btn.textContent = (key === "busy" ? "OLTP" : key === "hot" ? "핫 테이블" : "배치") + " 설정 복사"; }, 1200);
    });

    run();
  }

  if (typeof window !== "undefined") {
    window.MiniDataVacuum = { calc: calc, SAMPLE: SAMPLE };
  }
  if (typeof document !== "undefined") {
    if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init);
    else init();
  }
})();
