---
title: "VACUUM은 공간을 돌려주지 않는다 — pg_repack 온라인 재작성과 XID 랩어라운드 예방을 운영 순서로"
date: 2026-12-13
series: "운영 설계 노트 · PostgreSQL Bloat · pg_repack · XID Wraparound"
tags: [PostgreSQL, pg_repack, autovacuum, Bloat, XID Wraparound, DBA]
summary: "bloat는 'dead tuple이 많다'와 다른 문제이고, XID는 dead tuple 수와 무관하게 온다. 두 시계를 분리해서 보는 법(pgstattuple_approx·age(datfrozenxid)·horizon을 잡는 네 가지), VACUUM·VACUUM FULL·CLUSTER·pg_repack의 잠금과 디스크 차이, pg_repack 1.5.3의 진행 단계와 실패 뒤 잔여물 정리, 4천만 경고·300만 차단 이후의 비상 순서까지 운영 절차로 정리했다."
cards: [assets/2026-12-13_pg-autovacuum-bloat-wraparound/01.png, assets/2026-12-13_pg-autovacuum-bloat-wraparound/02.png, assets/2026-12-13_pg-autovacuum-bloat-wraparound/03.png, assets/2026-12-13_pg-autovacuum-bloat-wraparound/04.png, assets/2026-12-13_pg-autovacuum-bloat-wraparound/05.png]
source: 2026-12-13_pg-autovacuum-bloat-wraparound-연구노트.md
---

> **운영 설계 노트 · PostgreSQL Bloat · pg_repack · XID Wraparound**
> 근거: PostgreSQL 16 문서 *Routine Vacuuming* 25.1.2(공간 회수)·25.1.5(XID/MXID 랩어라운드)·25.1.6(autovacuum), `VACUUM`·`CLUSTER` 커맨드 레퍼런스, `pgstattuple` 모듈 문서, pg_repack 1.5.3 문서(Requirements·Usage·Diagnostics·Restrictions·Details).
> **이 글의 수치는 예시이거나 문서에 적힌 값이다.** 랩에서 새로 잰 값이 아니다. 실측은 앞선 [연구노트 14 — dead tuple·autovacuum·XID를 직접 재본 글](/posts/2026-12-11-pg-vacuum-xid-bloat/)에 있고, 이 글은 그 숫자를 다시 인용하지 않는다. 대신 **판단 순서와 명령, 실패했을 때의 상태**를 남겼다.

---

## 0. 이 글의 근거 범위

| 구분 | 이 글에서 |
|---|---|
| 공간 회수·파일 크기 동작 | PG 16 문서 25.1.2 기준 |
| freeze·XID/MXID 랩어라운드 임계값 | PG 16 문서 25.1.5 기준 (경고 4천만, 차단 300만, `autovacuum_freeze_max_age` 기본 2억) |
| autovacuum 발동 조건·워커 동작 | PG 16 문서 25.1.6 기준 |
| pg_repack 요구사항·잠금·단계·제약 | pg_repack 1.5.3 문서 기준 |
| bloat 추정 SQL의 정확도 | 원리상 추정임. 확정은 `pgstattuple_approx` — 문서가 밝힌 근사 조건 그대로 |
| 소요 시간·처리량·압축률 | **쓰지 않았다.** 테이블 모양·디스크·부하에 따라 달라진다 |

앞선 연구노트 14와 역할을 나눴다. 그 글은 "지웠는데 왜 파일이 그대로인가"를 랩에서 재서 답했다. 이 글은 그 답을 이미 아는 사람이 **다음 월요일에 무엇을 어떤 순서로 하는가**를 다룬다. 그래서 여기에 측정값 대신 잠금 수준, 실패 시 남는 객체, 비상 시 금지 명령이 들어 있다.

---

## 1. 문제 상황: 두 개의 시계가 같이 도는데, 하나만 본다

### 1.1 흔한 모양

디스크 사용률 알람이 온다. 확인해 보면 이렇다.

| 확인한 것 | 값 (예시) | 해석 |
|---|---|---|
| `pg_total_relation_size('orders')` | 61 GB | 커졌다 |
| `count(*)` | 1,800만 행 | 행 수는 그대로 |
| `pg_stat_user_tables.n_dead_tup` | 0 | vacuum이 치웠다 |
| `last_autovacuum` | 4분 전 | 돌고 있다 |
| `age(datfrozenxid)` | 141,000,000 | **아직 경고 전이지만 70%다** |

이 표에서 결론이 갈린다. 위의 세 줄만 보면 "autovacuum이 일하고 있으니 정상"이고, 실제로 그 말은 틀리지 않다. vacuum은 dead tuple을 치웠고 그 공간은 재사용된다. 그런데 파일은 줄지 않는다. 그건 vacuum의 실패가 아니라 설계다.

아래 두 줄이 진짜 위험이다. **XID 나이는 테이블 크기와 상관없이 흐른다.** bloat가 61 GB든 6 GB든, 초당 커밋이 같으면 `age(datfrozenxid)`는 같은 속도로 올라간다. 그래서 "용량 정리하다가 랩어라운드"가 아니라, **용량 정리에 정신이 팔린 사이에 랩어라운드가 온다.** 두 작업은 같은 도구(VACUUM)를 쓰지만 목적도, 발동 조건도, 실패 모드도 다르다.

