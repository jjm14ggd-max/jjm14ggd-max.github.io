---
title: "AI에게 DB 진단은 맡기되 쓰기 권한은 주지 않는다 — db-doctor MCP 서버 4개 툴과 PostgreSQL 16.2 실측"
date: 2026-12-11
series: "프로젝트 · MCP 서버"
tags: [MCP, AI 에이전트, PostgreSQL, 오픈소스, 진단·모니터링, RCA]
summary: "채용공고가 요구하는 건 'AI가 안전하게 호출하는 DB 툴'이었다. db-doctor에 MCP stdio 서버를 붙여 diagnose_health·explain_slow_query·analyze_lock_tree·generate_rca_draft 4개 툴을 만들고, SQL 가드레일(54개 금지 키워드·61개 금지 함수)을 연결 전에 적용했다. PostgreSQL 16.2에서 3단 락 체인·2만 행 풀스캔·RCA 초안을 실제로 뽑았고, 233개 단위 테스트와 33개 통합 테스트로 검증했다. 그 과정에서 드러난 다섯 가지 함정도 함께."
---

> **프로젝트 · MCP 서버 · db-doctor 0.2.0 · PostgreSQL 16.2**
> 환경: Python 3.9+ (실행 3.12), PostgreSQL 16.2, MCP 프로토콜 `2025-06-18` / `2025-03-26` / `2024-11-05`
> 규모: MCP 패키지 **2,725줄** + 가드·마스킹·프로파일 665줄 + 테스트 1,245줄, 툴 4개 · 금지 키워드 54개 · 금지 함수 61개
> 검증: 단위 **233 통과** · 실제 PostgreSQL 16.2에서 **266 통과 / 1 skip**(CLI 12 + MCP stdio 20 + 공식 SDK 1)
> 결론부터: AI에게 DB를 맡길 때 필요한 건 더 똑똑한 프롬프트가 아니라 **연결 전에 문장을 거부하는 코드**와 **읽기 전용 세션**이었다.

---

## 1. 채용공고가 요구한 것

2026년 하반기 DBA·DB 엔지니어 공고를 훑으면 반복해서 나오는 문장이 있다. "AI 에이전트가 안전하게 호출할 수 있는 사내 데이터 툴 개발", "MCP 서버 구축 경험 우대". 우아한형제들·토스증권·넥스트증권 모두 비슷한 표현을 쓴다. 요구는 두 가지로 정리된다.

1. **에이전트가 쓸 수 있는 진단 인터페이스** — 사람이 명령어를 외우지 않아도 되는 툴
2. **그 툴이 운영 DB를 망치지 않는다는 증명** — 권한·가드레일·감사 가능성

이미 만들어 둔 `db-doctor`(읽기 전용 헬스체크 CLI)가 1번의 절반을 갖고 있었다. 검사 6종, SQL 12문장, 읽기 전용 세션, `statement_timeout`. 없는 것은 "에이전트가 부를 수 있는 입구"였다.

MCP(Model Context Protocol)를 고른 이유는 단순하다. Claude Desktop·Claude Code·Cursor가 같은 stdio 프로토콜을 말하고, 서버 쪽 구현은 **한 줄에 JSON 하나**짜리 JSON-RPC 2.0이 전부다. SDK를 안 써도 되고, 쓰지 않으면 런타임 의존성이 0으로 유지된다. 이 프로젝트의 정체성이 "의존성을 최소로 두는 진단 도구"인데, AI 기능을 붙이면서 의존성을 늘리면 앞뒤가 안 맞는다.

---

## 2. 툴 4개 — 검사를 새로 쓰지 않았다

| 툴 | 에이전트가 얻는 것 | DB에 쓰나 |
|---|---|---|
| `diagnose_health` | 검사 6종, 점수·등급, 구조화 JSON + Markdown | 아니오 |
| `explain_slow_query` | `EXPLAIN`(ANALYZE 금지) 계획 + 진단 포인트 + 기존 인덱스 | 아니오 |
| `analyze_lock_tree` | 최상위 블로커, 루트 우선 체인, 대기 시간, idle in transaction | 아니오 |
| `generate_rca_draft` | 실측 근거 + 가설·확인 SQL·완화 체크리스트·공백 목록 | 아니오 |

