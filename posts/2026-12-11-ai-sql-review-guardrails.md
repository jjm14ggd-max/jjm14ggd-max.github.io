---
title: "AI 코딩 에이전트(Claude Code)에 운영 SQL 리뷰·인덱스 제안을 맡길 때 반드시 걸어야 하는 5가지 검증 규칙"
date: 2026-12-11
series: "연구노트 07 · AI × DB 운영"
tags: [AI, Claude Code, SQL 리뷰, 인덱스, HypoPG, DBA]
summary: "AI가 제안한 인덱스 6개를 그대로 만들었다가 야간 배치가 18% 느려졌다. 선택도 추정 검증, EXPLAIN 실측, hypopg 가상 인덱스, DDL 락 영향, 롤백 계획까지 — Claude Code에 운영 SQL 리뷰를 맡길 때 제안을 채택하기 전에 반드시 통과시켜야 하는 5가지 규칙과 검증 스크립트."
source: 2026-12-11_ai-sql-리뷰-가드레일-게시본.md
---

> **연구노트 07 · AI × DB 운영**
> 환경: PostgreSQL 16.2 (RDS), MySQL 8.0.40 (Aurora), 1,200만 건 `orders` / 3,400만 건 `order_items`
> 도구: Claude Code (터미널 에이전트) + 읽기 전용 psql 샌드박스 + `hypopg` 1.4 + `pg_stat_statements`
> 읽은 것: PostgreSQL `EXPLAIN` 문서, HypoPG 문서, MySQL Online DDL 문서, RDS Proxy pinning 문서
> 결론부터: LLM이 낸 SQL은 **리뷰 대상이 아니라 가설**이다. 가설은 계획(plan)과 실측으로만 채택된다.

---

## 1. 사건 — 인덱스 6개 제안, 그대로 만들었더니 배치가 느려졌다

금요일 오후, 느린 쿼리 상위 5개를 AI에게 넘겼다. 돌아온 답은 인덱스 6개였다. 근거도 그럴듯했다. "`status`는 선택도가 높으므로 복합 인덱스의 선행 컬럼으로 적합", "`created_at` 정렬을 위해 포함 컬럼 추가", "중복 인덱스 제거".

문제는 그 문장들이 **데이터를 보지 않고 쓰인 추론**이라는 점이었다. `status`는 값이 4개뿐이고 `PAID`가 94%를 차지한다. 선택도가 높긴커녕 거의 전부다. 그런데 AI는 스키마의 컬럼 이름만 보고 "상태 코드 = 선택도 높음"이라는 일반론을 적용했다.

그중 2개를 그대로 만들었고, 월요일 야간 배치가 18% 느려졌다. 인덱스 2개가 추가되면서 `orders`의 UPDATE마다 쓰기 증폭이 붙었고, 그중 하나는 기존 인덱스의 접두사와 겹치는 중복이었다.

그때 배운 것을 다섯 개의 규칙으로 정리했다. 규칙은 순서가 있다. 앞의 규칙을 통과하지 못한 제안은 뒤에서 구할 수 없다.

| 규칙 | 한 줄 | 통과 기준 |
|---|---|---|
| 1 | 계획 없는 제안은 반려 | `EXPLAIN ANALYZE` 실측이 첨부됨 |
| 2 | 실행은 읽기 전용 샌드박스에서만 | 쓰기 권한 0, 타임아웃 3중 |
| 3 | 인덱스는 가설 → 가상 검증 → 승인 | `hypopg` 비용 + 쓰기 비용 + 중복 검사 |
| 4 | DDL은 락 계산서를 첨부 | 락 종류·차단 시간·실패 시 상태 명시 |
| 5 | AI 출력은 '제안'으로만 | 금지 구문·승인 게이트·근거 기록 |

---

## 2. 왜 LLM의 SQL 제안은 운영에서 위험한가

### 2.1 실패 모드 다섯 가지

| 실패 모드 | 실제로 나온 문장 | 왜 틀렸나 |
|---|---|---|
| 카디널리티 착각 | "`status`는 선택도가 높아 인덱스에 적합" | 4개 값, 최빈값 94%. 풀스캔이 더 싸다 |
| 복합 인덱스 순서 오해 | "`(created_at, status)`로 범위와 필터를 동시에" | 범위 뒤 컬럼은 필터로 못 쓴다 |
| 중복·접두사 인덱스 | "`(customer_id)` 인덱스 추가" | 기존 `(customer_id, created_at)`의 접두사 |
| 쓰기 비용 무시 | "인덱스는 조회를 빠르게 한다" | UPDATE 1회당 인덱스 6개 갱신, WAL 증가 |
| Lock 무시 | "`ALTER COLUMN TYPE`로 정리" | 1,200만 행 리라이트 + ACCESS EXCLUSIVE |
| 환각 | "`idx_orders_status`를 사용하도록 힌트" | 그 인덱스도, 그 힌트도 PostgreSQL에 없다 |

