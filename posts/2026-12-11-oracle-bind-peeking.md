---
title: "새벽 배치가 41분 걸린 날 — 범인은 인덱스가 아니라 바인드였다"
date: 2026-12-11
series: "연구노트 01 · Oracle"
tags: [Oracle, 바인드피킹, ACS, 실행계획, SQL 튜닝, DBA]
summary: "같은 SQL, 같은 인덱스인데 계획만 뒤집혔다. 바인드 피킹과 Adaptive Cursor Sharing의 원리, 100만 건으로 다시 재현한 기록, 그리고 새벽 배치를 11분으로 되돌린 조치까지."
cards: [assets/2026-12-11-oracle/01.png, assets/2026-12-11-oracle/02.png, assets/2026-12-11-oracle/03.png, assets/2026-12-11-oracle/04.png, assets/2026-12-11-oracle/05.png]
source: 2026-12-11_oracle-바인드피킹-게시본.md
---

> **연구노트 01 · Oracle Bind Peeking & Adaptive Cursor Sharing**
> 환경: Oracle Database 19c (19.20), 테스트 스키마 `SALES` / 100만 건 규모
> 읽은 것: Oracle Database Reference(`V$SQL`, `V$SQL_SHARED_CURSOR`, `V$SQL_CS_*`), `DBMS_XPLAN` 문서, Oracle Optimizer 블로그
> 결론부터: 같은 SQL, 같은 인덱스, 같은 데이터. 바뀐 것은 **첫 실행 때 들어온 바인드 값**이었다.

---

## 1. 문제 상황 — "어제까지 3분이던 배치가 41분"

새벽 3시, 배치 지연 알림이 왔다. 상태별 매출 집계 배치가 평소 3분 안쪽으로 끝나는데 그날은 41분이었다. 다음 날은 3시간 40분. 손을 대지 않으면 더 길어질 것 같았다.

배치는 이런 SQL을 돌린다. 상태 코드와 기준일이 바인드로 들어온다.

```sql
-- 배치: 상태별 매출 집계 (:b = 상태 코드, :d = 기준일)
SELECT o.status, COUNT(*) cnt, SUM(o.amount) amt
FROM   sales.orders o
JOIN   sales.order_items i ON i.order_id = o.order_id
WHERE  o.status = :b
AND    o.created_at >= :d
GROUP  BY o.status;
```

그날 밤 내가 세운 가설은 네 개였다. 순서대로 지워 나갔다.

| 가설 | 확인 방법 | 결과 |
|---|---|---|
| 1) 데이터가 갑자기 늘었다 | 일자별 건수 추이 | 기각. 전일 대비 증가 0.3% |
| 2) 인덱스가 깨졌다(UNUSABLE) | `dba_indexes.status` | 기각. 전부 VALID |
| 3) 락 대기·I/O 경합이다 | `v$active_session_history` 대기 이벤트 | 기각. `db file scattered read`가 늘었지만 원인은 따로 |
| 4) 실행계획이 바뀌었다 | `dba_hist_sqlstat`의 `plan_hash_value` | **채택.** 어느 시점부터 다른 계획 |

4번이 맞았다. 같은 `sql_id`인데 `plan_hash_value`가 두 개로 갈라져 있었다.

```sql
SQL> SELECT snap_id,
             plan_hash_value,
             SUM(executions_delta) ex,
             ROUND(SUM(elapsed_time_delta)/1e6) el_s,
             ROUND(SUM(elapsed_time_delta)/GREATEST(SUM(executions_delta),1)/1e6,1) avg_s
      FROM   dba_hist_sqlstat
      WHERE  sql_id = '4k9m2p7xq1abc'
      AND    executions_delta > 0
      GROUP  BY snap_id, plan_hash_value
      ORDER  BY snap_id;
```

| 스냅샷 | plan_hash_value | executions | 경과(초) | 건당(초) |
|---|---|---|---|---|
| D-1 02:00 | 2345678901 | 4 | 172 | 43 |
| **D-1 02:00** | **3456789012** | **1** | **2,460** | **2,460** |
| D 02:00 | 3456789012 | 4 | 13,200 | 3,300 |

계획이 바뀐 시점은 새벽 2시 무렵, 마침 통계 수집 잡이 돈 직후였다. 여기서 "통계를 다시 수집했으니 통계가 나쁘다"로 결론 내리면 절반만 맞다. 진짜 질문은 **왜 통계 수집이 계획을 바꿀 만큼 추정을 흔들었는가**다.