### 1.2 먼저 갈라야 하는 질문 네 개

| 질문 | 이걸로 답한다 | 답이 "예"일 때 할 일 |
|---|---|---|
| 파일이 실제로 부풀었나? | `pgstattuple_approx`의 `dead_tuple_percent`·`free_percent` | 원인 확인 후 교체 판단 |
| vacuum이 못 따라가고 있나? | `n_dead_tup` 추세, `pg_stat_progress_vacuum`, autovacuum 로그 | 설정·부하·horizon 확인 |
| XID 시계가 위험한가? | `age(datfrozenxid)`, 테이블별 `age(relfrozenxid)` | horizon 잡는 범인 제거 → VACUUM |
| 지금 세션을 세워도 되나? | 락 수준 표(4.2) | pg_repack 또는 시간대 이동 |

이 네 개를 한 화면에 놓지 않으면, 대개 두 번째 질문의 답("vacuum은 정상")을 첫 번째 질문의 답으로 착각한다. 그게 1.1의 표다.

---

## 2. 내부 동작 원리

### 2.1 UPDATE는 덮어쓰기가 아니다

MVCC에서 `UPDATE`는 기존 행을 고치는 게 아니라 **새 버전을 쓰고, 옛 버전의 `xmax`에 자기 XID를 찍는** 일이다. `DELETE`는 옛 버전에 `xmax`만 찍는다. 둘 다 행은 그대로 남아 있고, "죽었다"는 표시만 붙는다.

죽은 버전은 두 조건이 맞을 때만 지울 수 있다.

1. 그것을 볼 수 있는 트랜잭션이 하나도 남아 있지 않다 (xmin horizon 아래로 내려갔다).
2. 그 페이지를 vacuum이 실제로 스캔했다 (visibility map에서 all-visible이면 건너뛴다).

지워지면 그 공간은 **파일 안에서** 빈 칸이 되고, Free Space Map에 기록돼 다음 INSERT/UPDATE가 그 자리를 먼저 쓴다. 그래서 "지웠는데 파일이 그대로"는 정상이다. 파일 크기는 **한 번 올라간 최고점**을 기억한다. 예외는 파일 끝의 페이지들이 통째로 비었을 때의 트렁케이션 정도다(문서 25.1.2: 표준 VACUUM은 OS에 공간을 돌려주지 않는다, 끝 페이지가 완전히 비고 배타 락을 쉽게 잡을 수 있는 특별한 경우만 예외).

즉 **VACUUM은 "재사용 가능"을 만들고, "축소"는 만들지 않는다.** 이 문장이 이 글 전체의 전제다.

### 2.2 그래서 bloat는 어디서 남나

`n_dead_tup`이 0인데 파일이 큰 경우는 대개 넷 중 하나다.

1. **최고점을 기억한다.** 과거에 한 번 크게 부풀었고(대량 UPDATE·배치 재적재), 그 뒤로는 그 공간을 재사용하며 산다. 지금 dead tuple이 0인 것은 회복의 증거가 아니다.
2. **페이지 분산.** 빈 칸이 페이지마다 조금씩 흩어져 있으면, 한 페이지를 채울 만큼 연속된 공간이 없다. 행 하나가 페이지 하나에 걸쳐 저장되지 않으므로, 빈 공간이 30%여도 새 행이 안 들어가는 페이지가 생긴다. `fillfactor`를 낮춰 두는 이유가 여기 있다(HOT 업데이트가 같은 페이지에서 끝나게).
3. **vacuum이 부하를 못 따라간다.** 갱신 속도가 vacuum 처리 속도보다 높으면 dead tuple이 쌓이고, 그 사이 파일은 계속 자란다. 이때는 `n_dead_tup`이 0이 아니다. 1.1의 표와 구분해야 한다.
4. **horizon이 고정됐다.** 커밋 안 한 트랜잭션 하나, prepared transaction, 안 쓰는 복제 슬롯이 옛 스냅샷을 붙잡으면 vacuum은 그 뒤의 dead tuple을 하나도 못 지운다. 이 경우 `n_dead_tup`이 줄지 않고, **XID 나이도 같이 멈추지 않는다**(아래 2.4).

### 2.3 freeze: 32비트 카운터를 다시 감는 일

XID는 32비트다. 정상 XID 공간은 끝이 없는 원이고, 어떤 행이든 **만들어진 뒤 20억 트랜잭션까지는 "과거"로 보인다.** 그보다 오래 살아남으면 갑자기 "미래"가 되어 보이지 않게 된다(문서 25.1.5가 이 표현 그대로 설명한다).

그래서 PostgreSQL은 `FrozenTransactionId`라는 특별한 XID를 예약한다. 어떤 정상 XID보다도 항상 오래된 것으로 취급되므로, 얼어붙은(frozen) 행 버전은 랩어라운드와 무관하게 계속 보인다. 9.4 이후는 행의 `xmin`을 실제로 바꾸지 않고 **플래그 비트만 세운다**(그래서 `xmin`을 forensic하게 읽을 수 있다).

