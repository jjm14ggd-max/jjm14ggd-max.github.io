---
title: "통계는 언제 낡는가 — ANALYZE 비용·표본·확장 통계 유지보수"
date: 2026-12-11
series: "통계 시리즈 10 · 카디널리티 추정"
tags: [PostgreSQL, 통계, Autovacuum, 운영, DBA]
summary: "ANALYZE는 표본을 읽어 pg_statistic을 다시 쓴다. 60만 행에서 콜드 19.1초, 웜 4.5초가 걸렸고 pg_statistic은 182kB에서 189kB로 늘었다. 확장 통계를 추가하면 ANALYZE 1회가 0.5초 더 든다. 통계가 낡는 네 가지 상황과, autovacuum_analyze 설정·수동 ANALYZE 시점·확장 통계 대상 테이블만 골라 분석하는 법을 실측 숫자와 함께 정리한다."
---

> **통계 시리즈 10 · ANALYZE 운영**
> 실측(60만 행 + 300만 행): ANALYZE **19.1s**(콜드 캐시) → **4.5s**(웜) · 확장 통계 추가 시 +0.5s · `pg_statistic` 182kB → 189kB
> 도구: PostgreSQL 16.2 · `default_statistics_target` 100/1000 비교

---

## 1. ANALYZE가 하는 일

`ANALYZE` 는 테이블 전체를 읽지 않는다. 표본을 뽑는다. 표본 크기는 이렇게 정해진다.

```
표본 행 수 = 300 × default_statistics_target
```

기본 target 100이면 30,000행, 1000이면 300,000행이다. 60만 행 테이블에서 target 1000이면 절반을 읽는 셈이다.

```sql
-- 표본 크기 확인 (PostgreSQL 16)
SHOW default_statistics_target;         -- 100
```

표본에서 뽑아내는 것:

* `null_frac` — NULL 비율
* `n_distinct` — 서로 다른 값 개수(또는 비율)
* `most_common_vals` / `most_common_freqs` — MCV
* `histogram_bounds` — 히스토그램 경계
* `correlation` — 물리 순서와 값 순서의 상관

## 2. 실측 — 얼마나 걸리나

| 단계 | 무엇을 분석했나 | 시간 | pg_statistic |
|---|---|---|---|
| S0 | 60만 + 300만, target 100 | 19.1s | 182 kB |
| S1 | 60만 + 300만, target 1000 | 4.5s | 189 kB |
| S2 | + dependencies 확장 통계 | 5.0s | 189 kB |
| S3 | + mcv, ndistinct 확장 통계 | 4.4s | 189 kB |

첫 ANALYZE가 19초, 이후가 4~5초인 것은 콜드 캐시 때문이다. 3백만 행 테이블을 처음 읽을 때 디스크에서 388MB를 가져왔다. 그래서 **ANALYZE 시간은 캐시 상태에 크게 좌우된다**는 것을 먼저 기억해야 한다.

확장 통계를 추가한 비용은 S1(4.5s) → S2(5.0s) → S3(4.4s)로, 측정 잡음 안이다. 결론적으로 **확장 통계의 ANALYZE 추가 비용은 이 규모에서 무시할 만하다**.

`pg_statistic` 은 182kB → 189kB. 7kB 늘었다. 컬럼 수백 개 테이블에서 전부 target을 올리면 수 MB가 될 수 있지만, 확장 통계 자체는 `pg_statistic_ext` 에 별도로 저장되고 이 규모에서는 작다.

## 3. 통계가 낡는 네 가지 순간

**(1) 대량 적재 직후.** `COPY` 로 100만 행을 넣으면 통계는 적재 전 것이다. autovacuum이 언젠가 분석하지만, 그 전에 쿼리가 들어오면 옛 통계로 플랜을 짠다.

```sql
-- 적재 직후 반드시
ANALYZE orders;
```

**(2) 분포가 바뀌었을 때.** 행 수가 그대로여도 특정 값이 급증할 수 있다. 예: 신규 지역 오픈으로 `region_id=21` 이 생기면 MCV에 없으므로 히스토그램으로 추정한다.

**(3) 파티션을 추가했을 때.** 부모 테이블의 통계는 자식 통계를 합쳐서 만든다. 새 파티션을 만들었다면 분석해야 한다.

**(4) 확장 통계를 만든 직후.** `CREATE STATISTICS` 는 정의만 만들 뿐이고, `ANALYZE` 를 해야 값이 채워진다.

```sql
CREATE STATISTICS orders_geo (dependencies, mcv) ON region_id, city_id FROM orders;
ANALYZE orders;   -- 이걸 빼면 pg_stats_ext 가 비어 있다
```

