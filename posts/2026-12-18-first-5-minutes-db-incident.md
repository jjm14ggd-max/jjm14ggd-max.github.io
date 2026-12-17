---
title: "새벽 3시 DB 장애, 첫 5분에 무엇을 보는가 — 진단 SQL 9개와 판단 기준"
date: 2026-12-18
series: "운영 설계 노트 · DB 장애 대응 런북"
tags: [PostgreSQL, MySQL, 장애대응, 락, 실행계획, DBA]
summary: "장애 알림을 받고 DB에 붙은 뒤 처음 5분은 '고치는 시간'이 아니라 '좁히는 시간'입니다. 락 대기 체인, idle in transaction, 커넥션 포화, dead tuple·복제 지연, 추정 오차를 PostgreSQL과 MySQL 두 벌의 읽기 전용 SQL로 확인하는 순서와, 그 값이 나왔을 때 무엇을 하는지 임계값 표로 정리했습니다. 장애 중에 하면 안 되는 조치와 그 이유도 함께 적었습니다."
---

> **운영 설계 노트 · DB 장애 대응 런북**
> 범위: 이 글의 SQL은 PostgreSQL 13~16과 MySQL 8.0 기준이며 전부 SELECT(읽기 전용)입니다. 수치가 인용된 곳은 앞선 실측 글의 값이고, 임계값은 문서와 운영 관례이므로 환경마다 다릅니다.
> 요약: 첫 5분에 보는 것은 다섯 가지입니다. **누가 막고 있는가 / 무엇을 기다리는가 / 커넥션이 남았는가 / 디스크가 차는 이유가 무엇인가 / 계획이 왜 달라졌는가.**

---

## 0. 장애 중에 "고치지" 않는 이유

장애 문자가 오면 손이 먼저 움직입니다. 서비스를 재시작하고, 인덱스를 만들고, 긴 쿼리를 죽입니다. 그중 절반은 증상을 지우고 원인을 남깁니다. 재시작 한 번으로 5분이 사라지고, 같은 장애가 두 시간 뒤에 다시 옵니다.

첫 5분의 목표는 하나입니다. **"지금 이 순간 이 DB에서 무엇이 무엇을 기다리고 있는가"를 한 문장으로 말할 수 있게 되는 것.** 그 문장이 나오면 조치는 저절로 정해지고, 그 문장이 안 나오면 어떤 조치도 도박입니다.

그래서 순서를 고정합니다.

| 분 | 확인 | 답하는 질문 |
|---|---|---|
| 0~1분 | 락 대기 체인 | 누가 누구를 막고 있는가 |
| 1~2분 | 대기 이벤트 / 상태 분포 | CPU인가, IO인가, 락인가 |
| 2~3분 | 커넥션 포화 | 새 요청을 받을 자리가 있는가 |
| 3~4분 | 용량·복제·dead tuple | 디스크가 차는 이유가 무엇인가 |
| 4~5분 | 실행계획·통계 | 계획이 왜 달라졌는가 |
| 이후 | 완화 → 기록 → 재발 방지 | 무엇을 되돌리고 무엇을 남기는가 |

장애 대응에서 가장 비싼 것은 시간이 아니라 **정보의 순서**입니다. 같은 SQL도 순서가 틀리면 엉뚱한 결론을 줍니다.

## 1. 1분 — 락 대기 체인

"느리다"의 절반은 락입니다. PostgreSQL 9.6 이후에는 대기자와 차단자를 한 번에 볼 수 있습니다.

```sql
-- PostgreSQL: 지금 락을 기다리는 세션과, 그 세션을 막고 있는 PID
SELECT w.pid                          AS waiting_pid,
       pg_blocking_pids(w.pid)        AS blocker_pids,
       w.state,
       now() - w.xact_start           AS waiting_xact_age,
       w.wait_event_type, w.wait_event,
       left(w.query, 80)              AS waiting_query
FROM pg_stat_activity w
WHERE cardinality(pg_blocking_pids(w.pid)) > 0
ORDER BY w.xact_start;
```

차단자의 상태를 이어서 봅니다. 여기서 갈립니다.

