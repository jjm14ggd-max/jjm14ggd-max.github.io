---
title: "지웠는데 왜 파일은 그대로인가 — PostgreSQL 16.2에서 dead tuple·autovacuum·XID를 직접 재봤다"
date: 2026-12-11
series: "연구노트 14 · PostgreSQL VACUUM 실측"
tags: [PostgreSQL, autovacuum, Bloat, 락, 장애대응, 실습·강의]
summary: "DELETE·UPDATE를 했는데 테이블 파일이 줄지 않는 이유를 PostgreSQL 16.2 실서버에서 네 가지로 재봤다. 20만 행 × 12패스 UPDATE에서 기본 autovacuum(0.2/200)은 127.8MB, 튜닝(0.02/1000)은 111.0MB까지 부풀었지만 VACUUM FULL 기준 진짜 크기는 둘 다 48.8MB — 튜닝은 파일을 줄이지 않고 최고점만 낮춘다(대가는 부하 +6.3%). REPEATABLE READ 유휴 트랜잭션 하나가 있으면 dead tuple 60만 건 중 0건이 지워지고(removable cutoff 고정), 커밋 후 3.0초에 전부 회수된다. VACUUM은 333MB를 그대로 두고 SELECT를 막지 않지만 DDL은 13초 세우고, VACUUM FULL은 3.3초 동안 모든 세션을 세우고 85.3%를 돌려준다. 마지막으로 freeze_max_age를 최소값으로 낮춰 XID 시계를 실제로 넘겨서, 서버가 3.4초 만에 aggressive vacuum을 스스로 띄우는 것까지 확인했다."
---

# 지웠는데 왜 파일은 그대로인가 — PostgreSQL 16.2에서 dead tuple·autovacuum·XID를 직접 재봤다

