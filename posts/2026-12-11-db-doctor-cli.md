---
title: "운영 DB 30초 헬스체크 CLI를 직접 만든 이유 — db-doctor 설계와 PostgreSQL 16.2 장애 재현 테스트"
date: 2026-12-11
series: "프로젝트 · 오픈소스"
tags: [PostgreSQL, MySQL, 오픈소스, 진단·모니터링, 락, Bloat]
summary: "장애 첫 5분에 필요한 건 대시보드가 아니라 읽기 전용 SELECT 여섯 개였다. 3,829줄·검사 6종·SQL 12문장으로 만든 db-doctor의 설계, 3단 락 체인(20 -> 23 -> 26), bloat 76.4% 검출, 그리고 PostgreSQL 16.2 통합 테스트 12건을 재현하는 방법."
source: 2026-12-11_db-doctor-오픈소스-진단툴.md
---

> **프로젝트 · 오픈소스 · db-doctor 0.1.0 · PostgreSQL / MySQL**
> 환경: Python 3.9+ (실행은 3.12), PostgreSQL 16.2, MySQL 8.0
> 규모: 패키지 **3,829줄** + 테스트 1,613줄, 검사 6종 · SQL 12문장
> 검증: 테스트 **120 통과**·11 skip(서버가 필요한 통합분) · 실제 PostgreSQL 16.2에서 통합 **12건 통과**
> 코드·테스트: [github.com/jjm14ggd-max/db-doctor](https://github.com/jjm14ggd-max/db-doctor) — v0.1.1 (MIT), 테스트 141개 = 단위 119 + PostgreSQL 16.2 통합 12 + MySQL 8.0.43 통합 10
> 결론부터: 장애 첫 5분에 필요한 건 대시보드가 아니라 **읽기 전용 SELECT 여섯 개**였고, 그걸 한 명령으로 묶는 데 필요한 건 기능이 아니라 **안전장치**였다.

---

## 1. 장애 첫 5분에 실제로 던지는 질문

장애 알림이 오면 머릿속에서 순서가 정해져 있다. 대시보드를 보기 전에, APM 그래프를 확대하기 전에, 먼저 이 여섯 가지를 확인한다.

| # | 질문 | 실제로 보는 곳 | 왜 즉답이 안 나오나 |
|---|---|---|---|
| 1 | 누가 누구를 막고 있나 | `pg_locks` + `pg_stat_activity` + `pg_blocking_pids()` | 락은 (세션 × 객체) 단위로 흩어져 있고, "막는 세션"의 체인은 직접 이어야 한다. 3단이면 3번 따라가야 한다 |
| 2 | 뭐가 너무 오래 돌고 있나 | `pg_stat_activity` | `idle in transaction`을 빼고 보면 원인 절반을 놓친다. 상태별로 봐야 한다 |
| 3 | 쓸모없는 인덱스가 있나 | `pg_stat_user_indexes` / `pg_index` | 중복 인덱스는 정의 문자열을 눈으로 비교해야 보이고, 선두 컬럼 중복은 더 안 보인다 |
| 4 | 테이블이 부풀었나 | `pg_class.relpages` + `pg_stats.avg_width` | `pgstattuple` 확장을 못 까는 환경이 많다. 평균 행 폭으로 추정해야 한다 |
| 5 | 캐시가 일하고 있나 | `pg_stat_database`, `pg_statio_user_tables` | 적중률 하나만 보면 오해한다. DB 크기와 버퍼 크기를 같이 봐야 한다 |
| 6 | 어디를 풀스캔하나 | `pg_stat_user_tables` | `seq_scan` 횟수만으로는 판단이 안 되고 `rows/scan`을 계산해야 한다 |

여섯 개 모두 `SELECT`다. 확장도, 에이전트도, `pg_stat_statements`도 필요 없다. 그런데 이걸 장애 중에 손으로 치면 어떻게 될까. 새벽 3시에 12문장을 복사해 붙여넣다가 `JOIN` 하나를 빠뜨리고, 결과가 비어서 "락이 없네"라고 결론 내는 일이 실제로 일어난다. 진단은 SQL을 아는 문제가 아니라 **같은 순서로, 같은 모양으로, 안전하게** 반복하는 문제다.

그래서 만들었다. `db-doctor`는 PostgreSQL 13+와 MySQL 8.0+를 대상으로 하는 읽기 전용 장애·성능 진단 CLI다.

```bash
db-doctor --dsn postgresql://app@db.internal:5432/orders
```

```
db-doctor 0.1.0  PostgreSQL 16.2  10.0.4.21:5432/orders  (as dba)
2026-12-11 01:36:30 +09:00  |  6 checks in 0.4s  |  read-only session  |  exit 2
Score 40/100 (F)  |  2 critical, 2 warning, 2 notice
```

---

## 2. 만들지 않은 것을 먼저 정했다

도구를 만들 때 기능 목록보다 먼저 정한 건 **하지 않을 것**이었다. 이게 없으면 진단 도구가 장애의 두 번째 원인이 된다.

| 한다 | 하지 않는다 |
|---|---|
| 지금 이 순간의 상태를 읽는다 | 이력을 저장하고 그래프를 그린다 (그건 모니터링 시스템의 일) |
| 원인 후보와 조치 문장을 제시한다 | `--fix`로 직접 고친다 (쓰기가 없으면 사고도 없다) |
| 표준 카탈로그·통계 뷰만 읽는다 | 확장·에이전트·`pg_stat_statements`를 요구한다 |
| 문장마다 시간 상한을 건다 | 상한 없이 돌다가 락 뒤에 줄을 선다 |
| 사람이 읽는 표 / Markdown / JSON | 웹 UI, 서버, 데몬 |
| 연결 없이 SQL만 뽑아 준다 | "설치해야 쓸 수 있는" 도구 |

마지막 항목이 이 도구의 성격을 가장 잘 보여준다. 운영 서버에 아무것도 설치할 수 없는 환경—금융권이나 규제가 센 곳에서 흔하다—에서는 도구 자체가 쓸모없어진다. 그래서 **실행되는 SQL을 그대로 출력하는 모드**를 1급 기능으로 넣었다. 뒤에서 다시 나온다.

---

## 3. 설계 제약 여섯 개

| # | 제약 | 구현한 방법 | 왜 |
|---|---|---|---|
| 1 | 서버에 아무것도 설치하지 않는다 | 카탈로그·통계 뷰만 사용. `pg_stat_statements`, `pgstattuple` 미사용 | 설치 승인 절차가 장애보다 오래 걸린다 |
| 2 | 쓰기가 불가능해야 한다 | 모든 문장 `SELECT`/`WITH` + 세션 `default_transaction_read_only = on` | 오타 한 번으로 운영 DB에 쓰는 도구는 도구가 아니다 |
| 3 | 문장마다 상한 | `statement_timeout`(기본 30s), `lock_timeout`(10s), `idle_in_transaction_session_timeout`(60s) | 진단 도구가 락 대기열에 서면 장애가 커진다 |
| 4 | 런타임 의존성 0 | 드라이버(psycopg/psycopg2, PyMySQL 등)는 연결할 때만 import | `pip install` 한 줄로 끝나야 현장에서 쓴다 |
| 5 | 비밀번호는 절대 출력하지 않는다 | DSN을 `********`로 마스킹해 모든 메시지·리포트에 사용 | 장애 채널에 붙여넣는 순간 로그에 남는다 |
| 6 | 출력이 곧 도구다 | 터미널 표 / Markdown / JSON, 점수와 등급 | 읽는 사람이 3초 안에 "무엇부터"를 알아야 한다 |

제약 2번은 실제로 이렇게 걸린다. PostgreSQL 드라이버가 연결 직후 실행하는 문장들이다.

```python
SETUP_STATEMENTS = (
    # Cap every statement: a diagnostic tool must never become the incident.
    "SET statement_timeout = {timeout_ms}",
    # Read-only at the session level, so a typo cannot write.
    "SET default_transaction_read_only = on",
    # A stuck diagnostic session should die rather than hold a transaction.
    "SET idle_in_transaction_session_timeout = '60s'",
    "SET lock_timeout = '10s'",
    "SET application_name = 'db-doctor'",
)
```

`lock_timeout = 10s`가 특히 중요하다. 누군가 `ALTER TABLE`을 걸어 두면 그 뒤의 모든 쿼리가 메타데이터 락(MDL) 뒤에 줄을 선다. 진단 도구가 그 줄에 서면, 진단하려고 연 세션이 장애를 키운다. 10초 안에 못 잡으면 포기하고 `lock_timeout` 오류로 끝나는 게 맞다.

---

## 4. 구조: 검사는 SQL과 판정의 쌍이다

패키지는 이렇게 나뉜다.

```
db_doctor/
├── cli.py          인자 파싱, 종료 코드, 출력 파일
├── engine.py       검사 실행, 점수 계산, 리포트 조립
├── models.py       QuerySpec, Finding, CheckResult, Report, Thresholds
├── dsn.py          DSN 파싱, 비밀번호 마스킹
├── sqlset.py       --export-sql 번들
├── drivers/        연결할 때만 import되는 어댑터
├── sql/            postgres.py / mysql.py — 모든 문장
├── checks/         검사별 모듈 (SQL + 판정)
└── render/         table / markdown / json
```

핵심은 **검사 하나가 (SQL 묶음, 판정 함수)의 쌍**이라는 점이다. SQL은 두 엔진에서 **같은 컬럼 이름**을 돌려주도록 맞췄다. 그래서 판정 코드는 엔진을 모르고, 엔진을 바꾸면 `sql/`만 바뀐다.

| 검사 | 문장 수 | 무엇을 보나 |
|---|---:|---|
| `locks` | 1 | 막힌 세션 × 막는 세션 쌍, 락 모드, 대기 시간, 체인 |
| `transactions` | 1 | 장기 쿼리 / 장기 트랜잭션 / `idle in transaction` |
| `indexes` | 4 | 미사용 · 중복 · 선두 중복(prefix) · 무효(invalid) |
| `bloat` | 1 | 데드 튜플, 회수 가능 페이지, 마지막 VACUUM |
| `cache` | 4 | 적중률(DB·테이블), temp 파일, 데드락, 커넥션 포화 |
| `seqscan` | 1 | 풀스캔 위주의 대형 테이블과 `rows/scan` |

합계 **12문장**. `--export-sql`은 이 12문장을 그대로 출력한다. "출력한 SQL"과 "실행하는 SQL"이 다르면 검증이 의미가 없으므로, SQL은 렌더 단계에서 임계값이 박힌 채로 완성되고 그 결과를 실행한다.

```python
def render(sql: str, ctx: Context) -> str:
    # %(name)s 자리를 임계값으로 바꾼다. LIKE 'a%' 같은 홀로 남은 %는 오류로 만든다.
```

이 "홀로 남은 `%`" 처리가 은근히 중요하다. `LIKE 'a%'`가 들어 있는 SQL을 `%` 치환에 그대로 넣으면 조용히 깨지거나 `TypeError`가 난다. 그래서 `%(…name…)s` 형태만 허용하고 나머지 `%`는 `ConfigError`로 막았다. 테스트도 하나 있다(`test_render_rejects_stray_percent`).

---

{{diagram:assets/diagrams/05-db-doctor-architecture.svg|그림 1. db-doctor 모듈 구조 — 검사 하나는 SQL 묶음과 판정 함수의 쌍이고, 그래서 판정 코드는 엔진을 모른다.}}

## 5. 락: 3단 체인을 화이트보드처럼 그린다

`pg_locks`는 "잡힌 락"과 "기다리는 락"을 모두 담고 있지만, 그 자체로는 이야기가 안 된다. 필요한 건 **누가 누구 뒤에 있는가**다. PostgreSQL에는 `pg_blocking_pids(pid)`가 있어서 이걸 바로 물어볼 수 있다.

```sql
SELECT
    blocked.pid                                  AS blocked_pid,
    ROUND(EXTRACT(EPOCH FROM (now() - blocked_lock.waitstart))::numeric, 1) AS wait_seconds,
    blocker.pid                                  AS blocker_pid,
    COALESCE(ROUND(EXTRACT(EPOCH FROM (now() - blocker.xact_start))::numeric, 1), 0)
                                                 AS blocker_xact_seconds,
    blocked_lock.mode                            AS lock_mode,
    COALESCE(blocked_lock.relation::regclass::text,
             CASE WHEN blocked_lock.transactionid IS NOT NULL
                  THEN 'xid ' || blocked_lock.transactionid::text
                  ELSE blocked_lock.locktype END) AS relation
FROM pg_locks AS blocked_lock
JOIN pg_stat_activity AS blocked
  ON blocked.pid = blocked_lock.pid
JOIN LATERAL unnest(pg_blocking_pids(blocked_lock.pid)) AS bp(pid) ON TRUE
LEFT JOIN pg_stat_activity AS blocker
  ON blocker.pid = bp.pid
WHERE NOT blocked_lock.granted
  AND blocked_lock.pid <> pg_backend_pid()
ORDER BY wait_seconds DESC NULLS LAST
LIMIT %(top_n)s
```

여기에 실무에서 걸리는 함정이 세 개 있다.

1. **`waitstart`는 PostgreSQL 14부터다.** 13에서는 컬럼이 없다. 그래서 13용으로는 막힌 쿼리의 `query_start`로 대체한 변형 SQL을 따로 둔다(`server_version_num < 140000`일 때 교체).
2. **행 락은 객체 이름이 없다.** `UPDATE`끼리 부딪히면 대상은 relation이 아니라 **트랜잭션 ID**다. 그래서 `relation` 컬럼이 `xid 1071`처럼 나온다. 처음 보면 "이게 뭐지" 싶지만, 그게 정확한 정보다.
3. **체인은 한 번에 안 나온다.** 위 쿼리는 (막힌 세션, 막는 세션) **쌍**을 돌려준다. 3단이면 두 줄이다.

그래서 판정 코드가 쌍을 이어 붙인다. `blocked -> blocker`를 그래프로 만들고, 재귀로 뿌리까지 따라가 메모이제이션한다. 재검사 중에 PostgreSQL이 순환을 보고하는 경우가 있어서, 사이클은 무한 재귀 대신 그 자리에서 자른다.

```python
def path(pid, seen=()):
    if pid in memo:            return memo[pid]
    if pid in seen:            return [pid]          # cycle: cut, do not recurse
    parents = blockers.get(pid) or []
    if not parents:            memo[pid] = [pid]; return memo[pid]
    memo[pid] = path(parents[0], seen + (pid,)) + [pid]
    return memo[pid]
```

데모 DB에서 실제로 만든 3단 체인의 출력은 이렇다.

| blocked pid | waiting | blocker pid | lock mode | object | blocker txn | blocker state | chain |
|---:|---:|---:|---|---|---:|---|---|
| 23 | 4.0s | 20 | ShareLock | xid 1071 | 4.0s | idle in transaction | `20 -> 23` |
| 26 | 3.0s | 23 | ShareLock | xid 1072 | 4.0s | active | `20 -> 23 -> 26` |

여기서 읽어야 할 것은 26번이 아니라 **20번**이다. 20번이 `idle in transaction`으로 4초째 트랜잭션을 열어 두고 있고, 23번이 그 뒤에 서고, 26번이 23번 뒤에 섰다. 26번을 죽여도 23번은 계속 기다리고, 20번이 커밋하는 순간 다시 같은 일이 난다. 그래서 조언 문장은 항상 뿌리 하나를 가리킨다.

> 뿌리 블로커만 고치세요. 그 세션만 바뀌면 됩니다. `SELECT * FROM pg_stat_activity WHERE pid = 20`으로 확인한 뒤 `pg_cancel_backend(20)`(문장만 취소) 또는 `pg_terminate_backend(20)`(세션 종료). 그다음 원인을 없애세요 — 트랜잭션을 짧게, 트랜잭션 안에서 사용자 입력·외부 API를 기다리지 않게, 락 순서를 항상 같게.

심각도는 대기 시간으로 정한다. 기본 임계값 5초에서 경고, **6배(30초)**에서 치명. 바쁜 OLTP에서 1초 대기는 정상이고, 30초는 그 뒤에 있는 사용자에게는 장애다.

---

## 6. 장기 트랜잭션: 세 가지를 구분해야 한다

`pg_stat_activity`를 "오래 걸린 쿼리" 하나로 보면 절반을 놓친다. 상태를 세 가지로 나눠야 조치가 달라진다.

| 구분 | 조건 | 왜 해로운가 |
|---|---|---|
| 장기 실행 쿼리 | `state = 'active'`이고 쿼리 시작이 임계 초과 | 스냅샷을 잡고 I/O를 경쟁한다. 어차피 다음 배포에서 죽는다 |
| `idle in transaction` | 트랜잭션은 열려 있는데 문장은 안 도는 상태 | **VACUUM이 자기 스냅샷 이후를 못 지운다.** DDL을 막고, 행 락을 쥐고 있다 |
| 열린 트랜잭션 | 문장은 안 보이는데 `xact_start`만 오래됨 | 같은 문제를 조용히 만든다 |

두 번째가 락의 최빈 뿌리다. 애플리케이션이 `BEGIN` 후 외부 API를 호출하거나 사용자 응답을 기다리면, 그동안 그 세션은 아무 일도 안 하면서 다른 모든 세션의 정리를 막는다. 조언은 코드 수정이 먼저, `idle_in_transaction_session_timeout`은 그다음이다. 순서를 바꾸면 느린 정상 세션을 죽이게 된다.

---

## 7. 인덱스: 네 가지를 따로 본다

| 유형 | 판정 | 심각도 | 실무 메모 |
|---|---|---|---|
| 미사용 | `idx_scan = 0` | 안내 (합계 1GiB 이상이면 경고) | PK·유니크·제약 backing·확장 소유·(MySQL) FK 선두 컬럼은 제외. **카운터 수집 기간**을 함께 출력 |
| 중복 | 컬럼·연산자 클래스·정렬·조건이 모두 같음 | 경고 | 플래너는 둘 중 하나만 고른다. 쓰기는 둘 다 낸다 |
| 선두 중복 | 짧은 인덱스 컬럼이 긴 인덱스의 접두부 | 안내 | 항상 나쁜 건 아니다. 좁은 인덱스는 index-only scan에 유리 |
| 무효 | `indisvalid = false` | **치명** | `CREATE INDEX CONCURRENTLY` 실패의 흔적. 유지보수는 되는데 플래너는 무시한다 |

마지막 항목이 가장 위험하고 가장 안 보인다. 실패한 `CONCURRENTLY`는 오류만 남기고 인덱스를 남긴다. 그 인덱스는 앞으로 모든 `INSERT`/`UPDATE`에서 갱신되지만, 어떤 쿼리도 쓰지 않는다. 최악의 조합이다.

미사용 판정에 "카운터 수집 기간"을 붙인 이유도 같다. 30분 된 인스턴스에서 `idx_scan = 0`은 아무 의미가 없다. 그래서 메시지가 "카운터가 5초째 수집 중"이라고 말해 준다. 숫자만 보여주고 판단을 숨기지 않는 게 도구의 몫이다.

---

## 8. Bloat: 확장 없이 추정하는 공식

`pgstattuple`을 깔 수 없는 환경이 대부분이라, `pg_stats`의 평균 컬럼 폭으로 "행이 차지해야 할 페이지"를 계산하고 실제 `relpages`와 비교한다.

```
expected_pages = reltuples × (avg_row_width + 24) / (block_size − 24)
bloat_pct      = (relpages − expected_pages) / relpages
reclaimable    = max(relpages − expected_pages, 0) × block_size
```

`avg_row_width`는 `pg_stats.avg_width`의 합, 24는 튜플 헤더, `block_size − 24`는 페이지당 쓸 수 있는 공간이다. 테이블 스캔 없이 카탈로그만 읽는다.

데모 DB에서 실제로 나온 값은 이랬다.

| table | size | reclaimable | rows (est.) | heap pages | expected pages | bloat % |
|---|---|---:|---:|---:|---:|---:|
| orders | 6.4 MB | 4.0 MB | 5,000 | 667 | 157 | **76.4** |

같은 테이블의 데드 튜플은 15,000행(라이브 10,000행의 60%)이었고, 점수는 16/100(F)까지 떨어졌다. 667 페이지 중 510 페이지가 "있으면 안 되는" 페이지라는 뜻이다.

이 숫자를 그대로 믿고 `VACUUM FULL`을 걸면 안 되는 이유도 출력에 적어 두었다.

- **추정이다.** TOAST 컬럼, 넓은 nullable 컬럼, 낮은 `fillfactor`, 압축·암호화 컬럼은 추정을 실제보다 크게 만든다. 결정이 걸린 숫자면 `pgstattuple`로 확인한다.
- **추정 행 수가 어긋난다.** 위 표의 `rows (est.)` 5,000은 `reltuples` 값이고, 라이브 행은 10,000이었다. 대량 삭제 직후 ANALYZE 전에는 이렇게 벌어진다. 그래서 라이브/데드 행을 따로 보여준다.
- **`n_dead_tup`은 DML 카운터가 아니다.** PostgreSQL은 VACUUM/ANALYZE가 보고할 때만 갱신한다. 그래서 이 값은 "지금까지 지운 행"이 아니라 "VACUUM이 지우지 못했거나 방금 세어 둔 행"이다. 이 차이를 모르면 "삭제했는데 왜 안 줄어"에서 막힌다.

이 주제는 다음 글(5편)에서 대량 삭제 쪽으로 이어진다. 데드 튜플이 쌓이는 이유와, 그걸 DELETE로 다시 치우지 않는 방법.

---

## 9. 캐시: 99.8%가 좋은 뜻이 아닐 수 있다

적중률은 가장 많이 오해되는 지표다. 데모 DB의 출력은 이랬다.

```
cache_hit_pct: 99.8
shared_buffers_bytes: 128 MB
database_bytes: 14 MB
shared_buffers_pct_of_db: 905.9
```

버퍼가 DB 전체보다 9배 크면 적중률 99.8%는 자랑이 아니다. 당연한 결과다. 반대로 200GB DB에 128MB 버퍼를 두고 99.9%가 나오면, 그건 "캐시가 잘 돈다"가 아니라 "핫 셋이 128MB라는 뜻"이거나 "통계가 이상하다"는 뜻이다. 그래서 도구는 적중률 옆에 **버퍼 크기와 DB 크기의 비율**을 같이 놓는다.

같이 보는 것들도 있다.

- **temp 파일** — 정렬·해시가 디스크로 넘어간 양. 1GiB 넘으면 안내.
- **데드락 수** — 0이 아니면 애플리케이션 락 순서를 봐야 한다.
- **커넥션 포화** — `max_connections`의 80%에서 경고, 95%에서 치명. 커넥션을 늘리기 전에 풀링을 먼저.

---

## 10. seqscan: `rows/scan`이 답을 준다

`seq_scan` 횟수만 보면 대형 테이블의 풀스캔이 "나쁜 것"인지 알 수 없다. 나눠야 한다.

| `rows/scan` | 해석 | 조치 |
|---|---|---|
| 테이블 크기에 가까움 | 한 번에 전부 읽는다 — 배치·리포트이거나 `WHERE`가 없다 | 피크 시간대에서 빼거나, 조건·커버링 인덱스 검토 |
| 작음 | 짧은 스캔이 아주 많다 — `OR`, 형변환, 컬럼을 감싼 함수 | 인덱스를 못 타는 표현식 찾기 |

데모의 `orders`는 85.7%가 풀스캔이고 `rows/scan`이 16,667(라이브 10,000행)이었다. 한 번 스캔에 테이블을 다 읽는다는 뜻이다. 이건 "인덱스가 없다"가 아니라 "이 쿼리는 원래 다 읽는다"일 수 있다. 도구는 판단을 대신하지 않고, 어느 쪽인지 확인할 재료를 준다.

---

## 11. 연결 없이 쓰는 `--export-sql`

방화벽 때문에 DB에 직접 못 붙는 환경, 보안 검토를 먼저 받아야 하는 환경, DBA 콘솔에 붙여넣어야 하는 상황. 이 셋을 위해 SQL 번들 출력을 만들었다.

```bash
db-doctor --engine postgres --checks bloat --export-sql > diag.sql
```

출력은 이렇게 생겼다.

```sql
-- ----------------------------------------------------------------------------
-- db-doctor 0.1.0 - PostgreSQL diagnostic SQL bundle
-- generated 2026-12-11T01:36:30+09:00
--
-- Every statement below is a single read-only SELECT. Run them in order
-- during an incident, or paste the one you need into a console.
-- Thresholds are baked into the WHERE clauses:
--   lock_wait_seconds = 5.0
--   long_query_seconds = 60.0
--   ...
```

임계값이 `WHERE` 절에 박혀 나오므로, 같은 번들이 같은 판정을 재현한다. 그리고 이 번들은 **테스트에서 실제 서버로 전부 실행**된다. 12문장이 문법만 맞는 게 아니라, PG 16.2에서 결과를 돌려주는 것까지 확인했다(`test_every_exported_statement_executes`).

추가로, 번들에 쓰기 키워드가 없는지 검사하는 테스트가 있다. `INSERT|UPDATE|DELETE|DROP|ALTER|…` 정규식으로 모든 문장을 훑고, 문장은 `SELECT`/`WITH`로 시작해야 한다. 두 엔진 모두에 대해 돈다. "읽기 전용"이 문서의 약속이 아니라 테스트의 조건이 되게 한 셈이다.

---

## 12. 통합 테스트 12건: 장애를 실제로 만들어 검증한다

단위 테스트는 SQL 문자열과 판정 함수를 검증한다. 하지만 락 체인과 데드 튜플은 **실제 세션이 있어야만** 재현된다. 그래서 도커 한 줄로 띄우는 통합 테스트를 따로 뒀다.

```bash
docker run --rm -d --name dbtest -p 5432:5432 -e POSTGRES_PASSWORD=postgres postgres:16
DB_DOCTOR_TEST_DSN=postgresql://postgres:postgres@127.0.0.1:5432/postgres \
  python -m pytest tests/integration -m integration -v
```

픽스처가 만드는 상황은 "문제가 있는 스키마" 그 자체다.

1. `orders` 20,000행 + 락 테스트용 2행, `autovacuum_enabled = false`
2. 인덱스 5개: 중복 2개(`customer_id`), 접두부 중복 1개, 일반 2개
3. **삭제 전에** `REPEATABLE READ`로 트랜잭션을 열어 둔 holder 세션
4. 75%(15,000행) 삭제 후 `VACUUM (ANALYZE)`
5. `events` 50,000행(풀스캔 대상), `tiny` 100행(작아서 걸리면 안 되는 대조군)

holder의 스냅샷 때문에 VACUUM이 데드 튜플을 못 지운다. 4번의 ANALYZE가 `reltuples`를 갱신해서, bloat 추정이 "줄어든 행 수 대비 남은 페이지"를 볼 수 있게 된다. 실제 운영에서 벌어지는 일과 같은 순서다.

세션 하나가 아니라 스레드로 3단 체인을 만든다. 뿌리가 행을 잡고, 가운데가 그 뒤에, 잎이 다시 그 뒤에 서는 구조다.

| 통합 테스트 | 검증하는 것 |
|---|---|
| `test_driver_sets_a_read_only_bounded_session` | 연결 직후 세션이 실제로 read-only이고 상한이 걸렸는가 |
| `test_every_exported_statement_executes` | 내보낸 12문장이 실제 서버에서 전부 실행되는가 |
| `test_index_check_finds_unused_duplicate_and_prefix` | 미사용 5 · 중복 1쌍 · 접두부 2개를 찾는가 |
| `test_bloat_check_estimates_reclaimable_space` | 회수 가능 공간 추정이 나오는가 |
| `test_bloat_check_reports_dead_tuples_a_vacuum_cannot_remove` | holder 때문에 못 지운 데드 튜플을 보고하는가 |
| `test_seqscan_check_flags_a_large_table` | 50,000행 풀스캔 테이블을 잡고 `tiny`는 놓지 않는가 |
| `test_cache_check_reports_ratios_and_connections` | 적중률·커넥션 수치가 채워지는가 |
| `test_locks_check_reports_a_three_level_chain` | `root -> middle -> leaf` 체인 문자열이 나오는가 |
| `test_transactions_check_flags_idle_and_long_queries` | `idle in transaction`과 장기 쿼리를 구분하는가 |
| `test_cli_end_to_end_writes_a_markdown_report` | CLI가 Markdown 파일을 쓰는가 |
| `test_cli_json_report_is_valid` | JSON이 스키마대로 파싱되는가 |
| `test_cli_reports_a_connection_failure` | 연결 실패가 종료 코드 5로 끝나는가 |

실행 결과:

```
$ python -m pytest -q
120 passed, 11 skipped            # 119 단위 + 서버가 필요 없는 통합 1건

$ DB_DOCTOR_TEST_DSN=postgresql://postgres@127.0.0.1:5432/postgres \
  python -m pytest tests/integration -m integration -v
12 passed                         # 실제 PostgreSQL 16.2
```

통합 테스트에서 시간이 걸리는 부분은 통계 갱신이다. `n_dead_tup`은 vacuum 결과가 약 1초에 한 번 반영되기 때문에, 0.3초 간격으로 최대 10초 폴링해서 1,000건 이상이 잡힐 때까지 기다린다. 이 폴링이 없으면 "가끔 실패하는 테스트"가 된다. 재현성은 테스트의 예의다.

한 가지 주의. 이 테스트는 슈퍼유저로 돌리는 걸 전제한다. 다른 세션의 쿼리 텍스트와 통계를 보려면 `pg_monitor`(또는 `pg_read_all_stats`)가 필요하고, 픽스처가 스키마를 만들고 지운다. **아무 운영 DB에도 이 DSN을 넣지 말 것.** 일회용 컨테이너에만.

---

## 13. MySQL: 지금 검증한 것과, 아직 못 한 것

솔직하게 경계를 그어 두는 게 맞다. MySQL 쪽에서 검증한 것은 **방언과 읽기 전용 성질**까지다.

- 두 엔진의 모든 SQL이 `SELECT`/`WITH`로 시작하고 쓰기 키워드가 없는지 테스트한다(`test_every_statement_is_select_only[mysql]`).
- MySQL 번들이 `performance_schema`를 쓰고 `pg_stat_activity`를 쓰지 않는지 확인한다(`test_mysql_export_is_mysql_flavoured`).
- `performance_schema.data_lock_waits`가 필요한데 MySQL 5.7에는 없다. 8.0 미만이면 검사를 시작하기 전에 명확한 설정 오류로 끝낸다.
- 카운터 의미가 다르다 — PostgreSQL은 스캔 **실행 횟수**, MySQL은 풀스캔 **읽은 행 수**를 센다. `DATA_FREE`는 단편화가 아니라 InnoDB가 재사용할 공간이다. 메시지가 이 차이를 말해 준다.

아직 못 한 것: **실제 MySQL 8.0 서버에서의 통합 테스트**. 지금 통합 스위트는 PostgreSQL 전용이다. 문법과 방언은 맞췄지만, "MySQL에서도 락 체인이 이렇게 나온다"고 말할 근거는 아직 없다. 다음 버전에서 MySQL 컨테이너를 붙일 때 할 일 1번이다.

---

## 14. 안전 모델과 종료 코드

| 장치 | 값 | 막는 사고 |
|---|---|---|
| 세션 읽기 전용 | `default_transaction_read_only = on` | 오타·복붙 사고로 인한 쓰기 |
| 문장 상한 | `statement_timeout` 30s | 진단 쿼리가 장기 실행으로 변신 |
| 락 대기 상한 | `lock_timeout` 10s | MDL 대기열에 합류 |
| 유휴 상한 | `idle_in_transaction_session_timeout` 60s | 진단 세션이 트랜잭션을 쥐고 늘어짐 |
| 목록 상한 | 모든 목록 `LIMIT`, 집계는 서버에서 | 결과가 커져 콘솔이 멈춤 |
| 비밀번호 마스킹 | `********` | 장애 채널·로그에 자격증명 노출 |

종료 코드는 CI 게이트로 쓰라고 만들었다.

| 코드 | 의미 |
|---:|---|
| 0 | 정상 (안내만) |
| 1 | 경고 이상 |
| 2 | 치명적 발견 |
| 3 | 예상 못 한 오류 |
| 4 | 인자·설정 오류 |
| 5 | 연결 실패 |
| 6 | 검사가 서버를 조회하지 못함(권한·버전) |

야간 점검은 이렇게 쓰면 된다. 치명적일 때만 잡을 실패시키는 형태다.

```bash
db-doctor --dsn "$DSN" --format json -o report.json || [ $? -ne 2 ]
```

---

## 15. 점수는 요약일 뿐, 목표가 아니다

점수는 `100 − 20×치명 − 8×경고 − 2×안내`이고, A(90 이상) / B(80) / C(65) / D(50)로 등급이 붙는다. 앞의 데모(치명 2·경고 2·안내 2)는 `100 − 40 − 16 − 4 = 40`점, 다른 데모 리포트(치명 2·경고 5·안내 2)는 `100 − 40 − 40 − 4 = 16`점, 둘 다 F다.

이 숫자를 목표로 삼으면 안 된다. 치명 1건은 20점이지만, 실제로는 그 한 건이 서비스 전체를 멈추고 있을 수 있다. 그래서 리포트 첫 줄은 점수 다음에 **"치명 2, 경고 5, 안내 2"**를 같이 찍는다. 요약이 판단을 대체하지 않게.

---

## 16. 만들면서 배운 것 세 가지

**1) 진단 도구의 기능은 SQL이 아니라 상한이다.**
처음에는 검사를 더 넣고 싶었다. 복제 지연, WAL, 체크포인터. 그런데 실제로 써 보면 "이 도구가 장애를 키우지 않는가"가 기능 수보다 중요했다. `statement_timeout` 30초, `lock_timeout` 10초, read-only 세션. 이 세 줄이 없으면 나머지는 의미가 없다.

