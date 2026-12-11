---
title: "버퍼 풀은 비었고 조회는 8초였다 — InnoDB wait_free 폭증과 Redo Log 사이징을 8.0.43에서 재현"
date: 2026-12-11
series: "연구노트 26 · MySQL InnoDB 메모리·리두 실측"
tags: [MySQL, InnoDB, buffer pool, redo log, DBA]
summary: "버퍼 풀 128MiB에 405MiB 테이블, 리두 8MiB. 같은 MySQL 8.0.43에서 설정만 바꿔 재현했다. 풀이 차면 pages_free가 0에 붙고 wait_free가 오르며 전체 스캔이 5.80초에서 0.23초(24배), 랜덤 룩업 p95가 1.04ms에서 0.09ms로 갈렸다. 리두를 8MiB로 줄이면 checkpoint age가 용량의 73.7%에 붙어 적재 처리량이 34,248에서 10,156 rows/s로 떨어지고 MY-014084 경고가 찍힌다. read-ahead를 빼고 계산한 히트율 96%가 실제로는 73%였던 함정, chunk_size 배수 반올림(192MiB→256MiB), INNODB_METRICS가 기본 disabled라 0으로 보이는 함정까지 실측값과 쿼리로 정리했다."
cards: [assets/2026-12-11-innodb-redo-sizing/01.png, assets/2026-12-11-innodb-redo-sizing/02.png, assets/2026-12-11-innodb-redo-sizing/03.png, assets/2026-12-11-innodb-redo-sizing/04.png, assets/2026-12-11-innodb-redo-sizing/05.png]
source: "2026-12-11_innodb-buffer-pool-redo-사이징.md"
---

> **연구노트 · MySQL 8.0 InnoDB 메모리와 리두**
> 환경: MySQL **8.0.43** Community (minimal tarball), vCPU 4 · RAM 4GB 컨테이너, 단일 인스턴스
> `innodb_page_size=16384`, `innodb_buffer_pool_size=128MiB` (instances 1, chunk 128MiB), `innodb_redo_log_capacity` 설정 100,197,376 → **실효 99,614,720 (95.0MiB)**, `innodb_flush_method=fsync`, `innodb_flush_log_at_trx_commit=1`, `log_bin=ON`(ROW), doublewrite ON
> 실측: 테이블 `big_data` 1,400,000행(데이터 380.8MiB + 인덱스 24.5MiB), `wlog` 246,897행(49.6MiB). 모든 수치는 이 랩에서 `performance_schema`·`SHOW GLOBAL STATUS`·`INNODB_METRICS`를 세어 나온 값이다.
> 결론부터: 버퍼 풀이 워킹셋보다 작으면 **빈 페이지가 0이 되고 `Innodb_buffer_pool_wait_free`가 오르며 조회 p95가 10배 이상 벌어진다**(실측 8.00s vs 0.375s). 리두가 작으면 **체크포인트 age가 용량의 73.7%에 붙어** 배치 처리량이 3.4분의 1로 떨어진다(34,248 → 10,156 rows/s). 두 값은 같은 디스크를 쓰기 때문에 한쪽이 막히면 다른 쪽 지연으로 번진다.

---

## 0. 이 글의 실측 범위

| 구분 | 이 글에서 |
|---|---|
| 8.0.43의 버퍼 풀 카운터·리두 동작·리사이즈 | **직접 측정.** 405MiB 테이블 / 128MiB·512MiB 풀 / 8MiB·512MiB 리두 |
| 조회·적재 지연(초, ms) | **직접 측정.** 단, 디스크 fsync 지연이 큰 컨테이너라 절대값은 환경 의존 |
| `wait_free` 카운터의 절대 크기 | **반복 실행에서 240 ~ 11,796으로 크게 달라졌다.** 절대값보다 "0인가 아닌가"와 동반 신호로 읽어야 한다 (5절) |
| 크래시 복구 시간, 리두 용량과 복구 시간의 관계 | **문서 기준**으로만 서술. 이 랩에서 크래시를 만들지 않았다 |
| 5.7 이하의 리두 파일 관리(`ib_logfile0/1`) | **문서 기준**. 8.0.30 이후 구조만 실측했다 |
| 운영 규모(수백 GB 풀, TB 테이블) | 측정하지 않았다. 비율과 방향만 가져간다 |

측정값을 지어내면 면접 첫 질문에서 무너진다. "내가 잰 것"과 "문서에 있는 것"을 끝까지 구분해서 쓴다.

---

## 1. 사건 — 배치가 끝난 뒤 조회가 8초

저녁 배치가 재고·정산 테이블을 훑고 지나간 직후, 대시보드 조회가 8초씩 걸렸다. 배치 자체도 평소의 3분의 1 속도였다. 세 가지 신호가 같이 왔다.

1. `Innodb_buffer_pool_pages_free`가 **0**에서 움직이지 않았다 (풀 8,192페이지 중 빈 페이지 없음)
2. `Innodb_buffer_pool_wait_free`가 배치 시간에만 **수백~수천씩** 증가했다
3. 에러 로그에 처음 보는 경고가 찍혔다

```
[Warning] [MY-014084] [InnoDB] Threads are unable to reserve space in redo log
which can't be reclaimed due to the 'log_checkpointer' consumer still lagging
behind at LSN = 1011760761. Consider increasing innodb_redo_log_capacity.
```

세 신호는 **서로 다른 두 병목**의 증상이다.

- 1·2번은 **버퍼 풀** 문제다. 워킹셋이 풀보다 크면 페이지 미스마다 누군가를 내보내야 하고, 내보낼 페이지가 더러우면 flush가 끝날 때까지 기다린다.
- 3번은 **리두 로그** 문제다. 리두가 작으면 체크포인트가 계속 밀려 더 이상 리두 공간을 예약할 수 없고, InnoDB는 "리두를 늘려라"고 로그에 남긴다.