> **연구노트 14 · PostgreSQL 16.2 · MVCC dead tuple / autovacuum / XID wraparound / bloat 실측**
> 환경: PostgreSQL 16.2 (로컬 initdb, 클라이언트는 `psql`만) · 테이블 20만 행 · 2,000행 트랜잭션 × 100 = 1패스 · autovacuum_naptime 3초
> 읽은 것: PostgreSQL 16 문서의 Routine Vacuuming, `VACUUM`/`VACUUM FULL` 잠금 수준, `autovacuum_freeze_max_age` 동작, `pg_stat_user_tables`·`pg_stat_progress_vacuum` 컬럼
> 코드·원자료: [github.com/jjm14ggd-max/pg-vacuum-xid-bloat-lab](https://github.com/jjm14ggd-max/pg-vacuum-xid-bloat-lab) — 스크립트 4개, 원자료 CSV/JSON, 서버 로그 (MIT)
> 결론부터: **bloat는 VACUUM으로 안 줄어든다. autovacuum 튜닝은 파일이 아니라 최고점을 낮추고, 그 값은 부하 시간 +6.3%다. XID는 dead tuple 수와 무관하게 오고, 커밋 안 한 트랜잭션 하나가 그 시계를 멈춘다.**

---

## 1. "오토바큠 켜져 있는데요"

장애 문의에서 가장 자주 듣는 문장이다. 디스크 사용률 알람이 울려서 들어가 보면, 테이블 파일이 300MB인데 `count(*)`가 세는 행은 20만 건이고, `pg_stat_user_tables`의 `n_dead_tup`은 0으로 정리돼 있다. 오토바큠은 일하고 있다. 그런데 파일은 그대로다.

이 두 사실이 모순이 아니라는 걸 말로 설명하면 대개 안 믿는다. 그래서 랩을 만들었다. PostgreSQL 16.2를 띄우고, 실제로 bloat를 만들고, 기본 설정과 튜닝 설정을 같은 부하로 돌리고, 커밋 안 한 트랜잭션 하나를 세워 두고, 마지막에는 XID 시계를 실제로 넘겨 봤다.

이 글의 숫자는 전부 그 랩에서 나온 것이고, 원자료(초 단위 샘플 CSV, autovacuum 로그, `VACUUM VERBOSE` 출력)를 저장소에 같이 올렸다. 읽는 사람이 자기 환경에서 다시 돌려서 자기 숫자를 얻는 것이 목적이다.

## 2. 실험대

| 항목 | 값 |
|---|---|
| 엔진 | PostgreSQL 16.2 (`initdb` 기본값 + 아래 랩 설정) |
| 테이블 | `lab_orders(id PK, customer_id, status, amount, payload 160B, updated_at)` + 인덱스 2개 |
| 부하 | 2,000행 단위 UPDATE 100개 = 1패스(전 행 1회 갱신). 패스 사이에 쉬지 않음 |
| 측정 | `pg_stat_user_tables`, `pg_relation_size`, `EXPLAIN (ANALYZE, BUFFERS)`, `VACUUM VERBOSE`, 서버 로그 |
| bloat 판정 | **`VACUUM FULL` 후 크기** — 추정 공식이 아니라 실제로 줄여 본 값 |

부하를 "한 방에 20만 행 UPDATE"로 하지 않은 이유가 있다. 한 트랜잭션이 20만 행을 갱신하면 그 트랜잭션이 끝날 때까지 vacuum이 아무것도 못 지운다. 그러면 "vacuum이 부하를 따라가는가"라는 질문 자체가 사라진다. 2,000행씩 잘라서 커밋하면 autovacuum이 그 사이에 일할 수 있고, 그제서야 두 설정의 차이가 드러난다.

측정 중 기본값에서 바꾼 것은 세 가지다.

- `autovacuum_naptime` 60s → 3s. 60초면 반응이 분 단위라 관측이 길어지고, 두 설정에 똑같이 적용했으므로 비교에는 영향이 없다.
- `max_parallel_maintenance_workers=0`. 작은 `/dev/shm`에서 병렬 vacuum이 `could not resize shared memory segment`로 죽어서 단일 프로세스로 고정했다. (이 에러를 만나면 `SET max_parallel_maintenance_workers = 0`으로 재현하면 된다.)
- `synchronous_commit=off`. 부하 생성 속도 때문이고 vacuum 동작과는 무관하다.

## 3. 실험 A — 기본과 튜닝은 무엇을 바꾸는가

차이는 딱 두 파라미터다. `autovacuum_vacuum_scale_factor` 0.2 vs 0.02, `autovacuum_vacuum_cost_limit` 200 vs 1000. 같은 바이트의 테이블을 만들고 12패스를 돌렸다.

{{diagram:assets/diagrams/pg-vacuum-chart.svg|실측 차트. ① dead tuple 추이 ② VACUUM FULL로 잰 진짜 크기 ③ seq scan의 buffer 수 ④ 커밋 안 한 트랜잭션이 있을 때 ⑤ VACUUM과 VACUUM FULL의 잠금}}

| 지표 | 기본 (0.2 / 200) | 튜닝 (0.02 / 1000) | 차이 |
|---|---:|---:|---:|
| autovacuum 실행 횟수 | 15 | 19 | +4 |
| 최대 dead tuple | 254,703 | 209,930 | −17.6% |
| 부하 종료 heap / index | 127.8 / 19.7 MB | 111.0 / 16.9 MB | −13.1% / −14.2% |
| **VACUUM FULL 후 (= 진짜 크기)** | **48.8 / 7.0 MB** | **48.8 / 7.0 MB** | 0 |
| bloat 배수 (heap / index) | 2.62× / 2.81× | 2.27× / 2.41× | −0.35× / −0.40× |
| seq scan buffer | 16,355 | 14,209 | −13.1% |
| seq scan 응답 중앙값 | 109.4 ms | 85.9 ms | −21.5% |
| 부하 정지 후 dead tuple 잔량 | 31,959 | 0 | — |
| 부하 총 소요 | 46.0 s | 48.9 s | **+6.3%** |

세 가지가 보인다.

**첫째, 튜닝은 파일을 줄이지 않는다.** 두 설정 모두 진짜 크기(48.8MB)의 2.3~2.6배까지 부풀었다. 수동 `VACUUM`을 돌려도 끝 페이지 절단분(127.8 → 121.2MB)만 줄었다. vacuum이 하는 일은 "이 페이지 안의 이 자리는 다시 써도 된다"고 표시하는 것이고, 파일을 OS에 돌려주는 일은 하지 않는다. 디스크가 차오르는 문제는 autovacuum 튜닝으로 풀리지 않는다.

**둘째, 튜닝이 바꾸는 것은 최고점이다.** 기본 설정은 dead tuple을 최대 25만 건까지 들고 다녔고, 그만큼 페이지가 늘어 같은 결과를 내는 seq scan이 16,355 버퍼를 읽었다. 튜닝은 그 최고점을 17.6% 낮춰 buffer를 13.1%, 응답 시간을 21.5% 줄였다. 트래픽이 몰릴 때 "평소보다 느린" 체감의 상당 부분이 이 차이다.

**셋째, 공짜가 아니다.** 부하 시간이 46.0초에서 48.9초로 6.3% 늘었다. vacuum이 더 자주, 더 세게 I/O를 쓰기 때문이다. 튜닝은 "디스크를 조금 더 쓰고 응답 편차를 줄이는" 거래다. 그래서 전역 값을 낮추기보다 큰 테이블에만 테이블 단위로 거는 편이 낫다.

```sql
-- 큰 테이블에만. 전역으로 낮추면 작은 테이블에서 vacuum이 너무 자주 돈다.
alter table orders set (
  autovacuum_vacuum_scale_factor = 0.02,
  autovacuum_vacuum_cost_limit   = 1000
);
```

## 4. 실험 B — 커밋 안 한 트랜잭션 하나가 청소를 멈춘다

여기가 이 글에서 가장 실무적인 부분이다. 같은 4패스 UPDATE를 두 번 돌렸다. 한 번은 아무것도 없이, 한 번은 `REPEATABLE READ` 트랜잭션이 스냅샷을 잡은 채 유휴 상태로 앉아 있는 상태에서.

| | 차단 없음 | xmin 고정 |
|---|---:|---:|
| 4패스 후 dead tuple | 174,033 | 600,000 |
| 수동 `VACUUM (VERBOSE)` 제거 | 174,033 → 0 | **600,000 → 600,000** |
| 정지 후 자동 정리 | 6.0초, 0건 | 60초를 기다려도 600,000건 |
| 커밋 후 회수 | — | **3.0초**에 0건 |
| heap | 99.2 MB | 179.2 MB (회수 후에도 그대로) |

서버 로그에 남은 문장은 이렇다.

```
automatic vacuum of table "vacuumlab.public.lab_orders": index scans: 0
	pages: 0 removed, 22933 remain, 22933 scanned (100.00% of total)
	tuples: 0 removed, 598000 remain, 448000 are dead but not yet removable
	removable cutoff: 7693, which was 227 XIDs old when operation ended
```

`removable cutoff: 7693` — 그 트랜잭션이 받은 XID다. vacuum은 그 아래(older)만 지울 수 있는데, 이 트랜잭션이 시작된 뒤에 만들어진 dead tuple은 전부 그 위에 있다. 그래서 `0 removed`가 반복된다. 커밋하는 순간 cutoff가 열리고, 다음 vacuum 한 번이 30만 건을 밀어낸다(3.0초).

중요한 함정이 하나 있다. **차단하는 것은 "SELECT를 오래 돌리는 것"이 아니다.** READ COMMITTED에서 유휴 상태인 트랜잭션은 문장이 끝날 때 스냅샷을 놓기 때문에 vacuum을 막지 않는다. 실제로 막는 것은 다음이다.

- `REPEATABLE READ`/`SERIALIZABLE`로 스냅샷을 잡은 채 커밋하지 않은 트랜잭션 (앱 프레임워크가 격리 수준을 바꿔 놓은 경우)
- 열린 채 방치된 커서·포털
- `PREPARE TRANSACTION`으로 남은 2PC 트랜잭션
- 논리 복제 슬롯 (다른 메커니즘이지만 결과는 같다 — WAL과 카탈로그를 붙잡는다)

그래서 "누가 붙잡고 있나"를 찾는 쿼리는 `n_dead_tup`이 아니라 `backend_xmin`을 봐야 한다.

```sql
select pid, state, age(backend_xmin) as xmin_age,
       now() - xact_start as txn_age, left(query, 60) as query
from pg_stat_activity
where backend_xmin is not null
order by age(backend_xmin) desc nulls last;
```

## 5. 실험 C — VACUUM과 VACUUM FULL은 무엇을 걸고 무엇을 얻는가

333MB까지 부훈 테이블에 autovacuum을 끄고(측정 대상이 일하게 하려고) 두 명령을 각각 실행하면서, 그 사이에 SELECT·UPDATE·ALTER TABLE을 계속 던졌다.

| | `VACUUM (VERBOSE, ANALYZE)` | `VACUUM FULL` |
|---|---|---|
| 테이블 잠금 | `SHARE UPDATE EXCLUSIVE` | `ACCESS EXCLUSIVE` |
| 소요 | 13.57 s | 3.30 s |
| 파일 크기 | 333.2 → 333.8 MB (그대로) | 333.2 → **48.8 MB (−85.3%)** |
| SELECT p50 / 최대 | 4.28 / 55.5 ms | 5.50 / **3,182 ms** |
| UPDATE 최대 대기 | 400 ms | **3,182 ms** |
| ALTER TABLE 대기 | **13.07 s** | 3.18 s |

읽는 법이 세 단계다.

**1) VACUUM은 읽기·쓰기를 막지 않는다.** SELECT p50이 유휴 상태(5ms)와 같다. 13.5초짜리 명령이 도는 동안에도 조회는 정상 속도로 나갔다. 그래서 "VACUUM은 온라인"이라는 말은 DML에 대해서는 맞다.