중요한 결정은 **CLI의 `engine`과 `checks`를 그대로 재사용**한 것이다. MCP용 진단 로직을 따로 쓰면 터미널 리포트와 채팅창 리포트가 조금씩 달라지고, 그 차이는 장애 때 "어느 쪽이 맞냐"는 논쟁이 된다. `diagnose_health`는 CLI와 같은 `runner.run()`을 호출하고 같은 점수 계산(치명 −20, 경고 −8, 알림 −2)을 쓴다. 이벤트 응답의 `exit_code`도 CLI의 0/1/2 그대로다.

`explain_slow_query`만 에이전트가 SQL을 준다. 나머지 셋은 서버가 쓴 SQL만 실행한다. 위험면적을 한 툴로 줄인 설계다.

---

## 3. 안전장치는 세 겹 — 그리고 첫 겹이 가장 중요하다

### 3.1 연결 전에 문장을 거부한다

`explain_slow_query`에 들어온 SQL은 **DB에 접속하기 전에** `guard.py`가 검사한다. 접속한 뒤에 검사하면, 거부할 문장 때문에 이미 커넥션이 열리고 `SET`이 실행된 상태가 된다. 순서가 곧 안전이다.

| 규칙 | 거부되는 예 | 왜 |
|---|---|---|
| 한 문장만 | `SELECT 1; DROP TABLE t` | 문장 쌓기가 읽기 전용 툴을 쓰기 툴로 바꾸는 경로다 |
| `SELECT`/`WITH`/`VALUES`/`TABLE`만 | `DELETE`, `TRUNCATE`, `EXPLAIN ...` | `EXPLAIN`은 서버가 직접 감싼다 |
| 쓰기·DDL·권한 키워드 금지 (54개) | `WITH x AS (DELETE ... RETURNING *) SELECT * FROM x` | 데이터 수정 CTE도 쓰기다 |
| 트랜잭션·세션 제어 금지 | `BEGIN`, `SET statement_timeout = 0` | 세션 설정은 서버 소유다 |
| `SELECT ... INTO` 금지 | `SELECT * INTO copy FROM t` | 테이블을 만든다 |
| 락 절 금지 | `... FOR UPDATE`, `FOR SHARE` | 읽기를 락 홀더로 바꾼다 |
| 부작용 함수 금지 (61개) | `pg_sleep`, `pg_terminate_backend`, `nextval`, `lo_import`, `dblink`, `pg_read_file`, advisory lock, `set_config` | 잠들거나, 세션을 죽이거나, 파일을 읽는다 |
| 길이·인코딩 | 20,000자 초과, NUL 바이트 | 파서와 로그를 지킨다 |

구현에서 신경 쓴 지점은 **토큰 단위 판정**이다. 정규식으로 `delete`를 찾으면 다음 둘 다 막힌다.

```sql
-- 막으면 안 되는 문장
SELECT * FROM orders WHERE note = 'delete from orders';
SELECT * FROM pg_stat_activity WHERE query LIKE '%pg_sleep%';
```

그래서 문자열 리터럴(`'...'`, `E'...'`, `$$...$$`, `$tag$...$tag$`), 인용 식별자(`"..."`), 주석(`--`, 중첩 `/* /* */ */`)을 스캔해서 **바깥 키워드만** 본다. `select ';'`는 한 문장이고, `select 1 /* ; drop table t */`도 한 문장이다. 대신 `WITH gone AS (DELETE FROM t RETURNING *) SELECT * FROM gone`은 `delete` 토큰이 그대로 보이므로 막힌다.

### 3.2 세션은 읽기 전용이고 시간이 제한된다

가드를 통과한 문장도 세션에서 다시 제한된다.