정상 계획은 `INDEX RANGE SCAN IDX_ORDERS_STATUS_CD` → `TABLE ACCESS BY ROWID`였고, 장애 계획은 `TABLE ACCESS FULL ORDERS` + `HASH JOIN`이었다. 즉 소량 조회용 계획이 대량 조회로 뒤집혔다. 뒤집힌 방향이 힌트다. 배치가 던지는 `:b`는 항상 `PAID`(전체의 94%)인데, 옵티마이저는 이 값을 **0.1%짜리 값으로 착각**하고 있었다.

---

## 2. 원리 1 — 바인드 피킹: 옵티마이저는 첫 손님의 값을 기억한다

### 2.1 커서 공유: 계획은 SQL 텍스트 단위로 재사용된다

Oracle은 SQL 텍스트(공백·대소문자까지 정규화한 뒤)가 같으면 라이브러리 캐시의 커서를 공유한다. 하드파싱은 대략 이 순서다.

1) 구문 분석(syntax) → 2) 의미 분석(semantic) → 3) 권한·객체 확인 → 4) **최적화(optimization)** → 5) 행 소스 생성

바인드 변수를 쓰면 4)를 매번 하지 않고, 한 번 만든 계획을 재사용한다. 이게 OLTP에서 파싱 비용을 줄이는 핵심이다. 문제는 4)에서 일어난다.

### 2.2 최적화 단계에서 바인드 값을 "엿본다"

옵티마이저는 계획을 만들 때 선택도를 계산해야 하고, 선택도는 값 분포에 달려 있다. 그래서 **하드파싱 시점에 실제 바인드 값을 한 번 들여다본다.** 이것이 바인드 피킹(Bind Peeking, 9i 도입)이다.

들여다본 값은 그 자식 커서(child cursor)의 계획에 각인된다. 이후 같은 SQL이 다른 값으로 실행되면, 커서는 **바인드 값이 달라도 텍스트가 같다는 이유로 재사용**된다. 계획을 만들 때 본 값과 실제 값이 다르면, 추정 선택도와 실제 선택도가 어긋난 채로 계획이 돌아간다.

정리하면 이렇다.

- 피킹은 **하드파싱 때, 자식 커서마다** 일어난다.
- 소프트파싱(커서 재사용)에서는 피킹이 일어나지 않는다. 즉 **첫 실행의 값이 운명을 정한다.**
- 피킹 자체는 버그가 아니다. 통계가 있고 편향이 없으면 오히려 정확한 선택도를 준다.
- 사고는 **편향(skew)이 큰 컬럼 + 히스토그램 + 고정된 바인드**가 겹칠 때 난다.

### 2.3 편향 컬럼에서 선택도가 뒤집히는 계산

`STATUS` 분포가 이렇다고 하자.

| STATUS | 건수 | 비율 |
|---|---|---|
| PAID | 942,000 | 94.20% |
| SHIPPED | 48,000 | 4.80% |
| CANCELLED | 9,000 | 0.90% |
| PENDING | 1,000 | 0.10% |

`WHERE status = :b`에 히스토그램이 있으면 옵티마이저는 값별 빈도를 안다.

- `:b = 'PENDING'`로 피킹 → 선택도 0.1% → 1,000건 → **인덱스 스캔**이 합리적
- `:b = 'PAID'`로 피킹 → 선택도 94% → 942,000건 → **풀스캔 + 해시 조인**이 합리적

문제는 이 둘이 **같은 커서**를 쓴다는 점이다. `PENDING`으로 계획을 만든 커서에 `PAID`를 던지면, 94만 건을 인덱스로 한 건씩 읽는다(랜덤 I/O 폭발). 반대로 `PAID`로 만든 커서에 소량 값을 던지면, 몇 건 보려고 테이블 전체를 읽는다.

우리 배치의 경우가 두 번째였다. 통계 수집으로 `PENDING`이 대량 유입되며 히스토그램 버킷이 새로 만들어졌고, 통계 수집 직후 첫 실행이 하필 `PENDING` 값으로 피킹됐다. 그 뒤 배치가 `PAID`로 돌 때 94만 건짜리 풀스캔 계획이 재사용됐다. **바인드 피킹 + 히스토그램 재생성**의 조합이다.

