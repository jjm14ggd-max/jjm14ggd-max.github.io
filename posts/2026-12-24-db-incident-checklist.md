---
title: "새벽 DB 장애 알림, 감으로 찍지 말고 확인해야 할 진단 순서 (Oracle · PostgreSQL · MySQL)"
date: 2026-12-24
series: "실무 장애 대응 노트 · 진단 순서"
tags: [Oracle, PostgreSQL, MySQL, 장애 대응, 진단 순서, 대기 이벤트, 락, 실행계획, 복제 지연]
summary: "새벽에 DB 장애 알림이 왔을 때 곧바로 인덱스를 추가하거나 세션을 죽이지 않기 위해, Oracle·PostgreSQL·MySQL에서 같은 순서로 쓰는 4단계 진단 절차를 정리했다. ① 증상 분류 ② 대기·락·세션 ③ 실행계획·복제 지연 ④ 변경 전 롤백 기준. 각 단계에서 먼저 보는 뷰와 짧은 참고 SQL, 운영 DB에 그대로 실행하지 않기 위한 버전·권한·환경 주의를 함께 적었다."
hide_footer_cta: true
hide_footer_promo: true
hide_post_nav: true
---

<div class="incident-4step" role="note" aria-label="4단계 한 줄 요약">
<p class="incident-4step-line"><strong>4단계 한 줄 요약</strong> 증상 범위 → 대기·락 → 실행계획·복제 → 변경 전 롤백</p>
<p class="incident-4step-link"><a href="https://www.inflearn.com/course/dont-guess-when-your?cid=346266" target="_blank" rel="noopener">인프런 PDF 85쪽 · Vol.1 미리보기 →</a></p>
</div>

> **실무 장애 대응 노트 · Oracle 19c · PostgreSQL 14+ · MySQL 8.0 기준**
> **이 글의 SQL은 진단 예시다.** 운영 DB에 그대로 붙여넣지 않는다. 버전·권한·환경에 따라 뷰와 컬럼 이름, 볼 수 있는 범위가 다르다. 먼저 읽기 전용 계정이나 리플리카에서 확인하고, 필요한 문장만 골라 쓴다. `EXPLAIN ANALYZE`는 `SELECT`도 실제로 실행하고, 쓰기 문장은 데이터를 바꾼다.
> 글 안의 수치는 전부 설명용 예시다. **필명**: 미니데이터

새벽 2시 47분, 알림이 온다. "DB CPU 98%", "응답 시간 5초 초과". 잠이 덜 깬 상태에서 손이 먼저 가는 것은 세 가지다. 인덱스 하나 추가, 파라미터 하나 올리기, "일단 그 세션 죽여".

셋 다 원인을 모르는 상태에서는 도박에 가깝다. 인덱스를 잘못 넣으면 쓰기가 더 느려지고, 파라미터는 다음 날 배치를 망가뜨리며, 차단 세션을 잘못 죽이면 큰 트랜잭션 롤백이 몇십 분씩 걸린다. 새벽일수록 순서를 지키는 편이 빠르다.

DBMS가 달라도 진단 순서는 같다. 이 글은 그 순서를 네 단계로 나눠 정리했다. **4단계를 지나기 전에는 아무것도 바꾸지 않는다.**

## 4단계 한눈에 보기

| 단계 | 답하려는 질문 | 먼저 보는 것 | 이 단계를 지나면 알 수 있는 것 |
|---|---|---|---|
| 1. 증상 분류 | 무엇이, 언제부터, 어디까지 | 알림 시각, 최근 변경·배치 이력, 에러 로그, 연결 수 | 전체 문제인지 국소 문제인지, 읽기인지 쓰기인지 |
| 2. 대기·락·세션 | 지금 누가 무엇을 기다리는가 | 활성 세션 대기 분포, 블로킹 체인, 긴 트랜잭션 | CPU·I/O·락·연결 중 어디에 걸렸는지 |
| 3. 실행계획·복제 지연 | 그 일이 왜 오래 걸리는가 | 상위 SQL, 추정 행과 실제 행, 플랜 변화, 복제 지연 | 특정 SQL·플랜·통계·복제 문제인지 |
| 4. 변경 전 롤백 기준 | 바꾸면 무엇을 되돌릴 수 있는가 | 바꿀 것 하나, 성공 기준, 중단 기준, 되돌리는 명령 | 이번 조치가 감이 아닌 근거 있는 조치인지 |

---

## 1단계 — 증상 분류: 첫 5분은 아무것도 바꾸지 않는다

