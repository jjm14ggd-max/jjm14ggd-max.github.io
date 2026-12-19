---
title: "InnoDB History List Length(HLL) 폭증과 Undo Purge 지연 — Long Transaction 1개가 전체 SELECT를 느리게 만드는 구조"
date: 2026-12-19
series: "실측 랩 노트 · MySQL InnoDB · MVCC / Undo / History List / Purge"
tags: [MySQL, InnoDB, HLL, Undo, Purge, MVCC, Long Transaction, DBA, 인덱스 튜닝, 장애 대응]
summary: "MySQL 8.0.43에서 60,000행 테이블로 InnoDB History List Length(HLL)와 purge 지연을 직접 재현했다. 30,000개의 단일 행 UPDATE + 5,000 DELETE로 HLL을 40,002까지 쌓아 두고도 신규 짧은 SELECT는 4.78ms→5.22ms로 거의 그대로였다. 대신 오래된 read view를 쥔 트랜잭션 자신의 스캔은 4.78ms→23.98ms(5배)로 느려졌고, 커밋 안 한 40,000행 long write 트랜잭션 1개는 다른 세션의 전체 스캔을 3.33ms→16.28ms(4.9배)로 만들었다. HLL이 트랜잭션 단위로 쌓인다는 점, purge가 전역 trx_no 오름차순이라 한 트랜잭션이 전체를 막는다는 점, innodb_max_purge_lag 지연 공식이 실측 70,018µs와 일치한다는 점, 진단 SQL과 체크리스트를 정리했다."
cards: [assets/2026-12-19_innodb-hll-purge-지연/01.png, assets/2026-12-19_innodb-hll-purge-지연/02.png, assets/2026-12-19_innodb-hll-purge-지연/03.png, assets/2026-12-19_innodb-hll-purge-지연/04.png, assets/2026-12-19_innodb-hll-purge-지연/05.png]
source: 2026-12-19_innodb-hll-purge-지연-연구노트.md
---

# InnoDB History List Length(HLL) 폭증과 Undo Purge 지연 — Long Transaction 1개가 전체 SELECT를 느리게 만드는 구조

> **실측 랩 노트 · MySQL 8.0.43 Community · 60,000행 테이블 · REPEATABLE READ**
> 환경: 4 vCPU, `innodb_buffer_pool_size=128M`, `innodb_purge_threads=4`, `innodb_purge_batch_size=300`, `innodb_rollback_segments=128`, `innodb_undo_tablespaces=2`. 테이블 `hll_lab(id PK, k INT + idx_k, v BIGINT, pad VARCHAR(180))` 60,000행.
> 실험: `e13_hll.py`(HLL 폭증·read view 차단·`innodb_max_purge_lag`), `e14_deltest.py`(delete-marked 레코드), `e15_longwrite.py`(커밋 전 long write 트랜잭션), `e16_drain.py` / `e17_drain_sampler.py`(커밋 후 purge drain). 지연은 문장별 워밍업 후 30~50회 중앙값(median)과 p95다.
> **필명**: 미니데이터 (`minidata`). 이 노트는 특정 회사 환경의 자료가 아니라 공개 버전 MySQL 8.0.43을 같은 조건에서 직접 만져 본 기록이다.
> **주의**: 합성 데이터·60,000행·128MiB 버퍼 풀의 소규모 랩이다. 절대 수치가 아니라 **어떤 경우에 누가 느려지는지의 방향과 비율**을 봐야 한다. 실무 파라미터 공식은 MySQL 8.0 Reference Manual(17.8.9 Purge Configuration) 기준이다.

---

## 1. 문제 상황과 가설

운영 중 이런 제보를 받는다.

> "어제 저녁부터 조회가 전부 느려요. CPU는 20%밖에 안 쓰는데, 슬로우 로그에 찍히는 쿼리도 평소랑 같은 쿼리예요. `SHOW ENGINE INNODB STATUS`에 `History list length`가 **400만**이에요."

InnoDB에서 이 숫자는 **History List Length(HLL)** 다. purge되지 않고 남아 있는 undo log의 수로, 보통은 수백 이하다. 이 값이 수십만~수백만으로 커지는 전형적인 원인은 하나다 — **오래 끝나지 않는 트랜잭션(Long Transaction) 하나**.

그런데 "왜 Long Transaction 1개가 *다른* 세션의 SELECT까지 느리게 만드는가?"는 한 줄로 설명되지 않는다. 이 노트에서는 그 구조를 네 가지 가설로 나눠 직접 쟀다.

- **H1 — HLL은 행 버전 수가 아니라 트랜잭션(undo log) 단위로 쌓인다.**
  단일 행 UPDATE 30,000개는 HLL을 30,000 올리지만, 3,000행을 한 문장으로 UPDATE한 트랜잭션 1개는 HLL을 1만 올린다. 커밋 안 한 트랜잭션은 HLL에 아예 들어가지 않는다(history list는 *커밋된* 트랜잭션의 undo 목록이다).
- **H2 — purge는 전역이고 trx_no 오름차순이다.** 오래된 read view 하나가 있고, 그 뒤로 커밋된 트랜잭션이 쌓이면, purge는 그 지점에서 멈추고 **다른 테이블의 undo까지 같이 못 지운다**. 그래서 HLL이 폭증한다.
- **H3 — 신규 짧은 SELECT는 HLL이 커도 대부분 영향이 없다.** 새 트랜잭션의 read view는 최신 커밋 버전을 바로 보기 때문이다. 느려지는 것은 (a) 오래된 read view를 쥔 **그 트랜잭션 자신의 consistent read**와, (b) **커밋되지 않은 긴 write 트랜잭션**이 지나가는 다른 SELECT다.
- **H4 — HLL 폭증의 피해는 SELECT 지연보다 다른 곳에서 먼저 터진다.** `innodb_max_purge_lag`를 켜 두면 DML이 지연되고, 커밋 후에는 purge가 몰아서 처리하며, undo 공간·백업·shutdown 시간이 커진다.

---

## 2. 내부 동작 원리

### 2.1 MVCC — 클러스터드 레코드의 두 컬럼

InnoDB의 모든 클러스터드 인덱스 레코드에는 숨겨진 컬럼 두 개가 있다.

- `DB_TRX_ID` — 이 레코드 버전을 마지막으로 만들거나 삭제한 트랜잭션 id
- `DB_ROLL_PTR` — 이전 버전이 들어 있는 **undo log 레코드**를 가리키는 롤백 포인터