> 참고로 `EXPLAIN PLAN`으로는 이 계획이 보이지 않는다. `EXPLAIN PLAN`은 바인드 값을 모르는 상태로 최적화하기 때문이다. 커서 캐시에 실제로 올라간 계획은 `DBMS_XPLAN.DISPLAY_CURSOR`로 봐야 한다. 이 차이를 모르면 "테스트에서는 인덱스 타는데 운영에서는 안 탄다"는 상황에서 한참 헤맨다.

### 2.4 11g 이후의 안전장치: Adaptive Cursor Sharing

11g부터는 ACS가 이 문제를 부분적으로 완화한다. 원리는 단순하다. **실행할 때마다 예상 행 수와 실제 행 수를 비교해서, 다르면 계획을 새로 만들 기회를 준다.**

동작 조건을 정리하면 이렇다(버전·설정에 따라 세부 수치는 다르다).

- `IS_BIND_SENSITIVE = Y` — 이 SQL은 바인드 값에 따라 좋은 계획이 달라질 수 있다는 표시. 히스토그램이 있는 컬럼에 바인드 조건이 걸릴 때 주로 붙는다.
- `IS_BIND_AWARE = Y` — 옵티마이저가 그 사실을 인지하고 감시를 시작한 상태. 여기서부터 자식 커서가 추가로 생길 수 있다.
- 실제 처리 행 수가 추정과 크게(일반적으로 8배 이상) 벌어지면, 해당 선택도 구간을 기록하고 **그 구간용 자식 커서**를 만든다.
- `statistics_level = BASIC`이면 ACS는 동작하지 않는다. 실행 통계 자체를 수집하지 않기 때문이다.

ACS가 판단에 쓰는 뷰가 따로 있다.

```sql
SQL> -- ACS가 감시 중인 SQL과 자식 커서 상태
SELECT sql_id, child_number, is_bind_sensitive, is_bind_aware,
       is_obsolete, plan_hash_value, executions, loads
FROM   v$sql
WHERE  sql_id = '4k9m2p7xq1abc'
ORDER  BY child_number;

SQL> -- 바인드 선택도 구간별로 만들어진 자식 커서와 실행 통계
SELECT * FROM v$sql_cs_selectivity WHERE sql_id = '4k9m2p7xq1abc';
SELECT * FROM v$sql_cs_histogram  WHERE sql_id = '4k9m2p7xq1abc';
SELECT * FROM v$sql_cs_statistics WHERE sql_id = '4k9m2p7xq1abc';
```

`v$sql_cs_selectivity`는 "어느 선택도 구간을 어떤 자식 커서가 담당하는가"를 보여준다. 자식 커서가 3~5개까지 늘어나는 것은 정상 동작이다. 수십 개가 되면 파싱 부하와 `V$SQL` 메모리가 늘고, 관리도 어려워진다.

### 2.5 ACS가 만능이 아닌 이유

ACS를 만능으로 기대하면 또 사고가 난다. 실무에서 ACS가 잘 동작하지 않는 경우는 세 가지다.

1) **통계가 틀리면 판단 근거도 틀린다.** ACS는 "예상과 실제가 다르다"는 사실만 본다. 카디널리티 추정 자체가 엉망이면, 엉망인 추정을 기준으로 계획을 고른다.
2) **바인드가 리터럴로 들어오면 ACS 이전에 하드파싱이 터진다.** 동적 SQL이나 `cursor_sharing = FORCE`가 대표적이다. 리터럴마다 커서가 생기니 피킹이 매번 일어나고, 라이브러리 캐시가 밀려난다.
3) **파티션 프루닝이 바인드 값에 의존하는 경우.** 실행 시점에 프루닝이 안 되면 ACS와 무관하게 전체 파티션을 읽는다.

그리고 가장 중요한 한계. **ACS는 "다른 계획"을 줄 뿐 "좋은 계획"을 주지 않는다.** 계획이 여러 개 생겼는데 그중 하나가 여전히 나쁘면, 나쁜 계획도 계속 쓰인다.

---

## 3. 랩에서 다시 재현해 본 것

머리로 이해한 것과 손으로 확인한 것은 다르다. 주말에 테스트 스키마에서 그날 밤 상황을 그대로 만들어 봤다.

### 3.1 준비

