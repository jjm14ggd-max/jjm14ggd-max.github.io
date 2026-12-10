---
title: "옵티마이저는 왜 11,585행을 68행이라고 믿는가 — 독립 가정과 q-error"
date: 2026-12-11
series: "통계 시리즈 01 · 카디널리티 추정"
tags: [PostgreSQL, SQL 튜닝, 실행계획, 통계, DBA]
summary: "PostgreSQL 16.2에 60만 행 주문 테이블과 300만 행 주문항목을 만들고, region·city·district 세 조건을 동시에 건 조인에서 옵티마이저가 Estimated Rows를 68행으로 잡는 동안 실제로는 11,585행이 나오는 것을 EXPLAIN ANALYZE로 확인했다. q-error 170배. 원인은 세 컬럼을 독립 사건으로 곱하는 선택도 계산이고, 이 시리즈는 그 오차를 어떻게 재고 고치고 다시 틀리는지를 실측으로 따라간다."
---

> **통계 시리즈 01 · PostgreSQL 16.2 · 카디널리티 추정 / q-error**
> 환경: PostgreSQL 16.2 · shared_buffers 768MB · work_mem 16MB · shared_buffers 기준 캐시 적중 · 병렬 쿼리 끔(jit off) · 5회 중앙값
> 데이터: orders **600,000행**(58MB) · order_items **3,000,000행**(388MB, 주문당 5건) — Zipf 편향 + region→city→district 함수 종속
> 읽은 것: `EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON)`, `pg_stats`, 옵티마이저의 선택도 추정 규칙
> 코드·원자료: [github.com/jjm14ggd-max/db-stats-anomaly-lab](https://github.com/jjm14ggd-max/db-stats-anomaly-lab) (MIT)
> 결론부터: **세 조건의 선택도를 곱하면 68행, 실제는 11,585행. 이 170배가 이후 모든 이야기의 출발점이다.**

---

{{diagram:assets/diagrams/16-stats-cardinality-gap.svg|그림 1. 같은 WHERE 절에 대한 두 개의 답. 왼쪽은 옵티마이저가 pg_stats의 주변 분포를 곱해서 얻은 값이고, 오른쪽은 실제 데이터다.}}

## 1. 옵티마이저가 하는 일은 곱셈이다

`WHERE a = 1 AND b = 2` 의 결과 행 수를 옵티마이저는 이렇게 계산한다.

```
예상 행 수 = 테이블 행 수 × 선택도(a) × 선택도(b)
```

선택도는 `pg_statistic` 에 저장된 통계로 구한다. 값이 자주 나오면 MCV(most common values) 목록에서 빈도를 읽고, 그 사이 값이면 히스토그램으로 보간한다. 여기까지는 정확하다. 문제는 **AND로 묶인 조건끼리 곱한다**는 가정이다. 이 곱셈이 맞으려면 두 컬럼이 서로 독립이어야 한다.

운영 데이터에서 두 컬럼이 독립인 경우는 드물다. 도시는 지역에 속하고, 구는 도시에 속하고, 상품 분류는 브랜드에 따라 다르다. 그런데 옵티마이저는 확장 통계(`CREATE STATISTICS`)가 없으면 이 사실을 모른다.

## 2. 실험대

컬럼 세 개를 계층으로 만들었다.

| 컬럼 | 도메인 | 분포 | 관계 |
|---|---|---|---|
| `region_id` | 20개 | Zipf α=1.0 (1위가 27.8%) | — |
| `city_id` | 200개 (지역당 10) | 지역 내 Zipf α=0.9 | 반드시 한 지역에 속함 |
| `district_id` | 1,000개 (도시당 5) | 도시 내 Zipf α=0.8 | 반드시 한 도시에 속함 |

`city_id → region_id`, `district_id → city_id` 는 함수 종속이다. 데이터 생성은 §2의 생성기(다음 글)로 24초 걸렸고, 결과는 이렇게 생겼다.

```sql
SELECT region_id, count(*) FROM orders GROUP BY 1 ORDER BY 2 DESC LIMIT 5;
 region_id | count
-----------+--------
         1 | 167013
         2 |  83638
         3 |  55797
         4 |  41094
         5 |  33407
```

1번 지역이 전체의 27.8%다. 전형적인 Zipf 형태이고, 이런 편향은 `pg_stats` 의 MCV가 잘 잡는다. 실제로 `region_id = 1` 단독 조건의 추정은 168,820행 / 실제 167,013행, **q-error 1.01** 이다. 단일 컬럼은 문제가 없다.

문제는 세 컬럼을 함께 걸 때다.

## 3. q-error 라는 자

추정 오차를 한 숫자로 만들 때는 q-error를 쓴다.

```python
def qerror(est: float, actual: float) -> float:
    est, actual = max(est, 1.0), max(actual, 1.0)
    return max(est / actual, actual / est)   # 항상 1 이상, 대칭
```

* 1.0 이면 완벽, 2.0 이면 두 배 틀림, 170 이면 170배 틀림.
* 과소추정과 과대추정을 같은 크기로 센다. 플랜에 미치는 영향은 방향에 따라 다르지만, "얼마나 모르는가"는 대칭으로 두는 편이 비교하기 쉽다.
* 실제 0행일 때 0으로 나누지 않도록 분모를 1로 올린다. 이 처리는 뒤에 나올 "모순 조건"에서 중요해진다.

## 4. 첫 측정 — 68행 vs 11,585행

```sql
EXPLAIN (ANALYZE, BUFFERS)
SELECT o.order_id, o.amount, i.item_id, i.sku_id, i.unit_price
  FROM orders o
  JOIN order_items i ON i.order_id = o.order_id
 WHERE o.region_id = 2 AND o.city_id = 201 AND o.district_id = 2011;
```

```
 Nested Loop  (cost=0.28..16528.46 rows=340 width=52)
              (actual time=0.045..135.912 rows=57871 loops=1)
   ->  Seq Scan on orders  (cost=0.00..16212.00 rows=68 width=22)
                           (actual time=0.011..26.104 rows=11585 loops=1)
         Filter: ((region_id = 2) AND (city_id = 201) AND (district_id = 2011))
         Rows Removed by Filter: 588415
   ->  Index Scan using order_items_order_id_idx on order_items
         (cost=0.28..4.59 rows=6 width=26) (actual time=0.006..0.006 rows=5 loops=11585)
 Planning Time: 0.412 ms
 Execution Time: 137.7 ms
 Buffer usage: shared hit=98333
```

읽을 것은 세 줄이다.

1. **`rows=68` / `actual ... rows=11585`** — orders 스캔 노드의 추정과 실제. q-error 170.4.
2. **`loops=11585`** — 안쪽 인덱스 스캔이 11,585번 돌았다. 옵티마이저는 68번 돌 것이라고 생각했다.
3. **`rows=340`** — 조인 결과 추정. 실제는 57,871행. 여기서도 170배.

이 170배는 어디서 왔나. 세 컬럼의 주변 선택도를 곱하면:

```
0.16 (region=2) × 0.32 (city=201) × 0.13 (district=2011) ≈ 0.0067
600,000 × 0.0067 ≈ 68행
```

실제로는 `city_id=201` 이 이미 `region_id=2` 를 함의하므로, 두 조건을 곱하는 순간 같은 사실을 세 번 세게 된다. 함수 종속이 있는 계층 컬럼에서는 **조건을 늘릴수록 추정이 기하급수적으로 작아진다**.

## 5. 쿼리별로 재 보면

같은 데이터에 일곱 개 쿼리를 걸었다. 모두 "기본 통계(target 100), 확장 통계 없음" 상태다.

| 쿼리 | 추정 | 실제 | q-error | 플랜 |
|---|---|---|---|---|
| q1 3중 상관 조인 | 68 | 11,585 | **170.4** | Nested Loop |
| q2 3중 상관 count | 68 | 11,585 | 170.4 | 단일 스캔 |
| q3 2중 상관 count | 3,690 | 26,071 | 7.1 | 단일 스캔 |
| q4 단일 편향 count | 168,820 | 167,013 | 1.01 | 단일 스캔 |
| q5 범위 조건 count | 189,648 | 189,833 | 1.00 | 단일 스캔 |
| q6 희귀 3중 상관 조인 | 8 | 5,075 | **634.4** | Nested Loop |
| q7 모순 조건 조인 | 723 | **0** | 723.0 | Nested Loop |

세 가지가 바로 보인다.

* **조건이 늘수록 틀린다.** 2중은 ×7, 3중은 ×170. 계층 깊이만큼 오차가 커진다.
* **희귀 값에서 더 틀린다.** q6은 ×634. 지역 4의 점유율이 낮아 곱셈의 손실이 커진다.
* **0행은 특별하다.** q7은 `city_id=101`(지역 1 소속)을 `region_id=20` 으로 질의했다. 정답은 0행인데 옵티마이저는 723행을 예상한다. 곱셈은 "불가능"을 표현할 방법이 없다.

## 6. 이 오차가 실제로 무엇을 망치는가

추정이 틀리면 플랜이 틀린다. 위 실행계획에서 옵티마이저는 안쪽 인덱스를 **68번** 도는 Nested Loop를 골랐다. 이 워크로드에서는 결과적으로 그 선택이 나쁘지 않았다(다음 글들에서 자세히 다룬다). 그러나 판단의 근거가 틀렸다는 사실은 남는다.

운영에서 이 오차가 비싸지는 순간은 정해져 있다.

* 조인 결과가 **수십만 행**으로 불어날 때 — Nested Loop가 맞는지 Hash Join이 맞는지가 갈린다.
* 조인이 **여러 개** 이어질 때 — 작은 쪽을 안쪽에 두는 조인 순서가 뒤집힌다.
* **LIMIT** 이 붙을 때 — "20행만 필요하니 조금만 스캔하면 된다"는 판단이 틀린다.

다음 글에서는 이 오차를 어떻게 재현 가능하게 만드는지(데이터 생성기), 그리고 통계를 고쳐서 q-error를 1.02까지 떨어뜨리는 과정을 본다. 그런데 미리 말해 두면, **추정을 고쳐도 항상 빨라지지는 않았다.** 그 지점이 이 시리즈의 절반이다.

## 7. 체크리스트 — 지금 내 DB에서 확인할 것

```sql
-- 1) 확장 통계가 아예 없는지
SELECT count(*) AS ext_stats FROM pg_statistic_ext;

-- 2) 자주 함께 쓰는 컬럼 쌍 찾기 (pg_stat_statements 기준)
SELECT query FROM pg_stat_statements
 WHERE query ILIKE '%region%' AND query ILIKE '%city%'
 ORDER BY total_exec_time DESC LIMIT 20;

-- 3) 추정-실제 오차 훑기 (실행은 EXPLAIN ANALYZE 로)
EXPLAIN (ANALYZE, BUFFERS) <문제 쿼리>;
```

`pg_stats` 를 직접 보면 MCV와 히스토그램이 어디까지 잡고 있는지 알 수 있다.

```sql
SELECT attname, null_frac, n_distinct, array_length(most_common_vals::text[], 1) AS mcv_len, correlation
  FROM pg_stats WHERE tablename = 'orders' AND attname IN ('region_id','city_id','district_id');
```

세 행만 봐도 감이 온다. 각각의 MCV는 충실하고 `correlation` 도 높다. **컬럼 하나하나를 잘 아는 것과, 컬럼 사이를 아는 것은 다른 일이다.**
