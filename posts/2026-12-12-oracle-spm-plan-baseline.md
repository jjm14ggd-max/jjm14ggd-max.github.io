---
title: "통계를 새로 뽑은 뒤 실행계획이 뒤집혔을 때 — Oracle SPM으로 계획을 고정하고 Evolve로 검증하는 순서"
date: 2026-12-12
series: "운영 설계 노트 28 · Oracle SPM(SQL Plan Management)"
tags: [Oracle, SPM, SQL Plan Baseline, 실행계획, DBMS_SPM, DBA]
summary: "계획 회귀는 옵티마이저가 나빠진 게 아니라 판단 근거가 바뀐 것이다. SPM이 계획을 캡처하는 조건과 hard parse 시점의 계획 선택 규칙, DBMS_SPM으로 좋은 계획을 올리고 Evolve로 검증해 승격하는 순서, 열려 있던 child cursor·리터럴 SQL·캡처 기본값 같은 함정까지 운영 순서로 정리했다. 수치는 예시다."
cards: [assets/2026-12-12-oracle-spm-plan-baseline/01.png, assets/2026-12-12-oracle-spm-plan-baseline/02.png, assets/2026-12-12-oracle-spm-plan-baseline/03.png, assets/2026-12-12-oracle-spm-plan-baseline/04.png, assets/2026-12-12-oracle-spm-plan-baseline/05.png]
source: "2026-12-12_oracle-spm-계획고정-연구노트.md"
---

> **운영 설계 노트 · Oracle SPM(SQL Plan Management)**
> 근거: Oracle Database 19c 문서 — SQL Tuning Guide의 *SQL Plan Management* 장(개요·Plan Capture·Plan Selection·Plan Evolution·SQL Plan History), `DBMS_SPM` 패키지 레퍼런스, `DBA_SQL_PLAN_BASELINES`·`DBA_SQL_MANAGEMENT_CONFIG` 뷰 레퍼런스, 초기화 파라미터 레퍼런스.
> **이 글의 수치는 전부 예시다.** 랩에서 잰 값도, 특정 시스템의 값도 아니다. 지어낸 밀리초를 근거처럼 쓰지 않으려고 표에 "예시"라고 매번 적었다. 대신 문서에 적힌 조건과 **내가 확인하는 순서**를 남겼다.

---

## 0. 이 글의 근거 범위

| 구분 | 이 글에서 |
|---|---|
| 캡처 조건·계획 선택·Evolve 동작 | 19c SQL Tuning Guide의 SQL Plan Management 장 기준 |
| 패키지 시그니처·파라미터 의미 | `DBMS_SPM` 패키지 레퍼런스(19c) 기준 |
| 뷰 컬럼의 의미·빈 값 규칙 | `DBA_SQL_PLAN_BASELINES` 레퍼런스 기준 |
| 초기화 파라미터 기본값 | 파라미터 레퍼런스 기준 (버전에 따라 다를 수 있음, 2.2에 따로 적음) |
| 계획 변경 전후의 수치 | **예시.** 실제 측정값이 아니다 |
| 소요 시간·버퍼 GET 절대값 | 쓰지 않았다. 워크로드·버전·하드웨어에 따라 달라진다 |

문서 기반 서술과 내 판단을 섞지 않으려고, "문서에 이렇게 적혀 있다"와 "나는 이렇게 운용한다"를 문단 단위로 갈라 두었다.

---

## 1. 문제 상황: 계획이 나빠진 게 아니라, 판단 근거가 바뀌었다

### 1.1 흔한 모양 (아래 숫자는 예시)

야간 통계 수집이 끝난 다음 날 오전, 같은 SQL_ID의 실행계획이 바뀌어 있다.

| 항목 | 변경 전 | 변경 후 |
|---|---|---|
| `plan_hash_value` | 2319045 | 887412306 |
| 건당 elapsed | 18 ms | 240 ms |
| 건당 buffer gets | 1,180 | 96,400 |
| 건당 처리 행수 | 12 | 12 |
| SQL 텍스트 | 동일 | 동일 |

처리 행수는 그대로인데 읽은 블록만 80배가 됐다. 이런 모양이면 원인은 거의 항상 **같은 문장을 옵티마이저가 다르게 판단한 것**이다. 판단을 바꾼 입력은 보통 넷 중 하나다.

1. **통계**: 히스토그램·NDV·컬럼 상관이 바뀌어 카디널리티 추정이 달라졌다.
2. **환경**: 패치·업그레이드로 옵티마이저 버전이 바뀌었거나 `_fix_control`, `OPTIMIZER_FEATURES_ENABLE`이 움직였다.
3. **구조**: 인덱스 추가·삭제, 파티션 변경, 컬럼 타입 변경.
4. **바인드**: 같은 문장이라도 바인드 값 조합이 달라져 다른 child cursor가 열렸다(적응형 커서 공유·바인드 피킹).

계획을 되돌리는 수단은 대개 네 가지인데, 각각 조건이 다르다.

