---
title: "Oracle 운영 DBA가 설계하는 AWS RDS/Aurora 무중단 마이그레이션 (SCT · DMS CDC · 정합성 검증)"
date: 2026-12-11
series: "연구노트 09 · AWS 마이그레이션"
tags: [Oracle, AWS, DMS, Aurora, PostgreSQL, 무중단 배포]
summary: "무중단 이관은 복사 속도가 아니라 되돌릴 수 있다는 증명의 문제였다. SCT 평가 보고서로 자동 변환 한계를 먼저 목록화하고, DMS CDC의 보조 로깅·LOB·태스크 설정을 정리한 뒤, 1단 건수·합계 → 2단 64버킷 해시 → 3단 행 단위 diff로 양쪽을 같은 기준으로 대조한다. Oracle DATE·NUMBER·'' vs NULL 함정은 PostgreSQL 16.2 50만 행 픽스처로 실측했고, 컷오버 5분 롤백 런북까지."
cards: [assets/2026-12-11-oracle-dms/01.png, assets/2026-12-11-oracle-dms/02.png, assets/2026-12-11-oracle-dms/03.png, assets/2026-12-11-oracle-dms/04.png, assets/2026-12-11-oracle-dms/05.png]
source: 2026-12-11_oracle-to-aws-dms-마이그레이션.md
---

> **연구노트 09 · Oracle 19c → Amazon Aurora PostgreSQL / RDS for MySQL · SCT + DMS CDC**
> 환경: Oracle Database 19c(동작·문서 기준), Aurora PostgreSQL 16 호환 / RDS for PostgreSQL 16, 실측은 로컬 **PostgreSQL 16.2** + 50만 행 픽스처
> 읽은 것: AWS DMS 사용자 가이드(Oracle 소스, PostgreSQL 대상, 데이터 검증, LOB 지원, 지원 DDL, 태스크 설정), Oracle→Aurora PostgreSQL 마이그레이션 플레이북(데이터 타입 대응), AWS SCT 평가 보고서·CLI 문서, Oracle SQL Language Reference(Nulls, 연결 연산자)
> 결론부터: **"무중단 이관"은 복사를 빨리 하는 문제가 아니라, 컷오버 5분 안에 되돌릴 수 있다는 것을 미리 증명해 두는 문제**였다. 도구(SCT·DMS)는 80%를 옮겨 주고, 나머지 20%가 다운타임을 만든다.

---

## 0. 이 글의 실측 범위

솔직하게 먼저 적는다.

| 구분 | 이 글에서 |
|---|---|
| Oracle 19c 동작 | **문서로 확인한 동작**만 서술. 이 환경에 Oracle 인스턴스가 없어 수치를 측정하지 않았다 |
| PostgreSQL 16.2 동작 | **직접 측정**. 50만 행 `orders_mig` 픽스처(54MB)로 정합성 검증 쿼리 비용과 타입 함정을 실측 |
| AWS DMS·SCT 사양 | AWS 공식 문서 기준. 기본값과 제약은 문서에 적힌 그대로 인용 |
| 다운타임 수치 | **설계 목표(RTO 5분, RPO 0)** 이지 측정값이 아니다 |

측정값을 지어내면 이직 면접에서 첫 질문에 무너진다. "내가 잰 것"과 "문서에 있는 것"을 끝까지 구분해서 쓴다.

---

## 1. 다운타임은 복사 속도에서 오지 않는다

"Oracle 3TB를 Aurora로 옮긴다"고 하면 다들 복사 시간부터 계산한다. DMS 풀로드는 사실 병목이 아니다. 병목은 **컷오버 창(window)** 이다.

실무에서 다운타임이 터지는 자리는 네 곳이다.

| # | 자리 | 증상 | 실제 원인 |
|---|---|---|---|
| 1 | 풀로드 | 예상보다 오래 걸림 | LOB 2단계 쓰기, 2차 인덱스가 살아 있는 상태로 적재, FK 검사 |
| 2 | 풀로드 → CDC 전환 | "복제가 시작됐는데 40분째 밀림" | 풀로드 중 쌓인 **cached changes** 를 한꺼번에 적용 |
| 3 | CDC 유지 | 배치 시간대마다 `CDCLatencyTarget` 폭증 | PK 없는 테이블의 `ALL COLUMNS` 보조 로깅, LOB 조회, 대상 인덱스 부재 |
| 4 | **컷오버** | "이관은 했는데 서비스가 안 뜬다" | 시퀀스 충돌, `''`/NULL, 대소문자, 잘린 식별자, 빠뜨린 GRANT — **앞 단계에서 못 본 것** |

1~3번은 시간이 걸릴 뿐 서비스는 살아 있다. 4번은 다르다. 그리고 4번의 원인은 대부분 **이관 전에 발견 가능한데 아무도 안 봤던 것**이다.

그래서 이 글의 순서는 이렇다.

1. 스키마가 자동으로 안 넘어가는 부분을 **먼저 목록화**하고(SCT 평가 보고서)
2. 데이터 의미가 바뀌는 곳을 **컷오버 전에** 잡고
3. 컷오버 직전·직후에 **양쪽을 같은 기준으로 대조**해서
4. 5분 안에 되돌릴 수 있는 상태로 전환한다.

---

## 2. SCT: 자동 변환율은 "할 수 있는 일"이지 "끝난 일"이 아니다

AWS SCT(Schema Conversion Tool)의 첫 산출물은 변환 스크립트가 아니라 **평가 보고서(assessment report)** 다. 이걸 먼저 뽑지 않으면 공수를 못 잡는다.

보고서가 주는 세 가지 숫자:

| 항목 | 의미 | 실무 해석 |
|---|---|---|
| Code object conversion % | 프로시저·함수·뷰 등이 자동/최소 수정으로 넘어가는 비율 | **낮으면 이관 일정이 여기서 늘어난다** |
| Storage object conversion % | 테이블·인덱스·제약 | 대개 높다. 낮으면 타입 매핑 문제 |
| Syntax elements conversion % | SELECT/PARTITION BY 등 문법 요소 | 애플리케이션 SQL 영향도 |
| Action items + conversion complexity | 수동 수정 항목, 1~10 가중 난이도 | 견적의 근거 |

GUI에서 `Create report` → `Save to PDF`로 뽑고, 여러 스키마를 한 번에 볼 때는 multiserver assessment로 CSV를 받는다. SCT CLI로도 같은 일을 한다.

