/* 미니데이터 — 복합 인덱스 컬럼 순서 추천기 (/tools/index-advisor/)
 * SQL 의 WHERE · JOIN · ORDER BY 를 정적으로 뜯어 복합 인덱스의 열 순서를 제안한다.
 * 서버로 아무것도 보내지 않고 브라우저에서만 계산한다.
 * 테스트용으로 window.MiniDataIndex.analyze(sql) 를 노출한다.
 */
(function () {
  "use strict";

  var MAX_COLS = 4;
  var KEYWORDS = {
    where: 1, join: 1, inner: 1, left: 1, right: 1, full: 1, cross: 1, outer: 1,
    on: 1, group: 1, order: 1, limit: 1, offset: 1, returning: 1, union: 1,
    having: 1, window: 1, for: 1, fetch: 1, set: 1, values: 1, as: 1
  };

  /* ── 문자열 정리 ─────────────────────────────────────────────── */

  function stripComments(sql) {
    var out = "", i = 0, n = sql.length;
    while (i < n) {
      var c = sql[i], d = sql[i + 1];
      if (c === "-" && d === "-") {
        while (i < n && sql[i] !== "\n") i++;
        out += " ";
        continue;
      }
      if (c === "/" && d === "*") {
        i += 2;
        while (i < n && !(sql[i] === "*" && sql[i + 1] === "/")) i++;
        i += 2;
        out += " ";
        continue;
      }
      if (c === "'") {
        var j = i + 1;
        while (j < n) {
          if (sql[j] === "'" && sql[j + 1] === "'") { j += 2; continue; }
          if (sql[j] === "'") { j++; break; }
          j++;
        }
        out += sql.slice(i, j);
        i = j;
        continue;
      }
      out += c;
      i++;
    }
    return out;
  }

  /* 문자열 리터럴을 § 로 바꿔 값이 컬럼처럼 보이지 않게 한다. */
  function maskStrings(sql) {
    var out = "", i = 0, n = sql.length;
    while (i < n) {
      if (sql[i] === "'") {
        var j = i + 1;
        while (j < n) {
          if (sql[j] === "'" && sql[j + 1] === "'") { j += 2; continue; }
          if (sql[j] === "'") { j++; break; }
          j++;
        }
        out += "'§'";
        i = j;
        continue;
      }
      out += sql[i];
      i++;
    }
    return out;
  }

  function norm(s) { return (s || "").replace(/\s+/g, " ").trim(); }
  function low(s) { return (s || "").toLowerCase(); }
  function unquote(s) { return (s || "").replace(/"/g, "").trim(); }

  /* ── AND / OR 분해 (따옴표·괄호·BETWEEN 보호) ──────────────────── */

  function splitConj(s) {
    var out = [], buf = "", depth = 0, between = false, i = 0, n = s.length;
    while (i < n) {
      var ch = s[i];
      if (ch === "(") { depth++; buf += ch; i++; continue; }
      if (ch === ")") { depth = Math.max(0, depth - 1); buf += ch; i++; continue; }
      if (ch === "'") {
        var j = i + 1;
        while (j < n) {
          if (s[j] === "'" && s[j + 1] === "'") { j += 2; continue; }
          if (s[j] === "'") { j++; break; }
          j++;
        }
        buf += s.slice(i, j);
        i = j;
        continue;
      }
      if (depth === 0 && /[A-Za-z_]/.test(ch) && !/[\w$]/.test(s[i - 1] || "")) {
        var w = /^[A-Za-z_][\w$]*/.exec(s.slice(i));
        var lw = low(w[0]);
        if (lw === "between") {
          between = true;
        } else if (lw === "and" && between) {
          between = false;
        } else if (lw === "and" || lw === "or") {
          out.push({ text: buf, conj: lw });
          buf = "";
          i += w[0].length;
          continue;
        }
        buf += w[0];
        i += w[0].length;
        continue;
      }
      buf += ch;
      i++;
    }
    out.push({ text: buf, conj: null });
    return out
      .map(function (p) { return { text: norm(p.text), conj: p.conj }; })
      .filter(function (p) { return p.text; });
  }

  function splitTop(s, sep) {
    var out = [], buf = "", depth = 0, i = 0, n = (s || "").length;
    while (i < n) {
      var ch = s[i];
      if (ch === "(") depth++;
      else if (ch === ")") depth = Math.max(0, depth - 1);
      if (ch === sep && depth === 0) { out.push(buf); buf = ""; i++; continue; }
      buf += ch;
      i++;
    }
    if (norm(buf)) out.push(buf);
    return out.map(norm).filter(Boolean);
  }

  function stripParens(s) {
    var t = (s || "").trim();
    for (var k = 0; k < 4; k++) {
      if (t[0] !== "(" || t[t.length - 1] !== ")") break;
      var depth = 0, ok = true;
      for (var i = 0; i < t.length; i++) {
        if (t[i] === "(") depth++;
        else if (t[i] === ")") { depth--; if (depth === 0 && i !== t.length - 1) { ok = false; break; } }
      }
      if (!ok) break;
      t = t.slice(1, -1).trim();
    }
    return t;
  }

  /* ── 컬럼 참조 해석 ──────────────────────────────────────────── */

  function parseRef(text, ctx) {
    var s = unquote(stripParens(norm(text)));
    var m = /^([A-Za-z_][\w$]*)\s*\.\s*([A-Za-z_][\w$]*)$/.exec(s);
    if (m) {
      var first = low(m[1]), second = m[2];
      if (ctx.aliases[first]) return { table: ctx.aliases[first], col: second, qual: m[1], expr: false };
      if (ctx.tables[first]) return { table: first, col: second, qual: m[1], expr: false };
      return { table: null, col: second, qual: m[1], expr: false };
    }
    m = /^([A-Za-z_][\w$]*)$/.exec(s);
    if (m && !KEYWORDS[low(m[1])]) {
      return { table: ctx.mainTable, col: m[1], qual: null, expr: false };
    }
    return null;
  }

  /* 함수·캐스트·산술로 감싼 좌변에서 안쪽 컬럼을 뽑아 준다. */
  function expressionInner(text, ctx) {
    var s = norm(text);
    var m = /\(\s*([^()]*)\s*\)/.exec(s);
    if (m) {
      var args = splitTop(m[1], ",");
      for (var i = 0; i < args.length; i++) {
        if (parseRef(args[i], ctx)) return args[i];
      }
    }
    var cast = norm(s.split("::")[0]);
    var arith = norm(cast.split(/[+\-*\/%]/)[0]);
    return arith || null;
  }

  function looksExpression(left) {
    var s = norm(left);
    if (/::/.test(s)) return true;
    if (/\(/.test(s) || /\)/.test(s)) return true;
    if (/[\w$")\s]\s*[+\-*\/%]\s*[\w$"(]/.test(s)) return true;
    if (/\b(case|coalesce|concat|lower|upper|trim|substr|substring|cast|to_char|to_date|date_trunc|extract|abs|round|nullif)\b/i.test(s)) return true;
    return false;
  }

  /* ── 조건 하나 분류 ──────────────────────────────────────────── */

  function cond(raw, ctx, conj) {
    var t = stripParens(norm(raw));
    var base = { raw: norm(raw), conj: conj || "and", table: null, col: null, kind: "skip", usable: false, why: "", label: "", ctx: ctx };
    if (!t) return null;

    var m;
    if ((m = /^not\s+(.+)$/i.exec(t))) return finish(base, null, "skip", "NOT 조건", "NOT 은 인덱스 범위 탐색에 쓰이지 않습니다(결과를 뒤집는 필터).");
    if ((m = /^(.+?)\s+between\s+(.+)$/i.exec(t))) {
      return finish(base, m[1], "range", "범위(BETWEEN)", "BETWEEN 은 범위 스캔입니다. 복합 인덱스에서는 범위 열 뒤의 열이 범위를 좁히지 못합니다.");
    }
    if ((m = /^(.+?)\s+is\s+(not\s+)?null$/i.exec(t))) {
      if (m[2]) return finish(base, m[1], "skip", "IS NOT NULL", "IS NOT NULL 은 대부분의 행이 해당해 범위 탐색 이득이 거의 없습니다.");
      return finish(base, m[1], "eq", "IS NULL", "IS NULL 은 등호처럼 인덱스로 찾을 수 있습니다. 다만 NULL 이 적으면 선택도가 낮습니다.");
    }
    if ((m = /^(.+?)\s+(not\s+)?in\s*\(/i.exec(t))) {
      if (m[2]) return finish(base, m[1], "skip", "NOT IN", "NOT IN 은 인덱스 범위로 바꿀 수 없고, 목록에 NULL 이 있으면 결과가 0건이 됩니다.");
      return finish(base, m[1], "eq", "IN 목록", "IN 은 등호 여러 개를 한 번에 훑는 것과 같아 앞자리 열로 쓰면 유리합니다(값이 아주 많으면 범위 스캔에 가까워집니다).");
    }
    if ((m = /^(.+?)\s+(not\s+)?(i?like)\s+'([^']*)'/i.exec(t))) {
      var pat = m[4];
      if (m[2]) return finish(base, m[1], "skip", "NOT LIKE", "NOT LIKE 는 인덱스 범위를 못 씁니다.");
      if (pat.charAt(0) === "%" || pat.charAt(0) === "_") {
        return finish(base, m[1], "skip", "LIKE '%…'", "앞이 열린 패턴은 B-Tree 인덱스가 범위를 못 잡습니다. pg_trgm GIN 이나 전문검색(FTS)으로 바꾸세요.");
      }
      return finish(base, m[1], "range", "접두 LIKE", "접두 일치(LIKE 'abc%')는 범위 스캔입니다. PostgreSQL 은 로캘이 C 가 아니면 text_pattern_ops 인덱스가 필요합니다.");
    }
    if ((m = /^(.+?)\s*(<=|>=|<>|!=|=|<|>)\s*(.+)$/i.exec(t))) {
      var left = m[1], op = m[2], right = m[3];
      var rightRef = parseRef(right, ctx);
      var joinish = rightRef && rightRef.qual && rightRef.table && rightRef.table !== ctx.mainTable;
      if (looksExpression(left)) {
        var inner = expressionInner(left, ctx);
        var rec = finish(base, inner, "skip", "좌변 가공", "컬럼을 함수·캐스트·산술로 가공하면 인덱스가 그 컬럼의 통계를 못 씁니다. 조건을 원형으로 바꾸거나 표현식 인덱스를 만드세요.");
        if (rec && inner) rec.exprRaw = norm(left);
        return rec;
      }
      var kind, label, why;
      if (op === "=") {
        if (joinish) { kind = "join"; label = "조인 등호"; why = "조인 열입니다. 안쪽에서 반복 조회되는 쪽에 인덱스가 필요합니다."; }
        else { kind = "eq"; label = "등호(=)"; why = "등호 조건은 복합 인덱스 앞자리에 두면 뒤 열까지 정렬된 범위로 좁힙니다."; }
      } else if (op === "<>" || op === "!=") {
        return finish(base, left, "skip", "부정 비교(≠)", "≠ 는 대부분의 행이 해당할 수 있어 인덱스 범위 탐색 이득이 거의 없습니다.");
      } else {
        kind = "range"; label = "범위(" + op + ")"; why = "범위 조건은 복합 인덱스에서 등호 열 뒤에 한 개만 효율이 있습니다.";
      }
      var r = finish(base, left, kind, label, why);
      if (r && joinish) {
        r.pair = { left: r.col, leftTable: r.table, right: rightRef.col, rightTable: rightRef.table };
      }
      return r;
    }
    return finish(base, expressionInner(t, ctx), "skip", "해석하지 못한 조건", "이 도구는 단순 비교·IN·LIKE·BETWEEN·IS NULL 형태만 해석합니다.");
  }

  function finish(base, leftText, kind, label, why) {
    var ref = leftText ? parseRef(leftText, base.ctx) : null;
    var out = {
      raw: base.raw,
      conj: base.conj,
      kind: kind,
      label: label,
      why: why,
      usable: kind === "eq" || kind === "range" || kind === "join",
      table: ref ? ref.table : null,
      col: ref ? ref.col : null,
      expr: ref ? ref.expr : false
    };
    return out;
  }

  /* ── 본문 파싱 ───────────────────────────────────────────────── */

  function cut(s, from, stops) {
    var best = s.length;
    for (var i = 0; i < stops.length; i++) {
      var re = new RegExp("\\b" + stops[i] + "\\b", "ig");
      re.lastIndex = from;
      var m = re.exec(s);
      if (m && m.index > from && m.index < best) best = m.index;
    }
    return s.slice(from, best);
  }

  function analyze(sql) {
    var clean = stripComments(sql || "");
    var plain = clean;  /* 리터럴을 지우지 않는다 — LIKE 패턴·표시값을 그대로 쓴다 */
    var stmtM = /\b(select|update|delete|insert)\b/i.exec(plain);
    var stmt = stmtM ? low(stmtM[1]) : "";
    var ctx = { aliases: {}, tables: {}, mainTable: null };

    var mainM = /\bfrom\s+([A-Za-z_"][\w$."]*)(?:\s+(?:as\s+)?([A-Za-z_][\w$]*))?/i.exec(plain);
    if (!mainM && stmt === "update") {
      mainM = /\bupdate\s+([A-Za-z_"][\w$."]*)(?:\s+(?:as\s+)?([A-Za-z_][\w$]*))?/i.exec(plain);
    }
    if (!mainM && stmt === "delete") {
      mainM = /\bfrom\s+([A-Za-z_"][\w$."]*)(?:\s+(?:as\s+)?([A-Za-z_][\w$]*))?/i.exec(plain);
    }

    var res = {
      ok: false,
      stmt: stmt,
      sql: norm(clean),
      mainTable: null,
      alias: null,
      joins: [],
      conds: [],
      orderBy: [],
      columns: [],
      picks: { eq: [], range: [], order: [], skip: [] },
      primary: null,
      alternatives: [],
      extraIndexes: [],
      warnings: [],
      stats: { total: 0, usable: 0, unusable: 0, joins: 0 }
    };

    if (!mainM) {
      res.message = "FROM 절에서 테이블을 찾지 못했습니다. SELECT … FROM 테이블 WHERE … 형태로 붙여넣어 주세요.";
      return res;
    }

    var mainRaw = unquote(mainM[1]);
    var mainTable = low(mainRaw.split(".").pop());
    var mainAlias = mainM[2] && !KEYWORDS[low(mainM[2])] ? low(mainM[2]) : null;
    ctx.mainTable = mainTable;
    ctx.tables[mainTable] = true;
    if (mainRaw.indexOf(".") > -1) ctx.tables[low(mainRaw)] = true;
    if (mainAlias) ctx.aliases[mainAlias] = mainTable;
    res.mainTable = mainTable;
    res.alias = mainAlias;

    /* JOIN */
    var joinRe = /\b(?:(inner|left|right|full|cross)\s+)?(?:outer\s+)?join\s+([A-Za-z_"][\w$."]*)(?:\s+(?:as\s+)?([A-Za-z_][\w$]*))?/gi;
    var jm;
    while ((jm = joinRe.exec(plain))) {
      var jtRaw = unquote(jm[2]);
      var jt = low(jtRaw.split(".").pop());
      var rawAlias = jm[3];
      var aliasOk = !!(rawAlias && !KEYWORDS[low(rawAlias)]);
      var ja = aliasOk ? low(rawAlias) : null;
      ctx.tables[jt] = true;
      if (ja) ctx.aliases[ja] = jt;
      /* 정규식이 ON·WHERE 같은 키워드를 별칭으로 삼킨 경우 그만큼 되돌린다 */
      var after = jm.index + jm[0].length - (rawAlias && !aliasOk ? rawAlias.length : 0);
      var onMatch = /\bon\b/i.exec(plain.slice(after, after + 400));
      var condText = "";
      if (onMatch) {
        var onStart = after + onMatch.index + onMatch[0].length;
        condText = cut(plain, onStart, ["inner", "left", "right", "full", "cross", "join", "where", "group", "order", "limit", "offset", "having", "union", "window", "returning"]);
      }
      res.joins.push({
        type: low(jm[1] || "inner"),
        table: jt,
        alias: ja,
        cond: norm(condText),
        pairs: []
      });
      var parts = splitConj(condText);
      for (var pi = 0; pi < parts.length; pi++) {
        var pm = /^(.+?)\s*=\s*(.+)$/.exec(stripParens(parts[pi].text));
        if (!pm) continue;
        var a = parseRef(pm[1], ctx), b = parseRef(pm[2], ctx);
        if (a && b && a.col && b.col) res.joins[res.joins.length - 1].pairs.push({ a: a, b: b });
      }
    }

    /* WHERE */
    var whereText = "";
    var wM = /\bwhere\b/i.exec(plain);
    if (wM) {
      whereText = cut(plain, wM.index + wM[0].length, ["group", "order", "limit", "offset", "returning", "union", "window", "having", "for"]);
      var parts2 = splitConj(whereText);
      for (var ci = 0; ci < parts2.length; ci++) {
        var c = cond(parts2[ci].text, ctx, parts2[ci].conj);
        if (c) res.conds.push(c);
        if (parts2[ci].conj === "or") {
          res.warnings.push({ level: "warn", title: "WHERE 에 OR 가 있습니다", text: "OR 로 묶인 조건은 한 인덱스의 범위로 합쳐지지 않습니다. 조건별로 인덱스를 두고 BitmapOr 로 처리하거나, UNION ALL 로 나눠 각각 인덱스를 타게 하세요." });
        }
      }
    }

    /* ORDER BY */
    var oM = /\border\s+by\b/i.exec(plain);
    if (oM) {
      var oText = cut(plain, oM.index + oM[0].length, ["limit", "offset", "for", "fetch", "union", "returning"]);
      var items = splitTop(oText, ",");
      for (var oi = 0; oi < items.length; oi++) {
        var it = items[oi];
        var dirM = /\s+(asc|desc)\b/i.exec(it);
        var nullsM = /\s+nulls\s+(first|last)\b/i.exec(it);
        var exprText = norm(it.replace(/\s+(asc|desc)\b/i, "").replace(/\s+nulls\s+(first|last)\b/i, ""));
        var ref = looksExpression(exprText) ? null : parseRef(exprText, ctx);
        res.orderBy.push({
          raw: it,
          table: ref ? ref.table : null,
          col: ref ? ref.col : null,
          dir: dirM ? low(dirM[1]) : "asc",
          nulls: nullsM ? low(nullsM[1]) : null,
          expr: !ref,
          exprRaw: ref ? null : exprText
        });
      }
      var mixed = {}, hasDesc = res.orderBy.some(function (o) { return o.dir === "desc"; });
      var hasAsc = res.orderBy.some(function (o) { return o.dir === "asc"; });
      if (hasDesc && hasAsc) {
        res.warnings.push({ level: "info", title: "ORDER BY 에 ASC·DESC 가 섞여 있습니다", text: "섞인 방향은 CREATE INDEX … (a ASC, b DESC) 처럼 방향을 명시해야 정렬을 대체합니다. PostgreSQL 은 방향을 뒤집으면 역순 스캔이 되지만, 섞이면 안 됩니다." });
      }
      if (res.orderBy.some(function (o) { return o.expr; })) {
        res.warnings.push({ level: "warn", title: "ORDER BY 가 함수·표현식입니다", text: "ORDER BY lower(name) 같은 표현식은 표현식 인덱스로만 정렬을 대체합니다. CREATE INDEX … ON t (lower(name))." });
      }
      void mixed;
    }

    /* 컬럼 집계 */
    var byKey = {};
    function addCol(ref, role, cond) {
      if (!ref || !ref.col) return null;
      var table = ref.table || mainTable;
      var key = table + "." + low(ref.col);
      var c = byKey[key];
      if (!c) {
        c = byKey[key] = { table: table, col: ref.col, roles: {}, conds: [], order: null };
      }
      if (role && !c.roles[role]) c.roles[role] = true;
      if (cond) c.conds.push(cond.raw);
      return c;
    }
    res.conds.forEach(function (c) {
      if (!c.col) return;
      var role = c.kind === "eq" ? "eq" : c.kind === "range" ? "range" : c.kind === "join" ? "join" : "skip";
      addCol({ table: c.table, col: c.col }, role, c);
    });
    res.orderBy.forEach(function (o) {
      if (o.expr) return;
      var ref = { table: o.table, col: o.col };
      var c = addCol(ref, "order", null);
      if (c && !c.order) c.order = o;
    });
    res.columns = Object.keys(byKey).map(function (k) { return byKey[k]; });

    /* 제안 만들기 */
    var mainEq = res.columns.filter(function (c) { return c.table === mainTable && (c.roles.eq || c.roles.join); });
    var mainRange = res.columns.filter(function (c) { return c.table === mainTable && c.roles.range; });
    var mainOrder = res.columns.filter(function (c) {
      return c.table === mainTable && c.roles.order && !c.roles.eq && !c.roles.range && !c.roles.join;
    });
    var mainSkip = res.conds.filter(function (c) { return c.table === mainTable && !c.usable && c.col; });

    res.picks.eq = mainEq.map(function (c) { return c.col; });
    res.picks.range = mainRange.map(function (c) { return c.col; });
    res.picks.order = mainOrder.map(function (c) { return c.col; });
    res.picks.skip = mainSkip.filter(function (c, i, arr) {
      return arr.findIndex(function (x) { return x.col === c.col; }) === i;
    }).map(function (c) { return c.col; });

    var includeCols = selectColumns(plain, ctx, mainTable);

    function indexName(table, cols) {
      return "idx_" + table + "_" + cols.map(function (c) { return low(c).replace(/[^a-z0-9]+/g, "_"); }).join("_");
    }
    function ddl(table, cols, include, opts) {
      if (!cols.length) return "";
      var s = "CREATE INDEX " + (opts && opts.unique ? "UNIQUE " : "") + indexName(table, cols) + "\n    ON " + table + " (" + cols.join(", ") + ")";
      if (include.length && include.length <= 4) s += "\n    INCLUDE (" + include.join(", ") + ")";
      s += ";";
      return s;
    }

    var primaryCols = mainEq.map(function (c) { return c.col; });
    var reasonMap = {};
    mainEq.forEach(function (c) {
      reasonMap[c.col] = c.roles.join
        ? "조인 등호 — 조인으로 반복 조회되는 값을 인덱스로 바로 찾습니다."
        : "등호 — 이 열로 먼저 좁히면 뒤 열이 정렬된 범위 안에서만 비교됩니다.";
    });
    var primaryRange = mainRange.slice(0, 1).map(function (c) { return c.col; });
    primaryRange.forEach(function (col) {
      reasonMap[col] = "범위 — 등호 열 뒤에 두면 마지막 범위 스캔 열로 쓰입니다. 범위 열은 하나만 이득입니다.";
    });

    if (primaryCols.length + primaryRange.length > 0) {
      var cols = primaryCols.concat(primaryRange);
      var include = includeCols.filter(function (c) { return cols.indexOf(c) === -1; }).slice(0, 3);
      res.primary = {
        label: "A안 · 필터 우선",
        table: mainTable,
        cols: cols,
        include: include,
        sql: ddl(mainTable, cols, include),
        why: cols.map(function (c) { return { col: c, text: reasonMap[c] || "정렬 열" }; })
      };
    }

    /* B안: 정렬 회피 */
    if (mainOrder.length && (mainEq.length || mainRange.length)) {
      var bCols = mainEq.map(function (c) { return c.col; }).concat(mainOrder.map(function (c) { return c.col; }));
      var bWhy = bCols.map(function (c) {
        return {
          col: c,
          text: mainEq.some(function (e) { return e.col === c; })
            ? "등호 — 앞자리를 고정해 정렬 열이 인덱스 순서대로 나오게 합니다."
            : "정렬 — 등호 열 뒤에 두면 Sort 노드 없이 순서대로 읽습니다."
        };
      });
      res.alternatives.push({
        label: "B안 · 정렬 회피",
        table: mainTable,
        cols: bCols,
        include: [],
        sql: ddl(mainTable, bCols, []),
        why: bWhy,
        tradeoff: mainRange.length
          ? "범위 조건(" + mainRange.map(function (c) { return c.col; }).join(", ") + ")은 인덱스 범위가 아니라 필터로 남습니다. 범위가 아주 좁을 때는 A안이, 결과가 많고 정렬 비용이 클 때는 B안이 유리합니다."
          : "정렬을 인덱스로 대체합니다. 정렬 열 앞에 등호 조건이 있어야 이 순서가 의미를 가집니다."
      });
    }

    /* C안: 커버링 */
    if (res.primary && include.length) {
      res.alternatives.push({
        label: "C안 · 커버링(INCLUDE)",
        table: mainTable,
        cols: res.primary.cols,
        include: include,
        sql: ddl(mainTable, res.primary.cols, include),
        why: res.primary.cols.map(function (c) { return { col: c, text: "A안과 같은 앞자리" } }).concat(
          include.map(function (c) { return { col: c, text: "SELECT 에서 꺼내는 열 — INCLUDE 에 넣으면 테이블 힙을 읽지 않습니다(Index Only Scan)." } })
        ),
        tradeoff: "INCLUDE 열은 정렬에 쓰이지 않고 인덱스 크기만 키웁니다. 갱신이 잦은 테이블이면 쓰기·VACUUM 비용을 확인하세요."
      });
    }

    /* 조인 대상 테이블: 조인 키 → 그 테이블의 필터 → 정렬 순으로 복합 인덱스 */
    var covered = {};
    res.joins.forEach(function (j) {
      var jt = j.table;
      var cols = [];
      j.pairs.forEach(function (p) {
        var side = p.a.table === jt ? p.a : p.b.table === jt ? p.b : null;
        if (side && low(side.col) !== "id" && cols.indexOf(side.col) === -1) cols.push(side.col);
      });
      res.conds.forEach(function (c) {
        if (c.table === jt && c.usable && c.kind !== "join" && c.col && cols.indexOf(c.col) === -1) cols.push(c.col);
      });
      res.orderBy.forEach(function (o) {
        if (!o.expr && o.table === jt && o.col && cols.indexOf(o.col) === -1) cols.push(o.col);
      });
      if (!cols.length) return;
      cols.slice(0, MAX_COLS).forEach(function (c) { covered[jt + "." + low(c)] = true; });
      res.extraIndexes.push({
        table: jt,
        col: cols.slice(0, MAX_COLS).join(", "),
        sql: ddl(jt, cols.slice(0, MAX_COLS), []),
        why: "조인 안쪽에서 이 테이블을 조인 키" + (cols.length > 1 ? " + 필터" : "") + "로 찾습니다. 조인 키를 앞에 두고, 그 뒤에 이 테이블의 필터·정렬 열을 붙입니다."
      });
    });

    /* 조인 열 단독 인덱스(아직 안 잡힌 열) */
    var seenPair = {};
    res.joins.forEach(function (j) {
      j.pairs.forEach(function (p) {
        [p.a, p.b].forEach(function (side, idx) {
          var other = idx === 0 ? p.b : p.a;
          if (!side.table) return;
          if (low(side.col) === "id") return;
          var key = side.table + "." + low(side.col);
          if (seenPair[key] || covered[key]) return;
          if (side.table === mainTable && res.primary && res.primary.cols.indexOf(side.col) > -1) return;
          seenPair[key] = true;
          res.extraIndexes.push({
            table: side.table,
            col: side.col,
            sql: ddl(side.table, [side.col], []),
            why: "조인 상대(" + (other.table || "?") + "." + other.col + ")에서 이 열로 반복 조회합니다. Nested Loop 이면 안쪽에서 매 행마다 스캔합니다."
          });
        });
      });
    });

    /* 경고 */
    if (mainEq.length > MAX_COLS) {
      res.warnings.push({ level: "warn", title: "등호 열이 " + mainEq.length + "개입니다", text: "복합 인덱스는 3~4열을 넘으면 쓰기 비용과 크기가 급격히 늘어납니다. 정말 자주 쓰는 조건만 남기고 나머지는 필터로 두세요." });
    }
    if (mainRange.length > 1) {
      res.warnings.push({ level: "info", title: "범위 조건이 " + mainRange.length + "개입니다", text: "복합 인덱스에서 범위는 한 열만 스캔 범위를 좁힙니다. 나머지 범위 열은 인덱스 필터(또는 힙 필터)로 남으므로, 선택도가 가장 좋은 하나만 인덱스에 넣습니다." });
    }
    if (res.picks.skip.length) {
      res.warnings.push({ level: "warn", title: "인덱스로 못 쓰는 조건이 있습니다", text: res.picks.skip.join(", ") + " — 좌변 가공·부정 비교·앞 열린 LIKE 는 범위 탐색이 안 됩니다. 조건을 원형으로 바꾸는 것이 먼저입니다." });
    }
    if (!mainEq.length && mainRange.length) {
      res.warnings.push({ level: "info", title: "등호 조건이 없습니다", text: "범위 조건만 있으면 인덱스는 그 열 하나로만 범위를 잡습니다. 앞에 등호 조건을 함께 쓰는 쿼리라면 그 열을 앞자리에 두세요." });
    }
    if (!res.conds.length && res.orderBy.length) {
      res.warnings.push({ level: "info", title: "WHERE 조건이 없습니다", text: "정렬만 있는 쿼리는 ORDER BY 열 인덱스가 정렬을 대체합니다. 다만 결과가 크면 정렬 인덱스보다 LIMIT·페이지 설계가 먼저입니다." });
    }
    if (/limit\s+\d+/i.test(plain) && res.primary && !res.alternatives.some(function (a) { return a.label.indexOf("정렬") > -1; })) {
      res.warnings.push({ level: "info", title: "LIMIT 이 있습니다", text: "LIMIT 은 정렬 열까지 인덱스에 있을 때 앞부분만 읽고 멈춥니다. 정렬 열을 인덱스에 넣는 편이 유리합니다." });
    }

    res.stats.total = res.conds.length;
    res.stats.usable = res.conds.filter(function (c) { return c.usable; }).length;
    res.stats.unusable = res.conds.filter(function (c) { return !c.usable; }).length;
    res.stats.joins = res.joins.length;
    res.ok = true;
    return res;
  }

  function selectColumns(plain, ctx, mainTable) {
    var selM = /\bselect\s+(?:distinct\s+)?([\s\S]*?)\bfrom\b/i.exec(plain);
    if (!selM) return [];
    var parts = splitTop(selM[1], ",");
    var out = [];
    parts.forEach(function (p) {
      var t = stripParens(norm(p).replace(/\s+as\s+[A-Za-z_][\w$]*$/i, ""));
      if (t === "*" || /\*/.test(t)) return;
      if (looksExpression(t)) return;
      var ref = parseRef(t, ctx);
      if (!ref || !ref.col) return;
      if ((ref.table || mainTable) !== mainTable) return;
      if (out.indexOf(ref.col) === -1) out.push(ref.col);
    });
    return out;
  }

  /* ── 화면 ────────────────────────────────────────────────────── */

  function $(id) { return document.getElementById(id); }
  function esc(s) {
    return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }

  var SAMPLE = [
    "SELECT o.id, o.created_at, o.amount, c.name",
    "FROM orders o",
    "JOIN customers c ON c.id = o.customer_id",
    "WHERE o.status = 'PAID'",
    "  AND o.created_at >= '2026-11-01'",
    "  AND upper(c.name) = 'KIM'",
    "  AND o.channel = 'APP'",
    "ORDER BY o.created_at DESC",
    "LIMIT 50;"
  ].join("\n");

  function render(res) {
    var out = $("ia-out");
    if (!res) {
      out.innerHTML = '<div class="res-empty">WHERE·JOIN·ORDER BY 가 들어 있는 SQL 을 붙여넣으면<br>복합 인덱스 열 순서를 제안합니다.</div>';
      return;
    }
    if (!res.ok) {
      out.innerHTML = '<div class="res-empty">' + esc(res.message) + "</div>";
      return;
    }

    var html = "";
    html += '<div class="stats">';
    html += '<div class="stat hero"><span>추천 인덱스</span><b>' + esc(res.mainTable) + " (" + esc((res.primary ? res.primary.cols : []).join(", ") || "—") + ")</b><small>등호 → 범위 → 정렬 순서</small></div>";
    html += '<div class="stat"><span>인덱스로 쓰는 조건</span><b>' + res.stats.usable + " / " + res.stats.total + "</b><small>나머지는 필터</small></div>";
    html += '<div class="stat"><span>조인</span><b>' + res.stats.joins + "</b><small>테이블 " + (res.stats.joins + 1) + "개</small></div>";
    html += "</div>";

    if (res.primary) {
      html += '<div class="out-head" style="margin-top:16px"><strong>' + esc(res.primary.label) + "</strong>";
      html += '<button class="btn btn-ghost btn-sm" type="button" id="ia-copy">DDL 복사</button></div>';
      html += '<pre class="code" id="ia-ddl">' + esc(res.primary.sql) + "</pre>";
    } else {
      html += '<div class="note" style="margin-top:16px">이 쿼리에서 인덱스로 쓸 조건을 찾지 못했습니다. 조건이 좌변 가공·부정 비교뿐인지 아래 경고를 확인하세요.</div>';
    }

    if (res.primary) {
      html += '<div class="tbl-wrap" style="margin-top:14px"><table class="tbl"><thead><tr><th>열 순서</th><th>컬럼</th><th>왜 이 자리인가</th></tr></thead><tbody>';
      res.primary.cols.forEach(function (c, i) {
        var why = "";
        (res.primary.why || []).forEach(function (w) { if (w.col === c) why = w.text; });
        html += "<tr><td class=\"mono\">" + (i + 1) + "</td><td class=\"mono\">" + esc(c) + "</td><td>" + esc(why) + "</td></tr>";
      });
      if (res.primary.include.length) {
        html += '<tr><td class="mono">INCLUDE</td><td class="mono">' + esc(res.primary.include.join(", ")) + '</td><td>커버링 열 — 테이블 힙을 읽지 않고 인덱스에서만 값을 꺼냅니다.</td></tr>';
      }
      html += "</tbody></table></div>";
    }

    if (res.columns.length) {
      html += '<div class="out-head" style="margin-top:18px"><strong>조건별 분류</strong></div>';
      html += '<div class="tbl-wrap"><table class="tbl"><thead><tr><th>조건</th><th>역할</th><th>인덱스 사용</th><th>설명</th></tr></thead><tbody>';
      res.conds.forEach(function (c) {
        var sev = c.usable ? (c.kind === "skip" ? "sev-info" : "sev-ok") : "sev-warn";
        html += "<tr><td class=\"mono\">" + esc(c.raw) + '</td><td>' + esc(c.label) + '</td><td><span class="sev ' + sev + '">' + (c.usable ? "사용" : "못 씀") + "</span></td><td>" + esc(c.why) + "</td></tr>";
      });
      html += "</tbody></table></div>";
    }

    if (res.alternatives.length) {
      html += '<div class="out-head" style="margin-top:18px"><strong>대안</strong></div><div class="diags">';
      res.alternatives.forEach(function (a) {
        html += '<div class="diag"><div class="diag-top"><h3>' + esc(a.label) + '</h3><span class="diag-rule">' + esc(a.cols.join(", ")) + "</span></div>";
        html += '<pre class="code" style="margin-top:8px">' + esc(a.sql) + "</pre>";
        html += "<p>" + esc(a.tradeoff || "") + "</p></div>";
      });
      html += "</div>";
    }

    if (res.extraIndexes.length) {
      html += '<div class="out-head" style="margin-top:18px"><strong>함께 볼 인덱스</strong></div><div class="diags">';
      res.extraIndexes.forEach(function (x) {
        html += '<div class="diag"><div class="diag-top"><h3>' + esc(x.table) + '</h3><span class="diag-rule">' + esc(x.col) + "</span></div>";
        html += '<pre class="code" style="margin-top:8px">' + esc(x.sql) + "</pre><p>" + esc(x.why) + "</p></div>";
      });
      html += "</div>";
    }

    if (res.warnings.length) {
      html += '<div class="out-head" style="margin-top:18px"><strong>주의</strong></div><div class="diags">';
      res.warnings.forEach(function (w) {
        html += '<div class="diag c-' + (w.level === "warn" ? "warn" : "info") + '"><div class="diag-top"><span class="sev sev-' + (w.level === "warn" ? "warn" : "info") + '">' + (w.level === "warn" ? "주의" : "참고") + "</span><h3>" + esc(w.title) + "</h3></div><p>" + esc(w.text) + "</p></div>";
      });
      html += "</div>";
    }

    out.innerHTML = html;
    var copyBtn = $("ia-copy");
    if (copyBtn) {
      copyBtn.addEventListener("click", function () {
        copyText(res.primary.sql, copyBtn);
      });
    }
  }

  function copyText(text, btn) {
    var done = function () {
      var t = btn.textContent;
      btn.textContent = "복사됨";
      setTimeout(function () { btn.textContent = t; }, 1400);
    };
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(text).then(done, function () { fallbackCopy(text, done); });
    } else {
      fallbackCopy(text, done);
    }
  }

  function fallbackCopy(text, done) {
    var ta = document.createElement("textarea");
    ta.value = text;
    ta.style.position = "fixed";
    ta.style.opacity = "0";
    document.body.appendChild(ta);
    ta.select();
    try { document.execCommand("copy"); } catch (e) { /* 무시 */ }
    document.body.removeChild(ta);
    done();
  }

  function init() {
    var input = $("ia-in");
    if (!input) return;
    var run = function () { render(analyze(input.value)); };
    var btn = $("ia-run");
    if (btn) btn.addEventListener("click", run);
    var sample = $("ia-sample");
    if (sample) sample.addEventListener("click", function () { input.value = SAMPLE; run(); });
    var clear = $("ia-clear");
    if (clear) clear.addEventListener("click", function () { input.value = ""; render(null); });
    input.addEventListener("keydown", function (e) {
      if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) { e.preventDefault(); run(); }
    });
    render(null);
  }

  if (typeof window !== "undefined") {
    window.MiniDataIndex = { analyze: analyze, SAMPLE: SAMPLE };
  }

  if (typeof document !== "undefined") {
    if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init);
    else init();
  }
})();