```sql
-- 차단 세션이 'idle in transaction'이면 애플리케이션 버그, 'active'면 무거운 쿼리
SELECT pid, state,
       now() - state_change  AS state_age,
       now() - xact_start    AS xact_age,
       wait_event_type, wait_event,
       left(query, 120)      AS query
FROM pg_stat_activity
WHERE pid = ANY (pg_blocking_pids(<기다리는_pid>));
```

MySQL 8.0은 `performance_schema.data_lock_waits`가 같은 정보를 줍니다. `SHOW ENGINE INNODB STATUS`를 눈으로 읽지 않아도 됩니다.

```sql
-- MySQL 8.0: 대기 중인 트랜잭션과 그를 막는 트랜잭션
SELECT w.REQUESTING_ENGINE_TRANSACTION_ID AS waiting_trx,
       w.BLOCKING_ENGINE_TRANSACTION_ID   AS blocker_trx,
       w.OBJECT_SCHEMA, w.OBJECT_NAME, w.INDEX_NAME,
       w.LOCK_TYPE, w.LOCK_MODE,
       t.trx_state, t.trx_started,
       TIMESTAMPDIFF(SECOND, t.trx_started, NOW()) AS blocker_age_sec,
       LEFT(t.trx_query, 80) AS blocker_query
FROM performance_schema.data_lock_waits w
JOIN information_schema.INNODB_TRX t
  ON t.trx_id = w.BLOCKING_ENGINE_TRANSACTION_ID
ORDER BY blocker_age_sec DESC;
```

읽는 법은 단순합니다.

- **차단자가 `idle in transaction`이고 나이가 분 단위** → 애플리케이션이 커밋을 안 했습니다. 그 세션을 죽이는 것이 맞고, 커넥션 풀의 `autocommit`·트랜잭션 경계를 그날 안에 고칩니다.
- **차단자가 `active`이고 쿼리가 하나** → 그 쿼리가 원인입니다. 실행계획을 보고 나서 결정합니다(5분 단계).
- **차단자가 여럿이고 체인이 3단 이상** → 대기 줄이 밀린 상태입니다. 앞에서부터 하나씩 끊습니다. 뒤에서부터 끊으면 아무 일도 일어나지 않습니다.

`idle in transaction`은 락만 잡는 게 아닙니다. PostgreSQL에서 이 세션 하나가 vacuum의 회수 기준(removable cutoff)을 고정시킵니다. 앞선 실측에서 20만 행 테이블의 dead tuple 60만 건 중 **0건**이 지워졌고, 그 트랜잭션이 커밋된 뒤 **3.0초** 만에 전부 회수됐습니다([연구노트 14](/posts/2026-12-11-pg-vacuum-xid-bloat/)). 새벽 장애의 원인이 "어제 저녁에 안 끝난 트랜잭션"인 경우가 실제로 이 모양입니다.

## 2. 2분 — 대기 이벤트로 갈래 나누기

락이 아니면 다음은 대기 이벤트입니다. PostgreSQL에서 `wait_event_type`은 원인의 종류를 알려 줍니다.

```sql
-- PostgreSQL: 상태·대기 이벤트 분포
SELECT state, wait_event_type, wait_event, count(*) AS sessions
FROM pg_stat_activity
WHERE backend_type = 'client backend'
GROUP BY 1, 2, 3
ORDER BY sessions DESC;
```

| 보이는 값 | 의미 | 첫 조치 |
|---|---|---|
| `Lock: transactionid` / `tuple` | 행 락 대기 | 1분 단계로 돌아가 차단자 확인 |
| `IO: DataFileRead` / `BufFileRead` | 디스크 읽기·정렬 스필 | 캐시 적중률, `work_mem` 확인 |
| `LWLock:*` | 내부 자원 경합 | 보통 IO·체크포인트 폭주와 동반 |
| `Client:ClientRead` | 앱이 결과를 안 가져감 | 커넥션 누수·앱 스레드 확인 |
| `CPU` 없음(대기 없이 active) | 순수 연산 | 계획·인덱스 문제 |

MySQL은 `performance_schema.events_waits_summary_global_by_event_name`에서 상위 대기를 봅니다.