```bash
# SCT CLI는 프로젝트를 열고 treePath 단위로 명령을 실행한다
CreateReport  -treePath: 'Servers.SOURCE_ORACLE.Schemas.MYSCHEMA' /
SaveReportPDF -treePath: 'Servers.SOURCE_ORACLE.Schemas.MYSCHEMA' /
              -file: '/home/sct/output/assessment.pdf' /
SaveReportCSV -treePath: 'Servers.SOURCE_ORACLE.Schemas.MYSCHEMA' /
              -directory: '/home/sct/output' /
```

### 2-1. 자동 변환이 안 되는 대표 지형

| Oracle | PostgreSQL | 판단 |
|---|---|---|
| PL/SQL 패키지 | 스키마 + 함수 여러 개 | **패키지 변수(세션 상태)가 사라진다.** 상태를 쓰는 패키지는 임시테이블·GUC로 재설계 |
| `PRAGMA AUTONOMOUS_TRANSACTION` | 없음 | `dblink`, 별도 커넥션, 또는 애플리케이션 분리. 로그 테이블에 감사 로그를 남기는 패턴이면 여기서 막힌다 |
| `CONNECT BY` 계층 쿼리 | `WITH RECURSIVE` | 자동 변환되지만 실행 계획이 완전히 달라진다. 깊이 제한(`LEVEL`)을 명시해야 한다 |
| `ROWNUM` | `LIMIT` / `row_number()` | `ROWNUM = 1`(존재 확인)과 `ROWNUM <= 10`(상위 N)을 섞어 쓰면 변환이 틀어진다 |
| `SYSDATE` | `now()` / `CURRENT_TIMESTAMP` | **`SYSDATE`는 DB 서버 시각, `now()`는 트랜잭션 시작 시각(timestamptz)**. 배치 트랜잭션이 길면 값이 다르다 |
| `DECODE`, `NVL` | `CASE`, `COALESCE` | 자동. 단 `DECODE`의 NULL==NULL 동등 비교는 `CASE`에서 재현 안 됨 |
| `MERGE` | `INSERT ... ON CONFLICT` 또는 `MERGE`(15+) | 15 미만이면 `ON CONFLICT`로. 다중 매칭 시 동작 차이 확인 |
| 함수 기반/비트맵 인덱스 | 표현식/부분 인덱스 | 비트맵 인덱스는 그대로 못 만든다. 저카디널리티 컬럼은 부분 인덱스·파티셔닝으로 |
| `(+)` 외부 조인 | `LEFT JOIN` | 자동. 괄호 중첩이 깊으면 결과 집합이 달라질 수 있어 건수 대조 필수 |
| 시노님(synonym) | 없음 | **경로를 스키마 한정 이름으로 바꾸거나 search_path로 흉내.** 애플리케이션 SQL이 시노님에 의존하면 여기서 대량 수정 |

SCT가 만든 결과는 **바로 적용하지 않는다.** `Apply to database` 대신 `Save as SQL`로 떨군 뒤, 검토·버전관리하고 apply한다. 이관에서 "자동 변환됐다"와 "운영에서 돈다"는 다른 문장이다.

---

## 3. 데이터 의미가 바뀌는 지점 (실측)

여기가 컷오버 사고의 본진이다. 아래는 전부 PostgreSQL 16.2에서 직접 돌려 확인한 결과다.

### 3-1. Oracle `DATE`는 날짜가 아니다

Oracle `DATE`는 **연·월·일·시·분·초**를 담는다. PostgreSQL `date`는 시각이 없다. SCT의 기본 매핑은 맞다.

| Oracle | PostgreSQL(SCT 기본) |
|---|---|
| `DATE` | `TIMESTAMP(0)` — 초 단위까지 보존 |
| `TIMESTAMP(p)` | `TIMESTAMP(p)` |
| `TIMESTAMP WITH TIME ZONE` | `TIMESTAMP(p) WITH TIME ZONE` |

문제는 **누군가 "날짜니까 date"라고 손으로 바꿀 때** 생긴다. 실측:

```sql
CREATE TABLE date_cut (d date);
INSERT INTO date_cut VALUES (timestamp '2026-12-11 01:59:09');
SELECT d FROM date_cut;
--     d
-- ------------
--  2026-12-11
```

시각이 조용히 사라진다. 에러도, 경고도 없다. 컷오버 뒤 "야간 배치가 새벽 0시 데이터를 안 잡는다"는 문의로 돌아온다.

### 3-2. `NUMBER` → `double precision`은 반올림 사고를 만든다

SCT 기본 규칙은 `NUMBER(p,s)` → `numeric(p,s)`, **정밀도·스케일을 안 쓴 `NUMBER`** → `double precision`이다. 두 번째가 함정이다.

```sql
-- 1) 10진 소수
SELECT 0.1::float8 + 0.2::float8 AS float_sum, (0.1::float8 + 0.2::float8) = 0.3::float8 AS eq;
--  float_sum       | eq
--  0.30000000000000004 | f

-- 2) 19자리 정수
SELECT 1234567890123456789::bigint AS exact, 1234567890123456789::float8::bigint AS through_float;
--        exact         |    through_float
--  1234567890123456789 | 1234567890123456768

-- 3) 50만 행 합계
SELECT sum(amount) AS numeric_sum, sum(amount::float8) AS float8_sum, sum(amount) = sum(amount::float8)::numeric AS same
FROM orders_mig;
--  numeric_sum  |    float8_sum     | same
--  275022540.85 | 275022540.8500028 | f
```

원장 금액이면 이건 사고다. 조치:

- 정밀도·스케일 없는 `NUMBER`는 **데이터를 읽어 실제 최대 자릿수를 구한 뒤** `numeric(p,s)`나 `bigint`로 매핑한다. SCT 매핑 규칙 JSON으로 일괄 적용할 수 있다.
- PK/FK 컬럼만 `bigint`로 올리는 SCT 옵션(Convert NUMBER Primary\Foreign key to BIGINT)도 있다. 인덱스 크기와 조인 성능에 유리하다.
- 매핑을 바꾼 뒤 **컬럼을 참조하는 프로시저 변수·파라미터 타입까지 같이** 바꾼다. 안 바꾸면 계획이 나빠진다.

### 3-3. `''`와 `NULL` — Oracle은 같고, PostgreSQL은 다르다

Oracle 문서는 명시한다.

> "The database treats a character value with a length of zero as null." — Oracle SQL Language Reference, Nulls

PostgreSQL은 `''`를 **길이 0인 문자열**로 저장한다. 그래서 세 가지가 한꺼번에 어긋난다.