UPDATE를 하면 InnoDB는 기존 레코드를 덮어쓰지 않는다. **undo log에 이전 버전을 적어 두고** 레코드의 `DB_TRX_ID`를 새 트랜잭션 id로 바꾼다. 그래서 "그 시점의 데이터"가 필요하면 `DB_ROLL_PTR`을 따라 undo log를 거슬러 올라가 옛 버전을 조립한다. 이것이 MVCC(Multi-Version Concurrency Control)다.

- **INSERT는 undo가 있어도 history list에 남지 않는다.** 지워야 할 옛 버전이 없기 때문이다(AWS Database Blog, "Achieve a high-speed InnoDB purge on Amazon RDS for MySQL and Amazon Aurora MySQL"). rollback용 정보만 있다.
- **UPDATE·DELETE의 undo는 history list에 남고, purge의 대상이 된다.**

### 2.2 Undo Log 종류와 History List Length의 정확한 정의

InnoDB undo log는 두 종류다.

| 종류 | 생성 | history list | purge 필요 |
|---|---|---|---|
| INSERT undo | INSERT | 아니오 (커밋 시 바로 버림) | 아니오 |
| UPDATE undo | UPDATE, DELETE | 예 | 예 (옛 버전·삭제 표시 정리) |

HLL은 공식 문서에서 "history list에 있는 purge되지 않은 undo log의 수"로 설명된다. 오해하기 쉬운 점은 **이것이 '행 버전 개수'가 아니라 'undo log 항목(트랜잭션) 수'** 라는 것이다. 이 랩에서 직접 확인한 값은 3.2절 표에 있다.

- 단일 행 UPDATE 30,000개(트랜잭션 30,000개) → HLL **+30,000**
- `UPDATE ... WHERE id BETWEEN a AND b`로 3,000행을 고친 트랜잭션 1개 → HLL **+1**
- 40,000행을 고친 트랜잭션을 커밋 → HLL **+1**
- 커밋하지 않은 40,000행 UPDATE 트랜잭션 → HLL **변화 없음**

그래서 "HLL 400만"은 "400만 행의 옛 버전"이 아니라 "**400만 개의 undo log가 밀려 있다**"는 뜻이다. 하나의 거대 트랜잭션이 수 GB의 undo를 만들면서도 HLL은 1에 머물 수 있고, 반대로 초당 수천 개씩 도는 단건 OLTP 트랜잭션이 쌓이면 HLL이 금방 폭증한다. 진단할 때는 **HLL과 함께 undo 테이블스페이스 크기**를 같이 봐야 하는 이유다(4.5절).

### 2.3 Read View — REPEATABLE READ와 READ COMMITTED

consistent read(SELECT)는 시작할 때 **read view**를 만든다. read view는 대략 이런 정보를 담는다.

- `m_ids` — view 생성 시점에 활성(미커밋)인 트랜잭션 id 목록
- `up_limit_id` — `m_ids`의 최소값 (없으면 `low_limit_id`)
- `low_limit_id` — view 생성 시점의 최대 트랜잭션 id + 1

레코드의 `DB_TRX_ID`가 view에게 보이는지는 다음 순서로 판정한다(MySQL 8.0 Reference Manual, Consistent Nonlocking Reads).

1. `trx_id < up_limit_id` → 그 시점 이전에 이미 커밋됨 → **보인다**
2. `trx_id >= low_limit_id` → view 생성 이후에 시작된 트랜잭션 → **안 보인다** → `DB_ROLL_PTR`을 따라 undo로 옛 버전을 만든다
3. 중간이면 `m_ids`에서 `trx_id`가 이미 빠졌는지(커밋됐는지) 본다 → 빠졌으면 보이고, 남아 있으면 안 보인다 → undo로 간다

격리 수준에 따른 차이가 핵심이다.

- **REPEATABLE READ(기본값)**: 트랜잭션의 **첫 consistent read**에서 view를 만들고, 트랜잭션이 끝날 때까지 **유지**한다. 그래서 `BEGIN; SELECT ...;` 만 해 두고 커밋하지 않으면 그 view가 그대로 남아 있다.
- **READ COMMITTED**: **문장마다** 새 view를 만든다. 문장이 끝나면 옛 view는 필요 없으므로 purge를 막는 시간이 짧아진다. Percona·AWS 글도 long-running 트랜잭션 때문에 HLL이 커지는 상황에서 READ COMMITTED 전환이 purge를 풀어 준다고 언급한다.

참고로 `START TRANSACTION READ ONLY`로 시작해도 REPEATABLE READ에서는 **read view를 똑같이 만든다.** "읽기 전용이니 안전하다"는 착각이 위험한 이유다. 실제로 이 랩에서 long trx 세션은 `information_schema.INNODB_TRX`에 `trx_rows_modified=0`, `trx_is_read_only=0`, `trx_id`가 주소처럼 보이는 큰 값(`421513176860240` 형태)으로 나타났다 — 데이터를 하나도 안 바꿨지만 read view 하나로 purge 전체를 막고 있었다.

### 2.4 Purge 스레드 — Coordinator와 Worker, 전역 trx_no 정렬

purge는 두 단계로 돈다.

1. **Coordinator** — `trx_sys`의 rollback segment(기본 128개, `innodb_rollback_segments=128`) history list를 trx_no 오름차순으로 훑으며 "어디까지 지워도 되는가"를 정한다. 기준은 **가장 오래된 활성 read view**다. 그 view가 필요로 할 수 있는 지점에서 멈춘다.
2. **Worker** — `innodb_purge_threads`(이 랩 4개, 기본값 4). `innodb_purge_batch_size`(300) 단위로 undo log를 처리하며 (a) delete-marked 레코드와 (b) 덮어쓴 옛 버전을 실제로 지운다.

중요한 성질 세 가지:

- **전역이다.** 표 A의 undo를 지우다 막히면, 그 뒤 trx_no의 표 B·C undo도 못 지운다. AWS 글의 표현 그대로 "purge는 데이터베이스 전역 작업이고, 하나의 긴 쿼리·트랜잭션이 그 뒤의 모든 트랜잭션의 undo 정리를 막는다." → "한 테이블만 느린데 왜 다른 테이블까지?"의 답이다.
- **상태 표시** — `SHOW ENGINE INNODB STATUS`의 `TRANSACTIONS` 첫 세 줄이 전부다. 이 랩에서 long trx를 열어 둔 채 30,000건을 커밋한 직후의 실제 출력은 다음과 같다.