freeze는 vacuum이 한다. 다만 아무 페이지나 스캔해서는 안 되고, **all-visible이지만 all-frozen이 아닌 페이지까지 훑는 aggressive vacuum**이 필요하다. 그 시점을 정하는 것이 `vacuum_freeze_table_age`이고, 그보다 강제로 앞당기는 것이 `autovacuum_freeze_max_age`다.

| 값 | 기본값 | 의미 |
|---|---|---|
| `autovacuum_freeze_max_age` | 2억 | 이 나이를 넘긴 테이블은 **autovacuum이 꺼져 있어도** 강제 vacuum된다 |
| `vacuum_freeze_table_age` | 1.5억 | 이만큼 지나면 aggressive 전략. 유효 상한은 `0.95 × autovacuum_freeze_max_age` |
| `vacuum_freeze_min_age` | 5천만 | 이보다 젊은 행은 얼리지 않는다(곧 다시 바뀔 테니) |
| 경고 로그 | 4천만 남았을 때 | `database "mydb" must be vacuumed within ...` |
| 신규 XID 발급 중단 | 300만 남았을 때 | `database is not accepting commands to avoid wraparound data loss` |

`age()`가 재는 것은 **그 DB에서 가장 오래된 미동결 XID로부터 지금까지의 트랜잭션 수**다. DB 단위 값은 `pg_database.datfrozenxid`, 테이블 단위 값은 `pg_class.relfrozenxid`이고, 전자는 후자의 최솟값이다. 그래서 **한 테이블만 뒤처져도 DB 전체의 시계가 그 테이블에 묶인다.**

multixact는 별도 시계다. 같은 32비트 카운터지만 기본값이 다르다(`autovacuum_multixact_freeze_max_age` 4억). 그리고 회원 저장 영역이 약 10 GB를 넘으면 모든 테이블에 aggressive scan이 더 자주 걸리고, 20 GB 근처에서 랩어라운드다. XID 경고와 같은 4천만/300만 임계값이 MXID에도 적용되는데, **차이는 XID 고갈은 모든 쓰기를 막고 MXID 고갈은 행 잠금이 필요한 쓰기만 막는다**는 점이다. 그래서 MXID 쪽은 "일부 배치만 실패"로 나타나 원인을 늦게 찾는다.

### 2.4 두 시계가 어긋나는 지점

dead tuple이 0인데 `age(datfrozenxid)`가 안 줄어드는 상황은 모순이 아니다. vacuum이 dead tuple을 지우는 것과 `relfrozenxid`를 전진시키는 것은 **다른 조건**에서 일어난다.

- dead tuple 제거: horizon 아래로 내려간 것만, 스캔한 페이지만.
- `relfrozenxid` 전진: **미동결 XID가 있을 수 있는 모든 페이지**를 스캔해야 한다(all-frozen 페이지는 건너뛸 수 있다).

그래서 "vacuum은 매일 도는데 나이만 올라간다"면, 도는 vacuum이 aggressive가 아니거나(=`vacuum_freeze_table_age`에 못 미침), 어떤 세션이 horizon을 잡고 있거나, 테이블이 너무 커서 한 번의 aggressive vacuum이 naptime 안에 못 끝나는 것이다.

한 가지 더. **bloat 정리는 XID를 전진시키지 않는다.** pg_repack으로 테이블을 새로 써도 `datfrozenxid`를 올려 주는 것은 VACUUM이다. 두 작업을 "용량 정리" 한 줄로 묶으면, 용량은 줄고 XID는 그대로인 상태를 정상으로 착각하게 된다.

### 2.5 pg_repack이 하는 일

`VACUUM FULL`과 `CLUSTER`는 새 파일을 쓰고 갈아끼우는 방식이라 결과는 확실하지만, 작업 내내 `ACCESS EXCLUSIVE` 락을 잡는다. pg_repack은 같은 "새로 쓰고 갈아끼우기"를 **짧은 배타 락 두 번**으로 쪼갠다.

전체 테이블 재작성 순서(문서 Details):

1. 원본의 변경을 기록할 **로그 테이블**을 만든다.
2. 원본에 **트리거**를 달아 INSERT/UPDATE/DELETE를 로그로 흘린다.
3. 원본의 모든 행을 담은 **새 테이블**을 만든다.
4. 새 테이블에 **인덱스**를 만든다.
5. 로그에 쌓인 변경을 새 테이블에 **재적용**한다.
6. 시스템 카탈로그에서 두 테이블(과 인덱스·TOAST)을 **스왑**한다.
7. 원본을 **DROP**한다.

락은 1~2단계 시작과 6~7단계 마무리에만 `ACCESS EXCLUSIVE`로 잡히고, 그 사이는 **`SHARE UPDATE EXCLUSIVE`**다. 그래서 SELECT·INSERT·UPDATE·DELETE는 통과하고, **DDL은 막힌다**(그게 이 락을 잡는 이유다).

인덱스만 재작성하는 모드는 다르다. `CREATE INDEX CONCURRENTLY`로 새 인덱스를 만들고 카탈로그에서 갈아끼운 뒤 옛 것을 지운다. 테이블은 건드리지 않으므로 bloat가 테이블 본체에 있다면 이 모드로는 안 줄어든다.