| 수단 | 되는 경우 | 안 되는 경우 |
|---|---|---|
| 통계 복원(`DBMS_STATS.RESTORE_TABLE_STATS`) | 통계 이력 보존 기간 안이고, 그 통계만 원인일 때 | 보존 기간을 넘겼거나, 다시 수집하면 또 뒤집힌다 |
| 힌트로 SQL 수정 | 우리가 SQL을 고칠 수 있을 때 | 패키지·솔루션 SQL, 라이브러리에 박힌 SQL |
| SQL Profile / SQL Patch | 문장 수정 없이 계획만 바꿔야 할 때 | 무엇이 좋은 계획인지 시스템이 검증해 주지 않는다 |
| **SPM(SQL Plan Management)** | 문장을 안 고치고, **계획을 후보 목록으로 관리**하려 할 때 | 리터럴이 매번 달라지는 SQL(2.5) |

이 글은 네 번째다. SPM을 "계획을 못 박는 기능"으로 이해하면 두 번째 사고가 난다. 실제 동작은 **문장마다 합격한 계획 목록을 유지하고, 목록 밖의 계획은 실행 전에 심사대에 세우는 것**에 가깝다. 그래서 심사(evolve)를 자동화하지 않으면 고정이 아니라 정체가 된다.

### 1.2 이 글의 가설

> 계획 회귀를 막는 능력은 "고정" 자체가 아니라 **어느 계획을 합격시킬지 판단하는 절차**에서 나온다. SPM은 그 판단을 사람 손에서 한 번 떼어내 실행계획 이력으로 남기고, 이후의 판단을 검증(evolve)으로 넘긴다.

이 가설을 확인하려면 세 가지를 봐야 한다. 무엇이 캡처되는가(2.2), 어떻게 선택되는가(2.3), 어떻게 승격되는가(2.4).

---

## 2. 내부 동작 원리

### 2.1 저장 위치: SQL Management Base

SQL plan baseline은 데이터 딕셔너리가 아니라 **SMB(SQL Management Base)** 에 저장되고, SMB는 `SYSAUX` 테이블스페이스에 있다. 그래서 운영에서 지켜야 할 예산도 `SYSAUX` 기준이다.

| 항목 | 기본값 | 어디서 보나 |
|---|---|---|
| SMB 공간 예산 | `SYSAUX`의 10% (최대 50%까지 설정) | `DBA_SQL_MANAGEMENT_CONFIG`의 `SPACE_BUDGET_PERCENT` |
| 미사용 계획 보존 | 53주 (최대 523주) | 같은 뷰의 `PLAN_RETENTION_WEEKS` |
| 예산 초과 시 | 주간 단위 경보 | `DBA_SQL_MANAGEMENT_CONFIG` + 알림 로그 |
| 계획 본문 저장 | 12c부터 SMB에 저장 | `DBMS_XPLAN.DISPLAY_SQL_PLAN_BASELINE` |

마지막 줄이 실무에서 크게 다르다. 12c 이전 계획은 화면에 띄우려면 문장을 다시 컴파일해서 계획을 만들어야 했고, 그래서 "지금 저장된 계획"과 "지금 보이는 계획"이 어긋날 수 있었다. 12c 이후에는 SMB에 저장된 계획을 그대로 보여준다. 즉 **baseline을 조회하는 일 자체가 운영 DB를 파싱시키는 일이 아니다.**

`PLAN_RETENTION_WEEKS`의 53주는 "1년에 한 번 도는 연말 결산 쿼리"를 염두에 둔 값이다. 반대로, 일주일만 안 쓰면 지워져도 되는 계획은 `AUTOPURGE`를 `NO`로 바꿔 남길 수 있다 — 다만 그러면 예산을 갉아먹는다.

### 2.2 캡처 조건: repeatable + 필터

자동 캡처는 아무 문장이나 잡지 않는다. 문서에 적힌 조건은 세 겹이다.

1. **반복 실행**: 두 번째 파싱부터 대상이다. 한 번만 실행된 문장은 "repeatable"이 아니므로 캡처되지 않는다. 덕분에 ad-hoc 조회가 SMB를 채우지 않는다.
2. **제외 문장**: `AS SELECT`가 없는 `CREATE TABLE`, `DROP TABLE`, `INSERT INTO ... VALUES`는 기본적으로 제외된다.
3. **필터**: `DBMS_SPM.CONFIGURE`로 지정한 SQL 텍스트·파싱 스키마·모듈·액션 필터에 걸리면 제외된다.

한 가지 더. **`EXPLAIN PLAN`만 하고 실행하지 않은 문장은 보호 대상이 아니다.** 문서에 명시돼 있다. 튜닝 회의에서 "계획 확인했으니 괜찮다"고 말하기 전에, 그 계획이 실제로 실행된 적 있는지부터 봐야 하는 이유다.

```sql
-- 지금 이 인스턴스에서 자동 캡처가 켜져 있는지 (세션 값까지 같이 본다)
SELECT name, value, isdefault, isses_modifiable, issys_modifiable
FROM   v$parameter
WHERE  name IN ('optimizer_capture_sql_plan_baselines',
                'optimizer_use_sql_plan_baselines');
```