```sql
-- (1) NOT NULL 컬럼: Oracle에서 통과하던 ''가 PG에서는 그대로 들어간다
CREATE TABLE legacy_codes (code varchar(20) NOT NULL, label varchar(50));
INSERT INTO legacy_codes VALUES ('', 'empty');   -- 성공
SELECT count(*) FILTER (WHERE code = '') AS empty_rows, count(*) FILTER (WHERE code IS NULL) AS null_rows
FROM legacy_codes;
--  empty_rows | null_rows
--           1 |         0

-- (2) 반대 방향: NULL은 막힌다 (DMS가 옮기면 여기서 태스크가 멈춘다)
INSERT INTO legacy_codes VALUES (NULL, 'null');
-- ERROR: null value in column "code" violates not-null constraint

-- (3) 유니크 인덱스: ''가 중복으로 취급된다 (Oracle에서는 둘 다 NULL이라 중복 아님)
CREATE TABLE legacy_uniq (code varchar(20), UNIQUE (code));
INSERT INTO legacy_uniq VALUES (''), ('');
-- ERROR: duplicate key value violates unique constraint "legacy_uniq_code_key"
```

가장 위험한 건 (3)이다. Oracle에서 "값이 없으면 빈 문자열"로 설계된 레거시 컬럼에 `''`가 여러 건 있으면, 이관 중 유니크 인덱스에서 충돌한다.

대응 순서:

1. 이관 전에 **`''` 를 가진 컬럼을 전수 조사**한다(아래 SQL).
2. 의미를 정한다: "없음"이면 `NULL`로 바꾸고, 진짜 빈 값이면 유니크 대상에서 빼거나 부분 유니크 인덱스(`WHERE code <> ''`)로 바꾼다.
3. 애플리케이션에서 `WHERE col = ''`로 조회하던 코드를 `col IS NULL OR col = ''`로 고친다. 안 고치면 조회가 0건이 된다.

```sql
-- Oracle: 빈 문자열이 'NULL'로 저장돼 있으므로, 반대로 "길이 0인 값"은 존재하지 않는다.
-- 그래서 Oracle 쪽에서는 'CHAR' 컬럼의 공백 패딩과 'NULL 허용 여부'를 본다.
SELECT table_name, column_name, data_type, nullable
FROM   user_tab_columns
WHERE  data_type IN ('VARCHAR2','CHAR','NVARCHAR2')
ORDER  BY table_name, column_name;

-- PostgreSQL 이관 후: ''가 실제로 들어왔는지
SELECT schemaname, relname, attname
FROM   pg_stats
WHERE  most_common_vals::text = '{""}';
```

### 3-4. 연결 연산자 `||`의 NULL — 체크섬이 조용히 행을 버린다

이건 이관 자체보다 **검증**에서 사람을 잡는 함정이다. Oracle의 `||`는 NULL을 무시하고 다른 쪽 값을 돌려준다.

```sql
-- Oracle
SELECT 'A' || NULL FROM dual;   -- 'A'
```

PostgreSQL의 `||`는 NULL이 하나라도 있으면 NULL이다. 그래서 "컬럼을 다 이어 붙여 해시"하는 검증 쿼리를 Oracle 습관대로 쓰면, **NULL이 있는 행이 전부 계산에서 빠진다.** 실측(메모 컬럼 5%가 NULL인 50만 행):

```sql
-- Oracle식으로 쓴 체크섬 (PG에서는 틀린다)
SELECT count(*) AS total,
       count(order_id::text || cust_id::text || status || amount::text || created_at::text || memo) AS survived,
       count(*) - count(order_id::text || cust_id::text || status || amount::text || created_at::text || memo) AS swallowed
FROM orders_mig;
--  total  | survived | swallowed
--  500000 |   475000 |     25000

-- coalesce로 감싼 뒤
SELECT count(*) AS total,
       count(order_id::text || cust_id::text || status || amount::text
             || to_char(created_at,'YYYYMMDDHH24MISS') || coalesce(memo,'')) AS survived
FROM orders_mig;
--  total  | survived
--  500000 |   500000
```

**50만 건 중 2만 5천 건이 검증에서 사라졌는데, 두 쿼리 모두 "성공"으로 끝난다.** 검증 쿼리는 NULL이 하나도 안 섞이게 `coalesce`로 감싸고, `count(*)`와 반드시 같이 찍어야 한다.

### 3-5. `NLS_DATE_FORMAT`에 기대는 코드

Oracle에서 `TO_DATE('2026-12-11')`은 세션 `NLS_DATE_FORMAT`에 의존한다. 개발 DB는 `YYYY-MM-DD`, 운영은 `RR/MM/DD`인 경우가 실제로 있다. PostgreSQL에는 세션 기본 포맷이 없어서 `to_date('2026-12-11')`은 **에러**다(모호하기 때문).

- 이관 대상 코드에서 **포맷을 생략한 `TO_DATE`/`TO_CHAR`를 전수 치환**한다: `to_date(x,'YYYY-MM-DD')`, `to_char(d,'YYYYMMDDHH24MISS')`.
- `DATE` 타입에 시각을 넣고 `TRUNC()`로 자르던 코드는 `date_trunc('day', ...)`로 바꾼다. `TRUNC(date)`와 `date_trunc`는 타임존 동작이 다르다.

### 3-6. 대소문자와 식별자 63바이트

Oracle은 따옴표 없는 식별자를 **대문자로 저장**한다. PostgreSQL은 **소문자로 접어 저장**한다.

```sql
CREATE TABLE "ORDERS_UPPER" (id int);
SELECT count(*) FROM ORDERS_UPPER;      -- ERROR: relation "orders_upper" does not exist
SELECT count(*) FROM "ORDERS_UPPER";    -- OK
```

DMS 테이블 매핑에 `convert-lowercase` 변환 규칙을 걸어 소스의 대문자 이름을 소문자로 내리는 게 표준 절차다. MySQL 대상이면 `lower_case_table_names` 설정까지 맞춰야 한다(플랫폼별 기본값이 다르고, 데이터 디렉터리 초기화 후에는 못 바꾼다).

그리고 **이름 길이**다. PostgreSQL 식별자는 63바이트에서 잘린다.

```sql
-- Oracle에서 30자(또는 128자) 이름을 쓰던 인덱스가 PG에서 잘리면
-- 서로 다른 두 인덱스가 같은 이름이 되어 "이미 존재" 에러가 난다
SELECT index_name, length(index_name)
FROM   user_indexes
WHERE  length(index_name) > 63
ORDER  BY length(index_name) DESC;
```