```text
TRANSACTIONS
------------
Trx id counter 345530
Purge done for trx's n:o < 265517 undo n:o < 0 state: running but idle
History list length 40007
```

`Trx id counter`는 계속 나아가는데(265,517 → 345,530) `Purge done for trx's n:o`가 **265,517에 멈춰 있다**. 이 사이의 80,013이 "purge가 못 지우고 쌓인 구간"이고, 그 결과가 `History list length 40007`이다. 2초를 그냥 놀려도 HLL은 그대로였다(증감 0).

- **purge는 손이 부족하면 더 느려진다.** 같은 테이블에 DML이 몰리면 그 테이블 purge는 단일 worker가 맡는다(Reference Manual 17.8.9). `innodb_max_purge_lag`를 넘으면 purge 작업이 여러 worker로 재분배되지만, 동시에 user 스레드와 경합할 수 있어 `innodb_purge_threads` 조정이 필요하다고 문서는 말한다.

### 2.5 Long Transaction 1개가 SELECT를 느리게 만드는 세 경로

HLL 숫자만 보면 "undo가 쌓였다"까지지 "SELECT가 느려졌다"가 아니다. 실제로 SELECT가 느려지는 경로는 세 갈래다.

**경로 A — 오래된 read view를 쥔 트랜잭션 자신의 SELECT (undo 체인 순회)**
view 생성 이후 커밋된 트랜잭션이 고친 행은, 그 트랜잭션의 view에게 보이지 않는다. 읽을 때마다 `DB_ROLL_PTR`을 따라 undo 체인을 걸어 옛 버전을 조립해야 한다. 행 하나가 여러 번 UPDATE됐으면(버전이 여러 개면) 체인이 길어진다. **오래 살아 있는 통계·리포트·ORM 트랜잭션의 SELECT가 갈수록 느려지고, "점점 느려져 끝나지 못하는" 악순환**에 빠진다.

**경로 B — 커밋되지 않은 긴 write 트랜잭션이 지나가는 다른 세션의 SELECT (undo 재구성)**
`BEGIN; UPDATE ...`를 커밋하지 않은 채 두면, 그 행들의 최신 버전은 아직 커밋되지 않았다. **다른 세션의 새 SELECT**는 최신 버전을 못 보고, 그 행마다 undo로 이전 커밋 버전을 재구성해야 한다. 긴 write 트랜잭션이 훑은 행 범위가 넓을수록 **그 테이블을 스캔하는 모든 SELECT가 느려진다.** 이때 HLL은 아직 안 늘어난다(커밋 전이므로). HLL이 조용해도 장애가 이미 시작될 수 있다는 뜻이다.

**경로 C — purge 정지가 만드는 간접 피해**
- delete-marked 레코드·옛 버전이 페이지에 남아 undo·인덱스 공간이 커진다. undo 테이블스페이스는 자동 확장되고 잘 줄지 않는다.
- `innodb_max_purge_lag`를 0이 아닌 값으로 켜 두면, 임계값을 넘는 순간 INSERT·UPDATE·DELETE가 공식만큼 지연된다(3.7절).
- 긴 트랜잭션이 끝나면 purge가 밀린 undo를 몰아서 비운다. 이때 CDC/백업/종료 같은 작업이 느려지고, 아주 큰 HLL은 **shutdown·recovery 시간**을 키운다(AWS/Azure 문서가 공통으로 경고).
- 버퍼 풀이 작고 undo가 그보다 커지면 데이터 페이지가 밀려난다(이 랩은 128MiB 풀에 undo 파일 2×32MiB라 이 영역은 재현하지 못했다 — 3.4절에 한계를 적었다).

---

## 3. 실측 — 60,000행 · HLL 40,000까지

### 3.1 실험 설계

| 항목 | 값 |
|---|---|
| 엔진 | MySQL 8.0.43 Community |
| 테이블 | `hll_lab(id INT PK, k INT, v BIGINT, pad VARCHAR(180), KEY idx_k(k))` 60,000행 (24MiB) |
| 버퍼 풀 / purge | `innodb_buffer_pool_size=128M`, `innodb_purge_threads=4`, `innodb_purge_batch_size=300` |
| 격리 수준 | REPEATABLE READ(기본) |
| Long Transaction | `BEGIN; SELECT COUNT(*), SUM(v) FROM hll_lab;` — read view만 만들고 커밋하지 않음 |
| Churn | 단일 행 autocommit UPDATE 30,000개(`v=v+1, k=(k+1)%1000` — 인덱스 컬럼 변경) + 단일 행 DELETE 5,000개 + 같은 PK re-INSERT 5,000개 |
| 지연 측정 | 문장별 30~50회 중앙값(median)/p95, 별도 연결(autocommit) |
| 측정 SQL | `SELECT v FROM hll_lab WHERE id=?`(pk), `SELECT COUNT(*) FROM hll_lab WHERE k=?`(idx range), `SELECT SUM(v) FROM hll_lab`(full scan) |

> Churn은 빠르게 돌리려고 세션에서 `sync_binlog=0`, `innodb_flush_log_at_trx_commit=2`로 두었다가 측정 전에 원복했다. MVCC·purge 동작 자체는 이 값과 무관하다.

### 3.2 HLL에 쌓이는 단위 — 행이 아니라 트랜잭션

| 시점 | 트랜잭션 수 | HLL | `Purge done for trx's n:o <` |
|---|---|---|---|
| 적재 직후(대기) | — | 16 | 265,514 |
| 단일 행 UPDATE 5,000개 | 5,000 | **5,000** | 265,517 (멈춤) |
| 단일 행 UPDATE 10,000개 | 10,000 | **10,000** | 265,517 |
| 단일 행 UPDATE 30,000개 | 30,000 | **30,002** | 265,517 |
| 단일 행 DELETE 5,000개 | +5,000 | **35,002** | 265,517 |
| 같은 PK 재-INSERT 5,000개 | +5,000 | **40,002** | 265,517 |
| long trx 커밋 전 5회 UPDATE(`innodb_max_purge_lag` 시험) | +5 | **40,007** | 265,517 |