**여기에 함정이 하나 있다.** 19c 파라미터 레퍼런스의 `OPTIMIZER_CAPTURE_SQL_PLAN_BASELINES` 기본값은 `false`다. "SPM은 기본으로 켜져 있다"는 11g 시절 기억으로 넘기면, 실제로는 아무것도 캡처되지 않는 DB를 운영하게 된다. 위 쿼리의 `ISDEFAULT`를 꼭 같이 본다. 그리고 `OPTIMIZER_USE_SQL_PLAN_BASELINES`는 별개다 — 캡처가 켜져 있어도 사용이 꺼져 있으면 baseline은 쌓이기만 하고 계획 선택에 쓰이지 않는다.

캡처 범위는 계정·모듈 단위로 좁히는 편이 낫다. SMB 예산은 `SYSAUX`의 10%로 정해져 있고, 전 업무 시스템을 다 잡으면 그 예산이 먼저 바닥난다.

```sql
-- 예: 배치 모듈과 특정 스키마만 잡고, 리포트 도구의 ad-hoc 텍스트는 뺀다
BEGIN
  DBMS_SPM.CONFIGURE('AUTO_CAPTURE_MODULE', 'BATCH%', TRUE);
  DBMS_SPM.CONFIGURE('AUTO_CAPTURE_PARSING_SCHEMA_NAME', 'APP_OWNER', TRUE);
  DBMS_SPM.CONFIGURE('AUTO_CAPTURE_SQL_TEXT', '%/* adhoc */%', FALSE);
END;
/

-- 현재 걸린 필터
SELECT parameter_name, parameter_value, last_modified
FROM   dba_sql_management_config
ORDER  BY parameter_name;
```

필터는 `allow => TRUE`면 "포함", `FALSE`면 "제외"다. SQL 텍스트 필터만 `LIKE`/`NOT LIKE`로 동작하고 나머지는 등호·부등호로 동작한다. 값을 `NULL`로 주면 그 필터가 통째로 지워진다.

### 2.3 계획 선택: hard parse에서 벌어지는 일

옵티마이저가 SQL을 hard parse할 때의 순서는 문서에 이렇게 적혀 있다.

1. best-cost 계획을 만든다.
2. 그 SQL에 baseline이 **없으면** 그 계획으로 실행한다.
3. baseline이 **있으면** 새 계획이 baseline 안의 계획과 일치하는지 본다.
   - 일치하면 그 계획으로 실행한다.
   - 일치하지 않으면 새 계획을 **unaccepted로 plan history에 추가**하고, 실행은 다음 중에서 고른다.
     - fixed 계획이 있으면 → fixed 계획 중 최저 cost
     - fixed가 없으면 → **accepted 계획 중 최저 cost**
     - 실행 가능한(reproducible) 계획이 하나도 없으면 → 방금 만든 새 계획

세 번째가 SPM의 성격을 다 말해준다. **새 계획이 더 싸다는 이유만으로는 절대 채택되지 않는다.** 옵티마이저가 "더 싸다"고 판단한 계획도 accepted 목록 밖이면 심사대에 오를 뿐이다. 회귀를 막는 힘은 여기서 나오고, 최적화 기회를 스스로 닫는 부작용도 여기서 나온다. 그래서 evolve가 필요하다.

`reproducible`이라는 조건도 기억해 둘 만하다. baseline에 적힌 계획이 참조하던 인덱스가 삭제되면 그 계획은 재현 불가가 되고, 그때는 SPM이 새 계획을 허용한다. baseline은 "인덱스를 지워도 되는 이유"가 아니다.

### 2.4 Evolve: 검증한 뒤 승격

plan history에 쌓인 unaccepted 계획은 두 가지 경로로 승격된다.

**수동**: `DBMS_SPM.EVOLVE_SQL_PLAN_BASELINE`
- `verify => 'YES'`면 unaccepted 계획을 **실제로 실행해서** baseline의 계획과 성능을 비교하고, 개선됐을 때만 accepted로 바꾼다.
- `verify => 'NO'`면 실행 없이 승격한다. 테스트 환경에서 이미 검증한 계획을 옮길 때 쓴다.
- `commit => 'NO'`면 리포트만 만들고 상태는 바꾸지 않는다. **리허설**이다.
- `time_limit`은 분 단위이고 **전역 예산**이다. 첫 계획 검증에 쓴 시간이 다음 계획의 예산에서 차감된다. `AUTO_LIMIT`이면 시스템이 검증 건수를 보고 정하고, `NO_LIMIT`은 제한 없음.

**자동**: 유지보수 윈도우의 자동 evolve 작업. 19c에는 고빈도 evolve 옵션도 있다 — `DBMS_SPM.CONFIGURE('AUTO_SPM_EVOLVE_TASK', 'ON')`이면 매시간 최대 30분까지 돌고, 기본값은 `OFF`다. 변경이 잦은 시스템에서 "고정해 두고 방치"와 "매일 개선" 사이를 자동으로 메우고 싶을 때 이 스위치를 쓴다.

한 가지 더, **적응형 계획(adaptive plan)과의 접점**을 `ADAPTIVE` 컬럼이 보여준다. 기존 baseline이 있는 문장에 적응형 계획이 새로 발견되면 그 계획은 unaccepted로 들어오면서 `ADAPTIVE = YES`로 표시된다. 이후 evolve에서 검증하면 **실행 시점에 확정된 최종 계획**이 승격 대상이 되고, 승격되면 `ADAPTIVE`는 `NO`로 바뀐다. 적응형 계획을 쓰는 시스템에서 "왜 baseline에 이상한 계획이 들어왔나"를 볼 때 이 컬럼을 먼저 보면 된다.

