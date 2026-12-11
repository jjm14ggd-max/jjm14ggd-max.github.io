---
title: "일어날 수 없는 조합을 8,032행으로 부풀리는 통계 — 다변량 MCV가 필요한 이유"
date: 2026-12-11
series: "통계 시리즈 05 · 카디널리티 추정"
tags: [PostgreSQL, 통계, SQL 튜닝, 데이터 모델링, DBA]
summary: "dependencies는 양의 상관을 학습해 과소추정을 고치지만, 반대 방향에는 취약하다. city_id=101(지역 1 소속)을 region_id=20으로 질의한 정답 0행짜리 쿼리에 dependencies는 8,032행이라는 추정을 붙였다. 확장 통계 종류별로 무엇을 배우고 무엇을 못 배우는지, mcv와 ndistinct를 더했을 때 24행으로 돌아오는 과정을 실측한다."
---

> **통계 시리즈 05 · ndistinct / mcv**
> 실측: 모순 조건(city 101 ∈ region 1, 질의는 region 20) → 기본 **723행** · dependencies **8,032행** · +mcv **24행** (실제 0행)
> 정상 조건(q1)은 세 단계 모두 1.0~1.02 유지
> 코드·원자료: [db-stats-anomaly-lab](https://github.com/jjm14ggd-max/db-stats-anomaly-lab)

---

## 1. 종속 통계의 방향성

`dependencies` 가 배우는 것은 **양의 상관**이다. "city를 알면 region을 안다"는 사실은 선택도를 **키우는** 방향으로 작용한다. 실제로 그런 조건은 결과가 많기 때문에, 곱셈으로 줄여 놓은 추정을 늘려야 맞다.

문제는 그 반대다. **논리적으로 불가능한 조합**은 선택도가 0이어야 하는데, 종속 통계는 "이 두 컬럼은 강하게 붙어 있다"는 정보만 갖고 있으므로 0을 표현할 방법이 없다. 오히려 "붙어 있으니 꽤 나오겠지"라고 부풀린다.

실제로 그런 일이 일어났다.

```sql
-- city_id 101 은 region_id 1 소속이다. region 20 으로 질의하면 정답은 0행.
SELECT o.order_id, i.item_id
  FROM orders o JOIN order_items i ON i.order_id = o.order_id
 WHERE o.region_id = 20 AND o.city_id = 101;
```

| 통계 상태 | 추정 | 실제 | q-error |
|---|---|---|---|
| 기본 (target 100) | 723 | 0 | 723 |
| + dependencies | **8,032** | 0 | **8,032** |
| + dependencies + mcv + ndistinct | 24 | 0 | 24 |

기본 통계는 723행을 예상했다. 곱셈이 만든 값이다(600,000 × 0.0136 × 0.086). 종속 통계를 넣자 **8,032행**으로 부풀었다. 11배가 됐다.

## 2. 왜 부풀었나

`dependencies` 가 적용되면 선택도는 두 값의 **작은 쪽**으로 접힌다(종속도 1.0일 때).

```
s(a AND b) = min(s(a), s(b))      (완전 함수 종속)
```

우리 경우 `s(region=20)=1.36%`, `s(city=101)=8.6%` 이므로 작은 쪽인 1.36%가 선택도가 된다. 600,000 × 0.0136 ≈ **8,160행**. 실측 추정치는 8,032행이었다(표본 오차).

즉 **도시 조건이 통째로 무시됐다.** "도시를 알면 지역을 안다"는 사실만 배웠기 때문에, 도시가 그 지역에 없다는 것은 표현할 방법이 없다. 결과적으로 지역 20 전체(8,172행)를 예상한 셈이다.

종속도 1.0은 "값이 결정된다"는 뜻이지 "이 조합이 존재한다"는 뜻이 아니다. 그래서 정답 0행짜리 쿼리에 지역 전체만큼의 추정이 붙는다.

## 3. mcv가 그 구멍을 메운다

다변량 MCV는 컬럼 묶음의 **실제 값 조합** 목록과 빈도를 저장한다. `(region_id, city_id, district_id)` 의 조합 중 자주 나오는 것을 표로 들고 있는 셈이다.

```sql
DROP STATISTICS orders_geo_dep;
CREATE STATISTICS orders_geo_full (dependencies, mcv, ndistinct)
    ON region_id, city_id, district_id FROM orders;
ANALYZE orders;
```

이제 `(20, 101, ...)` 이라는 조합은 MCV 목록에 **없다**. 옵티마이저는 목록에 없는 조합에 대해 남은 선택도(1 - MCV 합)를 나눠 주므로 추정이 작아진다. 8,032행 → 24행.

정답 0행과는 여전히 차이가 있지만, 0을 정확히 표현하는 통계는 PostgreSQL에 없다. 중요한 것은 **플랜을 망칠 만한 크기에서 벗어났다**는 점이다. 24행이면 Nested Loop가 즉시 0행을 받고 끝난다.

| 조건 | 기본 | dependencies | +mcv |
|---|---|---|---|
| q7 모순 조건 (실제 0행) | 723 | 8,032 | **24** |
| q1 정상 3중 (실제 11,585) | 68 | 11,340 | **11,568** |
| q6 희귀 3중 (실제 5,075) | 8 | 5,200 | 5,020 |

mcv를 더해도 정상 조건의 정확도는 유지된다. 오히려 11,340 → 11,568로 실제(11,585)에 더 가까워졌다.

## 4. ndistinct는 언제 쓰나

`ndistinct` 는 **조합의 서로 다른 값 개수**를 학습한다. 주로 `GROUP BY` 의 결과 행 수 추정에 쓰인다.

```sql
-- 확장 통계가 없으면 각 컬럼의 n_distinct 를 곱해서 추정한다 (대개 과대)
SELECT region_id, city_id, count(*) FROM orders GROUP BY 1, 2;
```

`region_id` 20종 × `city_id` 200종 = 4,000조합으로 추정하지만, 실제로는 200조합만 존재한다(도시가 지역에 종속). 20배 차이다. `ndistinct` 를 넣으면 옵티마이저가 200에 가까운 값을 알게 되어 HashAggregate의 메모리 추정과 정렬 여부 판단이 정확해진다.

이 랩에서는 `GROUP BY` 쿼리를 측정 대상에 넣지 않았지만, 통계 묶음을 만들 때 `ndistinct` 는 거의 공짜로 딸려 온다. 같은 `ANALYZE` 에서 함께 계산되므로 넣지 않을 이유가 없다.

## 5. 세 종류를 한 묶음으로 쓰는 법

실무에서는 이렇게 만드는 편이 낫다.

```sql
-- 함께 쓰는 컬럼 묶음마다 하나씩
CREATE STATISTICS orders_geo_full (dependencies, mcv, ndistinct)
    ON region_id, city_id, district_id FROM orders;

-- 확인
SELECT statistics_name, attnames, n_distinct, dependencies, most_common_vals
  FROM pg_stats_ext WHERE tablename = 'orders';
```

주의할 점이 몇 가지 있다.

* **묶음은 최대 8컬럼까지**다. 컬럼이 많으면 조합 폭발로 통계가 쓸모없어진다.
* **`mcv` 는 ANALYZE 시간을 늘린다.** 조합 목록을 세느라 표본을 더 훑는다. 이 랩에서는 2.6초 → 3.5초 수준이었다.
* **컬럼 순서는 상관없다.** 옵티마이저가 묶음 단위로 쓴다.
* **자주 바뀌는 데이터는 통계가 늙는다.** `autovacuum_analyze_scale_factor` 로 재분석 주기를 함께 봐야 한다.

## 6. 어떤 컬럼을 묶어야 하나

기준은 하나다. **같은 WHERE 절에 함께 등장하는가.**

```sql
-- pg_stat_statements 로 함께 쓰이는 컬럼 찾기
SELECT query
  FROM pg_stat_statements
 WHERE query ILIKE '%region_id%' AND query ILIKE '%district_id%'
 ORDER BY calls DESC LIMIT 20;
```

로그에서 `WHERE` 절의 컬럼 조합 빈도를 세는 방법도 있다. 확장 통계는 만들 때마다 ANALYZE 비용이 들고, 데이터가 바뀌면 낡는다. **모든 조합에 만들면 안 되고, 비용이 큰 쿼리의 조합에만 만들어야 한다.**

이 랩에서는 컬럼 3개에 하나를 만들었고, ANALYZE가 2.6초 늘었다. 60만 행 기준이므로 6,000만 행이면 4~5분이 된다. 새벽 배치에 넣거나, `CREATE STATISTICS` 의 대상 테이블만 따로 `ANALYZE` 하는 편이 현실적이다.

## 7. 정리 — 통계 종류별 효능표

| 종류 | 고치는 것 | 못 고치는 것 | 이 랩의 숫자 |
|---|---|---|---|
| 통계 목표치 | 단일 컬럼의 분해능 | 컬럼 사이 | ×170 → ×168 |
| `dependencies` | 양의 상관(과소추정) | 음의 상관·불가능 조합 | ×170 → ×1.02 |
| `ndistinct` | GROUP BY 행 수 | WHERE 선택도 | (측정 대상 외) |
| `mcv` | 자주 나오는 조합·불가능 조합 | 희귀 조합 | 8,032 → 24 |

다음 글은 여기서 방향을 바꾼다. **추정이 맞아도 플랜이 틀릴 수 있다**는 사실을 조인 알고리즘의 비용 계산으로 파고든다. 4.9배 차이가 어디서 나오는지, EXPLAIN이 말해 주지 않는 것을 BUFFERS로 읽는 방법이다.