둘은 같은 디스크를 쓴다. 리두가 작아 체크포인트가 강제되면 그 체크포인트가 버퍼 풀의 더러운 페이지를 밀어내고, 그 flush가 느리면 조회가 빈 페이지를 기다린다. 그래서 **한쪽만 튜닝하면 다른 쪽에서 다시 막힌다.**

이 글은 두 병목을 같은 랩에서 각각 재현하고, 어느 카운터를 어떤 순서로 읽어야 하는지 정리한다.

---

## 2. 버퍼 풀 내부 동작 — 페이지 하나를 얻는 경로

### 2.1 풀은 "페이지 16KB짜리 상자 8,192개"다

`innodb_buffer_pool_size=128MiB`, `innodb_page_size=16384`이면 페이지 수는 정확히 8,192개다.

```sql
SELECT @@innodb_buffer_pool_size/1048576 AS pool_mib,
       @@innodb_page_size,
       @@innodb_buffer_pool_size/@@innodb_page_size AS pages;
```

| pool_mib | page_size | pages |
|---|---|---|
| 128.0000 | 16384 | 8192 |

이 8,192개의 상자는 네 곳에 나뉘어 산다.

| 목록 | 무엇이 들어 있나 | 관련 카운터 |
|---|---|---|
| **free list** | 아직 아무 데이터도 없는 빈 상자 | `Innodb_buffer_pool_pages_free` |
| **LRU list (young)** | 자주 쓰는 페이지 | `Innodb_buffer_pool_pages_data`에 포함 |
| **LRU list (old)** | 최근에 처음 읽힌 페이지, 내보낼 후보 | `innodb_old_blocks_pct` 기본 **37%** |
| **flush list** | 수정됐지만 아직 디스크에 안 써진 페이지 | `Innodb_buffer_pool_pages_dirty` |

### 2.2 페이지 미스가 나면 무슨 일이 일어나는가

InnoDB가 페이지를 필요로 하는데 풀에 없으면, 다음 순서로 빈 상자를 찾는다.

| 순서 | 하는 일 | 기다리는가 |
|---|---|---|
| 1 | **free list에서 꺼낸다** — 가장 싸다 | 안 기다린다 |
| 2 | free list가 비었으면 **LRU의 old 꼬리에서 하나를 골라 내보낸다**. 그 페이지가 **clean**이면 즉시 재사용 | 안 기다린다 |
| 3 | 골라낸 페이지가 **dirty**면 디스크에 써야 재사용할 수 있다 | **여기서 기다린다 → `Innodb_buffer_pool_wait_free` 증가** |
| 4 | flush가 밀려 있으면 **백그라운드 flusher**가 flush list를 미리 줄여 준다 (`innodb_io_capacity`, adaptive flushing) | 대기 시간을 줄여 준다 |

즉 `wait_free`는 "풀이 꽉 찼다"는 신호가 아니라 **"꽉 찬 풀에서 더러운 페이지를 내보내려고 기다렸다"**는 신호다. 이 차이가 진단을 가른다.

실측으로 확인했다. 풀이 꽉 차서 `pages_free=0`이 계속되는 구간에서도, 더러운 페이지가 모두 씻긴 뒤에는 카운터가 **멈췄다**.

| 시각 | pages_free | pages_dirty | wait_free 누적 |
|---|---|---|---|
| t=2s | 24 | 1,762 | 148 |
| t=4s | 0 | 1,152 | 240 |
| t=6s | 0 | 904 | 240 |
| t=10s | 0 | **0** | 240 |
| t=20s | 0 | **0** | 240 |

`pages_free`는 끝까지 0인데 카운터는 240에서 멈춰 있다. **내보낼 페이지가 clean이면 기다리지 않는다**는 것이 데이터로 보인다.

### 2.3 read-ahead는 "읽은 페이지"로 세지 않는다 — hit rate가 거짓말을 하는 이유

풀 128MiB에서 405MiB 테이블을 전부 훑는 스캔을 돌리고, MySQL이 보여 주는 히트율을 그대로 믿으면 이렇게 된다.

```
Innodb_buffer_pool_reads          = 2,123
Innodb_buffer_pool_read_requests  = 62,183
```

`2,123 / 62,183` → 히트율 **96.6%**. "거의 다 메모리에서 읽었다"는 뜻처럼 보인다. 하지만 같은 구간에서 디스크에서 실제로 끌어온 페이지는 **23,051개**다.

```
Innodb_buffer_pool_read_ahead      = 20,928   ← 선행 읽기(prefetch)는 따로 센다
Innodb_buffer_pool_reads (random)  =  2,123
                                   ---------
                            합계      23,051
```

테이블 405MiB는 25,920페이지다. 매 스캔마다 23,051페이지를 디스크에서 다시 읽는다. 남은 2,869페이지가 풀에 남아 있는 몫이다. **히트율 96%가 아니라 실제 캐시 적중률은 73%**다.

```sql
-- 히트율을 볼 때는 read-ahead를 반드시 더한다
SELECT
  (SELECT CAST(VARIABLE_VALUE AS UNSIGNED) FROM performance_schema.global_status
    WHERE VARIABLE_NAME='Innodb_buffer_pool_reads')                        AS random_reads,
  (SELECT CAST(VARIABLE_VALUE AS UNSIGNED) FROM performance_schema.global_status
    WHERE VARIABLE_NAME='Innodb_buffer_pool_read_ahead')                   AS read_ahead,
  (SELECT CAST(VARIABLE_VALUE AS UNSIGNED) FROM performance_schema.global_status
    WHERE VARIABLE_NAME='Innodb_buffer_pool_read_requests')                AS logical_reads;
```