마지막 항목이 가장 고약하다. 문장이 자연스러워서 **검증하지 않으면 그대로 믿게 된다.** "이 인덱스를 타면 40% 개선"이라는 예측도 마찬가지다. LLM은 실행 계획을 상상할 뿐, 실행하지 않는다.

### 2.2 LLM이 잘하는 것과 못하는 것

| 잘함 | 못함 |
|---|---|
| SQL 문법 변환, 리팩터링 | 실제 데이터 분포 추정 |
| 인덱스 후보 **발상** | 후보의 비용 계산 |
| 실행 계획 텍스트 해석 | 계획을 실행해 본 결과 |
| 마이그레이션 절차 초안 | 락이 서비스에 미치는 영향 |
| 반복 패턴 탐지 | 통계·캐시·동시성 상태 |

그래서 역할을 나눠야 한다. **AI는 후보를 많이 만들고, 사람은 검증 도구로 거른다.** AI에게 "정답"을 묻지 않고 "가설 목록"을 받는다.

---

## 3. 규칙 1 — 계획 없는 제안은 반려한다

### 3.1 증거는 `EXPLAIN ANALYZE` 하나뿐이다

`EXPLAIN`은 추정이고, `EXPLAIN ANALYZE`는 실측이다. 인덱스 제안의 효과를 말하려면 **전후 실측**이 있어야 한다.

```sql
-- PostgreSQL: 실행 + 버퍼 사용량까지. 읽기 전용 트랜잭션에서
BEGIN READ ONLY;
SET LOCAL statement_timeout = '30s';
EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON)
SELECT id, customer_id, total_amount, created_at
FROM   orders
WHERE  status = 'PAID'
AND    created_at >= now() - interval '7 days'
ORDER  BY created_at DESC
LIMIT  50;
ROLLBACK;
```

```sql
-- MySQL 8.0.18+
EXPLAIN ANALYZE
SELECT id, customer_id, total_amount, created_at
FROM   orders
WHERE  status = 'PAID'
AND    created_at >= now() - interval '7 day'
ORDER  BY created_at DESC
LIMIT  50;
```

### 3.2 계획에서 봐야 할 것

| 항목 | 표시 | 판단 |
|---|---|---|
| 추정 vs 실측 | `rows=1000` vs `actual rows=942000` | 10배 이상 벌어지면 통계부터 의심 |
| 루프 보정 | `actual rows=10 loops=1000` | 실제 반환은 10,000행이다 |
| 정렬 방식 | `Sort Method: external merge Disk: 240MB` | `work_mem` 부족, 인덱스 정렬 후보 |
| 버퍼 | `Buffers: shared hit=1 read=48213` | 캐시 미스가 큰지 |
| 필터 탈락 | `Rows Removed by Filter: 941000` | 인덱스가 일을 못 하고 있다 |

여기서 **"추정과 실측의 차이"** 가 핵심이다. LLM이 "선택도가 높다"고 말할 때, 우리는 `pg_stats`로 반박할 수 있어야 한다.

```sql
SELECT attname, n_distinct, correlation,
       most_common_vals[1:4]  AS top_vals,
       most_common_freqs[1:4] AS top_freqs
FROM   pg_stats
WHERE  schemaname = 'public'
AND    tablename  = 'orders'
AND    attname IN ('status', 'customer_id', 'created_at');
```

`most_common_freqs`에 `0.942`가 있으면, 그 컬럼 단독 인덱스는 대부분의 쿼리에서 쓸모없다. 이 숫자를 프롬프트에 넣어 주는 것만으로 제안 품질이 달라진다.

### 3.3 AI에게 주는 계획은 JSON으로

사람이 읽는 텍스트 대신 `FORMAT JSON`을 주면, 에이전트가 노드별 `Plan Rows` / `Actual Rows` / `Total Cost`를 비교할 수 있다. 우리는 이 JSON을 그대로 **검증 스크립트의 입력**으로 쓴다.

---

## 4. 규칙 2 — 실행은 읽기 전용 샌드박스에서만

### 4.1 권한으로 먼저 막는다

에이전트가 실수로 `UPDATE`나 `DROP`을 만들어도 실행되지 않아야 한다. 문장 필터보다 **권한**이 먼저다.