알림 문구는 증상이지 진단이 아니다. "CPU 98%"는 원인이 아니라 결과다. 첫 5분 동안은 조회만 하고, 아래 여섯 가지를 메모에 적는다. 나중에 장애가 끝나고 사후 분석을 할 때도 이 메모가 출발점이 된다. 다만 이 첫 5분 조회 원칙은 팀이 미리 승인해 둔 긴급 대응 런북(예: 이미 승인된 페일오버·트래픽 차단·세션 종료 절차)의 우선순위를 뒤집는 절대 규칙은 아니다. 승인된 런북이 먼저라면 그 절차를 따르고, 조회는 그다음에 붙인다.

1. **언제 시작됐나** — 알림 시각, 첫 에러 시각, 마지막 정상 응답 시각
2. **무엇이 느린가** — 전체 화면인지 특정 기능인지, 읽기인지 쓰기인지
3. **어디까지인가** — 한 인스턴스만인지, 모든 인스턴스인지, 읽기 리플리카만인지
4. **무엇이 바뀌었나** — 배포, 스키마 변경, 통계 수집, 백업, 배치, 트래픽 이벤트
5. **에러가 있는가** — 타임아웃, 데드락, 연결 거부. Oracle `ORA-` 코드, PostgreSQL `SQLSTATE`, MySQL 에러 번호를 그대로 적는다
6. **자원이 한도에 닿았는가** — CPU, I/O, 그리고 연결 수

### 증상별로 먼저 볼 곳

| 증상 | 먼저 의심할 곳 | 다음 단계에서 보는 것 |
|---|---|---|
| 모든 요청이 갑자기 느리다 | 시스템 자원 포화, 연결 포화 | 활성 세션 대기 분포 (2단계) |
| 특정 기능만 느리다 | 특정 SQL의 플랜·통계, 락 | 블로킹 체인 (2단계) → 실행계획 (3단계) |
| 쓰기만 느리다 | 커밋 경로(로그·redo I/O), 락 | 로그 쓰기 대기, 트랜잭션 대기 (2단계) |
| 읽기만 느리다 | 플랜, 버퍼 캐시, 복제 지연 | 실행계획, 복제 지연 (3단계) |
| 연결이 거부된다 | 최대 연결 수, 메모리 | 연결 수 대비 한도 (아래) |
| 한 노드만 이상하다 | 리플리카 지연, 노드 장애 | 복제 상태 (3단계) |
| 주기적으로 반복된다 | 배치, 백업, 통계 수집·VACUUM | 실행 시각과 이력 로그 |

### 연결 포화인지 한 줄로 확인하기

연결 수는 장애의 원인이기도 하고 결과이기도 하다. 현재 연결 수와 한도를 나란히 본다.

```sql
-- Oracle: 세션·프로세스 한도 대비 사용량
SELECT resource_name, current_utilization, limit_value, max_utilization
FROM   v$resource_limit
WHERE  resource_name IN ('sessions', 'processes');
```

```sql
-- PostgreSQL: 현재 연결 수와 max_connections
SELECT count(*) AS connections,
       current_setting('max_connections')::int AS max_connections
FROM   pg_stat_activity;
```

```sql
-- MySQL 8.0: 현재 연결 수와 한도
SHOW GLOBAL STATUS LIKE 'Threads_connected';
SHOW GLOBAL VARIABLES LIKE 'max_connections';
```

> `v$resource_limit`의 `limit_value`가 `UNLIMITED`으로 나오는 항목이 있다. Oracle은 `processes`와 `sessions` 파라미터, OS 프로세스 한도(`ulimit -u`)를 함께 본다. PostgreSQL은 슈퍼유저 예약 연결(`superuser_reserved_connections`)이 있어 실제 여유는 `max_connections`보다 조금 작다.

여기서 "연결이 꽉 찼다"가 확인되면 원인의 절반은 찾은 것이다. 다만 연결을 늘리는 것은 처방이 아니다. 연결이 쌓인 이유(느린 쿼리, 커넥션 풀 설정, 배치 동시 실행)를 2~3단계에서 본다.

---

## 2단계 — 대기·락·세션: 지금 누가 무엇을 기다리는가

장애 순간의 DB 세션은 대개 일이 많아서가 아니라 **무언가를 기다려서** 느리다. 그래서 CPU 사용률 다음으로 봐야 할 것은 활성 세션의 대기 분포다. 상위 대기 유형이 CPU인지, I/O인지, 락인지에 따라 3단계에서 보는 화면이 달라진다.

### Oracle

```sql
-- Oracle 19c: 지금 대기 중인 활성 사용자 세션의 대기 클래스 분포 (STATE = 'WAITING'만)
SELECT NVL(wait_class, 'Other') AS wait_class,
       COUNT(*)                 AS waiting_sessions
FROM   v$session
WHERE  status = 'ACTIVE'
  AND  state  = 'WAITING'
  AND  type   = 'USER'
GROUP  BY wait_class
ORDER  BY waiting_sessions DESC;
```