> 여담. `SHOW ENGINE INNODB STATUS`의 "Buffer pool hit rate"도 같은 방식(랜덤 읽기 기준)으로 계산된다. 풀 전체 스캔이 많은 시스템에서 이 숫자가 99%로 보이는 건 캐시가 좋아서가 아니라 **선행 읽기를 분모에서 빼기 때문**이다.

### 2.4 `innodb_buffer_pool_size`는 128MiB 배수로 반올림된다

`innodb_buffer_pool_chunk_size`(기본 128MiB) × `innodb_buffer_pool_instances`의 배수로 맞춰진다. 이 랩에서 직접 바꿔 본 결과다.

| 요청 | 실제 적용 | 리사이즈 상태 메시지 |
|---|---|---|
| 192MiB | **256MiB** (16,384p) | Size did not change (old size = new size = 268435456) |
| 96MiB | **128MiB** (8,192p) | Size did not change (old size = new size = 134217728) |
| 448MiB | **512MiB** (32,768p) | Completed resizing buffer pool |
| 512MiB | 512MiB | Completed resizing buffer pool |

"풀을 192MiB로 늘렸다"고 생각했는데 실제로는 256MiB가 되고, "96MiB로 줄였다"고 생각했는데 128MiB 그대로다. **설정 파일에 적은 값이 아니라 `SELECT @@innodb_buffer_pool_size`와 `Innodb_buffer_pool_pages_total`로 확인해야 한다.**

---

## 3. 실측 A — 풀이 작으면 조회가 몇 배 느려지는가

`big_data`(데이터 380.8MiB + 인덱스 24.5MiB ≈ 405MiB)를 두 가지 풀 크기에서 읽었다.

- 스캔: `SELECT SUM(LENGTH(pad)), COUNT(*) FROM big_data` (전 행·전 페이지)
- 룩업: PK 랜덤 4,000건 `SELECT LENGTH(pad) FROM big_data WHERE id=?`

| 설정 | 스캔 1회 | 스캔 2회 | 스캔 3회 | 물리 페이지(2회) | 룩업 p95 | 룩업 물리 읽기 |
|---|---|---|---|---|---|---|
| **풀 128MiB** | 5.63s | 5.80s | 5.74s | 23,051 | **1.04ms** | 3,301 |
| **풀 512MiB** (테이블이 들어감) | 5.75s | **0.26s** | **0.23s** | **0** | **0.09ms** | **0** |

읽는 법은 이렇다.

1. 첫 스캔은 두 설정 모두 5.6~5.8초. **첫 스캔은 어차피 디스크에서 읽는다.** 풀 크기는 첫 스캔을 빠르게 하지 않는다.
2. 두 번째부터가 갈린다. 512MiB 풀은 테이블이 다 들어가 **0.23~0.26초**(약 24배). 128MiB 풀은 매번 5.8초로 돌아온다.
3. 랜덤 룩업은 **p95 1.04ms vs 0.09ms**(약 11배). 대시보드·API 응답이 이 차이를 그대로 맞는다.

### 3.1 "풀을 키웠는데 첫 조회는 그대로"가 정상이다

풀 크기는 **두 번째 조회부터** 값을 한다. 그래서 배포·재시작 직후에는 풀이 비어 있어 첫 요청이 느리다. 이때 쓰는 것이 buffer pool dump/load다.

```sql
SHOW GLOBAL VARIABLES LIKE 'innodb_buffer_pool_dump_at_shutdown';  -- 기본 ON
SHOW GLOBAL VARIABLES LIKE 'innodb_buffer_pool_load_at_startup';   -- 기본 ON
SHOW GLOBAL STATUS  LIKE 'Innodb_buffer_pool_load_status';
```

이 랩에서도 재시작할 때마다 `ib_buffer_pool`에 기록된 페이지 목록을 읽어 왔다(재시작·풀 리사이즈 직후 `Innodb_buffer_pool_pages_data`가 0이 아니라 1,379~2,770페이지). **dump/load가 꺼져 있는 인스턴스**라면 재시작 후 첫 10분이 항상 느리다.

---

## 4. 실측 B — `wait_free`가 오르는 조건

풀 128MiB에 8스레드로 배치성 랜덤 UPDATE를 15초 돌려 더러운 페이지를 쌓고, 곧바로 4스레드로 같은 테이블 전체 스캔을 돌렸다. flush 설정만 바꿔 세 번 측정했다.

| 설정 | 측정 시간 | pages_free | `wait_free` 증가 | 스캔 평균 | 스캔 p95 | 스캔 수 |
|---|---|---|---|---|---|---|
| 128MiB · `io_capacity=100` · adaptive flushing **OFF** · dirty 99.99% | 25s | **0 유지** | **+607** | 8.00s | 11.93s | 16회 |
| 128MiB · `io_capacity=2000` · adaptive **ON** · dirty 90% | 20s / 10s | **0 유지** | +11,796 / +92 | 6.43s | — (최소 6.10s) | 16회 |
| 512MiB · `io_capacity=2000` · adaptive **ON** | 15s | 5,318 | **+0** | **0.375s** | **0.32s** | **174회** |

여기서 읽어야 할 것은 세 가지다.

