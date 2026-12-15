---
title: "인덱스가 있는데 왜 풀스캔일까 — MySQL 8.0에서 옵티마이저가 인덱스를 건너뛰는 5가지 (20만 행 실측)"
date: 2026-12-16
series: "실무 튜닝 체크리스트 03 · 인덱스 미사용 진단"
tags: [MySQL, 인덱스, 실행계획, SQL 튜닝, DBA, 성능]
summary: "인덱스를 만들어 두고도 EXPLAIN에 type=ALL이 찍히는 이유 다섯 가지를 MySQL 8.0.43에서 20만 행 테이블로 직접 재현했다. 컬럼 함수(DATE), 앞자리 와일드카드, 왼쪽 접두 규칙 위반, 선택도 낮은 값, 그리고 결과까지 틀리는 타입 불일치까지 — 각 케이스의 rows_examined와 실행 시간, 고친 뒤의 수치를 같이 적었다. 조건을 넣으면 위험 패턴을 짚어 주는 무료 도구 /tools/sql-checker/ 와 /tools/explain-analyzer/ 도 붙였다."
---

> **실무 튜닝 체크리스트 03 · 인덱스 미사용 진단**
>
> - **대상**: MySQL 8.0 InnoDB · 단일 테이블 조회 + 적은 갱신(OLTP) 워크로드
> - **환경**: MySQL **8.0.43** Community, 4 vCPU · RAM 4GB 컨테이너, 테이블 200,000행(데이터 13.5MB · 인덱스 15.1MB)
> - **도구**: [SQL 위험 패턴 진단기](/tools/sql-checker/) · [EXPLAIN 병목 분석기](/tools/explain-analyzer/) · [복합 인덱스 컬럼 순서 추천기](/tools/index-advisor/)
> - **함께 볼 글**: [EXPLAIN ANALYZE 병목, 5분 안에 잡는 법](/posts/2026-12-15-explain-analyze-5min-bottleneck/) · [복합 인덱스 컬럼 순서, 무엇을 앞에 두나](/posts/2026-12-15-composite-index-column-order/)
> - **결론부터**: 풀스캔이 나오는 이유는 대부분 **인덱스가 없어서가 아니라, 조건이 인덱스를 쓸 수 있는 모양이 아니어서**다. 판정은 `EXPLAIN FORMAT=JSON`의 `access_type`·`key`·`rows_examined_per_scan` 세 줄로 끝난다.

---

## 1. 문제: 인덱스는 3개인데 0.13초가 걸린다

주문 테이블에 인덱스를 세 개 걸어 두고, 상태별 건수를 세는 쿼리를 돌렸다.

```sql
SELECT status, COUNT(*) FROM orders WHERE status = 'PAID';
-- 40,000행 반환, 131.57ms
```

`status` 로 조회하는데 `status` 인덱스는 없다. 그런데 `(customer_id, status)` 복합 인덱스가 있으니 "두 번째 컬럼이라도 쓸 수 있지 않나" 싶지만, 옵티마이저는 그 인덱스를 **아예 후보에서 뺀다**. 실제 실행계획은 이랬다.

```json
{ "access_type": "ALL", "key": null, "possible_keys": null,
  "rows_examined_per_scan": 199304, "attached_condition": "(`lab`.`orders`.`status` = 'PAID')" }
```

`key`가 `null`이고 `possible_keys`까지 비어 있다. **인덱스가 있는데 후보에도 안 올랐다는 뜻**이다. 이 글은 그 상태가 만들어지는 조건 다섯 개를 하나씩 재현한 기록이다.

## 2. 실측 환경과 테이블

| 항목 | 값 |
|---|---|
| 버전 | MySQL 8.0.43 (Community, 최소 tarball) |
| 컨테이너 | 4 vCPU · RAM 4GB |
| 테이블 | `orders` 200,000행 (고객 20,000명, 상태 5종 균등, 2026년 내 생성시각) |
| 크기 | 데이터 13.5MB · 인덱스 15.1MB |
| 인덱스 | PK `id`, `(customer_id, status)`, `(created_at)` |

200,000행을 넣는 데 3.7초, `ANALYZE TABLE` 후 통계가 잡힌 상태에서 측정했다. 상태 분포는 `PAID`·`READY`·`SHIPPED`·`CANCEL`·`REFUND` 각 40,000행으로 **선택도가 나쁜 값을 일부러 넣었다**(실무에서 자주 만나는 모양이다).

## 3. 결과 한 표