### 2.5 SPM이 못 하는 것 (경계)

기대를 잘못 잡으면 여기서 사고가 난다.

- **리터럴이 다른 SQL은 다른 문장이다.** SPM은 정규화된 SQL 텍스트 단위로 매칭된다. `WHERE id = 1`과 `WHERE id = 2`는 별개다(force matching이 없다). 바인드 변수를 쓰라는 이야기가 취향 문제가 아니라 **보호 범위** 문제인 이유다.
- **이미 열려 있는 커서는 바뀌지 않는다.** baseline은 hard parse 시점에만 개입한다. shared pool에 남은 child cursor는 그대로 계속 돈다. baseline을 고친 뒤에도 증상이 안 사라지면 이걸 먼저 의심한다(3.6).
- **틀린 통계를 고치지 않는다.** 계획만 유지한다. 통계가 틀린 채로 계획만 고정하면, 다른 문장들은 계속 틀린 추정으로 돌아간다.
- **나쁜 계획을 좋게 만들지 않는다.** baseline에 들어 있는 계획이 나쁘면, SPM은 그 나쁜 계획을 열심히 지켜 준다.

---

## 3. 실제 SQL과 실행 순서

아래 3.1~3.7은 한 사건을 순서대로 따라가는 형태로 썼다. SQL_ID·핸들·스냅샷 번호는 전부 예시다.

### 3.1 먼저: 언제 뒤집혔는지 확정한다

"느려졌다"와 "계획이 바뀌었다"는 다른 말이다. AWR에서 계획별로 갈라 본다.

```sql
SELECT plan_hash_value
     , MIN(snap_id)                                                              AS first_snap
     , MAX(snap_id)                                                              AS last_snap
     , SUM(executions_delta)                                                     AS execs
     , ROUND(SUM(elapsed_time_delta)   / NULLIF(SUM(executions_delta),0)/1000, 1) AS ms_per_exec
     , ROUND(SUM(buffer_gets_delta)    / NULLIF(SUM(executions_delta),0))         AS gets_per_exec
     , ROUND(SUM(rows_processed_delta) / NULLIF(SUM(executions_delta),0))         AS rows_per_exec
FROM   dba_hist_sqlstat
WHERE  sql_id = '8k7yvz3xq1m2t'
GROUP  BY plan_hash_value
ORDER  BY first_snap;
```

`elapsed_time_delta`는 마이크로초라 1,000으로 나눠 밀리초로 맞췄다. 이 표에서 봐야 하는 건 절대값이 아니라 **건당 값의 변화율과 처리 행수의 동일 여부**다. 행수는 그대로인데 gets가 폭증했다면 읽는 방식이 바뀐 것이고, 그건 대개 계획 변경이다.

계획 두 개의 모양은 AWR에서 바로 꺼내 비교한다.

```sql
SELECT * FROM TABLE(DBMS_XPLAN.DISPLAY_AWR('8k7yvz3xq1m2t', 2319045, NULL, 'TYPICAL'));
SELECT * FROM TABLE(DBMS_XPLAN.DISPLAY_AWR('8k7yvz3xq1m2t', 887412306, NULL, 'TYPICAL'));
```

여기서 "무엇이 달라졌나"를 한 줄로 말할 수 있어야 한다. 예를 들어 "NESTED LOOPS로 인덱스를 타던 것이 HASH JOIN + FULL SCAN으로 바뀌었고, 추정 행수가 12에서 480,000으로 뛰었다"처럼. 이 문장을 못 쓰면 아직 원인을 모르는 것이다. 그 상태로 baseline을 걸면 나쁜 판단을 자동화할 뿐이다.

### 3.2 좋은 계획을 baseline으로 올린다 (경로 3가지)

올릴 계획이 정해졌으면 출처에 따라 함수가 다르다.

**(a) 지금 shared pool에 그 계획이 살아 있을 때**

```sql
SET SERVEROUTPUT ON
DECLARE
  n PLS_INTEGER;
BEGIN
  n := DBMS_SPM.LOAD_PLANS_FROM_CURSOR_CACHE(
         sql_id          => '8k7yvz3xq1m2t',
         plan_hash_value => 2319045,   -- 좋았던 계획
         fixed           => 'NO',
         enabled         => 'YES');
  DBMS_OUTPUT.PUT_LINE('loaded from cursor cache: ' || n);
END;
/
```

`plan_hash_value`를 비우면 그 SQL_ID의 **모든** 계획을 올린다. 회귀 중에 이걸 쓰면 나쁜 계획까지 같이 합격시키는 셈이니, 값은 항상 지정한다.

**(b) 계획이 이미 shared pool에서 밀려났을 때 — AWR에서**

```sql
DECLARE
  n PLS_INTEGER;
BEGIN
  n := DBMS_SPM.LOAD_PLANS_FROM_AWR(
         begin_snap   => 41230,          -- 좋았던 계획이 있던 스냅샷 구간
         end_snap     => 41231,
         basic_filter => 'sql_id = ''8k7yvz3xq1m2t''',
         fixed        => 'NO',
         enabled      => 'YES');
  DBMS_OUTPUT.PUT_LINE('loaded from AWR: ' || n);
END;
/
```