1. **풀이 차면 `pages_free`가 0에서 붙어 있는다.** 이 상태에서 스캔은 한 번에 6~8초. 512MiB 풀에서는 0.375초로, **같은 데이터·같은 쿼리**다.
2. **`wait_free`는 flush 설정·타이밍에 따라 크기가 요동친다.** 같은 128MiB·같은 flush 설정으로 두 번 돌렸는데 각각 +11,796과 +92가 나왔다(둘 다 스캔은 6~7초대, `pages_free=0`). 절대값을 임계치로 쓰면 안 된다. **0인가 아닌가**, 그리고 같은 시간대 `pages_free=0`·`pages_dirty` 추이가 함께 있어야 의미가 생긴다.
3. **flush를 빠르게 해도 풀 부족은 안 없어진다.** `io_capacity`를 100 → 2000으로 올려도 스캔은 6.43초. flush를 빨리 해서 얻는 것은 "기다리는 시간"이지 "데이터가 풀에 들어오는 것"이 아니다. 워킹셋이 풀보다 크면 **매번 디스크에서 읽는다**는 사실은 그대로다.

> `innodb_io_capacity`에는 함정이 하나 있다. `innodb_io_capacity_max`보다 큰 값을 넣으면 **조용히 max 값으로 깎인다.** 실측: `innodb_io_capacity=4000`을 넣었더니 `@@innodb_io_capacity`가 2000(= max)으로 돌아왔다. 4000을 쓰려면 `innodb_io_capacity_max`를 먼저 올려야 한다.

```sql
SET GLOBAL innodb_io_capacity     = 2000;
SET GLOBAL innodb_io_capacity_max = 4000;   -- 순서 주의: max를 먼저 올린다
SELECT @@innodb_io_capacity, @@innodb_io_capacity_max;
```

---

## 5. `wait_free`를 읽는 정확한 규칙 (실측으로 다듬은 것)

문서의 한 줄 설명("빈 페이지를 기다린 횟수")만으로는 오판하기 쉽다. 이 랩에서 관측한 규칙은 이렇다.

| 관측 | 의미 | 오판하기 쉬운 지점 |
|---|---|---|
| `pages_free=0` + `wait_free` 증가 + `pages_dirty` 큼 | 풀이 차고, 내보낼 페이지가 더러워 flush를 기다림 | "풀만 늘리면 된다" — flush 설정도 같이 봐야 한다 |
| `pages_free=0` + `wait_free` 정지 + `pages_dirty=0` | 풀이 꽉 찼지만 clean eviction이라 기다림 없음 | "wait_free=0이니 풀은 충분하다" — 아니다. 스캔은 여전히 6초대 |
| `wait_free` 증가폭이 실행마다 크게 다름 | 타이밍 의존. 절대값 임계치 부적합 | 대시보드에 절대치 알람을 걸면 오탐/미탐 |
| `wait_free` 증가 + 조회 p95 상승 | 사용자 영향이 실제로 발생 | — |

그래서 모니터링은 두 층으로 만든다.

1. **원인 층**: `pages_free`, `pages_dirty`, `wait_free` **증가율**(분당), `Innodb_buffer_pool_pages_flushed`
2. **결과 층**: 대표 조회의 p95, `Innodb_buffer_pool_reads + read_ahead` 증가율

원인 층만 보면 "풀이 찼다"까지, 결과 층만 보면 "느리다"까지밖에 모른다. 둘을 같은 시간축에 놓아야 "풀이 차서 느리다"가 증명된다.

---

## 6. Redo Log 내부 동작 — 8.0.30 이후

### 6.1 리두가 하는 일과 checkpoint age

InnoDB는 페이지를 바꾸기 전에 **"무엇을 바꿀 것인지"를 리두 로그에 먼저 적는다**(WAL). 페이지는 나중에 써도 되지만, 리두는 트랜잭션 커밋 시점에 디스크로 내려간다(`innodb_flush_log_at_trx_commit=1`).

리두 공간은 순환 사용한다. **checkpoint**는 "여기까지의 변경은 데이터 파일에 반영됐다"는 경계다. checkpoint가 전진하지 않으면 리두의 오래된 부분을 재사용할 수 없다.

```
checkpoint age = 현재 LSN - 마지막 checkpoint LSN
```

이 값이 리두 용량에 가까워지면 InnoDB는 **쓰기를 세우고 체크포인트를 강제**한다. 이때 나오는 것이 1절의 `MY-014084` 경고다.

```sql
-- checkpoint age를 용량 대비 %로 본다 (항상 조회 가능한 상태 변수)
SELECT
  VARIABLE_VALUE AS capacity_bytes,
  ROUND(VARIABLE_VALUE/1048576, 1) AS capacity_mib
FROM performance_schema.global_status
WHERE VARIABLE_NAME='Innodb_redo_log_capacity_resized';
```

```sql
SELECT
  (SELECT CAST(VARIABLE_VALUE AS UNSIGNED) FROM performance_schema.global_status
     WHERE VARIABLE_NAME='Innodb_redo_log_current_lsn')     AS current_lsn,
  (SELECT CAST(VARIABLE_VALUE AS UNSIGNED) FROM performance_schema.global_status
     WHERE VARIABLE_NAME='Innodb_redo_log_checkpoint_lsn')  AS checkpoint_lsn,
  (SELECT CAST(VARIABLE_VALUE AS UNSIGNED) FROM performance_schema.global_status
     WHERE VARIABLE_NAME='Innodb_redo_log_capacity_resized') AS capacity;
-- age = current_lsn - checkpoint_lsn, 비율 = age / capacity
```

### 6.2 리두는 이제 "파일 2개"가 아니라 "디렉터리 + 용량"이다

8.0.30 이후 리두는 `#innodb_redo` 디렉터리에 **32개 슬롯**으로 나뉘고, `innodb_redo_log_capacity` 하나로 관리한다. 이 랩에서 95MiB일 때 실제로 32개 파일이 있었고 각 파일은 3,112,960바이트(2.97MiB)였다. 용량을 바꾸면 파일 개수·크기가 따라 바뀐다(리사이즈 중에는 4개만 보이기도 했다 — 필요한 만큼 지연 생성된다).