## 4. autovacuum에게 맡길 때

기본 설정은 이렇다.

```sql
SHOW autovacuum_analyze_scale_factor;   -- 0.1  (10% 변경되면 분석)
SHOW autovacuum_analyze_threshold;      -- 50   (최소 50행)
```

60만 행 테이블이면 6만 행이 바뀌어야 자동 분석이 돈다. 하루 1만 행씩 바뀌면 6일에 한 번이다. 그 사이 분포가 크게 변하면 통계가 낡는다.

운영에서 자주 쓰는 조정:

```sql
-- 자주 바뀌는 큰 테이블
ALTER TABLE orders SET (autovacuum_analyze_scale_factor = 0.02);

-- 한 번 만들고 거의 안 바뀌는 코드성 테이블은 손대지 않는다
```

`scale_factor` 를 낮추면 분석이 잦아지고, 그만큼 I/O가 늘어난다. **모든 테이블에 걸지 말고, 플랜이 흔들리는 테이블에만** 건다.

## 5. 확장 통계만 따로 분석하기

`ANALYZE` 는 테이블 단위다. 확장 통계만 다시 만들고 싶어도 테이블 전체를 분석해야 한다. 큰 테이블에서는 이게 부담이다.

```sql
-- 컬럼 단위로 표본을 줄여 분석 (전체 ANALYZE 는 그대로)
ALTER TABLE orders ALTER COLUMN region_id SET STATISTICS 500;
```

PostgreSQL 16에는 `ANALYZE` 의 대상 범위를 좁히는 기능이 제한적이므로, 실무에서는 이렇게 한다.

* 확장 통계를 만든 테이블만 골라 `ANALYZE` 를 돌린다
* 파티션 테이블이면 파티션 단위로 분석한다
* 새벽 배치에 넣고 소요 시간을 기록한다

```sql
-- 야간 배치 예
ANALYZE orders;
ANALYZE order_items;
```

## 6. 통계가 낡았는지 확인하는 쿼리

```sql
-- 마지막 분석 시각과 변경 행 수
SELECT relname,
       last_analyze, last_autoanalyze,
       n_mod_since_analyze,
       n_live_tup
  FROM pg_stat_user_tables
 WHERE relname IN ('orders', 'order_items')
 ORDER BY n_mod_since_analyze DESC;
```

`n_mod_since_analyze` 가 `n_live_tup` 의 10%를 넘으면 분석할 때가 됐다는 신호다.

확장 통계가 실제로 채워졌는지도 확인한다.

```sql
SELECT stxname, stxkeys, stxkind FROM pg_statistic_ext WHERE stxname = 'orders_geo';
SELECT statistics_name, attnames, dependencies FROM pg_stats_ext WHERE tablename = 'orders';
```

`pg_stats_ext` 가 비어 있으면 `ANALYZE` 를 안 한 것이다.

## 7. ANALYZE 비용을 줄이는 실무 요령

* **표본을 줄인다.** 큰 테이블에서 target을 낮추면 ANALYZE가 빨라진다. 정확도와의 트레이드오프다.
* **파티션 단위로 분석한다.** 최근 파티션만 자주 분석한다.
* **확장 통계는 필요한 묶음에만.** 컬럼 8개까지 묶을 수 있지만, 많이 묶을수록 비싸진다.
* **`maintenance_work_mem` 을 올린다.** 정렬이 필요한 통계 계산이 빨라진다.
* **피크 시간을 피한다.** ANALYZE는 테이블에 `SHARE UPDATE EXCLUSIVE` 락을 잡는다(DML은 허용, DDL은 대기).

## 8. 정리

| 질문 | 답 |
|---|---|
| ANALYZE는 얼마나 걸리나 | 60만+300만 행에서 콜드 19초, 웜 4.5초 |
| 확장 통계 비용은 | 이 규모에서 +0.5초, 무시 가능 |
| 통계 저장소는 | 182kB → 189kB (target 1000, 확장 통계 포함) |
| 언제 돌리나 | 대량 적재 직후, 확장 통계 생성 직후, 분포 변화 시 |
| 자동으로 충분한가 | 큰 테이블은 `scale_factor` 를 낮춰야 하는 경우가 많다 |

다음 글부터는 주제를 바꾼다. 같은 DB에서 **시계열 메트릭의 이상을 어떻게 정의하고 잡을 것인가** — 임계값·Z-score·MAD·EWMA·KS 검정을 같은 데이터에 걸어 비교한 실측으로 넘어간다.