AWR 보존 기간(기본 8일)을 넘긴 사건이면 이 경로가 막힌다. 그래서 **회귀를 발견한 당일 안에** 계획을 채집해 두는 것이 중요하다. 사후 복구는 보존 기간과의 싸움이다.

**(c) 테스트 환경이나 STS에서**

```sql
-- STS에 담아 둔 계획을 올린다 (테스트 환경에서 검증한 계획을 운영으로)
SELECT DBMS_SPM.LOAD_PLANS_FROM_SQLSET(
         sqlset_name  => 'STS_REGRESSION_1212',
         basic_filter => 'sql_id = ''8k7yvz3xq1m2t''',
         fixed        => 'NO',
         enabled      => 'YES')
FROM   dual;
```

세 경로 모두 공통된 성질이 하나 있다. **수동으로 올린 계획은 성능 검증 없이 accepted가 된다.** 문서에 그렇게 적혀 있다 — 관리자가 직접 올린 계획은 성능이 괜찮다고 가정한다는 것. 즉 3.1에서 "이 계획이 좋다"를 확정하지 못했다면, 그 판단이 그대로 운영 계획이 된다. SPM이 검증해 주는 건 *앞으로 새로 발견되는 계획*이지, *내가 방금 올린 계획*이 아니다.

### 3.3 잘 올라갔는지 확인한다

```sql
SELECT sql_handle, plan_name, origin, enabled, accepted, fixed
     , optimizer_cost, executions, last_executed, last_verified, created
FROM   dba_sql_plan_baselines
WHERE  sql_handle = 'SQL_1x9f2acbd7z3q'
ORDER  BY plan_name;
```

읽는 순서는 이렇다.

- `origin`이 `MANUAL-LOAD-FROM-AWR` / `-CURSOR-CACHE` / `-STS`면 3.2에서 올린 것, `AUTO-CAPTURE`면 자동 캡처, `AUTO-SQLTUNE`이면 SQL 튜닝 결과가 만든 것.
- `accepted = YES`는 후보, `fixed = YES`는 강제.
- **`executions`·`elapsed_time` 같은 실행 통계는 `origin = AUTO-CAPTURE`인 행에서 비어 있다.** 뷰 레퍼런스에 각주로 적혀 있다. "자동 캡처된 계획의 실행 통계로 성능 비교"를 하려다 빈 칸을 보고 헤매는 일이 흔한데, 그 비교는 `V$SQL`·AWR에서 해야 한다.

계획 본문을 눈으로 확인한다.

```sql
SELECT * FROM TABLE(
  DBMS_XPLAN.DISPLAY_SQL_PLAN_BASELINE(
    sql_handle => 'SQL_1x9f2acbd7z3q',
    plan_name  => 'SQL_PLAN_1x9f2acbd7z3q4b7e2c11',
    format     => 'TYPICAL'));
```

`format => 'ADAPTIVE'`를 주면 적응형 계획의 하위 계획까지 보인다. 적응형이 의심되는 문장은 이 옵션으로 확인한다.

그리고 **실제로 그 baseline이 쓰였는지**는 커서 쪽에서 본다.

```sql
SELECT sql_id, child_number, plan_hash_value, sql_plan_baseline, last_active_time
FROM   v$sql
WHERE  sql_id = '8k7yvz3xq1m2t';

SELECT * FROM TABLE(DBMS_XPLAN.DISPLAY_CURSOR('8k7yvz3xq1m2t', NULL, 'BASIC +NOTE'));
```

`V$SQL.SQL_PLAN_BASELINE`에 계획 이름이 찍혀 있고, `DISPLAY_CURSOR`의 Note 절에 "SQL plan baseline SQL_PLAN_... used for this statement"가 나오면 적용된 것이다. 여기서 조용한 경우가 대부분 3.6의 커서 문제다.

### 3.4 accepted와 fixed, 무엇을 언제 쓰나

| 상태 | 의미 | 옵티마이저 | evolve |
|---|---|---|---|
| `accepted = NO` | history에만 있는 후보 | 쓰지 않음 | 검증 대상 |
| `accepted = YES`, `fixed = NO` | 합격 목록 | accepted 중 최저 cost 사용 | 계속 대상 |
| `fixed = YES` | 강제 | fixed 중 최저 cost가 항상 우선 | 제외 |
| `enabled = NO` | 꺼짐 | 후보에서 제외 | 대상 아님 |

fixed는 "이 문장은 계획이 흔들리면 안 된다"는 뜻이고, 동시에 "이 문장은 더 좋아질 기회를 포기한다"는 뜻이다. 나는 다음 세 경우에만 건다.

1. 벤더 솔루션·패키지 SQL이라 문장을 고칠 수 없고, 계획 변동이 곧 장애인 경우
2. 감사·규제상 실행계획 변경에 대한 입증 책임이 있는 경우
3. 회귀 시 피해(마감 지연, 배치 실패)가 개선 이득보다 확실히 큰 소수 문장