**2) 그런데 DDL은 막고, 그 DDL이 뒤의 DML까지 막는다.** `ALTER TABLE`은 ACCESS EXCLUSIVE를 요청하는데, VACUUM이 쥔 SHARE UPDATE EXCLUSIVE와 충돌해서 13.07초를 기다렸다. 재미있는 것은 그 다음이다. ACCESS EXCLUSIVE를 **요청만 해도** 뒤에 오는 모든 락이 그 뒤에 줄을 선다. 그래서 차단 없이 4ms에 끝나던 UPDATE가 400ms까지 밀렸다. 운영 중 vacuum 도는 시간에 맞춰 DDL을 던지면, DDL 하나가 뒤따르는 DML을 세우는 전형적인 lock queue가 만들어진다.

**3) VACUUM FULL은 3.3초 동안 전부 세우고 85%를 돌려준다.** SELECT 최대 대기 3.18초, UPDATE 3.18초, ALTER 3.18초. 그 대가로 파일이 48.8MB가 된다. 3.3초면 짧아 보이지만, 그 3.3초는 **읽기까지 멈춘 3.3초**다. 트래픽이 있는 시간에 하면 안 되는 이유가 숫자로 나온다.

그래서 bloat를 줄여야 할 때의 판단은 이렇게 된다.