- HLL은 **트랜잭션 1개당 정확히 1씩** 늘었다. 3,000행을 고친 한 문장도 +1이었다(별도 실행: 20라운드×3,000행 UPDATE 20트랜잭션에서 HLL 14→34).
- 같은 PK를 다시 INSERT한 5,000건도 HLL을 +5,000 올렸다. 공식 설명("INSERT undo는 history list에 남지 않는다")과 다른 관찰인데, DELETE로 delete-marked가 된 PK 레코드를 INSERT가 **재사용**하는 경로에서는 옛 버전 정리(update-type) undo가 생기는 것으로 보인다. 어느 쪽이든 **HLL을 '행 버전 수'로 해석하면 안 된다**는 결론은 같다.
- `trx_counter`는 265,517 → 345,520으로 80,003이 늘었다(단일 행 트랜잭션 하나가 id를 2개 소비하는 계산 방식 때문 — 40,000여 트랜잭션에 80,000). 중간에 멈춘 `Purge done`과의 간격이 곧 purge lag다.

별도 실행(`e15_longwrite.py`)에서 **커밋하지 않은** 40,000행 UPDATE 트랜잭션 동안 HLL은 **5 그대로**였다. 커밋한 순간 +1(6→7)이 됐다. 즉 "HLL이 작다"가 "긴 트랜잭션이 없다"를 뜻하지는 않는다.

### 3.3 오래된 read view 1개 — HLL 40,002, 그리고 그 트랜잭션 자신의 SELECT

long trx를 열어 둔 채 churn을 돌리는 동안, **그 long trx의 스냅샷 스캔**(`SELECT SUM(v) FROM hll_lab`)이 점점 느려졌다.

| churn 진행 | HLL | 그 long trx의 스냅샷 스캔 |
|---|---|---|
| 없음(기준) | 16 | **4.78 ms** |
| UPDATE 10,000건 | 10,000 | **10.6 ms** |
| UPDATE 20,000건 | 20,000 | **14.7 ms** |
| UPDATE 30,000건 | 30,002 | **18.1 ms** |
| DELETE+재삽입 후(HLL 40,002) | 40,002 | **23.98 ms** (p95 24.68) |

- 같은 60,000행을 읽는데 **4.78ms → 23.98ms, 약 5배**다. 각 행이 churn에서 1번 바뀌었을 뿐인데 이만큼 오른다. 같은 행이 여러 번 UPDATE되는 운영 테이블이면 undo 체인이 길어져 더 나빠진다.
- 스캔이 읽는 행 수(`Innodb_rows_read` 60,000)는 그대로다. **행 수가 아니라 행마다 undo를 거슬러 올라가는 비용**이 늘어난 것이다.
- 실무에서 "오래 열린 배치·리포트 트랜잭션" 하나가 점점 느려지며, 결국 끝나지 못하는 형태로 나타나는 것이 이 경로다.

### 3.4 신규 짧은 SELECT는 얼마나 느려지나 — 기대와 다른 실측

HLL 40,002, purge가 2초간 그대로 멈춘 상태에서 **다른 세션(autocommit)의 짧은 SELECT**를 쟀다.

| 쿼리 | clean (HLL 16) | blocked (HLL 40,002) | 차이 |
|---|---|---|---|
| pk lookup (`WHERE id=?`) | 0.04 ms | 0.04 ms | 없음 |
| idx range (`WHERE k=?`, 60행) | 0.05 ms | 0.07 ms | 없음(노이즈) |
| full scan (`SUM(v)`, 60,000행) | 4.78 ms | **5.22 ms** | 약 1.1배 |
| `Innodb_rows_read` (1회 스캔) | 60,000 | 60,000 | 그대로 |

**기대(H3의 앞부분)대로, 짧은 신규 SELECT는 HLL 4만에서도 거의 영향이 없었다.** 이유는 2.3절 그대로다. 새 view의 `low_limit_id`는 현재를 가리키고, 모든 churn 트랜잭션은 view 생성 **전**에 커밋됐다. 새 SELECT는 각 행의 최신 커밋 버전(`DB_TRX_ID`가 view보다 작음)을 바로 읽고 끝난다. undo 체인을 타지 않는다.

이 결과는 "HLL이 크면 모든 SELECT가 느려진다"는 통념을 반박한다. **HLL 자체가 아니라 (A) 오래된 view를 쥔 쪽의 SELECT, 또는 (B) 아래 3.5절의 커밋 전 write 트랜잭션이 SELECT를 느리게 하는 것이다.** 다만 이 랩은 60,000행 전체가 128MiB 버퍼 풀에 들어가는 규모이고 undo도 2×32MiB였다. HLL이 수백만이 되어 undo가 버퍼 풀보다 커지고 페이지가 밀려나는 규모의 효과는 여기서 재현하지 못했다.

### 3.5 커밋 전 긴 write 트랜잭션 — 신규 SELECT가 4.9배 느려진다

`e15_longwrite.py`: `BEGIN; UPDATE hll_lab SET v = v + 1;`(40,000행, 커밋 안 함) 한 뒤, 다른 세션에서 측정했다.

| 측정 | 커밋 전 baseline | 커밋 전 long write 존재 | 배수 |
|---|---|---|---|
| 신규 세션 full scan `SUM(v)` | 3.33 ms (p95 4.29) | **16.28 ms** (p95 16.61) | **4.9×** |
| 신규 세션 pk lookup | 0.06 ms | 0.04 ms | 없음 |
| 같은 트랜잭션 자신의 scan(자기 변경을 봄) | — | 3.30 ms | 없음 |
| HLL | 5 | 5 (변화 없음) | — |
| `INNODB_TRX` | — | `trx_id 141583, RUNNING, rows_modified 40000, lock_structs 497` | — |

- 40,000행이 전부 "미커밋 새 버전"이 되자, 다른 세션의 스캔은 **행마다 undo로 이전 커밋 버전을 재구성**해야 해서 3.33 → 16.28ms가 됐다. 같은 트랜잭션 자신은 자기 변경을 그대로 보므로 3.3ms로 빨랐다.
- 이 상태에서 HLL은 5에 머문다. **HLL만 보는 모니터링은 이 상황을 놓친다.** `INNODB_TRX`의 오래된 `trx_started`와 `trx_rows_modified`·`trx_lock_structs`를 같이 봐야 한다.
- `ROLLBACK`에 96.4ms, 이후 스캔은 3.21ms로 회복. 40,000행을 커밋한 경우 HLL은 6→7(+1)이었고, commit 자체는 48.8ms였다. (운영에서 수백만 행을 고친 트랜잭션의 롤백·purge는 그만큼 오래 걸린다 — 감으로 kill 하지 말고 비용을 먼저 계산해야 한다.)