```sql
-- PostgreSQL: 읽기 전용 롤
CREATE ROLE sql_agent LOGIN PASSWORD '...' CONNECTION LIMIT 4;
GRANT CONNECT ON DATABASE appdb TO sql_agent;
GRANT pg_read_all_data TO sql_agent;          -- 14+
ALTER ROLE sql_agent SET default_transaction_read_only = on;
ALTER ROLE sql_agent SET statement_timeout = '30s';
ALTER ROLE sql_agent SET lock_timeout = '2s';
ALTER ROLE sql_agent SET idle_in_transaction_session_timeout = '60s';
```

`pg_read_all_data`는 14부터 있는 롤이다. 테이블마다 `GRANT SELECT`를 도는 대신 이걸 쓰면 신규 테이블도 자동으로 읽힌다. 대신 **쓰기 권한은 하나도 주지 않는다.**

MySQL은 계정에 `SELECT`만 주고, 세션 변수로 한 겹 더 막는다.

```sql
CREATE USER 'sql_agent'@'%' IDENTIFIED BY '...';
GRANT SELECT ON appdb.* TO 'sql_agent'@'%';
SET SESSION max_execution_time = 30000;   -- SELECT만 적용
SET SESSION lock_wait_timeout = 2;
```

### 4.2 타임아웃은 3중으로

읽기 전용이라고 안전하지 않다. `SELECT` 하나가 12분 돌면서 CPU를 태울 수 있다. 그래서 세 겹을 건다.

| 층 | 설정 | 막는 것 |
|---|---|---|
| 세션 | `statement_timeout` | 오래 도는 쿼리 |
| 락 | `lock_timeout` | 락 대기로 큐를 막는 것 |
| 트랜잭션 | `idle_in_transaction_session_timeout` | 열어 둔 채 잊은 트랜잭션 |

MySQL은 `max_execution_time`이 **SELECT에만** 적용된다. DDL에는 안 걸린다. 그래서 DDL은 규칙 4에서 따로 다룬다.

### 4.3 샌드박스는 운영과 비용 설정이 같아야 한다

복원한 스냅샷에서 계획을 뽑으면 운영과 다르게 나올 수 있다. `random_page_cost`, `effective_cache_size`, `work_mem`, `default_statistics_target`이 다르면 옵티마이저의 선택이 바뀐다.

- 스냅샷 복원 후 **`ANALYZE`를 반드시** 돌린다.
- 비용 관련 GUC를 운영 값과 맞춘다.
- 가능하면 운영의 읽기 전용 리플리카를 쓴다. 단, 리플리카는 캐시가 데워져 있어 콜드 캐시와 다르게 보일 수 있다.
- PII는 마스킹한다. 에이전트에게 고객 이름·연락처·주민번호가 담긴 테이블을 그대로 주지 않는다.

### 4.4 에이전트의 도구도 좁힌다

Claude Code는 셸을 쓸 수 있다. 그 권한이 곧 DB 권한이 되지 않게 한다.

- 운영 DSN을 환경변수에 두지 않는다. 샌드박스 DSN만 준다.
- `psql`은 `-c` 한 번, 읽기 전용 DSN으로만 호출한다.
- 파일 쓰기는 작업 디렉터리로 제한한다.
- 네트워크는 기본 차단하고, 필요한 MCP 서버만 허용한다.

---

## 5. 규칙 3 — 인덱스는 가설 → 가상 검증 → 승인

### 5.1 실제로 만들기 전에 `hypopg`로 비용을 본다

`hypopg`는 **존재하지 않는 인덱스**를 옵티마이저에게 보여 준다. 카탈로그에 안 들어가고, 내 세션 메모리에만 있다. 그래서 테이블을 붓지 않고도 "이 인덱스가 있으면 계획이 어떻게 바뀌는가"를 볼 수 있다.

```sql
CREATE EXTENSION IF NOT EXISTS hypopg;

-- 후보 1
SELECT * FROM hypopg_create_index(
  'CREATE INDEX ON orders (status, created_at DESC)');

-- 후보 2
SELECT * FROM hypopg_create_index(
  'CREATE INDEX ON orders (customer_id, status, created_at DESC)');

SELECT index_name, pg_size_pretty(hypopg_relation_size(indexrelid)) AS est_size
FROM   hypopg_list_indexes;

EXPLAIN (FORMAT JSON)
SELECT id FROM orders
WHERE  customer_id = 42 AND status = 'PAID'
AND    created_at >= now() - interval '30 days'
ORDER  BY created_at DESC LIMIT 50;

SELECT hypopg_reset();
```

