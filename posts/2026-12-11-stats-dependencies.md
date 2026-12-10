---
title: "CREATE STATISTICS 하나로 170배가 1.02가 되기까지 — 그리고 그 직후 4배 느려진 쿼리"
date: 2026-12-11
series: "통계 시리즈 04 · 카디널리티 추정"
tags: [PostgreSQL, 통계, 실행계획, SQL 튜닝, DBA]
summary: "PostgreSQL 16.2에서 CREATE STATISTICS (dependencies)를 세 컬럼에 걸자 q-error가 170배에서 1.02로 떨어졌다. 컬럼 사이의 함수 종속 강도를 실제로 학습한다. 그런데 같은 순간 플랜이 Nested Loop에서 Hash Join으로 바뀌었고, 실행 시간은 137.7ms에서 573.5ms로 4.2배 느려졌다. 추정을 고치는 일과 좋은 플랜을 고르는 일이 왜 다른지를 실측으로 따라간다."
---

> **통계 시리즈 04 · 확장 통계(dependencies)**
> 전후: q1 추정 **68 → 11,340** (실제 11,585) · q-error **170.4 → 1.02** · 플랜 Nested Loop → **Hash Join** · 실행 **137.7ms → 573.5ms**
> ANALYZE: 2.6s 추가 · `pg_statistic` 189kB 유지 (확장 통계는 별도 카탈로그)
> 코드·원자료: [db-stats-anomaly-lab](https://github.com/jjm14ggd-max/db-stats-anomaly-lab)

---

## 1. 확장 통계가 배우는 것

`CREATE STATISTICS` 는 컬럼 하나가 아니라 **컬럼 묶음**에 대한 통계를 만든다. 종류가 세 가지다.

| 종류 | 배우는 것 | 쓰이는 곳 |
|---|---|---|
| `dependencies` | 컬럼 간 함수 종속 강도 | `WHERE a=? AND b=?` 선택도 |
| `ndistinct` | 묶음의 서로 다른 값 조합 수 | `GROUP BY a,b` 행 수 추정 |
| `mcv` | 묶음의 자주 나오는 조합 | 조합 조건의 선택도 |

먼저 `dependencies` 하나만 켰다.

```sql
CREATE STATISTICS orders_geo_dep (dependencies)
    ON region_id, city_id, district_id FROM orders;
ANALYZE orders;
```

## 2. 무엇을 배웠나

`pg_stats_ext` 를 열어 보면 종속 강도가 숫자로 나온다.

```sql
SELECT statistics_name, attnames, n_distinct, dependencies
  FROM pg_stats_ext WHERE tablename = 'orders';
```

```
statistics_name | attnames                          | dependencies
----------------+-----------------------------------+-------------------------------------------
orders_geo_dep  | {region_id,city_id,district_id}   | {"2 => 1": 1.000000, "3 => 1": 1.000000,
                                                        "3 => 2": 1.000000, ...}
```

`"3 => 1": 1.0` 은 "district_id를 알면 region_id가 완전히 결정된다"는 뜻이다. 1.0은 완전 함수 종속이다. 세 컬럼이 계층이므로 세 쌍 모두 1.0이 나왔다.

옵티마이저는 이 값을 선택도 계산에 넣는다. 두 컬럼의 선택도를 곱하는 대신, 종속이 있으면 **더 선택적인 쪽만** 적용한다.

```
기존:   n × s(region) × s(city) × s(district) = 68
종속:   n × max(s(region), s(city), s(district)) ≈ n × s(city) = 11,340
```

실제 11,585와 2% 차이다. **곱셈을 덧셈(최댓값)으로 바꾼 것**이 전부인데 결과가 170배 달라졌다.

## 3. 결과 — 추정은 끝났다

| 쿼리 | 기본 | +dependencies | 개선 |
|---|---|---|---|
| q1 3중 상관 조인 | 68 / 11,585 (×170) | 11,340 / 11,585 (**×1.02**) | 167배 |
| q2 3중 count | 68 / 11,585 (×170) | 11,340 / 11,585 (×1.02) | 167배 |
| q3 2중 count | 3,690 / 26,071 (×7.1) | 25,810 / 26,071 (×1.01) | 7배 |
| q6 희귀 3중 조인 | 8 / 5,075 (×634) | 5,200 / 5,075 (×1.02) | 620배 |

정확도만 보면 완벽하다. 6개 쿼리 중 4개가 1~2% 안으로 들어왔다. 여기서 실험을 멈추고 "확장 통계를 쓰세요"라고 결론 내리기 쉽다.

## 4. 그런데 실행 시간이 4.2배가 됐다

같은 실행계획을 다시 뽑았다.

```
-- +dependencies
 Hash Join  (cost=16212.30..40623.55 rows=56700 width=52)
            (actual time=26.104..571.882 rows=57871 loops=1)
   ->  Seq Scan on orders  (cost=0.00..16212.00 rows=11340 width=22)
                           (actual time=0.010..26.011 rows=11585 loops=1)
   ->  Hash  (cost=... rows=3000000)
         ->  Seq Scan on order_items  (actual time=0.008..191.442 rows=3000000 loops=1)
 Planning Time: 0.398 ms
 Execution Time: 573.5 ms
```

플랜이 Nested Loop에서 Hash Join으로 바뀌었다. 추정이 "11,340행이면 해시를 만드는 게 싸다"고 판단한 것이다. 그런데 실제로는 **137.7ms → 573.5ms** 로 느려졌다.

이상한 일인가? 아니다. 추정이 맞아도 비용 모델이 틀리면 이런 일이 생긴다. 확인해 보자.

## 5. 강제 비교 — 알고리즘만 바꾸면

같은 통계, 같은 데이터, 같은 캐시 상태에서 조인 알고리즘만 강제로 고정했다.

```sql
SET enable_hashjoin = off; SET enable_mergejoin = off;   -- Nested Loop 강제
SELECT ... ;
SET enable_hashjoin = on; SET enable_mergejoin = on;
SET enable_nestloop = off;                                -- Hash Join 강제
SELECT ... ;
```

| 조인 방식 | buffer hit | buffer read | 실행(ms) |
|---|---|---|---|
| **Nested Loop** | 98,333 | 0 | **97.7** |
| **Hash Join** | 39,920 | 2,830 | **475.5** |

같은 결과(57,871행)를 내는 두 방법의 차이가 **4.9배**다. Hash Join은 버퍼를 4분의 1도 안 쓰는데 4.9배 느리다. 이유는 단순하다.

* Hash Join은 **300만 행을 순차로 다 읽는다.** 3MB 버퍼에 들어가는 데이터를 매번 처음부터 훑는다.
* Nested Loop는 **11,585번 인덱스를 찌른다.** 각 찌르기가 5행씩만 가져오고, 필요한 5만 7천 행만 만진다.

이 워크로드에서 "필요한 행"은 전체의 1.9%다. 1.9%를 얻기 위해 100%를 읽는 것이 해시 조인이다. **선택도가 낮은 쿼리에서 해시 조인은 원래 손해다.**

## 6. 그럼 옵티마이저는 왜 해시를 골랐나

비용 모델을 보면 답이 나온다. PostgreSQL의 기본 상수는 이렇다.

```
seq_page_cost     = 1.0     (순차 페이지 1장)
random_page_cost  = 4.0     (랜덤 페이지 1장 = 순차 4장)
```

디스크 시대의 값이다. 이 가정에서 Nested Loop의 비용은 이렇게 계산된다.

```
NL 비용 ≈ outer 행 수 × (인덱스 스캔 비용 + inner 행 수 × random_page_cost)
       ≈ 11,340 × (2.0 + 5 × 4.0)  ≈  249,000
Hash 비용 ≈ orders 스캔 16,212 + items 스캔 36,000 + 해시 1회 ≈ 52,000
```

해시가 5배 싸다. 그런데 **실제로는 인덱스 페이지가 shared_buffers에 있었다**(buffer read = 0). 랜덤 읽기 비용이 4가 아니라 1에 가까웠다면 계산이 뒤집힌다.

```
NL 비용 ≈ 11,340 × (2.0 + 5 × 1.0) ≈ 79,000   → 여전히 해시보다 비싸지만
실제로는 outer 11,585 × 5행 = 57,871행만 만지므로 훨씬 싸다
```

비용 모델의 문제는 두 가지다.

1. **랜덤 읽기 가격이 캐시를 모른다.** `random_page_cost` 는 디스크 기준 고정값이다.
2. **상관관계를 모른다.** 인덱스 스캔이 가져오는 5행이 같은 페이지에 있을 확률(클러스터링)을 `correlation` 으로 일부 반영하지만, 조인 루프에서는 거의 무시된다.

## 7. 이 실험의 결론

정리하면 세 문장이다.

* **확장 통계는 추정을 고친다.** 170배 → 1.02. 이건 논쟁의 여지가 없다.
* **추정이 맞아도 플랜이 좋아지지는 않는다.** 비용 모델이 틀리면 정확한 추정이 잘못된 선택을 정당화한다.
* **그래서 검증은 EXPLAIN ANALYZE BUFFERS로 해야 한다.** 추정치만 보면 "고쳤다"고 착각한다.

다음 글에서는 이 함정의 반대편을 본다. `dependencies` 는 **일어날 수 없는 조합**은 오히려 부풀린다. 정답이 0행인 쿼리에 8,032행이라는 추정이 붙는 것을 확인하고, 다변량 MCV가 왜 필요한지 본다.