### 3.6 delete-marked 레코드가 신규 SELECT를 느리게 하는가 — 이 규모에서는 아니다

`e14_deltest.py`: long trx를 열고 단일 행 DELETE 20,000개(HLL 20,002, purge 멈춤)를 한 뒤 신규 SELECT를 쟀다.

| 쿼리 | DELETE 전 | DELETE 후 (HLL 20,002) | `Handler_read_next` |
|---|---|---|---|
| `WHERE k=5` 커버링 카운트 | 0.07 ms | 0.05 ms | 60 → 40 (보이는 행만) |
| `WHERE k=5` 비커버링 합계 | 0.09 ms | 0.08 ms | 60 → 40 |
| full scan | 5.24 ms | 4.25 ms (살아 있는 행이 줄어듦) | — |

스캔은 delete-marked 항목을 지나가지만, 이 규모에서는 측정 가능한 저하가 없었다. purge가 커밋 후 실제로 지운 delete-marked 레코드는 `purge_del_mark_records` 지표로 **5,000건**(40k 실험) / 20k 실험에서도 20,000건 상당이었다 — 쌓이는 것은 맞지만, 그것이 짧은 SELECT 지연으로 바로 이어지지는 않는다. delete-marked 누적의 진짜 비용은 **공간(인덱스·undo)과 purge 작업량**이다.

### 3.7 `innodb_max_purge_lag` — 공식과 실측이 맞는다

HLL 40,002인 상태에서 다음을 설정하고 단일 행 UPDATE 5개를 돌렸다.

```sql
SET GLOBAL innodb_max_purge_lag = 5000;
SET GLOBAL innodb_max_purge_lag_delay = 500000;   -- µs (최대 10,000,000)
```

| 회차 | 단일 행 UPDATE 소요 |
|---|---|
| 1 | 15.3 ms |
| 2 | 102.0 ms |
| 3 | 86.0 ms |
| 4 | 98.8 ms |
| 5 | 115.2 ms |

MySQL 8.0 문서의 지연 공식은 다음과 같다(단위 µs, purge 배치 시작 시 계산, `innodb_max_purge_lag_delay`가 상한).

```text
(purge_lag / innodb_max_purge_lag − 0.9995) × 10000
```

이 값에 40,007과 5,000을 넣으면 `(8.0014 − 0.9995) × 10000 = 70,019 µs`다. 실험 중 `information_schema.INNODB_METRICS`의 `purge_dml_delay_usec`는 **70,018µs** 증가했다 — 공식과 사실상 일치한다. 문서 안내대로 쓰라고 하면 **DML이 70~115ms씩 멈춘다.** 기본값 `innodb_max_purge_lag=0`은 "제한 없음(지연 없음)"이라는 뜻이므로, 기본값에서는 이 지연이 생기지 않는다. **켤 거면 `innodb_max_purge_lag_delay`로 상한을 반드시 정해야 한다** (그러지 않으면 HLL이 크게 넘을 때 DML이 수 초~수십 초까지 지연될 수 있다).

### 3.8 long trx 커밋 후 purge drain

long trx를 커밋하면 purge가 곧바로 밀린 undo를 비운다(`e16_drain.py`, `e17_drain_sampler.py` — HLL 10,002 상태에서 커밋).

| 조건 | drain 시간 (HLL 10,002 → 0) |
|---|---|
| 일반 | **1.27 s** |
| 커밋과 동시에 다른 세션에서 `SELECT SUM(v)`를 50ms 간격으로 반복 | **0.89 s** |

- 초당 대략 8,000~11,000 undo log를 처리한다(이 랩의 4 vCPU·128MiB 버퍼 풀·로컬 디스크 기준). 40,000개 규모 실험에서도 `purge_undo_log_pages` 지표가 40,009 늘고, `purge_del_mark_records`가 5,016건 처리됐다.
- 커밋 직전까지 아무 일도 없던 서버가, 커밋 순간 purge worker 4개를 풀가동한다. 운영에서 수백만 undo log가 쌓였다면 이 순간의 I/O·CPU가 다른 쿼리에 부담이 된다. Azure 문서는 "HLL이 줄어들기 전에 shutdown·주요 업그레이드를 시작하지 말라"고 권한다.
- undo 테이블스페이스 파일(undo_001/002)은 이 랩에서 각 32MiB로 유지됐다. `innodb_undo_log_truncate=ON`(기본)은 undo를 다 비운 뒤 공간을 줄이는 역할을 하지만, **HLL이 밀려 있는 동안에는 줄지 않는다**.

---

## 4. 진단 SQL과 실제 출력

### 4.1 `SHOW ENGINE INNODB STATUS` — 30초 안에 보는 세 줄

```sql
SHOW ENGINE INNODB STATUS;
```

`TRANSACTIONS` 섹션에서 아래 세 줄만 먼저 본다(실측 출력).

```text
Trx id counter 345530
Purge done for trx's n:o < 265517 undo n:o < 0 state: running but idle
History list length 40007
```

읽는 법:
- `History list length` — 지금 쌓인 undo log 수(트랜잭션 단위). 수천을 넘고 계속 오르면 이상 징후, 수십만~수백만이면 장애 수준.
- `Trx id counter`와 `Purge done for trx's n:o <`의 간격 — purge가 얼마나 뒤처졌는지(purge lag). 정상이면 간격이 거의 없다.
- `state: running but idle` — worker가 처리할 일을 다 했지만 "긴 view 때문에 여기까지밖에 못 간다"는 뜻. 이 상태로 `Purge done` 수치가 고정돼 있으면 범인은 **가장 오래된 활성 read view**다.

### 4.2 `information_schema.INNODB_TRX` — 오래된 트랜잭션 찾기

```sql
SELECT trx_id,
       trx_state,
       trx_started,
       TIMESTAMPDIFF(SECOND, trx_started, NOW()) AS age_sec,
       trx_mysql_thread_id,
       trx_rows_modified,
       trx_rows_locked,
       trx_is_read_only,
       LEFT(COALESCE(trx_query, ''), 80) AS query
FROM information_schema.INNODB_TRX
WHERE trx_mysql_thread_id <> CONNECTION_ID()
ORDER BY trx_started
LIMIT 10;
```

이 랩에서 실제로 잡힌 두 가지 모습을 비교해 둔다.