중요한 제약이 있다. **`hypopg`는 `EXPLAIN`(ANALYZE 없이)에서만 쓰인다.** `EXPLAIN ANALYZE`를 붙이면 가상 인덱스는 무시되고 실제 계획이 나온다. 그리고 비용 모델만 흉내 내므로 **실행 시간과 쓰기 비용은 알 수 없다.** `hypopg_relation_size`로 크기만 추정한다.

지원하는 접근 방식도 btree, brin, hash, bloom으로 한정된다. GIN/GiST 후보는 이 방법으로 검증할 수 없다.

### 5.2 인덱스는 공짜가 아니다

조회가 빨라지는 만큼 쓰기가 느려진다. 인덱스 하나마다 INSERT 시 추가 페이지 쓰기, UPDATE 시 인덱스 갱신, WAL 증가가 붙는다. PostgreSQL에서는 인덱스 컬럼이 바뀌면 HOT update가 막혀서 새 버전을 다른 페이지에 써야 한다.

판단에 쓰는 숫자:

```sql
SELECT relname,
       n_tup_ins, n_tup_upd, n_tup_hot_upd,
       round(100.0 * n_tup_hot_upd / GREATEST(n_tup_upd,1), 1) AS hot_pct,
       n_live_tup, n_dead_tup
FROM   pg_stat_user_tables
WHERE  relname = 'orders';
```

`hot_pct`가 높은 테이블에 인덱스를 추가하면 HOT 비율이 떨어지고, 그만큼 bloat가 빨라진다. UPDATE가 많은 테이블일수록 인덱스 후보를 보수적으로 봐야 한다.

### 5.3 중복·접두사 인덱스는 SQL로 거른다

```sql
-- 같은 테이블에서 A의 컬럼이 B의 선행 컬럼과 같은 경우 (접두사 중복)
SELECT a.table_name,
       a.index_name AS redundant,
       b.index_name AS covering
FROM  (SELECT c.relname AS index_name, t.relname AS table_name,
              i.indrelid, i.indkey::text AS cols
       FROM   pg_index i
       JOIN   pg_class c ON c.oid = i.indexrelid
       JOIN   pg_class t ON t.oid = i.indrelid
       JOIN   pg_namespace n ON n.oid = t.relnamespace
       WHERE  n.nspname = 'public') a
JOIN  (SELECT c.relname AS index_name, t.relname AS table_name,
              i.indrelid, i.indkey::text AS cols
       FROM   pg_index i
       JOIN   pg_class c ON c.oid = i.indexrelid
       JOIN   pg_class t ON t.oid = i.indrelid
       JOIN   pg_namespace n ON n.oid = t.relnamespace
       WHERE  n.nspname = 'public') b
  ON  a.indrelid = b.indrelid
 AND  a.index_name <> b.index_name
 AND  b.cols LIKE a.cols || ' %'
ORDER BY 1, 2;
```

한 번도 안 쓰인 인덱스도 후보에서 뺀다.

```sql
SELECT relname, indexrelname, idx_scan, idx_tup_read,
       pg_size_pretty(pg_relation_size(indexrelid)) AS size
FROM   pg_stat_user_indexes
WHERE  idx_scan = 0
ORDER  BY pg_relation_size(indexrelid) DESC
LIMIT  20;
```

단, `idx_scan = 0`은 **통계 리셋 이후** 기준이다. 통계를 리셋한 날짜를 모르면 "안 쓰인다"고 단정할 수 없다. unique 인덱스와 FK를 지탱하는 인덱스는 `idx_scan`이 0이어도 지우면 안 된다.

### 5.4 채택 기준을 미리 정한다

| 기준 | 예 |
|---|---|
| 계획 개선 | Seq Scan → Index Scan, 또는 cost 30% 이상 감소 |
| 실측 개선 | p95 30% 이상 감소 |
| 크기 | 테이블 대비 10% 이하 |
| 쓰기 영향 | 배치 처리량 5% 이내 감소 |
| 중복 | 접두사 중복 없음 |

이 기준을 프롬프트에 넣으면, AI가 "개선됩니다"라고 말할 때 **어떤 숫자로 증명해야 하는지**를 함께 제안한다.

---

## 6. 규칙 4 — DDL은 락 계산서 없이 실행하지 않는다

### 6.1 PostgreSQL: ACCESS EXCLUSIVE는 대기열까지 막는다