5.7 시절의 두 변수는 **읽기 전용 표시용**이 됐다.

```sql
SELECT @@innodb_redo_log_capacity, @@innodb_log_file_size, @@innodb_log_files_in_group;
-- 99,614,720 | 50,331,648 | 2

SET GLOBAL innodb_log_file_size = 134217728;
-- ERROR 1238 (HY000): Variable 'innodb_log_file_size' is a read only variable
```

즉 5.7식으로 `innodb_log_file_size`와 `innodb_log_files_in_group`을 계산해서 넣는 문서·스크립트는 **8.0.30+에서 동작하지 않는다.** 볼 곳은 `innodb_redo_log_capacity` 하나다.

### 6.3 설정값과 실효값이 다르다

| 요청 | `@@innodb_redo_log_capacity` | `Innodb_redo_log_capacity_resized` |
|---|---|---|
| 100,197,376 (95.56MiB) | **99,614,720** | 99,614,720 (95.00MiB) |
| 8,388,608 (8MiB) | 8,388,608 | 8,388,608 |
| 16,777,216 (16MiB) | 16,777,216 | 16,777,216 |
| 536,870,912 (512MiB) | 536,870,912 | 536,870,912 |

8·16·64·512MiB처럼 딱 떨어지는 값은 그대로, 어중간한 값은 내부 단위로 맞춰지며 **내려간다**. 사이징 계산서에 적은 값과 실제 리두가 다를 수 있으니 **적용 후 `Innodb_redo_log_capacity_resized`로 확인**한다.

### 6.4 리사이즈는 온라인이다

| 동작 | 관측된 리사이즈 상태 | 소요 시간(측정) |
|---|---|---|
| 512MiB → 8MiB | `Resizing down` → `OK` | 0.28s / 1.83s / **19.10s** (실행마다 다름) |
| 8MiB → 512MiB | `OK` (파일 생성은 지연) | 0.26s ~ 0.62s |

내릴 때 시간이 들쭉날쭉한 이유는 **체크포인트가 그만큼 밀려 있었기 때문**이다. 리두를 줄이려면 오래된 부분을 데이터 파일에 반영해야 하고, 그게 flush 작업이라 바쁜 시간대에는 오래 걸린다. **리두 축소는 한가한 시간에 한다.**

---

## 7. 실측 C — 8MiB 리두 vs 512MiB 리두

`wlog`(49.6MiB, 풀 128MiB에 전부 들어감)에 2스레드로 2,000행짜리 INSERT 배치를 20초 반복했다. 버퍼 풀은 병목이 아니고 **리두만 변수**인 조건이다.

| 리두 용량 | 처리량 | 트랜잭션 p95 | checkpoint age 최대 | 용량 대비 | 새 `MY-014084` | 20초간 리두 기록량 |
|---|---|---|---|---|---|---|
| **8MiB** | **10,156 rows/s** | 839ms | 6,179,252 | **73.7%** | **+2** | 64.8MiB |
| **512MiB** | **34,248 rows/s** | 368ms | 180,703,974 | 33.7% | 0 | 221.3MiB |
| 8MiB (4스레드) | 10,842 rows/s | **1,375ms** | 6,179,486 | **73.7%** | +2 | 57.7MiB |

읽는 법은 이렇다.

1. **8MiB에서는 age가 73.7%에서 붙어 있다.** 6,179,252 / 8,388,608 = 73.66%. 즉 InnoDB가 "더 못 밀어낸다"는 선에 걸려 체크포인트를 계속 강제하고 있다. 512MiB에서는 33.7%까지만 올라갔다 내려온다.
2. **처리량 3.4배 차이.** 같은 하드웨어, 같은 데이터, 리두 용량만 다르다. 리두가 작으면 커밋이 리두 공간을 예약하려다 멈춘다.
3. **에러 로그에 경고가 찍힌다.** 8MiB 구간에서만 `MY-014084`가 새로 2건. 경고는 "장애"가 아니라 **"지금 사이징이 부족하다"는 사실 통보**다.
4. **512MiB가 리두를 더 많이 쓴다**(221MiB vs 65MiB). 같은 일을 했는데 왜? 리두가 작으면 체크포인트가 자주 일어나 **변경 내용이 더 자주 다시 기록**되기 때문이다. 리두를 늘리면 전체 리두 기록량이 줄어드는 경우가 있다.

### 7.1 기본값 95MiB로 380MiB를 적재했을 때

`big_data` 1,400,000행(380.8MiB)을 2,000행 배치로 적재하는 **75.7초 동안 `MY-014084`가 8번** 찍혔다. 이때 리두는 95MiB(기본에 가까운 값)였다. **"기본값이니 괜찮다"가 성립하지 않는 규모**가 생각보다 작다.

```
2026-12-11T11:12:59 [Warning] [MY-014084] ... at LSN = 810587780. Consider increasing innodb_redo_log_capacity.
2026-12-11T11:13:20 [Warning] [MY-014084] ... at LSN = 883788969. ...
2026-12-11T11:13:31 [Warning] [MY-014084] ... at LSN = 959982309. ...
2026-12-11T11:13:43 [Warning] [MY-014084] ... at LSN = 1011760761. ...
2026-12-11T11:13:54 [Warning] [MY-014084] ... at LSN = 1071814520. ...
```

이 경고가 보이면 사이징은 이미 끝난 문제다. **로그를 봤는지가 관건**이다. 기본 설정에서는 이 경고를 아무도 안 본다.

---

## 8. 모니터링 쿼리 — 이 랩에서 실제로 실행한 것