| # | 조건 | access_type | 사용 인덱스 | rows_examined | 시간 |
|---|---|---|---|---|---|
| 0 | `customer_id = 1 AND status = 'PAID'` | `ref` | `(customer_id, status)` | 10 | 0.54ms |
| 1 | `DATE(created_at) = '2026-03-01'` | **ALL** | 없음 | **199,304** | 52.81ms |
| 2 | `customer_id = '1'` (문자열 상수) | `ref` | `(customer_id, status)` | 10 | 0.55ms |
| 3 | `memo LIKE '%order-19%'` | **ALL** | 없음 | **199,304** | 94.99ms |
| 4 | `customer_id = 1 OR created_at >= '2026-11-01'` | `index_merge` | `sort_union` | 14,914 | 29.60ms |
| 5 | `status = 'PAID'` | **ALL** | 없음 | **199,304** | 131.57ms |
| 6 | `status = 'REFUND' AND memo = 'order-1234'` | **ALL** | 없음 | **199,304** | 50.93ms |
| 7 | `status = 0` (문자열 컬럼에 숫자) | **ALL** | 없음 | **199,304** | 737.20ms |

같은 테이블, 같은 데이터에서 **0.54ms와 737ms가 갈린다.** 1,300배 차이다.

## 4. 케이스별로 무슨 일이 일어났나

### 4-1. 컬럼을 함수로 감쌌을 때 — `DATE(created_at)`

```sql
WHERE DATE(created_at) = '2026-03-01'      -- 풀스캔, 52.81ms
WHERE created_at >= '2026-03-01'
  AND created_at <  '2026-03-02'            -- range, 4.44ms
```

`attached_condition`에 `cast(created_at as date) = '2026-03-01'`이 그대로 찍힌다. 인덱스는 `created_at`의 **원래 값**으로 정렬돼 있는데, 조건은 변환된 값으로 비교하니 순서를 쓸 수 없다. 함수를 컬럼에서 떼어내 범위 조건으로 바꾸면 같은 631행을 **52.81ms → 4.44ms**로 가져온다.

`WHERE YEAR(created_at) = 2026`, `WHERE UPPER(email) = ...`, `WHERE amount * 1.1 > 1000` 도 전부 같은 이유로 인덱스를 놓친다. (예외: MySQL 8.0.13+ 의 함수 기반 인덱스는 `(CAST(created_at AS DATE))` 처럼 인덱스 쪽에 식을 걸면 다시 쓸 수 있다. 대신 쓰기 비용이 붙는다.)

### 4-2. 앞자리가 고정되지 않은 LIKE — `'%order-19%'`

B-tree는 앞에서부터 비교한다. `%`로 시작하면 첫 글자가 뭐든 맞을 수 있으니 **모든 리프 페이지를 봐야 한다.** 199,304행을 훑어 11,111행을 반환하는 데 94.99ms.

```sql
-- 앞자리 고정 + 인덱스 추가
CREATE INDEX idx_memo ON orders (memo);
WHERE memo LIKE 'order-1234%'    -- range, 111행, 1.27ms
```

전문 검색이 필요하면 LIKE가 아니라 FULLTEXT(ngram) 나 별도 검색엔진으로 가야 한다. LIKE에 인덱스를 더 붙여도 `%...%` 는 안 빨라진다.

### 4-3. 왼쪽 접두 규칙 위반 — 두 번째 컬럼만 조건에 쓸 때

`(customer_id, status)` 인덱스는 `customer_id` → `status` 순으로 정렬돼 있다. `status`만 조건에 쓰면 첫 컬럼이 비어 있어 인덱스를 못 쓴다. `possible_keys`가 비어 있는 게 그 증거다.

```sql
WHERE status = 'REFUND' AND memo = 'order-1234'   -- 199,304행, 50.93ms
```

이런 조회가 실제로 잦다면 답은 "인덱스를 더 만든다"가 아니라 **그 쿼리 목록을 먼저 모으는 것**이다. 어떤 조건 조합이 반복되는지 세고 나서야 `(status, memo)` 를 만들지, `(memo)` 를 만들지 정할 수 있다. 컬럼 순서를 정하는 규칙은 [이전 글](/posts/2026-12-15-composite-index-column-order/)에 정리해 두었다.

### 4-4. 선택도가 낮은 값 — 20%가 걸리는 조건

`status = 'PAID'` 는 40,000행, **전체의 20%**다. 인덱스로 40,000번 랜덤 액세스를 하는 것보다, 199,304행을 순차로 읽으며 거르는 편이 싸다고 옵티마이저가 판단한다. 이 판단은 틀리지 않았다 — 실제로 131.57ms가 나왔다.

이때의 정답은 "무조건 인덱스"가 아니라 **읽는 양을 줄이는 것**이다.

- 세는 게 목적이면 커버링 인덱스로 힙 접근을 없앤다 → `(status, created_at)` 추가 후 131.57ms → **6.77ms** ([따로 정리한 글](/posts/2026-12-16-covering-index-count/))
- 범위를 좁힐 컬럼을 함께 준다 → `status = 'PAID' AND created_at >= ...`
- 20%를 세는 화면이라면, 그 화면이 정말 매번 전체를 세야 하는지 먼저 의심한다(집계 테이블·캐시)

### 4-5. 타입이 어긋났을 때 — 결과까지 틀리는 유일한 케이스

```sql
WHERE status = 0        -- VARCHAR(16) 컬럼에 숫자 0
```