| 상황 | `trx_id` | `trx_state` | `trx_rows_modified` | `trx_query` | 비고 |
|---|---|---|---|---|---|
| **REPEATABLE READ long read trx** (`BEGIN; SELECT;`) | `421513176860240` (주소형 큰 값) | RUNNING | **0** | `NULL`/빈값 | 데이터를 하나도 안 바꿨다. `SHOW ENGINE INNODB STATUS`의 세션 목록에도 안 보였다 |
| **커밋 전 long write trx** (`BEGIN; UPDATE 40,000행;`) | `141583` | RUNNING | **40000** | `NULL`/빈값 (statement가 안 돌고 있으니) | `trx_lock_structs=497` (행 잠금 있음) |

포인트:
- **`trx_query`가 비어 있어도 이상이 아니다.** 트랜잭션은 열어 두고 statement는 안 돌고 있으면 `INNODB_TRX`에 행은 있지만 query는 NULL이다. `ORDER BY trx_started`로 **가장 오래된 트랜잭션**을 찾고, `trx_rows_modified=0`이라도 RR read view를 쥐고 있으면 purge를 막는다.
- `trx_id`가 `421…` 형태의 큰 숫자면 **read-only 트랜잭션**(주소 기반 id)이다. 수정한 적 없는 조회 세션도 후보에서 빼지 말아야 한다.
- 8.0부터 `trx_started`로 경과 시간(`age_sec`)을 바로 계산할 수 있다.

### 4.3 `PROCESSLIST` / `performance_schema` — Sleep이어도 용의자다

```sql
-- COMMAND가 Sleep인데 TIME이 큰 세션 = 트랜잭션은 열려 있고 놀고 있는 커넥션
SELECT ID, USER, HOST, DB, COMMAND, TIME, STATE, LEFT(COALESCE(INFO, ''), 60) AS info
FROM information_schema.PROCESSLIST
WHERE COMMAND = 'Sleep' AND TIME > 300
ORDER BY TIME DESC;

-- 트랜잭션 id(= INNODB_TRX.trx_mysql_thread_id)와 세션 기준 스레드를 잇는다
SELECT t.PROCESSLIST_ID, t.PROCESSLIST_USER, t.PROCESSLIST_HOST,
       t.PROCESSLIST_COMMAND, t.PROCESSLIST_TIME, t.PROCESSLIST_STATE,
       LEFT(t.PROCESSLIST_INFO, 60) AS info
FROM performance_schema.threads t
WHERE t.PROCESSLIST_ID IS NOT NULL
ORDER BY t.PROCESSLIST_TIME DESC
LIMIT 20;
```

이 랩에서 long read trx의 세션은 `COMMAND='Sleep'`, `TIME=0`(막 시작한 지 0초), `INFO=NULL`로 나타났다. 한참 전에 시작했으면 `TIME`이 그만큼 커진다. `information_schema.INNODB_TRX.trx_mysql_thread_id` ↔ `PROCESSLIST.ID`로 이어서 **누가 언제 시작한 세션인지**를 확인한다.

### 4.4 `information_schema.INNODB_METRICS` — purge가 얼마나 일했는가

일부 purge 관련 카운터는 기본으로 꺼져 있을 수 있어 먼저 켠다.

```sql
SET GLOBAL innodb_monitor_enable = 'module_purge';
SET GLOBAL innodb_monitor_enable = 'trx_rseg_history_len';

SELECT NAME, COUNT, COMMENT
FROM information_schema.INNODB_METRICS
WHERE NAME IN ('trx_rseg_history_len', 'purge_invoked', 'purge_undo_log_pages',
               'purge_del_mark_records', 'purge_dml_delay_usec', 'purge_stop_count');
```

이 랩에서 읽은 값:

| 지표 | 의미 | 실측 예 |
|---|---|---|
| `trx_rseg_history_len` | HLL과 같은 값 | 40,002 → 커밋 후 0 |
| `purge_invoked` | purge가 돈 횟수 | 4만 규모 drain에서 +235 |
| `purge_del_mark_records` | 지운 delete-marked 레코드 수 | +5,016 |
| `purge_undo_log_pages` | purge가 처리한 undo 페이지(지표 이름 기준) | +40,009 |
| `purge_dml_delay_usec` | purge lag 지연으로 DML이 멈춘 시간 | `innodb_max_purge_lag` 시험에서 +70,018µs |

`trx_rseg_history_len`은 Prometheus exporter·Performance Insights·CloudWatch(Aurora `RollbackSegmentHistoryListLength`)에서 시계열로 수집해 **평소 p99 대비 5~10배**를 1차 알람으로 잡는 것이 현실적이다.

### 4.5 undo 테이블스페이스 크기와 purge 격차

```sql
SELECT NAME, SPACE_TYPE, ROUND(FILE_SIZE / 1048576) AS file_mb,
       ROUND(ALLOCATED_SIZE / 1048576) AS alloc_mb
FROM information_schema.INNODB_TABLESPACES
WHERE SPACE_TYPE = 'Undo';

SELECT FILE_ID, FILE_NAME, FILE_TYPE,
       ROUND(TOTAL_EXTENTS * EXTENT_SIZE / 1048576, 1) AS mb
FROM information_schema.FILES
WHERE FILE_TYPE = 'UNDO LOG';
```

이 랩에서는 `innodb_undo_001`·`innodb_undo_002`가 각 32MiB로 잡혔다. **HLL이 밀려 있는 동안 undo 파일은 줄지 않는다.** `History list length`가 큰데 undo 파일 크기도 커져 있다면 이미 공간을 쓰고 있다는 신호다.

### 4.6 5분 진단 순서

1. `SHOW ENGINE INNODB STATUS` → `History list length`, `Trx id counter` vs `Purge done` 간격 확인
2. `INNODB_TRX` → `ORDER BY trx_started`로 가장 오래된 트랜잭션 3개 확인(rows_modified, lock_structs, trx_id 형태)
3. `PROCESSLIST`/`performance_schema.threads` → `trx_mysql_thread_id`로 커넥션·앱·호스트 특정
4. `INNODB_METRICS` → `purge_dml_delay_usec`·`purge_del_mark_records` 추이로 throttle 여부 확인
5. undo 테이블스페이스 크기 + 최근 DML 패턴(대량 UPDATE/DELETE 배치) 확인
6. **kill 여부 판단** — long write 트랜잭션이면 롤백 비용(수정 행 수 × undo)을 먼저 계산. read-only면 롤백 비용은 사실상 없으므로 우선 종료