```sql
SQL> -- 100만 건, 상태 편향 재현
CREATE TABLE sales.orders (
  order_id    NUMBER PRIMARY KEY,
  status      VARCHAR2(12),
  amount      NUMBER(12,2),
  created_at  DATE
);

INSERT /*+ APPEND */ INTO sales.orders
SELECT level,
       CASE WHEN level <= 942000 THEN 'PAID'
            WHEN level <= 990000 THEN 'SHIPPED'
            WHEN level <= 999000 THEN 'CANCELLED'
            ELSE 'PENDING' END,
       ROUND(DBMS_RANDOM.VALUE(1000, 500000), 2),
       SYSDATE - DBMS_RANDOM.VALUE(0, 180)
FROM   dual CONNECT BY level <= 1000000;
COMMIT;

CREATE INDEX sales.idx_orders_status_cd ON sales.orders(status, created_at);

SQL> -- 히스토그램 포함 통계
EXEC DBMS_STATS.GATHER_TABLE_STATS('SALES','ORDERS',
       method_opt => 'FOR COLUMNS SIZE 254 STATUS', cascade => TRUE);

SQL> -- 컬럼 통계와 히스토그램 확인
SELECT column_name, num_distinct, histogram, num_buckets, last_analyzed
FROM   dba_tab_col_statistics
WHERE  owner='SALES' AND table_name='ORDERS' AND column_name='STATUS';
```

| COLUMN_NAME | NUM_DISTINCT | HISTOGRAM | NUM_BUCKETS |
|---|---|---|---|
| STATUS | 4 | FREQUENCY | 4 |

### 3.2 첫 실행을 소량 값으로 피킹시킨다

```sql
SQL> VARIABLE b VARCHAR2(12)
SQL> VARIABLE d VARCHAR2(20)
SQL> EXEC :b := 'PENDING';  :d := TO_CHAR(SYSDATE-30,'YYYY-MM-DD');

SQL> SELECT /* 연구노트01 */ status, COUNT(*)
     FROM   sales.orders
     WHERE  status = :b AND created_at >= TO_DATE(:d,'YYYY-MM-DD')
     GROUP  BY status;

SQL> SELECT * FROM TABLE(DBMS_XPLAN.DISPLAY_CURSOR(NULL, NULL, 'ALLSTATS LAST +PEEKED_BINDS'));
```

출력(요약):

```
SQL_ID  7y3nq1c8m0abc, child number 0
Plan hash value: 2345678901

| Id | Operation                    | Name                 | Starts | E-Rows | A-Rows |
|  0 | SELECT STATEMENT             |                      |      1 |        |      1 |
|  1 |  HASH GROUP BY               |                      |      1 |      1 |      1 |
|  2 |   TABLE ACCESS BY INDEX ROWID| ORDERS               |      1 |   1000 |   1000 |
|  3 |    INDEX RANGE SCAN          | IDX_ORDERS_STATUS_CD |      1 |   1000 |   1000 |

Peeked Binds (identified by position):
--------------------------------------
   1 - :B (VARCHAR2(30), CSID=873): 'PENDING'
   2 - :D (VARCHAR2(30), CSID=873): '2026-11-11'
```

여기서 읽을 것이 세 가지다.

- `Peeked Binds` 섹션에 **하드파싱 때 본 값**이 그대로 남는다. `'PENDING'`이 보인다.
- `child number 0`. 자식 커서 0번이 이 계획을 가진다.
- `E-Rows`와 `A-Rows`가 1,000으로 일치한다. 이 값에서는 계획이 옳다.

### 3.3 같은 커서에 대량 값을 던진다

```sql
SQL> EXEC :b := 'PAID';

SQL> SELECT /* 연구노트01 */ status, COUNT(*)
     FROM   sales.orders
     WHERE  status = :b AND created_at >= TO_DATE(:d,'YYYY-MM-DD')
     GROUP  BY status;

SQL> SELECT sql_id, child_number, plan_hash_value, executions, is_bind_sensitive, is_bind_aware
     FROM   v$sql WHERE sql_id = '7y3nq1c8m0abc' ORDER BY child_number;
```

| CHILD_NUMBER | PLAN_HASH_VALUE | EXECUTIONS | IS_BIND_SENSITIVE | IS_BIND_AWARE |
|---|---|---|---|---|
| 0 | 2345678901 | 2 | Y | Y |

