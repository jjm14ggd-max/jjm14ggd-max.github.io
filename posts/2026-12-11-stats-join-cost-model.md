---
title: "Nested Loop가 답인데 Hash Join을 고른다 — 조인 비용을 손으로 계산해 보면"
date: 2026-12-11
series: "통계 시리즈 06 · 카디널리티 추정"
tags: [PostgreSQL, 실행계획, SQL 튜닝, DBA, 통계]
summary: "같은 결과 57,871행을 내는 두 플랜이 4.9배 차이 난다. Nested Loop 97.7ms, Hash Join 475.5ms. 버퍼는 해시가 4분의 1인데 시간은 5배다. PostgreSQL이 조인 비용을 계산하는 식을 손으로 풀어 보고, seq_page_cost·random_page_cost·correlation이 어디서 어긋나는지, 어떤 조건에서 어느 쪽이 유리한지 실측으로 정리한다."
---

> **통계 시리즈 06 · 조인 알고리즘 비용**
> 실측(같은 통계·같은 캐시): Nested Loop **97.7ms**(hit 98,333 / read 0) · Hash Join **475.5ms**(hit 39,920 / read 2,830)
> 결과 행 수는 둘 다 57,871행 · shared_buffers 768MB · order_items 388MB 중 1.9%만 만진다
> 코드: [scripts/run_cardinality_experiment.py](https://github.com/jjm14ggd-max/db-stats-anomaly-lab/blob/main/scripts/run_cardinality_experiment.py)

---

## 1. 두 플랜의 실제 모습

같은 쿼리, 같은 데이터, 같은 통계. `enable_nestloop` / `enable_hashjoin` 만 바꿔 강제했다.

```
-- Nested Loop 강제
 Nested Loop  (actual time=0.045..96.882 rows=57871 loops=1)
   ->  Seq Scan on orders  (actual rows=11585 loops=1)
         Filter: (region_id=2 AND city_id=201 AND district_id=2011)
         Rows Removed by Filter: 588415
   ->  Index Scan using order_items_order_id_idx on order_items
         (actual rows=5 loops=11585)
 Buffer usage: shared hit=98333

-- Hash Join 강제
 Hash Join  (actual time=26.104..571.882 rows=57871 loops=1)
   ->  Seq Scan on orders  (actual rows=11585 loops=1)
   ->  Hash  (actual rows=3000000 loops=1)
         ->  Seq Scan on order_items  (actual rows=3000000 loops=1)
 Buffer usage: shared hit=39920 read=2830
```

한눈에 보이는 차이는 **안쪽에서 만진 행 수**다.

| | orders | order_items | 합계 행 |
|---|---|---|---|
| Nested Loop | 11,585 | 5 × 11,585 = **57,925** | 69,510 |
| Hash Join | 11,585 | **3,000,000** | 3,011,585 |

해시 조인은 필요 없는 294만 행을 읽는다. 그래도 버퍼 수는 적다(순차 읽기라 페이지 재사용이 좋다). **행 수와 페이지 수와 시간은 서로 다른 지표**다.

## 2. PostgreSQL의 조인 비용식

매뉴얼과 소스에 있는 식을 요약하면 이렇다.

**Nested Loop**

```
cost = outer_cost
     + outer_rows × (inner_start_cost + inner_rows_per_loop × inner_cost_per_row)
     + cpu_tuple_cost × outer_rows × inner_rows_per_loop
```

**Hash Join**

```
cost = outer_cost + inner_cost
     + cpu_operator_cost × inner_rows            (해시 테이블 만들기)
     + cpu_operator_cost × outer_rows × buckets    (탐색)
```

여기에 페이지 비용이 붙는다.

```
seq_page_cost    = 1.0   (순차 페이지)
random_page_cost = 4.0   (랜덤 페이지)
cpu_tuple_cost   = 0.01
```

우리 숫자를 넣어 보자.

```
-- Nested Loop (통계가 맞을 때: outer 11,340)
inner_start_cost ≈ 2.0 (인덱스 첫 탐색)
inner_cost_per_row ≈ 5 × 4.0 = 20 (행 5개를 랜덤 페이지에서)
cost ≈ 16,212 + 11,340 × (2.0 + 20) ≈ 265,000

-- Hash Join
cost ≈ 16,212 + 36,000 + (0.0025 × 3,000,000) + (0.0025 × 11,340 × 버킷)
     ≈ 55,000
```

해시가 5배 싸다. **옵티마이저는 틀리지 않았다. 주어진 상수 아래에서는 해시가 맞다.**

## 3. 상수가 틀렸다는 증거

문제는 `random_page_cost = 4.0` 이다. 이 값은 "랜덤 페이지 1장 = 순차 4장"이라는 뜻이고, 1990년대 디스크(seek time 8ms, 순차 전송 2MB/s)에서 나온 비율이다.

이 실험에서 실제로 일어난 일은 이랬다.

* order_items 388MB 중 `shared_buffers` 768MB에 대부분이 들어갔다.
* 인덱스 스캔은 **buffer read 0, hit 98,333** — 디스크를 한 번도 안 읽었다.
* 즉 랜덤 페이지 읽기의 실제 비용은 4가 아니라 **1에 가깝다**(메모리 접근).

`random_page_cost` 를 1.1로 낮추면 계산이 이렇게 바뀐다.

```
inner_cost_per_row ≈ 5 × 1.1 = 5.5
NL cost ≈ 16,212 + 11,340 × (2.0 + 5.5) ≈ 101,000   → Hash(55,000) 보다 여전히 비싸지만
```

여전히 해시가 싸다고 나온다. 그런데 실제로는 Nested Loop가 4.9배 빨랐다. 왜 계산이 안 맞나.

## 4. 비용식이 놓치는 세 가지

**(1) 인덱스 스캔의 실제 페이지 수.** 비용식은 `inner_rows_per_loop × random_page_cost` 로 계산한다. 행 5개면 페이지 5장을 읽는다고 본다. 실제로는 5행이 같은 페이지에 있을 수 있고(클러스터링), 인덱스 페이지까지 합쳐도 8~9장 수준이다. 비용식은 이 상관을 거의 반영하지 않는다.

**(2) 해시 테이블의 진짜 비용.** 300만 행 해시는 메모리만 쓰지 않는다. 해시 함수 계산, 버킷 할당, 그리고 `work_mem` 을 넘으면 배치(batch)로 디스크에 내려간다. 이 랩은 `work_mem=16MB` 인데 300만 행 해시는 그보다 크다 — 실제로는 여러 배치로 나뉘어 디스크를 왕복했을 것이다. `EXPLAIN` 은 `Batches` 를 보여 주지만 비용식은 이를 과소평가한다.

**(3) 캐시 지역성.** Nested Loop는 11,585번의 작은 접근이지만, 그 접근이 **같은 페이지를 반복해서 만진다**(한 주문의 5개 항목이 이웃 페이지에 있을 확률). 해시는 3MB를 한 번에 훑는다. 캐시 계층(shared_buffers → OS page cache → 디스크)에서 이 차이는 크다.

## 5. 그럼 언제 해시가 이기나

같은 데이터에서 조건을 바꿔 보면 경계가 보인다.

| 상황 | 유리한 쪽 | 이유 |
|---|---|---|
| 선택도 낮음 (1.9%, 11,585행) | **Nested Loop** | 필요한 행만 만진다 |
| 선택도 높음 (30% 이상) | Hash Join | outer가 커지면 루프 비용이 선형 증가 |
| 조인 키에 인덱스 없음 | Hash Join | Nested Loop는 매번 풀스캔 |
| inner가 작음 (수천 행) | Hash Join | 해시가 메모리에 들어간다 |
| inner가 크고 선택도 낮음 | Nested Loop | 필요한 부분만 찌른다 |

숫자로 감을 잡으려면 이렇게 계산하면 된다.

```
NL 예상 비용 ≈ outer_rows × inner_rows_per_loop × random_page_cost
Hash 예상 비용 ≈ inner_total_rows

NL이 유리한 조건: outer_rows × inner_rows_per_loop < inner_total_rows / random_page_cost
```

우리 경우: 11,585 × 5 = 57,925 < 3,000,000 / 4 = 750,000. **20배 여유로 NL이 유리하다.**

## 6. 추정이 틀리면 이 판단이 어떻게 망가지나

기본 통계에서 outer 추정은 68행이었다. 이 값으로 계산하면 이렇게 된다.

```
NL 예상 ≈ 68 × 5 = 340행
```

실제는 57,871행이다. **170배 과소평가**. 그런데 여기서 아이러니가 있다. 이 경우 옵티마이저는 **우연히 맞는 답**(Nested Loop)을 골랐다. 추정이 틀렸는데 결과는 좋았다.

희귀 조건(q6)은 더 나쁘다. 확장 통계로 추정이 5,200행(실제 5,075행)으로 정확해지자 Hash Join을 골랐는데, 실제로는 Nested Loop가 6.6배 빨랐다(457ms vs 69ms). **추정은 맞았고 플랜이 틀렸다.**

| 쿼리 | 추정 | 실제 | 고른 플랜 | 실제로 유리한 플랜 | 결과 |
|---|---|---|---|---|---|
| q1 3중 | 68 | 11,585 | NL | NL | 운 좋게 맞음 |
| q6 희귀 | 8 | 5,075 | NL(기본) | NL | 맞음 |
| q6 +dependencies | 5,200 | 5,075 | Hash | NL | **7배 느림** |
| q1 +dependencies | 11,340 | 11,585 | Hash | NL | **4.2배 느림** |

여기서 배울 것은 "추정을 고치면 좋아진다"가 아니다. **추정과 플랜 선택을 분리해서 봐야 한다**는 것이다.

## 7. 실무에서 이걸 어떻게 쓰나

플랜이 이상할 때 순서대로 확인한다.

```sql
-- 1) 추정이 맞는가
EXPLAIN (ANALYZE, BUFFERS) <쿼리>;

-- 2) 두 플랜의 실제 비용을 재 본다 (세션에서만!)
SET enable_hashjoin = off;  EXPLAIN (ANALYZE) <쿼리>;
SET enable_hashjoin = on;   SET enable_nestloop = off;  EXPLAIN (ANALYZE) <쿼리>;
RESET ALL;

-- 3) 상수를 조정해 본다 (세션에서만)
SET random_page_cost = 1.1;
EXPLAIN <쿼리>;
RESET random_page_cost;
```

`enable_*` 는 **진단용**이지 운영 설정이 아니다. 전역으로 끄면 다른 쿼리가 망가진다. 세션에서 재 보고 원복하는 것이 원칙이다.

다음 글에서는 `EXPLAIN` 의 BUFFERS가 실제로 무엇을 세는지, 왜 "버퍼를 적게 쓰는 플랜이 더 느린" 일이 생기는지 파고든다. 이 랩의 가장 실용적인 발견이 거기 있다.