**2) 출력이 도구의 절반이다.**
처음 출력은 "대기 4.0초, 블로커 20"이었다. 아무도 그걸로 행동하지 않는다. `20 -> 23 -> 26` 체인과 "뿌리 블로커만 고치세요"가 붙으면서 비로소 도구가 됐다. 진단 도구의 산출물은 표가 아니라 **다음 행동**이다.

**3) 테스트가 신뢰를 만든다.**
"읽기 전용입니다"라고 README에 쓰는 건 쉽다. 그게 사실인지 확인하는 테스트를 두는 건 다른 일이다. 내보낸 SQL을 실제 서버에서 전부 실행해 보는 테스트 하나가, 문서 열 줄보다 신뢰를 만든다.

---

## 17. 다음에 붙일 것

- `pg_stat_statements` / `performance_schema` 문장 집계 (선택적으로 켜는 방식)
- 복제 지연과 WAL·체크포인터 검사
- `--watch N` — 장애 중 반복 샘플링
- YAML 임계값 파일로 여러 인스턴스에 같은 기준 적용
- **MySQL 8.0 통합 테스트** — v0.1.1에서 실제 8.0.43 서버로 10건을 붙였습니다([저장소](https://github.com/jjm14ggd-max/db-doctor)). 이 글을 쓸 때 비어 있던 자리입니다.

---

## 18. 정리 — 좋은 진단 도구는 지루하다

장애 대응에서 멋진 도구는 필요 없다. 필요한 건 **같은 질문을 같은 순서로, 안전하게, 3초 안에** 던지는 것이다. 그래서 이 도구는 일부러 지루하게 만들었다. 여섯 개의 `SELECT`, 하나의 읽기 전용 세션, 네 개의 시간 상한, 그리고 사람이 읽는 표.

읽으면서 정리한 것 중 확실한 것만 적었습니다. 틀린 부분이나 "우리 환경은 이렇게 다르다"는 사례가 있으면 알려 주세요. 다음 노트에 반영하겠습니다.

---

*코드·테스트·샘플 리포트: [github.com/jjm14ggd-max/db-doctor](https://github.com/jjm14ggd-max/db-doctor) (v0.1.1, MIT). 이 글의 설계와 검증 기록은 v0.1.0 시점이고, v0.1.1에서 MySQL 8.0.43 통합 테스트 10건과 그 실행에서 드러난 네 가지 차이를 반영했습니다.*

*이 글에서 정리한 진단 순서와 쿼리는 실무 치트시트 시리즈(Vol.1 SQL 튜닝·장애 대응, Vol.3 MySQL·PostgreSQL 심화)에 케이스와 함께 묶어 두었습니다.*