```sql
-- Oracle 19c: 지금 대기 중이 아닌 활성 사용자 세션 수 (CPU에서 실행 중)
SELECT COUNT(*) AS on_cpu_sessions
FROM   v$session
WHERE  status = 'ACTIVE'
  AND  (state IS NULL OR state <> 'WAITING')
  AND  type   = 'USER';
```

`wait_class`는 지금 대기 중이 아닌 세션에도 **마지막 대기 이벤트의 클래스**가 남아 있다. 그래서 `NVL(wait_class, 'CPU')`만으로는 CPU에서 실행 중인 세션과 마지막 대기를 구분할 수 없다. 현재 대기 중인 세션은 `STATE = 'WAITING'`으로 걸러야 하고, 활성 세션 중 대기 밖의 세션을 CPU 실행 쪽으로 따로 센다. 예를 들어 `WAITING` 상위 클래스가 `Application`·`Concurrency`·`Cluster` 등으로 나오면 CPU 포화보다는 락·경합 대기를 먼저 의심한다. RAC이면 `v$session` 대신 `gv$session`에 `inst_id`를 붙여 본다.

```sql
-- Oracle 19c: 다른 세션을 막고 있는 세션(블로킹 체인)
SELECT sid,
       serial#,
       username,
       sql_id,
       event,
       blocking_session,
       seconds_in_wait
FROM   v$session
WHERE  blocking_session IS NOT NULL
ORDER  BY seconds_in_wait DESC;
```

`blocking_session`이 채워진 세션은 락을 기다리고 있다는 뜻이다. `event`가 `enq: TX - row lock contention`이면 행 락, `library cache lock`이나 `row cache lock`이면 DDL·딕셔너리 경합을 먼저 의심한다. 중요한 것은 오래 기다린 세션이 아니라 **체인의 뿌리**(`blocking_session`이 없는 가장 위쪽 세션)다.

### PostgreSQL

```sql
-- PostgreSQL 14+: 활성 세션의 대기 유형 분포 (NULL은 '관측 시 보고된 대기 없음')
SELECT COALESCE(wait_event_type, '(none reported)') AS wait_type,
       COALESCE(wait_event, '(none reported)')      AS wait_event_name,
       count(*) AS sessions
FROM   pg_stat_activity
WHERE  state = 'active'
  AND  pid <> pg_backend_pid()
GROUP  BY wait_event_type, wait_event
ORDER  BY sessions DESC
LIMIT  15;
```

`wait_event_type`이 NULL이면 그 관측 시점에 **보고된 대기가 없다**는 뜻이지, CPU를 쓰고 있다고 확정하는 값은 아니다. 실제로 계산 중인 세션도 NULL이 되지만, 관측 순간 대기 필드가 비어 있을 뿐인 세션도 있으므로 활성 세션 수(`pg_stat_activity`의 `state = 'active'`)와 CPU 사용률을 함께 본다. 주요 유형은 `Lock`(관계·튜플·트랜잭션 ID 락), `IO`(파일 읽기·쓰기), `LWLock`(내부 경량 락), `Timeout`, `Client`다. `Client`의 `ClientRead`는 앱이 다음 요청을 보내길 기다리는 상태라 느린 쿼리와는 다르다.

```sql
-- PostgreSQL 14+: 락을 기다리는 세션과 그 세션을 막는 PID
SELECT pid,
       usename,
       state,
       wait_event_type,
       wait_event,
       pg_blocking_pids(pid) AS blocked_by,
       now() - xact_start   AS xact_age,
       left(query, 80)      AS query
FROM   pg_stat_activity
WHERE  cardinality(pg_blocking_pids(pid)) > 0
ORDER  BY xact_age DESC NULLS LAST;
```

`pg_blocking_pids(pid)`가 비어 있지 않으면 락 대기다. `xact_age`가 긴 세션이 뿌리일 가능성이 크다. 특히 `idle in transaction` 상태로 오래 남은 세션은 트랜잭션 ID 락과 스냅샷을 붙잡고 VACUUM을 막는다. 아래 쿼리로 긴 트랜잭션과 놀고 있는 트랜잭션을 같이 본다.

```sql
-- PostgreSQL 14+: 오래 열려 있는 트랜잭션 (idle in transaction 포함)
SELECT pid, state,
       now() - xact_start   AS xact_age,
       now() - state_change AS state_age,
       left(query, 80)      AS query
FROM   pg_stat_activity
WHERE  xact_start IS NOT NULL
ORDER  BY xact_start
LIMIT  10;
```