| 상황 | 선택 |
|---|---|
| 디스크 여유가 있고 성능만 문제 | autovacuum 튜닝 + `fillfactor` 낮추기 (파일은 그대로 두고 재사용률을 높임) |
| 디스크가 실제로 부족 | `VACUUM FULL` — 잠금 시간을 먼저 재고, 점검 창에 |
| 24시간 서비스 | `pg_repack` (짧은 잠금으로 같은 결과) 또는 파티션 교체 |

## 6. 실험 D — XID 시계는 dead tuple과 따로 간다

XID는 32비트라 2^31(2,147,483,648)을 넘으면 과거와 겹친다. 그래서 봐야 하는 값은 `n_dead_tup`이 아니라 `age(datfrozenxid)`다.

```sql
-- 1) 데이터베이스 단위 시계
select datname, age(datfrozenxid) as xid_age,
       round(100.0 * age(datfrozenxid) / 2147483648, 2) as pct_of_wraparound
from pg_database order by xid_age desc;

-- 2) 어떤 테이블이 시계를 끌고 있는가
select n.nspname, c.relname, age(c.relfrozenxid) as xid_age
from pg_class c join pg_namespace n on n.oid = c.relnamespace
where c.relkind in ('r','m','t')
order by xid_age desc limit 10;
```