그 외에는 `accepted`만 유지하고 evolve에 맡긴다. fixed를 습관처럼 걸면, 몇 달 뒤 그 문장들이 "왜 느린지 모르는 채로 고정된" 상태가 된다.

```sql
BEGIN
  DBMS_OUTPUT.PUT_LINE(
    DBMS_SPM.ALTER_SQL_PLAN_BASELINE(
      sql_handle      => 'SQL_1x9f2acbd7z3q',
      plan_name       => 'SQL_PLAN_1x9f2acbd7z3q4b7e2c11',
      attribute_name  => 'FIXED',
      attribute_value => 'YES'));
END;
/
```

`ALTER_SQL_PLAN_BASELINE`은 `sql_handle`만 주고 `plan_name`을 비우면 그 문장의 **모든** 계획에 같은 속성을 적용한다. 회귀 대응 중에 이걸 쓰면 문제의 계획까지 같이 다뤄지므로, `plan_name`은 생략하지 않는다.

### 3.5 Evolve: 검증하고 승격한다

```sql
SET SERVEROUTPUT ON SIZE UNLIMITED
SET LONG 100000
VAR rep CLOB

BEGIN
  :rep := DBMS_SPM.EVOLVE_SQL_PLAN_BASELINE(
            sql_handle => 'SQL_1x9f2acbd7z3q',
            time_limit => 30,        -- 분. 전체 예산이다
            verify     => 'YES',     -- 실제로 실행해서 비교
            commit     => 'NO');     -- 먼저 리허설
END;
/

PRINT rep
```

리허설 리포트에서 봐야 할 문장은 세 종류다.

- **"Plan was verified"** — 검증이 끝났다. 그 뒤에 오는 비교 결과(개선/동등/악화)가 판단 근거다. 문서 기준으로는 unaccepted 계획이 baseline보다 **더 나을 때** accepted로 바뀐다.
- **"Plan was not reproduced"** — 계획을 재현하지 못했다. 인덱스·통계가 바뀌어 그 계획 자체가 더 이상 만들어지지 않는 경우다. 이 계획은 승격해도 의미가 없다.
- **"Failed performance criterion"** — 실행해 봤더니 더 나빴다. 승격하지 않는다. 이 문장이 남았다는 것 자체가 "옵티마이저의 cost 판단과 실제가 어긋났다"는 증거이므로, 통계·인덱스 문제로 따로 넘긴다.

리허설이 기대대로면 `commit => 'YES'`로 다시 돌린다. 여러 문장을 한 번에 다뤄야 하면 task 방식이 편하다. 실행과 반영이 분리돼 있어서, 리포트를 사람이 읽고 승인한 뒤 반영할 수 있다.

```sql
DECLARE
  t VARCHAR2(64);
BEGIN
  t := DBMS_SPM.CREATE_EVOLVE_TASK(
         sql_handle  => 'SQL_1x9f2acbd7z3q',
         time_limit  => 30,
         task_name   => 'EVO_1212_01',
         description => '통계 수집 후 회귀 문장 검증');
  DBMS_SPM.EXECUTE_EVOLVE_TASK(task_name => t);
  DBMS_OUTPUT.PUT_LINE(DBMS_SPM.REPORT_EVOLVE_TASK(task_name => t));
END;
/

-- 리포트를 읽고 승인하면 반영 (force => FALSE: 권고안만 반영)
SELECT DBMS_SPM.IMPLEMENT_EVOLVE_TASK(task_name => 'EVO_1212_01', force => FALSE) FROM dual;
```

**evolve는 실제로 그 쿼리를 돌린다.** 운영 피크에 돌리면 그 자체가 부하가 된다. 그래서 (1) 리허설로 먼저 대상 건수를 파악하고, (2) 시간대를 고르고, (3) `time_limit`으로 상한을 걸고, (4) 부하 큰 문장은 복제 DB에서 먼저 검증한다.

### 3.6 나쁜 계획 차단 — 그리고 커서 무효화

새 계획이 회귀의 원인이고 당장 승격될 이유가 없다면, 후보에서 빼 둔다.

```sql
BEGIN
  DBMS_OUTPUT.PUT_LINE(
    DBMS_SPM.ALTER_SQL_PLAN_BASELINE(
      sql_handle      => 'SQL_1x9f2acbd7z3q',
      plan_name       => 'SQL_PLAN_1x9f2acbd7z3q9f3a70b2',  -- 나쁜 계획
      attribute_name  => 'ENABLED',
      attribute_value => 'NO'));
END;
/
```

그런데 여기서 대부분 한 번 더 막힌다. **이미 열려 있는 child cursor는 여전히 나쁜 계획으로 돈다.** baseline은 hard parse에서만 개입하기 때문이다. 다음 실행 때 다시 파싱하도록 커서를 정리해야 한다.

```sql
-- 해당 문장의 커서를 무효화한다. 다음 실행에서 hard parse → baseline 재적용
BEGIN
  FOR r IN (SELECT DISTINCT address, hash_value
            FROM   v$sql
            WHERE  sql_id = '8k7yvz3xq1m2t') LOOP
    DBMS_SHARED_POOL.PURGE(r.address || ',' || r.hash_value, 'C');
  END LOOP;
END;
/
```