> 일반 계정은 다른 세션의 `query`가 `<insufficient privilege>`로 가려질 수 있다. `pg_read_all_stats` 멤버나 슈퍼유저로 조회한다. `pg_stat_activity`는 기본 설정에서도 대기 유형과 PID는 보인다.

### MySQL

```sql
-- MySQL 8.0: 세션 상태 분포
SELECT COALESCE(NULLIF(state, ''), command) AS session_state,
       COUNT(*) AS sessions
FROM   information_schema.processlist
WHERE  command <> 'Daemon'
GROUP  BY COALESCE(NULLIF(state, ''), command)
ORDER  BY sessions DESC;
```

DDL이 오래 잡고 있는 **메타데이터 락**은 `STATE`에 `Waiting for table metadata lock`으로 보인다. 반면 InnoDB **행 락**은 processlist의 상태만으로는 잘 드러나지 않는다. 아래 뷰를 본다.

```sql
-- MySQL 8.0: InnoDB 락 대기 (sys.innodb_lock_waits)
SELECT wait_age,
       locked_table,
       waiting_pid,
       left(waiting_query, 80)  AS waiting_query,
       blocking_pid,
       left(blocking_query, 80) AS blocking_query
FROM   sys.innodb_lock_waits
ORDER  BY wait_age DESC;
```

MySQL 8.0은 `sys.innodb_lock_waits`(내부적으로 `performance_schema.data_lock_waits`)를 쓴다. MySQL 5.7에는 `information_schema.innodb_lock_waits`가 있다. `sys.innodb_lock_waits`에는 `sql_kill_blocking_query`, `sql_kill_blocking_connection` 컬럼처럼 KILL 문을 만들어 주는 값도 있지만, 그대로 실행하지 말고 4단계의 롤백 기준을 먼저 확인한다.

```sql
-- MySQL 8.0: 열려 있는 InnoDB 트랜잭션
SELECT trx_id, trx_state, trx_started,
       TIMESTAMPDIFF(SECOND, trx_started, NOW()) AS trx_age_sec,
       trx_rows_locked, trx_rows_modified,
       left(trx_query, 80) AS trx_query
FROM   information_schema.innodb_trx
ORDER  BY trx_started
LIMIT  10;
```

> `information_schema.processlist`는 `PROCESS` 권한이 없으면 자기 세션만 보인다. `innodb_trx`는 `PROCESS` 권한이 있어야 전체가 보인다.

### 세션을 죽이기 전에 확인할 세 가지

블로킹 세션을 찾았을 때 바로 KILL로 가면 안 되는 이유가 있다.

- **트랜잭션 크기** — 큰 트랜잭션이 잡고 있는 세션을 끊으면 롤백이 뒤에서 오래 걸린다. Oracle은 `ALTER SYSTEM KILL SESSION` 뒤에도 트랜잭션 롤백이 계속되고, MySQL은 연결을 끊으면 그 트랜잭션이 롤백되며, PostgreSQL은 `pg_terminate_backend`가 백엔드를 종료한다. 롤백 자체가 부하가 될 수 있다.
- **이 세션이 해도 되는 일인지** — 배치, 마이그레이션, 통계 수집 스크립트처럼 중간에 끊으면 재실행이 필요한 작업인지 확인한다.
- **더 가벼운 선택지** — PostgreSQL은 `pg_cancel_backend(pid)`로 현재 쿼리만 취소할 수 있다. 애플리케이션 레벨에서 해당 기능만 잠시 막는 방법도 있다.

---

## 3단계 — 실행계획·복제 지연: 왜 오래 걸리는가

2단계에서 대기 유형이 좁혀지면, 이제 그 일을 만든 SQL과 복제 상태를 본다. 여기서 핵심은 "같은 SQL이 같은 데이터에서 언제부터 다르게 실행되는가"다.

### 공통으로 던지는 다섯 가지 질문

1. 상위 SQL은 무엇인가 — 호출 횟수가 아니라 **대기 시간 기준** 상위
2. 한 SQL인가 여러 SQL인가 — 하나면 그 SQL의 플랜, 여러 개면 공통 자원(통계·I/O)
3. 추정 행 수와 실제 행 수가 비슷한가 — 크게 다르면 통계나 조건 선택도가 문제다
4. 플랜이 바뀌었나 — 통계 수집, 인덱스 변경, 바인드 값·파라미터 변화
5. 읽기 리플리카라면 복제 지연이 있는가 — 낡은 데이터를 보거나 지연된 상태인가

### Oracle