잘린 이름 두 개가 충돌하면 SCT는 조용히 뒤에 접미사를 붙인다. 그러면 애플리케이션 힌트(`/*+ INDEX(...) */`)와 운영 문서가 전부 어긋난다. **이관 전에 이름 매핑표를 만든다.**

### 3-7. 그 밖에 문서로 확인한 것들

| 항목 | 동작 | 대응 |
|---|---|---|
| `CHAR(n)` 공백 패딩 | 양쪽 다 패딩하지만 비교 규칙이 다르다 | 비교 컬럼은 `varchar` + `rtrim` 명시 |
| `VARCHAR2(10 BYTE)` | PG의 `varchar(10)`은 **문자 수** | 한글 컬럼은 바이트 기준으로 길이 재계산. 안 하면 적재 시 잘림 |
| NULL 문자(U+0000) | DMS가 **공백(0x20)으로 바꿔** 넣는다(PostgreSQL 제약) | 원본에 U+0000이 있으면 이관 후 값이 달라진다. 사전 탐지 |
| `LONG`, `LONG RAW` | deprecated, LOB로 변환 | 2GB 제한·인라인 저장 차이 확인 |
| BOOLEAN 부재 | Oracle은 `CHAR(1)`/`NUMBER(1)`로 흉내 | PG `boolean`으로 바꾸면 앱의 `'Y'/'N'` 비교가 전부 깨진다. 의도적으로 `char(1)` 유지 |
| 빈 문자열 PK | Oracle은 NULL이라 PK 불가 | PG에서는 `''`가 PK가 될 수 있다. 데이터 의미 확인 |

---

## 4. DMS CDC 아키텍처

### 4-1. 전체 그림

```
[Oracle 19c 운영]                         [Aurora PostgreSQL / RDS]
  ARCHIVELOG ── redo ──┐                     │
  보조 로깅(필수)       │                     │
                       ▼                     │
              ┌──────────────────┐           │
              │ DMS Replication  │  Full Load│ (COPY, 테이블 단위 병렬)
              │ Instance         │──────────▶│
              │  Source: LogMiner│           │
              │  or Binary Reader│  CDC      │ (트랜잭션 단위 apply)
              └──────────────────┘──────────▶│
                       │                     │
             CDCLatencySource                 │
             CDCLatencyTarget ────────────────┘
```

구성요소는 네 개다: 소스 엔드포인트, 대상 엔드포인트, **복제 인스턴스**, 태스크(테이블 매핑 + 태스크 설정). 이관 설계에서 결정해야 하는 것도 네 개다.

1. **redo를 어떻게 읽을 것인가** — LogMiner(기본) vs Binary Reader(`useLogMinerReader=N;useBfile=Y;`)
2. **무엇을 보조 로깅할 것인가**
3. **풀로드와 CDC를 어떻게 나눌 것인가**
4. **무엇으로 "같다"고 증명할 것인가**

### 4-2. 소스 준비 — 여기서 90%가 갈린다

DMS Oracle 소스의 전제조건은 문서에 명확하다.

```sql
-- 1) ARCHIVELOG 모드
SELECT log_mode FROM v$database;              -- ARCHIVELOG 여야 한다

-- 2) 데이터베이스 레벨 보조 로깅
SELECT supplemental_log_data_min FROM v$database;   -- YES 또는 IMPLICIT
ALTER DATABASE ADD SUPPLEMENTAL LOG DATA;

-- 3) 테이블 레벨 (PK가 있는 경우)
ALTER TABLE app.orders ADD SUPPLEMENTAL LOG DATA (PRIMARY KEY) COLUMNS;

-- 4) PK도 유니크 인덱스도 없는 테이블 (있으면 반드시)
ALTER TABLE app.audit_log ADD SUPPLEMENTAL LOG DATA (ALL) COLUMNS;
```

주의할 점 세 가지.

- **`addSupplementalLogging` 기본값을 믿지 말 것.** DMS 문서에는 "기본으로 PK 보조 로깅을 자동 추가한다"는 서술과 "기본은 꺼짐"이라는 서술이 버전별로 공존한다. 어느 쪽이든 **컷오버 전에 `DBA_LOG_GROUPS`로 실제 로그 그룹을 직접 확인**하는 게 답이다.

  ```sql
  SELECT owner, table_name, log_group_name, log_group_type
  FROM   dba_log_groups
  WHERE  owner = 'APP'
  ORDER  BY table_name;
  ```

- **자동 추가를 켜려면 `ALTER ANY TABLE` 권한이 필요하다.** 없으면 DMS가 태스크 시작 단계에서 에러를 낸다. DBA에게 요청할 목록: `SELECT ANY TRANSACTION`, `ALTER ANY TABLE`(보조 로깅), `EXECUTE ON DBMS_LOGMNR`, 관련 `V$` 뷰 조회.
- **PK 없는 테이블은 `ALL COLUMNS` 보조 로깅이 필요하고, 그만큼 redo가 커져 CDC 지연이 늘어난다.** 이관 전에 PK를 붙일 수 있으면 붙이는 게 낫다. 못 붙이면 그 테이블만 별도 태스크로 분리한다.

DMS는 **premigration assessment(PMA)** 로 ARCHIVELOG·아카이브 보존·권한·보조 로깅(부분)을 자동 점검한다. 태스크 만들기 전에 이걸 먼저 돌리는 습관이 좋다.

### 4-3. 태스크 설정 — 기본값에서 바꿔야 하는 것

```json
{
  "FullLoadSettings": {
    "TargetTablePrepMode": "TRUNCATE_BEFORE_LOAD",
    "StopTaskCachedChangesNotApplied": true,
    "MaxFullLoadSubTasks": 8
  },
  "TargetMetadata": {
    "SupportLobs": true,
    "FullLobMode": false,
    "LimitedSizeLobMode": true,
    "LobMaxSize": 32,
    "BatchApplyEnabled": false
  },
  "ValidationSettings": {
    "EnableValidation": true,
    "ValidationMode": "ROW_LEVEL",
    "ValidationPartialLobSize": 32
  },
  "Logging": { "LogComponents": [{ "Id": "TARGET_APPLY", "Severity": "LOGGER_SEVERITY_DEFAULT" }] }
}
```

설정마다 이유가 있다.