```sql
SET statement_timeout = 15000;              -- --statement-timeout (기본 15초)
SET default_transaction_read_only = on;     -- PostgreSQL
SET idle_in_transaction_session_timeout = '60s';
SET lock_timeout = '10s';
SET application_name = 'db-doctor';
```

MySQL은 `SET SESSION TRANSACTION READ ONLY` + `MAX_EXECUTION_TIME`. 파서가 못 본 함수(예: `query_to_xml('DELETE ...')`)가 있어도 서버가 거부한다. `diagnose_health` 응답의 `read_only: true`는 주장이 아니라 `current_setting('transaction_read_only')`를 읽은 값이다.

### 3.3 결과는 나가기 전에 가린다

툴 결과는 모델의 컨텍스트로 복사되고, 대개 채팅 로그에 남는다. 그래서 내보내기 전에 이메일·휴대폰·주민등록번호·카드번호(룬 검사 통과분만)와 `password`·`token`·`api_key`처럼 이름이 비밀인 컬럼 값을 `***`로 바꾼다. 문자열은 4,000자에서 자른다. 접속 문자열은 언제나 `postgresql://user:********@host/db`다.

주문번호 16자리가 카드번호로 오인되지 않도록 룬 체크를 넣은 것, 그리고 `nickname` 같은 컬럼은 가리지 않는다는 한계를 문서에 적은 것 모두 의도다. 마스킹은 "유출 방어"이지 컴플라이언스 경계가 아니다.

### 3.4 그 밖의 폭발 반경 제한

- `--pin-target`: 툴 호출이 다른 DSN을 지정하지 못하게 한다. 티켓·메일·PR 본문을 읽는 클라이언트에 붙일 때 프롬프트 인젝션이 노리는 바로 그 문이다.
- `--profiles`: 비밀번호를 클라이언트 설정 파일에 두지 않는다. 파일 권한이 느슨하면 stderr에 경고를 남긴다.
- stdout 보호: `fd 1`을 프로토콜용으로 복제하고 `fd 1` 자체는 stderr로 돌린다. 라이브러리 어딘가의 `print()` 한 줄이 JSON-RPC 스트림을 깨서 클라이언트가 끊기는 사고를 막는다.
- `resources`·`prompts`·`sampling` 없음: 서버가 모델에게 무언가를 시킬 수 없다.

---

## 4. 프로토콜을 직접 구현한 이유

MCP Python SDK를 쓰면 30줄이면 끝난다. 그런데 이 서버는 설치 직후 바로 떠야 하고(`pip install db-doctor`만으로), "표준을 말한다"는 주장은 남의 클라이언트가 검증해 줘야 한다. 그래서 이렇게 했다.

- stdio 전송을 직접 구현: 줄 단위 JSON-RPC 2.0, `Content-Length` 없음, 프로토콜 버전 3개 협상
- 바이트 단위 테스트: `serve()`에 `StringIO`를 물려 응답이 정확히 한 줄인지, 빈 줄을 건너뛰는지, 깨진 JSON 뒤에도 살아 있는지 확인
- **공식 `mcp` SDK 클라이언트로 교차 검증**: `stdio_client` + `ClientSession`으로 `initialize` → `tools/list` → `tools/call`을 실제로 돌린다. 이 테스트가 통과해야 "MCP를 말한다"고 쓴다.

`tools/call`에서 툴이 실패하면 프로토콜 에러가 아니라 `isError: true` 결과로 돌려준다. 에이전트는 에러 문장과 `hint`를 읽고 스스로 고칠 수 있고, 서버는 살아 있다. 반면 알 수 없는 툴·인자는 `-32602`다. 이 구분이 없으면 모델은 400 에러와 툴 실패를 구별하지 못한다.

---

## 5. 실측 1 — 3단 락 체인, 루트는 idle in transaction

`examples/mcp/lock-tree.md`는 실제 PostgreSQL 16.2에서 뽑은 출력이다. 한 세션이 행을 잠근 뒤 커밋하지 않고 놀고(idle in transaction), 그 뒤로 두 세션이 줄을 섰다.

