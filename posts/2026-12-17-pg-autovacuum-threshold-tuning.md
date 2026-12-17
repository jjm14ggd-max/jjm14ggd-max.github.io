---
title: "autovacuum이 3만 건을 그냥 두고 간 이유 — 임계값 50 + 0.2×N 실측 (PostgreSQL 16.2)"
date: 2026-12-17
series: "실무 튜닝 체크리스트 05 · autovacuum 임계값"
tags: [PostgreSQL, autovacuum, VACUUM, bloat, 실행계획, DBA]
summary: "20만 행 테이블에서 15%(3만 건)를 지웠는데 autovacuum이 60초 동안 아무것도 하지 않았다. 이유는 기본 임계값 공식(50 + 0.2 × reltuples = 40,050건)이다. 테이블별 scale_factor를 0.02로 낮춰 20초 만에 30,000건을 회수한 기록, 그리고 임계값을 낮춰도 안 지워질 때의 진짜 원인(긴 트랜잭션의 xmin)을 6회 연속 무효 배큠 로그로 확인한 실측."
---

> **실무 튜닝 체크리스트 05 · autovacuum 임계값**
>
> - **대상**: PostgreSQL **16.2** · 200,000행 테이블, 15% 삭제 → 25% 삭제
> - **환경**: 로컬 클러스터 1개, `autovacuum_naptime=5s`(기본 60s보다 촘촘히), `log_autovacuum_min_duration=0`으로 모든 배큠 기록
> - **도구**: [테이블·인덱스 용량 계산기](/tools/db-size-calc/) · [PostgreSQL 실행계획 병목 분석기](/tools/explain-analyzer/) · [무료 VACUUM 미니랩](https://minidata.gumroad.com/l/free-postgresql-vacuum-mini-lab)
> - **결론부터**: 기본 설정에서 autovacuum은 **행 수의 20%가 죽어야** 깨어난다. 20만 행 테이블이면 **40,050건**. 그 아래에서는 3만 건이 쌓여도 조용하다. 테이블별 `autovacuum_vacuum_scale_factor=0.02` 하나로 임계값이 4,050건이 되고, 회수는 20초 안에 끝났다.

---

## 1. 3만 건을 지웠는데 아무 일도 안 일어났다

운영에서 흔한 장면이다. 20만 행짜리 테이블에서 오래된 15%를 정리했다. `n_dead_tup`은 30,000으로 올라갔고, 그 뒤로 아무 일도 일어나지 않았다.

```
t_delete_end  10:43:53  live=170000 | dead=30000 | last_av=10:43:34 | count=1
t_after_30s   10:44:23  live=170000 | dead=30000 | last_av=10:43:34 | count=1
t_after_60s   10:44:54  live=170000 | dead=30000 | last_av=10:43:34 | count=1
```

1분 동안 `n_dead_tup`이 **30,000에서 1도 안 움직였다.** `last_autovacuum`도 `autovacuum_count`도 그대로다. autovacuum이 죽은 게 아니다. **일할 조건이 안 됐다.**

## 2. 임계값은 "행 수의 20%"다 — 20만 행이면 4만 50건

autovacuum이 테이블을 집을지 말지는 이 식으로 정해진다.

```
n_dead_tup > autovacuum_vacuum_threshold + autovacuum_vacuum_scale_factor × reltuples
```

기본값은 `threshold = 50`, `scale_factor = 0.2`다. 20만 행 테이블에 그대로 넣으면:

| 항목 | 값 |
|---|---|
| `reltuples` (추정 행 수) | 200,000 |
| 고정 임계값 | 50 |
| 비율 임계값 (0.2 × 200,000) | 40,000 |
| **합계 — 이만큼 죽어야 배큠 시작** | **40,050** |
| 실제 죽은 행 | 30,000 |

3만 건은 4만 50건에 **1만 건 모자란다.** 그래서 autovacuum은 정확히, 의도대로, 아무것도 하지 않았다.

> "20%"라는 비율이 작은 테이블에서는 합리적이다. 문제는 **테이블이 커질수록 임계값이 같이 커진다**는 점이다. 1,000만 행 테이블이면 200만 건이 죽어야 첫 배큠이 돈다. 그때까지 인덱스는 죽은 항목을 계속 들고 있고, 스캔은 그만큼 느려진다.

## 3. 삽입 트리거 배큠과 혼동하지 말 것

측정 중에 헷갈리기 쉬운 지점이 하나 나왔다. 표를 만들고 20만 행을 넣은 직후 이미 배큠이 **한 번** 돌아 있었다.

```
10:43:33  INSERT 200,000 → ANALYZE
10:43:34  automatic vacuum of table "lab2": tuples: 0 removed, 200000 remain   ← count=1
10:43:53  DELETE 30,000
10:44:54  (여전히 count=1)
```

PostgreSQL 13부터는 **삽입만으로도** autovacuum이 돌 수 있다(`autovacuum_vacuum_insert_threshold`, 기본 1,000 + `insert_scale_factor` 0.2 × 행 수). 새로 만든 테이블이 "배큠이 이미 돌았는데 왜 또 안 도나" 싶을 때, 그 한 번은 삽입 트리거일 수 있다.

그래서 확인 순서는 이렇게 잡는 게 안전하다.

1. `last_autovacuum`이 **내가 지운 시점보다 뒤인지** 본다.
2. `autovacuum_count`가 삭제 이후에 **증가했는지** 본다.
3. `n_dead_tup`이 그대로면 **임계값 미달**이거나, 돌았는데 못 지운 것이다(5절).

이 실측에서는 삭제 이후 `autovacuum_count`가 1에서 움직이지 않았다. 미달이 확정이다.

## 4. 처방 1 — 테이블별 `scale_factor`를 낮춘다

전역 설정을 건드리면 작은 테이블까지 자주 배큠이 돌아 부하가 커진다. 큰 테이블만 골라서 조이는 편이 낫다.

```sql
ALTER TABLE lab2 SET (autovacuum_vacuum_scale_factor = 0.02, autovacuum_vacuum_threshold = 50);
```

이제 임계값은 `50 + 0.02 × 200,000 = 4,050`건이다. 30,000건은 충분히 넘는다.

```
10:44:54  ALTER TABLE ... SET (scale_factor = 0.02)
10:44:54  automatic vacuum of table "lab2": tuples: 30000 removed, 170000 remain
10:44:54  상태: live=170000 | dead=0 | last_av=10:44:54 | count=2
```

**설정을 바꾸고 20초 안에** 30,000건이 정리됐다. 배큠 로그에도 그대로 남는다.

```
tuples: 30000 removed, 170000 remain, 0 are dead but not yet removable
index scan needed: 3000 pages from table (60.00% of total) had 30000 dead item identifiers removed
```

60% 페이지만 손대고 끝났다. 죽은 항목이 몰려 있던 페이지가 그만큼이라는 뜻이고, `pages: 0 removed`(파일은 안 줄었다)는 나중에 `VACUUM FULL`이나 `pg_repack` 없이는 안 줄어드는 부분이다. **공간 재사용은 되지만 파일 크기는 그대로**라는 게 autovacuum의 정상 동작이다.

## 5. 처방 2 — 임계값을 낮춰도 안 지워질 때는 xmin을 본다

임계값을 넘겼는데도 `n_dead_tup`이 안 줄어드는 경우가 있다. 이때 원인은 대개 **오래 열려 있는 트랜잭션**이다.

`REPEATABLE READ` 트랜잭션을 하나 열어 두고(`SELECT count(*)` 후 50초 대기) 그 사이 25%(50,000건)를 지웠다. 배큠은 계속 돌았고, 매번 **0건**을 지웠다.

```
10:42:22  automatic vacuum: tuples: 0 removed, 170000 remain, 50000 are dead but not yet removable
10:42:27  automatic vacuum: tuples: 0 removed, 170000 remain, 50000 are dead but not yet removable
10:42:32  automatic vacuum: tuples: 0 removed, 170000 remain, 50000 are dead but not yet removable
10:42:37  automatic vacuum: tuples: 0 removed, 170000 remain, 50000 are dead but not yet removable
10:42:42  automatic vacuum: tuples: 0 removed, 170000 remain, 50000 are dead but not yet removable
10:42:52  automatic vacuum: tuples: 0 removed, 170000 remain, 50000 are dead but not yet removable
10:42:57  automatic vacuum: tuples: 50000 removed, 120000 remain, 0 are dead but not yet removable   ← 트랜잭션 종료 직후
```

`pg_stat_activity`에서 그 트랜잭션의 `backend_xmin`은 `736`이었다. 배큠은 자기가 지워도 되는 경계(`removable cutoff`)를 `backend_xmin`보다 뒤로 못 넘는다. 그 스냅샷을 쥔 세션이 "이 행은 아직 보여야 한다"고 말하고 있으니, 배큠 입장에서는 지울 수가 없다. 로그의 `are dead but not yet removable`가 정확히 이 상태다.

**6회 연속 무효 배큠**은 CPU와 I/O만 쓰고 아무것도 못 했다. 그래서 배큠이 안 도는 문제를 의심할 때 두 가지를 같이 봐야 한다.

```sql
-- 1) 임계값 대비 죽은 행 비율
SELECT relname,
       n_live_tup, n_dead_tup,
       round(100.0 * n_dead_tup / greatest(n_live_tup + n_dead_tup, 1), 1) AS dead_pct,
       last_autovacuum, autovacuum_count
FROM pg_stat_user_tables
WHERE n_dead_tup > 10000
ORDER BY n_dead_tup DESC;

-- 2) 배큠을 막고 있는 오래된 스냅샷
SELECT pid, state, backend_xmin, now() - xact_start AS open_for, left(query, 60)
FROM pg_stat_activity
WHERE backend_xmin IS NOT NULL
ORDER BY backend_xmin
LIMIT 10;
```

두 번째 쿼리에서 `idle in transaction` 상태로 오래 앉아 있는 세션이 보이면, 그게 배큠보다 먼저 고칠 대상이다.

## 6. 실무 권장값

| 파라미터 | 기본 | 큰 테이블(수십만 행 이상) 권장 | 이유 |
|---|---|---|---|
| `autovacuum_vacuum_scale_factor` | 0.2 | 0.02 ~ 0.05 (테이블별) | 임계값이 행 수에 비례해 커지는 것 방지 |
| `autovacuum_vacuum_threshold` | 50 | 50 ~ 1,000 | 작은 테이블의 잦은 실행 억제 |
| `autovacuum_vacuum_insert_threshold` | 1,000 | 1,000 ~ 10,000 | INSERT만 많은 테이블도 배큠 대상 |
| `autovacuum_naptime` | 60s | 15 ~ 30s | 반응 시간 단축(워커 수와 함께 조정) |
| `autovacuum_vacuum_cost_limit` | 200 | 1,000 ~ 2,000 (테이블별) | 배큠이 한 번에 더 많이 처리 |
| `autovacuum_max_workers` | 3 | 3 ~ 6 | 동시에 정리할 테이블 수 |

자주 지우는 테이블은 이렇게 한 줄로 끝낼 수 있다.

```sql
ALTER TABLE orders SET (
  autovacuum_vacuum_scale_factor = 0.02,
  autovacuum_vacuum_threshold    = 1000,
  autovacuum_vacuum_cost_limit   = 1000
);
```

주의할 점 두 가지.

- **설정은 그 테이블에만** 적용된다. 파티션 테이블이면 부모에 걸어도 자식에는 안 내려간다. 자식마다 걸거나, 부모에 걸고 재생성해야 한다.
- **`scale_factor`를 낮추면 배큠 횟수가 늘어난다.** 읽기 위주 서비스에서 쓰기 부하가 늘 수 있으니, `cost_limit`·`naptime`과 같이 조정하고 배큠 로그(`log_autovacuum_min_duration=0`으로 한 번 켜서)로 실제 소요 시간을 확인하는 게 좋다.

## 7. 재현과 확인

이 글의 수치는 모두 로컬 PostgreSQL 16.2에서 같은 순서로 다시 돌려 얻은 값이다.

```sql
CREATE TABLE lab2(id bigint primary key, status text, filler text);
INSERT INTO lab2
SELECT g, (ARRAY['PAID','READY','SHIP','DONE','CANCEL'])[1+g%5], repeat('x',150)
FROM generate_series(1,200000) g;
ANALYZE lab2;

DELETE FROM lab2 WHERE id % 100 < 15;      -- 15% = 30,000건
-- 60초 기다려도 n_dead_tup = 30000 그대로

ALTER TABLE lab2 SET (autovacuum_vacuum_scale_factor = 0.02);
-- 20초 안에 n_dead_tup = 0
```

`docker compose up` 한 번으로 같은 실험을 돌려 보고 싶으면 [무료 PostgreSQL VACUUM 미니랩](https://minidata.gumroad.com/l/free-postgresql-vacuum-mini-lab)에 20만 행 12패스 UPDATE로 bloat를 만드는 시나리오, 원자료 CSV, 차트 스크립트를 넣어 두었다. 가입 없이 $0으로 받는다.

테이블이 지금 몇 MB인지, 인덱스를 붙였을 때 얼마나 늘어나는지는 [테이블·인덱스 용량 계산기](/tools/db-size-calc/)에서 바로 계산되고, 배큠 뒤 실행계획이 어떻게 달라졌는지는 [실행계획 병목 분석기](/tools/explain-analyzer/)에 `EXPLAIN (ANALYZE, BUFFERS)` JSON을 붙여 확인하면 된다. 둘 다 브라우저 안에서만 돌고 서버로 아무것도 보내지 않는다.

## 8. 정리

- autovacuum은 **행 수의 20%**가 죽어야 깨어난다. 20만 행이면 40,050건이다. 그 아래는 정상적으로 조용하다.
- **삽입 트리거 배큠**이 먼저 돌 수 있다. `last_autovacuum`이 내 삭제 **이후**인지로 판단한다.
- 큰 테이블은 `autovacuum_vacuum_scale_factor=0.02`로 임계값을 4,050건까지 낮춘다. 이 실측에서는 20초 안에 30,000건이 정리됐다.
- 배큠이 돌았는데 안 지워지면 **`backend_xmin`**을 본다. 긴 트랜잭션 하나가 6회 배큠을 무효로 만들었다.
- `pages: 0 removed`는 실패가 아니다. autovacuum은 **공간을 재사용**하고, 파일 크기는 줄이지 않는다.