`DBMS_SHARED_POOL.PURGE`는 **부모 커서 단위**로 지운다. 즉 그 문장의 모든 child를 다시 파싱시킨다. 한 문장에 대해서만 하는 것이므로 `ALTER SYSTEM FLUSH SHARED_POOL`과는 규모가 다르다. 다만 초당 수백 번 파싱되는 문장에 이걸 하면 순간적으로 파싱 부하가 몰린다. 가능하면 한가한 시간에, 혹은 배포 창구에 맞춰 한다.

만약 그 문장의 accepted 계획이 이것 하나뿐이라 disable이 곤란하다면, 순서를 바꾼다. **좋은 계획을 먼저 올려 accepted로 만든 뒤(3.2), 나쁜 계획을 disable한다.** 그 반대 순서로 하면 잠깐 동안 SPM이 아무 계획도 지켜 주지 못하는 구간이 생긴다.

### 3.7 테스트에서 검증한 baseline을 운영으로 옮기기

테스트 환경에서 evolve까지 끝낸 baseline은 staging 테이블로 옮긴다.

```sql
-- 1) 원본(테스트)에서 staging 테이블 생성 + pack
EXEC DBMS_SPM.CREATE_STGTAB_BASELINE(table_name => 'SPM_STAGE', table_owner => 'DBA_OPS');

SELECT DBMS_SPM.PACK_STGTAB_BASELINE(
         table_name  => 'SPM_STAGE',
         table_owner => 'DBA_OPS',
         sql_handle  => 'SQL_1x9f2acbd7z3q')
FROM   dual;

-- 2) expdp / impdp 로 SPM_STAGE 를 대상 DB에 옮긴다
--    expdp dba_ops/... tables=SPM_STAGE directory=DP_DIR dumpfile=spm_stage_1212.dmp
--    impdp dba_ops/... tables=SPM_STAGE directory=DP_DIR dumpfile=spm_stage_1212.dmp

-- 3) 대상(운영)에서 unpack
SELECT DBMS_SPM.UNPACK_STGTAB_BASELINE(
         table_name  => 'SPM_STAGE',
         table_owner => 'DBA_OPS',
         sql_handle  => 'SQL_1x9f2acbd7z3q')
FROM   dual;
```

pack 단계에서 `fixed`·`accepted`·`origin` 같은 조건으로 대상을 좁힐 수 있다. 운영에 옮길 때는 `fixed => 'NO'`로 좁혀서, 테스트의 강제 설정이 그대로 넘어오지 않게 하는 편이 안전하다.

---

## 4. 실무 결론과 체크리스트

### 4.1 회귀가 났을 때의 3단 대응

| 단계 | 하는 일 | 걸리는 지점 |
|---|---|---|
| 1. 확정 (수 분) | 3.1로 sql_id·plan_hash_value 전후 비교, 두 계획의 차이를 한 문장으로 | "느리다"와 "계획이 바뀌었다"를 구분하지 않으면 이후가 전부 헛일 |
| 2. 차단 (수십 분) | 좋은 계획을 3.2로 올리고 → 커서 무효화(3.6) → 건당 값 재확인 | AWR 보존 기간, 커서 무효화 누락 |
| 3. 정리 (당일~다음 유지보수) | 나쁜 계획 disable, 통계·인덱스 원인 별도 처리, evolve로 더 나은 계획 승격 | evolve는 실제 실행이라 부하를 동반 |

2단계에서 절대 하지 말아야 할 것은 **판단 없이 "일단 고정"**이다. 계획을 올리는 순간 그 계획은 검증 없이 합격한다(3.2 마지막 문단).

### 4.2 배포·패치 전 체크리스트

| 확인 | 이유 |
|---|---|
| `optimizer_capture_sql_plan_baselines`·`_use_...`의 **현재 값과 ISDEFAULT** | 19c 기본값은 `false`. 기억과 실제가 다르다 |
| 캡처 필터(`DBA_SQL_MANAGEMENT_CONFIG`) | 전 업무를 잡고 있으면 SMB 예산이 먼저 바닥난다 |
| `SYSAUX` 여유와 `SPACE_BUDGET_PERCENT` | 예산 초과 시 경보가 오고, 새 계획이 캡처되지 않는다 |
| 핵심 문장 목록(상위 sql_id 20~30개)과 각 baseline 유무 | 사고 나기 전에 "지킬 대상"을 정해 둔다 |
| fixed baseline 목록과 마지막 검증일 | 몇 달째 검증 안 된 fixed는 개선 기회를 잃은 상태 |
| 패치 후 `_fix_control`·`OPTIMIZER_FEATURES_ENABLE` 변경 여부 | 계획 변동의 흔한 입력 |
| 통계 수집 직후 회귀 감시 기간 | 통계 변경은 보통 야간 다음 날 오전에 드러난다 |
| evolve 작업 시간대 | 운영 피크에 실제 쿼리를 돌린다 |
| `PLAN_RETENTION_WEEKS`와 연말 배치 | 53주 기본값의 이유가 연간 쿼리다 |

### 4.3 상시 운영 (주간·월간)

