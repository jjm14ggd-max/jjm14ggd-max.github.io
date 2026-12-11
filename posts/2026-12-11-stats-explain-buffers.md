---
title: "버퍼를 4분의 1만 쓰는 플랜이 5배 느리다 — EXPLAIN BUFFERS를 읽는 법"
date: 2026-12-11
series: "통계 시리즈 07 · 카디널리티 추정"
tags: [PostgreSQL, 실행계획, SQL 튜닝, 모니터링, DBA]
summary: "Hash Join은 버퍼 42,750장, Nested Loop는 98,333장을 만졌다. 그런데 시간은 475.5ms 대 97.7ms로 해시가 4.9배 느렸다. Buffer usage의 shared hit/read가 정확히 무엇을 세는지, 왜 장 수와 시간이 비례하지 않는지, EXPLAIN ANALYZE에서 어떤 줄을 먼저 봐야 하는지를 실측 숫자로 정리한다."
---

> **통계 시리즈 07 · EXPLAIN ANALYZE BUFFERS**
> 실측: Hash Join hit 39,920 / read 2,830 → 42,750장 · **475.5ms** / Nested Loop hit 98,333 / read 0 → **97.7ms**
> 결과 행 수는 동일(57,871) · shared_buffers 768MB · jit off

---

## 1. BUFFERS가 세는 것

`EXPLAIN (ANALYZE, BUFFERS)` 의 마지막 줄은 이렇게 나온다.

```
Buffer usage: shared hit=98333
```

* **shared hit** — shared_buffers 안에서 찾은 페이지 수
* **shared read** — shared_buffers에 없어서 OS에서 읽어 온 페이지 수
* **shared dirtied / written** — 변경된 페이지
* **temp read / written** — 임시 파일(정렬·해시 배치)이 디스크로 내려간 페이지

중요한 것은 이 숫자가 **페이지 단위**라는 점이다. 행이 아니다. 8KB 페이지 하나에 수십~수백 행이 들어간다. 그래서 "버퍼 10만 장"은 "행 10만 개"가 아니다.

## 2. 두 플랜의 버퍼를 해부하면

**Nested Loop — 98,333장**

```
 Seq Scan on orders        hit 5,712        (58MB 테이블 = 7,300여 장 중 캐시된 것)
 Index Scan on order_items hit 92,621       (11,585회 × 약 8장: 인덱스 3~4장 + 힙 4~5장)
                           ---------
                           합계 98,333      = 루트 Nested Loop 의 버퍼 수와 일치
```

**Hash Join — 42,750장**

```
 Seq Scan on order_items   hit 33,408 + read 3,630    (388MB = 48,000여 장 중 일부)
 Hash                      hit 5,712  (해시 테이블을 만든 orders 스캔)
    -> Seq Scan on orders  hit 5,712
```

여기서 두 가지가 보인다.

1. **Nested Loop는 같은 페이지를 반복해서 만진다.** 92,621장 중 상당수가 중복이다. 한 주문의 5개 항목이 이웃 페이지에 있으므로, 11,585번의 접근이 5만~9만 장의 접근으로 늘어난다.
2. **Hash Join은 각 페이지를 한 번씩만 만진다.** 300만 행을 순차로 훑으므로 페이지 재사용이 완벽하다. 그래서 장 수가 적다.

**장 수가 적다 ≠ 일이 적다.** 해시는 300만 행(388MB)을 **한 번에 다 처리**한다. NL은 필요한 1.9%(57,871행)만 처리한다. 페이지 수는 많지만 처리하는 데이터 양이 1/50이다.

## 3. 시간은 어디서 나오나

같은 8KB 페이지를 만져도 비용이 다르다.

| 작업 | 대략 비용 | 이유 |
|---|---|---|
| shared_buffers hit | ~100ns | 메모리 접근 |
| OS page cache hit | ~1µs | 커널 경유 |
| 디스크 read (SSD) | ~100µs | I/O 대기 |
| 디스크 read (스피닝) | ~8ms | seek + 회전 |

이 환경(컨테이너, 네트워크 스토리지)에서는 디스크 read가 특히 느렸다. 그래서 **read 1장이 hit 1,000장보다 비쌀 수 있다.** Hash Join이 read 2,830장을 했고, 그게 475ms 중 상당 부분을 차지했다.

