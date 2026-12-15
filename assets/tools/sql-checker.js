/* 미니데이터 — SQL 포맷터 & 위험 패턴 진단기 (/tools/sql-checker/)
 * 의존성 없음. 모든 처리는 브라우저 안에서만 한다(입력이 서버로 가지 않는다).
 * window.MiniDataSQL 로 tokenize/format/diagnose 를 노출한다(테스트용).
 */
(function () {
  "use strict";

  /* ────────────────────────────────────────────────────────────
   * 1. 토큰화
   * ──────────────────────────────────────────────────────────── */

  var WORD_START = /[A-Za-z_\u0080-\uFFFF]/;
  var WORD_CHAR = /[A-Za-z0-9_$\u0080-\uFFFF]/;

  function tokenize(sql) {
    var toks = [];
    var i = 0;
    var n = sql.length;
    while (i < n) {
      var c = sql.charAt(i);
      var j;
      if (c === " " || c === "\t" || c === "\n" || c === "\r") {
        i++;
        continue;
      }
      /* -- 줄 주석 */
      if (c === "-" && sql.charAt(i + 1) === "-") {
        j = i;
        while (j < n && sql.charAt(j) !== "\n") j++;
        toks.push({ t: "line_comment", v: sql.slice(i, j), start: i, end: j });
        i = j;
        continue;
      }
      /* 블록 주석 */
      if (c === "/" && sql.charAt(i + 1) === "*") {
        j = sql.indexOf("*/", i + 2);
        j = j < 0 ? n : j + 2;
        toks.push({ t: "block_comment", v: sql.slice(i, j), start: i, end: j });
        i = j;
        continue;
      }
      /* $$ … $$ 달러 인용 */
      if (c === "$") {
        var dm = /^\$([A-Za-z_][A-Za-z0-9_]*)?\$/.exec(sql.slice(i));
        if (dm) {
          j = sql.indexOf(dm[0], i + dm[0].length);
          j = j < 0 ? n : j + dm[0].length;
          toks.push({ t: "string", v: sql.slice(i, j), start: i, end: j });
          i = j;
          continue;
        }
      }
      /* '문자열' ('' 이스케이프) */
      if (c === "'") {
        j = i + 1;
        while (j < n) {
          if (sql.charAt(j) === "'") {
            if (sql.charAt(j + 1) === "'") {
              j += 2;
              continue;
            }
            j++;
            break;
          }
          j++;
        }
        toks.push({ t: "string", v: sql.slice(i, j), start: i, end: j });
        i = j;
        continue;
      }
      /* 백틱 식별자 — `` 는 이스케이프 */
      if (c === "`") {
        j = i + 1;
        while (j < n) {
          if (sql.charAt(j) === "`") {
            if (sql.charAt(j + 1) === "`") {
              j += 2;
              continue;
            }
            j++;
            break;
          }
          j++;
        }
        toks.push({ t: "qident", v: sql.slice(i, j), start: i, end: j });
        i = j;
        continue;
      }
      /* "식별자" · [식별자] */
      if (c === '"' || c === "[") {
        var close = c === "[" ? "]" : c;
        j = i + 1;
        while (j < n && sql.charAt(j) !== close) j++;
        j = Math.min(j + 1, n);
        toks.push({ t: "qident", v: sql.slice(i, j), start: i, end: j });
        i = j;
        continue;
      }
      /* 숫자 */
      if (/[0-9]/.test(c) || (c === "." && /[0-9]/.test(sql.charAt(i + 1)))) {
        var nm = /^[0-9]*\.?[0-9]+([eE][-+]?[0-9]+)?/.exec(sql.slice(i));
        if (nm) {
          toks.push({ t: "number", v: nm[0], start: i, end: i + nm[0].length });
          i += nm[0].length;
          continue;
        }
      }
      /* 단어(식별자·키워드) */
      if (WORD_START.test(c)) {
        j = i + 1;
        while (j < n && WORD_CHAR.test(sql.charAt(j))) j++;
        toks.push({ t: "word", v: sql.slice(i, j), start: i, end: j });
        i = j;
        continue;
      }
      /* 연산자 */
      var three = ["->>", "#>>", "!~~", "~~*"];
      var two = [
        "<=", ">=", "<>", "!=", "||", "::", "->", "#>", ":=", "&&", "@@",
        "!~", "~*", "=>", "^=", "|/", "||/"
      ];
      var hit = null;
      var k;
      for (k = 0; k < three.length; k++) {
        if (sql.substr(i, 3) === three[k]) {
          hit = three[k];
          break;
        }
      }
      if (!hit) {
        for (k = 0; k < two.length; k++) {
          if (sql.substr(i, 2) === two[k]) {
            hit = two[k];
            break;
          }
        }
      }
      if (hit) {
        toks.push({ t: "op", v: hit, start: i, end: i + hit.length });
        i += hit.length;
        continue;
      }
      toks.push({ t: "punct", v: c, start: i, end: i + 1 });
      i++;
    }
    return toks;
  }

  /* ────────────────────────────────────────────────────────────
   * 2. 포맷터
   * ──────────────────────────────────────────────────────────── */

  var KEYWORDS = {};
  (
    "SELECT FROM WHERE GROUP BY ORDER HAVING LIMIT OFFSET FETCH FIRST NEXT ROW ROWS ONLY " +
    "INSERT INTO VALUES UPDATE SET DELETE RETURNING WITH RECURSIVE AS DISTINCT ALL " +
    "JOIN LEFT RIGHT FULL OUTER INNER CROSS NATURAL ON USING AND OR NOT IN IS NULL TRUE FALSE " +
    "LIKE ILIKE BETWEEN EXISTS CASE WHEN THEN ELSE END UNION EXCEPT INTERSECT MINUS " +
    "ASC DESC NULLS FIRST LAST CONFLICT DO NOTHING PRIMARY KEY FOREIGN REFERENCES " +
    "CREATE TABLE ALTER ADD COLUMN DROP TRUNCATE INDEX UNIQUE VIEW IF CONSTRAINT DEFAULT " +
    "BEGIN COMMIT ROLLBACK TRANSACTION START EXPLAIN ANALYZE VACUUM PARTITION OVER WINDOW " +
    "INTERVAL DATE TIMESTAMP CURRENT_DATE CURRENT_TIMESTAMP FOR SHARE NOWAIT SKIP LOCKED " +
    "COALESCE NULLIF CAST COUNT SUM AVG MIN MAX ROW_NUMBER RANK DENSE_RANK LAG LEAD"
  )
    .split(/\s+/)
    .forEach(function (w) {
      KEYWORDS[w] = true;
    });

  /* 여러 단어로 된 구는 한 토큰으로 합쳐서 취급한다 */
  var PHRASES = [
    ["GROUP", "BY"],
    ["ORDER", "BY"],
    ["PARTITION", "BY"],
    ["INSERT", "INTO"],
    ["DELETE", "FROM"],
    ["LEFT", "OUTER", "JOIN"],
    ["RIGHT", "OUTER", "JOIN"],
    ["FULL", "OUTER", "JOIN"],
    ["LEFT", "JOIN"],
    ["RIGHT", "JOIN"],
    ["FULL", "JOIN"],
    ["INNER", "JOIN"],
    ["CROSS", "JOIN"],
    ["NATURAL", "JOIN"],
    ["UNION", "ALL"],
    ["WITH", "RECURSIVE"],
    ["ON", "CONFLICT"],
    ["IS", "NOT", "NULL"],
    ["IS", "NULL"],
    ["IS", "NOT"],
    ["NOT", "IN"],
    ["NOT", "LIKE"],
    ["NOT", "ILIKE"],
    ["NOT", "EXISTS"],
    ["NOT", "BETWEEN"],
    ["FETCH", "FIRST"],
    ["FOR", "UPDATE"],
    ["PRIMARY", "KEY"],
    ["IF", "NOT", "EXISTS"],
    ["IF", "EXISTS"]
  ]
    .map(function (p) {
      return { parts: p, key: p.join(" ") };
    })
    .sort(function (a, b) {
      return b.parts.length - a.parts.length;
    });

  function up(s) {
    return s.toUpperCase().replace(/\s+/g, " ");
  }

  function mergePhrases(toks) {
    var out = [];
    var i = 0;
    while (i < toks.length) {
      var matched = null;
      if (toks[i].t === "word") {
        for (var p = 0; p < PHRASES.length; p++) {
          var ph = PHRASES[p];
          var ok = true;
          for (var k = 0; k < ph.parts.length; k++) {
            var tk = toks[i + k];
            if (!tk || tk.t !== "word" || up(tk.v) !== ph.parts[k]) {
              ok = false;
              break;
            }
          }
          if (ok) {
            matched = { t: "kw", v: ph.key, start: toks[i].start, end: toks[i + ph.parts.length - 1].end };
            i += ph.parts.length;
            break;
          }
        }
      }
      if (matched) out.push(matched);
      else {
        out.push(toks[i]);
        i++;
      }
    }
    return out;
  }

  var CLAUSE_BREAK = {
    SELECT: 1, FROM: 1, WHERE: 1, "GROUP BY": 1, HAVING: 1, "ORDER BY": 1,
    LIMIT: 1, OFFSET: 1, "UNION ALL": 1, UNION: 1, EXCEPT: 1, INTERSECT: 1, MINUS: 1,
    VALUES: 1, SET: 1, RETURNING: 1, WINDOW: 1, "INSERT INTO": 1, "DELETE FROM": 1,
    UPDATE: 1, WITH: 1, "WITH RECURSIVE": 1, "ON CONFLICT": 1
  };
  var JOIN_BREAK = {
    JOIN: 1, "LEFT JOIN": 1, "RIGHT JOIN": 1, "FULL JOIN": 1, "INNER JOIN": 1,
    "CROSS JOIN": 1, "NATURAL JOIN": 1, "LEFT OUTER JOIN": 1, "RIGHT OUTER JOIN": 1,
    "FULL OUTER JOIN": 1
  };
  /* 콤마 목록이 줄바꿈되는 절 — 키워드만 줄에 두고 첫 항목부터 들여쓴다 */
  var LIST_CLAUSE = {
    SELECT: 1, FROM: 1, "GROUP BY": 1, "ORDER BY": 1, SET: 1, VALUES: 1, RETURNING: 1
  };
  var LIST_FIRST_BREAK = { SELECT: 1, "GROUP BY": 1, "ORDER BY": 1, SET: 1, RETURNING: 1 };
  /* FROM 은 테이블·조인을 같은 줄에 두어 조인 사슬이 읽히게 한다 */

  function Formatter() {
    this.out = [];
    this.line = "";
    this.indent = 0;      // 지금 줄의 들여쓰기 칸
    this.base = 0;        // 문장 기준 들여쓰기
    this.listLine = null; // 콤마 목록이면 각 항목 들여쓰기 값
    this.depth = 0;       // 괄호 깊이
    this.parenStack = []; // 서브쿼리/일반 괄호 상태
    this.prev = null;     // 직전 토큰
  }

  Formatter.prototype.ind = function (n) {
    var s = "";
    for (var i = 0; i < n; i++) s += "  ";
    return s;
  };
  Formatter.prototype.flush = function () {
    var t = this.line.replace(/\s+$/, "");
    if (t) this.out.push(t);
    this.line = "";
  };
  Formatter.prototype.newline = function (indent) {
    this.flush();
    this.indent = indent;
  };
  Formatter.prototype.add = function (text, space) {
    if (!this.line) {
      this.line = this.ind(this.indent) + text;
      this.noSpaceNext = false;
      return;
    }
    var sep = space === false ? "" : " ";
    if (this.noSpaceNext) sep = "";
    if (this.line.charAt(this.line.length - 1) === " ") sep = "";
    this.line += sep + text;
    this.noSpaceNext = false;
  };
  Formatter.prototype.curIndent = function () {
    if (!this.line) return this.indent;
    var m = /^( *)/.exec(this.line);
    return Math.floor(m[1].length / 2);
  };

  function formatTokens(toks, opts) {
    opts = opts || {};
    var f = new Formatter();
    var upperKeywords = opts.uppercase !== false;
    var i = 0;
    var n = toks.length;
    var pendingSpace = true;

    function kwText(tok) {
      return upperKeywords ? tok.v.toUpperCase() : tok.v.toLowerCase();
    }

    while (i < n) {
      var tok = toks[i];
      var prevTok = toks[i - 1] || null;
      var nextTok = toks[i + 1] || null;
      var u = tok.t === "word" || tok.t === "kw" ? up(tok.v) : null;

      /* 세미콜론: 문장 구분 */
      if (tok.t === "punct" && tok.v === ";") {
        f.add(";", false);
        f.newline(0);
        f.out.push("");
        f.base = 0;
        f.depth = 0;
        f.parenStack = [];
        f.indent = 0;
        i++;
        continue;
      }

      /* 주석 */
      if (tok.t === "line_comment" || tok.t === "block_comment") {
        var ci = f.line ? f.curIndent() : f.indent;
        f.newline(ci);
        f.line = f.ind(ci) + tok.v.replace(/\s+/g, " ");
        f.flush();
        f.indent = ci;
        i++;
        continue;
      }

      /* 절 시작 키워드 */
      if (u && CLAUSE_BREAK[u]) {
        var ind = f.base;
        f.newline(ind);
        f.add(kwText(tok), false);
        f.listLine = LIST_CLAUSE[u] ? ind + 1 : null;
        if (LIST_FIRST_BREAK[u]) f.newline(f.listLine);
        i++;
        continue;
      }

      /* 조인 */
      if (u && JOIN_BREAK[u]) {
        f.newline(f.base + 1);
        f.listLine = null;
        f.add(kwText(tok), false);
        i++;
        continue;
      }

      /* ON / USING — 조인 줄에 붙이고, 이어지는 AND 는 한 단계 더 들여쓴다 */
      if (u === "ON" || u === "USING") {
        f.add(kwText(tok), true);
        f.listLine = f.base + 2;
        i++;
        continue;
      }

      /* AND / OR */
      if (u === "AND" || u === "OR") {
        var ai = f.listLine !== null ? f.listLine : f.base + 1;
        f.newline(ai);
        f.add(kwText(tok), false);
        i++;
        continue;
      }

      /* CASE 식 */
      if (u === "CASE") {
        var caseInd = f.curIndent();
        f.add(kwText(tok), true);
        f.stack = (f.stack || []);
        f.stack.push(caseInd);
        i++;
        continue;
      }
      if (u === "WHEN" || u === "ELSE") {
        var ci2 = f.stack && f.stack.length ? f.stack[f.stack.length - 1] + 1 : f.curIndent() + 1;
        f.newline(ci2);
        f.add(kwText(tok), false);
        i++;
        continue;
      }
      if (u === "THEN") {
        f.add(kwText(tok), true);
        i++;
        continue;
      }
      if (u === "END" && f.stack && f.stack.length) {
        var endInd = f.stack.pop();
        f.newline(endInd);
        f.add(kwText(tok), false);
        i++;
        continue;
      }

      /* 괄호 열기 */
      if (tok.t === "punct" && tok.v === "(") {
        var isSub = nextTok && nextTok.t === "word" && /^(SELECT|WITH)$/i.test(nextTok.v);
        if (isSub) {
          /* 서브쿼리: 여는 괄호는 그 줄에 붙이고, 다음 줄부터 한 단계 더 들여쓴다 */
          var openIndent = f.line ? f.curIndent() : f.indent;
          f.add("(", true);
          f.flush();
          f.parenStack.push({ sub: true, base: f.base, align: openIndent, listLine: f.listLine });
          f.base = Math.max(f.base + 1, openIndent + 1);
          f.indent = f.base;
          f.listLine = null;
          f.depth++;
          i++;
          continue;
        }
        /* 함수 호출이면 붙여 쓴다 */
        var glue = prevTok && (prevTok.t === "word" || prevTok.t === "qident" || prevTok.t === "punct" && prevTok.v === ")");
        f.add("(", !glue);
        f.noSpaceNext = true;
        f.depth++;
        f.parenStack.push({ sub: false, base: f.base, listLine: f.listLine });
        f.listLine = null;
        i++;
        continue;
      }

      /* 괄호 닫기 */
      if (tok.t === "punct" && tok.v === ")") {
        var st = f.parenStack.pop() || { sub: false, base: f.base, listLine: null };
        f.depth = Math.max(0, f.depth - 1);
        if (st.sub) {
          var back = st.base;
          var align = st.align === undefined ? back : st.align;
          f.newline(align);
          f.line = f.ind(align) + ")";
          f.base = back;
          f.indent = align;
          f.listLine = st.listLine;
        } else {
          f.add(")", false);
          f.listLine = st.listLine;
        }
        i++;
        continue;
      }

      /* 콤마 */
      if (tok.t === "punct" && tok.v === ",") {
        f.add(",", false);
        if (f.listLine !== null) {
          f.newline(f.listLine);
        }
        i++;
        continue;
      }

      /* 점(스키마.테이블) */
      if (tok.t === "punct" && tok.v === ".") {
        f.add(".", false);
        f.noSpaceNext = true;
        i++;
        continue;
      }

      /* ::" 캐스팅 — 공백 없이 */
      if (tok.t === "op" && (tok.v === "::" || tok.v === "->" || tok.v === "->>" || tok.v === "#>" || tok.v === "#>>")) {
        f.add(tok.v, true);
        f.noSpaceNext = true;
        i++;
        continue;
      }

      /* 일반 토큰 */
      if (u && KEYWORDS[u]) {
        f.add(kwText(tok), true);
      } else {
        f.add(tok.v, true);
      }
      i++;
    }
    f.flush();
    /* 빈 줄 정리 + 앞뒤 공백 제거 */
    var lines = f.out.map(function (s) {
      return s.replace(/\s+$/, "");
    });
    while (lines.length && lines[lines.length - 1] === "") lines.pop();
    while (lines.length && lines[0] === "") lines.shift();
    return lines.join("\n");
  }

  function formatSQL(sql, opts) {
    if (!sql || !sql.trim()) return "";
    var toks = mergePhrases(tokenize(sql));
    var out = formatTokens(toks, opts).replace(/\n{3,}/g, "\n\n");
    return out;
  }

  /* ────────────────────────────────────────────────────────────
   * 3. 진단
   * ──────────────────────────────────────────────────────────── */

  function blankRange(arr, start, end) {
    for (var k = start; k < end; k++) if (arr[k] !== "\n") arr[k] = " ";
  }

  /* 주석만 지운 문자열(문자열 리터럴 유지) */
  function stripComments(sql) {
    var arr = sql.split("");
    tokenize(sql).forEach(function (t) {
      if (t.t === "line_comment" || t.t === "block_comment") blankRange(arr, t.start, t.end);
    });
    return arr.join("");
  }

  /* 주석 + 문자열 리터럴을 지운 문자열(길이 유지, 개행 유지) */
  function stripAll(sql) {
    var arr = sql.split("");
    tokenize(sql).forEach(function (t) {
      if (t.t === "line_comment" || t.t === "block_comment" || t.t === "string") {
        blankRange(arr, t.start, t.end);
      }
    });
    return arr.join("");
  }

  function lineIndex(sql) {
    var starts = [0];
    for (var i = 0; i < sql.length; i++) if (sql.charAt(i) === "\n") starts.push(i + 1);
    return function (pos) {
      var lo = 0;
      var hi = starts.length - 1;
      while (lo < hi) {
        var mid = Math.ceil((lo + hi) / 2);
        if (starts[mid] <= pos) lo = mid;
        else hi = mid - 1;
      }
      return lo + 1;
    };
  }

  function lineTextAt(sql, pos) {
    var s = sql.lastIndexOf("\n", pos - 1) + 1;
    var e = sql.indexOf("\n", pos);
    if (e < 0) e = sql.length;
    return sql.slice(s, e).trim();
  }

  function snippet(sql, pos, len) {
    var s = Math.max(0, pos - 22);
    var e = Math.min(sql.length, pos + (len || 0) + 22);
    var txt = sql.slice(s, e).replace(/\s+/g, " ").trim();
    return (s > 0 ? "…" : "") + txt + (e < sql.length ? "…" : "");
  }

  var RULES = [
    {
      id: "DBA-01",
      sev: "critical",
      title: "WHERE 없는 UPDATE",
      why: "조건이 없으면 테이블 전체가 갱신되고, 운영에서는 그 한 문장이 곧 전 구간 잠금·롤백 불가 사고로 이어집니다. 실행 계획(Rows Removed by Filter) 확인 전에는 절대 그대로 돌리지 않습니다.",
      fix: "-- 1) 같은 WHERE 로 대상 건수를 먼저 센다\nSELECT COUNT(*) FROM orders WHERE created_at < '2026-01-01';\n\n-- 2) 트랜잭션 안에서, 필요하면 나눠서\nBEGIN;\nUPDATE orders\nSET status = 'ARCHIVED'\nWHERE created_at < '2026-01-01'\n  AND id IN (SELECT id FROM orders WHERE created_at < '2026-01-01' LIMIT 1000);\n-- 확인 후 COMMIT (문제가 있으면 ROLLBACK)",
      post: "/posts/2026-12-11-online-ddl-chunk-delete/",
      test: function (ctx) {
        return ctx.kind === "UPDATE" && !/\bWHERE\b/i.test(ctx.masked);
      }
    },
    {
      id: "DBA-02",
      sev: "critical",
      title: "WHERE 없는 DELETE",
      why: "전체 삭제는 복구보다 오래 걸립니다. 수천만 건이면 undo/redo·purge 까지 밀려 서비스가 함께 느려지므로, 조건 확인 → 건수 확인 → 청크 삭제 순서를 지킵니다.",
      fix: "-- 삭제 전에 반드시 건수와 샘플을 본다\nSELECT COUNT(*) FROM order_items WHERE order_id = 8812;\nSELECT * FROM order_items WHERE order_id = 8812 LIMIT 20;\n\n-- 청크로 나눠 지운다 (PostgreSQL/MySQL 공통 패턴)\nDELETE FROM order_items\nWHERE order_id = 8812\nLIMIT 5000;   -- Oracle 은 WHERE ROWNUM <= 5000 / FETCH FIRST 5000 ROWS ONLY",
      post: "/posts/2026-12-11-online-ddl-chunk-delete/",
      test: function (ctx) {
        return ctx.kind === "DELETE" && !/\bWHERE\b/i.test(ctx.masked);
      }
    },
    {
      id: "DBA-03",
      sev: "warn",
      title: "SELECT * — 필요한 컬럼만",
      why: "컬럼을 늘리면 네트워크·메모리·정렬 비용이 같이 늘고, 커버링 인덱스(인덱스만으로 응답)가 불가능해집니다. 스키마가 바뀌면 애플리케이션이 조용히 깨지는 것도 덤입니다.",
      fix: "-- 필요한 컬럼만 명시하면 인덱스만 읽고 끝낼 수 있다\nSELECT\n  o.id,\n  o.status,\n  u.email\nFROM orders AS o\nJOIN users AS u\n  ON u.id = o.user_id;",
      post: "/posts/2026-12-11-ai-sql-review-guardrails/",
      test: function (ctx) {
        return /SELECT\s+(?:ALL\s+|DISTINCT\s+)?(?:\*|[A-Za-z_][\w]*\s*\.\s*\*)\s*(?:,|FROM\b)/i.test(ctx.masked);
      }
    },
    {
      id: "DBA-04",
      sev: "warn",
      title: "앞이 열린 LIKE '%…' — 인덱스 범위를 못 씁니다",
      why: "B-Tree 인덱스는 앞 글자부터 정렬돼 있어 '%검색어'는 전체 스캔과 같습니다. 로그·검색 화면에서 자주 보이지만, 데이터가 커지면 갑자기 느려지는 대표 원인입니다.",
      fix: "-- 뒤가 열린 검색은 인덱스를 탄다\nWHERE name LIKE '김%'\n\n-- 중간 검색이 꼭 필요하면: trigram 인덱스(PostgreSQL pg_trgm)\nCREATE INDEX idx_users_name_trgm ON users USING gin (name gin_trgm_ops);\n\n-- 또는 전문 검색(tsvector / FULLTEXT)으로 분리",
      post: "/posts/2026-12-11-ai-sql-review-guardrails/",
      test: function (ctx) {
        return /\b(?:NOT\s+)?(?:I?LIKE)\s+'%/i.test(ctx.keepStr);
      }
    },
    {
      id: "DBA-05",
      sev: "warn",
      title: "WHERE 좌변 가공 — 함수를 씌우면 인덱스를 못 탑니다",
      why: "조건식 왼쪽 컬럼에 함수·연산·형변환을 씌우면 옵티마이저는 컬럼 값을 알 수 없어 인덱스 통계를 못 씁니다. 컬럼을 그대로 두고 상수를 가공하는 형태로 바꾸는 게 원칙입니다.",
      fix: "-- ✗ WHERE DATE(created_at) = '2026-12-15'\n-- ✓ 범위 조건으로 바꾼다\nWHERE created_at >= '2026-12-15'\n  AND created_at <  '2026-12-16'\n\n-- ✗ WHERE UPPER(email) = 'A@B.COM'\n-- ✓ 저장 규칙을 정하고 그대로 비교\nWHERE email = 'a@b.com'\n-- 정말 대소문자 무시가 필요하면 함수 기반 인덱스\nCREATE INDEX idx_users_email_lower ON users (lower(email));",
      post: "/posts/2026-12-11-stats-explain-buffers/",
      test: function (ctx) {
        var m = ctx.masked.match(
          /\b(UPPER|LOWER|TRIM|LTRIM|RTRIM|SUBSTR|SUBSTRING|TO_CHAR|TO_DATE|TO_NUMBER|DATE|DATE_FORMAT|STR_TO_DATE|CONVERT|NVL|IFNULL|COALESCE|ABS|ROUND|FLOOR|CEIL|LENGTH|CHAR_LENGTH|EXTRACT|YEAR|MONTH|DAY)\s*\(\s*[A-Za-z_][\w]*(?:\s*\.\s*[A-Za-z_][\w]*)?\s*\)\s*(?:=|<>|!=|>=|<=|>|<|\bIN\b|\bI?LIKE\b)/i
        );
        return m ? { pos: ctx.masked.indexOf(m[0]), len: m[0].length } : false;
      }
    },
    {
      id: "DBA-06",
      sev: "warn",
      title: "암묵적 형변환 — 문자열과 숫자를 섞어 비교",
      why: "숫자 컬럼을 문자로 비교하거나 그 반대면, 옵티마이저가 한쪽을 캐스팅합니다. MySQL은 문자열 컬럼에 숫자를 비교할 때 인덱스를 포기하고, Oracle은 함수를 씌운 것과 같아져 인덱스를 못 타는 경우가 생깁니다.",
      fix: "-- ✗ WHERE order_no = 20261215          (order_no 가 VARCHAR)\n-- ✓ 타입에 맞는 리터럴\nWHERE order_no = '20261215'\n\n-- ✗ WHERE user_id = '8812'             (user_id 가 BIGINT)\n-- ✓ WHERE user_id = 8812\n-- 바인드 파라미터를 쓸 때도 애플리케이션 타입을 컬럼과 맞춘다",
      post: "/posts/2026-12-11-oracle-bind-peeking/",
      test: function (ctx) {
        /* 스키마가 없으니 타입은 컬럼 이름으로만 추정한다.
           문자열로 쓰이는 이름(_no/_code/…)에 숫자 리터럴, 숫자로 쓰이는 이름(id/amount/…)에
           따옴표 리터럴이 붙은 경우만 알려 준다. */
        var textNames = "(?:_no|_code|_num|_tel|_phone|_zip|_cd|_ymd|_date|_str|email|name|phone|mobile|tel|code|no)";
        var numNames = "(?:id|_id|count|cnt|amount|price|qty|qty_|seq|_seq|total|score|rate|age|level)";
        var a = new RegExp("[A-Za-z_][\\w.]*" + textNames + "\\s*(?:=|<>|!=|>=|<=|>|<)\\s*-?\\d+(?:\\.\\d+)?\\b", "i").exec(ctx.masked);
        var b = new RegExp("[A-Za-z_][\\w.]*" + numNames + "\\s*(?:=|<>|!=|>=|<=|>|<)\\s*'[^']*'", "i").exec(ctx.keepStr);
        var hit = a || b;
        if (!hit) return false;
        var pos = a ? ctx.masked.indexOf(a[0]) : ctx.keepStr.indexOf(b[0]);
        return { pos: pos, len: hit[0].length };
      }
    },
    {
      id: "DBA-07",
      sev: "warn",
      title: "NULL 을 = / <> 로 비교",
      why: "NULL 은 값이 아니라 '모름'이라 어떤 비교도 참이 되지 않습니다. IS NULL / IS NOT NULL 을 써야 하고, NOT IN 목록에 NULL 이 섞이면 전체 결과가 0건이 됩니다.",
      fix: "-- ✗ WHERE deleted_at = NULL\n-- ✓ WHERE deleted_at IS NULL\n\n-- ✗ WHERE status <> NULL\n-- ✓ WHERE status IS NOT NULL",
      post: "/posts/2026-12-11-ai-sql-review-guardrails/",
      test: function (ctx) {
        var m = /(?:=|<>|!=)\s*NULL\b/i.exec(ctx.masked);
        return m ? { pos: ctx.masked.indexOf(m[0]), len: m[0].length } : false;
      }
    },
    {
      id: "DBA-08",
      sev: "info",
      title: "NOT IN (서브쿼리) — NULL 이 하나면 결과가 0건",
      why: "서브쿼리 결과에 NULL 이 하나라도 있으면 NOT IN 은 UNKNOWN 이 되어 아무 행도 반환하지 않습니다. NOT EXISTS 로 바꾸면 NULL 걱정이 없고, 대개 더 빠릅니다.",
      fix: "-- ✗ SELECT * FROM orders\n--   WHERE id NOT IN (SELECT order_id FROM payments);\n-- ✓\nSELECT *\nFROM orders AS o\nWHERE NOT EXISTS (\n  SELECT 1\n  FROM payments AS p\n  WHERE p.order_id = o.id\n);",
      post: "/posts/2026-12-11-ai-sql-review-guardrails/",
      test: function (ctx) {
        var m = /NOT\s+IN\s*\(\s*(?:SELECT|WITH)\b/i.exec(ctx.masked);
        return m ? { pos: ctx.masked.indexOf(m[0]), len: m[0].length } : false;
      }
    },
    {
      id: "DBA-09",
      sev: "info",
      title: "콤마 조인 (FROM a, b) — 조건을 빠뜨리면 카티션 곱",
      why: "FROM 에 테이블을 콤마로 나열하면 조인 조건이 WHERE 에 섞여 읽기 어려워지고, 조건 하나만 빠져도 행 수가 곱으로 늘어납니다. 명시적 JOIN … ON 으로 쓰는 게 안전합니다.",
      fix: "-- ✗ FROM orders o, users u WHERE o.user_id = u.id\n-- ✓\nFROM orders AS o\nJOIN users AS u\n  ON u.id = o.user_id",
      post: "/posts/2026-12-11-stats-join-cost-model/",
      test: function (ctx) {
        var m = /\bFROM\b([\s\S]*?)(?=\bWHERE\b|\bGROUP\s+BY\b|\bORDER\s+BY\b|\bHAVING\b|\bLIMIT\b|\bUNION\b|$)/i.exec(ctx.masked);
        if (!m) return false;
        var seg = m[1];
        var depth = 0;
        for (var i = 0; i < seg.length; i++) {
          var ch = seg.charAt(i);
          if (ch === "(") depth++;
          else if (ch === ")") depth--;
          else if (ch === "," && depth === 0) {
            return { pos: m.index + 4 + i, len: 1 };
          }
        }
        return false;
      }
    },
    {
      id: "DBA-10",
      sev: "warn",
      title: "ORDER BY RANDOM() — 매번 전체 정렬",
      why: "무작위 정렬은 인덱스를 못 쓰고 전체 행을 정렬합니다. 행이 수십만 건만 넘어도 CPU와 임시 공간을 다 씁니다. 샘플링은 TABLESAMPLE·오프셋 랜덤·미리 뽑은 키로 대체합니다.",
      fix: "-- PostgreSQL: 블록 단위 샘플링\nSELECT *\nFROM products TABLESAMPLE SYSTEM (1)\nLIMIT 20;\n\n-- MySQL: 키 범위로 하나만 집기\nSELECT * FROM products WHERE id >= FLOOR(RAND() * 100000) LIMIT 20;",
      post: "/posts/2026-12-11-stats-cost-constants/",
      test: function (ctx) {
        var m = /\bORDER\s+BY\s+(?:RANDOM|RAND|NEWID)\s*\(\s*\)/i.exec(ctx.masked);
        return m ? { pos: ctx.masked.indexOf(m[0]), len: m[0].length } : false;
      }
    },
    {
      id: "DBA-11",
      sev: "critical",
      title: "파괴적 DDL — 되돌릴 수 없습니다",
      why: "TRUNCATE·DROP·컬럼 삭제는 트랜잭션 롤백으로 되돌아가지 않는 경우가 많고(특히 MySQL DDL), 의존 객체(뷰·프로시저·FK)까지 함께 깨집니다. 실행 전 백업·영향 범위·차단 시간을 확인합니다.",
      fix: "-- 실행 전 체크\n-- 1) 의존 객체 확인 (PostgreSQL)\nSELECT dependent_ns.nspname, dependent_view.relname\nFROM pg_depend\nJOIN pg_rewrite   ON pg_rewrite.oid = pg_depend.objid\nJOIN pg_class     dependent_view ON dependent_view.oid = pg_rewrite.ev_class\nJOIN pg_namespace dependent_ns   ON dependent_ns.oid = dependent_view.relnamespace\nWHERE pg_depend.refobjid = 'orders'::regclass;\n-- 2) 백업/스냅샷 시점 확인  3) 락 대기 시간 공지\n-- 4) DROP 대신 RENAME 으로 하루 보관",
      post: "/posts/2026-12-11-online-ddl-chunk-delete/",
      test: function (ctx) {
        var m = /\b(?:TRUNCATE|DROP\s+TABLE|DROP\s+INDEX|DROP\s+DATABASE|ALTER\s+TABLE\s+\S+\s+DROP\s+COLUMN)\b/i.exec(ctx.masked);
        return m ? { pos: ctx.masked.indexOf(m[0]), len: m[0].length } : false;
      }
    },
    {
      id: "DBA-12",
      sev: "info",
      title: "ON 조건 없는 JOIN — 카티션 곱 위험",
      why: "JOIN 뒤에 ON/USING 이 없으면 조건 없는 곱집합이 됩니다. CROSS JOIN 을 의도한 게 아니라면 결과 행 수가 폭발합니다.",
      fix: "-- 조인 조건을 명시한다\nFROM orders AS o\nJOIN users AS u\n  ON u.id = o.user_id",
      post: "/posts/2026-12-11-stats-join-cost-model/",
      test: function (ctx) {
        var re = /\bJOIN\s+[A-Za-z_"`\[\].]+(?:\s+(?:AS\s+)?[A-Za-z_][\w]*)?\s*(?=\bJOIN\b|\bWHERE\b|\bGROUP\b|\bORDER\b|\bHAVING\b|\bLIMIT\b|\)|;|$)/gi;
        var m = re.exec(ctx.masked);
        if (!m) return false;
        if (/\bCROSS\s+JOIN\b/i.test(m[0])) return false;
        return { pos: ctx.masked.indexOf(m[0]), len: m[0].length };
      }
    },
    {
      id: "DBA-13",
      sev: "info",
      title: "SELECT 절 안의 스칼라 서브쿼리 — 행마다 한 번씩",
      why: "SELECT 목록의 서브쿼리는 결과 행 수만큼 반복 실행됩니다. 1만 행이면 1만 번 조회입니다. LEFT JOIN + GROUP BY 또는 LATERAL 로 한 번에 모으는 편이 낫습니다.",
      fix: "-- ✗ SELECT o.id, (SELECT COUNT(*) FROM items i WHERE i.order_id = o.id)\n-- ✓ 집계를 먼저 만들어 조인\nSELECT\n  o.id,\n  COALESCE(s.cnt, 0) AS item_count\nFROM orders AS o\nLEFT JOIN (\n  SELECT order_id, COUNT(*) AS cnt\n  FROM items\n  GROUP BY order_id\n) AS s\n  ON s.order_id = o.id",
      post: "/posts/2026-12-11-stats-join-cost-model/",
      test: function (ctx) {
        /* SELECT 목록(SELECT … FROM 사이)에만 해당한다. WHERE … IN (SELECT) 는 제외 */
        var m = /\bSELECT\b([\s\S]*?)\bFROM\b/i.exec(ctx.masked);
        if (!m) return false;
        var list = m[1];
        var idx = list.search(/\(\s*SELECT\b/i);
        if (idx < 0) return false;
        var pos = m.index + m[0].indexOf(list) + idx;
        return { pos: pos, len: 8 };
      }
    },
    {
      id: "DBA-14",
      sev: "info",
      title: "WHERE 의 OR — 인덱스 두 개를 못 합칩니다",
      why: "OR 로 이어진 조건은 옵티마이저가 인덱스 두 개를 합치는(bitmap or) 경우도 있지만, 대개는 한쪽만 타거나 전체 스캔이 됩니다. 값이 겹치지 않으면 UNION ALL 이 예측 가능합니다.",
      fix: "-- ✗ WHERE status = 'PAID' OR status = 'PAID_OLD'\n-- ✓ IN 으로 묶거나\nWHERE status IN ('PAID', 'PAID_OLD')\n-- ✓ 서로 다른 컬럼이면 UNION ALL\nSELECT ... WHERE a = 1\nUNION ALL\nSELECT ... WHERE b = 2",
      post: "/posts/2026-12-11-ai-sql-review-guardrails/",
      test: function (ctx) {
        var where = /\bWHERE\b([\s\S]*?)(?=\bGROUP\s+BY\b|\bORDER\s+BY\b|\bHAVING\b|\bLIMIT\b|\bRETURNING\b|$)/i.exec(ctx.masked);
        if (!where) return false;
        var m = /\bOR\b/i.exec(where[1]);
        return m ? { pos: where.index + 5 + m.index, len: 2 } : false;
      }
    },
    {
      id: "DBA-15",
      sev: "info",
      title: "FOR UPDATE — 잠금 범위를 확인하세요",
      why: "SELECT … FOR UPDATE 는 읽은 행을 커밋까지 잠급니다. 조건이 넓으면 다른 세션이 그 구간에 못 들어와 대기가 쌓이고, 인덱스가 없으면 스캔한 범위 전체에 락이 걸립니다(InnoDB).",
      fix: "-- 조건과 LIMIT 을 좁히고, 대기 정책을 명시한다\nSELECT *\nFROM jobs\nWHERE status = 'READY'\nORDER BY id\nLIMIT 1\nFOR UPDATE SKIP LOCKED;",
      post: "/posts/2026-12-11-innodb-gap-lock-deadlock/",
      test: function (ctx) {
        var m = /\bFOR\s+UPDATE\b/i.exec(ctx.masked);
        return m ? { pos: ctx.masked.indexOf(m[0]), len: m[0].length } : false;
      }
    }
  ];

  var SEV_ORDER = { critical: 0, warn: 1, info: 2 };
  var SEV_LABEL = { critical: "치명", warn: "경고", info: "참고" };

  function splitStatements(sql) {
    var masked = stripAll(sql);
    var parts = [];
    var start = 0;
    for (var i = 0; i < masked.length; i++) {
      if (masked.charAt(i) === ";") {
        parts.push({ start: start, end: i });
        start = i + 1;
      }
    }
    if (start < masked.length) parts.push({ start: start, end: masked.length });
    /* 앞뒤 공백만 있는 조각 제거 */
    return parts.filter(function (p) {
      return masked.slice(p.start, p.end).trim().length > 0;
    }).map(function (p) {
      return { start: p.start, end: p.end };
    });
  }

  function firstKeyword(text) {
    var m = /\b(WITH|SELECT|INSERT|UPDATE|DELETE|CREATE|ALTER|DROP|TRUNCATE|GRANT|REVOKE|EXPLAIN|ANALYZE|VACUUM|BEGIN|COMMIT|ROLLBACK)\b/i.exec(text);
    return m ? m[1].toUpperCase() : "OTHER";
  }

  function diagnose(sql) {
    var result = {
      ok: true,
      statements: 0,
      grade: "A",
      gradeText: "특별한 위험 패턴이 없습니다",
      counts: { critical: 0, warn: 0, info: 0 },
      items: [],
      checks: [],
      bytes: sql ? sql.length : 0
    };
    if (!sql || !sql.trim()) {
      result.ok = false;
      return result;
    }

    var lineOf = lineIndex(sql);
    var fullMasked = stripAll(sql);
    var fullKeepStr = stripComments(sql);
    var stmts = splitStatements(sql);
    result.statements = stmts.length;

    stmts.forEach(function (st) {
      var raw = sql.slice(st.start, st.end);
      var maskedStmt = fullMasked.slice(st.start, st.end);
      var ctx = {
        kind: firstKeyword(maskedStmt),
        masked: maskedStmt,
        keepStr: fullKeepStr.slice(st.start, st.end),
        keepComment: fullKeepStr.slice(st.start, st.end)
      };
      RULES.forEach(function (rule) {
        var hit;
        try {
          hit = rule.test(ctx);
        } catch (e) {
          hit = false;
        }
        if (!hit) return;
        var pos = st.start + (hit && typeof hit === "object" ? hit.pos || 0 : 0);
        var it = {
          id: rule.id,
          sev: rule.sev,
          title: rule.title,
          why: rule.why,
          fix: rule.fix,
          post: rule.post,
          line: lineOf(Math.min(pos, sql.length - 1)),
          sample: snippet(sql, pos, hit && hit.len)
        };
        result.items.push(it);
      });
      /* 문장 종류별 체크리스트 */
      if (ctx.kind === "UPDATE" || ctx.kind === "DELETE") {
        result.checks.push(
          ctx.kind + " 문: 같은 WHERE 로 COUNT(*) 먼저 · 트랜잭션 안에서 · 청크로 나누기 · 실행 계획 확인"
        );
      } else if (ctx.kind === "SELECT") {
        result.checks.push("SELECT 문: 실행 계획(EXPLAIN)에서 Seq Scan/Full Scan 여부와 rows 추정 확인");
      } else if (ctx.kind === "CREATE" || ctx.kind === "ALTER" || ctx.kind === "DROP" || ctx.kind === "TRUNCATE") {
        result.checks.push(ctx.kind + " 문: DDL 락 대기·의존 객체·백업 시점 확인 (운영 시간대 회피)");
      }
    });

    result.items.sort(function (a, b) {
      var d = SEV_ORDER[a.sev] - SEV_ORDER[b.sev];
      if (d !== 0) return d;
      return a.line - b.line;
    });
    result.items.forEach(function (it) {
      result.counts[it.sev]++;
    });

    if (result.counts.critical > 0) {
      result.grade = "D";
      result.gradeText = "치명 패턴 " + result.counts.critical + "건 — 그대로 실행하면 안 됩니다";
    } else if (result.counts.warn >= 3) {
      result.grade = "C";
      result.gradeText = "경고 " + result.counts.warn + "건 — 실행 전에 고칠 것을 권합니다";
    } else if (result.counts.warn >= 1) {
      result.grade = "B";
      result.gradeText = "경고 " + result.counts.warn + "건 — 확인 후 실행하세요";
    } else if (result.counts.info > 0) {
      result.grade = "A";
      result.gradeText = "치명·경고 없음 · 참고 " + result.counts.info + "건";
    } else {
      result.grade = "A";
      result.gradeText = "검출된 위험 패턴이 없습니다";
    }
    return result;
  }

  window.MiniDataSQL = {
    tokenize: tokenize,
    mergePhrases: mergePhrases,
    format: formatSQL,
    diagnose: diagnose,
    rules: RULES
  };

  /* ────────────────────────────────────────────────────────────
   * 4. 화면
   * ──────────────────────────────────────────────────────────── */

  function $(id) {
    return document.getElementById(id);
  }

  function escapeHTML(s) {
    return String(s)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function copyText(text, btn) {
    var done = function () {
      if (!btn) return;
      var old = btn.getAttribute("data-label") || btn.textContent;
      btn.setAttribute("data-label", old);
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

  var SAMPLE = [
    "-- 주문 목록: 2026-12-15 점검용",
    "select * from orders o, users u",
    " where UPPER(u.email) like '%@GMAIL.COM'",
    " and o.user_id = u.id",
    " and o.created_at >= '2026-01-01'",
    " and o.status = 'PAID' or o.status = 'paid'",
    "order by o.created_at desc limit 100;",
    "",
    "UPDATE orders SET status = 'CANCELLED' WHERE order_no = 20261215;",
    "",
    "delete from order_items",
    " where order_id in (select id from orders where status = 'DELETED');"
  ].join("\n");

  function init() {
    var input = $("sql-in");
    if (!input) return;
    var fmtOut = $("fmt-out");
    var fmtWrap = $("fmt-wrap");
    var diagOut = $("diag-out");
    var stat = $("sql-stat");
    var dialect = $("dialect");
    var btnFormat = $("btn-format");
    var btnDiag = $("btn-diag");
    var btnSample = $("btn-sample");
    var btnClear = $("btn-clear");
    var btnCopy = $("btn-copy");

    var timer = null;

    function renderDiag(res) {
      if (!res.ok) {
        diagOut.innerHTML = '<div class="res-empty">SQL 을 붙여넣으면 여기에 진단 결과가 나옵니다.<br>입력은 브라우저 밖으로 나가지 않습니다.</div>';
        if (stat) stat.textContent = "";
        return;
      }
      var html = "";
      html += '<div class="score">';
      html += '<div class="grade g-' + res.grade.toLowerCase() + '">' + res.grade + "</div>";
      html += '<div class="score-text"><b>' + escapeHTML(res.gradeText) + "</b>";
      html += "<span>" + res.statements + "개 문장 · " + res.bytes.toLocaleString() + "자 검사</span></div></div>";
      html += '<div class="counts">';
      html += '<span class="sev sev-critical">치명 ' + res.counts.critical + "</span>";
      html += '<span class="sev sev-warn">경고 ' + res.counts.warn + "</span>";
      html += '<span class="sev sev-info">참고 ' + res.counts.info + "</span>";
      html += "</div>";

      if (res.items.length === 0) {
        html += '<div class="res-empty" style="margin-top:14px">검출된 위험 패턴이 없습니다. 다만 진단기는 정적 패턴 검사라, 실행 계획(EXPLAIN) 확인은 따로 하세요.</div>';
      } else {
        html += '<div class="diags">';
        res.items.forEach(function (it) {
          html += '<article class="diag c-' + it.sev + '">';
          html += '<div class="diag-top">';
          html += '<span class="sev sev-' + it.sev + '">' + SEV_LABEL[it.sev] + "</span>";
          html += "<h3>" + escapeHTML(it.title) + "</h3>";
          html += '<span class="diag-rule">' + it.id + " · " + it.line + "행</span>";
          html += "</div>";
          html += "<p>" + escapeHTML(it.why) + "</p>";
          html += '<div><span class="line-tag">' + escapeHTML(it.sample) + "</span></div>";
          html += '<div class="fix"><span>이렇게 바꾸세요</span><pre class="code">' + escapeHTML(it.fix) + "</pre></div>";
          if (it.post) {
            html += '<p class="more">→ <a href="' + it.post + '">관련 실측 글 보기</a></p>';
          }
          html += "</article>";
        });
        html += "</div>";
      }

      if (res.checks.length) {
        html += '<div class="note" style="margin-top:14px"><b>실행 전 체크리스트</b><ul style="margin:8px 0 0;padding-left:18px">';
        res.checks.forEach(function (c) {
          html += "<li>" + escapeHTML(c) + "</li>";
        });
        html += "</ul></div>";
      }
      diagOut.innerHTML = html;
    }

    function runFormat() {
      var sql = input.value;
      if (!sql.trim()) {
        fmtWrap.hidden = true;
        return;
      }
      var out = formatSQL(sql, { uppercase: true });
      if (!out) {
        fmtWrap.hidden = true;
        return;
      }
      fmtOut.textContent = out;
      fmtWrap.hidden = false;
    }

    function runDiag() {
      var res;
      try {
        res = diagnose(input.value);
      } catch (e) {
        diagOut.innerHTML = '<div class="res-empty">진단 중 오류가 있었습니다: ' + escapeHTML(e.message) + "</div>";
        return;
      }
      renderDiag(res);
    }

    function runAll() {
      runFormat();
      runDiag();
    }

    function schedule() {
      clearTimeout(timer);
      timer = setTimeout(runDiag, 450);
    }

    input.addEventListener("input", schedule);
    input.addEventListener("keydown", function (e) {
      if ((e.metaKey || e.ctrlKey) && e.key === "Enter") {
        e.preventDefault();
        runAll();
      }
      /* Tab 은 들여쓰기 */
      if (e.key === "Tab" && !e.shiftKey) {
        e.preventDefault();
        var s = input.selectionStart;
        var t = input.selectionEnd;
        input.value = input.value.slice(0, s) + "  " + input.value.slice(t);
        input.selectionStart = input.selectionEnd = s + 2;
      }
    });

    if (btnFormat) btnFormat.addEventListener("click", runFormat);
    if (btnDiag) btnDiag.addEventListener("click", runAll);
    if (btnSample)
      btnSample.addEventListener("click", function () {
        input.value = SAMPLE;
        runAll();
        input.focus();
      });
    if (btnClear)
      btnClear.addEventListener("click", function () {
        input.value = "";
        fmtWrap.hidden = true;
        renderDiag({ ok: false });
        input.focus();
      });
    if (btnCopy)
      btnCopy.addEventListener("click", function () {
        copyText(fmtOut.textContent || "", btnCopy);
      });
    if (dialect)
      dialect.addEventListener("change", function () {
        runFormat();
      });

    /* 처음 열면 예시로 바로 보여 준다 */
    if (!input.value.trim()) {
      input.value = SAMPLE;
    }
    runAll();
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();
