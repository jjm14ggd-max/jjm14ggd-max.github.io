---
title: "수천만 건 테이블 DELETE와 DDL, 서비스 안 멈추고 처리하는 법 (InnoDB Purge · 청크 삭제 · 파티션 DROP)"
date: 2026-12-11
series: "연구노트 03 · MySQL/PostgreSQL"
tags: [MySQL, PostgreSQL, InnoDB, 파티셔닝, 무중단 배포, DDL]
summary: "3천만 건 DELETE의 진짜 비용은 실행 시간이 아니라 undo·purge·복제 지연이고, DDL의 진짜 위험은 알고리즘이 아니라 메타데이터 락 대기열이다. 파티션 드롭, PK 워터마크 청크 삭제, VACUUM·autovacuum 튜닝, Online DDL 선택표, lock_timeout 전략과 중단 기준표."
source: 2026-12-11_무중단-ddl-대용량-삭제-아키텍처.md
---

> **연구노트 03 · MySQL 8.0 InnoDB / PostgreSQL 16 · 대용량 삭제와 스키마 변경**
> 환경: MySQL 8.0 (InnoDB), PostgreSQL 16.2, 소규모 재현은 [db-doctor](https://github.com/jjm14ggd-max/db-doctor) 통합 픽스처(20,000행) 사용
> 읽은 것: MySQL 8.0 Reference(InnoDB MVCC·Purge Thread·Online DDL·Partitioning), PostgreSQL 문서(VACUUM, Explicit Locking, Partitioning), `db-doctor` 실측 리포트
> 결론부터: 3천만 건 DELETE는 **"잘 지우는" 문제가 아니라 "지우지 않아도 되게 만드는" 문제**였고, DDL은 **"빠르게 하는" 문제가 아니라 "락을 오래 잡지 않는" 문제**였다.

---

## 1. 두 사고는 같은 자리에서 난다

보관 기간이 지난 로그가 3,000만 건 쌓였다. 그리고 같은 주에 그 테이블에 컬럼 하나를 추가하는 배포가 잡혀 있다. 두 작업 모두 "한 번 돌리면 끝"처럼 보이지만, 실제로는 서로 다른 방식으로 같은 곳을 때린다.

- **DELETE 3,000만 건을 한 문장으로** → 실행은 40분, 그동안 잡은 행 락이 다른 세션을 막고, 롤백을 결정하면 삭제보다 오래 걸린다. 복제는 그 한 트랜잭션이 끝날 때까지 지연된다.
- **ALTER TABLE 한 문장** → 앞에 있는 긴 `SELECT` 하나가 메타데이터 락(MDL)을 쥐고 있으면 ALTER가 대기하고, ALTER 뒤에 도착한 모든 쿼리가 같이 대기한다. 0.1초짜리 변경이 서비스 정지 3분이 된다.

겉보기에는 다른 문제다. 그런데 원인은 같다. **"한 문장이 오래 잡고 있는 것"이 문제다.** 지우는 일이든 구조를 바꾸는 일이든, 오래 잡는 순간 뒤에 있는 모든 것이 멈춘다.

이 글은 그 두 가지를 각각의 엔진 동작부터 풀어서, 실제로 서비스가 안 멈추는 절차로 정리한 기록이다.

{{diagram:assets/diagrams/03-online-ddl-flow.svg|그림 1. 이 글의 두 원칙 — 5만 건씩 끊어 커밋하는 삭제 루프와, DDL이 세우는 MDL 대기열.}}

---

## 2. InnoDB에서 DELETE는 삭제가 아니다

먼저 오해를 하나 없애야 한다. MySQL에서 `DELETE`는 행을 지우지 않는다.

1. 행에 **delete-mark**를 찍는다. (실제 삭제 표시)
2. 그 변경의 **undo 레코드**를 만든다. (롤백과 MVCC를 위해)
3. 세컨더리 인덱스는 **바로 지우지 않는다.**
4. 나중에 **purge 스레드**가 "아무도 그 옛 버전을 볼 필요가 없을 때" 실제로 치운다.

그래서 `DELETE`의 비용은 세 단계로 나뉜다.

| 단계 | 누가 | 언제 | 비용 |
|---|---|---|---|
| 1. 실행 | 사용자 세션 | 지금 | 행마다 undo + binlog + 락. 트랜잭션이 크면 undo·binlog가 폭증 |
| 2. purge | 백그라운드 스레드 | 나중 | undo를 읽어 인덱스에서 실제 제거. **따라가지 못하면 밀린다** |
| 3. 공간 회수 | InnoDB | purge 후 | 파일 안에서 재사용. **OS에 돌려주지는 않는다** |

2단계가 밀리는 상태를 숫자로 보여주는 게 **History List Length(HLL)**다. "아직 purge가 치우지 못한 undo 레코드 수"이고, `SHOW ENGINE INNODB STATUS`의 `History list length`, 또는 `INFORMATION_SCHEMA.INNODB_METRICS`의 `trx_rseg_history_len`으로 본다.

```sql
SELECT NAME, COUNT
FROM   INFORMATION_SCHEMA.INNODB_METRICS
WHERE  NAME IN ('trx_rseg_history_len', 'trx_undo_recs', 'purge_del_mark_records');
```

HLL이 커지는 이유는 딱 두 가지다.

1. **지금 purge가 못 따라간다** — 한 번에 너무 많이 지웠다. purge 스레드는 정해진 배치만큼씩 처리한다.
2. **아무도 못 지우게 붙잡고 있다** — 오래 열린 트랜잭션(REPEATABLE READ), 복제 지연, 백업 스냅샷이 "그 시점 이후의 버전은 아직 필요하다"고 말하고 있다.

2번이 실무에서 더 흔하고 더 고약하다. 지운 양을 줄여도, 어딘가에서 30분짜리 트랜잭션이 열려 있으면 purge는 30분 전에서 멈춰 있다. 그래서 대량 삭제 작업의 첫 단계는 "지우기"가 아니라 **"누가 스냅샷을 쥐고 있는지 확인"**이다.

> purge가 밀리면 `innodb_max_purge_lag`로 DML을 스스로 느리게 만들 수 있다. 하지만 이건 안전장치이지 해결책이 아니다. `innodb_purge_threads`를 늘리고, 청크로 나누고, 롱 트랜잭션을 없애는 게 먼저다.

그리고 잊기 쉬운 것. **파일은 안 줄어든다.** 100GB 테이블에서 90GB를 지워도 `ibd` 파일은 100GB 근처에 머문다. InnoDB는 그 공간을 새 행에 재사용할 뿐이다. 디스크를 실제로 돌려받으려면 테이블 재구축(`OPTIMIZE TABLE`, 또는 `ALTER TABLE ... ENGINE=InnoDB`)이 필요하고, 그건 또 다른 종류의 무중단 작업이다.

---

## 3. PostgreSQL에서는 같은 일이 다르게 보인다

PostgreSQL은 undo를 따로 두지 않는다. `DELETE`는 테이블 안의 튜플에 **dead 표시**를 하고, 그 공간은 **VACUUM**이 회수한다. 즉 "지운 자리"가 원래 테이블 안에 남는다.

그래서 대량 삭제 후의 증상이 MySQL과 다르다. 파일은 안 줄어드는 건 같지만, **테이블이 부푼 것처럼 보인다.** 실제로 부푼 게 맞다. 이걸 앞 글의 도구로 작은 규모에서 재현해 봤다.

`db-doctor` 통합 테스트 픽스처는 20,000행 테이블을 만들고, **삭제 전에** `REPEATABLE READ`로 트랜잭션을 하나 열어 둔 다음, 75%(15,000행)를 지우고 `VACUUM (ANALYZE)`를 돌린다. 결과는 이랬다.

| 항목 | 값 |
|---|---|
| 라이브 행 | 10,000 |
| 데드 행 | **15,000 (60%)** |
| 힙 페이지 | 667 |
| 평균 행 폭으로 계산한 기대 페이지 | 157 |
| **Bloat** | **76.4%** |
| 회수 가능 공간 | 4.0 MB |
| 점수 | 16/100 (F) |

VACUUM을 돌렸는데도 데드 15,000행이 남았다. 이유는 행 수가 아니라 **holder 트랜잭션**이다. 그 세션이 잡은 스냅샷보다 나중에 죽은 튜플은, 그 스냅샷이 살아 있는 한 아무도 못 지운다. PostgreSQL에서 이 경계를 **xmin horizon**이라고 부른다.

xmin horizon을 붙잡는 범인은 네 가지다.

| 범인 | 확인하는 곳 |
|---|---|
| 오래 열린 트랜잭션 (`idle in transaction` 포함) | `pg_stat_activity.backend_xmin`, `xact_start` |
| 준비된 트랜잭션(2PC) | `pg_prepared_xacts` |
| 복제 슬롯 | `pg_replication_slots.xmin` / `catalog_xmin` |
| 스탠바이 피드백 | `pg_stat_replication.backend_xmin` |

즉 PostgreSQL에서 "삭제 후 bloat"는 **버그가 아니라 정상 동작**이고, 해결책은 DELETE를 다시 하는 게 아니라 **horizon을 비우고 VACUUM이 지나가게 하는 것**이다. 이 구분이 없으면 "지웠는데 왜 안 줄어"에서 몇 시간을 쓴다.

### VACUUM이 지나가게 만드는 설정

horizon을 비웠으면 그다음은 autovacuum이 실제로 그 테이블을 찾아가게 만드는 일이다. 기본값은 큰 테이블에 너무 느슨하다.

| 파라미터 | 기본값 | 의미 | 큰 테이블에서 |
|---|---|---|---|
| `autovacuum_vacuum_threshold` | 50행 | 이만큼은 무조건 | 거의 무의미 |
| `autovacuum_vacuum_scale_factor` | 0.2 (20%) | 전체의 20%가 죽어야 발동 | 3,000만 행이면 **600만 행**이 쌓여야 시작 |
| `autovacuum_analyze_scale_factor` | 0.1 | ANALYZE 발동 기준 | 통계가 늦게 갱신된다 |
| `autovacuum_max_workers` | 3 | 동시 워커 | 테이블이 많으면 순번을 기다린다 |
| `autovacuum_vacuum_cost_limit` | 200 | 한 번에 쓰는 I/O 예산 | 낮으면 느리게 조금씩 |
| `autovacuum_vacuum_cost_delay` | 2ms (12+) | 예산 소진 후 쉬는 시간 | 20ms였던 이전 버전보다 빠르다 |

그래서 큰 테이블은 **테이블 단위로** 기준을 낮춘다. 전체 설정을 바꾸면 작은 테이블까지 과하게 돌기 때문이다.

```sql
ALTER TABLE app.access_log SET (
    autovacuum_vacuum_scale_factor  = 0.02,   -- 2%
    autovacuum_vacuum_threshold     = 1000,
    autovacuum_analyze_scale_factor = 0.01,
    autovacuum_vacuum_cost_limit    = 2000
);

-- 잘 돌고 있는지 확인: 제거된 튜플 수와 마지막 실행 시각
SELECT relname, n_live_tup, n_dead_tup, last_vacuum, last_autovacuum
FROM   pg_stat_user_tables
ORDER  BY n_dead_tup DESC
LIMIT  10;

VACUUM (VERBOSE, ANALYZE) app.access_log;   -- tuples removed 로 실제 회수량 확인
```

주의할 점 네 가지.

- **`VACUUM`은 트랜잭션 안에서 못 돈다.** 청크 삭제 루프 중간에 넣으려면 커밋 뒤에 별도 연결로 실행해야 한다.
- **`VACUUM FULL`은 `ACCESS EXCLUSIVE`를 잡고 테이블을 다시 쓴다.** 서비스 중에는 사실상 불가능하다. 공간을 OS에 돌려줘야 한다면 `pg_repack`(짧은 락 두 번)을 쓴다.
- **삭제 직후의 VACUUM은 헛수고일 수 있다.** horizon을 잡고 있는 트랜잭션이 남아 있으면 아무것도 못 지우고 끝난다. 순서는 항상 **horizon 정리 → VACUUM → 재구축 판단**이다.
- **래프라운드는 삭제와 다른 문제다.** `age(datfrozenxid)`가 2억 건(`autovacuum_freeze_max_age` 기본값)에 가까워지면 autovacuum이 freeze를 위해 강제로 돈다. 대량 삭제로 `n_dead_tup`만 보다가 이 숫자를 놓치면, 어느 날 갑자기 쓰기가 멈춘다. 모니터링 목록에 반드시 넣는다.

---

## 4. 원칙 1 — 지우지 않아도 되게 만든다 (파티션)

로그·이력·감사 테이블의 기간 삭제는 DELETE로 풀 문제가 아니다. **파티션을 드롭**하면 된다.

| | 3,000만 건 DELETE | 파티션 DROP/TRUNCATE |
|---|---|---|
| 실행 시간 | 행 수에 비례 (수십 분) | 메타데이터 작업 (초) |
| undo / binlog | 행마다 생성 | 거의 없음 |
| 락 | 행 락 다수, 경합 시 대기 | 짧은 MDL |
| purge / vacuum 부담 | 큼 (HLL 폭증, 데드 튜플) | 없음 |
| 복제 지연 | 큰 트랜잭션 하나가 그대로 전파 | 작음 |
| 실패 시 되돌리기 | 롤백이 삭제보다 오래 걸릴 수 있음 | 드롭한 파티션은 되돌릴 수 없음 |

마지막 줄이 유일한 위험이다. 그래서 순서가 중요하다: **먼저 검증하고, 그다음 드롭.**

MySQL 쪽 제약은 미리 알고 설계해야 한다.

- 파티셔닝 키가 **모든 유니크 키(PK 포함)에 들어가야** 한다. `id` PK만 있고 `created_at`으로 파티션하려면 PK를 `(id, created_at)`으로 바꿔야 한다.
- 파티션 테이블에는 **외래 키를 걸 수 없다.**
- 파티션 수 상한이 있다(8.0 기준 8,192개). 일 단위로 쪼개면 3년 치가 1,095개다. 월 단위가 무난하다.
- `EXCHANGE PARTITION`으로 파티션을 일반 테이블과 맞바꿀 수 있다(구조가 같아야 함). 오래된 데이터를 별도 테이블로 빼서 보관할 때 쓴다.

PostgreSQL은 선언적 파티셔닝을 쓴다.

- `DETACH PARTITION CONCURRENTLY` (14+) — 부모에 긴 `ACCESS EXCLUSIVE`를 잡지 않고 분리한다.
- `DROP TABLE 파티션`은 부모에 짧게 `ACCESS EXCLUSIVE`를 잡는다. 순식간이지만 **그 순간의 새 쿼리는 대기**한다. 트래픽이 몰리는 시각은 피한다.
- `ATTACH`는 부모에 `SHARE UPDATE EXCLUSIVE`, 붙이는 테이블에 `ACCESS EXCLUSIVE`를 잡는다. 검증 스캔은 일치하는 `CHECK` 제약이 있으면 생략된다.
- **DEFAULT 파티션**을 두면 새 파티션을 붙일 때 그 안을 다시 확인해야 한다. 상시 DEFAULT 파티션은 편하지만 운영에서는 함정이 된다.

전환 절차는 이렇게 잡는다.

1. 새 파티션 테이블을 만든다 (같은 스키마, 파티션 키 포함 유니크 키)
2. 애플리케이션이 양쪽에 쓰도록 하거나(듀얼 라이트), 쓰기를 새 테이블로 돌린다
3. 기존 데이터를 기간별로 백필한다 (이때도 청크)
4. 검증: 행 수·체크섬·최근 N일 샘플
5. 이름 교체(뷰 또는 `RENAME`) — 짧은 락
6. 구 테이블은 바로 지우지 말고 한 주기 보관 후 드롭

"바로 지우지 않는다"가 핵심이다. 이름 교체 후 문제가 생기면 되돌릴 수 있어야 한다.

---

## 5. 원칙 2 — 불가피하면 PK 범위로 잘라 지운다

파티션이 없는 테이블이라면 DELETE를 써야 한다. 그때 지켜야 할 것은 세 가지다.

**나쁜 예**

```sql
-- 인덱스가 없는 조건 + 한 트랜잭션 + 전 행 락
DELETE FROM app.access_log WHERE created_at < '2025-01-01';
```

이 문장은 (1) `created_at` 인덱스가 없으면 풀스캔하고, (2) 스캔한 모든 행에 락을 잡고, (3) undo와 binlog를 한 트랜잭션에 쌓고, (4) 끝날 때까지 복제를 멈춘다.

**좋은 예 — PK 워터마크로 자른다**

```sql
-- 1) 삭제 대상의 PK 경계를 먼저 구한다 (읽기 전용)
SELECT MIN(id), MAX(id) FROM app.access_log WHERE created_at < '2025-01-01';

-- 2) 5,000건씩, PK 범위로
DELETE FROM app.access_log
WHERE  id BETWEEN :from_id AND :to_id
  AND  created_at < '2025-01-01'
LIMIT  5000;
```

`LIMIT`만 쓰고 `ORDER BY`를 안 넣으면 "어떤 5,000건"인지 매번 달라진다. 진행률을 계산할 수 없고, 남은 양도 알 수 없다. **PK 범위를 워터마크로 저장**하면 중간에 멈춰도 이어서 할 수 있다.

```sql
CREATE TABLE app.delete_job (
    job_name     VARCHAR(64) PRIMARY KEY,
    last_pk      BIGINT NOT NULL,
    target_max   BIGINT NOT NULL,
    updated_at   DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
);
```

작업 루프는 이렇게 된다(개념 코드).

```python
while True:
    row = load_watermark()                       # last_pk
    end = min(row.last_pk + CHUNK, row.target_max)
    deleted = db.execute("""
        DELETE FROM app.access_log
        WHERE id BETWEEN %s AND %s
          AND created_at < '2025-01-01'
    """, (row.last_pk + 1, end))                 # 청크당 커밋
    save_watermark(end)
    if end >= row.target_max:
        break
    sleep(adaptive_sleep())                      # 복제 지연·HLL 보고 조절
```

### 청크 크기를 정하는 계산

"적당히"가 아니라 숫자로 정한다. 기준은 세 가지다: **복제 지연**, **HLL/purge 여력**, **락 대기**.

예를 들어 이런 가정을 두자. 행당 undo·binlog 부담이 약 200바이트, 복제 적용 속도가 20MB/s, 허용 지연이 2초라면:

```
청크 1개가 만드는 binlog ≈ N × 200 B
복제가 따라가는 시간      ≈ (N × 200) / 20MB/s
2초 이내로 유지하려면     N ≤ 2 × 20MB / 200B ≈ 200,000
```

여기에 안전 여유를 두고 **5만 건**부터 시작한다. 실제 값은 워크로드마다 다르므로, 첫 10분 동안 `Seconds_Behind_Source`와 HLL을 보고 조정한다. 지연이 임계(예: 5초)를 넘으면 청크를 줄이거나 sleep을 늘린다. **멈추는 조건을 미리 정해 두는 것**이 가장 중요하다.

| 신호 | 어디서 | 중단·조절 기준(예) |
|---|---|---|
| 복제 지연 | `SHOW REPLICA STATUS`의 `Seconds_Behind_Source` | 5초 초과 → sleep 2배 |
| HLL | `trx_rseg_history_len` | 100만 초과 → sleep, purge 스레드 확인 |
| 락 대기 | `performance_schema.data_lock_waits` | 대기 세션 발생 → 청크 축소 |
| undo 크기 | `INNODB_TABLESPACES`의 undo | 급증 → 중단 후 조사 |
| binlog | `SHOW BINARY LOGS` | 급증 → 청크 축소 |

PostgreSQL도 같은 원칙이다. PK 범위나 `ctid` 배치로 자르고, **각 청크를 별도 트랜잭션으로 커밋**한다. 청크 사이에 autovacuum이 지나갈 시간을 주고, 대량 삭제 후에는 `ANALYZE`로 통계를 갱신한다. 3,000만 건을 한 트랜잭션으로 지우면 롤백 시 되돌릴 양이 그대로 쌓여, "취소"가 "삭제"보다 오래 걸린다.

---

## 6. 청크 삭제의 운영 절차

| 단계 | 할 일 | 산출물 |
|---|---|---|
| 사전 | 대상 행 수 추정(`EXPLAIN`, 조건별 `COUNT`) | 예상 소요·청크 수 |
| 사전 | 조건 컬럼의 인덱스 확인, 없으면 추가(온라인) | 실행 계획 |
| 사전 | 복제 지연·HLL·락 대기 임계값 합의 | 중단 기준표 |
| 실행 | 워터마크 테이블, 청크 커밋, adaptive sleep | 진행률 로그 |
| 실행 | 매 청크마다 지표 샘플링 | 조절 이력 |
| 완료 | 잔여 행 확인, 통계 갱신 | 검증 쿼리 결과 |
| 완료 | 공간 회수 판단(재구축 필요 여부) | 용량 리포트 |

여기서 놓치기 쉬운 것 두 가지.

- **인덱스가 없으면 먼저 만든다.** 삭제 조건에 인덱스가 없으면 청크마다 풀스캔이 돈다. 청크 삭제가 느린 게 아니라, 매번 테이블 전체를 읽고 있는 것이다.
- **삭제는 통계를 망친다.** 대량 삭제 후 `ANALYZE` 없이 두면 플래너가 여전히 큰 테이블로 추정해 잘못된 계획을 고른다. 삭제 직후 통계 갱신은 선택이 아니다.

---

## 7. 원칙 3 — DDL은 "알고리즘 선택" 문제다

이제 스키마 변경. MySQL 8.0은 어떤 변경을 어떤 방식으로 처리하는지 명시적으로 고를 수 있다.

```sql
ALTER TABLE app.orders
  ADD COLUMN memo VARCHAR(200) DEFAULT NULL,
  ALGORITHM=INSTANT, LOCK=NONE;
```

`ALGORITHM`과 `LOCK`을 **명시하는 것 자체가 안전장치**다. 지원하지 않는 조합이면 MySQL이 조용히 다른 방식으로 넘어가지 않고 에러를 낸다. "즉시 될 줄 알았는데 3시간짜리 테이블 재작성이었다"를 배포 전에 알 수 있다.

| 작업 | 알고리즘 | 동시 DML | 메모 |
|---|---|---|---|
| 컬럼 추가(맨 뒤) | `INSTANT` (8.0.12+) | 가능 | 8.0.29+는 임의 위치 |
| 컬럼 삭제 | `INSTANT` (8.0.29+) | 가능 | 그 전 버전은 재작성 |
| 컬럼 기본값 변경 | `INSTANT` | 가능 | 메타데이터만 |
| 인덱스 추가/삭제 | `INPLACE` | `LOCK=NONE` 가능 | 정렬·병합 비용은 있음 |
| 컬럼 이름 변경 | `INPLACE` | 가능 | 8.0 |
| VARCHAR 길이 확장(바이트 경계 내) | `INPLACE` | 가능 | 255바이트 경계를 넘으면 재작성 |
| 컬럼 타입 변경(INT→BIGINT 등) | `COPY` | 제한적 | 테이블 재작성, 공간·시간 필요 |
| 문자셋 변경 | `COPY` | 제한적 | 인덱스까지 재작성 |

`INSTANT`가 늘 최고처럼 보이지만 함정이 있다. **즉시 변경은 공짜가 아니다.** 반복하면 행에 버전 정보가 누적되어 행이 커지고, 버전에 따라 즉시 추가 횟수 제한에 걸리면 어느 순간 전체 재작성이 필요해진다. 컬럼을 몇 개 추가하는 건 즉시 끝나지만, 그걸 수십 번 반복하는 습관은 나중에 bloat와 재작성 비용으로 돌아온다.

### 진짜 위험은 알고리즘이 아니라 MDL이다

DDL 자체가 0.1초여도 서비스가 멈출 수 있다. 이유는 **MDL 대기열**이다.

```
[긴 SELECT 30분째 실행 중]  ← MDL(SHARED_READ) 보유
        ↑
[ALTER TABLE ...]           ← MDL(EXCLUSIVE) 요청, 대기
        ↑
[새로 들어온 모든 쿼리]      ← 앞의 ALTER 뒤에 줄을 섬 (공정성)
```

MySQL의 MDL 대기는 **줄서기**다. ALTER가 대기 중이면, 뒤에 오는 읽기 쿼리도 ALTER보다 뒤에 선다. 그래서 30분짜리 SELECT 하나가 0.1초짜리 ALTER를 막고, 그 ALTER가 서비스 전체를 막는다. 실제로 이 형태의 장애가 "DDL 하나 돌렸더니 전체 다운"의 가장 흔한 원인이다.

대응은 세 겹이다.

1. **`lock_wait_timeout`을 짧게** 잡고 재시도한다. 기본값은 사실상 무한(1년)이다. 마이그레이션 도구에서 `SET SESSION lock_wait_timeout = 3`처럼 걸어 두면, 긴 트랜잭션이 있으면 3초 만에 포기하고 나중에 다시 시도한다. **줄을 서서 기다리는 것보다 빨리 포기하는 게 서비스에 낫다.**
2. **대기 상태를 본다.** `performance_schema.metadata_locks`에서 누가 어떤 MDL을 쥐고 있는지 확인한다.
3. **큰 테이블은 외부 도구로.** `gh-ost`는 binlog를 읽어 고스트 테이블을 만들고, 컷오버 때 짧은 `RENAME`만 한다. `pt-online-schema-change`는 트리거를 쓴다. 둘 다 컷오버 순간에는 짧은 배타 락이 필요하므로, 그 순간의 경쟁은 여전히 관리 대상이다.

```sql
-- 누가 MDL을 쥐고 누가 기다리는가 (MySQL 8.0)
SELECT OBJECT_SCHEMA, OBJECT_NAME, LOCK_TYPE, LOCK_DURATION, LOCK_STATUS,
       OWNER_THREAD_ID
FROM   performance_schema.metadata_locks
WHERE  OBJECT_SCHEMA NOT IN ('performance_schema','mysql','sys')
ORDER  BY LOCK_STATUS, OBJECT_NAME;
```

PostgreSQL도 구조가 같지만 락 이름이 다르다. DDL은 테이블에 락을 잡고, 대기 중인 `ACCESS EXCLUSIVE` 요청은 뒤의 `ACCESS SHARE`(일반 SELECT)까지 막는다.

| PostgreSQL 작업 | 잡는 락 | 동시 DML | 메모 |
|---|---|---|---|
| `ADD COLUMN` (기본값 포함, 비휘발성) | `ACCESS EXCLUSIVE`(짧게) | 잠깐 막힘 | PG11+ 기본값은 메타데이터만 |
| 컬럼 타입 변경 | `ACCESS EXCLUSIVE`(길게) | 중단 | 대부분 테이블 재작성 |
| `CREATE INDEX` | `SHARE` | 쓰기 막힘 | 읽기는 가능 |
| `CREATE INDEX CONCURRENTLY` | `SHARE UPDATE EXCLUSIVE` | 가능 | 트랜잭션 밖에서만, 실패 시 INVALID 인덱스 |
| `REINDEX CONCURRENTLY` (12+) | `SHARE UPDATE EXCLUSIVE` | 가능 | 재작성 없이 재색인 |
| `DROP INDEX CONCURRENTLY` | `SHARE UPDATE EXCLUSIVE` | 가능 | |
| `VACUUM` | `SHARE UPDATE EXCLUSIVE` | 가능 | |
| `VACUUM FULL` / `CLUSTER` | `ACCESS EXCLUSIVE` | 중단 | 파일 재작성 |

PostgreSQL 마이그레이션의 기본값은 이렇게 잡는다.

```sql
SET lock_timeout = '2s';        -- 기다리지 말고 실패해서 재시도
SET statement_timeout = '30s';
ALTER TABLE app.orders ADD COLUMN memo text;
```

`lock_timeout`이 없으면 DDL이 무한정 대기하고, 그 뒤의 모든 쿼리가 같이 선다. 짧게 잡고 재시도하는 편이 훨씬 안전하다. `CREATE INDEX CONCURRENTLY`는 실패하면 `indisvalid = false`인 인덱스를 남기므로, 실패 후 정리 절차를 미리 정해 둔다(앞 글의 `indexes` 검사가 이걸 잡는다).

타입 변경처럼 재작성이 불가피한 경우에는 **새 컬럼 + 백필 + 스위치** 패턴을 쓴다.

1. `ADD COLUMN new_col` (즉시, 기본값 없이)
2. 애플리케이션이 양쪽에 쓰도록 배포
3. 오래된 행부터 청크로 백필 (이때도 청크 삭제와 같은 원칙)
4. 검증 후 읽기를 `new_col`로 전환
5. 한 주기 뒤 `DROP COLUMN old_col` (MySQL은 `INSTANT`, PostgreSQL은 `ACCESS EXCLUSIVE` 짧게)

이 패턴의 이름이 **expand-contract**다. 되돌리기 쉬운 단계로 쪼개는 것이 핵심이다.

---

## 8. 배포 창구에서 지켜야 할 것

| 항목 | 왜 |
|---|---|
| 마이그레이션마다 `lock_timeout` | 대기열 독점 방지 |
| 마이그레이션마다 `statement_timeout` | 오래 걸리는 DDL이 배포를 붙잡지 않게 |
| DDL과 대량 DML을 같은 배포에 넣지 않기 | 두 위험이 겹치면 원인 분리가 안 됨 |
| 되돌리기 스크립트를 같은 PR에 | 드롭은 되돌릴 수 없다 |
| 배포 후 통계 갱신 | 삭제·대량 변경은 통계를 망친다 |
| 트래픽 낮은 시간 + 관측 대시보드 오픈 | 사고는 대개 "조용할 때" 발견된다 |

특히 "DDL과 대량 DML을 같은 배포에 넣지 않기". 둘 다 락과 I/O를 쓰고, 둘 다 복제를 밀어낸다. 겹치면 지연이 왔을 때 어느 쪽 때문인지 알 수 없다.

---

## 9. 관측: 무엇을 보고 멈출 것인가

대량 작업은 "돌려 놓고 기다리는" 일이 아니다. 매 분기 보면서 조절하는 일이다. 최소한 이 지표는 화면에 띄워 둔다.

| 엔진 | 지표 | 정상 | 조치 |
|---|---|---|---|
| MySQL | `trx_rseg_history_len` (HLL) | 수만 이하 | 수백만 → 중단·purge 확인 |
| MySQL | `Seconds_Behind_Source` | 1초 이내 | 5초 초과 → sleep·청크 축소 |
| MySQL | `LOCK_WAIT`/`data_lock_waits` | 0에 가까움 | 발생 시 청크 축소 |
| MySQL | undo 테이블스페이스 크기 | 안정 | 급증 → 중단 |
| MySQL | `Innodb_buffer_pool_wait_free` | 0 | 증가 → I/O 포화 |
| PostgreSQL | `n_dead_tup`, bloat % | 20% 이하 | 75% 초과 → VACUUM/재구축 검토 |
| PostgreSQL | `backend_xmin` 나이 | 짧음 | 길어지면 horizon 확인 |
| PostgreSQL | 복제 슬롯 지연 | 0 | 지연 → 슬롯 원인 조사 |
| PostgreSQL | `pg_stat_activity` 락 대기 | 없음 | 발생 → 원인 세션 |

앞 글의 [db-doctor](https://github.com/jjm14ggd-max/db-doctor)는 이 중 MySQL의 HLL·락·bloat, PostgreSQL의 데드 튜플·bloat·락을 한 명령으로 본다. 대량 작업 전후로 같은 명령을 돌려 숫자가 어떻게 움직였는지 비교하는 식으로 쓴다.

```bash
db-doctor --dsn "$DSN" --checks bloat,locks --format markdown -o before.md
# 작업
db-doctor --dsn "$DSN" --checks bloat,locks --format markdown -o after.md
```

---

## 10. 작은 규모로 확인한 것

3,000만 건을 재현할 서버는 없으므로, 원리만 작은 규모에서 확인했다. `db-doctor` 통합 픽스처(20,000행)에서 확인한 사실은 세 가지다.

1. **삭제량보다 "누가 스냅샷을 쥐고 있나"가 회수 가능성을 결정한다.** 75%를 지우고 VACUUM을 돌려도, 삭제 전에 열린 REPEATABLE READ 트랜잭션이 있으면 데드 15,000행이 그대로 남았다.
2. **블로트는 삭제 직후가 아니라 ANALYZE 이후에 정확해진다.** `reltuples`가 갱신되어야 "줄어든 행 대비 남은 페이지"가 계산된다.
3. **통계 갱신은 즉시가 아니다.** `n_dead_tup`은 vacuum 결과가 반영될 때까지 최대 수 초 걸린다. 테스트가 0.3초 간격으로 최대 10초 폴링해야 안정적으로 잡혔다. 운영에서 "지웠는데 카운터가 안 변한다"는 대개 이 지연이다.

여기서 일반화한 결론은 이렇다.

> 대량 삭제의 성공 조건은 **지운 행 수**가 아니라 **지운 뒤에 아무도 옛 스냅샷을 쥐고 있지 않은 것**이다.

---

## 11. 체크리스트

**A. 대량 삭제 전**

- [ ] 기간 삭제라면 파티션 DROP으로 바꿀 수 있는가
- [ ] 삭제 조건 컬럼에 인덱스가 있는가
- [ ] 대상 행 수와 예상 소요를 숫자로 적었는가
- [ ] 복제 지연·HLL·락 대기 중단 기준을 합의했는가
- [ ] 워터마크(재개 지점)를 저장하는가
- [ ] 오래 열린 트랜잭션·복제 슬롯·준비된 트랜잭션이 없는가
- [ ] 롤백 계획이 있는가 (대량 DELETE는 롤백이 더 비쌀 수 있다)

**B. 실행 중**

- [ ] 청크당 별도 커밋인가
- [ ] 매 청크마다 지표를 샘플링하는가
- [ ] 지연 시 자동으로 sleep·청크 축소하는가
- [ ] 진행률과 남은 양을 볼 수 있는가

**C. 완료 후**

- [ ] 잔여 행을 확인했는가
- [ ] 통계를 갱신했는가(`ANALYZE`)
- [ ] bloat·데드 튜플을 측정했는가
- [ ] 공간 회수(재구축)가 필요한지 판단했는가
- [ ] 워터마크 정리와 작업 로그를 남겼는가

**D. DDL 전**

- [ ] `ALGORITHM`·`LOCK`을 명시했는가 (MySQL)
- [ ] `lock_wait_timeout`·`lock_timeout`을 짧게 잡았는가
- [ ] 재작성(COPY)인지 확인하고 소요·공간을 계산했는가
- [ ] 긴 트랜잭션이 없는 시간대인가
- [ ] 되돌리기 절차가 있는가
- [ ] 큰 테이블이면 `gh-ost`/`pt-osc` 또는 expand-contract를 검토했는가

**E. DDL 후**

- [ ] INVALID 인덱스가 남지 않았는가 (`indisvalid`, MySQL은 인덱스 상태)
- [ ] 통계 갱신했는가
- [ ] 애플리케이션 쿼리 계획이 바뀌지 않았는가
- [ ] 복제 지연이 회복됐는가

---

## 12. 정리 — 지우는 일과 바꾸는 일은 같은 문제다

대량 삭제와 DDL은 기술이 다르다. 그런데 운영에서 만나는 모습은 같다. **한 작업이 너무 오래 무언가를 잡고 있고, 그 뒤에 있는 모든 것이 기다린다.**

그래서 해법도 같은 방향이다.

- 지우지 않아도 되게 만든다 (파티션)
- 잘라서 조금씩 한다 (청크 + 워터마크)
- 되돌릴 수 있는 단계로 쪼갠다 (expand-contract)
- 기다리지 말고 빨리 포기한다 (`lock_timeout` + 재시도)
- 그리고 항상 숫자를 본다 (HLL, 지연, 데드 튜플, 락 대기)

"3천만 건을 40분에 지웠다"는 자랑이 아니다. "3천만 건을 지울 필요가 없게 만들었다"가 설계다. DDL도 마찬가지다. "0.1초에 끝났다"보다 "누구도 기다리지 않았다"가 목표다.

읽으면서 정리한 것 중 확실한 것만 적었습니다. MySQL·PostgreSQL 버전이나 파티션 구조에 따라 달라지는 부분이 있으면 알려 주세요. 다음 노트에 반영하겠습니다.

---

*이 글에서 정리한 절차와 점검 쿼리는 실무 치트시트 시리즈(Vol.3 MySQL·PostgreSQL 심화, Vol.1 SQL 튜닝·장애 대응)에 케이스와 함께 묶어 두었습니다.*