```sql
-- Oracle 19c: 최근 30분 ASH 표본에서 상위 SQL
SELECT sql_id, COUNT(*) AS ash_samples
FROM   v$active_session_history
WHERE  sample_time > SYSTIMESTAMP - INTERVAL '30' MINUTE
GROUP  BY sql_id
ORDER  BY ash_samples DESC
FETCH  FIRST 10 ROWS ONLY;
```

ASH·AWR는 Oracle Diagnostic Pack 라이선스가 적용되는 화면이다. 라이선스가 없는 환경이면 `v$session`의 `sql_id`와 `v$sql`을 같은 관점으로 본다.

```sql
-- Oracle 19c: 커서의 실제 실행 통계와 플랜
SELECT *
FROM   TABLE(DBMS_XPLAN.DISPLAY_CURSOR('<sql_id>', NULL, 'ALLSTATS LAST'));
```

`ALLSTATS LAST`에서 `A-Rows`(실제 행)가 보이려면 그 커서에 실행 통계가 수집돼 있어야 한다. 없으면 `/*+ GATHER_PLAN_STATISTICS */` 힌트를 붙여 한 번 실행하거나 세션의 `STATISTICS_LEVEL`을 `ALL`로 두고 확인한다. `E-Rows`(추정)와 `A-Rows`(실제)가 크게 어긋나면 통계가 오래됐거나 조건 선택도가 나쁘다는 뜻이다.

```sql
-- Oracle: 통계가 오래된 테이블 후보 (대량 스키마에서는 조건을 좁혀서)
SELECT owner, table_name, stale_stats, last_analyzed
FROM   dba_tab_statistics
WHERE  stale_stats = 'YES'
ORDER  BY last_analyzed;
```

### PostgreSQL

```sql
-- PostgreSQL 14+: pg_stat_statements 상위 쿼리 (총 실행 시간 기준)
SELECT queryid, calls,
       round(total_exec_time::numeric, 1) AS total_ms,
       round(mean_exec_time::numeric, 1)  AS mean_ms,
       rows,
       left(query, 80) AS query
FROM   pg_stat_statements
WHERE  query NOT ILIKE '%pg_stat_statements%'
ORDER  BY total_exec_time DESC
LIMIT  10;
```

`pg_stat_statements`는 `shared_preload_libraries`에 등록돼 있어야 수집된다. PostgreSQL 13에서 `total_time`·`mean_time`이 `total_exec_time`·`mean_exec_time`으로 바뀌었으니 이전 버전에서는 컬럼 이름이 다르다.

```sql
-- PostgreSQL 14+: 운영에서는 먼저 계획만 본다 (문장을 실행하지 않음)
EXPLAIN
SELECT ...;
```

```sql
-- PostgreSQL 14+: 실제 실행 통계와 버퍼 사용량 (문장을 실제로 실행함 — 승인된 검증 환경에서만)
EXPLAIN (ANALYZE, BUFFERS)
SELECT ...;
```

`EXPLAIN ANALYZE`는 문장을 **실제로 실행한다.** `SELECT`도 예외가 아니다. 결과를 만들기 위해 함수·서브쿼리·스캔이 그대로 돌고, 부하와 잠금이 발생할 수 있다. 그래서 운영에서는 일반 `EXPLAIN`과 이미 수집된 통계(`pg_stat_statements`, `pg_stat_user_tables` 등)부터 보고, `EXPLAIN (ANALYZE, BUFFERS)`는 승인된 검증 환경(스테이징·테스트 DB·리플리카)에서만 실행한다. `UPDATE`·`DELETE`·`INSERT`에 운영에서 붙이면 데이터가 바뀐다. 부득이한 검증에서 트랜잭션 안에서 실행하고 롤백하더라도 시퀀스(`nextval`)는 되돌아오지 않고, 트리거·잠금 같은 부작용도 남는다. 가능하면 스테이징이나 리플리카에서 먼저 본다.

읽을 때는 `rows`(추정)와 `actual rows`, `loops`를 같이 본다. 예를 들어 Nested Loop 안쪽 노드가 `loops=50000`, `actual rows=1`이면 루프 수만큼 반복한 것이다. `Buffers: shared read`가 크면 캐시 미스, `shared hit`가 크면 논리 읽기가 많은 것이다.

### MySQL

```sql
-- MySQL 8.0: performance_schema 다이제스트 상위 SQL (총 대기 시간 기준)
SELECT left(digest_text, 80) AS digest_text,
       count_star AS execs,
       ROUND(sum_timer_wait / 1000000000000, 1) AS total_sec,
       ROUND(avg_timer_wait / 1000000000, 1)    AS avg_ms,
       sum_rows_examined,
       sum_rows_sent
FROM   performance_schema.events_statements_summary_by_digest
ORDER  BY sum_timer_wait DESC
LIMIT  10;
```