`ALTER TABLE ... ALTER COLUMN TYPE`은 대개 테이블 전체를 다시 쓴다. 그동안 ACCESS EXCLUSIVE 락을 잡는다. 문제는 그 락을 **기다리는 것 자체가 뒤따르는 모든 쿼리를 막는다**는 점이다. DDL이 긴 트랜잭션 뒤에 줄을 서면, 그 뒤의 SELECT까지 전부 멈춘다.

그래서 DDL 앞에는 항상 `lock_timeout`을 건다. 락을 못 잡으면 **빨리 실패**하는 게 낫다.

```sql
SET lock_timeout = '2s';
SET statement_timeout = '0';   -- VALIDATE처럼 오래 걸리는 작업은 따로

-- 1) 인덱스는 CONCURRENTLY (트랜잭션 밖에서)
CREATE INDEX CONCURRENTLY idx_orders_cust_status_created
  ON orders (customer_id, status, created_at DESC);
```

`CREATE INDEX CONCURRENTLY`의 대가도 알아야 한다.

- 트랜잭션 블록 안에서 못 쓴다. `BEGIN` 없이 실행해야 한다.
- 실패하면 **INVALID 인덱스가 남는다.** 그대로 두면 쓰기 비용만 먹고 조회에는 안 쓰인다. `DROP INDEX CONCURRENTLY`로 지워야 한다.
- 테이블을 두 번 스캔하고, 오래된 트랜잭션이 있으면 끝나지 않는다.
- 같은 테이블에 다른 DDL이 동시에 돌면 교착이 날 수 있다.

제약 조건은 두 단계로 나눈다.

```sql
-- 2) NOT NULL은 NOT VALID로 먼저 (짧은 락), 나중에 검증
ALTER TABLE orders
  ADD CONSTRAINT orders_total_positive CHECK (total_amount >= 0) NOT VALID;

ALTER TABLE orders VALIDATE CONSTRAINT orders_total_positive;
```

`VALIDATE CONSTRAINT`는 ShareUpdateExclusive 락이라 읽기·쓰기를 막지 않는다. 대신 스캔 시간은 길다. `statement_timeout`을 걸어 두면 중간에 잘려서 처음부터 다시 해야 하니, 이 단계만 따로 늘린다.

### 6.2 MySQL: metadata lock 대기열이 같은 일을 한다

MySQL도 DDL이 metadata lock(MDL)을 잡는다. 긴 트랜잭션이 있으면 DDL이 대기하고, **그 뒤의 쿼리들이 DDL 뒤에 줄을 선다.** 증상은 PostgreSQL과 똑같다.

```sql
-- 지금 잡혀 있는 MDL
SELECT * FROM performance_schema.metadata_locks
WHERE  OBJECT_TYPE = 'TABLE'
ORDER  BY OBJECT_SCHEMA, OBJECT_NAME;

-- 알고리즘을 명시해서, 안 되면 실패하게 만든다
ALTER TABLE orders
  ADD COLUMN channel varchar(32) DEFAULT NULL,
  ALGORITHM=INSTANT, LOCK=NONE;
```

`ALGORITHM`과 `LOCK`을 명시하는 이유는 **"조용히 COPY로 떨어지는 것"** 을 막기 위해서다. MySQL 8.0.12 이후 `ADD COLUMN`은 기본이 INSTANT지만, 컬럼을 합치거나 타입을 바꾸면 INPLACE나 COPY로 내려간다. COPY는 동시 DML을 막는다.

INSTANT도 무한하지 않다. 행 버전이 64개를 넘으면 더는 안 되고, FULLTEXT 인덱스가 있거나 압축 테이블이면 처음부터 불가능하다.

### 6.3 락 계산서 템플릿

AI가 DDL을 제안하면, 아래 항목을 **같이** 내도록 요구한다.

| 항목 | 예 |
|---|---|
| 락 종류 | ACCESS EXCLUSIVE / ShareUpdateExclusive |
| 잡는 시간 | 리라이트 4분 (1,200만 행) |
| 차단되는 것 | 읽기·쓰기 전부 |
| 동시 DDL 가능 | 불가 |
| 실패 시 상태 | INVALID 인덱스 남음 |
| 롤백 | `DROP INDEX CONCURRENTLY` |
| 대안 | 새 컬럼 추가 + 백필 + 교체 |

이 표를 못 채우는 제안은 실행하지 않는다.

---

## 7. 규칙 5 — AI 출력은 '제안'으로만

### 7.1 금지 구문은 코드로 막는다

프롬프트에 "위험한 SQL은 만들지 마"라고 쓰는 건 규칙이 아니다. 실행 직전에 기계적으로 거른다.