```
**root pid 86 → pid 90** (depth 2, waited 1.5s on mcp_demo.orders ExclusiveLock)

also waiting behind the same root: pid 88

● pid 86 [root] - (postgres, idle in transaction, txn 2s)
   `UPDATE mcp_demo.orders SET status = 'held' WHERE id = 1`
  └─ pid 88 [relay] - (postgres, active, txn 2s, wait 2.0s)
     `UPDATE mcp_demo.orders SET status = 'w1' WHERE id = 1`
    └─ pid 90 [blocked] - (postgres, active, wait 1.5s)
       `UPDATE mcp_demo.orders SET status = 'w2' WHERE id = 1`
```

읽는 사람이 바로 답을 얻도록 만든 부분은 세 가지다.

1. **루트를 하나로 지목한다.** 차단 세션이 여럿이어도 실제로 손댈 세션은 하나다.
2. **relay를 표시한다.** 중간 세션(88)은 피해자이자 가해자다. 취소 대상은 88이 아니라 86이다.
3. **`actions`에 사람이 칠 문장을 넣는다.** `pg_cancel_backend(86)`는 문장만 취소하고, `pg_terminate_backend(86)`는 세션을 끝내 트랜잭션을 롤백한다. 툴은 아무것도 죽이지 않는다.

같은 root 아래 여러 blocked가 있을 때 체인을 전부 그리면 표가 중복으로 채워진다. 그래서 root당 **가장 깊은 체인 하나**만 그리고, 나머지는 `also waiting behind the same root: pid 88`로 붙였다.

---

## 6. 실측 2 — "예상 행 1"의 함정

처음 만든 판정은 계획의 `Plan Rows`를 기준으로 풀스캔을 판단했다. 그런데 실제 출력은 이랬다.

```
1. **WARNING** `Seq Scan on orders` — full scan of orders: about 20,002 rows read, ~1 of them survive the filter
   - Consider an index leading with payload on orders, ...
```

`WHERE payload LIKE '%needle%'`의 예상 결과는 1행이다. 하지만 **테이블은 2만 행을 끝까지 읽는다.** `Plan Rows`는 필터를 통과한 뒤의 값이라, 그 숫자로 판정하면 "작은 테이블이니 괜찮다"는 INFO가 나온다. 정확히 반대다.

그래서 판정 기준을 `max(계획 예상 행, 테이블 통계 행)`으로 바꿨다. 테이블 통계는 `pg_class.reltuples`에서 읽고, 필터 컬럼은 계획의 `Filter` 문자열에서 뽑아 **이미 그 컬럼으로 시작하는 인덱스가 있는지** 확인한 뒤 제안한다. 중복 인덱스를 권하는 AI 제안은 흔한 실패 모드라, 이 확인은 툴에 넣어 두는 게 낫다.

출력에는 테이블의 현재 상태도 같이 붙는다.

| table | est. rows | size | seq scans | index scans |
| --- | ---: | ---: | ---: | ---: |
| orders | 20,002 | 9.1 MB | 5 | 0 |

`ANALYZE`는 거부한다. `EXPLAIN ANALYZE`는 문장을 **실행**하고, 장애 중인 프라이머리에서 그건 마지막에 원하는 일이다. 계획은 추정치라는 사실을 `notes`에 매번 적는다.

---

## 7. 실측 3 — RCA 초안은 "측정"과 "가설"을 분리한다

`generate_rca_draft`는 증상과 장애 구간을 받아, 지금 서버에서 잴 수 있는 것을 한 번에 모은다: 락 대기, 열린 트랜잭션, 캐시 적중률, temp 파일, 데드락, 커넥션 포화, 대기 이벤트, 체크포인트, 풀스캔 상위 테이블, 그리고 설치돼 있으면 `pg_stat_statements` 상위 문장.