- 주간: `accepted = NO`로 오래 남은 후보 수, `last_verified`가 오래된 accepted 계획, SMB 사용량.
- 월간: fixed 목록 재검토(정말 아직 강제해야 하나), disable해 둔 계획 중 다시 볼 것, 자동 evolve 리포트(`REPORT_AUTO_EVOLVE_TASK`) 확인.
- 분기: 리터럴 SQL 비중 점검 — SPM이 보호하지 못하는 구간이 얼마나 되는지.

```sql
-- 주간 점검 한 번에: 후보가 쌓였는데 검증이 안 된 문장
SELECT sql_handle
     , MIN(sql_text)                                          AS sql_text
     , COUNT(*)                                               AS plans
     , SUM(CASE WHEN accepted = 'YES' THEN 1 ELSE 0 END)       AS accepted_plans
     , SUM(CASE WHEN accepted = 'NO'  THEN 1 ELSE 0 END)       AS pending_plans
     , MAX(last_verified)                                     AS last_verified
FROM   dba_sql_plan_baselines
WHERE  enabled = 'YES'
GROUP  BY sql_handle
HAVING SUM(CASE WHEN accepted = 'NO' THEN 1 ELSE 0 END) > 0
ORDER  BY pending_plans DESC;
```

### 4.4 흔한 함정 일곱 가지

1. **캡처 파라미터 기본값을 오해한다.** 19c 기본값은 `false`다. 켜지 않은 DB에서 baseline을 찾으며 시간을 쓴다.
2. **리터럴 SQL을 보호하려 한다.** SPM에 force matching은 없다. 같은 모양의 SQL이 매번 다른 핸들로 잡히면 SPM은 아무것도 못 한다.
3. **baseline을 걸었는데 증상이 그대로다.** 대개 열려 있던 child cursor 때문이다. hard parse 전제를 잊으면 "SPM이 안 먹는다"는 결론으로 샌다.
4. **`AUTO-CAPTURE` 행의 실행 통계를 비교하려 한다.** 그 컬럼은 비어 있다. `V$SQL`·AWR로 봐야 한다.
5. **evolve를 피크에 돌린다.** 검증은 실제 실행이다. `time_limit`과 시간대를 정하지 않으면 부하 사고가 된다.
6. **fixed를 습관처럼 건다.** 회귀는 막지만 개선은 영구히 막는다.
7. **baseline을 인덱스 삭제의 안전장치로 착각한다.** 계획이 재현 불가가 되면 SPM은 새 계획을 허용한다. 인덱스 정리는 별도 절차다.

### 4.5 대안과 비교

| 방법 | 문장 수정 | 계획 결정 방식 | 검증 | 남는 흔적 |
|---|---|---|---|---|
| 힌트 | 필요 | 텍스트에 명시 | 사람 | SQL 안 |
| SQL Patch | 불필요 | 텍스트에 힌트 주입 | 사람 | 딕셔너리(패치) |
| SQL Profile | 불필요 | 보조 통계로 옵티마이저 보정 | SQL 튜닝(선택) | 딕셔너리(프로파일) |
| **SPM baseline** | 불필요 | accepted 계획 목록 | **evolve가 실행 비교** | SMB(계획 이력) |
| Stored Outline | 불필요 | 아웃라인 강제 | 없음 | 딕셔너리(레거시, `MIGRATE_STORED_OUTLINE`으로 이관) |

SPM의 차별점은 마지막에서 두 번째 칸이다. 다른 수단은 "이 계획으로 해라"에서 끝나지만, SPM은 "이 계획들 중에서 고르되, 새로 나온 것은 실행해 보고 합격시키겠다"까지 간다. 대신 그만큼 관리 비용이 있고, 그래서 캡처 범위와 evolve 주기를 정하는 일이 함께 필요하다.

---

## 5. 정리

계획 회귀의 반대말은 "계획 고정"이 아니다. **판단의 이력**이다. SPM은 그 이력을 `DBA_SQL_PLAN_BASELINES`라는 표로 남기고, 새 계획을 곧바로 실행하지 않고 심사대에 세운다. 그래서 SPM을 제대로 쓰는 팀과 그렇지 않은 팀의 차이는 `DBMS_SPM` 명령을 아는지가 아니라, *어느 계획을 합격시킬지 근거를 남기는지*에 있다.

이번에 정리하면서 다시 확인한 것 세 가지만 남긴다.

- 캡처는 **두 번째 실행**부터, 계획 선택은 **hard parse**에서만. 이 두 문장이 "왜 안 먹지"의 절반을 설명한다.
- 수동으로 올린 계획은 **검증 없이 합격**한다. 그래서 올리기 전 판단이 전부다.
- evolve는 **실제 실행**이다. 자동화하려면 시간과 상한을 먼저 정한다.

이 내용을 포함해 실무 치트시트로 정리한 전자책 시리즈도 준비해 두었습니다.

---

**네이버 블로그용 추천 제목**

1. 통계 뽑은 다음 날 실행계획이 뒤집혔다면 — Oracle SPM으로 계획 고정하는 순서
2. Oracle SPM 실무 해부: Plan Baseline 캡처·선택·Evolve 검증과 DBMS_SPM 명령어

**태그**

`#Oracle` `#SPM` `#SQLPlanBaseline` `#실행계획` `#DBMS_SPM` `#옵티마이저` `#DBA` `#SQL튜닝` `#계획고정` `#오라클성능`