이건 느린 게 문제가 아니다. **200,000행 전부를 반환했다.** `'PAID'` 같은 문자열을 숫자로 비교하면 0으로 변환되고(경고만 남는다), 조건이 모든 행에 참이 된다. 737.20ms에 전체 행이 나왔다.

문자열 컬럼에 숫자를, 숫자 컬럼에 문자열을 넣는 실수는 **결과를 조용히 망친다.** 실행계획에서 `attached_condition`에 `status = 0` 이 보이면 쿼리 결과를 믿기 전에 타입부터 확인해야 한다. (반대로 `BIGINT` 컬럼에 `'1'` 같은 문자열 상수를 쓰는 건 문제가 없다 — 상수를 숫자로 바꾸면 되기 때문이다. 실측에서도 `customer_id = '1'` 은 정상적으로 `ref` 를 탔다.)

### 참고: OR는 생각보다 잘 처리된다

`customer_id = 1 OR created_at >= '2026-11-01'` 은 `index_merge`(`sort_union`)로 두 인덱스를 합쳐 14,914행만 봤다(29.60ms). "OR는 무조건 UNION으로 쪼개라"는 옛말은 MySQL 8.0에서 항상 맞지 않다. 같은 조건을 `UNION ALL` 두 갈래로 나눠 보니 이번엔 **47.31ms로 더 느렸다** — 한쪽이 8,291행으로 넓어서 두 번 읽는 비용이 더 컸다. 쪼개는 판단도 결국 실행계획으로 확인해야 한다.

## 5. 판정 절차 — EXPLAIN에서 이 다섯 줄만 본다

```
EXPLAIN FORMAT=JSON SELECT ...;
```

| 필드 | 보는 법 |
|---|---|
| `access_type` | `ALL` = 풀스캔, `index` = 인덱스 풀스캔(이것도 넓게 읽는 것), `range`/`ref`/`eq_ref` = 의도대로 |
| `key` | `null` 이면 인덱스를 안 썼다 |
| `possible_keys` | `null` 이면 **후보에도 안 올랐다** → 조건 모양 문제 |
| `used_key_parts` | 몇 번째 컬럼까지 썼는지 (`['customer_id']` = 한 칸만) |
| `rows_examined_per_scan` | 실제로 볼 행 수. 반환 행수와 비교해 100배 이상 차이면 의심 |
| `attached_condition` | 인덱스로 못 거르고 **읽은 뒤에** 거른 조건. 여기 뭐가 있으면 그 조건은 인덱스 밖이다 |

이 다섯 줄을 사람이 매번 읽기 번거로우면 [EXPLAIN 병목 분석기](/tools/explain-analyzer/)에 JSON을 붙여 넣으면 된다. 브라우저 안에서만 돌고 서버로 보내지 않는다. 쿼리 자체의 위험 패턴(함수 감싸기·앞자리 `%`·타입 불일치·`SELECT *`)은 [SQL 위험 패턴 진단기](/tools/sql-checker/)가 먼저 짚어 준다.

## 6. 고치는 순서 (실무에서 쓰는 순서 그대로)

1. **느린 쿼리 목록을 먼저 고정한다.** `performance_schema` 의 digest 기준 상위 10개를 뽑는다. 인덱스를 먼저 만들면 대개 쓰이지 않는 인덱스만 늘어난다.
2. **조건 모양을 고친다.** 함수 제거, `%` 제거, 타입 맞추기. 이 세 가지는 인덱스를 추가하지 않고도 대부분 해결된다. (**결과가 틀리는 케이스도 여기서 잡힌다.**)
3. **인덱스를 설계한다.** 등호 → 정렬 → 범위 순, 그리고 그 인덱스를 쓰는 쿼리 목록이 실제로 있는지 확인. → [컬럼 순서 추천기](/tools/index-advisor/)
4. **읽는 양을 줄인다.** 커버링 인덱스, 범위 축소, 집계 테이블.
5. **바꾼 뒤 같은 데이터로 다시 잰다.** `EXPLAIN ANALYZE` 로 예상과 실측을 비교한다. 이 글의 모든 수치도 5단계를 거친 뒤의 값이다.

> 인덱스를 하나 더 만드는 건 마지막 카드다. 쓰기 비용과 통계 갱신 비용이 같이 늘어나고, 잘못 만든 인덱스는 지우는 데도 시간이 든다.

## 7. 정리

- 풀스캔의 원인은 **인덱스 부재보다 조건 모양**인 경우가 많다. `possible_keys: null` 이 그 신호다.
- 함수·앞자리 `%`·접두 규칙 위반은 **고칠 수 있는 쿼리 문제**다. 인덱스를 늘리기 전에 이걸 먼저 본다.
- 선택도가 낮은 조건은 옵티마이저 판단이 맞다. **읽는 양 자체를 줄여야** 한다.
- **타입 불일치는 느린 정도가 아니라 결과가 틀리는 문제**다. `attached_condition` 에서 먼저 찾는다.
- 측정은 같은 데이터로. 이 글의 200,000행 테이블과 스크립트는 재현 가능한 형태로 함께 돌렸다.