```sql
SELECT EVENT_NAME, COUNT_STAR,
       ROUND(SUM_TIMER_WAIT/1e12, 1) AS total_wait_sec,
       ROUND(AVG_TIMER_WAIT/1e9, 2)  AS avg_wait_ms
FROM performance_schema.events_waits_summary_global_by_event_name
WHERE COUNT_STAR > 0
ORDER BY SUM_TIMER_WAIT DESC
LIMIT 10;
```

`wait/io/file/innodb/innodb_data_file`가 위에 있으면 디스크, `wait/synch/...`가 위에 있으면 내부 경합, `wait/io/table/sql/handler`가 위에 있으면 풀스캔입니다. 이름만 읽어도 절반은 정해집니다.

캐시 적중률은 두 엔진 모두 한 줄로 봅니다.

```sql
-- PostgreSQL: 이 데이터베이스의 버퍼 적중률과 임시 파일
SELECT datname,
       ROUND(100.0 * blks_hit / NULLIF(blks_hit + blks_read, 0), 2) AS cache_hit_pct,
       temp_files,
       pg_size_pretty(temp_bytes) AS temp_written
FROM pg_stat_database
WHERE datname = current_database();
```

```sql
-- MySQL: InnoDB 버퍼풀 적중률
SELECT ROUND(100 - (SELECT VARIABLE_VALUE FROM performance_schema.global_status
                    WHERE VARIABLE_NAME = 'Innodb_buffer_pool_reads') * 100.0
                  / NULLIF((SELECT VARIABLE_VALUE FROM performance_schema.global_status
                            WHERE VARIABLE_NAME = 'Innodb_buffer_pool_read_requests'), 0), 2)
       AS buffer_hit_pct;
```

OLTP에서 적중률이 99% 아래로 내려가고 임시 파일이 같이 늘면, 원인은 대개 "정렬·해시가 메모리를 넘겼다"입니다. 앞선 실행계획 글에서 정렬 스필을 `EXPLAIN (ANALYZE, BUFFERS)`로 확인하는 방법을 정리했습니다([실행계획 5분 진단](/posts/2026-12-15-explain-analyze-5min-bottleneck/)).

## 3. 3분 — 커넥션 포화

장애의 상당수는 DB가 아니라 **자리가 없어서** 생깁니다. 새 요청이 붙지 못하면 애플리케이션은 타임아웃을 쌓고, 그 타임아웃이 다시 재시도를 만들어 부하를 두 배로 만듭니다.

```sql
-- PostgreSQL: 최대 연결 대비 사용률
SELECT (SELECT setting::int FROM pg_settings WHERE name = 'max_connections') AS max_conn,
       count(*) AS total,
       count(*) FILTER (WHERE state = 'active')              AS active,
       count(*) FILTER (WHERE state LIKE 'idle%')            AS idle,
       count(*) FILTER (WHERE state LIKE 'idle in transaction%') AS idle_in_tx
FROM pg_stat_activity;
```

```sql
-- MySQL: 연결 수와 상태 분포
SELECT COMMAND, COUNT(*) AS n
FROM information_schema.PROCESSLIST
GROUP BY COMMAND
ORDER BY n DESC;
```

판단은 이렇게 합니다.

- **사용률 80% 초과 + `idle`이 대부분** → 커넥션 풀이 과하게 잡혀 있습니다. 앱 쪽 `max pool size`가 DB의 `max_connections`를 나눠 쓰는 구조인지 확인합니다. DB 설정을 올리는 것은 마지막 수단입니다.
- **`idle in transaction`이 10건 이상** → 1분 단계로 돌아갑니다. 이건 커넥션 문제가 아니라 트랜잭션 경계 문제입니다.
- **`active`가 포화** → 쿼리 자체가 느립니다. 5분 단계로 갑니다.

## 4. 4분 — 디스크가 차는 이유

"디스크 90%" 알림은 원인이 아니라 결과입니다. 세 갈래로만 나눠 보면 됩니다.

**(1) dead tuple이 안 지워졌다** — PostgreSQL.

