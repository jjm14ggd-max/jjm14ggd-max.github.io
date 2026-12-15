---
title: "COUNT(*)가 27ms에서 6ms로 — 커버링 인덱스 하나로 끝낸 상태별 집계 (MySQL 8.0 실측)"
date: 2026-12-16
series: "실무 튜닝 체크리스트 04 · 커버링 인덱스"
tags: [MySQL, 커버링 인덱스, COUNT, 실행계획, SQL 튜닝, DBA]
summary: "상태별 건수 세는 쿼리가 20만 행 테이블에서 27ms씩 걸렸다. 인덱스를 하나 추가해 6ms로 줄이고, 왜 줄었는지(using_index, 힙 접근 제거)를 EXPLAIN으로 확인했다. 첫 실행 138ms → 6.9ms, 반복 실행 27.2ms → 6.2ms. 같은 작업을 인덱스 풀스캔(type=index)으로 처리하던 상태를 ref + 커버링으로 바꾼 기록과, 커버링이 안 되는 경우·쓰기 비용까지 정리했다."
---

> **실무 튜닝 체크리스트 04 · 커버링 인덱스**
>
> - **대상**: MySQL 8.0 InnoDB · 20만 행 `orders` 테이블, 상태 5종 균등 분포
> - **환경**: MySQL **8.0.43** Community, 4 vCPU · RAM 4GB 컨테이너, 데이터 13.5MB · 인덱스 15.1MB
> - **도구**: [EXPLAIN 병목 분석기](/tools/explain-analyzer/) · [테이블·인덱스 용량 계산기](/tools/db-size-calc/) · [복합 인덱스 컬럼 순서 추천기](/tools/index-advisor/)
> - **함께 볼 글**: [인덱스가 있는데 왜 풀스캔일까 — 5가지 실측](/posts/2026-12-16-mysql-index-not-used-5-cases/)
> - **결론부터**: 세는 쿼리는 **인덱스만 읽고 끝낼 수 있다**. `using_index: true` 가 뜨게 만들면 힙(데이터 페이지) 접근이 사라지고, 이 실측에서는 **27.2ms → 6.2ms**(반복 기준), 첫 실행 **138.6ms → 6.9ms**가 됐다.

---

## 1. 상태별 건수 세는 쿼리, 27ms가 아깝다

```sql
SELECT status, COUNT(*) FROM orders WHERE status = 'PAID';
```

40,000행을 세는 쿼리다. 인덱스는 `(customer_id, status)` 와 `(created_at)` 이 있었고, `status` 단독 인덱스는 없었다. 실행계획을 보니 이랬다.

```json
{ "access_type": "index", "key": "idx_customer_status",
  "rows_examined_per_scan": 199304, "using_index": true }
```

`ALL`(테이블 풀스캔)이 아니라 **`index`(인덱스 풀스캔)** 다. `(customer_id, status)` 인덱스에는 `status` 값이 들어 있으니, 테이블 전체를 읽는 대신 **인덱스 전체를 처음부터 끝까지** 읽은 것이다. 행 수는 똑같이 199,304. 20%짜리 값 하나를 세려고 인덱스 20만 행을 다 읽는 셈이다.

| 구분 | access_type | key | using_index | rows_examined | 반복 실행(5회) |
|---|---|---|---|---|---|
| 이전 | `index` (인덱스 풀스캔) | `idx_customer_status` | true | 199,304 | 27.13 ~ 27.79ms |
| 이후 | `ref` | `idx_status_created` | true | 77,872 (추정) | 6.14 ~ 6.27ms |

첫 실행은 **138.59ms → 6.91ms**였다. 콜드 상태에서 데이터 페이지를 처음 읽는 비용이 빠진 영향이 크다.

## 2. 바꾼 것은 한 줄

```sql
CREATE INDEX idx_status_created ON orders (status, created_at);
ANALYZE TABLE orders;
```

`WHERE status = 'PAID'` 에 `COUNT(*)` 만 필요하니, **조건 컬럼(status)을 앞에** 두고 **인덱스에 함께 담긴 다른 컬럼**을 하나 붙였다. 이제 필요한 값이 인덱스 안에 다 있다 — `status` 도, 행 수를 세는 데 필요한 나머지도. MySQL은 데이터 페이지를 열지 않고 인덱스만 읽는다(`using_index: true`).

`using_index: true` 는 "쿼리를 인덱스만으로 처리했다"는 표시다. 이걸 **커버링 인덱스**라고 부른다. `EXPLAIN`(표 형식)에서는 `Extra: Using index` 로 나온다.

## 3. 왜 빨라지나 — 힙 접근이 사라지기 때문

InnoDB는 인덱스 리프에 **PK 값**만 들고 있고, 실제 컬럼 값은 클러스터드 인덱스(PK 순서로 쌓인 데이터 페이지)에 있다.

1. 보조 인덱스에서 조건에 맞는 항목을 찾는다
2. **PK로 데이터 페이지를 찾아간다(랜덤 I/O)** ← 비싼 부분
3. 값을 읽어서 거르고 센다