### 8.1 버퍼 풀 상태 한 줄

```sql
SELECT
  @@innodb_buffer_pool_size/1048576 AS pool_mib,
  (SELECT CAST(VARIABLE_VALUE AS UNSIGNED) FROM performance_schema.global_status
     WHERE VARIABLE_NAME='Innodb_buffer_pool_pages_total')  AS pages_total,
  (SELECT CAST(VARIABLE_VALUE AS UNSIGNED) FROM performance_schema.global_status
     WHERE VARIABLE_NAME='Innodb_buffer_pool_pages_free')   AS pages_free,
  (SELECT CAST(VARIABLE_VALUE AS UNSIGNED) FROM performance_schema.global_status
     WHERE VARIABLE_NAME='Innodb_buffer_pool_pages_dirty')  AS pages_dirty,
  (SELECT CAST(VARIABLE_VALUE AS UNSIGNED) FROM performance_schema.global_status
     WHERE VARIABLE_NAME='Innodb_buffer_pool_wait_free')    AS wait_free,
  (SELECT CAST(VARIABLE_VALUE AS UNSIGNED) FROM performance_schema.global_status
     WHERE VARIABLE_NAME='Innodb_buffer_pool_reads')        AS phys_reads,
  (SELECT CAST(VARIABLE_VALUE AS UNSIGNED) FROM performance_schema.global_status
     WHERE VARIABLE_NAME='Innodb_buffer_pool_read_ahead')   AS read_ahead;
```

실행 결과(풀 128MiB, 4스레드 스캔이 끝난 직후):

| pool_mib | pages_total | pages_free | pages_dirty | wait_free | phys_reads | read_ahead |
|---|---|---|---|---|---|---|
| 128.0000 | 8,192 | 0 | 0 | 75 | 11,947 | 38,896 |

`pages_free=0`이면 이 인스턴스는 **매 페이지 미스마다 누군가를 내보내고 있다**. 이 줄 하나로 "풀이 충분한가"의 1차 판정이 끝난다.

### 8.2 `wait_free` 증가율(원인 층)

```sql
-- 1분 간격으로 두 번 읽어 차이를 본다 (모니터링 에이전트가 하는 일을 손으로)
SELECT VARIABLE_NAME, VARIABLE_VALUE
FROM performance_schema.global_status
WHERE VARIABLE_NAME IN (
  'Innodb_buffer_pool_wait_free',
  'Innodb_buffer_pool_pages_flushed',
  'Innodb_buffer_pool_reads',
  'Innodb_buffer_pool_read_ahead',
  'Innodb_buffer_pool_pages_free',
  'Innodb_buffer_pool_pages_dirty'
);
```

실측 예(스캔 부하 중 5초 구간): `wait_free +0`, `reads +0`, `read_ahead +0`, `flushed +1`, `pages_free 1,024` — 부하가 끝난 뒤에는 이 여섯 값이 조용해진다. **부하 구간과 아닌 구간의 차이**를 보는 것이 핵심이다.

### 8.3 리두 상태(원인 층)

```sql
SELECT
  ROUND((SELECT CAST(VARIABLE_VALUE AS UNSIGNED) FROM performance_schema.global_status
           WHERE VARIABLE_NAME='Innodb_redo_log_capacity_resized')/1048576, 1)      AS capacity_mib,
  (SELECT CAST(VARIABLE_VALUE AS UNSIGNED) FROM performance_schema.global_status
     WHERE VARIABLE_NAME='Innodb_redo_log_current_lsn')
  - (SELECT CAST(VARIABLE_VALUE AS UNSIGNED) FROM performance_schema.global_status
       WHERE VARIABLE_NAME='Innodb_redo_log_checkpoint_lsn')                          AS checkpoint_age_bytes,
  ROUND(100.0 * (
      (SELECT CAST(VARIABLE_VALUE AS UNSIGNED) FROM performance_schema.global_status
         WHERE VARIABLE_NAME='Innodb_redo_log_current_lsn')
    - (SELECT CAST(VARIABLE_VALUE AS UNSIGNED) FROM performance_schema.global_status
         WHERE VARIABLE_NAME='Innodb_redo_log_checkpoint_lsn'))
    / (SELECT CAST(VARIABLE_VALUE AS UNSIGNED) FROM performance_schema.global_status
         WHERE VARIABLE_NAME='Innodb_redo_log_capacity_resized'), 1)                 AS pct_of_capacity,
  (SELECT VARIABLE_VALUE FROM performance_schema.global_status
     WHERE VARIABLE_NAME='Innodb_redo_log_resize_status')                            AS resize_status;
```

판정 기준은 **70% 이상이 오래 유지되는가**다. 실측에서 8MiB 리두는 73.7%에 붙어 있었고, 그 시간대 처리량이 3.4분의 1로 떨어졌다.

### 8.4 `INNODB_METRICS` 카운터는 기본이 꺼져 있다 (실측 함정)

`INNODB_METRICS`의 `log_lsn_checkpoint_age`를 그냥 읽으면 **0**이 나온다. 값이 0인 게 아니라 **수집이 꺼져 있는 것**이다.

```sql
-- 꺼진 상태
SELECT NAME, COUNT, STATUS FROM information_schema.INNODB_METRICS
WHERE NAME='log_lsn_checkpoint_age';
-- log_lsn_checkpoint_age | 0 | disabled

-- 켠다
SET GLOBAL innodb_monitor_enable='log_lsn_checkpoint_age';
```

| 상태 | `log_lsn_checkpoint_age` |
|---|---|
| enable 전 | **0** (disabled) |
| `innodb_monitor_enable` 후 | **44,839** |