측정한 소모율과 freeze의 효과:

| 항목 | 값 |
|---|---|
| 작은 트랜잭션 XID 소모율 | 2,001 XID / 0.14 s = **14,762 XID/s** (랩 최대 속도) |
| 전체 UPDATE 1패스가 쓰는 XID | 103 (2,000행 트랜잭션 100개 + α) |
| `age(relfrozenxid)` VACUUM 전 → 후 | 2,107 → 104 |
| `VACUUM (FREEZE)` 후 | **1** |
| 이 속도로 2^31 도달 | 40.4시간 (이론값, 랩 최대 속도 기준) |

여기서 한 걸음 더 갔다. `autovacuum_freeze_max_age`는 최소 100,000이고 postmaster 파라미터라 재시작이 필요한데, 이걸 최소값으로 낮추고 XID를 태워서 **임계를 실제로 넘겼다.**

- `age(datfrozenxid)` 29,027 → **129,027**
- **3.4초** 뒤 서버가 스스로 실행: `automatic aggressive vacuum to prevent wraparound of table ...`
- vacuum 후 `age(datfrozenxid)` = **20,000**

즉 임계를 넘기면 누가 시키지 않아도 서버가 freeze vacuum을 띄운다. 무서운 부분은 그 다음이다. 이 aggressive vacuum은 **취소할 수 없고**, 4번 실험처럼 xmin이 고정돼 있으면 아무것도 못 지운 채 같은 일을 반복한다. 디스크와 CPU를 쓰면서 시계는 그대로인 상태 — 그게 wraparound 직전 운영에서 벌어지는 일이다.

## 7. 운영 체크리스트 (이 랩에서 확인한 것만)

- [ ] **`n_dead_tup`이 아니라 `age(relfrozenxid)`를 알람에 건다.** wraparound는 dead tuple 수와 무관하게 온다.
- [ ] **큰 테이블은 테이블 단위로** `autovacuum_vacuum_scale_factor`를 낮춘다. 전역 값을 낮추면 작은 테이블에서 vacuum이 너무 자주 돈다.
- [ ] **`idle in transaction`을 만드는 코드 경로를 찾는다.** 차단 여부는 `pg_stat_activity.backend_xmin`으로 확인하고, `idle_in_transaction_session_timeout`을 건다.
- [ ] **bloat는 VACUUM으로 안 줄어든다.** 줄여야 할 때는 `VACUUM FULL`(ACCESS EXCLUSIVE) 또는 `pg_repack` 중에서 고르고, **잠금 시간을 먼저 측정**한다.
- [ ] **DDL은 vacuum이 끝난 직후에 던진다.** vacuum 뒤에 줄을 선 ACCESS EXCLUSIVE는 그 뒤의 DML까지 세운다.

## 8. 원자료와 재현

- 저장소: [pg-vacuum-xid-bloat-lab](https://github.com/jjm14ggd-max/pg-vacuum-xid-bloat-lab) (MIT)
- 원자료: `results/2026-12-11/` — 초 단위 샘플 CSV, autovacuum 로그, `VACUUM VERBOSE` 출력, 실험별 JSON
- 재현: `docker compose up -d` 후 `python3 scripts/exp_a_autovacuum.py`(약 3분) → `exp_b_long_txn.py` → `exp_c_xid_and_locks.py`. `LAB_ROWS`·`LAB_PASSES`로 크기를 바꿀 수 있다.

숫자는 디스크·CPU·캐시에 따라 달라진다. 이 글의 값은 위 환경에서 나온 값이고, 중요한 것은 값이 아니라 **"무엇을 재야 하는가"**다. 파일 크기는 `VACUUM FULL`로 재고, 차단은 `backend_xmin`으로 찾고, XID는 `age()`로 본다. 이 세 가지가 바뀌지 않으면 어떤 환경에서도 같은 결론이 나온다.