그다음 가설을 세우고, **각 가설마다 근거 수치·반증·확인 SQL·완화·롤백**을 붙인다. 신뢰도 `high`는 실측이 직접 뒷받침할 때만 준다. 예를 들어 락 대기가 실재하면 `lock_contention`이 `high`로 1순위가 된다.

```
## 1. Summary (write this)

- What the user saw: 01:20부터 checkout API p99 8s (평소 200ms); orders 테이블 락 대기 급증; ...
- What the database shows (measured): 2 blocked session(s), longest wait 2.1s, cache hit 99.9%, 1 idle in transaction
- Most likely cause: Lock contention on a hot object
```

초안의 9번째 섹션이 이 툴의 성격을 가장 잘 보여준다. **"이 증거가 답할 수 없는 것"**이다.

- 장애 구간을 재생하지 않는다. 숫자는 호출 시점에 측정한 값이다.
- 애플리케이션 메트릭·에러 로그·배포 이력을 읽지 않았다.
- `pg_stat_statements`가 없으면 "어떤 쿼리"는 가설이지 사실이 아니다.
- `pg_stat_database` 카운터는 `stats_reset` 이후 누적이다.

LLM은 그럴듯한 타임라인을 써 버리는 경향이 있다. 그래서 측정과 서사를 코드에서 분리했다. 툴은 측정값과 가설만 내고, 서사는 사람이 쓴다.

---

## 8. 검증하다 드러난 다섯 가지

1. **`EXPLAIN (ANALYZE false, BUFFERS true)`는 PostgreSQL 16.2가 받아준다.** 문서만 읽으면 "BUFFERS는 ANALYZE와 함께만"이라고 이해하게 되는데, 실제로는 오류 없이 통과하고 버퍼 수치만 비어 있다. 그래서 옵션 조합이 거부되는 버전을 위해 폴백(옵션 제거 후 재시도)을 남기고, `notes` 문구를 "버퍼 카운터는 ANALYZE에서만 채워진다"로 고쳤다.
2. **`to_regclass('orders')`는 `search_path` 밖의 테이블에 NULL을 돌려준다.** 처음엔 테이블 통계가 비어서 인덱스 추천이 헛돌았다. `pg_class`+`pg_namespace` 조인으로 바꾸고, 같은 이름이 여러 스키마에 있을 때는 **문장에 적힌 스키마 → search_path에 보이는 테이블 → 큰 테이블** 순으로 고르게 했다.
3. **마스킹 문자열 상한 4,000자가 RCA 마크다운을 잘라 먹었다.** 구조화 결과에 Markdown을 같이 넣고 그 전체에 마스커를 적용했더니 6장 이후가 사라졌다. 통합 테스트가 "## 6. Mitigation checklist 없음"으로 잡았다. 지금은 텍스트와 구조화 데이터를 분리해 마스킹한다.
4. **락 체인 중복.** 같은 root에 blocked가 둘이면 체인이 두 번 그려져 "chains: 1"인데 표는 2개인 상태가 됐다. root당 최장 체인 + `also_blocked`로 정리했다.
5. **가드가 리터럴 속 단어를 막으면 안 된다.** `WHERE note = 'delete from orders'`는 정상 조회다. 처음 정규식 버전이 이걸 막았고, 테스트 케이스로 고정했다. 지금 `test_guard.py`에는 허용 17개·거부 35개 문장이 고정돼 있다.

---

## 9. 테스트 매트릭스

```
$ python -m pytest $(ls tests/test_*.py)
233 passed                      # 단위: CLI 122 + MCP/가드/마스킹 111

$ DB_DOCTOR_TEST_DSN=postgresql://... python -m pytest
266 passed, 1 skipped           # 실제 PostgreSQL 16.2: CLI 12 + MCP stdio 20 + 공식 SDK 1
```

MCP 통합 테스트는 `python -m db_doctor.mcp`를 **서브프로세스로 띄워** 클라이언트가 보내는 바이트를 직접 쓴다.