| 설정 | 왜 |
|---|---|
| `StopTaskCachedChangesNotApplied: true` | 풀로드가 끝나면 **CDC 적용 전에 태스크를 멈춘다.** 이 틈에 2차 인덱스·FK·트리거를 만든다. 안 멈추면 인덱스 없는 테이블에 CDC가 붙어 매 변경이 풀스캔이 된다 |
| `TargetTablePrepMode` | 스키마를 SCT로 미리 만들었으면 `TRUNCATE_BEFORE_LOAD` 또는 `DO_NOTHING`. `DROP_AND_CREATE`는 SCT가 만든 제약·기본값을 날린다 |
| `LimitedSizeLobMode` + `LobMaxSize` | 기본이 제한 LOB 모드다. **한도를 넘는 LOB는 잘리고 경고만 남는다.** 사전에 최대 LOB 길이를 재야 한다 |
| `ValidationPartialLobSize` | 제한 LOB 모드로 검증할 때는 `LobMaxSize`와 **같은 값**으로 맞춰야 한다 |
| `BatchApplyEnabled: false` | 기본은 트랜잭션 단위 apply. 배치가 필요하면 켜되, **PK/UK 없는 테이블은 insert만 배치되고 update/delete는 한 건씩** 돈다 |

PostgreSQL 대상에서 풀로드 중에 꼭 해야 하는 것:

```sql
-- FK는 트리거로 구현된다. DMS는 테이블을 하나씩 적재하므로 FK가 켜져 있으면 실패한다.
SET session_replication_role = replica;   -- 세션 레벨. RDS/Aurora는 파라미터 그룹으로도 제어
```

실측으로 확인한 동작:

```sql
SET session_replication_role = replica;
INSERT INTO child_t VALUES (1, 999);        -- 부모 없는 행, 통과
SET session_replication_role = origin;
INSERT INTO child_t VALUES (2, 999);        -- ERROR: violates foreign key constraint
```

### 4-4. LOB: "잘렸는지 아무도 모른다"가 기본값

DMS의 LOB 처리는 세 모드다.

| 모드 | 동작 | 대가 |
|---|---|---|
| Limited(기본) | `LobMaxSize`(기본 32KB)까지 인라인, 초과분은 **잘림 + 경고** | 빠르다. 대신 **데이터 손실이 조용히** 일어난다 |
| Full | 조각 단위로 전부 | 매우 느리고, **CDC에는 PK/UK 필수** |
| Inline | 작은 LOB은 인라인, 큰 것만 조회 | 대부분 작을 때 최적 |

그리고 LOB가 있는 테이블은 **CDC 중 PK 또는 유니크 인덱스가 반드시 필요**하다. DMS가 LOB 값을 소스에서 다시 조회해야 하기 때문이다. 대상 LOB 컬럼은 2단계 쓰기(값 제외 insert → update) 때문에 **일시적으로 nullable이어야** 한다.

사전 점검:

```sql
-- Oracle: LOB 최대 길이 (Limited 모드 한도 결정)
SELECT table_name, column_name, data_type
FROM   user_tab_columns
WHERE  data_type IN ('CLOB','BLOB','NCLOB','LONG');

SELECT MAX(DBMS_LOB.GETLENGTH(doc)) FROM app.documents;
```

### 4-5. DMS 검증(Validation)의 한계

DMS 데이터 검증은 강력하지만, **"검증됨"이 "정합"의 증명은 아니다.**

- **PK 또는 유니크 인덱스가 없으면 검증 자체를 못 한다.** 테이블 상태가 `No primary key`로 남는다.
- Oracle 키가 `NOVALIDATE`로 만들어졌으면 키로 인정하지 않는다.
- **PostgreSQL 대상 PK 컬럼의 collation이 `C`가 아니면 정렬 순서가 달라 검증이 실패**한다(Oracle은 바이너리 정렬).
- 실패·정지 레코드가 **10,000건을 넘으면 검증을 중단**한다.
- 검증 쿼리가 300초(`ValidationQueryWaitTimeout` 기본) 넘게 응답 없으면 그 테이블은 `Table error`로 끝난다.
- 검증은 **행 값 비교**다. `''`→NULL, `float8` 반올림 같은 *의미* 변화는 "같다"고 판정될 수도, 다르다고 판정될 수도 있다. 그래서 아래 6장의 자체 대조가 필요하다.
- 불일치는 대상의 `awsdms_validation_failures_v1` 테이블에 남는다. Oracle/MSSQL 소스 → PostgreSQL/Aurora PG 대상이면 **Data resync**로 자동 재동기화가 가능하다.

### 4-6. DDL은 동결한다

DMS는 일부 DDL을 복제한다(create/drop/rename table, add/drop/rename column, truncate 등). 하지만 이기종 이관에서 이걸 신뢰하면 안 된다.

- DMS는 `ALTER TABLE ... ADD column ... DEFAULT`의 **기본값을 복제하지 않고 NULL로 넣는다.**
- 연속된 DDL(DDL→DML→DDL)은 로그 파싱을 깨뜨려 데이터 유실로 이어진다.
- DDL이 대상에 적용되지 않으면 그 테이블은 복제에서 **정지(suspend)** 되고, 이후 변경이 조용히 안 들어간다.

그래서 컷오버 2주 전부터 **소스에 DDL 금지 공지 + 배포 캘린더 잠금**을 건다. 이건 기술이 아니라 운영 절차이고, 이걸 못 지키는 조직은 무중단 이관을 하면 안 된다.

---

## 5. 컷오버 전 체크리스트

이관 D-14에 이 표를 다 채우지 못하면 컷오버 날짜를 옮긴다.

| # | 항목 | 확인 방법 | 실패 시 |
|---|---|---|---|
| 1 | ARCHIVELOG + 아카이브 보존 | `v$database`, `v$archived_log` | CDC 시작 불가 |
| 2 | DB/테이블 보조 로깅 | `dba_log_groups` | update/delete 유실 |
| 3 | PK·UK 없는 테이블 목록 | 아래 SQL | 검증 불가, CDC 지연 |
| 4 | LOB 최대 길이 vs `LobMaxSize` | `DBMS_LOB.GETLENGTH` | 조용한 잘림 |
| 5 | 시퀀스·IDENTITY 목록과 현재값 | `user_sequences` | 컷오버 직후 PK 충돌 |
| 6 | 2차 인덱스·FK·트리거 생성 순서 | 런북 | CDC가 풀스캔 |
| 7 | GRANT·롤·DBLINK·시노님 | `dba_sys_privs` 등 | 앱 권한 오류 |
| 8 | 스케줄러 잡·크론 | `dba_scheduler_jobs` | 배치 미실행 |
| 9 | 식별자 63바이트 초과 목록 | `length(index_name) > 63` | 이름 충돌 |
| 10 | `''`·U+0000·BOOL 흉내 컬럼 | 3장 SQL | 제약 위반·값 변형 |
| 11 | 통계 갱신 | 대상에서 `ANALYZE` | 첫 쿼리 느림 |
| 12 | 애플리케이션 커넥션 문자열·드라이버 | 앱팀 | 전환 후 재연결 실패 |