타이머 단위는 피코초다. `sum_timer_wait`는 1조로 나누면 초, `avg_timer_wait`는 10억으로 나누면 밀리초다. `sum_rows_examined`가 `sum_rows_sent`보다 훨씬 크면 읽은 행에 비해 결과가 적다는 뜻이라 인덱스와 조건을 먼저 본다.

```sql
-- MySQL 8.0.18+: 실제 실행 통계 (문장을 실제로 실행함 — 승인된 검증 환경에서만)
EXPLAIN ANALYZE
SELECT ...;
```

일반 `EXPLAIN`은 `type`(ALL이면 전체 스캔), `key`(사용한 인덱스), `rows`(추정 행), `filtered`, `Extra`(Using filesort, Using temporary 등)를 본다. `EXPLAIN ANALYZE`는 각 단계의 실제 행 수와 시간을 보여주지만 문장을 실제로 실행하므로, 8.0.18 이상에서도 `SELECT`를 포함해 운영에서는 쓰지 않고 승인된 검증 환경에서만 사용한다. 쓰기 문장에 쓰면 데이터가 바뀐다.

### 복제 지연 — 읽기 리플리카라면 먼저 확인한다

애플리케이션이 읽기 리플리카로 보내고 있다면, 주 DB가 멀쩡해도 리플리카가 뒤처져서 장애처럼 보일 수 있다. 반대로 리플리카 지연이 오래 누적되면 장애 조치(failover) 때 데이터 손실 위험도 커진다.

```sql
-- Oracle (Data Guard 사용 시): 전송 지연과 적용 지연
SELECT name, value, time_computed
FROM   v$dataguard_stats
WHERE  name IN ('transport lag', 'apply lag');
```

```sql
-- PostgreSQL 14+: 주 DB에서 본 스탠바이별 전송·적용 위치
SELECT client_addr,
       state,
       sent_lsn,
       write_lsn,
       flush_lsn,
       replay_lsn,
       pg_wal_lsn_diff(pg_current_wal_lsn(), replay_lsn) AS replay_lag_bytes,
       reply_time
FROM   pg_stat_replication;
```

```sql
-- PostgreSQL 14+: 스탠바이에서 본 마지막 재생 시각 기준 지연
SELECT pg_is_in_recovery() AS is_standby,
       now() - pg_last_xact_replay_timestamp() AS replay_delay;
```

```sql
-- MySQL 8.0.22+: 리플리카 상태 (이전 버전은 SHOW SLAVE STATUS)
SHOW REPLICA STATUS;
```

MySQL은 출력에서 `Replica_IO_Running`과 `Replica_SQL_Running`이 `Yes`인지, `Seconds_Behind_Source`가 어느 정도인지, `Last_Error`가 비어 있는지 본다. 8.0.22 이전 이름은 `Slave_IO_Running`, `Slave_SQL_Running`, `Seconds_Behind_Master`다. `Seconds_Behind_Source`는 원본 트랜잭션 시각 기준이라 트래픽이 없을 때는 실제보다 작게 보이거나 NULL일 수 있다. LSN 차이(`pg_wal_lsn_diff`)나 적용 지연처럼 다른 지표와 교차 확인한다.

PostgreSQL 스탠바이의 `now() - pg_last_xact_replay_timestamp()`도 주 DB에 쓰기가 없으면 값이 커 보인다. 지연이 의심되면 `pg_stat_replication`의 `replay_lag`·LSN 차이를 함께 본다.

### 플랜이 갑자기 바뀌는 흔한 원인

| 원인 | Oracle | PostgreSQL | MySQL |
|---|---|---|---|
| 통계가 오래됨 | `dba_tab_statistics.stale_stats` | autovacuum·`ANALYZE` 이후 통계 변경 | InnoDB 통계 자동 재계산 |
| 조건 선택도 편차 | 히스토그램·바인드 피킹 | 조건별 추정 행 급변, 확장 통계 | 인덱스 다이브, 범위 조건 |
| 실행 계획 캐시 | 커서 무효화·자식 커서 | prepared statement의 generic/custom 플랜 | 플랜 캐시·다이제스트 |
| 구조 변경 | 인덱스 추가·삭제, 컬럼 변경 | 인덱스 변경, 통계 대상 변경 | 인덱스·컬럼 변경 |

플랜 문제를 확인했을 때 `/*+ INDEX */` 같은 힌트나 강제 플랜부터 넣는 것은 마지막 수단이다. 먼저 통계를 최신으로 만들거나, 조건·인덱스·쿼리 자체를 손볼 수 있는지 본다. 힌트는 원인을 덮을 뿐이다.

---