요구사항과 제약은 미리 확인해야 한다.

| 항목 | 내용 |
|---|---|
| 대상 테이블 | **PK 또는 NOT NULL 컬럼의 UNIQUE 전체 인덱스**가 있어야 한다. 없으면 `ERROR: relation ... must have a primary key or not-null unique keys` |
| 디스크 | 대상 테이블+인덱스의 **약 2배** 여유. 1 GB면 2 GB 더 |
| 확장 | 대상 DB에 `CREATE EXTENSION pg_repack`. 바이너리와 라이브러리 버전이 맞아야 한다(불일치 시 `program ... does not match database library`) |
| 권한 | 슈퍼유저 또는 테이블 소유자. 소유자로 돌릴 때는 `--no-superuser-check` |
| 지원 버전 | pg_repack 1.5.3 기준 PostgreSQL 9.5~18 |
| 안 되는 것 | temp 테이블, GiST 인덱스로의 CLUSTER, 작업 중 대상 테이블 DDL |
| 동시 실행 | 같은 테이블에 두 개를 동시에 돌리면 데드락 위험으로 거부된다 |

---

## 3. 실제 SQL

아래는 PG 16 기준이다. 뷰 컬럼은 버전에 따라 늘어나므로(예: `pg_stat_progress_vacuum`은 17에서 진행 항목이 개편됐다) 쓰기 전에 `\d+ 뷰이름`으로 한 번 확인한다.

### 3.1 bloat 후보 찾기 (추정 → 확정)

먼저 넓게 훑는다. `pg_class.relpages`(8 KB 페이지 수)와 `reltuples`, `pg_stats.avg_width`로 행 폭을 어림해 "이 정도면 수상하다"를 고른다.

```sql
WITH t AS (
  SELECT c.oid, c.relname, c.relpages, c.reltuples,
         coalesce(sum((1 - s.null_frac) * s.avg_width), 0) AS row_width
  FROM pg_class c
  JOIN pg_namespace n ON n.oid = c.relnamespace
  LEFT JOIN pg_stats s
         ON s.schemaname = n.nspname AND s.tablename = c.relname
  WHERE c.relkind = 'r'
    AND n.nspname NOT IN ('pg_catalog', 'information_schema')
  GROUP BY 1, 2, 3, 4
)
SELECT relname,
       pg_size_pretty(relpages::bigint * 8192)                       AS total,
       reltuples::bigint                                             AS est_rows,
       round(relpages::numeric * 8192
             / nullif(reltuples * (24 + row_width), 0), 2)           AS bloat_ratio_est
FROM t
WHERE reltuples > 10000
ORDER BY relpages DESC
LIMIT 20;
```

`bloat_ratio_est`는 **추정**이다. `24`는 헤더, `row_width`는 평균 폭, 실제로는 정렬 패딩과 아이템 포인터(4 B)가 더 붙는다. 1.0에 가까우면 정상, 2.0이면 대략 두 배로 봤다는 뜻이지 "두 배"라는 확정이 아니다. `reltuples`가 `-1`이거나 오래됐으면 이 값 자체가 무의미하다.

확정은 `pgstattuple`로 한다. 테이블 전체를 읽는 `pgstattuple()`은 정확하지만 그만큼 느리고, `pgstattuple_approx()`는 visibility map을 이용해 **all-visible 페이지는 정확히, 나머지는 근사**로 센다(문서가 밝힌 근사 조건).

```sql
CREATE EXTENSION IF NOT EXISTS pgstattuple;

-- 근사: 큰 테이블 1차 판정용
SELECT table_len,
       tuple_count, tuple_len, tuple_percent,
       dead_tuple_count, dead_tuple_len, dead_tuple_percent,
       free_space, free_percent,
       scanned_percent
FROM pgstattuple_approx('public.orders');

-- 정확: 판정이 애매하거나 작은 테이블
SELECT * FROM pgstattuple('public.orders');

-- 인덱스는 다른 함수다
SELECT * FROM pgstatindex('public.orders_pkey');
```

읽는 법은 세 칸이다. `dead_tuple_percent`가 높으면 **지금 vacuum이 밀리고 있다**(2.2의 3번). `dead_tuple_percent`는 낮은데 `free_percent`가 높으면 **회수는 됐고 공간이 흩어져 있다**(2.2의 1·2번). 후자가 교체를 검토하는 자리다. `scanned_percent`가 낮으면 근사값의 신뢰도도 그만큼 낮다.

### 3.2 autovacuum이 실제로 무슨 일을 하는지

```sql
SELECT pid, relid::regclass AS tbl, phase,
       heap_blks_total, heap_blks_scanned, heap_blks_vacuumed,
       index_vacuum_count, num_dead_tuples, max_dead_tuples
FROM pg_stat_progress_vacuum;
```

`phase`가 `scanning heap`에 오래 머물면 그 테이블은 크고, `vacuuming indexes`에서 멈춰 있으면 인덱스가 많다는 뜻이다. `heap_blks_vacuumed`가 `heap_blks_scanned`보다 훨씬 작으면 대부분 페이지를 스캔만 하고 지운 게 없다 — all-visible 페이지를 훑는 aggressive vacuum의 모습이다.