같은 이유로 `log_waits`, `log_write_requests`, `log_max_modified_age_async` 등 리두 계열 카운터는 대부분 기본 disabled다. **"리두 관련 메트릭이 모두 0"이라면 먼저 `STATUS` 열을 본다.** 상태 변수(`Innodb_redo_log_*`)는 항상 켜져 있으므로, 급할 때는 상태 변수로 계산하는 8.3 방식이 안전하다.

### 8.5 어떤 테이블이 풀을 먹고 있는가

```sql
SELECT object_schema, object_name, pages, allocated, data, rows_cached
FROM sys.innodb_buffer_stats_by_table
ORDER BY pages DESC LIMIT 6;
```

실행 결과(풀 128MiB):

| object_schema | object_name | pages | allocated | data | rows_cached |
|---|---|---|---|---|---|
| lab | big_data | 7,252 | 113.31 MiB | 103.35 MiB | 409,003 |
| mysql | columns | 33 | 528.00 KiB | 397.99 KiB | 2,087 |
| mysql | tables | 22 | 352.00 KiB | 222.63 KiB | 319 |
| mysql | index_column_usage | 8 | 128.00 KiB | 74.36 KiB | 799 |

같은 내용을 `information_schema.INNODB_BUFFER_PAGE`로 직접 세도 된다.

```sql
SELECT IFNULL(TABLE_NAME,'(other)') AS obj, COUNT(*) AS pages, SUM(IF(IS_OLD,1,0)) AS old_pages
FROM information_schema.INNODB_BUFFER_PAGE
GROUP BY obj ORDER BY pages DESC LIMIT 6;
```

| obj | pages |
|---|---|
| `lab`.`big_data` | 7,153 |
| `(other)` | 916 |
| `mysql`.`columns` | 33 |

**상위 1개 테이블이 풀의 88%**(7,252 / 8,192)를 차지하면, 그 테이블 하나가 워킹셋이다. 풀 크기는 그 테이블의 hot 구간을 기준으로 잡는다.

### 8.6 리두 쪽 신호는 에러 로그와 `SHOW ENGINE INNODB STATUS`에도 있다

```sql
SHOW ENGINE INNODB STATUS;   -- LOG 섹션
```

```
Log sequence number          1199011284
Log buffer assigned up to    1199011284
Log flushed up to            1199011284
Added dirty pages up to      1199011284
Pages flushed up to          1199010530
Last checkpoint at           1199010530
```

여기서 `Log sequence number - Last checkpoint at`가 곧 checkpoint age다. 8.3 쿼리와 같은 값을 다른 경로로 보는 셈이니, 한쪽으로 대시보드를 만들고 다른 쪽으로 교차 검증한다.

에러 로그에서는 세 문자열을 grep한다.

```bash
grep -c "MY-014084" /var/log/mysql/error.log          # 리두 부족 경고
grep -c "MY-012144\|MY-012639" /var/log/mysql/error.log  # 디스크/파일 쓰기 실패
grep -i "buffer pool" /var/log/mysql/error.log | tail
```

실측에서 1.4M행 적재 76초에 `MY-014084`가 8건, 8MiB 리두 실험에서 2건 추가로 찍혔다.

---

## 9. 사이징 — 실측값으로 계산하기

### 9.1 버퍼 풀

측정으로 확인한 사실만으로 규칙을 만들면 이렇다.

| 판단 | 근거(실측) |
|---|---|
| 워킹셋 = 상위 테이블의 `data + allocated` | `sys.innodb_buffer_stats_by_table`에서 big_data 113MiB |
| 워킹셋이 풀의 100% 안에 들어오면 스캔 0.23초 | 512MiB 풀, 405MiB 테이블 |
| 워킹셋이 풀의 3.2배면 매 스캔 23,051페이지를 디스크에서 | 128MiB 풀, 405MiB 테이블 |
| 90% 정도로 잡고 남은 10%는 오버헤드·임시 작업 몫 | 페이지·해시·언두 등 `pages_misc` |

실무 규칙으로 옮기면:

```
pool_size ≈ (핫 테이블 data + 인덱스 합계) × 1.1
            단, 한 인스턴스에 여러 DB가 있으면 상위 3~5개 테이블 합계
```

그리고 **반드시 `innodb_buffer_pool_chunk_size × instances` 배수로 올림**해서 넣는다(2.4절 실측: 192MiB → 256MiB).

### 9.2 리두

측정값으로 계산해 본다. 이 랩의 리두 발생 속도는 512MiB 구간에서 최대 **24.3MiB/s**였다(2초 샘플 기준). 체크포인트가 1분에 한 번 돌아도 여유가 있으려면:

```
필요 용량 ≈ 리두 발생 속도 × 체크포인트 허용 간격 × 안전계수
         ≈ 24MiB/s × 60s × 1.5 ≈ 2.2GiB
```

8MiB로 두면 0.35초치밖에 안 된다. 실제로 age가 73.7%에 붙어 처리량이 3.4분의 1이 됐다. 95MiB도 4초치다 — 76초짜리 적재에서 경고가 8번 났다.

| 리두 용량 | 이론상 커버 시간(24MiB/s) | 실측 결과 |
|---|---|---|
| 8MiB | 0.35s | 처리량 10,156 rows/s, age 73.7% 고정, 경고 2건 |
| 95MiB | 4.0s | 380MiB 적재 중 경고 8건 |
| 512MiB | 21s | 처리량 34,248 rows/s, age 최대 33.7%, 경고 0 |
| 2.2GiB (계산값) | 92s | 측정하지 않음 (이 랩 메모리·디스크 한계) |