PK 없는 테이블 찾기:

```sql
SELECT t.owner, t.table_name, t.num_rows
FROM   dba_tables t
WHERE  t.owner = 'APP'
AND    NOT EXISTS (SELECT 1 FROM dba_constraints c
                   WHERE  c.owner = t.owner AND c.table_name = t.table_name
                   AND    c.constraint_type IN ('P','U'))
AND    NOT EXISTS (SELECT 1 FROM dba_indexes i
                   WHERE  i.table_owner = t.owner AND i.table_name = t.table_name
                   AND    i.uniqueness = 'UNIQUE')
ORDER  BY t.num_rows DESC;
```

시퀀스 현재값 덤프(컷오버 때 대상에 적용할 값):

```sql
SELECT sequence_owner, sequence_name, last_number, increment_by, cache_size
FROM   dba_sequences
WHERE  sequence_owner = 'APP'
ORDER  BY sequence_name;
```

---

## 6. 정합성 검증: 3단으로 나눠서, 양쪽에서 같은 기준으로

여기가 이 글의 핵심이다. "무중단"을 주장하려면 **컷오버 직전에 RPO 0을 증명**해야 한다. 전체 테이블을 한 번에 해시하면 느리고 메모리를 터뜨린다. 3단으로 쪼갠다.

### 6-1. 실측: 세 가지 방식의 비용 (PostgreSQL 16.2, 50만 행 54MB)

| 방식 | 쿼리 | 시간 | 메모리 | 잡는 것 |
|---|---|---|---|---|
| 1단 건수·합계 | `count(*)`, `sum(amount)` | **29ms** | - | 대량 유실, 잘린 적재 |
| 2단 전체 해시 | `md5(string_agg(... ORDER BY pk))` | **541ms** | **테이블 전체 정렬**(12M 행이면 GB 단위) | 모든 차이 |
| 2단 버킷 해시 | 64버킷 `sum(hashtextextended(...))` | **464ms** | HashAgg 801kB **고정** | 모든 차이 + 위치 |
| 3단 최근 변경 | `WHERE updated_at > watermark` | **28ms**(4.5만 행) | - | CDC 구간 유실 |

전체 해시는 50만 행에서는 쓸 만하지만, 1,200만 행이면 `string_agg`가 정렬용 메모리를 GB 단위로 잡고 디스크로 흘러넘친다. 반면 **버킷 해시는 버킷 수만큼만 메모리를 쓴다.** 테이블이 10배가 되어도 메모리는 그대로다.

그래서 표준 절차는 이렇게 된다.

1. **1단(29ms)**: 테이블마다 건수·숫자 합계·키 min/max. 여기서 어긋나면 2단은 의미 없다.
2. **2단(464ms)**: 64버킷 해시로 "어느 구간이 다른지" 좁힌다.
3. **3단**: 다른 버킷만 행 단위로 `EXCEPT`/`MINUS` 해서 실제 행을 뽑는다.

실측으로 확인한 2→3단 동작: 50만 행 사본에서 **한 행만** 금액과 메모를 바꿔 놓고 돌렸다.

```sql
-- 2단: 불일치 버킷 찾기
SELECT count(*) AS mismatched_buckets, min(b) AS first_bucket
FROM (
  SELECT a.b, a.h AS src, c.h AS tgt
  FROM (SELECT order_id % 64 b, sum(hashtextextended(order_id::text||cust_id::text||status||'|'||
                 to_char(amount,'FM999999999999990.00')||'|'||
                 to_char(created_at,'YYYYMMDDHH24MISS')||'|'||coalesce(memo,''),0)) h
        FROM orders_mig GROUP BY 1) a
  JOIN (SELECT order_id % 64 b, sum(hashtextextended(order_id::text||cust_id::text||status||'|'||
                 to_char(amount,'FM999999999999990.00')||'|'||
                 to_char(created_at,'YYYYMMDDHH24MISS')||'|'||coalesce(memo,''),0)) h
        FROM orders_copy GROUP BY 1) c USING (b)
  WHERE a.h <> c.h) d;
--  mismatched_buckets | first_bucket
--                   1 |            1        (815ms)

-- 3단: 그 버킷만 행 단위로
SELECT count(*) FROM (
  SELECT order_id::text||'|'||to_char(amount,'FM999999999999990.00')||'|'||coalesce(memo,'') AS t
  FROM orders_mig WHERE order_id % 64 = 1
  EXCEPT
  SELECT order_id::text||'|'||to_char(amount,'FM999999999999990.00')||'|'||coalesce(memo,'') AS t
  FROM orders_copy WHERE order_id % 64 = 1) x;
-- 1        (250ms)
```

64버킷 중 정확히 1개가 다르다고 나오고, 그 안에서 1행이 나온다. **"어딘가 다르다"가 아니라 "123457번 행의 amount와 memo가 다르다"까지 3초 안에 좁힌다.**

### 6-2. 교차 엔진 대조: 양쪽에서 같은 함수를 쓸 수는 없다

여기서 대부분의 런북이 무너진다. PostgreSQL에는 `hashtextextended`가 있고 Oracle에는 없다. Oracle의 `ORA_HASH`는 PG에 없다. **양쪽 해시 함수가 다르면 결과를 비교할 수 없다.**

해결은 **표준 MD5로 통일**하는 것이다. Oracle 12c+ `STANDARD_HASH(x,'MD5')`와 PostgreSQL `md5(x)`는 **입력 바이트가 같으면 결과가 같다.**

```sql
-- Oracle: 정규화 문자열 → MD5 → 앞 15자리(60비트)를 숫자로 → 버킷 합계
SELECT MOD(order_id, 64) AS bucket,
       COUNT(*) AS cnt,
       SUM(amount) AS amt,
       SUM(TO_NUMBER(SUBSTR(RAWTOHEX(STANDARD_HASH(
             order_id || '|' || cust_id || '|' || status || '|' ||
             TO_CHAR(amount,  'FM999999999999990.00') || '|' ||
             TO_CHAR(created_at, 'YYYYMMDDHH24MISS') || '|' ||
             NVL(memo, ' '), 'MD5')), 1, 15), 'XXXXXXXXXXXXXXXX')) AS digest
FROM   app.orders
GROUP  BY MOD(order_id, 64)
ORDER  BY 1;
```