발동 여부는 로그로 남긴다.

```sql
ALTER SYSTEM SET log_autovacuum_min_duration = '10s';
SELECT pg_reload_conf();
```

```sql
-- 최근 vacuum 이력과 남은 dead tuple
SELECT relname, n_live_tup, n_dead_tup,
       last_vacuum, last_autovacuum, last_analyze, last_autoanalyze,
       vacuum_count, autovacuum_count
FROM pg_stat_user_tables
ORDER BY n_dead_tup DESC
LIMIT 20;
```

`last_autovacuum`이 계속 갱신되는데 `n_dead_tup`이 줄지 않으면 2.2의 4번(horizon)을 의심한다.

### 3.3 XID 감시: DB부터 보고, 테이블로 내려간다

```sql
-- DB 단위. 여기가 위험하면 나머지는 의미가 없다
SELECT datname,
       age(datfrozenxid)                AS xid_age,
       round(100.0 * age(datfrozenxid)
             / current_setting('autovacuum_freeze_max_age')::numeric, 1) AS pct_of_freeze_max
FROM pg_database
ORDER BY 2 DESC;
```

```sql
-- 테이블 단위. 문서가 제시하는 형태에 크기·MXID를 붙였다
SELECT c.oid::regclass AS table_name,
       greatest(age(c.relfrozenxid), age(t.relfrozenxid)) AS xid_age,
       mxid_age(c.relminmxid)                            AS mxid_age,
       pg_size_pretty(pg_total_relation_size(c.oid))     AS total_size
FROM pg_class c
LEFT JOIN pg_class t ON c.reltoastrelid = t.oid
WHERE c.relkind IN ('r', 'm')
ORDER BY 2 DESC
LIMIT 20;
```

TOAST를 `LEFT JOIN`으로 붙여 `greatest`로 묶는 이유는, TOAST에 옛 XID가 남아 있으면 그 테이블의 나이가 TOAST 쪽으로도 잡히기 때문이다. 문서 예제가 그 형태다.

`pct_of_freeze_max`는 **참고값**이다. `autovacuum_freeze_max_age`는 클러스터 기본값이고, 테이블별 storage parameter로 더 낮게 잡아 둔 테이블이 있으면 그 테이블은 표시된 비율보다 먼저 강제 vacuum된다.

이제 **horizon을 잡는 범인**을 찾는다. 네 곳이다.

```sql
-- 1) 오래 열려 있는 트랜잭션 (backend_xmin 이 옛 스냅샷을 붙잡는다)
SELECT pid, usename, state, xact_start,
       now() - xact_start                    AS xact_age,
       age(backend_xid)                      AS xid_age,
       age(backend_xmin)                     AS xmin_age,
       left(query, 60)                       AS query
FROM pg_stat_activity
WHERE backend_xmin IS NOT NULL OR backend_xid IS NOT NULL
ORDER BY greatest(age(backend_xid), age(backend_xmin)) DESC NULLS LAST;

-- 2) prepared transaction (커밋도 롤백도 안 된 채 남은 것)
SELECT gid, prepared, owner, database, age(transactionid) AS xid_age
FROM pg_prepared_xacts
ORDER BY 5 DESC;

-- 3) 복제 슬롯 (구독자가 죽어 있으면 xmin을 계속 붙잡는다)
SELECT slot_name, slot_type, active, plugin,
       age(xmin)         AS xmin_age,
       age(catalog_xmin) AS catalog_xmin_age
FROM pg_replication_slots
ORDER BY greatest(age(xmin), age(catalog_xmin)) DESC NULLS LAST;

-- 4) standby 피드백 (hot_standby_feedback = on 이면 primary가 standby의 xmin을 존중한다)
SELECT pid, application_name, state, backend_xmin, age(backend_xmin) AS xmin_age
FROM pg_stat_replication;
```

1번의 `state`가 `idle in transaction`인 세션이 `xact_start`가 몇 시간 전이면, 그 뒤의 모든 vacuum은 그 지점에서 멈춘다. 애플리케이션 커넥션 풀의 `idle_in_transaction_session_timeout`을 안 걸어 둔 시스템에서 자주 나온다(기본값은 0, 즉 무제한).

### 3.4 pg_repack 실행: 준비 → 리허설 → 본작업 → 확인

```bash
# 0) 확장과 권한, 대상 조건을 먼저 확인한다
psql -d shop -c "SELECT extversion FROM pg_extension WHERE extname = 'pg_repack'"
psql -d shop -c "SELECT conname, contype FROM pg_constraint
                 WHERE conrelid = 'public.orders'::regclass AND contype IN ('p','u')"

# 1) 무엇을 할지 먼저 출력만 (락 없음)
pg_repack -d shop --table public.orders --dry-run

# 2) 온라인 VACUUM FULL 상당 — 정렬 없이 행만 다시 패킹
pg_repack -d shop --table public.orders --no-order \
          --jobs 4 --wait-timeout 5 --no-kill-backend

# 3) 특정 컬럼 순서로 다시 깔기 (온라인 CLUSTER 효과)
pg_repack -d shop --table public.orders --order-by "created_at" --jobs 4

# 4) 테이블은 그대로 두고 인덱스만 (CONCURRENTLY 경로)
pg_repack -d shop --table public.orders --only-indexes --jobs 4
```