| 테스트 | 확인하는 것 |
|---|---|
| 핸드셰이크 | `serverInfo`·capability·instructions, stdout 모든 줄이 JSON 하나 |
| 버전 협상 | `2024-11-05` 그대로 응답, 모르는 버전은 최신으로 폴백 |
| 오류 처리 | 알 수 없는 메서드 `-32601`, 깨진 JSON `-32700`, 그 뒤에도 `ping` 응답 |
| `tools/list` | 툴 4개, 필수 인자, `readOnlyHint: true` |
| `diagnose_health` | `engine=postgres`, `server_version=16.2`, 점수, 6개 검사, `read_only: true` |
| `analyze_lock_tree` | 실제 3단 체인, 루트 식별, 대기 시간, 쿼리 속 이메일 `***` 마스킹 |
| `explain_slow_query` | 2만 행 풀스캔, 테이블 통계, 기존 인덱스, `analyzed: false` |
| 가드레일 | `DELETE`·다중 문장·`pg_sleep`·`FOR UPDATE`·`SELECT INTO`·`TRUNCATE`가 올바른 `rule`로 거부, **연결 자체가 열리지 않음** |
| 마스킹 | DSN 비밀번호가 어떤 프레임에도 없고 `********`만 존재 |
| 프로파일 | 파일에서 `dsn_or_profile: "it"` 해석, 없는 이름은 목록과 함께 실패 |
| 타깃 고정 | `--pin-target`이 호출자 지정 DSN을 거부 |
| 종료 | EOF에서 exit 0 |

SQLite 같은 대체물이 아니라 실제 PostgreSQL 16.2를 쓴 이유는, 이 툴들이 파는 것이 `pg_locks`·`pg_stat_activity`·`pg_class`의 실제 동작이기 때문이다. 락 체인과 idle in transaction은 목으로 재현되지 않는다.

---

## 10. 남은 한계 — MySQL 경로는 아직 실서버 검증 전

- **MySQL MCP 경로**: 툴들이 쓰는 MySQL 쿼리는 CLI에서 8.0.43으로 검증된 것을 그대로 쓰지만, `EXPLAIN FORMAT=JSON` 파싱과 락 트리 변환은 이번 릴리스에서 계획 픽스처로만 테스트했다. 실서버 검증 전이라고 README·docs·CHANGELOG에 명시했다.
- **ANALYZE 금지**: 실제 행 수, `Rows Removed by Filter`, 실제 버퍼 수치는 얻을 수 없다. 대신 "추정치"라고 매번 말한다.
- **장애 구간 재생 없음**: 과거 시점 메트릭은 메트릭 저장소의 일이지 DB 커넥션의 일이 아니다.
- **진행 중 호출 취소 미지원**: `notifications/cancelled`를 받아도 실행 중인 툴은 `statement_timeout`까지 간다.

한계를 코드가 아니라 문서에 먼저 적는 이유는, 이 툴을 쓰는 사람이 "무엇을 믿으면 안 되는지"를 알아야 하기 때문이다.

---

## 11. 정리

- AI에게 DB 진단을 맡기는 일은 **툴을 붙이는 일이 아니라 거부 규칙을 세우는 일**이었다. 가드레일이 연결 전에 돌지 않으면 나머지는 장식이다.
- 같은 엔진을 CLI와 MCP가 공유해야 리포트가 어긋나지 않는다. 점수 계산까지 같아야 신뢰가 생긴다.
- "MCP를 말한다"는 주장은 공식 SDK 클라이언트가 통과시켜야 성립한다. 직접 구현한 프로토콜에 자체 클라이언트 테스트만 있으면 자기 확인이다.
- RCA에서 가장 중요한 산출물은 가설이 아니라 **가설의 반증과 공백 목록**이었다.

저장소: `github.com/jjm14ggd-max/db-doctor` (v0.2.0)
문서: `docs/mcp.md` — 툴 레퍼런스, 클라이언트 설정, 가드레일 표, 위협 모델
실측 출력: `examples/mcp/` — 3단 락 체인, 풀스캔 계획, RCA 초안, JSON-RPC 프레임