`EXECUTIONS = 2`인데 자식 커서는 여전히 하나다. **같은 계획이 재사용됐다는 뜻**이다. `IS_BIND_AWARE = Y`는 "이 SQL은 바인드에 민감하다"고 감시를 시작했다는 표시일 뿐, 아직 새 계획을 만들었다는 뜻이 아니다. ACS는 실행 통계가 쌓인 뒤에 판단하므로, 그 사이 실행은 나쁜 계획으로 돈다.

94%짜리 값을 1,000건 추정 계획으로 읽었으니, 인덱스로 94만 건을 한 건씩 훑는다. 이때 `A-Rows`가 942,000으로 튀고 버퍼 수가 폭발한다. `ALLSTATS LAST`로 다시 찍어 보면 `E-Rows 1,000 / A-Rows 942,000`이 한 화면에 나란히 보인다. 이 470배 차이가 사고의 지문이다.

여기서 한 가지 더. 이 상태에서 `+PEEKED_BINDS`로 다시 찍어 보면 값은 **여전히 `'PENDING'`** 이다. 피킹 값은 "이 커서를 만들 때 본 값"이고, 지금 실행하는 값이 아니다. 이 차이를 알면 "왜 지금 PAID로 돌리는데 계획은 소량 기준인가"가 한 번에 설명된다.

### 3.4 왜 공유됐는가 — V$SQL_SHARED_CURSOR

"바인드 값이 다른데 왜 새 커서가 안 생겼나"를 뷰로 확인한다. 이 뷰는 자식 커서가 **공유되지 않은 이유**를 알려준다. 12c 이후에는 `REASON` 한 컬럼으로 요약해 준다.

```sql
SQL> SELECT sql_id, child_number, reason,
             bind_mismatch, bind_length_upgradeable,
             roll_invalid_mismatch, is_obsolete
      FROM   v$sql_shared_cursor
      WHERE  sql_id = '7y3nq1c8m0abc';
```

| CHILD_NUMBER | REASON | BIND_MISMATCH | ROLL_INVALID_MISMATCH |
|---|---|---|---|
| 0 | (해당 없음) | N | N |

`BIND_MISMATCH = N`이 핵심이다. **바인드 값이 달라도 커서 공유에는 문제가 없다**는 뜻이다. 오라클 입장에서는 텍스트가 같으니 같은 커서를 쓰는 게 정상이고, 값에 따라 계획을 바꾸는 것은 옵티마이저의 판단 영역이다. 그래서 장애가 나도 "왜 다른 계획이 안 생겼지"라는 질문이 이상하게 들린다. 생기는 게 예외고, 안 생기는 게 기본이다.

> `BIND_LENGTH_UPGRADEABLE = Y`가 보이면 바인드 길이가 늘어나면서 커서가 갈라진 경우다. `VARCHAR2(10)`으로 선언한 바인드에 20자 문자열이 들어오는 식이다. 이런 건 애플리케이션에서 바인드 타입을 고정하면 사라진다.

### 3.5 ACS가 개입하는지 보려면 실행을 반복해야 한다

ACS는 첫 실행만 보고 판단하지 않는다. 위 상태에서 `PAID` 값을 서너 번 더 실행하면, 실제 카디널리티가 추정과 크게 벌어진 것을 보고 자식 커서를 추가한다.

```sql
SQL> -- 같은 SQL을 PAID로 반복 실행한 뒤
SELECT child_number, plan_hash_value, executions, is_bind_aware, is_obsolete
FROM   v$sql WHERE sql_id = '7y3nq1c8m0abc' ORDER BY child_number;

SELECT child_number, range_id, low, high
FROM   v$sql_cs_selectivity WHERE sql_id = '7y3nq1c8m0abc';
```

| CHILD_NUMBER | PLAN_HASH_VALUE | EXECUTIONS | IS_BIND_AWARE |
|---|---|---|---|
| 0 | 2345678901 | 4 | Y |
| 1 | 3456789012 | 3 | Y |

자식 1번이 풀스캔 계획을 들고 생겼다. `v$sql_cs_selectivity`에는 "0.9 근처 선택도는 자식 1번" 같은 구간 정보가 남는다. 여기까지 오면 정상 동작이다.