```python
BLOCKED = re.compile(
    r"\b(drop|truncate|delete|update|insert|alter\s+system|grant|revoke|"
    r"create\s+(role|user|extension)|copy\s+.*\bfrom\s+program|"
    r"set\s+search_path|vacuum\s+full)\b",
    re.IGNORECASE,
)

def assert_readonly(sql: str) -> None:
    body = strip_comments(sql).strip().rstrip(";")
    if ";" in body:
        raise ValueError("다중 문장 금지")
    if not re.match(r"^\s*(select|with|explain)\b", body, re.IGNORECASE):
        raise ValueError("SELECT/WITH/EXPLAIN 외 실행 금지")
    if BLOCKED.search(body):
        raise ValueError("금지 구문 포함")
```

`WITH ... DELETE` 같은 우회를 막으려면 첫 키워드만 보면 부족하다. 위 코드처럼 본문 전체를 검사하고, 그래도 **권한이 최종 방어선**이다(규칙 2).

### 7.2 승인 게이트

| 단계 | 누가 | 무엇을 |
|---|---|---|
| 제안 | AI | 후보 SQL + 근거 + 예상 효과 |
| 검증 | 스크립트 | 계획·실측·중복·비용 |
| 승인 | 사람 | 채택/기각/보류 |
| 실행 | 사람 또는 배포 파이프라인 | 운영 창구 |

AI가 제안과 실행을 모두 하면 게이트가 아니다. 실행 권한은 **다른 자격증명**으로 분리한다.

### 7.3 근거를 남긴다

채택된 SQL에는 주석으로 근거를 붙인다. 6개월 뒤에 "이 인덱스 왜 있지"를 막는 유일한 방법이다.

```sql
-- idx_orders_cust_status_created
-- 근거: 연구노트 07 / 제안 3 (2026-12-11)
-- EXPLAIN before: Seq Scan, cost 184,220, actual 942,113 rows, 4,120 ms
-- EXPLAIN after : Index Scan, cost 41, id 50 rows, 6 ms
-- 크기: 312 MB / 테이블 8.4 GB (3.7%)
-- 쓰기 영향: 배치 TPS 1,240 → 1,205 (-2.8%)
-- 롤백: DROP INDEX CONCURRENTLY idx_orders_cust_status_created;
```

---

## 8. 자동 검증 워크플로우

### 8.1 전체 흐름

```
느린 쿼리(digest)
   ↓
Claude Code: 후보 SQL/인덱스 생성  ← 스키마 + pg_stats + 기존 인덱스 + EXPLAIN JSON
   ↓
sql_guard.py: 문장 검사 → 읽기 전용 실행 → 계획 파싱 → 판정 JSON
   ↓
사람: 채택/기각 (기준표)
   ↓
배포 파이프라인: DDL 실행 (별도 권한, lock_timeout)
```

{{diagram:assets/diagrams/07-ai-sql-guardrails.svg|그림 1. 후보 생성에서 배포까지 — 다섯 단계는 각각 증거를 남기고, 증거가 없는 제안은 다음 단계로 가지 못한다.}}

### 8.2 `sql_guard.py` — 판정 스크립트