옵션에서 운영 판단이 갈리는 것만 짚는다.

| 옵션 | 기본 | 언제 바꾸나 |
|---|---|---|
| `--wait-timeout` | 60초 | 짧게 줄이면 시작·마무리 락을 빨리 포기한다. 대신 **그만큼 자주 실패**한다 |
| `--no-kill-backend` | off(죽인다) | 켜면 락을 못 잡았을 때 다른 세션을 죽이는 대신 **건너뛴다**. 업무 시간엔 이쪽 |
| `--jobs` | 1 | 인덱스 병렬 생성. 코어·I/O 여유가 있을 때만. `--only-indexes`·`--index`와는 같이 못 쓴다 |
| `--no-analyze` | off(분석한다) | 끝나고 ANALYZE를 자동 실행한다. 별도 통계 창이 있으면 끈다 |
| `--switch-threshold` | 미지정 | 쓰기가 많은 테이블에서 로그 재적용이 못 따라갈 때 조기 스위치 |
| `--no-superuser-check` | off | 테이블 소유자로 돌릴 때 (1.5.2부터 비슈퍼유저 허용) |

본작업 뒤에는 **세 가지를 확인**한다.

```sql
-- 1) 크기가 줄었나 (줄지 않았다면 대상이 틀렸거나 인덱스가 대부분이었다)
SELECT pg_size_pretty(pg_total_relation_size('public.orders')) AS after_size;

-- 2) 파일이 실제로 교체됐나 (같으면 스왑이 안 일어난 것)
SELECT relfilenode, relfrozenxid FROM pg_class WHERE oid = 'public.orders'::regclass;

-- 3) 잔여물이 남았나
SELECT tgname, tgrelid::regclass FROM pg_trigger WHERE tgname LIKE 'repack_trigger%';
SELECT tablename FROM pg_tables WHERE schemaname = 'repack';
```

`relfilenode`는 재작성 때 새 파일로 바뀐다. 작업 전후 값을 비교해 두면 "성공했다는데 그대로"를 잡아낼 수 있다. `repack` 스키마의 로그 테이블과 트리거는 정상 종료 시 정리되지만, 중간에 죽으면 남는다.

실패했을 때의 정리 절차는 문서가 정해 준다. 같은 DB에서 `DROP EXTENSION pg_repack CASCADE` 후 `CREATE EXTENSION pg_repack`을 다시 한다. 남은 `repack_trigger`나 불완전 인덱스(`WARNING: Cannot create index ... already exists`)도 이 절차로 정리된다. 즉 **pg_repack이 남긴 객체를 손으로 지우지 않는다**는 것이 기본 규칙이고, 손으로 지워야 하는 건 문서가 `DROP INDEX`로 지목한 경우뿐이다.

관리형 서비스에서는 여기서 한 번 더 확인한다. 확장이 설치돼 있는지(`extversion`)와 **바이너리를 실행할 수 있는 경로가 있는지**는 별개다. 둘 중 하나가 없으면 pg_repack은 선택지가 아니다.

### 3.5 300만이 남았을 때의 비상 순서

먼저 사실 하나. 경고(4천만)와 차단(300만) 사이에는 **약 3,970만 트랜잭션**의 여유가 있다. 초당 1,000 커밋이면 11시간 남짓이고, 초당 100 커밋이면 닷새가 넘는다. 즉 "차단됐다"는 것은 대개 **경고를 몇 번이나 흘려본 결과**지 갑자기 온 사고가 아니다.

차단 상태에서도 읽기 전용 트랜잭션과 `VACUUM`은 정상 동작한다. 그래서 복구는 셧다운 없이 된다. 문서가 제시하는 순서는 이렇다.

1. `pg_prepared_xacts`에서 `age(transactionid)`가 큰 것을 커밋하거나 롤백한다.
2. `pg_stat_activity`에서 `age(backend_xid)`·`age(backend_xmin)`이 큰 트랜잭션을 끝낸다(필요하면 `pg_terminate_backend`).
3. `pg_replication_slots`에서 `age(xmin)`·`age(catalog_xmin)`이 큰 슬롯을 지운다. **아직 살아 있는 복제본의 슬롯을 지우면 그 복제본은 재구축이 필요하다.**
4. 대상 DB에서 `VACUUM`을 돌린다. DB 전체가 가장 단순하고, 시간을 줄이려면 나이 든 테이블만 골라도 된다.
5. 복구 후 autovacuum 설정을 고쳐 같은 일이 반복되지 않게 한다.

여기서 **하지 말아야 하는 것**이 문서에 명시돼 있다.

| 금지 | 이유 |
|---|---|
| `VACUUM FULL` | XID를 요구하므로 이 상황에서는 실패한다. 슈퍼유저 모드에서는 XID를 소비해 위험을 키운다 |
| `VACUUM FREEZE` | 정상 동작에 필요한 최소 작업보다 더 많이 한다 |
| postmaster 정지 후 single-user mode | PG 16 문서는 "typical scenarios에서는 더 이상 필요 없고, 피하는 게 좋다"고 적는다. 랩어라운드 보호 장치가 꺼진 채로 도는 것이 더 위험하다 |