```sql
SELECT relname, n_live_tup, n_dead_tup,
       ROUND(100.0 * n_dead_tup / NULLIF(n_live_tup + n_dead_tup, 0), 1) AS dead_pct,
       last_autovacuum, last_autoanalyze
FROM pg_stat_user_tables
ORDER BY n_dead_tup DESC
LIMIT 10;
```

dead 비율이 20%를 넘고 `last_autovacuum`이 오래됐다면, 먼저 **막고 있는 트랜잭션**을 찾습니다.

```sql
-- vacuum을 막는 가장 흔한 원인: 오래 열린 트랜잭션
SELECT pid, now() - xact_start AS xact_age, state, left(query, 60)
FROM pg_stat_activity
WHERE xact_start IS NOT NULL
ORDER BY xact_start
LIMIT 10;
```

여기서 잊으면 안 되는 사실이 있습니다. **VACUUM은 파일을 줄이지 않습니다.** 앞선 실측에서 20만 행 × 12패스 UPDATE 후 기본 설정은 127.8MB, 튜닝 설정은 111.0MB까지 부풀었지만 `VACUUM FULL` 기준 실제 크기는 둘 다 48.8MB였습니다. autovacuum 튜닝은 최고점을 낮출 뿐이고, 그 대가는 부하 시간 **+6.3%**였습니다([연구노트 14](/posts/2026-12-11-pg-vacuum-xid-bloat/)). 장애 중에 `VACUUM FULL`을 돌리면 3.3초 동안 모든 세션이 서고 85.3%를 돌려받습니다 — 새벽 3시에도 그 3.3초는 서비스 정지입니다. 공간 회수는 장애가 끝난 뒤 `pg_repack`으로 미루는 것이 순서입니다([bloat 운영 순서](/posts/2026-12-13_pg-autovacuum-bloat-wraparound/)).

**(2) WAL·redo가 쌓였다** — 복제 슬롯이나 체크포인트.

```sql
-- PostgreSQL: 복제 지연(바이트·시간)과 슬롯이 붙잡은 WAL
SELECT client_addr, state, sync_state,
       pg_size_pretty(pg_wal_lsn_diff(pg_current_wal_lsn(), replay_lsn)) AS replay_lag,
       replay_lag AS replay_lag_time
FROM pg_stat_replication;

SELECT slot_name, active,
       pg_size_pretty(pg_wal_lsn_diff(pg_current_wal_lsn(), restart_lsn)) AS retained_wal
FROM pg_replication_slots
ORDER BY pg_wal_lsn_diff(pg_current_wal_lsn(), restart_lsn) DESC;
```

슬롯이 `active = false`인데 `retained_wal`이 기가바이트 단위면, 그 슬롯이 WAL을 붙잡고 디스크를 먹고 있는 것입니다. 지우기 전에 **그 슬롯을 쓰던 소비자가 정말 사라졌는지** 확인해야 합니다. 되살아난 소비자는 처음부터 다시 동기화해야 하고, 그 비용이 디스크보다 클 수 있습니다.

**(3) History List Length가 폭증했다** — MySQL InnoDB의 purge 지연.

```sql
SELECT NAME, COUNT
FROM information_schema.INNODB_METRICS
WHERE NAME IN ('trx_rseg_history_len');
```

100만을 넘고 계속 증가하면 purge가 밀리고 있다는 뜻이고, 원인은 대개 **오래 열린 읽기 트랜잭션**입니다. `SHOW ENGINE INNODB STATUS`의 `TRANSACTIONS` 구간에서 `ACTIVE ... seconds`가 긴 트랜잭션을 찾습니다. Gap lock과 데드락 해부는 [InnoDB 락 글](/posts/2026-12-11-innodb-gap-lock-deadlock/)에 따로 정리해 두었습니다.

## 5. 5분 — 계획이 왜 달라졌는가

여기까지 왔는데 락도 용량도 아니면 쿼리입니다. 이때 가장 많이 나오는 답은 "인덱스가 없어서"가 아니라 **"통계가 바뀌어서"**입니다.

```sql
-- PostgreSQL: 총 실행 시간이 큰 쿼리부터 (pg_stat_statements 필요)
SELECT round(total_exec_time::numeric, 0) AS total_ms,
       calls,
       round(mean_exec_time::numeric, 1) AS mean_ms,
       rows,
       left(query, 90) AS query
FROM pg_stat_statements
ORDER BY total_exec_time DESC
LIMIT 10;
```

