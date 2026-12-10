---
title: "실험대를 만드는 24초 — Zipf 편향과 계층 종속을 가진 60만 행을 설계하기"
date: 2026-12-11
series: "통계 시리즈 02 · 카디널리티 추정"
tags: [PostgreSQL, 데이터 모델링, 통계, 파이썬, 실습·강의]
summary: "옵티마이저 오차를 재려면 '보기엔 단순한데 실제로는 종속인' 데이터가 필요하다. 20개 지역에 Zipf α=1.0, 지역당 10개 도시에 α=0.9, 도시당 5개 구에 α=0.8을 주고 계층 함수 종속을 강제해 60만 주문·300만 항목을 24초에 만들었다. order_id를 일부러 섞어 물리 순서를 깨뜨린 이유, 512MB 파일 제한에 맞춘 크기 조정, 재현 가능한 시드까지 정리한다."
---

> **통계 시리즈 02 · 합성 데이터 설계**
> 결과: orders **600,000행 58MB** · order_items **3,000,000행 388MB** · 생성 **24.0초** · DB 전체 419MB
> 도구: Python 3.12 · psycopg 3.3 (COPY) · `generate_series` · 시드 20261211
> 코드: [scripts/gen_cardinality_data.py](https://github.com/jjm14ggd-max/db-stats-anomaly-lab/blob/main/scripts/gen_cardinality_data.py)

---

## 1. 무엇을 재현하려는 데이터인가

앞 글에서 본 170배 오차는 **함수 종속**에서 나왔다. 그런 데이터를 만들려면 세 가지 조건이 필요하다.

1. **각 컬럼의 주변 분포는 단순해야 한다.** 그래야 "옵티마이저가 컬럼을 모른다"는 변명이 사라진다. 단일 컬럼 통계는 정확한데 조합에서만 틀려야 한다.
2. **컬럼 사이는 완전히 종속이어야 한다.** `city_id` 는 반드시 한 `region_id` 에 속한다.
3. **편향이 있어야 한다.** 균등 분포면 선택도가 값마다 같아서 MCV/히스토그램의 차이가 드러나지 않는다.

여기에 실무 조건을 하나 더 붙였다. **조인 키의 물리 순서를 깨뜨린다.** 실제 운영에서 아이템 테이블의 행 순서가 주문 순서와 같다는 보장은 없다. 이 랜덤성이 Nested Loop의 랜덤 I/O 비용을 드러낸다.

## 2. Zipf 분포를 고르는 법

Zipf 분포는 순위 r의 확률을 `1/r^α` 로 준다.

```python
def zipf_weights(n: int, alpha: float) -> list[float]:
    raw = [1.0 / (rank ** alpha) for rank in range(1, n + 1)]
    total = sum(raw)
    return [r / total for r in raw]
```

α를 키우면 상위 값에 더 몰린다. 세 층에 다른 α를 줬다.

| 층 | 개수 | α | 1위 점유율 | 의도 |
|---|---|---|---|---|
| region | 20 | 1.0 | 27.8% | 단일 컬럼 MCV가 정확히 잡을 만큼 강한 편향 |
| city (지역 내) | 10 | 0.9 | 약 32% | 지역 안에서도 편향 |
| district (도시 내) | 5 | 0.8 | 약 35% | 도시 안에서도 편향 |

실제로 나온 지역 분포는 이렇다.

```
1위 167,013 (27.8%)   2위 83,638 (13.9%)   3위 55,797 (9.3%)
...
20위 8,172 (1.36%)
```

1위와 20위가 20배 차이다. `WHERE region_id = 1` 은 전체의 27.8%, `= 20` 은 1.36%다. 같은 컬럼인데 조건 값에 따라 20배 차이가 나고, 이 차이가 뒤에서 **과소추정(x634)** 을 만든다.

## 3. 계층을 강제하는 방법

도시 ID는 지역 ID를 포함하게 만들었다(`city_id = region_id * 100 + 순번`). 구 ID도 마찬가지(`district_id = city_id * 10 + 순번`). 이렇게 하면 ID만 봐도 소속을 알 수 있고, 생성 코드도 단순해진다.

```python
r = pick(rng, region_w)                      # 지역 추출
c = pick(rng, city_w[r])                     # 그 지역 안에서 도시 추출
city_id = r * 100 + c
d = pick(rng, dist_w_by_city[city_id])       # 그 도시 안에서 구 추출
district_id = city_id * 10 + d
```

중요한 디테일 하나. **구 편향은 도시마다 다르게** 줬다.

```python
dist_w_by_city[city_id] = cum(zipf_weights(5, rng.uniform(0.5, 1.2)))
```

모든 도시에 같은 Zipf를 쓰면 "구 = 도시 내 순번"이라는 단순 규칙이 통계에 그대로 드러난다. 도시마다 α를 흔들면 같은 규칙이 있어도 값 분포가 달라져서, MCV가 우연히 맞는 일을 줄인다.

## 4. 300만 행은 파이썬 루프로 만들지 않는다

주문 60만 행은 파이썬 루프로 만들었다. 행마다 세 번의 추출과 상태 결정이 필요해서 SQL로 옮기면 오히려 복잡해진다. COPY로 밀어 넣으면 60만 행이 10초 안쪽이다.

반면 항목 300만 행은 DB 안에서 만들었다. 파이썬 루프로 300만 번 도는 것보다 `generate_series` 가 훨씬 빠르다.

```sql
INSERT INTO order_items (item_id, order_id, sku_id, qty, unit_price, payload)
SELECT i,
       1 + floor(random() * 600000)::bigint,             -- order_id 를 섞는다
       1 + floor(random() * 5000)::int,
       (ARRAY[1,1,1,2,3])[1 + floor(random() * 5)::int],
       round(exp(9.0 + 0.7 * (random() + random() + random() - 1.5))::numeric, 2),
       repeat('x', 40)
  FROM generate_series(1, 3000000) AS g(i);
```

`random()` 세 개를 더해 빼는 것은 정규분포 근사(중심극한정리)다. `random()` 하나만 쓰면 가격이 균등분포가 되어 실제와 너무 다르다.

## 5. order_id를 섞는 이유

`order_id` 를 순서대로 넣으면 물리적으로 주문 순서와 같은 페이지에 모인다. 그러면 인덱스 스캔이 순차 I/O가 되어 Nested Loop가 공짜에 가까워진다. 그 상태에서 "Nested Loop가 느리다"고 결론 내리면 틀린 결론이다.

섞으면 같은 조인이 **랜덤 I/O**가 된다. 실측에서 이 차이는 컸다.

| 조인 방식 | buffer hit | buffer read | 실행 시간 |
|---|---|---|---|
| Nested Loop (랜덤 인덱스) | 98,333 | 0 | 97.7ms |
| Hash Join (순차 스캔) | 39,920 | 2,830 | 475.5ms |

랜덤이어도 Nested Loop가 더 빨랐다는 사실은 뒤에서 다시 다룬다. 여기서 중요한 것은 **물리 순서가 실험 결과를 바꾼다**는 점이다. 재현성을 위해 이 조건을 코드에 박아 두고 README에 적었다.

## 6. 파일 크기 512MB 제한에 맞추기

이 환경은 프로세스당 파일 크기 제한이 512MB였다(`ulimit -f`). PostgreSQL은 테이블을 1GB 세그먼트로 나누는데, 그 전에 파일이 512MB에서 멈춘다.

```
ERROR: could not extend file "base/16384/16411": File too large
HINT:  Check free disk space.
```

디스크는 249GB 남아 있었으므로 용량 문제가 아니라 파일 단위 제한이다. 두 가지로 대응했다.

* `payload` 를 80자에서 40자로 줄여 행 폭을 낮췃다.
* 주문당 항목 수를 7에서 5로 낮춰 300만 행으로 맞췄다.

결과적으로 order_items 388MB, orders 58MB, 인덱스 34MB — 모두 제한 안에 들어왔다. 데이터가 작아진 만큼 `shared_buffers` 768MB에 대부분이 캐시되어 측정이 안정됐다는 부수 효과도 있었다.

## 7. 재현

```bash
export PGBIN=/usr/lib/postgresql/16/bin
export PGDATA=/tmp/db-stats-lab/data PGHOST=/tmp/db-stats-lab PGPORT=15440
export PGUSER=postgres PGDATABASE=stats_lab
. scripts/pg.sh && start_pg
createdb stats_lab 2>/dev/null || true

python3 scripts/gen_cardinality_data.py --orders 600000 --items-per-order 5
# 생성 완료: {'orders': 600000, 'order_items': 3000000,
#             'orders_size': '58 MB', 'items_size': '354 MB',
#             'seconds': 24.0, 'seed': 20261211}
```

시드가 고정돼 있어 같은 명령은 같은 데이터를 만든다. 다만 항목 테이블은 `setseed()` 로 별도 고정했다. 두 난수원이 섞이면 재현이 깨지기 때문이다.

```sql
SELECT setseed(0.20261211);
```

## 8. 이 데이터로 무엇을 할 수 있나

만들어 놓고 나면 실험은 세 갈래로 갈린다.

* **통계 실험** — 확장 통계를 켜고 끄며 q-error가 어떻게 변하는지 (03~05편)
* **플랜 실험** — 같은 데이터에서 조인 알고리즘만 바꿔 시간·버퍼 비교 (06~08편)
* **자동화** — EXPLAIN JSON을 파싱해 지표로 만드는 도구 (09편)

한 가지 아쉬운 점은, 이 데이터가 **완전 종속**이라는 것이다. 실제 운영 데이터는 부분 상관이다. 고객의 지역과 결제수단처럼 약하게 상관된 컬럼은 함수 종속 통계로는 잡히지 않는다. 그 경계는 05편에서 다변량 MCV를 볼 때 다시 이야기한다.