---

## 5. 실무 대응과 예방 체크리스트

### 5.1 장애 중 즉시 조치

1. **가장 오래된 트랜잭션의 정체를 확인한다** — 4.2~4.3절 쿼리. `trx_rows_modified=0`인 read-only 트랜잭션이면 만료된 read view를 쥔 조회 세션일 가능성이 크다.
2. **종료는 신중히** — read-only 트랜잭션은 `KILL <processlist_id>;`로 정리하면 purge가 곧바로 따라온다(실측: 10,002 undo log를 0.9~1.3초에 소화). 반대로 수정 행이 큰 write 트랜잭션은 `KILL` 시 롤백 시간이 길 수 있으니(랩 40,000행 rollback 96.4ms는 로컬 디스크·128MiB 풀 기준) 먼저 `trx_rows_modified`와 지속 시간을 보고 판단한다.
3. **바로 purge를 재촉하지 않는다** — `innodb_max_purge_lag`를 낮추면 DML만 더 느려진다. purge는 따로 멈춰 있지 않으며, view가 풀리면 스스로 몰아서 비운다.
4. **shutdown·대형 DDL·백업은 HLL이 줄어든 뒤에** 한다(Azure/AWS 문서 공통 권고).

### 5.2 애플리케이션·쿼리

- **SELECT 후 트랜잭션을 즉시 닫는다.** `autocommit=0`에서 조회만 하고 COMMIT/ROLLBACK을 하지 않으면(Reference Manual 17.8.9의 대표 사례) RR read view가 그대로 남는다. 애플리케이션 풀에서 "커넥션 반환 시 커밋"을 보장한다.
- **ORM의 open-in-view / session lazy hold를 확인한다.** 요청 한 번 동안 세션을 열어 두는 패턴은 read view 수명을 요청 처리 시간만큼 늘린다. 조회 전용 트랜잭션은 빨리 닫는다.
- **배치 대량 UPDATE/DELETE는 청크 + 커밋 단위로 나눈다.** 큰 트랜잭션 자체가 undo를 키우고 purge worker를 오래 붙잡는다. 대량 삭제는 `DROP PARTITION`·테이블 교체가 가능한지 먼저 검토한다(undo 자체를 만들지 않는다).
- **리포트·통계성 SELECT에 `max_execution_time`을 건다**(MySQL 8.0 SELECT/system var, ms). 한 문장이 무한히 도는 것을 막는다.
- **활성 long transaction을 주기적으로 잡는다** — 대시보드에서 `INNODB_TRX`의 `age_sec` 최댓값을 알람으로 둔다.

### 5.3 Read-Only Long Query 분리

- **가장 효과 큰 선택: 격리 수준을 READ COMMITTED로.** RC는 **문장마다** read view를 만들고 문장이 끝나면 버린다. 긴 트랜잭션이 있어도 오래된 view가 남지 않아 purge를 덜 막는다. Percona·AWS 글 모두 HLL 문제의 완화책으로 RC 전환을 언급한다. 다만 RC는 문장 간 일관성이 달라지므로(같은 트랜잭션 안에서도 후속 SELECT가 새 커밋을 본다) 애플리케이션의 가정을 검토한다.
- **리포트는 리플리카·분석 인스턴스로 보낸다.** 읽기 전용 복제본에서는 purge 정체가 서비스 쪽에 영향을 덜 준다(AWS는 read replica의 long transaction도 확인하라고 경고). `mysqldump --single-transaction`도 긴 read view를 만든다 — 운영 DML이 몰리는 시간에는 피하거나 리플리카에서 돌린다.
- **`START TRANSACTION READ ONLY`는 만능이 아니다.** RR에서는 read view를 여전히 만든다. 읽기 전용 트랜잭션에 격리 수준 RC를 같이 쓰거나(`SET TRANSACTION ISOLATION LEVEL READ COMMITTED; START TRANSACTION READ ONLY;`), 스냅샷이 필요 없는 조회는 그냥 autocommit으로 한 문장씩 던진다.
- **세션 타임아웃** — `wait_timeout`/`interactive_timeout`으로 잊힌 유휴 커넥션을 정리하고, 애플리케이션 레벨 트랜잭션 타임아웃(예: Aurora MySQL transaction timeout, 또는 앱 타임아웃)을 둔다. `wait_timeout`은 **Sleep 상태 커넥션**을 대상으로 하므로 열려 있는 트랜잭션은 별도로 잡아야 한다(5.2절 마지막 항목).

### 5.4 파라미터 정리

| 변수 | 기본값 | 이 랩에서 본 것 / 권장 |
|---|---|---|
| `innodb_max_purge_lag` | 0(제한 없음) | 켜면 `(lag/max − 0.9995)×10000 µs` 만큼 DML 지연. 실측: 40,007 HLL·max 5,000에서 단건 UPDATE 86~115ms. **기본은 0** — 켤 거면 아래와 함께 |
| `innodb_max_purge_lag_delay` | 0 | 지연 상한(µs, 최대 10,000,000). 반드시 유한값. 예: 1,000,000(1초) |
| `innodb_purge_threads` | 4 | 기본 4 유지가 무난. DML이 한 테이블에 몰릴 때 worker 재분배·경합은 문서 참고. 너무 많이 늘리면 user 스레드와 경합 |
| `innodb_purge_batch_size` | 300 | worker가 한 번에 처리하는 undo log(배치) 크기 |
| `innodb_rollback_segments` | 128 | 이 랩 128. 8.0 기본값 유지가 일반적 |
| `innodb_undo_log_truncate` | ON | undo 파일이 일정 크기를 넘으면 회수 시도(HLL이 비워진 뒤에) |
| `innodb_undo_tablespaces` | 2 | 최소 2개(truncate가 한 개를 쓰는 동안 다른 하나를 쓴다) |
| `innodb_purge_rseg_truncate_frequency` | 128 | rseg truncate 주기 |
| `transaction_isolation` | REPEATABLE-READ | 리포트·긴 조회 세션만 READ-COMMITTED를 고려 |

