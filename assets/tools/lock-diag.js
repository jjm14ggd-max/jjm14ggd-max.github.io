/* 미니데이터 — 락·데드락 대기 체인 진단기 (/tools/lock-diag/)
 * (1) Oracle / PostgreSQL / MySQL 에서 "지금 누가 누구를 막고 있는지" 뽑는 쿼리를 만들어 주고,
 * (2) 그 결과를 붙여넣으면 대기 체인·최종 블로커·조치 명령을 정리한다.
 * 서버 없이 브라우저에서만 동작한다. 테스트용으로 window.MiniDataLock.analyze(text, engine) 노출.
 * 근거: PostgreSQL pg_blocking_pids/pg_locks 문서, Oracle v$session·v$lock, MySQL sys.innodb_lock_waits·performance_schema.data_lock_waits.
 */
(function () {
  "use strict";

  /* ── 쿼리 ──────────────────────────────────────────────────────── */

  var PG_CHAIN = [
    "-- 지금 락을 기다리는 세션과, 그 세션을 막고 있는 세션",
    "-- PostgreSQL 9.6+ / pg_blocking_pids() 는 다중 블로커까지 돌려준다",
    "SELECT w.pid                                                 AS wait_pid,",
    "       w.usename                                            AS wait_user,",
    "       coalesce(w.wait_event_type, '') || ':' ||",
    "       coalesce(w.wait_event, '')                           AS wait_event,",
    "       round(extract(epoch FROM now() - w.query_start))::int AS wait_sec,",
    "       b.pid                                                AS blocker_pid,",
    "       b.usename                                            AS blocker_user,",
    "       b.state                                              AS blocker_state,",
    "       round(extract(epoch FROM now() - b.xact_start))::int  AS blocker_xact_sec,",
    "       left(regexp_replace(w.query, '\\s+', ' ', 'g'), 70)    AS wait_query,",
    "       left(regexp_replace(b.query, '\\s+', ' ', 'g'), 70)    AS blocker_query",
    "FROM   pg_stat_activity w",
    "JOIN   LATERAL unnest(pg_blocking_pids(w.pid)) AS bp(pid) ON true",
    "JOIN   pg_stat_activity b ON b.pid = bp.pid",
    "ORDER  BY wait_sec DESC;"
  ].join("\n");

  var PG_DETAIL = [
    "-- 대상 객체까지 보고 싶을 때: 누가 어떤 잠금을 잡고/기다리는지",
    "SELECT l.pid, a.usename, a.state, l.locktype, l.mode, l.granted,",
    "       coalesce(l.relation::regclass::text,",
    "                l.transactionid::text, l.classid || '/' || l.objid, '') AS target,",
    "       left(regexp_replace(a.query, '\\s+', ' ', 'g'), 60) AS query",
    "FROM   pg_locks l",
    "JOIN   pg_stat_activity a USING (pid)",
    "WHERE  l.pid <> pg_backend_pid()",
    "ORDER  BY l.granted, l.pid;"
  ].join("\n");

  var PG_DEADLOCK = [
    "-- 1) DB별 데드락 누적 수 (재발 규모 파악)",
    "SELECT datname, deadlocks, xact_commit, xact_rollback,",
    "       round(100.0 * deadlocks / nullif(xact_commit + xact_rollback, 0), 4) AS deadlock_pct",
    "FROM   pg_stat_database",
    "WHERE  datname IS NOT NULL",
    "ORDER  BY deadlocks DESC;",
    "",
    "-- 2) 상세는 로그에 남는다. postgresql.conf 에서",
    "--    log_lock_waits = on, log_min_duration_statement = '1s' 권장",
    "--    로그에서: grep -A 25 'deadlock detected' /var/log/postgresql/postgresql-*.log"
  ].join("\n");

  var ORA_CHAIN = [
    "-- 지금 락을 기다리는 세션과 차단 세션 (sid,serial# 형태로 묶어 출력)",
    "SELECT s.sid || ',' || s.serial#      AS waiter,",
    "       s.username                     AS waiter_user,",
    "       s.event                        AS wait_event,",
    "       s.seconds_in_wait              AS wait_sec,",
    "       coalesce(b.sid || ',' || b.serial#,",
    "                to_char(s.blocking_session)) AS blocker,",
    "       b.username                     AS blocker_user,",
    "       b.status                       AS blocker_status,",
    "       b.seconds_in_wait              AS blocker_wait_sec,",
    "       s.sql_id                       AS wait_sql_id,",
    "       b.sql_id                       AS blocker_sql_id",
    "FROM   v$session s",
    "LEFT   JOIN v$session b ON b.sid = s.blocking_session",
    "WHERE  s.blocking_session IS NOT NULL",
    "ORDER  BY s.seconds_in_wait DESC;",
    "",
    "-- blocking_session 이 비어 보이면 blocking_session_status 를 함께 확인",
    "-- (RAC·일부 버전에서 VALID 일 때만 채워진다)"
  ].join("\n");

  var ORA_DETAIL = [
    "-- 잠금 객체·모드까지 (TX: 트랜잭션 락, TM: 테이블 락)",
    "SELECT s.sid || ',' || s.serial# AS sid_serial, s.username, s.event,",
    "       l.type, l.lmode, l.request, l.id1, l.id2, l.ctime",
    "FROM   v$lock l",
    "JOIN   v$session s ON s.sid = l.sid",
    "WHERE  l.type IN ('TX', 'TM')",
    "ORDER  BY l.request DESC, l.ctime DESC;"
  ].join("\n");

  var ORA_DEADLOCK = [
    "-- 1) 데드락은 alert log 와 trace 에 ORA-00060 으로 남는다",
    "--    alert log: grep -n 'ORA-00060' $ORACLE_BASE/diag/rdbms/*/*/trace/alert_*.log | tail",
    "--    trace:     grep -l 'DEADLOCK DETECTED' $ORACLE_BASE/diag/rdbms/*/*/trace/*.trc | tail",
    "",
    "-- 2) 세션 대기 이력으로 패턴 보기 (Diagnostic Pack 라이선스 필요)",
    "SELECT session_id, event, wait_class, blocking_session,",
    "       COUNT(*) AS waits, ROUND(AVG(time_waited_micro) / 1000) AS avg_ms",
    "FROM   dba_hist_active_sess_history",
    "WHERE  event LIKE 'enq: TX%'",
    "  AND  sample_time > SYSDATE - 7",
    "GROUP  BY session_id, event, wait_class, blocking_session",
    "ORDER  BY waits DESC",
    "FETCH FIRST 20 ROWS ONLY;"
  ].join("\n");

  var MY_CHAIN = [
    "-- 지금 락을 기다리는 스레드와 막고 있는 스레드 (MySQL 8.0, sys 스키마)",
    "SELECT waiting_pid        AS wait_thread,",
    "       waiting_query      AS wait_query,",
    "       waiting_age        AS wait_age,",
    "       waiting_lock_mode  AS wait_mode,",
    "       blocking_pid       AS blocker_thread,",
    "       blocking_query     AS blocker_query,",
    "       blocking_age       AS blocker_age,",
    "       blocking_lock_mode AS blocker_mode,",
    "       locked_table       AS locked_table",
    "FROM   sys.innodb_lock_waits",
    "ORDER  BY waiting_age DESC;",
    "",
    "-- sys 스키마가 없으면 performance_schema 로 직접:",
    "-- SELECT b.trx_mysql_thread_id AS blocker_thread, b.trx_query AS blocker_query,",
    "--        r.trx_mysql_thread_id AS wait_thread,    r.trx_query AS wait_query,",
    "--        r.trx_started AS wait_started",
    "-- FROM   performance_schema.data_lock_waits w",
    "-- JOIN   information_schema.innodb_trx r ON r.trx_id = w.REQUESTING_ENGINE_TRANSACTION_ID",
    "-- JOIN   information_schema.innodb_trx b ON b.trx_id = w.BLOCKING_ENGINE_TRANSACTION_ID;"
  ].join("\n");

  var MY_DETAIL = [
    "-- 잠금 상세: 어떤 테이블·인덱스·행에 어떤 모드로 걸렸는지",
    "SELECT l.OBJECT_SCHEMA, l.OBJECT_NAME, l.INDEX_NAME, l.LOCK_TYPE, l.LOCK_MODE,",
    "       l.LOCK_STATUS, l.LOCK_DATA,",
    "       t.trx_mysql_thread_id AS thread_id, t.trx_state, t.trx_started,",
    "       t.trx_rows_locked, t.trx_rows_modified",
    "FROM   performance_schema.data_locks l",
    "JOIN   information_schema.innodb_trx t USING (ENGINE_TRANSACTION_ID)",
    "ORDER  BY t.trx_started;"
  ].join("\n");

  var MY_DEADLOCK = [
    "-- 1) 최근 데드락 원문 (LATEST DETECTED DEADLOCK 블록)",
    "SHOW ENGINE INNODB STATUS\\G",
    "/* \\G 대신 ; 로 실행하면 한 줄로 나오므로 클라이언트에서 \\G 를 쓰세요 */",
    "",
    "-- 2) 누적 카운터",
    "SELECT NAME, COUNT, STATUS",
    "FROM   information_schema.INNODB_METRICS",
    "WHERE  NAME IN ('lock_deadlocks', 'lock_timeouts', 'lock_wait_timeout');",
    "",
    "-- 3) innodb_print_all_deadlocks = ON 이면 에러 로그에 모두 남는다"
  ].join("\n");

  var QUERIES = {
    pg: { label: "PostgreSQL", chain: PG_CHAIN, detail: PG_DETAIL, deadlock: PG_DEADLOCK },
    oracle: { label: "Oracle", chain: ORA_CHAIN, detail: ORA_DETAIL, deadlock: ORA_DEADLOCK },
    mysql: { label: "MySQL", chain: MY_CHAIN, detail: MY_DETAIL, deadlock: MY_DEADLOCK }
  };

  /* ── 파싱 ──────────────────────────────────────────────────────── */

  function norm(s) { return String(s == null ? "" : s).replace(/\s+/g, " ").trim(); }
  function key(s) { return String(s || "").toLowerCase().replace(/[^a-z0-9]/g, ""); }
  function esc(s) {
    return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }
  function fmtInt(n) {
    if (n == null || isNaN(n)) return "—";
    return String(Math.round(n)).replace(/\B(?=(\d{3})+(?!\d))/g, ",");
  }
  function fmtSec(s) {
    if (s == null || isNaN(s)) return "—";
    s = Math.round(s);
    if (s >= 3600) return (s / 3600).toFixed(1) + "시간";
    if (s >= 60) return Math.floor(s / 60) + "분 " + (s % 60) + "초";
    return s + "초";
  }
  /* MySQL sys 는 wait_age 를 "00:01:23" 같은 TIME 문자열로 준다 */
  function toSec(v) {
    if (v == null) return null;
    var s = String(v).trim();
    if (!s) return null;
    var m = /^(\d+):(\d{2}):(\d{2})$/.exec(s);
    if (m) return (+m[1]) * 3600 + (+m[2]) * 60 + (+m[3]);
    var d = /^(\d+)\s*(?:d|day)/i.exec(s);
    if (d) return (+d[1]) * 86400;
    if (/^\d+(\.\d+)?$/.test(s)) return parseFloat(s);
    return null;
  }

  var KINDS = {
    waitId: ["waitpid", "waitingpid", "waitthread", "waitingthread", "waitsid", "waiter", "waiterid", "sid", "sidserial", "waitingsid"],
    blockerId: ["blockerpid", "blockingpid", "blockerthread", "blockingthread", "blockersid", "blockingsid", "blocker", "blockingsession", "blockingsessionid", "blockerid"],
    waitUser: ["waituser", "waiteruser", "waitinguser", "username"],
    blockerUser: ["blockeruser", "blockinguser", "blockerusername"],
    waitEvent: ["waitevent", "event", "waiteventname"],
    waitSec: ["waitsec", "waitage", "waitseconds", "secondsinwait", "waitduration"],
    blockerState: ["blockerstate", "blockerstatus", "blockingstate", "blockingstatus", "status"],
    blockerAge: ["blockerage", "blockersec", "blockingage", "blockerxactsec", "blockerwaitsec", "blockingsec"],
    waitQuery: ["waitquery", "waitingquery", "query", "waitsqltext"],
    blockerQuery: ["blockerquery", "blockingquery", "blockersqltext"],
    waitMode: ["waitmode", "waitinglockmode"],
    blockerMode: ["blockermode", "blockinglockmode"],
    table: ["lockedtable", "objectname", "table", "tablename", "locktable"]
  };

  function classify(cell) {
    var k = key(cell);
    if (!k) return null;
    /* sql_id 류는 분석에 쓰지 않는다 */
    if (/sqlid$/.test(k) || /^sql/.test(k)) return null;
    if (/block/.test(k)) {
      if (/^block(er|ing)?(sid|session|id)?$/.test(k)) return "blockerId";
      if (/user/.test(k)) return "blockerUser";
      if (/state|status/.test(k)) return "blockerState";
      if (/age|sec/.test(k)) return "blockerAge";
      if (/mode/.test(k)) return "blockerMode";
      if (/query|text/.test(k)) return "blockerQuery";
      if (/pid|thread|sid|session|waiter/.test(k)) return "blockerId";
      return null;
    }
    if (/age|sec/.test(k) && /wait/.test(k)) return "waitSec";
    if (/user/.test(k)) return "waitUser";
    if (/event/.test(k)) return "waitEvent";
    if (/mode/.test(k)) return "waitMode";
    if (/query|text/.test(k)) return "waitQuery";
    if (/table/.test(k) || /objectname/.test(k)) return "table";
    if (/pid|thread|sid|session|waiter/.test(k)) return "waitId";
    return null;
  }

  var POSITIONAL = {
    /* 헤더가 없을 때 쓰는 기본 순서 — 이 페이지가 만들어 주는 쿼리의 출력 순서와 같다 */
    pg: ["waitId", "waitUser", "waitEvent", "waitSec", "blockerId", "blockerUser", "blockerState", "blockerAge", "waitQuery", "blockerQuery"],
    oracle: ["waitId", "waitUser", "waitEvent", "waitSec", "blockerId", "blockerUser", "blockerState", "blockerAge", null, null],
    mysql: ["waitId", "waitQuery", "waitSec", "waitMode", "blockerId", "blockerQuery", "blockerAge", "blockerMode", "table"]
  };

  function splitLine(line, delim) {
    var cells;
    if (delim === "\t") cells = line.split("\t");
    else if (delim === "|") cells = line.split("|");
    else if (delim === ",") cells = line.split(",");
    else cells = line.split(/\s{2,}/);
    if (delim === "|") {
      if (cells.length && !norm(cells[0])) cells.shift();
      if (cells.length && !norm(cells[cells.length - 1])) cells.pop();
    }
    return cells.map(function (c) { return norm(c); });
  }

  function parse(text, engine) {
    var lines = String(text || "").replace(/\r/g, "").split("\n");
    var kept = [];
    for (var i = 0; i < lines.length; i++) {
      var ln = lines[i];
      if (!norm(ln)) continue;
      if (/^[\s\-+=|_]+$/.test(ln)) continue;                 /* psql/표 구분선 */
      if (/^--/.test(norm(ln))) continue;                    /* 주석 줄 */
      if (/^\s*\(?\d+\s+rows?( in set)?\)?$/i.test(norm(ln))) continue;
      if (/^(empty set|no rows|query ok)/i.test(norm(ln))) continue;
      kept.push(ln);
    }
    if (!kept.length) return { ok: false, message: "붙여넣은 내용에서 데이터 줄을 찾지 못했습니다." };

    var delim = kept[0].indexOf("\t") >= 0 ? "\t"
      : kept[0].indexOf("|") >= 0 ? "|"
        : /\S {2,}| {2,}\S/.test(kept[0]) ? "  "
          : kept[0].indexOf(",") >= 0 ? "," : "  ";

    var rows = kept.map(function (l) { return splitLine(l, delim); });
    var header = null;
    var first = rows[0];
    var hits = 0;
    first.forEach(function (c) { if (classify(c)) hits++; });
    if (hits >= 2) header = rows.shift();

    var map = [];
    if (header) {
      header.forEach(function (c) { map.push(classify(c)); });
    } else {
      map = (POSITIONAL[engine] || POSITIONAL.pg).slice();
    }

    var records = [];
    rows.forEach(function (cells) {
      if (!cells.length) return;
      var rec = {};
      for (var c = 0; c < cells.length; c++) {
        var kind = map[c];
        if (!kind) continue;
        var v = cells[c];
        if (v === "" || v === "[null]" || /^null$/i.test(v)) continue;
        if (rec[kind] == null) rec[kind] = v;
      }
      if (rec.waitId || rec.blockerId) records.push(rec);
    });
    return { ok: true, header: header, records: records };
  }

  /* ── 분석 ──────────────────────────────────────────────────────── */

  function validId(v) {
    var s = String(v == null ? "" : v).trim();
    return s.length > 0 && /^[0-9A-Za-z_.\/,\-]+$/.test(s);
  }
  /* Oracle 은 sid,serial# 로 세션을 표시하므로 관계 연결은 sid 로 한다 */
  function nodeKey(id, engine) {
    var s = String(id == null ? "" : id).trim();
    return engine === "oracle" ? s.split(",")[0].trim() : s;
  }

  function engineHint(engine) {
    if (engine === "oracle") return "Oracle 에서는 <code>SET PAGESIZE 100 FEEDBACK OFF</code> 뒤 붙여넣으면 읽기 쉽습니다.";
    if (engine === "mysql") return "MySQL 은 클라이언트에서 <code>--batch</code>(탭 구분)로 실행하면 붙여넣기가 깔끔합니다.";
    return "psql 은 <code>-A -F $'\\t'</code> 옵션이나 <code>\\pset format unaligned</code> 로 실행하면 탭 구분으로 나옵니다.";
  }

  function analyze(text, engine) {
    var p = parse(text, engine);
    if (!p.ok) return p;
    var usable = p.records.filter(function (r) { return validId(r.waitId) && validId(r.blockerId); });
    if (!usable.length) {
      return {
        ok: false,
        message: "행은 읽었지만 대기 관계(wait/blocker 열)를 찾지 못했습니다. 이 페이지가 만든 쿼리의 결과를 머리글까지 함께 붙여넣어 주세요."
      };
    }
    if (usable.length < p.records.length / 2) {
      return {
        ok: false,
        message: "읽은 " + p.records.length + "행 중 대기 관계로 해석된 행이 " + usable.length + "개뿐입니다. 열 구분(탭)과 머리글을 확인해 주세요."
      };
    }
    p.records = usable;

    var nodes = {};
    function node(id) {
      var k = nodeKey(id, engine);
      var label = String(id == null ? "" : id).trim();
      if (!nodes[k]) {
        nodes[k] = {
          key: k, label: label, users: [], states: [], queries: [],
          waiters: [], blockers: [], waitSec: null, waitEvent: null, mode: null
        };
      } else if (label.indexOf(",") >= 0 && nodes[k].label.indexOf(",") < 0) {
        nodes[k].label = label;   /* sid,serial# 쪽을 표시용으로 남긴다 */
      }
      return nodes[k];
    }

    var edges = [];
    p.records.forEach(function (r) {
      var w = node(r.waitId);
      var b = node(r.blockerId);
      var e = {
        waitKey: w.key,
        blockerKey: b.key,
        waitId: w.label,
        blockerId: b.label,
        waitUser: r.waitUser || null,
        blockerUser: r.blockerUser || null,
        waitEvent: r.waitEvent || null,
        waitSec: toSec(r.waitSec),
        blockerState: r.blockerState || null,
        blockerAge: r.blockerAge || null,
        waitQuery: r.waitQuery || null,
        blockerQuery: r.blockerQuery || null,
        waitMode: r.waitMode || null,
        blockerMode: r.blockerMode || null,
        table: r.table || null
      };
      edges.push(e);
      if (e.waitUser && w.users.indexOf(e.waitUser) < 0) w.users.push(e.waitUser);
      if (e.blockerUser && b.users.indexOf(e.blockerUser) < 0) b.users.push(e.blockerUser);
      if (e.blockerState && b.states.indexOf(e.blockerState) < 0) b.states.push(e.blockerState);
      if (e.waitQuery && w.queries.indexOf(e.waitQuery) < 0) w.queries.push(e.waitQuery);
      if (e.blockerQuery && b.queries.indexOf(e.blockerQuery) < 0) b.queries.push(e.blockerQuery);
      if (e.waitEvent && !w.waitEvent) w.waitEvent = e.waitEvent;
      if (e.waitMode && !w.mode) w.mode = e.waitMode;
      if (e.waitSec != null && (w.waitSec == null || e.waitSec > w.waitSec)) w.waitSec = e.waitSec;
      if (w.blockers.indexOf(b.key) < 0) w.blockers.push(b.key);
      if (b.waiters.indexOf(w.key) < 0) b.waiters.push(w.key);
    });

    var ids = Object.keys(nodes);
    var waitingIds = ids.filter(function (k) { return nodes[k].blockers.length > 0; });
    /* 뿌리 = 자기를 기다리는 세션이 있으면서, 자기는 아무도 기다리지 않는 세션 */
    var rootIds = ids.filter(function (k) {
      var n = nodes[k];
      var asWaiter = edges.some(function (e) { return e.waitKey === k && e.blockerKey !== k; });
      return n.waiters.length > 0 && !asWaiter;
    });

    /* 체인 구성 */
    var chains = [];
    var seenCycle = false;
    function walk(id, path) {
      if (path.indexOf(id) >= 0) { seenCycle = true; return; }
      var n = nodes[id];
      var next = n.waiters.filter(function (w) { return w !== id; });
      var nextPath = path.concat([id]);
      if (!next.length) { chains.push(nextPath); return; }
      next.forEach(function (w) { walk(w, nextPath); });
    }
    rootIds.forEach(function (r) { walk(r, []); });
    if (!rootIds.length && edges.length) {
      /* 순환: 서로 기다리는 상태 */
      seenCycle = true;
      chains.push([edges[0].blockerKey, edges[0].waitKey]);
    }
    chains.sort(function (a, b) { return b.length - a.length; });

    var totalWait = edges.reduce(function (a, e) { return a + (e.waitSec || 0); }, 0);
    var maxWait = edges.reduce(function (a, e) { return Math.max(a, e.waitSec || 0); }, 0);
    var deepest = chains.length ? chains[0].length : 0;

    /* 진단 */
    var diags = [];
    function add(level, title, why, fix) { diags.push({ level: level, title: title, why: why, fix: fix }); }

    if (seenCycle) {
      add("critical", "대기 관계가 순환합니다 — 데드락입니다",
        "서로가 서로를 기다리고 있습니다. 정상적인 DB라면 한쪽을 이미 죽였어야 하므로, 이 화면은 데드락 감지가 꺼져 있거나 그 직전 상태입니다.",
        "PostgreSQL 은 deadlock_timeout(기본 1s) 뒤 자동 해소합니다. MySQL 은 innodb_deadlock_detect=ON, Oracle 은 ORA-00060 을 남기고 한쪽을 롤백합니다. 반복되면 아래 '재발 방지'를 보세요.");
    }

    if (deepest >= 4) {
      add("warn", "대기 체인이 " + deepest + "단계로 이어졌습니다",
        "중간 세션이 끝나야 다음 세션이 풀립니다. 한 세션이 멈추면 그 뒤가 전부 같이 멈춥니다.",
        "가장 앞(뿌리) 블로커만 처리하면 나머지는 연쇄적으로 풀립니다. 아래 조치 대상은 뿌리 세션입니다.");
    }

    var busyRoots = rootIds.filter(function (r) { return nodes[r].waiters.length >= 3; });
    busyRoots.forEach(function (r) {
      var n = nodes[r];
      add("warn", "세션 " + r + " 하나가 " + n.waiters.length + "개 세션을 막고 있습니다",
        "블로커의 상태는 " + (n.states.length ? n.states.join(", ") : "확인 불가") + " 입니다. 이 세션 하나가 전체 대기의 원인입니다.",
        "블로커가 하는 일을 확인하고, 필요하면 취소(가능하면 terminate 보다 cancel)부터 하세요.");
    });

    rootIds.forEach(function (r) {
      var n = nodes[r];
      var state = (n.states[0] || "").toLowerCase();
      if (/idle in transaction|idle_in_transaction/.test(state)) {
        add("critical", "블로커 " + r + " 가 트랜잭션을 열어 둔 채 놀고 있습니다",
          "블로커 상태가 '" + n.states[0] + "' 입니다. 쿼리는 안 돌지만 트랜잭션이 잡은 락은 그대로 남아 있습니다. 커넥션 풀 누수·자동커밋 꺼짐·예외 후 롤백 누락에서 자주 나옵니다.",
          "idle_in_transaction_session_timeout 을 설정하고, 애플리케이션에서 트랜잭션 경계를 짧게 잡으세요. 지금은 이 세션을 종료해야 풀립니다.");
      } else if (/inactive|sleep|idle\b/.test(state) && !/active/.test(state)) {
        add("warn", "블로커 " + r + " 는 트랜잭션을 잡은 채 대기 중이 아닙니다 (상태: " + (n.states[0] || "?") + ")",
          "세션은 쉬고 있지만 잡은 락은 유지됩니다. 애플리케이션의 트랜잭션 미종료가 원인인 경우가 많습니다.",
          "블로커가 어떤 커넥션(애플리케이션·배치·수동 세션)인지 확인해 종료 여부를 정하세요.");
      }
    });

    if (maxWait >= 60) {
      add("warn", "가장 긴 대기가 " + fmtSec(maxWait) + " 입니다",
        "정상 서비스에서 1분 이상 대기가 쌓이면 사용자 요청은 이미 타임아웃입니다.",
        "lock_timeout·statement_timeout 을 걸어 무한 대기를 막고, 블로커를 정리한 뒤 같은 일이 반복되는지 보세요.");
    }

    var events = {};
    edges.forEach(function (e) {
      var k = e.waitEvent || "(이벤트 정보 없음)";
      events[k] = (events[k] || 0) + 1;
    });
    Object.keys(events).forEach(function (k) {
      if (/^lock:/i.test(k)) {
        add("info", "대기 이벤트가 " + k + " 입니다",
          "PostgreSQL 의 Lock 대기는 대개 같은 행/테이블을 다른 트랜잭션이 갱신 중이라는 뜻입니다. transactionid 대기는 스냅샷·인덱스 정리와도 엮입니다.",
          "블로커의 같은 쿼리가 반복된다면 인덱스(갱신 대상 행 축소)와 트랜잭션 길이를 함께 보세요.");
      } else if (/enq:\s*tx/i.test(k)) {
        add("info", "Oracle 이벤트 " + k + " — 행 락 경합",
          "같은 행을 두 세션이 갱신하려고 합니다. 커밋이 늦은 쪽이 원인인 경우가 대부분입니다.",
          "블로커의 커밋 주기를 확인하고, 배치·수동 세션이 락을 오래 잡는지 보세요.");
      } else if (/enq:\s*(tm|hw)/i.test(k)) {
        add("info", "Oracle 이벤트 " + k + " — 테이블/시퀀스 레벨 경합",
          "TM 은 DDL·FK 검증, HW 는 시퀀스/고수위와 관련됩니다. 행 락보다 범위가 넓습니다.",
          "해당 시간대에 DDL·대량 적재가 있었는지 확인하세요. 온라인 DDL 이 아니면 대기가 길어집니다.");
      } else if (/library cache/i.test(k)) {
        add("warn", "Oracle 이벤트 " + k + " — DDL/파싱 경합",
          "라이브러리 캐시 락은 대개 DDL 이나 커서 공유 문제에서 나옵니다.",
          "DDL 실행 시간대와 ALTER 대상 객체를 확인하고, 가능하면 점검 시간으로 옮기세요.");
      }
    });

    var sharedUsers = rootIds.filter(function (r) {
      return nodes[r].users.length && nodes[r].waiters.some(function (w) {
        return nodes[w].users.some(function (u) { return nodes[r].users.indexOf(u) >= 0; });
      });
    });
    if (sharedUsers.length) {
      add("info", "블로커와 대기 세션이 같은 계정입니다 (" + sharedUsers.slice(0, 3).join(", ") + ")",
        "같은 애플리케이션의 다른 커넥션이 서로를 막는 모양입니다. 커넥션 풀 크기·갱신 순서·재시도 로직에서 자주 나옵니다.",
        "같은 행을 갱신하는 트랜잭션끼리 순서를 통일하고, 재시도(백오프)를 넣으세요.");
    }

    var order = { critical: 0, warn: 1, info: 2 };
    diags.sort(function (a, b) { return order[a.level] - order[b.level]; });

    /* 조치 명령 — 뿌리 블로커만 */
    var actions = rootIds.map(function (r) {
      var n = nodes[r];
      var label = n.label;
      var cmds = [];
      if (engine === "pg") {
        cmds.push({ label: "쿼리만 취소 (권장)", sql: "SELECT pg_cancel_backend(" + label + ");" });
        cmds.push({ label: "세션 종료", sql: "SELECT pg_terminate_backend(" + label + ");" });
      } else if (engine === "oracle") {
        var sid = label.split(",")[0].trim();
        var ser = (label.split(",")[1] || "").trim();
        if (ser) {
          cmds.push({ label: "세션 종료 (즉시)", sql: "ALTER SYSTEM KILL SESSION '" + sid + "," + ser + "' IMMEDIATE;" });
        } else {
          cmds.push({ label: "세션 종료", sql: "-- sid,serial# 형태가 필요합니다. v$session 에서 serial# 을 확인하세요." });
        }
        cmds.push({ label: "세션 식별", sql: "SELECT sid, serial#, username, status, sql_id FROM v$session WHERE sid = " + sid + ";" });
      } else {
        cmds.push({ label: "실행 중 쿼리만 종료 (권장)", sql: "KILL QUERY " + label + ";" });
        cmds.push({ label: "커넥션 종료", sql: "KILL " + label + ";" });
      }
      return {
        id: label,
        users: n.users,
        states: n.states,
        waiters: n.waiters.length,
        query: n.queries[0] || null,
        cmds: cmds
      };
    });

    return {
      ok: true,
      engine: engine,
      edges: edges,
      nodes: nodes,
      rootIds: rootIds,
      chains: chains,
      diags: diags,
      actions: actions,
      stats: {
        waiting: waitingIds.length,
        roots: rootIds.length,
        deepest: deepest,
        maxWait: maxWait,
        totalWait: totalWait,
        closed: seenCycle
      }
    };
  }

  /* ── 화면 ──────────────────────────────────────────────────────── */

  function $(id) { return document.getElementById(id); }

  var SAMPLE = [
    "wait_pid\twait_user\twait_event\twait_sec\tblocker_pid\tblocker_user\tblocker_state\tblocker_xact_sec\twait_query\tblocker_query",
    "48211\tapp_ro\tLock:transactionid\t92\t48202\tapp_rw\tidle in transaction\t918\tUPDATE orders SET status = 'PAID' WHERE id = 99123\tUPDATE orders SET status = 'READY' WHERE id = 99123",
    "48230\tapp_ro\tLock:transactionid\t88\t48211\tapp_ro\tactive\t95\tSELECT * FROM orders WHERE id = 99123 FOR UPDATE\tUPDATE orders SET status = 'PAID' WHERE id = 99123",
    "48244\tbatch\tLock:relation\t41\t48202\tapp_rw\tidle in transaction\t918\tALTER TABLE orders ADD COLUMN memo text\tUPDATE orders SET status = 'READY' WHERE id = 99123"
  ].join("\n");

  function sevText(l) { return l === "critical" ? "치명" : l === "warn" ? "주의" : "참고"; }

  function chainHtml(res) {
    var html = "";
    res.chains.slice(0, 5).forEach(function (chain, idx) {
      html += '<div class="lock-chain">';
      var rootNode = res.nodes[chain[0]];
      html += '<div class="lock-chain-head">체인 ' + (idx + 1) + " · " + chain.length + "단계 · 뿌리 " + esc(rootNode ? rootNode.label : chain[0]) + "</div>";
      chain.forEach(function (id, i) {
        var n = res.nodes[id];
        var edge = null;
        res.edges.forEach(function (e) { if (e.waitKey === id && (!edge || (e.waitSec || 0) > (edge.waitSec || 0))) edge = e; });
        var badge = i === 0 ? '<span class="lock-role root">블로커</span>' : '<span class="lock-role">대기</span>';
        html += '<div class="lock-node" style="margin-left:' + (i * 18) + "px\">";
        html += '<div class="lock-line">' + badge + '<strong class="mono">' + esc(n.label) + "</strong>";
        if (n.users.length) html += '<span class="lock-user">' + esc(n.users.join(", ")) + "</span>";
        if (n.states.length && i === 0) html += '<span class="sev sev-warn">' + esc(n.states[0]) + "</span>";
        if (i > 0 && edge && edge.waitSec != null) html += '<span class="lock-wait">' + fmtSec(edge.waitSec) + " 대기</span>";
        html += "</div>";
        if (i > 0 && edge && edge.waitEvent) html += '<div class="lock-meta">' + esc(edge.waitEvent) + (edge.waitMode ? " · " + esc(edge.waitMode) : "") + "</div>";
        if (n.queries.length) html += '<div class="lock-q mono">' + esc(n.queries[0]) + "</div>";
        html += "</div>";
        if (i < chain.length - 1) html += '<div class="lock-arrow" style="margin-left:' + (i * 18 + 8) + 'px">↓ 막고 있음</div>';
      });
      html += "</div>";
    });
    return html;
  }

  function render(res) {
    var out = $("lk-out");
    if (!out) return;
    if (!res) {
      out.innerHTML = '<div class="res-empty">위 쿼리 결과를 붙여넣고 「체인 분석」을 누르면<br>누가 누구를 막고 있는지, 무엇부터 풀어야 하는지 나옵니다.</div>';
      return;
    }
    if (!res.ok) {
      out.innerHTML = '<div class="res-empty">' + esc(res.message) + "</div>";
      return;
    }
    var s = res.stats;
    var html = '<div class="stats">';
    html += '<div class="stat hero"><span>대기 세션</span><b>' + fmtInt(s.waiting) + "</b><small>뿌리 블로커 " + s.roots + "개 · 최장 대기 " + fmtSec(s.maxWait) + "</small></div>";
    html += '<div class="stat"><span>가장 긴 체인</span><b>' + s.deepest + "단계</b><small>" + (s.closed ? "순환(데드락)" : "뿌리에서 끝까지") + "</small></div>";
    html += '<div class="stat"><span>대기 합계</span><b>' + fmtSec(s.totalWait) + "</b><small>행 단위 합</small></div>";
    html += "</div>";

    if (res.diags.length) {
      html += '<div class="out-head" style="margin-top:16px"><strong>먼저 볼 것</strong><span class="hint">' + res.diags.length + "건</span></div><div class=\"diags\">";
      res.diags.forEach(function (d) {
        html += '<div class="diag c-' + d.level + '"><div class="diag-top"><span class="sev sev-' +
          (d.level === "critical" ? "critical" : d.level === "warn" ? "warn" : "info") + '">' + sevText(d.level) +
          "</span><h3>" + esc(d.title) + "</h3></div><p>" + esc(d.why) + "</p>" +
          '<div class="fix"><span>할 일</span><div>' + esc(d.fix) + "</div></div></div>";
      });
      html += "</div>";
    } else {
      html += '<div class="note" style="margin-top:16px">대기 관계는 찾았지만 짚을 만한 신호가 없습니다. 아래 체인을 직접 확인하세요.</div>';
    }

    if (res.actions.length) {
      html += '<div class="out-head" style="margin-top:18px"><strong>조치 대상 (뿌리 블로커)</strong><span class="hint">아래에서부터 풀립니다</span></div>';
      res.actions.forEach(function (a) {
        html += '<div class="note" style="margin-top:8px"><b>세션 ' + esc(a.id) + "</b>" +
          (a.users.length ? " · " + esc(a.users.join(", ")) : "") +
          (a.states.length ? " · 상태 " + esc(a.states[0]) : "") +
          " · 막고 있는 세션 " + a.waiters + "개";
        if (a.query) html += '<div class="mono" style="margin-top:6px;font-size:12.5px;color:var(--text-soft)">' + esc(a.query) + "</div>";
        a.cmds.forEach(function (c) {
          html += '<div class="lock-cmd"><span>' + esc(c.label) + '</span><code>' + esc(c.sql) + "</code></div>";
        });
        html += "</div>";
      });
      html += '<div class="note privacy" style="margin-top:10px"><b>주의</b> — 강제 종료는 마지막 수단입니다. 트랜잭션이 롤백되며 진행 중이던 작업이 사라지고, ' +
        "애플리케이션이 재시도하지 않으면 사용자 요청은 실패로 남습니다. 가능하면 <b>쿼리만 취소</b>하고, 블로커가 누구인지(배치·수동 세션·앱 커넥션) 먼저 확인하세요.</div>";
    }

    html += '<div class="out-head" style="margin-top:18px"><strong>대기 체인</strong><span class="hint">들여쓰기가 깊을수록 뒤에 선 세션</span></div>';
    html += chainHtml(res);

    html += '<div class="out-head" style="margin-top:18px"><strong>읽은 행</strong><span class="hint">' + res.edges.length + "개</span></div>";
    html += '<div class="tbl-wrap"><table class="tbl"><thead><tr><th>대기</th><th>이벤트</th><th>대기 시간</th><th>블로커</th><th>블로커 상태</th></tr></thead><tbody>';
    res.edges.forEach(function (e) {
      html += '<tr><td class="mono">' + esc(e.waitId) + "</td><td>" + esc(e.waitEvent || "—") + '</td><td class="num">' +
        (e.waitSec == null ? "—" : fmtSec(e.waitSec)) + '</td><td class="mono">' + esc(e.blockerId) + "</td><td>" + esc(e.blockerState || "—") + "</td></tr>";
    });
    html += "</tbody></table></div>";

    out.innerHTML = html;
  }

  function currentEngine() {
    var el = $("lk-engine");
    return el ? el.value : "pg";
  }
  function currentMode() {
    var el = document.querySelector('input[name="lk-mode"]:checked');
    return el ? el.value : "chain";
  }

  function paintQuery() {
    var pre = $("lk-sql");
    if (!pre) return;
    var q = QUERIES[currentEngine()] || QUERIES.pg;
    var mode = currentMode();
    pre.textContent = q[mode] || q.chain;
    var hint = $("lk-hint");
    if (hint) hint.innerHTML = engineHint(currentEngine());
  }

  function init() {
    var out = $("lk-out");
    if (!out) return;
    paintQuery();
    var eng = $("lk-engine");
    if (eng) eng.addEventListener("change", paintQuery);
    var modes = document.querySelectorAll('input[name="lk-mode"]');
    Array.prototype.forEach.call(modes, function (m) { m.addEventListener("change", paintQuery); });

    var runBtn = $("lk-run");
    var input = $("lk-in");
    function run() {
      if (!input) return;
      render(analyze(input.value, currentEngine()));
    }
    if (runBtn) runBtn.addEventListener("click", run);
    if (input) input.addEventListener("keydown", function (e) {
      if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) { e.preventDefault(); run(); }
    });

    var sample = $("lk-sample");
    if (sample) sample.addEventListener("click", function () {
      if (eng) { eng.value = "pg"; paintQuery(); }
      if (input) input.value = SAMPLE;
      run();
    });
    var clear = $("lk-clear");
    if (clear) clear.addEventListener("click", function () {
      if (input) input.value = "";
      render(null);
    });
    var copy = $("lk-copy");
    if (copy) copy.addEventListener("click", function () {
      var pre = $("lk-sql");
      if (!pre) return;
      var text = pre.textContent;
      if (navigator.clipboard && navigator.clipboard.writeText) navigator.clipboard.writeText(text);
      else {
        var ta = document.createElement("textarea");
        ta.value = text; document.body.appendChild(ta); ta.select();
        try { document.execCommand("copy"); } catch (e) { /* noop */ }
        document.body.removeChild(ta);
      }
      copy.textContent = "복사됨";
      setTimeout(function () { copy.textContent = "쿼리 복사"; }, 1200);
    });

    render(null);
  }

  if (typeof window !== "undefined") {
    window.MiniDataLock = { analyze: analyze, parse: parse, QUERIES: QUERIES, SAMPLE: SAMPLE };
  }
  if (typeof document !== "undefined") {
    if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init);
    else init();
  }
})();