```sql
-- MySQL: 누적 지연이 큰 문장 (digest 기준)
SELECT DIGEST_TEXT, COUNT_STAR,
       ROUND(SUM_TIMER_WAIT/1e12, 1) AS total_sec,
       ROUND(AVG_TIMER_WAIT/1e9, 1)  AS avg_ms,
       SUM_ROWS_EXAMINED, SUM_ROWS_SENT
FROM performance_schema.events_statements_summary_by_digest
ORDER BY SUM_TIMER_WAIT DESC
LIMIT 10;
```

`SUM_ROWS_EXAMINED / SUM_ROWS_SENT` 비율이 큰 문장은 "많이 읽고 조금 돌려주는" 쿼리입니다. 인덱스 후보 1순위입니다. 다만 장애 중에 인덱스를 만들면 `CREATE INDEX`의 쓰기 락과 백그라운드 IO가 겹칩니다. PostgreSQL은 `CREATE INDEX CONCURRENTLY`, MySQL 8.0은 `ALGORITHM=INPLACE, LOCK=NONE`이 있지만, 둘 다 **부하가 남아 있는 상태에서는 더 느리고 더 위험**합니다. 인덱스는 장애가 끝난 뒤에 만듭니다.

실행계획은 운영에서 `EXPLAIN (ANALYZE, BUFFERS)`로 직접 재는 것이 가장 정확하지만, 그 쿼리가 다시 실행됩니다. 급하면 `EXPLAIN`(실행 없이)으로 추정 행수와 실제 통계를 비교하고, 추정이 크게 틀린 테이블만 `ANALYZE`합니다.

```sql
-- 추정 행수 vs 실제 행수 비교 (실행 없이)
EXPLAIN SELECT * FROM orders WHERE customer_id = 42 AND status = 'PAID';
SELECT count(*) FROM orders WHERE customer_id = 42 AND status = 'PAID';
```

두 값이 10배 이상 벌어지면 상관 컬럼 문제입니다. MySQL에서 인덱스를 못 타는 다섯 가지 패턴(좌변 가공, 암묵 형변환, 콜레이션 불일치 등)은 [별도 글](/posts/2026-12-16-mysql-index-not-used-5-cases/)에 실행계획과 함께 정리했습니다.

## 6. 판단 기준표

임계값은 정답이 아니라 **대화의 시작점**입니다. 같은 20%도 주문 테이블과 로그 테이블에서 뜻이 다릅니다. 그래서 숫자와 함께 "그때 무엇을 하는지"를 적어 둡니다.

| 항목 | 주의 | 위험 | 그때 하는 일 |
|---|---|---|---|
| 락 대기 세션 수 | 1~3 | 10 이상 또는 체인 3단 | 차단자부터 하나씩 정리 |
| `idle in transaction` | 60초 | 300초 | 세션 종료 + 앱 트랜잭션 경계 수정 |
| 커넥션 사용률 | 70% | 85% | 풀 사이즈 조정, 재시도 백오프 확인 |
| 버퍼 적중률 (OLTP) | 99% | 97% | 스필·풀스캔 확인, 메모리 재산정 |
| dead tuple 비율 | 10% | 20% | 오래된 트랜잭션 확인 → 오프피크 `pg_repack` |
| 복제 지연 | 10초 | 60초 | 소비자·네트워크·대형 트랜잭션 확인 |
| InnoDB History List | 10만 | 100만 | 장기 읽기 트랜잭션 확인 |
| 추정 행수 오차 | 3배 | 10배 | `ANALYZE`, 확장 통계 |

이 표를 그대로 쓰지 말고, 자기 서비스의 정상 범위를 먼저 적어 두는 것이 낫습니다. 장애 중에는 "평소가 얼마였는지"를 기억하지 못합니다.

## 7. 장애 중에 하지 않는 것