반대로 Nested Loop는 read 0 — 전부 캐시에서 끝났다. 98,333장을 만졌지만 모두 메모리 접근이라 97.7ms였다.

## 4. 그래서 무엇을 봐야 하나

`EXPLAIN ANALYZE` 를 볼 때 순서를 이렇게 잡는 것이 실용적이다.

```
1) actual rows vs rows (추정)      → 추정이 맞나
2) loops                            → 반복 횟수가 예상과 같은가
3) Rows Removed by Filter           → 필터가 얼마나 버리는가
4) Buffer usage read vs hit         → 디스크를 읽었나
5) Execution Time                   → 결론
```

특히 **`loops`** 를 놓치면 안 된다. 이 랩의 기본 플랜에서 `Index Scan ... loops=11585` 는 "이 노드가 11,585번 실행됐다"는 뜻이다. 노드 하나의 `actual rows=5` 만 보면 "5행"이라고 착각하지만, 실제로는 5 × 11,585 = 57,925행이다.

```
 Index Scan using ... on order_items  (actual time=0.006..0.006 rows=5 loops=11585)
```

`actual time` 도 loops 단위다. `0.006ms × 11,585 = 69.5ms` 가 이 노드의 총 시간이다. 이 곱셈을 안 하면 "인덱스 스캔이 0.006ms로 빠르네"라는 잘못된 결론이 나온다.

## 5. 워밍업이 측정을 망친다

이 실험에서 초기에 큰 혼란이 있었다. 같은 쿼리의 실행 시간이 실행마다 2~10배씩 달라졌다.

```
1회차: 12,930ms   ← 콜드 캐시(디스크에서 388MB 읽음)
2회차:    958ms   ← OS page cache 에 올라옴
3회차:    120ms   ← shared_buffers 에 올라옴
```

세 번째부터가 실제 운영에서 대부분의 시간에 해당한다(운영 DB는 워밍되어 있다). 그래서 측정 프로토콜을 이렇게 고정했다.

* 단계마다 **워밍업 1회는 버린다**
* 그 뒤 **5회 중앙값**을 쓴다
* 캐시 상태를 바꾸지 않기 위해 단계 사이에 다른 작업을 하지 않는다

이 프로토콜 없이 잰 숫자는 재현되지 않는다. README에 적어 둔 이유다.

## 6. BUFFERS로 알 수 없는 것

BUFFERS는 강력하지만 만능이 아니다.

* **CPU 시간**은 안 나온다. 해시 함수 계산, 정렬 비교, 표현식 평가는 버퍼에 안 잡힌다.
* **OS page cache** 는 `hit` 도 `read` 도 아니다. `read` 는 shared_buffers에 없어서 **OS에서 가져온** 것이고, 그게 디스크였는지는 모른다.
* **병렬 워커**의 버퍼는 합산되지만 워커별 분해는 `EXPLAIN (ANALYZE, BUFFERS, VERBOSE)` 로도 제한적이다.
* **I/O 대기 시간**은 노드별로 나오지 않는다. `pg_stat_statements` 의 `shared_blks_read`, `temp_blks_written` 과 함께 봐야 한다.

그래서 실무에서는 두 층을 같이 본다.

```sql
-- 실행 계획 수준
EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) <쿼리>;

-- 누적 수준
SELECT query, calls, mean_exec_time,
       shared_blks_hit, shared_blks_read,
       temp_blks_written, wal_bytes
  FROM pg_stat_statements
 ORDER BY total_exec_time DESC LIMIT 20;
```

## 7. 이 글의 결론

* **버퍼 수는 "몇 장을 만졌는가"이고, 시간은 "그 장을 만지는 데 얼마가 들었는가"다.** 둘은 비례하지 않는다.
* 캐시에 있는 페이지를 10만 번 만지는 것보다 디스크에서 3,000장을 읽는 것이 더 비쌀 수 있다.
* 그래서 플랜 비교는 **hit/read를 나눠서** 보고, 가능하면 **강제 플랜 비교**로 두 알고리즘의 실제 비용을 재야 한다.
* `loops` 를 곱하지 않으면 노드별 시간을 오해한다.

다음 글은 이 이야기의 마지막 조각이다. 비용 모델의 상수(`random_page_cost`, `effective_cache_size`)를 실제 I/O 특성에 맞추면 플랜이 어떻게 돌아오는지, 그리고 그 조정을 **어떤 조건에서만** 해야 하는지 실측으로 정리한다.