## 4단계 — 변경 전 롤백 기준: 되돌리는 방법을 먼저 적는다

3단계까지 와도 원인이 100% 확실하지 않을 때가 많다. 그래서 마지막 관문은 "무엇을 바꿀 것인가"가 아니라 **"바꾼 뒤 무엇을 보고 멈출 것인가"**다. 변경을 실행하기 전에 아래 다섯 칸을 메모에 적는다. 한 칸이라도 비면 아직 변경할 때가 아니다.

1. **바꿀 것** — 한 번에 하나. 파라미터 하나, 인덱스 하나, 세션 하나
2. **근거** — 2~3단계에서 본 수치와 시각. "느낌"이 아니라 뷰와 로그에서 나온 값
3. **성공 기준** — 무엇이 얼마나 내려가면 유지할 것인가
4. **중단·롤백 기준** — 언제 되돌릴 것인가. 예: 변경 후 10분 안에 상위 대기 이벤트가 그대로면 원인이 아니라고 보고 되돌린다. 에러율이 오르거나 복제 지연이 기준을 넘으면 즉시 되돌린다
5. **되돌리는 명령** — 실행 전에 그대로 적어 둔다. 머릿속에 있으면 되돌리는 순간 틀린다

### 자주 하는 변경과 되돌리기

| 변경 | 되돌리기 | 주의 |
|---|---|---|
| 세션 종료 | 되돌릴 수 없음. 트랜잭션은 롤백된다 | 큰 트랜잭션이면 롤백이 오래 걸린다. Oracle `ALTER SYSTEM KILL SESSION`, PostgreSQL `pg_terminate_backend`, MySQL `KILL` |
| 인덱스 추가 | `DROP INDEX` | PostgreSQL `CREATE INDEX CONCURRENTLY`는 트랜잭션 안에서 못 쓰고 실패하면 INVALID 인덱스가 남는다. MySQL은 `ALGORITHM=INPLACE, LOCK=NONE`이 안 되면 테이블 복사로 떨어질 수 있다 |
| 파라미터 변경 | 원래 값으로 되돌린다 | PostgreSQL은 `ALTER SYSTEM` 뒤 `pg_reload_conf()` 또는 재시작. MySQL `SET GLOBAL`은 재시작 시 사라지며, `SET PERSIST`는 런타임 값과 영속값을 각각 변경 전 기준으로 되돌려야 한다. Oracle은 `SCOPE=BOTH`와 `SCOPE=SPFILE` 차이를 확인 |
| DDL·스키마 변경 | 별도 롤백 스크립트 필요 | 즉시 되돌리기 어려운 경우가 많다. 트래픽 적은 시간에 별도 창으로 한다 |
| 재시작·페일오버 | 사실상 되돌리기 불가 | 원인을 확인하기 전에는 최후 수단으로만 |

> **MySQL `SET PERSIST`를 되돌릴 때** — `SET PERSIST`는 런타임 값과 `mysqld-auto.cnf`의 영속값을 함께 바꾼다. `SET PERSIST … = DEFAULT`는 **원래 값이 아니라 그 변수의 기본값**을 저장하므로, 변경 전 값이 기본값과 다르면 원래대로 돌아오지 않는다. 변경 전에 `SELECT @@global.변수명`과 `SELECT * FROM performance_schema.persisted_variables WHERE VARIABLE_NAME = '변수명'`으로 런타임 값과 영속값을 각각 적어 두고, 되돌릴 때도 두 곳을 각각 변경 전 기준으로 복원한다. `RESET PERSIST 변수명`(전체는 `RESET PERSIST`)은 `mysqld-auto.cnf`에 저장된 항목을 삭제할 뿐이며, 이미 바뀐 런타임 값은 그대로 남는다. 런타임 값은 별도로 `SET GLOBAL`로 변경 전 값에 맞춰 되돌린다.

### 하지 말아야 할 것

- **확인 없이 인덱스를 추가한다** — 실행계획과 대기를 먼저 본다. 늘어난 인덱스는 쓰기와 통계 비용을 키운다.
- **"일단 세션 다 죽인다"** — 차단 체인의 뿌리만 본다. 뿌리를 끊는 것이 가장 적고 빠른 조치인 경우가 많지만, 롤백 비용을 먼저 확인한다.
- **CPU만 보고 파라미터를 올린다** — CPU가 높은 이유가 락 스핀인지 실제 계산인지 구분한다.
- **장애 중에 대량 통계 수집·DDL·백업을 돌린다** — I/O와 락을 더 키운다.
- **원인 확인 전에 재시작하거나 페일오버한다** — 증거를 통째로 잃는다.

### 변경 후에는 같은 방법으로 다시 잰다