문제는 **이 과정이 공짜가 아니라는 것**이다. 자식 커서가 생기기 전까지의 실행은 나쁜 계획으로 돌아간다. 배치처럼 하루 몇 번만 도는 SQL은 "몇 번 반복해서 학습할 기회"가 없다. 그날 밤 3시간 40분이 바로 그 학습 비용이었다.

### 3.6 배치는 왜 더 위험한가

OLTP는 초당 수십 번 실행되니 ACS가 금방 학습한다. 반면 배치는 하루 1~4회다. 학습할 기회가 없고, 첫 실행 값이 하루 종일 계획을 지배한다.

```sql
-- 배치라면 이렇게 바꾸는 편이 낫다: 바인드 대신 조건을 분리
SELECT o.status, COUNT(*), SUM(o.amount)
FROM   sales.orders o
WHERE  o.status = 'PAID'          -- 상태별 SQL을 분리 (리터럴)
AND    o.created_at >= :d          -- 날짜만 바인드
GROUP  BY o.status;
```

상태 코드는 값의 종류가 정해져 있고(4~10개), SQL을 상태별로 나눠도 관리 부담이 크지 않다. 파싱 비용은 하루 몇 번이라 무의미하고, 계획이 값에 끌려다니는 위험은 훨씬 크다. **"바인드 변수를 쓰라"는 규칙은 OLTP의 규칙이고, 배치에는 그대로 적용되지 않는다.**

---

## 4. 그날 밤 실제로 한 조치

복구는 원인 제거보다 먼저였다. 배치가 돌아야 했으니까.

```sql
SQL> -- 1) 통계를 정상 시점(6시간 전)으로 복원
EXEC DBMS_STATS.RESTORE_TABLE_STATS('SALES','ORDERS',
       as_of_timestamp => SYSTIMESTAMP - INTERVAL '6' HOUR);

SQL> -- 2) 나쁜 계획의 커서만 제거 (전체 flush는 영향이 크다)
SQL> --    v$sqlarea에서 address, hash_value를 먼저 확인
EXEC DBMS_SHARED_POOL.PURGE('0000000A1B2C3D40,1234567890', 'C');

SQL> -- 3) 정상 계획을 SPM 베이스라인으로 고정
DECLARE
  n PLS_INTEGER;
BEGIN
  n := DBMS_SPM.LOAD_PLANS_FROM_CURSOR_CACHE(
         sql_id          => '4k9m2p7xq1abc',
         plan_hash_value => 2345678901);
  DBMS_OUTPUT.PUT_LINE('loaded: ' || n);
END;
/

SQL> -- 4) 등록 확인 후 고정
SELECT sql_handle, plan_name, enabled, accepted, fixed, executions
FROM   dba_sql_plan_baselines
WHERE  sql_text LIKE '%SALES.ORDERS%';

SQL> EXEC DBMS_SPM.ALTER_SQL_PLAN_BASELINE(
       sql_handle     => 'SQL_1a2b3c4d5e6f7g8h',
       plan_name      => 'SQL_PLAN_1x2y3z4a5b6c7d8e9f',
       attribute_name => 'FIXED',
       attribute_value=> 'YES');
```

복원 후 배치는 11분으로 돌아왔다. 41분이 아니라 11분인 이유는, 그 사이 데이터가 늘고 인덱스 통계가 조금 달라진 탓이다. 어쨌든 정상 범위였다.

재발 방지는 세 가지를 했다.

1) **핫 테이블 통계 잠금 + 갱신 시점 통제.** 새벽 배치 도중에 통계가 바뀌는 것이 근본 원인이었다.
2) **정상 계획 SPM 고정.** 통계·패치·업그레이드로 계획이 흔들려도 승인된 계획만 쓴다.
3) **배치 SQL의 바인드 분리.** 상태 코드는 리터럴로, 날짜만 바인드로.

```sql
SQL> EXEC DBMS_STATS.LOCK_TABLE_STATS('SALES','ORDERS');

SQL> SELECT table_name, stattype_locked FROM dba_tab_statistics
     WHERE owner='SALES' AND stattype_locked IS NOT NULL;
```

갱신은 주간 잡에서 빼고, 월 1회 서비스 트래픽이 낮은 시점에 수동으로 돌린다. 갱신 전에는 반드시 백업한다.

```sql
SQL> EXEC DBMS_STATS.CREATE_STAT_TABLE('SALES','STAT_BAK');
SQL> EXEC DBMS_STATS.EXPORT_TABLE_STATS('SALES','ORDERS',
       stattab=>'STAT_BAK', statid=>'PRE_20261211');
```