```sql
-- PostgreSQL: 같은 정규화 문자열 → md5 → 앞 15자리(60비트)를 bigint로 → 버킷 합계
SELECT order_id % 64 AS bucket,
       count(*) AS cnt,
       sum(amount) AS amt,
       sum(('x' || substr(md5(
             order_id::text || '|' || cust_id::text || '|' || status || '|' ||
             to_char(amount, 'FM999999999999990.00') || '|' ||
             to_char(created_at, 'YYYYMMDDHH24MISS') || '|' ||
             coalesce(memo, ' ')), 1, 15))::bit(60)::bigint) AS digest
FROM   orders
GROUP  BY 1
ORDER  BY 1;
```

정규화 규칙을 지켜야 결과가 맞는다.

1. **NULL을 같은 문자로** — Oracle `NVL(memo,' ')`, PG `coalesce(memo,' ')`. `''`를 쓰면 Oracle에서는 NULL이 되고 PG에서는 빈 문자열이 되어 또 갈린다.
2. **숫자는 같은 포맷 모델로** — `TO_CHAR(x,'FM999999999999990.00')`. 끝자리를 `9`가 아니라 **`0`** 으로 둬야 0이 `0.00`으로 나온다. `9`로 두면 PG는 `.00`을 돌려준다(실측).
3. **날짜는 24시간 포맷으로** — `'YYYYMMDDHH24MISS'`. 시간대가 다르면 `TIMESTAMP WITH TIME ZONE`은 반드시 `AT TIME ZONE 'UTC'`로 고정.
4. **정렬은 PK로만, 양쪽이 같은 순서** — 문자열 정렬(COLLATE)에 기대면 안 된다. DMS 검증도 PG 대상 PK collation이 `C`가 아니면 실패한다.
5. **바이트가 같아야 한다** — Oracle DB 캐릭터셋이 `AL32UTF8`이면 `STANDARD_HASH`가 UTF-8 바이트를 해시하므로 PG `md5`와 일치한다. `KO16MSWIN949`이면 **일치하지 않는다.** 그 경우 한글 컬럼은 해시 대상에서 빼고 길이·건수로만 대조한다.
6. **60비트로 자르는 이유** — MD5 16바이트를 64비트 정수로 캐스팅하면 PG에서 부호 있는 음수가 나온다(실측: `-8070080442485551184`). 앞 15자리(60비트)로 자르면 Oracle `TO_NUMBER(...,'XXXX...')`로도 안전하게 숫자가 된다.

비용은 정직하게 말하면 **`hashtextextended`보다 약 4배 느리다**(50만 행 1.6초 vs 0.46초). 교차 엔진 대조에 쓸 최종 확인은 MD5로, 반복 튜닝용 내부 비교는 엔진 전용 함수로 쓰는 게 현실적이다.

### 6-3. 컷오버 직전/직후에 실제로 찍는 순서

```text
T-30m  [1] 애플리케이션 쓰기 차단 (소스 읽기 전용 전환 또는 라우터에서 write 차단)
T-25m  [2] DMS CDCLatencyTarget == 0 이 될 때까지 대기 (CloudWatch)
T-24m  [3] DMS ValidationState 확인 + awsdms_validation_failures_v1 조회
T-20m  [4] 1단 대조: 테이블별 count/sum/min/max  (양쪽 동시 실행)
T-15m  [5] 2단 대조: 64버킷 MD5 digest
T-10m  [6] 3단 대조: 불일치 버킷만 EXCEPT/MINUS → 0건 확인
T-8m   [7] 시퀀스 setval 점프 (소스의 last_number + 여유)
T-6m   [8] 2차 인덱스·FK·트리거 활성화, ANALYZE
T-4m   [9] 스모크 테스트 (핵심 5개 경로, 읽기/쓰기)
T-0    [10] 커넥션 문자열 전환 → 쓰기 허용
T+5m   [11] 판정: 계속 / 롤백 (§7)
```

시퀀스는 반드시 **여유를 두고 점프**한다. DMS는 CDC 중 시퀀스 값을 복제하지 않는다.

```sql
-- PostgreSQL: 적재된 최대값 + 여유(동시 쓰기 대비)로 점프
SELECT setval('orders_order_id_seq', (SELECT max(order_id) FROM orders) + 100000);
```

실측으로 확인한 사고 방식(1,000건 풀로드 후):

```sql
SELECT max(ticket_id), (SELECT last_value FROM tickets2_ticket_id_seq),
       (SELECT is_called FROM tickets2_ticket_id_seq) FROM tickets2;
--  max  | last_value | is_called
--  1000 |          1 | f

INSERT INTO tickets2 (title) VALUES ('first after cutover');
-- ERROR: duplicate key value violates unique constraint "tickets2_pkey"
-- DETAIL: Key (ticket_id)=(1) already exists.
```

`setval(seq, max)`은 `is_called=true`로 세워져 다음 값이 `max+1`이 된다. 그런데 **소스가 아직 쓰고 있었다면 그 max도 이미 낡았다.** 컷오버 창이 길수록 여유 폭을 키운다(수만~수십만). 시퀀스 번호가 띄엄띄엄해도 대부분의 업무에는 영향이 없다. **연속성이 꼭 필요한 업무(회계 전표번호 등)만 별도 설계**한다.

---

## 7. 런북과 5분 롤백

### 7-1. "무중단"의 정의를 먼저 합의한다

같은 말을 다르게 이해하면 프로젝트가 끝나고 싸운다. 문서에 이렇게 적고 시작한다.

- **RTO 5분**: 쓰기 차단부터 서비스 정상까지 5분
- **RPO 0**: 컷오버 시점 이전 커밋은 100% 대상에 존재
- **허용 데이터 차이**: 없음(업무 규칙상 `''`→NULL 같은 명시적 변환은 제외하고 목록화)
- **롤백 판정 기준**: 아래 3개 중 하나라도 5분 내 충족 안 되면 즉시 롤백

| 판정 지표 | 기준 |
|---|---|
| 핵심 경로 에러율 | 5분간 1% 초과 |
| p95 응답시간 | 이관 전 대비 3배 초과 |
| 쓰기 실패 | PK 충돌·제약 위반 1건 이상 |