커버링 인덱스는 2번을 없앤다. 필요한 컬럼이 인덱스에 다 있으니 **1번만 하고 끝난다.** 순차 읽기만 남으니 20만 행을 읽어도 6ms대가 나온다.

이 원리는 세는 쿼리 말고도 그대로 통한다.

- `SELECT status, COUNT(*) ... GROUP BY status` → `(status)` 인덱스만으로 정렬·집계
- `SELECT customer_id, status FROM orders WHERE customer_id = ?` → `(customer_id, status)` 로 이미 커버링
- 목록 화면에서 **인덱스에 있는 컬럼 몇 개만** 보여줄 때 (`id, created_at, status`) → `(created_at, id, status)` 같은 순서로 커버링 가능

## 4. 커버링이 안 되는 흔한 경우

| 상황 | 이유 | 대안 |
|---|---|---|
| `SELECT *` | 모든 컬럼을 인덱스에 넣을 수 없다 | 화면에 필요한 컬럼만 명시 |
| `SELECT body FROM posts WHERE ...` 같은 긴 텍스트 | TEXT/BLOB은 인덱스에 못 넣는다 | PK만 커버링으로 뽑고 2차 조회(지연 조인) |
| `WHERE status = ? ORDER BY created_at DESC` 에 `(status)` 만 | 정렬 컬럼이 인덱스 밖 | `(status, created_at)` 로 정렬까지 커버 |
| 인덱스에 없는 집계 함수 (`SUM(amount)`) | `amount` 가 인덱스에 없음 | `(status, amount)` 또는 집계 테이블 |
| 조건이 여러 개인데 각각 다른 컬럼 | 하나의 인덱스로 다 못 담음 | 쿼리 목록 보고 인덱스 1~2개로 압축 |

특히 `SELECT *` 는 커버링을 **구조적으로 불가능하게** 만든다. 세는 쿼리·존재 확인(`EXISTS`)·목록 첫 페이지는 컬럼을 명시하는 것만으로도 커버링이 열린다.

## 5. 주의: 통계 추정치는 실제와 다르다

이후 실행계획의 `rows_examined_per_scan` 은 **77,872**인데 실제로는 40,000행이다. InnoDB의 인덱스 통계는 페이지 샘플링으로 만들기 때문에, 값 분포가 고를수록 추정이 어긋난다.

- 이 숫자는 **비용 계산용 추정**이지 실제 읽은 행 수가 아니다. 실제 값은 `EXPLAIN ANALYZE` 의 `actual rows` 로 본다.
- 추정이 크게 틀리면 옵티마이저가 다른(더 나쁜) 계획을 고를 수 있다. `ANALYZE TABLE` 로 통계를 갱신하고, 그래도 틀리면 히스토그램(`ANALYZE TABLE ... UPDATE HISTOGRAM ON status`)을 쓴다.

## 6. 커버링 인덱스의 값과 비용

**얻는 것**

- 세는 쿼리·목록 조회에서 랜덤 I/O 제거 (이 실측에서 반복 4.4배, 콜드 20배)
- 읽는 페이지 수 감소 → 버퍼 풀에 다른 데이터가 남는다

**내는 것**

- 인덱스가 하나 늘면 **INSERT/UPDATE/DELETE 마다 그 인덱스도 갱신**된다. 쓰기 많은 테이블에 커버링용 인덱스를 여러 개 만들면 쓰기가 느려진다.
- 인덱스 크기만큼 디스크·버퍼 풀을 먹는다. 위 실측 테이블은 데이터 13.5MB · 인덱스 15.1MB로 **인덱스가 데이터보다 크다**. 컬럼을 더 넣으면 더 커진다.
- 컬럼을 추가할 때는 [용량 계산기](/tools/db-size-calc/)로 늘어날 크기를 먼저 재 본다.

그래서 순서는 항상 이렇다: **자주 도는 쿼리 목록 → 필요한 컬럼만 → 인덱스 1~2개 → 바꾼 뒤 같은 데이터로 재측정.**

## 7. 재현용 체크리스트

1. 대상 쿼리를 `performance_schema` digest 기준으로 고정한다 (상위 10개).
2. `EXPLAIN FORMAT=JSON` 에서 `access_type` 이 `ALL`/`index` 인지 본다. 둘 다 넓게 읽는 것이다.
3. `using_index` 가 `false` 면 힙 접근이 있다는 뜻 — 필요한 컬럼을 모아 커버링 후보를 만든다.
4. `SELECT *` 를 컬럼 명시로 바꾼다.
5. 인덱스 추가 → `ANALYZE TABLE` → **같은 데이터로 5회 반복 측정**한다(첫 실행과 반복 실행을 나눠 기록).
6. 쓰기 부하가 있는 테이블이면 인덱스 추가 전후의 INSERT 지연도 같이 잰다.

> 이 글의 수치는 2026-12-16에 같은 컨테이너에서 `DROP INDEX` → 5회 측정 → `CREATE INDEX` → 5회 측정 순으로 잰 값이다. 절대 시간은 장비에 따라 달라지지만, **읽는 행 수(199,304 → 77,872 추정)와 `using_index` 변화**는 장비와 무관하게 재현된다.