그리고 `VACUUM`은 **슈퍼유저로 돌린다**. 일반 사용자로 돌리면 시스템 카탈로그를 처리하지 못해 `datfrozenxid`가 전진하지 않는다(문서가 HINT로 짚는 부분이다).

---

## 4. 실무 결론 및 체크리스트

### 4.1 판단 순서

bloat 알람이 왔을 때 내가 보는 순서다. 앞 단계를 건너뛰면 뒤 단계가 전부 헛수고가 된다.

1. **실제로 부풀었나** — 3.1로 후보를 좁히고 `pgstattuple_approx`로 확정. `free_percent`가 아니라 `dead_tuple_percent`부터 본다.
2. **XID는 괜찮나** — 3.3의 DB 단위 쿼리. 여기가 위험하면 용량은 뒤로 미룬다.
3. **누가 horizon을 잡고 있나** — 3.3의 네 쿼리. 범인이 있으면 교체 작업도 소용없다(교체 중 로그 재적용만 늘어난다).
4. **vacuum이 밀리나, 흩어졌나** — 밀리면 설정·부하(2.2의 3·4), 흩어졌으면 교체(2.2의 1·2).
5. **교체할 수단을 고른다** — 4.2 표. 잠금 허용 시간과 디스크 여유가 결정한다.
6. **작업 뒤에도 두 시계를 다시 본다** — 크기와 `age(datfrozenxid)`는 별개다(2.4).

### 4.2 수단 비교

| 수단 | 잠금 | 추가 디스크 | 되돌리기 | 남는 것 |
|---|---|---|---|---|
| `VACUUM` | `SHARE UPDATE EXCLUSIVE` | 없음 | 필요 없음 | 공간 재사용, 통계 |
| `VACUUM FULL` | **`ACCESS EXCLUSIVE` (전 구간)** | 테이블 크기만큼 | 어려움(중간 실패 시 원본 유지) | 파일 축소 |
| `CLUSTER` | **`ACCESS EXCLUSIVE` (전 구간)** | 테이블 크기만큼 | 어려움 | 물리 정렬 + 축소 |
| **`pg_repack`** | 시작·마무리만 `ACCESS EXCLUSIVE`, 본체 `SHARE UPDATE EXCLUSIVE` | **약 2배** | 중간 실패 시 정리 절차 필요 | 로그 테이블·트리거(정상 종료 시 정리) |
| `pg_repack --only-indexes` | 인덱스 `CONCURRENTLY` 경로 | 인덱스 크기만큼 | 인덱스 재생성 | 없음(테이블 bloat는 그대로) |
| `ALTER TABLE ... SET (fillfactor=...)` + 재작성 | 재작성 시 배타 | 테이블 크기만큼 | 어려움 | 이후 갱신이 같은 페이지에 머묾 |
| `TRUNCATE` / 파티션 `DROP` | `ACCESS EXCLUSIVE`(짧음) | 없음 | **데이터 소실** | 파일 즉시 반환. 보존 주기가 있는 테이블에만 |

표에서 운영상 중요한 건 두 번째 줄과 세 번째 줄의 차이다. `VACUUM FULL`과 `CLUSTER`는 **결과가 가장 확실하고 가장 위험**하다. 61 GB 테이블이면 그 시간 동안 그 테이블을 쓰는 모든 세션이 멈춘다. `pg_repack`은 그 시간을 잘게 쪼개는 대신, 2배 디스크와 실패 시 정리 절차를 대가로 받는다.

### 4.3 주기별 체크리스트

**매일 (자동, 알람으로 받는다)**

- `age(datfrozenxid)`가 `autovacuum_freeze_max_age`의 50%·75%를 넘었는가
- `pg_prepared_xacts`에 1시간 넘은 항목이 있는가
- `pg_replication_slots`에 `active = false`인데 `age(xmin)`이 큰 슬롯이 있는가
- `idle in transaction` 세션이 30분을 넘긴 것이 있는가

**매주**

- `n_dead_tup` 상위 20개 테이블의 추세(절대값이 아니라 증가세)
- `pg_stat_progress_vacuum`에 오래 머무는 작업이 있는가
- `log_autovacuum_min_duration`으로 남은 로그에서 "index scans" 또는 "skipped" 비중

**월 1회**

- `pgstattuple_approx`로 상위 테이블의 `free_percent` 측정(추정 쿼리가 아니라 실측으로)
- `fillfactor`가 낮아야 할 테이블(잦은 UPDATE, HOT 후보)이 기본값 100으로 남아 있는지
- 파티션 보존 정책: `DROP`/`DETACH`로 지울 수 있는 것을 `DELETE`로 지우고 있지 않은지
- pg_repack 바이너리·확장 버전 일치, 대상 테이블의 PK/UNIQUE 존재

**교체 작업 전 (그날)**

- 디스크 여유가 **대상의 2배**인가 (`pg_repack` 요구사항)
- `--wait-timeout`·`--no-kill-backend` 값을 정했는가(업무 시간이면 건너뛰게)
- `--dry-run`으로 대상 목록을 눈으로 확인했는가
- 작업 중 그 테이블에 DDL을 돌리는 배포가 예정돼 있지 않은가
- 작업 뒤 `relfilenode`·크기·잔여물을 확인할 사람과 시간을 정했는가