```python
#!/usr/bin/env python3
"""제안된 SELECT를 읽기 전용으로 실행하고 계획을 판정한다."""
import json, re, sys
import psycopg

DSN = "postgresql://sql_agent@localhost:5433/appdb_sandbox"
TIMEOUT_MS = 30_000
MISMATCH_LIMIT = 10.0

BLOCKED = re.compile(
    r"\b(drop|truncate|delete|update|insert|alter\s+system|grant|revoke|"
    r"create\s+(role|user|extension)|copy\s+.*\bfrom\s+program)\b",
    re.IGNORECASE,
)

def strip_comments(sql: str) -> str:
    sql = re.sub(r"/\*.*?\*/", " ", sql, flags=re.S)
    return re.sub(r"--[^\n]*", " ", sql)

def assert_readonly(sql: str) -> None:
    if ";" in sql:
        raise ValueError("다중 문장 금지")
    if not re.match(r"^\s*(select|with|explain)\b", sql, re.IGNORECASE):
        raise ValueError("SELECT/WITH/EXPLAIN 외 실행 금지")
    if BLOCKED.search(sql):
        raise ValueError("금지 구문 포함")

def parse_plan(node, out):
    if not isinstance(node, dict):
        return
    plan = node.get("Plan", node)
    est, act = plan.get("Plan Rows"), plan.get("Actual Rows")
    loops = plan.get("Actual Loops", 1) or 1
    if est and act is not None:
        out.append({
            "node": plan.get("Node Type"),
            "relation": plan.get("Relation Name"),
            "est_rows": est,
            "actual_rows": act * loops,
            "mismatch": max(est, act * loops) / max(min(est, act * loops), 1),
            "filtered": plan.get("Rows Removed by Filter", 0),
            "sort": plan.get("Sort Method"),
        })
    for child in plan.get("Plans", []):
        parse_plan(child, out)

def main(sql: str):
    body = strip_comments(sql).strip().rstrip(";")
    try:
        assert_readonly(body)
    except ValueError as e:
        sys.exit(json.dumps({"verdict": "reject", "reason": str(e)}))

    with psycopg.connect(DSN, autocommit=False) as conn:
        with conn.cursor() as cur:
            cur.execute("SET TRANSACTION READ ONLY")
            cur.execute(f"SET LOCAL statement_timeout = {TIMEOUT_MS}")
            cur.execute("EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) " + body)
            plan = cur.fetchone()[0][0]
        conn.rollback()

    out = []
    parse_plan(plan, out)

    worst = max((n["mismatch"] for n in out), default=1.0)
    seq = [n for n in out if n["node"] == "Seq Scan" and n["filtered"] > 100_000]
    spill = [n for n in out if n.get("sort", "").startswith("external merge")]

    reasons = []
    if worst >= MISMATCH_LIMIT:
        reasons.append(f"row_estimate_mismatch_x{worst:.1f}")
    if seq:
        reasons.append("seq_scan_with_large_filter")
    if spill:
        reasons.append("sort_spill_to_disk")

    print(json.dumps({
        "verdict": "review" if reasons else "pass",
        "exec_ms": plan.get("Execution Time"),
        "planning_ms": plan.get("Planning Time"),
        "mismatch_max": round(worst, 2),
        "reasons": reasons,
        "nodes": out,
    }, ensure_ascii=False, indent=2))

if __name__ == "__main__":
    main(sys.argv[1])
```

이 스크립트가 하는 일은 세 가지다. **허용된 문장인지 확인하고, 읽기 전용으로 실행하고, 계획의 거짓말을 찾는다.** 판정이 `review`면 사람이 본다. `pass`도 승인이 아니라 "기계적 위험 신호 없음"일 뿐이다.

### 8.3 PR 게이트

```yaml
# .github/workflows/sql-review.yml
name: sql-review
on:
  pull_request:
    paths: ["migrations/**.sql", "queries/**.sql"]
jobs:
  guard:
    runs-on: ubuntu-latest
    services:
      postgres:
        image: postgres:16
        env: { POSTGRES_PASSWORD: sandbox }
        ports: ["5433:5432"]
    steps:
      - uses: actions/checkout@v4
      - run: pip install psycopg[binary]
      - run: |
          for f in $(git diff --name-only origin/main...HEAD -- 'queries/*.sql'); do
            python sql_guard.py "$(cat "$f")" >> report.jsonl
          done
      - run: python -c "import json,sys; \
          rows=[json.loads(l) for l in open('report.jsonl')]; \
          sys.exit(1 if any(r['verdict']=='review' for r in rows) else 0)"
```

CI의 빈 Postgres는 데이터가 없어서 계획이 의미 없다. 실제로 쓰려면 **마스킹된 스냅샷**을 복원한 샌드박스를 붙여야 한다. CI는 "문장 규칙 위반"만 잡고, 계획 판정은 별도 샌드박스에서 하는 편이 낫다.

---

## 9. 실제로 돌려 본 결과

5개 느린 쿼리에 대해 AI가 낸 제안 6개를 같은 기준으로 걸렀다.

| # | 제안 | 판정 | 근거 |
|---|---|---|---|
| 1 | `(customer_id, status, created_at DESC)` | 채택 | cost 184,220 → 41, p95 840ms → 12ms, 크기 3.7% |
| 2 | `(created_at)` 단독 | 기각 | 기존 `(created_at, id)`의 접두사 중복 |
| 3 | `(status, created_at, customer_id)` | 기각 | `status` 최빈값 94%, 범위 뒤 컬럼 무효. `hypopg` 비용 3.1배 |
| 4 | `lower(email)` 함수 인덱스 | 보류 | 조회 패턴 확인 필요. 정규화 저장이 먼저 |
| 5 | `ALTER COLUMN memo TYPE varchar(2000)` | 기각 | 1,200만 행 리라이트 + ACCESS EXCLUSIVE 4분 |
| 6 | `CREATE INDEX CONCURRENTLY` (12M) | 채택 | 9분 소요, 1차 시도는 `lock_timeout`으로 INVALID → 재시도 |