---

## 5. 정리 — 다음에 같은 냄새가 나면 이 순서로 본다

| 단계 | 확인할 것 | 명령/뷰 |
|---|---|---|
| 1 | 계획이 바뀌었나 | `dba_hist_sqlstat`의 `plan_hash_value` 이력 |
| 2 | 언제 바뀌었나 | 첫 등장 스냅샷 시각 ↔ 통계 수집·DDL·패치 시각 |
| 3 | 두 계획의 차이는 | `DBMS_XPLAN.DISPLAY_AWR(plan_hash_value)` |
| 4 | 추정이 틀렸나 | `E-Rows` vs `A-Rows` 10배 이상 벌어진 스텝 |
| 5 | 바인드가 원인인가 | `DISPLAY_CURSOR(..., '+PEEKED_BINDS')`, `v$sql.is_bind_sensitive/aware` |
| 6 | 왜 새 커서가 없나 | `v$sql_shared_cursor`의 `REASON`, `BIND_MISMATCH` |
| 7 | 조치 | 통계 복원 → SPM 고정 → 바인드/히스토그램 정비 |

**하지 말 것 (경험으로 배운 순서)**

- `_optim_peek_user_binds = FALSE`를 먼저 떠올리지 않는다. 피킹을 끄면 "항상 평균적인 계획"이 되어 소량 조회까지 느려진다. 우선순위는 통계 → SPM → 세션 단위 제한이다.
- `cursor_sharing = FORCE`로 급한 불을 끄지 않는다. 하드파싱이 폭주하고 피킹이 매번 일어나 상황이 더 나빠진다.
- 증상이 나왔다고 통계부터 다시 수집하지 않는다. 그날 밤 원인(어제의 통계)을 덮어써서 분석 근거를 잃는다. 먼저 `plan_hash_value` 이력을 남긴다.
- 배치 SQL에 바인드를 습관적으로 쓰지 않는다. 파싱 비용은 무의미하고, 계획 고정 위험만 남는다.

**히스토그램 판단 기준**

| 종류 | 만들어지는 조건 | 정확도 | 함정 |
|---|---|---|---|
| Frequency | DISTINCT ≤ 254 | 값마다 정확 | DISTINCT가 254를 넘으면 불가 |
| Height-balanced | DISTINCT > 254, 편향 있음 | 인기 값만 근사 | 비인기 값이 뭉개져 과대추정 |
| Top-frequency (12c) | DISTINCT > 254, 상위 편향 | 상위 N개 정확 | 하위 값은 여전히 근사 |

바인드로만 조회되는 컬럼은 히스토그램이 오히려 계획을 고정한다. 이때는 히스토그램을 지워 "평균 선택도"로 균일하게 만드는 편이 예측 가능성이 높다.

```sql
SQL> -- 통계는 유지하고 히스토그램만 제거
EXEC DBMS_STATS.GATHER_TABLE_STATS('SALES','ORDERS',
       method_opt => 'FOR COLUMNS SIZE 1 STATUS', cascade => FALSE);
```

---

## 6. 남은 질문 (다음 노트 예고)

- 12c의 **adaptive plan**(해시 조인 ↔ 중첩 루프 런타임 전환)은 이 문제를 얼마나 가려주는가. `v$sql.is_resolved_adaptive_plan`으로 확인해 봐야겠다.
- 통계가 아예 없을 때 옵티마이저가 쓰는 **SQL Plan Directive**(adaptive statistics)는 편향 컬럼에서 어떤 판단을 하는가.
- 같은 문제를 MySQL 8.0에서는 어떻게 볼 수 있나. MySQL에는 바인드 피킹 개념이 없고, 대신 히스토그램(`information_schema.column_statistics`)과 실행 계획 캐시가 있다. 비교해 보면 원리가 더 선명해질 것 같다.

읽으면서 정리한 것 중 확실한 것만 적었다. 틀린 부분이나 "우리 시스템은 이렇게 다르다"는 사례가 있으면 알려 주세요. 다음 노트에 반영하겠습니다.

---

*이 글에서 정리한 진단 순서와 쿼리는 실무 치트시트 시리즈(Vol.1 SQL 튜닝·장애 대응, Vol.2 Oracle 심화)에 케이스와 함께 묶어 두었습니다*