### 4.4 자주 밟는 함정

1. **`n_dead_tup = 0`을 "bloat 없음"으로 읽는다.** vacuum이 치운 결과일 뿐이다. 크기는 `pgstattuple`로 본다.
2. **`VACUUM`을 돌리고 "안 줄었다"고 설정을 의심한다.** 표준 VACUUM은 원래 안 줄인다. 줄이려면 교체해야 한다.
3. **`VACUUM FULL`을 피크에 돌린다.** 전 구간 배타 락이다. 61 GB면 사실상 그 테이블의 서비스 중단이다.
4. **디스크를 1.5배만 남기고 `pg_repack`을 건다.** 요구사항은 2배다. 중간에 디스크가 차면 로그 재적용 전에 실패하고 잔여물이 남는다.
5. **PK 없는 테이블에 `pg_repack`을 걸려고 한다.** 로그를 원본 행에 다시 붙일 키가 없으면 시작조차 안 된다. 로그 테이블을 설계할 때부터 PK를 둔다.
6. **교체만 하고 XID를 안 본다.** bloat 정리는 freeze를 대신하지 않는다. 두 지표를 같은 화면에 둔다.
7. **경고 로그를 "언젠가 치우면 되는 것"으로 넘긴다.** 4천만에서 300만까지는 생각보다 짧고, 차단되면 쓰기가 전부 멈춘다. 경고는 그때가 **마지막으로 여유 있을 때**라는 뜻이다.
8. **복제 슬롯을 남겨 둔 채 vacuum이 안 된다고 한다.** 안 쓰는 슬롯 하나가 클러스터 전체의 horizon을 잡는다.

### 4.5 알람 임계값 (제안)

아래 값은 **내가 쓰는 제안**이고, 문서에 있는 값은 마지막 두 줄(4천만·300만)과 `autovacuum_freeze_max_age` 기본값 2억뿐이다.

| 지표 | 주의 | 위험 | 근거 |
|---|---|---|---|
| `age(datfrozenxid)` / `autovacuum_freeze_max_age` | 50% | 75% | 강제 vacuum 전에 손쓸 창을 남긴다 |
| `age(datfrozenxid)` 절대값 | 1억 | 1.5억 | 기본값 기준 50%·75% |
| 남은 트랜잭션 | 4천만 (문서 경고) | 300만 (문서 차단) | PG 16 문서 25.1.5 |
| `pg_prepared_xacts` 최고 나이 | 1시간 | 6시간 | 운영 정책값 |
| `idle in transaction` 최장 | 10분 | 60분 | `idle_in_transaction_session_timeout` 후보 |
| `active=false` 슬롯의 `age(xmin)` | 1천만 | 5천만 | 복제 중단 판단과 함께 |
| 테이블 `free_percent` (`pgstattuple_approx`) | 30% | 50% | 교체 검토선. 크기 10 GB 이상일 때만 |
| `dead_tuple_percent` | 10% | 25% | vacuum 지연 신호 |

`free_percent` 임계값은 테이블 크기와 함께 봐야 한다. 1 GB 테이블의 50%는 500 MB라 교체 비용이 싸고, 500 GB 테이블의 20%는 100 GB라 임계값을 낮게 잡는 게 맞다. 그래서 절대 비율보다 **"회수 가능한 바이트"**로 알람을 만들고, 그 값을 `테이블 크기 × free_percent`로 계산하는 편이 낫다.

---

## 5. 정리

정리하면서 다시 확인한 것 세 가지다.

- **VACUUM은 재사용을 만들고, 축소는 만들지 않는다.** 파일 크기는 최고점을 기억한다. 이걸 받아들이면 "안 줄어든다"는 말이 더 이상 버그가 아니다.
- **bloat와 XID는 다른 시계다.** 크기가 정상이어도 `age(datfrozenxid)`는 오르고, 교체를 해도 그 나이는 VACUUM이 올린다. 두 지표를 같은 화면에 두지 않으면 언제나 한쪽을 놓친다.
- **pg_repack은 "락을 없앤 VACUUM FULL"이 아니라 "락을 쪼갠 교체"다.** 대가는 2배 디스크와, 실패했을 때 정리해야 하는 로그 테이블·트리거다. 그래서 작업 전에 `--dry-run`과 디스크 확인이 필수 절차가 된다.

이 내용을 포함해 실무 치트시트로 정리한 전자책 시리즈도 준비해 두었습니다.

---

**네이버 블로그용 추천 제목**

1. VACUUM은 왜 공간을 돌려주지 않을까 — pg_repack 온라인 재작성과 XID 랩어라운드 예방
2. PostgreSQL bloat 실무: pgstattuple로 확정하고 pg_repack으로 교체하기, 그리고 age(datfrozenxid) 감시

**태그**

`#PostgreSQL` `#pg_repack` `#autovacuum` `#bloat` `#XID랩어라운드` `#MVCC` `#VACUUM` `#DB운영` `#DBA` `#PostgreSQL튜닝`
