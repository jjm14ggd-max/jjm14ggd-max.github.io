/* 미니데이터 — DB 테이블·인덱스 용량 계산기 (/tools/db-size-calc/)
 * 엔진별 저장 구조 상수를 이용한 추정 계산기. 서버 없이 브라우저에서만 계산한다.
 * window.MiniDataSize 로 compute/formatBytes 를 노출한다(테스트용).
 */
(function () {
  "use strict";

  var MB = 1024 * 1024;
  var KB = 1024;

  /* ── 엔진 상수 ────────────────────────────────────────────────
   * 실제 저장 구조에서 가져온 근사치. 각 값의 출처는 화면의 '계산식'에 적는다.
   */
  var ENGINES = {
    pg: {
      label: "PostgreSQL 16",
      page: 8192,
      pageHeader: 32,
      fill: 1.0,
      tupleHeader: 23,
      itemPtr: 4,
      indexEntryHeader: 16, /* 8바이트 인덱스 튜플 헤더 + 4바이트 아이템 포인터 + 정렬 여유 */
      indexFill: 0.9,
      pkInRow: 0,
      varHeader: 1,
      varHeaderBig: 4,
      note: "페이지 8KB · 튜플 헤더 23B · 아이템 포인터 4B · 페이지를 꽉 채우는 기준(블로트는 여유율로 흡수)"
    },
    mysql: {
      label: "MySQL 8 InnoDB",
      page: 16384,
      pageHeader: 200,
      fill: 15 / 16,
      tupleHeader: 18, /* 5B 레코드 헤더 + 6B DB_TRX_ID + 7B DB_ROLL_PTR */
      itemPtr: 0,      /* InnoDB 는 페이지 디렉터리가 따로 있어 레코드마다 아이템 포인터가 없다 */
      indexEntryHeader: 13, /* 5B 레코드 헤더 + 8B PK(세컨더리 리프) */
      indexFill: 15 / 16,
      pkInRow: 8, /* 클러스터드 인덱스(PK) 값이 리프 레코드에 함께 저장된다고 가정 */
      varHeader: 1,
      varHeaderBig: 2,
      note: "페이지 16KB · 레코드 헤더 18B · PK 8B(클러스터드) · 페이지 채움 15/16 가정"
    },
    oracle: {
      label: "Oracle 19c",
      page: 8192,
      pageHeader: 220, /* 블록 헤더 + ITL + 테이블 디렉터리 */
      fill: 0.9,       /* PCTFREE 10% */
      tupleHeader: 3,
      itemPtr: 2,      /* 로우 디렉터리 엔트리 */
      indexEntryHeader: 11, /* 2B 헤더 + 6B rowid + 3B 플래그/키 길이 */
      indexFill: 0.9,
      pkInRow: 0,
      varHeader: 2,
      varHeaderBig: 3,
      note: "블록 8KB · 로우 헤더 3B · PCTFREE 10% 가정"
    }
  };

  var TYPES = {
    smallint: { label: "smallint", bytes: 2, align: 2 },
    int: { label: "int / integer", bytes: 4, align: 4 },
    bigint: { label: "bigint", bytes: 8, align: 8 },
    numeric: { label: "numeric(p,s)", var: "precision" },
    real: { label: "real / float", bytes: 4, align: 4 },
    double: { label: "double", bytes: 8, align: 8 },
    boolean: { label: "boolean", bytes: 1, align: 1 },
    date: { label: "date", bytes: 4, align: 4 },
    timestamp: { label: "timestamp", bytes: 8, align: 8 },
    uuid: { label: "uuid", bytes: 16, align: 1 },
    char: { label: "char(n)", var: "charlen" },
    varchar: { label: "varchar(n) 평균", var: "length" },
    text: { label: "text / json 평균", var: "length" },
    blob: { label: "bytea / blob 평균", var: "length" }
  };

  var INDEX_KEYS = {
    int: { label: "int (4B)", bytes: 4 },
    bigint: { label: "bigint (8B)", bytes: 8 },
    smallint: { label: "smallint (2B)", bytes: 2 },
    uuid: { label: "uuid (16B)", bytes: 16 },
    timestamp: { label: "timestamp (8B)", bytes: 8 },
    varchar40: { label: "varchar 40B", bytes: 40 },
    varchar100: { label: "varchar 100B", bytes: 100 },
    text64: { label: "text 해시 64B", bytes: 64 }
  };

  /* PostgreSQL numeric: 4B 헤더 + 4자리당 2B / MySQL decimal: 9자리당 4B / Oracle NUMBER: 1+ceil(p/2) */
  function numericBytes(engine, precision) {
    var p = Math.max(1, Math.min(38, precision || 10));
    if (engine === "mysql") return Math.ceil(p / 9) * 4;
    if (engine === "oracle") return 1 + Math.ceil(p / 2);
    return 4 + 2 * Math.ceil(p / 4);
  }

  function alignUp(offset, align) {
    if (!align || align === 1) return offset;
    return offset + ((align - (offset % align)) % align);
  }

  /* 컬럼 하나의 저장 바이트 추정 */
  function columnBytes(col, engineCfg, engine) {
    var t = TYPES[col.type] || TYPES.int;
    var v = Math.max(0, Number(col.size) || 0);
    if (!t.var) {
      return { fixed: true, bytes: t.bytes, align: t.align, toast: 0 };
    }
    if (t.var === "precision") {
      var nb = numericBytes(engine, v || 10);
      return { fixed: true, bytes: nb, align: engine === "mysql" ? 1 : 4, toast: 0 };
    }
    if (t.var === "charlen") {
      var cl = Math.max(1, Math.min(2000, v || 10));
      return { fixed: true, bytes: cl, align: 1, toast: 0 };
    }
    /* 가변 길이: 길이 헤더 + 본문. 너무 길면 TOAST/오버플로로 빠진다 */
    var len = v;
    var head = len > 100 ? engineCfg.varHeaderBig : engineCfg.varHeader;
    if (len > 2000) {
      /* PostgreSQL TOAST / InnoDB 오버플로 페이지 / Oracle LOB: 본문은 밖으로 */
      return { fixed: false, bytes: head + 18, align: 1, toast: len };
    }
    return { fixed: false, bytes: head + len, align: 1, toast: 0 };
  }

  function compute(state) {
    var engine = ENGINES[state.engine] ? state.engine : "pg";
    var E = ENGINES[engine];
    var rows = Math.max(0, Number(state.rows) || 0);
    var growth = (Number(state.growth) || 0) / 100;
    var months = Math.max(0, Number(state.months) || 0);
    var headroom = Math.max(0, Number(state.headroom) || 0) / 100;

    /* 1) 행 크기 */
    var nullable = state.columns.filter(function (c) {
      return c.nullable;
    }).length;
    var nullBitmap = Math.ceil(nullable / 8);
    var offset = E.tupleHeader + nullBitmap;
    var toastBytes = 0;
    var perColumn = [];
    state.columns.forEach(function (c) {
      var b = columnBytes(c, E, engine);
      offset = alignUp(offset, b.align);
      perColumn.push({ name: c.name, bytes: b.bytes, toast: b.toast });
      offset += b.bytes;
      if (b.toast) toastBytes += b.toast * rows;
    });
    offset = alignUp(offset, 8); /* 행 끝 정렬 */
    var rowBytes = offset + E.itemPtr + (E.pkInRow || 0);
    if (rowBytes < 24) rowBytes = 24;

    /* 2) 테이블(힙) 페이지 */
    var usable = E.page - E.pageHeader;
    var rowsPerPage = Math.max(1, Math.floor((usable * E.fill) / rowBytes));
    var tablePages = rows > 0 ? Math.ceil(rows / rowsPerPage) : 0;
    var tableBytes = tablePages * E.page;

    /* 3) 인덱스 */
    var idxRows = state.indexes.map(function (ix) {
      var keyCfg = INDEX_KEYS[ix.key] || INDEX_KEYS.int;
      var cols = Math.max(1, Math.min(16, Number(ix.cols) || 1));
      var keyBytes = keyCfg.bytes * cols;
      var entry = keyBytes + E.indexEntryHeader;
      var perPage = Math.max(1, Math.floor((usable * E.indexFill) / entry));
      var pages = rows > 0 ? Math.ceil(rows / perPage) : 0;
      /* 내부(브랜치) 페이지: 리프의 약 1% + 루트 1장 */
      var internal = pages > 0 ? Math.max(1, Math.ceil(pages * 0.01)) : 0;
      var bytes = (pages + internal) * E.page;
      return { name: ix.name || "index", keyBytes: keyBytes, entry: entry, pages: pages, bytes: bytes };
    });
    var idxTotal = idxRows.reduce(function (s, r) {
      return s + r.bytes;
    }, 0);

    /* 4) 합계·권장 용량 */
    var total = tableBytes + idxTotal + toastBytes;
    var disk = Math.ceil(total * (1 + headroom));
    var futureRows = Math.round(rows * Math.pow(1 + growth, months));
    var futureRatio = rows > 0 ? futureRows / rows : 0;
    var futureTotal = Math.round(total * futureRatio);
    var futureDisk = Math.ceil(futureTotal * (1 + headroom));

    var notes = [];
    if (toastBytes > 0) notes.push("2KB 를 넘는 가변 컬럼은 TOAST/오버플로 영역으로 분리 계산했습니다.");
    if (state.columns.length === 0) notes.push("컬럼을 하나 이상 추가하세요.");
    if (rows === 0) notes.push("행 수를 입력하면 계산됩니다.");

    return {
      engine: engine,
      engineLabel: E.label,
      engineNote: E.note,
      rows: rows,
      rowBytes: rowBytes,
      rowsPerPage: rowsPerPage,
      tablePages: tablePages,
      tableBytes: tableBytes,
      toastBytes: toastBytes,
      indexes: idxRows,
      idxTotal: idxTotal,
      total: total,
      headroom: headroom,
      disk: disk,
      months: months,
      growth: growth,
      futureRows: futureRows,
      futureTotal: futureTotal,
      futureDisk: futureDisk,
      perColumn: perColumn,
      notes: notes
    };
  }

  function formatBytes(b) {
    if (b === 0) return "0 B";
    var units = ["B", "KB", "MB", "GB", "TB", "PB"];
    var i = 0;
    var v = b;
    while (v >= KB && i < units.length - 1) {
      v /= KB;
      i++;
    }
    var digits = v < 10 && i > 0 ? 2 : v < 100 && i > 0 ? 1 : 0;
    return v.toFixed(digits) + " " + units[i];
  }

  window.MiniDataSize = {
    compute: compute,
    formatBytes: formatBytes,
    ENGINES: ENGINES,
    TYPES: TYPES,
    INDEX_KEYS: INDEX_KEYS
  };

  /* ────────────────────────────────────────────────────────────
   * 화면
   * ──────────────────────────────────────────────────────────── */

  var INITIAL = {
    engine: "pg",
    rows: 1000000,
    growth: 8,
    months: 12,
    headroom: 30,
    columns: [
      { name: "id", type: "bigint", size: 0, nullable: false },
      { name: "title", type: "varchar", size: 80, nullable: false },
      { name: "body", type: "text", size: 1200, nullable: true },
      { name: "author_id", type: "int", size: 0, nullable: false },
      { name: "created_at", type: "timestamp", size: 0, nullable: false }
    ],
    indexes: [
      { name: "orders_pkey", key: "bigint", cols: 1, unique: true },
      { name: "idx_created_at", key: "timestamp", cols: 1, unique: false },
      { name: "idx_author_created", key: "bigint", cols: 2, unique: false }
    ]
  };

  var PRESETS = {
    posts: INITIAL,
    orders: {
      engine: "pg",
      rows: 50000000,
      growth: 12,
      months: 12,
      headroom: 30,
      columns: [
        { name: "id", type: "bigint", size: 0, nullable: false },
        { name: "user_id", type: "bigint", size: 0, nullable: false },
        { name: "total_amount", type: "numeric", size: 12, nullable: false },
        { name: "status", type: "varchar", size: 8, nullable: false },
        { name: "created_at", type: "timestamp", size: 0, nullable: false }
      ],
      indexes: [
        { name: "orders_pkey", key: "bigint", cols: 1, unique: true },
        { name: "idx_user_created", key: "bigint", cols: 2, unique: false },
        { name: "idx_status_created", key: "varchar40", cols: 2, unique: false }
      ]
    },
    logs: {
      engine: "mysql",
      rows: 100000000,
      growth: 20,
      months: 12,
      headroom: 40,
      columns: [
        { name: "id", type: "bigint", size: 0, nullable: false },
        { name: "level", type: "smallint", size: 0, nullable: false },
        { name: "message", type: "varchar", size: 180, nullable: true },
        { name: "payload", type: "text", size: 400, nullable: true },
        { name: "created_at", type: "timestamp", size: 0, nullable: false }
      ],
      indexes: [
        { name: "logs_pkey", key: "bigint", cols: 1, unique: true },
        { name: "idx_created", key: "timestamp", cols: 1, unique: false }
      ]
    }
  };

  function $(id) {
    return document.getElementById(id);
  }

  function esc(s) {
    return String(s)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function readState() {
    var columns = [];
    var colRows = document.querySelectorAll("#ds-cols tr");
    for (var i = 0; i < colRows.length; i++) {
      var tr = colRows[i];
      columns.push({
        name: tr.querySelector(".col-name").value.trim() || "col" + (i + 1),
        type: tr.querySelector(".col-type").value,
        size: Number(tr.querySelector(".col-size").value) || 0,
        nullable: tr.querySelector(".col-null").checked
      });
    }
    var indexes = [];
    var idxRows = document.querySelectorAll("#ds-idx tr");
    for (var k = 0; k < idxRows.length; k++) {
      var tr2 = idxRows[k];
      indexes.push({
        name: tr2.querySelector(".idx-name").value.trim() || "index" + (k + 1),
        key: tr2.querySelector(".idx-key").value,
        cols: Number(tr2.querySelector(".idx-cols").value) || 1,
        unique: tr2.querySelector(".idx-unique").checked
      });
    }
    return {
      engine: $("ds-engine").value,
      rows: Number($("ds-rows").value) || 0,
      growth: Number($("ds-growth").value) || 0,
      months: Number($("ds-months").value) || 0,
      headroom: Number($("ds-headroom").value) || 0,
      columns: columns,
      indexes: indexes
    };
  }

  function sizeHint(type) {
    if (type === "numeric") return "정밀도 p";
    if (type === "char") return "길이 n(바이트)";
    if (type === "varchar" || type === "text" || type === "blob") return "평균 바이트";
    return "—";
  }

  function colRow(c) {
    var tr = document.createElement("tr");
    var opts = Object.keys(TYPES)
      .map(function (k) {
        return '<option value="' + k + '"' + (k === c.type ? " selected" : "") + ">" + esc(TYPES[k].label) + "</option>";
      })
      .join("");
    var disabled = TYPES[c.type] && TYPES[c.type].var ? "" : " disabled";
    tr.innerHTML =
      '<td><input type="text" class="col-name" value="' + esc(c.name) + '" aria-label="컬럼 이름"></td>' +
      '<td><select class="col-type" aria-label="컬럼 타입">' + opts + "</select></td>" +
      '<td><input type="number" class="col-size" min="0" step="1" value="' + (c.size || 0) + '" placeholder="' + sizeHint(c.type) + '"' + disabled + "></td>" +
      '<td class="chk"><input type="checkbox" class="col-null" aria-label="NULL 허용"' + (c.nullable ? " checked" : "") + "></td>" +
      '<td class="c-del"><button class="icon-btn" type="button" aria-label="컬럼 삭제">✕</button></td>';
    return tr;
  }

  function idxRow(ix) {
    var tr = document.createElement("tr");
    var opts = Object.keys(INDEX_KEYS)
      .map(function (k) {
        return '<option value="' + k + '"' + (k === ix.key ? " selected" : "") + ">" + esc(INDEX_KEYS[k].label) + "</option>";
      })
      .join("");
    tr.innerHTML =
      '<td><input type="text" class="idx-name" value="' + esc(ix.name) + '" aria-label="인덱스 이름"></td>' +
      '<td><select class="idx-key" aria-label="키 타입">' + opts + "</select></td>" +
      '<td><input type="number" class="idx-cols" min="1" max="16" value="' + (ix.cols || 1) + '" aria-label="컬럼 수"></td>' +
      '<td class="chk"><input type="checkbox" class="idx-unique" aria-label="유니크"' + (ix.unique ? " checked" : "") + "></td>" +
      '<td class="c-del"><button class="icon-btn" type="button" aria-label="인덱스 삭제">✕</button></td>';
    return tr;
  }

  function render(state) {
    var r = compute(state);
    var out = $("ds-out");
    if (!out) return;

    if (r.rows === 0 || state.columns.length === 0) {
      out.innerHTML =
        '<div class="res-empty">행 수와 컬럼을 입력하면 예상 용량이 계산됩니다.<br>계산은 브라우저에서만 이루어지고, 스키마는 어디에도 저장되지 않습니다.</div>';
      return;
    }

    var html = "";
    html += '<div class="stats">';
    html += '<div class="stat hero"><span>권장 디스크 (여유율 ' + Math.round(r.headroom * 100) + "% 포함)</span><b>" + formatBytes(r.disk) + "</b><small>" + esc(r.engineLabel) + " 기준 · 원본 " + formatBytes(r.total) + "</small></div>";
    html += '<div class="stat"><span>행당 바이트</span><b>' + r.rowBytes.toLocaleString() + " B</b><small>헤더·정렬 패딩 포함</small></div>";
    html += '<div class="stat"><span>테이블 (힙)</span><b>' + formatBytes(r.tableBytes) + "</b><small>" + r.tablePages.toLocaleString() + " 페이지 · 페이지당 " + r.rowsPerPage.toLocaleString() + "행</small></div>";
    html += '<div class="stat"><span>인덱스 합계</span><b>' + formatBytes(r.idxTotal) + "</b><small>" + r.indexes.length + "개</small></div>";
    html += '<div class="stat"><span>' + r.months + "개월 후 행 수</span><b>" + r.futureRows.toLocaleString() + "</b><small>월 " + (r.growth * 100).toFixed(1) + "% 증가 가정</small></div>";
    html += '<div class="stat"><span>' + r.months + "개월 후 권장 디스크</span><b>" + formatBytes(r.futureDisk) + "</b><small>그때까지 여유 " + formatBytes(Math.max(0, r.futureDisk - r.disk)) + " 더 필요</small></div>";
    html += "</div>";

    /* 구성 비율 */
    var max = r.total || 1;
    var bars = [];
    bars.push({ label: "테이블", bytes: r.tableBytes, cls: "" });
    if (r.toastBytes) bars.push({ label: "TOAST/LOB", bytes: r.toastBytes, cls: "total" });
    r.indexes.forEach(function (ix) {
      bars.push({ label: ix.name, bytes: ix.bytes, cls: "idx" });
    });
    html += '<div class="bars">';
    bars.forEach(function (b) {
      var pct = Math.max(0, Math.min(100, (b.bytes / max) * 100));
      html += '<div class="bar-row"><span title="' + esc(b.label) + '">' + esc(b.label) + "</span>";
      html += '<div class="bar-track"><div class="bar-fill ' + b.cls + '" style="width:' + pct.toFixed(1) + '%"></div></div>';
      html += "<span>" + formatBytes(b.bytes) + "</span></div>";
    });
    html += "</div>";

    /* 인덱스 상세 */
    if (r.indexes.length) {
      html += '<div class="tbl-wrap" style="margin-top:16px"><table class="tbl"><thead><tr><th>인덱스</th><th>키 바이트</th><th class="num">리프 페이지</th><th class="num">예상 크기</th></tr></thead><tbody>';
      r.indexes.forEach(function (ix) {
        html += "<tr><td>" + esc(ix.name) + "</td><td>" + ix.keyBytes + " B</td><td class=\"num\">" + ix.pages.toLocaleString() + "</td><td class=\"num\">" + formatBytes(ix.bytes) + "</td></tr>";
      });
      html += "<tr><td><b>합계</b></td><td></td><td></td><td class=\"num\"><b>" + formatBytes(r.idxTotal) + "</b></td></tr>";
      html += "</tbody></table></div>";
    }

    if (r.notes.length) {
      html += '<div class="note" style="margin-top:14px">' + r.notes.map(esc).join("<br>") + "</div>";
    }

    /* 복사용 요약 */
    html += '<div class="out-head" style="margin-top:16px"><strong>보고용 요약</strong><button class="btn btn-ghost btn-sm" type="button" id="ds-copy">복사</button></div>';
    html += '<pre class="code" id="ds-summary" style="white-space:pre-wrap;overflow-wrap:anywhere">' + esc(summaryText(r, state)) + "</pre>";

    out.innerHTML = html;

    var copyBtn = $("ds-copy");
    if (copyBtn) {
      copyBtn.addEventListener("click", function () {
        copyText(summaryText(r, state), copyBtn);
      });
    }
  }

  function summaryText(r, state) {
    var L = [];
    L.push("[" + r.engineLabel + "] 테이블 용량 추정");
    L.push("행 수: " + r.rows.toLocaleString());
    L.push("행당: " + r.rowBytes + " B · 페이지당 " + r.rowsPerPage + "행");
    L.push("테이블(힙): " + formatBytes(r.tableBytes));
    if (r.toastBytes) L.push("TOAST/LOB: " + formatBytes(r.toastBytes));
    if (r.indexes.length) {
      L.push("인덱스: " + r.indexes.map(function (ix) {
        return ix.name + " " + formatBytes(ix.bytes);
      }).join(", "));
      L.push("인덱스 합계: " + formatBytes(r.idxTotal));
    }
    L.push("합계: " + formatBytes(r.total));
    L.push("권장 디스크(+여유 " + Math.round(r.headroom * 100) + "%): " + formatBytes(r.disk));
    L.push(r.months + "개월 후(월 " + (r.growth * 100).toFixed(1) + "% 증가): 행 " + r.futureRows.toLocaleString() + " · 권장 " + formatBytes(r.futureDisk));
    L.push("가정: " + r.engineNote);
    return L.join("\n");
  }

  function copyText(text, btn) {
    var done = function () {
      if (!btn) return;
      var old = btn.textContent;
      btn.textContent = "복사됨 ✓";
      setTimeout(function () {
        btn.textContent = old;
      }, 1400);
    };
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(text).then(done, function () {
        fallbackCopy(text, done);
      });
    } else {
      fallbackCopy(text, done);
    }
  }

  function fallbackCopy(text, done) {
    var ta = document.createElement("textarea");
    ta.value = text;
    ta.setAttribute("readonly", "");
    ta.style.position = "fixed";
    ta.style.opacity = "0";
    document.body.appendChild(ta);
    ta.select();
    try {
      document.execCommand("copy");
      done();
    } catch (e) {}
    document.body.removeChild(ta);
  }

  function applyPreset(name) {
    var p = PRESETS[name];
    if (!p) return;
    $("ds-engine").value = p.engine;
    $("ds-rows").value = p.rows;
    $("ds-growth").value = p.growth;
    $("ds-months").value = p.months;
    $("ds-headroom").value = p.headroom;
    var tbody = $("ds-cols");
    tbody.innerHTML = "";
    p.columns.forEach(function (c) {
      tbody.appendChild(colRow(c));
    });
    var itbody = $("ds-idx");
    itbody.innerHTML = "";
    p.indexes.forEach(function (ix) {
      itbody.appendChild(idxRow(ix));
    });
    bindRows();
    render(readState());
  }

  var timer = null;
  function schedule() {
    clearTimeout(timer);
    timer = setTimeout(function () {
      render(readState());
    }, 120);
  }

  function bindRows() {
    var tbody = $("ds-cols");
    var itbody = $("ds-idx");
    Array.prototype.forEach.call(tbody.querySelectorAll("tr"), function (tr) {
      var sel = tr.querySelector(".col-type");
      var size = tr.querySelector(".col-size");
      sel.addEventListener("change", function () {
        var isVar = TYPES[sel.value] && TYPES[sel.value].var;
        size.disabled = !isVar;
        size.placeholder = sizeHint(sel.value);
        if (!isVar) size.value = 0;
        schedule();
      });
      tr.querySelector(".col-name").addEventListener("input", schedule);
      size.addEventListener("input", schedule);
      tr.querySelector(".col-null").addEventListener("change", schedule);
      tr.querySelector(".icon-btn").addEventListener("click", function () {
        tr.parentNode.removeChild(tr);
        render(readState());
      });
    });
    Array.prototype.forEach.call(itbody.querySelectorAll("tr"), function (tr) {
      tr.querySelector(".idx-name").addEventListener("input", schedule);
      tr.querySelector(".idx-key").addEventListener("change", schedule);
      tr.querySelector(".idx-cols").addEventListener("input", schedule);
      tr.querySelector(".idx-unique").addEventListener("change", schedule);
      tr.querySelector(".icon-btn").addEventListener("click", function () {
        tr.parentNode.removeChild(tr);
        render(readState());
      });
    });
  }

  function init() {
    if (!$("ds-out")) return;
    ["ds-engine", "ds-rows", "ds-growth", "ds-months", "ds-headroom"].forEach(function (id) {
      var el = $(id);
      if (el) {
        el.addEventListener("input", schedule);
        el.addEventListener("change", schedule);
      }
    });
    var addCol = $("ds-add-col");
    if (addCol)
      addCol.addEventListener("click", function () {
        $("ds-cols").appendChild(colRow({ name: "new_col", type: "int", size: 0, nullable: true }));
        bindRows();
        render(readState());
      });
    var addIdx = $("ds-add-idx");
    if (addIdx)
      addIdx.addEventListener("click", function () {
        $("ds-idx").appendChild(idxRow({ name: "idx_new", key: "bigint", cols: 1, unique: false }));
        bindRows();
        render(readState());
      });
    Array.prototype.forEach.call(document.querySelectorAll("[data-preset]"), function (b) {
      b.addEventListener("click", function () {
        applyPreset(b.getAttribute("data-preset"));
      });
    });
    applyPreset("posts");
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();