6번은 좋은 예다. AI는 "CONCURRENTLY를 쓰면 무중단"이라고 썼지만, 실제로는 오래된 트랜잭션 때문에 두 번 실패했고 INVALID 인덱스가 남았다. **절차의 위험은 문서가 아니라 실행이 알려 준다.**

전체 효과는 이랬다.

| 지표 | 전 | 후 |
|---|---|---|
| 배치 p95 | 41분 | 11분 |
| 조회 p95 | 840ms | 12ms |
| 쓰기 TPS | 1,240 | 1,205 (-2.8%) |
| 인덱스 크기 | 1.9GB | 2.2GB (+312MB) |

쓰기 2.8%를 내고 조회 98%를 얻었다. 이 교환비는 테이블마다 다르므로, **숫자를 남겨 두고 다음 판단의 기준으로 쓴다.**

---

## 10. 체크리스트

### 10.1 에이전트에 넘기기 전

- [ ] 스키마 DDL, 행 수, `pg_stats`(최빈값·빈도), 기존 인덱스 목록을 함께 줬다
- [ ] 느린 쿼리는 리터럴을 정규화한 digest로 줬다
- [ ] 운영 DSN·PII·전체 덤프는 주지 않았다
- [ ] 출력 형식(JSON: 제안·근거·위험·롤백)을 지정했다

### 10.2 제안을 받은 뒤

- [ ] `EXPLAIN ANALYZE` 전후 실측이 있는가
- [ ] 추정/실측 10배 이상 벌어진 노드가 없는가
- [ ] 인덱스가 기존 인덱스의 접두사 중복이 아닌가
- [ ] `hypopg` 비용과 예상 크기를 확인했는가
- [ ] 쓰기 영향(인덱스 수, HOT 비율, TPS)을 계산했는가
- [ ] DDL이면 락 종류·차단 시간·실패 시 상태·롤백이 적혀 있는가
- [ ] `lock_timeout`/`statement_timeout`을 걸었는가
- [ ] 실행 권한이 제안 권한과 분리돼 있는가

### 10.3 배포 후

- [ ] 계획이 실제로 바뀌었는가 (`pg_stat_user_indexes.idx_scan` 증가)
- [ ] p95가 기준만큼 줄었는가
- [ ] 배치 처리량이 허용 범위 안인가
- [ ] bloat·dead tuple 증가율이 정상인가
- [ ] 근거 주석과 롤백 절차를 남겼는가

---

## 11. 정리 — AI는 후보를 만들고, 계획이 결정한다

다섯 규칙을 한 문장으로 줄이면 이렇다.

> **AI의 문장은 근거가 아니다. `EXPLAIN ANALYZE`의 숫자와 `hypopg`의 비용, 그리고 락 계산서만 근거다.**

AI를 쓰면서 좋아진 것은 속도가 아니라 **후보의 수**였다. 사람이 3개 떠올릴 시간에 30개를 받는다. 그중 29개를 버리는 일이 남지만, 버리는 판단을 자동화할 수 있어서 전체 시간은 줄었다.

위험한 것은 AI가 틀리는 게 아니라, **틀린 문장이 그럴듯해서 검증을 건너뛰는 것**이다. 그래서 규칙은 프롬프트가 아니라 코드와 권한에 걸어 두었다.

### 남은 질문

- `hypopg`가 GIN/GiST를 지원하지 않는 공백을 어떻게 메울 것인가. 실제 인덱스를 만든 샌드박스에서 `pg_stat_statements`로 비교하는 방법을 정리해 볼 생각이다.
- MySQL에는 `hypopg` 같은 도구가 없다. `EXPLAIN` + `optimizer_trace`로 비용을 비교하는 절차를 만들어야겠다.
- AI가 낸 DDL의 락 영향을 미리 시뮬레이션하는 도구가 있을까. `pgroll`, `gh-ost`, `pt-online-schema-change`를 같은 조건에서 비교해 보고 싶다.
- 에이전트가 스스로 검증 루프를 돌게 할 때, **어디서 멈추게** 할 것인가. 지금은 사람이 승인하지만, 반복 작업은 자동화할 여지가 있다.

읽으면서 정리한 것 중 확실한 것만 적었다. 틀린 부분이나 "우리 시스템은 이렇게 다르다"는 사례가 있으면 알려 주세요. 다음 노트에 반영하겠습니다.