- **`VACUUM FULL` / `OPTIMIZE TABLE`** — 공간은 돌려주지만 그 시간만큼 모든 세션이 멈춥니다. 장애 중에는 순서가 반대입니다.
- **인덱스 생성** — IO와 락을 더 씁니다. 원인 후보를 기록만 하고 장애 후에 만듭니다.
- **`max_connections` 상향** — 앱의 재시도 폭주를 그대로 받아 줍니다. 근본은 풀 사이즈와 타임아웃입니다.
- **재시작** — 락·커넥션·버퍼가 한 번에 지워져 증상이 사라집니다. 그 순간 증거도 같이 사라집니다. 재시작하기 전에 `pg_stat_activity`와 대기 이벤트를 파일로 남깁니다.
- **원인 모른 채 파라미터 변경** — 바꾼 값이 기억나지 않으면 다음 장애에서 같은 실험을 반복합니다. 변경은 한 번에 하나, 기록과 함께.

## 8. 첫 5분을 자동으로

이 순서를 매번 손으로 치는 대신, 이 블로그의 무료 도구와 진단 SQL 팩으로 나눠 두었습니다.

- 붙여넣은 SQL이 위험한지 먼저 보려면 → [SQL 위험 패턴 진단기](/tools/sql-checker/)
- 실행계획의 병목 노드를 보고 싶으면 → [실행계획 병목 분석기](/tools/explain-analyzer/)
- 락 대기 체인을 그림처럼 펼쳐 보려면 → [락·데드락 대기 체인 진단기](/tools/lock-diag/)
- 캐시·용량·bloat 계산은 → [autovacuum·bloat 계산기](/tools/vacuum-bloat-calc/), [테이블·인덱스 용량 계산기](/tools/db-size-calc/)

여기 있는 확인 항목을 그대로 PostgreSQL·MySQL 두 벌의 SQL 파일로 묶은 것이 **[DB 장애 진단 SQL 170](https://kmong.com/gig/907649)**입니다. PostgreSQL 99개, MySQL 71개를 5개 주제(락·세션 / 인덱스 / bloat·청크삭제 / 실행계획·통계 / 긴급장애 런북)로 나누고, 섹션마다 `[무엇] [읽는 법] [조치]`와 임계값 표를 붙였습니다. 전부 SELECT라 운영 DB에 붙여 넣어도 데이터가 바뀌지 않고, 실습 데모는 TEMP 테이블에서만 돕니다.

장애 대응 절차 자체를 문서로 갖고 싶다면 **[새벽 DB 장애 감으로 찍지 마세요 (PDF 4권, 85쪽)](https://kmong.com/gig/907215)**에 첫 5분 런북, 증상별 플레이북, 통보 템플릿, RCA 4칸이 Vol.1에 들어 있습니다. Vol.2는 Oracle AWR·ASH, Vol.3은 InnoDB·PostgreSQL 내부, Vol.4는 벡터 검색과 Text-to-SQL입니다.

DBA로 옮기려는 단계라면 **[DB 직무 이직 바이블](https://kmong.com/gig/907635)**, 블로그·인스타 없이 구매평만으로 부업을 돌리는 쪽은 **[체험단 구매평 부수입 시스템](https://kmong.com/gig/908773)**으로 정리해 두었습니다. 네 종 모두 크몽에서 2026년 12월 17일자로 승인되어 판매중입니다.

## 9. 정리

- 첫 5분은 고치는 시간이 아니라 **좁히는 시간**입니다. 순서를 고정해 두면 새벽에도 같은 결론에 도달합니다.
- 락 대기 체인에서 **차단자의 상태**를 보면 애플리케이션 문제인지 쿼리 문제인지 갈립니다.
- `idle in transaction` 하나가 락과 vacuum을 동시에 막습니다. 앞선 실측에서 dead tuple 60만 건 중 0건이 회수됐습니다.
- VACUUM은 파일을 줄이지 않습니다. 공간 회수는 장애 후 `pg_repack`으로 미룹니다.
- 인덱스는 장애 중에 만들지 않습니다. 후보만 기록합니다.
- 임계값은 자기 서비스의 평소 값을 먼저 적어 두어야 쓸모가 있습니다.

다음 장애 때 이 표 한 장만 옆에 있으면, 새벽 3시에 구글링하는 시간은 사라집니다.