주의: 리두를 키우면 **크래시 복구 시간이 길어진다**(문서 기준). 복구는 마지막 체크포인트 이후 리두를 다시 재생하기 때문이다. 그래서 "무조건 크게"가 아니라 **피크 쓰기량 × 체크포인트 간격**으로 정하고, 복구 목표 시간(RTO)과 함께 검토한다.

### 9.3 두 병목이 만나는 지점

| 상황 | 먼저 볼 것 | 조치 |
|---|---|---|
| 배치 시간대만 느리고 `pages_free=0`, `wait_free` 증가 | 버퍼 풀 | 핫 테이블 기준으로 풀 확대, 배치 시간 분산 |
| 배치 시간대 `MY-014084`, checkpoint age 70%↑ | 리두 | `innodb_redo_log_capacity` 확대(온라인 가능) |
| 둘 다 | 리두 먼저 | 리두가 작으면 체크포인트가 강제되어 flush가 몰리고, 그 flush가 버퍼 풀 대기를 만든다 |
| 조회 p95만 오르고 카운터는 조용함 | 인덱스·SQL | 튜닝 영역. 이 글 범위 밖 |

**리두를 먼저 보는 이유**는 실측에서 나왔다. 리두 8MiB 구간에서 `pages_flushed`가 4,399페이지(20초)로 512MiB 구간(4,603페이지)과 비슷했는데 처리량은 3.4분의 1이었다. 강제 체크포인트가 flush를 **더 자주, 더 급하게** 만들고 있다는 뜻이다.

---

## 10. 체크리스트

### 설정

- [ ] `innodb_buffer_pool_size`를 `chunk_size × instances` 배수로 넣었는가 (192MiB→256MiB 실측)
- [ ] 핫 테이블의 `data + allocated`가 풀의 80~90% 안에 들어오는가
- [ ] `innodb_redo_log_capacity`를 피크 리두 발생량 × 체크포인트 간격으로 계산했는가
- [ ] 8.0.30+에서 `innodb_log_file_size`에 의존하는 스크립트를 걷어냈는가 (read only, ERROR 1238)
- [ ] `innodb_io_capacity`가 `innodb_io_capacity_max`에 조용히 깎이지 않는가
- [ ] `innodb_buffer_pool_dump_at_shutdown`/`load_at_startup`이 켜져 있는가 (재시작 후 첫 조회)

### 모니터링

- [ ] `Innodb_buffer_pool_pages_free`가 **0에 붙는 시간**을 지표로 삼았는가
- [ ] `Innodb_buffer_pool_wait_free`는 **분당 증가율**로 보고, 절대값 알람은 걸지 않았는가
- [ ] 히트율 계산에 `Innodb_buffer_pool_read_ahead`를 포함했는가
- [ ] checkpoint age를 `capacity_resized` 대비 %로 계산했는가
- [ ] `INNODB_METRICS`를 쓰는 대시보드는 `STATUS='enabled'`를 먼저 확인하는가
- [ ] 에러 로그에서 `MY-014084`를 수집하는가
- [ ] `sys.innodb_buffer_stats_by_table`로 풀 상위 소비 테이블을 주기적으로 남기는가

### 장애 대응 순서

1. `pages_free`가 0인가 → 예: 풀 부족 확정
2. `wait_free`가 같은 구간에 증가했는가 → 예: 사용자 영향 있음
3. checkpoint age가 70% 위에 붙어 있는가 → 예: 리두 부족. **리두를 먼저 늘린다**(온라인, 수 초)
4. 리두를 늘린 뒤에도 스캔이 느린가 → 워킹셋 > 풀. 풀 확대 또는 쿼리·인덱스 조정
5. 축소가 필요하면 **한가한 시간**에. 바쁜 시간대 축소는 체크포인트 대기로 오래 걸린다(실측 0.28s ~ 19.10s)

---

## 11. 정리 — 이 노트에서 남는 다섯 문장

1. **`wait_free`는 "풀이 꽉 찼다"가 아니라 "더러운 페이지를 내보내려고 기다렸다"**는 신호다. clean eviction에서는 늘지 않는다(실측: dirty=0 구간에서 카운터 정지).
2. 히트율은 **read-ahead를 더해야** 진짜다. 96%로 보이던 캐시가 실제로는 73%였고, 매 스캔 23,051페이지를 디스크에서 읽고 있었다.
3. 풀 크기는 **두 번째 조회부터** 값을 한다. 512MiB 풀에서 스캔은 5.75s → 0.23s(24배), 랜덤 룩업 p95는 1.04ms → 0.09ms(11배).
4. 리두가 작으면 **처리량이 3.4분의 1**이 된다(34,248 → 10,156 rows/s). checkpoint age가 용량의 73.7%에 붙고 `MY-014084`가 찍힌다. 리두는 온라인으로 늘릴 수 있으니 망설이지 않는다.
5. 두 병목은 같은 디스크를 쓴다. **리두 부족 → 강제 체크포인트 → flush 폭주 → 버퍼 풀 대기**로 번지므로, 배치가 느릴 때는 리두부터, 조회가 느릴 때는 버퍼 풀부터 본다.

---

*미니데이터 — 버퍼 풀과 리두는 따로 튜닝하는 두 개의 값이 아니라, 같은 디스크를 나눠 쓰는 한 쌍입니다. 이 글의 모든 수치는 8.0.43 랩에서 `performance_schema`·`SHOW GLOBAL STATUS`·`INNODB_METRICS`를 직접 세어 나온 값입니다.*

---

*이 글에서 정리한 버퍼 풀·리두 진단 쿼리와 사이징 계산 순서는 실무 치트시트 시리즈(Vol.3 MySQL·PostgreSQL 심화, Vol.1 SQL 튜닝·장애 대응)에 케이스로 묶어 두었습니다.*

---
