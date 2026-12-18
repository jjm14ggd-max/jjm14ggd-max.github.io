---
title: "느린 쿼리 Top N, pg_stat_statements로 5분 안에 뽑는 법"
date: 2026-12-18
series: "실무 튜닝 체크리스트"
tags: [PostgreSQL, SQL 튜닝, 실행계획, DBA, 장애대응]
summary: "느린 쿼리를 찾을 때 애플리케이션 로그부터 뒤지면 늦습니다. pg_stat_statements의 total_exec_time, mean_exec_time, calls 세 숫자로 '전체 시간을 먹는 쿼리'와 '한 번이 느린 쿼리'를 가르고, Top N을 뽑는 SQL과 그다음 EXPLAIN으로 넘어가는 순서를 정리했습니다. 예시 수치는 가상 데이터입니다."
---

> 범위: PostgreSQL 13~16 기준, 전부 SELECT(읽기 전용)입니다. 예시 표의 수치는 가상 데이터이며 실제 운영 수치가 아닙니다.

## 0. 왜 로그가 아니라 pg_stat_statements인가

느린 쿼리 신고가 오면 보통 애플리케이션 로그에서 오래 걸린 요청을 찾습니다. 그런데 로그는 "그 순간 느렸던 것"만 보여줍니다. 하루 종일 30ms씩 100만 번 실행돼서 DB 시간의 절반을 먹는 쿼리는 로그에 안 남습니다.

pg_stat_statements는 정규화된 쿼리 단위로 실행 횟수와 누적 시간을 쌓아 둡니다. 그래서 질문을 두 개로 나눌 수 있습니다.

- **전체 시간을 먹는 쿼리**: total_exec_time이 큰 것. 고치면 DB 전체가 가벼워집니다.
- **한 번이 느린 쿼리**: mean_exec_time이 큰 것. 사용자 체감 지연의 원인일 수 있습니다.

## 1. 준비 확인

```sql
-- 확장이 설치돼 있는지, 통계를 언제부터 쌓았는지
SELECT extname, extversion FROM pg_extension WHERE extname = 'pg_stat_statements';
SELECT stats_reset FROM pg_stat_statements_info;
```

stats_reset이 오래전이면 누적값이 지금 상태와 다를 수 있습니다. 리셋 직후라면 표본이 부족하니, 최소 몇 시간은 쌓인 뒤에 보세요. 운영 중에 함부로 리셋하면 비교 기준이 사라지니, 리셋은 점검 시간에 기록을 남기고 하는 쪽이 안전합니다.

## 2. Top N 뽑기 — 전체 시간 기준

```sql
SELECT
  calls,
  round(total_exec_time::numeric, 1)        AS total_ms,
  round(mean_exec_time::numeric, 2)         AS mean_ms,
  rows,
  shared_blks_hit + shared_blks_read        AS blks,
  left(regexp_replace(query, '\s+', ' ', 'g'), 120) AS query_head
FROM pg_stat_statements
WHERE query NOT LIKE '%pg_stat_statements%'
ORDER BY total_exec_time DESC
LIMIT 10;
```

가상 데이터로 본 예시입니다.

| calls | total_ms | mean_ms | 해석 |
|---:|---:|---:|---|
| 1,240,000 | 38,400,000 | 31.0 | 한 번은 빠르지만 횟수가 압도적. 인덱스·캐싱·호출 횟수부터 |
| 86,000 | 21,500,000 | 250.0 | 횟수와 평균 둘 다 큼. 실행계획 확인 1순위 |
| 120 | 9,600,000 | 80,000 | 한 번이 80초. 배치·리포트성인지 먼저 확인 |

## 3. 평균 시간 기준도 같이 본다

```sql
SELECT calls,
       round(mean_exec_time::numeric, 2) AS mean_ms,
       round(stddev_exec_time::numeric, 2) AS stddev_ms,
       left(regexp_replace(query, '\s+', ' ', 'g'), 120) AS query_head
FROM pg_stat_statements
WHERE calls >= 10
ORDER BY mean_exec_time DESC
LIMIT 10;
```

stddev가 mean보다 훨씬 크면 평소엔 빠른데 가끔 튀는 쿼리입니다. 그 경우 평균만 보고 인덱스를 만들면 헛수고가 되기 쉽고, 락 대기나 통계 문제처럼 간헐 요인을 먼저 봐야 합니다.

## 4. Top N 다음 순서

1. **정규화된 쿼리를 실제 파라미터로 되돌립니다.** $1 자리에 실제 값을 넣어 EXPLAIN (ANALYZE, BUFFERS)로 봅니다. 운영 DB에서는 ANALYZE가 실제로 실행되니, 쓰기 쿼리는 트랜잭션 안에서 롤백하거나 복제본에서 확인하세요.
2. **추정 행 수와 실제 행 수의 배수**를 봅니다. 배수가 크면 인덱스보다 통계(ANALYZE, 확장 통계)가 먼저입니다.
3. **calls가 비정상적으로 많으면** 쿼리 자체보다 호출 구조(N+1, 폴링 주기)를 의심합니다.
4. 고친 뒤에는 같은 Top N 쿼리로 total_exec_time 비중이 줄었는지 확인합니다. 리셋 없이 구간 비교를 하려면 수정 전후 값을 기록해 두세요.

## 5. 주의

- pg_stat_statements의 query는 정규화된 형태라 리터럴이 사라집니다. 어떤 파라미터 조합에서 느린지는 로그와 함께 봐야 합니다.
- shared_blks_read가 크다고 바로 디스크 문제로 단정하지 마세요. 캐시 적중률과 함께 봐야 합니다.
- 이 글의 SQL은 읽기 전용이지만, 통계 뷰 조회 자체도 아주 가볍지는 않습니다. 장애 중에는 Top 10 정도로 제한하세요.

---

이 글은 미니데이터가 만든 자료를 소개하는 채널의 무료 글입니다. PostgreSQL·MySQL 장애·점검 상황에서 바로 실행해 보는 SELECT 진단 쿼리 170개를 상황별로 모은 자료를 판매하고 있습니다: https://kmong.com/gig/907649