### 7-2. 5분 롤백이 가능한 이유 — 소스를 죽이지 않았기 때문

롤백이 5분인 건 마법이 아니라 **컷오버 후에도 Oracle을 읽기 전용으로 살려 두기** 때문이다.

```text
T+0:00  이상 감지
T+0:30  커넥션 문자열을 Oracle로 되돌림 (DNS TTL 30초 이하 / 라우터 규칙 / 앱 재시작 없이)
T+1:30  Oracle 쓰기 재허용 (ALTER DATABASE READ WRITE 또는 라우터 write 해제)
T+2:00  대상(Aurora)에만 들어간 쓰기 목록 추출
T+4:00  그 행들을 Oracle에 MERGE로 재적용 (또는 업무적으로 폐기 승인)
T+5:00  롤백 완료 선언, 원인 분석 착수
```

핵심은 **T+0~T+2 사이에 대상에만 쓰인 행**이다. 이걸 세지 못하면 롤백이 아니라 데이터 분실이다. 대비책 3개:

1. **애플리케이션 타임스탬프 컬럼을 이용**한다(`updated_at >= cutover_ts`). 이관 전에 모든 대상 테이블에 이 컬럼이 있는지 확인해 둔다.
2. 없으면 **역방향 DMS 태스크(PostgreSQL → Oracle)** 를 T+0에 미리 띄워 둔다. 이기종 역방향도 태스크로 구성 가능하다. 단, 역방향은 대상 스키마가 Oracle 문법으로 살아 있어야 하고, 컷오버 창 동안만 돌린다.
3. 둘 다 안 되면 **쓰기 차단을 T+0까지 유지**하고, 서비스는 읽기 전용으로 5분 버틴다. 이게 가장 흔한 타협이다.

```sql
-- 컷오버 후 대상에만 쓰인 행 추출 (cutover_ts 이전 데이터는 Oracle에 이미 있음)
SELECT * FROM orders WHERE updated_at >= timestamp '2026-12-11 02:00:00';

-- Oracle로 되돌릴 때 (행 단위 재적용)
MERGE INTO app.orders t
USING (SELECT :order_id AS order_id, :amount AS amount, :updated_at AS updated_at FROM dual) s
ON    (t.order_id = s.order_id)
WHEN MATCHED THEN UPDATE SET t.amount = s.amount, t.updated_at = s.updated_at
WHEN NOT MATCHED THEN INSERT (order_id, amount, updated_at) VALUES (s.order_id, s.amount, s.updated_at);
```

### 7-3. 롤백을 안 하는 선택지도 준비한다

5분이 지나고 에러율이 1% 아래로 떨어졌으면 **롤백하지 않는다.** 대신 이렇게 처리한다.

- 성능 문제면: 대상에서 `ANALYZE`, 누락 인덱스 생성(`CREATE INDEX CONCURRENTLY`), 파라미터 조정. 컷오버 직후 느린 건 대부분 **통계와 인덱스** 문제다.
- 데이터 문제면: 해당 테이블만 DMS `ReloadTables`(`data-reload` 또는 `validate-only`)로 다시 적재한다. **태스크를 멈추지 않고 최대 10개 테이블까지** 재적재할 수 있다.
- Oracle은 **최소 2주는 읽기 전용으로 유지**한다. 그 사이 문제가 나오면 위 7-2 절차가 그대로 다시 쓰인다. 2주 뒤에 계정 잠금·백업·아카이브 순으로 정리한다.

---

## 8. 자주 하는 실수 7가지

1. **SCT 결과를 검토 없이 그대로 적용.** 자동 변환된 패키지가 컴파일은 되는데 로직이 다른 경우가 흔하다. `Save as SQL` → 리뷰 → 적용.
2. **보조 로깅을 기본값에 맡김.** `dba_log_groups` 확인 없이 태스크를 시작하면 update/delete가 조용히 유실된다.
3. **PK 없는 테이블을 그냥 포함.** 검증 불가(`No primary key`) + CDC 지연 + 배치 apply에서 update/delete가 한 건씩. 이관 전에 PK를 붙이거나 태스크를 분리.
4. **Limited LOB 모드 기본값(32KB) 그대로.** 잘린 값은 경고만 남고 태스크는 성공으로 끝난다.
5. **`count(*)`만 맞춰 보고 "정합 확인"이라고 보고.** 건수가 같아도 값이 바뀐 경우(`''`→NULL, float 반올림, 0.01원 차이)는 못 잡는다.
6. **컷오버 창에 DDL·배치·통계 수집을 같이 돌림.** 창이 길어지고, 롤백 판정이 흐려진다.
7. **컷오버 후 Oracle을 바로 내림.** 5분 롤백이 불가능해진다. 2주 유지가 롤백 비용을 가장 싸게 만든다.

---

## 9. 정리

- 무중단 이관의 본질은 **"옮기는 기술"이 아니라 "같다는 것을 증명하는 기술"** 이다. DMS는 80%를 해 주고, 나머지 20%가 컷오버를 죽인다.
- 그 20%는 대부분 **이관 전에 목록으로 만들 수 있는 것**이다: PK 없는 테이블, LOB 길이, 시퀀스, `''`, 63바이트 이름, `NUMBER` 정밀도, NLS 의존 코드.
- 검증은 **1단 건수·합계(29ms) → 2단 버킷 해시(464ms) → 3단 행 단위 diff** 로 나눈다. 전체 해시 한 방은 큰 테이블에서 메모리로 터진다.
- 교차 엔진 대조는 **정규화 문자열 + MD5 60비트**로 통일한다. 해시 함수가 다르면 비교 자체가 성립하지 않는다.
- 롤백은 기술이 아니라 **상태 유지**다. Oracle을 2주 살려 두면 5분 롤백은 그냥 커넥션 문자열 되돌리기가 된다.

### 다음 노트 예고

- 연구노트 10: **Oracle → Aurora MySQL 실전 차이**(`lower_case_table_names`, `sql_mode`, AUTO_INCREMENT 락 모드, `utf8mb4` 정렬)
- 연구노트 11: **이관 후 첫 2주 성능 튜닝** — 통계·인덱스·파라미터, 그리고 이관 전후 실행계획 비교표

---

*이 글의 점검 쿼리와 런북은 실무 치트시트 시리즈(Vol.2 Oracle 심화, Vol.3 MySQL·PostgreSQL 심화)에 케이스로 묶어 두었습니다.*