변경 전에 본 뷰, 같은 필터, 같은 시간대의 지표를 5분 뒤와 15분 뒤에 다시 본다. 다른 자원으로 문제를 옮기지 않았는지도 확인한다. 예를 들어 락 대기를 줄이려고 세션을 정리했는데 I/O 대기가 올라갔다면 원인은 다른 곳이었던 것이다. 장애가 끝나면 30분 안에 타임라인(시각, 관찰, 실행한 명령, 결과)을 남긴다. 다음 새벽 알림에서 이 기록이 첫 5분을 줄여 준다.

---

## 새벽 알림 대응 체크리스트

- [ ] 시각·범위·최근 변경·에러를 적었다 (1단계)
- [ ] 연결 수와 한도를 확인했다 (1단계)
- [ ] 활성 세션의 대기 분포를 봤다 (2단계)
- [ ] 블로킹 체인의 뿌리를 찾았다 (2단계)
- [ ] 상위 SQL과 실행계획, 추정 행과 실제 행을 비교했다 (3단계)
- [ ] 읽기 리플리카라면 복제 지연을 확인했다 (3단계)
- [ ] 바꿀 것 하나, 성공 기준, 중단 기준, 되돌리는 명령을 적었다 (4단계)
- [ ] 변경 후 같은 지표를 같은 방법으로 다시 쟀다 (4단계)

순서를 지키면 새벽에 머리가 흐려도 덜 틀린다. 정답을 외우는 것보다 이 순서를 몸에 익히는 편이 낫다.

<div class="related-db" role="note" aria-label="관련 DB 글">
<p class="related-db-title">같이 보면 좋은 DB 글</p>
<ul>
<li><a href="/posts/2026-12-18-first-5-minutes-db-incident/">새벽 3시 DB 장애, 첫 5분에 무엇을 보는가 — 진단 SQL 9개와 판단 기준</a> <span class="related-db-tag">PostgreSQL · MySQL</span></li>
<li><a href="/posts/2026-12-22_oracle-log-file-sync-cbc-latch/">Oracle AWR log file sync vs latch: cache buffers chains — 커밋 대기와 핫 블록</a> <span class="related-db-tag">Oracle</span></li>
<li><a href="/posts/2026-12-18-pg-stat-statements-slow-queries/">느린 쿼리 Top N, pg_stat_statements로 5분 안에 뽑는 법</a> <span class="related-db-tag">PostgreSQL</span></li>
<li><a href="/posts/2026-12-16-mysql-index-not-used-5-cases/">인덱스가 있는데 왜 풀스캔일까 — MySQL 8.0에서 옵티마이저가 인덱스를 건너뛰는 5가지 (20만 행 실측)</a> <span class="related-db-tag">MySQL</span></li>
</ul>
</div>

<div class="post-cta" role="note" aria-label="인프런 DB 실무 가이드 안내">
<p class="post-cta-kicker">📚 인프런 실무 가이드 · PDF 85쪽 4권</p>
<p class="post-cta-title">장애 대응 순서를 더 체계적으로 정리하고 싶다면</p>
<p class="post-cta-sub">미니데이터의 DB 실무 가이드 4권을 인프런에서 확인해 보세요. Vol.1 미리보기로 내용과 난이도를 먼저 확인할 수 있습니다. 이 강의는 <strong>PDF 중심 강의</strong>입니다. Vol.1 공통 기초(SQL 튜닝·장애 대응) 22쪽, Vol.2 Oracle 심화 22쪽, Vol.3 MySQL·PostgreSQL 심화 23쪽, Vol.4 AI×DB 18쪽으로 합계 85쪽 4권입니다.</p>
<p class="post-cta-price">정가 42,900원 · 현재 페이지 표시 기준 30,030원(인프런 사랑주간 30% 할인, 12/29 종료 예정 — 상시 할인 아님)</p>
<p class="post-cta-btns"><a class="post-cta-btn primary" href="https://www.inflearn.com/course/dont-guess-when-your?cid=346266" target="_blank" rel="noopener">인프런 실무 가이드 미리보기 →</a></p>
<p class="post-cta-note">가격과 할인은 인프런 페이지에 표시되는 기준입니다. 프로모션이 끝나면 정가로 표시됩니다. 강의 페이지에서 구성과 Vol.1 미리보기를 먼저 확인하세요.</p>
</div>

---

> 이 글은 Oracle 19c, PostgreSQL 14+, MySQL 8.0 문서 기준으로 정리한 일반 진단 절차다. SQL은 진단 예시이며 운영 DB에 그대로 실행하지 않는다. 실제 조치는 대상 시스템의 버전·권한·구성과 팀의 변경 절차를 확인한 뒤 진행한다.