```sql
-- purge lag 지연 시험 예 (상한 반드시 지정)
SET GLOBAL innodb_max_purge_lag = 5000;
SET GLOBAL innodb_max_purge_lag_delay = 500000;   -- 0.5초 상한

-- 원복
SET GLOBAL innodb_max_purge_lag = 0;
SET GLOBAL innodb_max_purge_lag_delay = 0;

-- 리포트 세션 예
SET SESSION transaction_isolation = 'READ COMMITTED';
SET SESSION max_execution_time = 30000;          -- 30초
```

### 5.5 모니터링

- **`trx_rseg_history_len`(HLL) 시계열** — 평소 p99/최근 7일 최대값 대비 배수로 알람. 절대 임계값보다 **기울기**(5분 내 +10만 등)가 빨리 알려 준다.
- **가장 오래된 트랜잭션 age** — `MAX(TIMESTAMPDIFF(SECOND, trx_started, NOW()))`. 예: 300초.
- **purge lag gap** — `Trx id counter − Purge done for trx's n:o`.
- **undo 테이블스페이스 크기** 및 `innodb_purge_dml_delay` 관련 지표(`purge_dml_delay_usec`).
- **shutdown 전 확인** — 배포·업그레이드 체크리스트에 "HLL 정상 범위 확인" 한 줄을 넣는다.

### 5.6 체크리스트

**진단**
- [ ] `SHOW ENGINE INNODB STATUS`에서 `History list length`, `Trx id counter`, `Purge done for trx's n:o <`를 함께 기록했다.
- [ ] `INNODB_TRX`를 `trx_started` 오름차순으로 조회해 가장 오래된 트랜잭션의 `trx_rows_modified`, `trx_id` 형태(주소형이면 read-only), `trx_mysql_thread_id`를 확인했다.
- [ ] `PROCESSLIST`/`performance_schema.threads`로 세션·호스트·앱을 특정했다(Sleep·`INFO=NULL`도 후보).
- [ ] `INNODB_METRICS`(module_purge)로 `purge_del_mark_records`, `purge_dml_delay_usec`, `purge_undo_log_pages` 추이를 확인했다.
- [ ] undo 테이블스페이스 크기(`INNODB_TABLESPACES` SPACE_TYPE='Undo' / `FILES` UNDO LOG)를 확인했다.
- [ ] HLL이 크지 않아도 커밋 전 long write 트랜잭션(문제 아님)이 있는지 `INNODB_TRX.trx_rows_modified`로 확인했다.

**조치**
- [ ] read-only long trx는 kill 비용이 없으므로 우선 정리했다.
- [ ] write long trx는 `trx_rows_modified`로 롤백 비용을 가늠한 뒤 kill 여부를 결정했다.
- [ ] kill 후 HLL 감소와 `Purge done` 전진을 확인했다(10,000 undo log → 0.9~1.3초 수준, 대규모는 더 오래).
- [ ] HLL이 줄기 전에는 shutdown·대형 DDL·백업을 시작하지 않았다.

**예방**
- [ ] `autocommit=0` 세션이 조회 후 커밋/롤백을 안 하는 경로가 없는지 점검했다.
- [ ] ORM의 open-in-view/긴 세션 유지 패턴을 확인했다.
- [ ] 리포트·통계 조회는 READ COMMITTED 또는 리플리카로 분리했고 `max_execution_time`을 걸었다.
- [ ] `mysqldump --single-transaction` 같은 장시간 스냅샷 작업 시간대를 확인했다.
- [ ] 배치 UPDATE/DELETE는 청크+커밋 단위로 나눴고, 가능한 대량 삭제는 파티션 DROP/테이블 교체를 검토했다.
- [ ] `innodb_max_purge_lag`를 켰다면 `innodb_max_purge_lag_delay` 상한을 함께 정했다.
- [ ] HLL·long trx age·purge lag 알람을 시계열 모니터링에 등록했다.

---

## 6. 정리 — HLL은 원인이 아니라 결과다

- **HLL은 트랜잭션(undo log) 단위로 쌓인다.** 단일 행 UPDATE 30,000개 → HLL 30,000, 3,000행 UPDATE 한 트랜잭션 → +1, 커밋 전 트랜잭션 → HLL 변화 없음. HLL 40,002를 만들어도 신규 짧은 SELECT는 4.78ms → 5.22ms로 거의 그대로였다.
- **정말 느려지는 것은 두 곳이다.** (A) 오래된 read view를 쥔 트랜잭션 자신의 스캔: churn 0 → 30,000 update에서 4.78ms → 23.98ms(약 5배, undo 체인 재구성). (B) 커밋 전 40,000행 long write 트랜잭션 1개: 다른 세션의 스캔이 3.33ms → 16.28ms(4.9배). (B)는 HLL을 1도 올리지 않으므로 `INNODB_TRX`로만 잡힌다.
- **purge는 전역이고 trx_no 오름차순**이다. long read trx 하나가 `Purge done for trx's n:o <`를 한 지점에 묶어 두면, 그 뒤 모든 테이블의 undo가 못 지워진다. `Trx id counter`와의 간격이 그 정체량이다.
- **purge lag의 직접 비용은 DML이다.** `innodb_max_purge_lag=5000`에서 HLL 40,007일 때 단건 UPDATE가 86~115ms 걸렸고, `purge_dml_delay_usec` 증가분 **70,018µs**는 문서 공식 `(lag/max − 0.9995)×10000` = 70,019µs와 일치했다. 기본값 0에서는 이 지연이 없다.
- **대응의 핵심은 HLL을 낮추는 튜닝이 아니라 long transaction을 없애는 것**이다. 오래된 view를 쥔 세션을 찾아 닫고(필요하면 READ COMMITTED, 리플리카 분리, `max_execution_time`), 커밋 안 한 write 트랜잭션을 만들지 않는다. 그리고 HLL이 줄기 전에는 shutdown·업그레이드·대형 DDL을 하지 않는다.

---

*추천 블로그 제목 (네이버/티스토리용)*
1. `InnoDB History List Length 폭증과 Undo Purge 지연 — Long Transaction 1개가 전체 SELECT를 느리게 만드는 구조 (MySQL 8.0 실측)`
2. `MySQL History list length가 400만이면 무슨 일이? — 오래된 Read View·긴 Write 트랜잭션이 SELECT를 느리게 하는 원리와 진단 SQL`

*추천 태그*: `MySQL, InnoDB, History_list_length, Undo, Purge, MVCC, Long_transaction, DBA, 튜닝, 장애대응`

---

> 이 내용을 포함해 실무 치트시트로 정리한 전자책 시리즈도 준비해 두었습니다.
