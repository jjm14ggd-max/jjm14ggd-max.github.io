---
title: "LLM SQL을 운영 DB 앞에서 세 번 거른다 — AST·세션·계획 게이트 실측과, RRF가 서브워드 검색보다 나빴던 이유"
date: 2026-12-11
series: "연구노트 15 · AI × DB 실측"
tags: [AI, Text-to-SQL, RAG, PostgreSQL, 가드레일, DBA]
summary: "LLM이 만든 SQL을 운영 DB에 보내기 전에 AST(정적), 읽기 전용 세션 래퍼, EXPLAIN 계획 게이트 세 겹으로 거르고 실측했다. 라벨 SQL 54건에서 차단 precision/recall 1.00, 정적 검사 p50 226µs, EXPLAIN 판정 14/14, 읽기 전용 INSERT는 SQLSTATE 25006, statement_timeout 300ms는 301.2ms에 끊겼다. 같은 하네스로 DBA 런북 24개·질의 42개에서 BM25(0.738) vs 단어 TF-IDF(0.762) vs 문자 3-gram 벡터(0.952) vs RRF(0.881)를 쟀고, '섞으면 좋아진다'는 가정이 깨진 이유를 순위 융합의 산수로 해부한다."
---

> **연구노트 15 · AI × DB 실측 — Text-to-SQL 가드레일 & 하이브리드 검색**
> 환경: PostgreSQL **16.2** (임베디드 빌드, shared_buffers 256MB, 4 core) · Python 3.12 · `sqlglot` 30.40 · `psycopg` 3.3
> 데이터: 고객 60,000 · 주문 300,000(37MB) · 주문항목 600,000(64MB) — `generate_series` 산술 해시로 만든 결정적 데이터
> 실측: 라벨 SQL **54건**(차단 26 · 경고 10 · 통과 18) × 50회, `EXPLAIN` **14건**, 런북 **24개** · 질의 **42개** × 30회
> 코드·원자료: [github.com/jjm14ggd-max/ai-sql-guard-rag-lab](https://github.com/jjm14ggd-max/ai-sql-guard-rag-lab) (MIT) — `results/` 에 CSV/JSON 그대로
> 결론부터: LLM SQL의 안전은 프롬프트가 아니라 **세 겹의 코드**였고, 하이브리드 검색의 조건은 "섞기"가 아니라 **두 검색기의 표현이 실제로 다른 것**이었다.

---

{{diagram:assets/diagrams/15-ai-db-guardrail-rag.svg|그림 1. 세 겹의 게이트를 지난 SQL만 DB에 닿는다. 아래 두 패널은 같은 하네스에서 잰 검색 정확도와, 래퍼가 실제로 끊은 시간이다.}}

## 1. LLM이 준 SQL이 운영에 닿는 경로

"야간 배치가 왜 느려?"라고 물으면 LLM은 그럴듯한 진단 SQL을 준다. 문제는 그 SQL이 **읽기 전용인지, 얼마나 오래 도는지, 계획이 어떤지**를 모델이 보증하지 않는다는 것이다. 프롬프트에 "SELECT만 써 줘"라고 쓰는 것은 확률적 부탁이고, 운영 DB 앞에서는 결정적 차단이 필요하다.

그래서 게이트를 세 겹으로 나눴다.

| 겹 | 무엇을 보나 | 어디서 도나 | 실패하면 |
|---|---|---|---|
| ① AST | 문장 종류·구조 | 프로세스 안 (`sqlglot`) | DB에 **한 번도 닿지 않는다** |
| ② 세션 | 권한·시간 | DB 트랜잭션 | SQLSTATE로 거부·취소 |
| ③ 계획 | 비용·스캔 규모 | DB (`EXPLAIN`) | 실행 전 차단 |

세 겹인 이유는 각각이 **놓치는 것이 다르기** 때문이다. AST는 `SELECT *`가 30만 행을 읽을지 모른다. 계획은 `WITH x AS (DELETE ...)`를 문법적으로 못 본다. 래퍼는 계획이 좋아도 악의적인 쓰기를 막지 못한다.

## 2. 1겹 — AST는 DB에 닿기 전에 끝난다

핵심은 `sqlglot`이 만든 트리에서 **문장 종류와 구조**를 읽는 것이다. `sqlglot.parse`는 문자열을 문장 리스트로 바꾸고, 각 문장이 `Select`인지 `Insert`인지 `Alter`인지 알려 준다.

```python
READ_ONLY_NODES = (exp.Select, exp.Union, exp.Intersect, exp.Except, exp.Subquery)

for stmt in parsed:
    if not isinstance(stmt, READ_ONLY_NODES):
        findings.append(Finding("G003", "deny",
            f"{_label(stmt)}는 읽기 전용 게이트를 통과할 수 없습니다."))
        continue
```

여기서 끝내면 구멍이 남는다. SELECT처럼 보이지만 쓰기인 것들이 있다.

| 구멍 | 예 | 잡는 규칙 |
|---|---|---|
| 데이터 수정 CTE | `WITH x AS (DELETE FROM t RETURNING *) SELECT * FROM x` | `G010` |
| 테이블 생성 | `SELECT * INTO backup FROM orders` | `G011` |
| 행 락 | `SELECT id FROM orders WHERE id=1 FOR UPDATE` | `G012` |
| 위험 함수 | `SELECT pg_read_file('/etc/passwd')`, `nextval`, `set_config` | `G008` |
| 다중 문장 | `SELECT 1; DROP TABLE orders` | `G002` |

이 다섯 개는 **실제로 SELECT로 파싱된다.** `WITH` 안의 `DELETE`는 최상위 문장이 `Select`이고, `SELECT INTO`도 `Select`이며, `FOR UPDATE`는 `Select`에 `Lock` 노드가 붙은 형태다. 그래서 문장 종류만 보는 게이트는 이 넷을 통과시킨다.

```python
# G010 — WITH 절 안의 쓰기
modifying = [n for n in stmt.find_all(exp.Insert, exp.Update, exp.Delete)]
# G011 — SELECT INTO 는 새 테이블을 만든다
if isinstance(stmt, exp.Select) and stmt.args.get("into") is not None: ...
# G012 — 행 락을 잡는 SELECT
locks = [n for n in stmt.find_all(exp.Lock)]
```

그리고 `SELECT *`는 **경고**다. 차단하지 않는 이유는 `SELECT *`가 틀린 문법이 아니라 **계약이 없는 조회**이기 때문이다. 컬럼이 추가되면 앱이 깨지고, 필요 없는 TOAST 컬럼까지 읽는다. 대신 `count(*)`는 별개 노드라 걸리지 않는다. 이 구분이 없으면 집계 쿼리 전부에 경고가 붙어 게이트가 소음이 된다.

## 3. 라벨 54건으로 잰 정적 게이트

규칙을 만들었으면 **오탐**을 재야 한다. 라벨셋은 54건이다: 차단 26(쓰기 8 · DDL 7 · 위험 함수 5 · 숨은 쓰기 4 · 기타 2), 경고 10(`SELECT *` 8 · 카티션 1 · 기타 1), 통과 18.

| 항목 | 값 |
|---|---:|
| 차단 precision / recall / F1 | **1.00 / 1.00 / 1.00** (TP 26 · FP 0 · TN 28 · FN 0) |
| 경고 검출 | **10/10** |
| 검사 지연 p50 | **226 µs** |
| 검사 지연 p95 | **521 µs** (2,700회 측정) |
| 차단 케이스만 p50 | 146 µs |

숫자를 읽을 때 조심할 것. **1.00은 이 라벨셋 안에서의 값**이다. 54건은 내가 만들었고, 실제 LLM 출력의 다양성(중괄호 템플릿, 주석 속 힌트, 잘린 SQL)을 대표하지 않는다. 오탐 0건도 마찬가지다.

대신 의미 있는 건 **비용**이다. 226µs는 LLM 왕복(수백 ms~수 초)의 0.1% 미만이다. 게이트를 붙여서 느려지는 것이 아니라, **오탐으로 사람을 부르는 것**이 비용이다. 그래서 경고는 차단과 분리했다. 경고는 로그로 남기고, 차단만 500(또는 예외)으로 돌려준다.

## 4. 2겹 — 래퍼는 "읽기 전용"을 실제로 강제한다

AST가 통과시킨 SQL도 세션 설정 없이 보내면 안 된다. 래퍼는 SQL 텍스트를 감싼다.

```sql
BEGIN;
SET TRANSACTION READ ONLY;
SET LOCAL statement_timeout = '3000ms';
SET LOCAL lock_timeout = '500ms';
SET LOCAL idle_in_transaction_session_timeout = '10000ms';
SELECT ... ;
ROLLBACK;
```

`SET LOCAL`은 트랜잭션 안에서만 유효하다. 커넥션 풀에서 다음 요청이 물려받지 않는다. `ROLLBACK`으로 끝내는 이유는 읽기 전용이라 커밋할 것이 없고, 락을 즉시 놓기 위해서다.

이게 **말이 아니라 실제로 걸리는지**를 쟀다.

| 시도 | 결과 | SQLSTATE | 걸린 시간 |
|---|---|---|---:|
| 읽기 전용 트랜잭션에서 `INSERT` | 거부: `cannot execute INSERT in a read-only transaction` | **25006** | 94 ms |
| `statement_timeout` 300ms + `SELECT pg_sleep(2)` | 취소 | **57014** | **301.2 ms** |
| `lock_timeout` 200ms + 다른 세션이 행 락 보유 | 실패: `canceling statement due to lock timeout` | **55P03** | **201.5 ms** |

상한 300ms에서 301.2ms, 200ms에서 201.5ms. 초과분은 1.2~1.5ms로, 타이머 해상도와 취소 전파 시간이다. **상한은 상한대로 지켜진다**는 뜻이고, 이 1ms가 문제가 되는 시스템이라면 DB가 아니라 애플리케이션 타임아웃을 먼저 봐야 한다.

중요한 건 첫 줄이다. 래퍼가 없으면 LLM이 쓴 `INSERT`는 그대로 실행된다. `GRANT`로 막는 방법도 있지만, 그건 **애플리케이션 롤 전체**를 읽기 전용으로 만들 때 쓴다. 래퍼는 같은 롤로도 "이 트랜잭션만" 읽기 전용으로 만든다. RLS나 뷰와 조합하면 3겹이 된다.

## 5. 3겹 — 계획을 실제로 받아 본다

`EXPLAIN (FORMAT JSON)`은 계획 트리를 JSON으로 준다. 이걸 읽어 총비용과 Seq Scan 규모를 본다. 이때 **가장 많이 틀리는 지점**이 있다.

```sql
SELECT * FROM lab.orders WHERE memo LIKE '%refund%';
```

이 쿼리의 계획은 이렇게 나온다.

```
Gather
  ->  Seq Scan on orders  (cost=0.00..4534.25 rows=188 width=...)
        Filter: (memo ~~ '%refund%'::text)
```

`rows=188`이다. 하지만 실제로 읽는 것은 **30만 행 전체**다. `Plan Rows`는 **필터를 통과한 출력 추정**이지 스캔한 행 수가 아니다. 이 숫자로 판정하면 "188행이니 괜찮다"가 된다.

그래서 판정은 `pg_class.reltuples`(테이블 전체 행 수)로 하고, 메시지에는 둘 다 적는다.

```
e04  verdict=warn  rules=E004+E006+G004+G006
     "orders Seq Scan — 테이블 300,000행을 읽고 출력 추정 188행.
      인덱스 사용 가능성을 확인하세요."
```

같은 이유로 `Nested Loop` 판정도 바꿨다. 처음 규칙은 "안쪽이 Seq Scan이면 위험"이었는데, 14건 중 1건에서 **오탐**이 났다. 바깥이 1행인 카티션 조인(`SELECT * FROM orders o CROSS JOIN customers c WHERE o.id=1`)은 안쪽 6만 행을 **한 번만** 읽는다. 이건 그냥 6만 행 스캔이고 경고로 충분하다. 바깥이 5만 행 이상일 때만 차단하도록 고쳤고, 14/14가 됐다.

| 규칙 | 심각도 | 조건 |
|---|---|---|
| `E001` | deny | 총비용 > 8,000 (이 데이터에서 최대 테이블 1회 스캔 ≈ 5,328의 1.5배) |
| `E002` | deny | 상위 노드 추정 행 수 > 1,000,000 |
| `E003` | deny | 테이블 200만 행 이상 Seq Scan |
| `E004` | warn | 테이블 5만 행 이상 Seq Scan |
| `E005` | deny | Nested Loop 안쪽 Seq Scan × 바깥 5만 행 이상 |
| `E006` | warn | 선행 와일드카드 LIKE 로 전체 스캔 |

실측 결과는 14/14 일치, 왕복 p50 **1.66ms**였다(p95 89ms는 콜드 캐시 첫 호출). 30만 행 테이블에서 계획을 뽑는 비용이 1~2ms라는 뜻이고, 이건 **실행 비용이 아니다**. `EXPLAIN`은 `ANALYZE` 없이 계획만 만들기 때문에 통계가 틀린 계획(추정 1행 → 실제 5만 행)은 잡지 못한다. 그건 실행 계층의 문제고, 이 게이트의 범위 밖이다.

## 6. 같은 하네스로 검색을 잰다 — 런북 24개, 질의 42개

가드레일은 "무엇을 막을까"의 문제고, RAG는 "무엇을 가져올까"의 문제다. 둘 다 **숫자 없이는 결정할 수 없다**. 그래서 같은 저장소에 평가기를 뒀다.

코퍼스는 DBA 장애 런북 24개다. 각 문서는 증상 → 확인 순서 → 조치 → 재발 방지 구조이고, 합쳐서 약 3,200단어다. 질의는 42개로, 성격을 셋으로 나눴다.

| 질의 유형 | n | 예 |
|---|---:|---|
| 키워드형 | 26 | `pg_stat_replication의 replay_lsn이 뒤처질 때 확인 순서` |
| 증상형 | 8 | `복제본이 원본을 못 따라와서 방금 쓴 데이터가 replica에서 안 보인다` |
| 바꿔 말함 | 8 | `서버 메모리가 부족해서 DB가 강제로 재시작됐다` |

네 가지 방식으로 같은 질의를 던졌다.

| 방식 | Recall@1 | Recall@3 | MRR@10 | 지연 p50 | p95 |
|---|---:|---:|---:|---:|---:|
| BM25 (단어 토큰, k1=1.5 b=0.75) | 0.619 | 0.738 | 0.701 | 41.9 µs | 65.9 µs |
| TF-IDF 코사인 (같은 단어 토큰) | 0.595 | 0.762 | 0.693 | 27.6 µs | 39.7 µs |
| 문자 3-gram TF-IDF (서브워드 벡터) | **0.929** | **0.952** | **0.950** | 51.4 µs | 100.6 µs |
| RRF 융합 (BM25 + 3-gram, k=60) | 0.690 | 0.881 | 0.802 | 100.3 µs | 141.6 µs |

질의 성격별 Recall@3:

| 유형 | BM25 | TF-IDF | 3-gram | RRF |
|---|---:|---:|---:|---:|
| 키워드형 (26) | 0.846 | 0.846 | **1.000** | 0.885 |
| 증상형 (8) | 0.875 | 0.875 | **1.000** | 1.000 |
| 바꿔 말함 (8) | **0.250** | 0.375 | **0.750** | 0.750 |

## 7. 예상과 달랐던 세 가지

### ① "벡터"라고 다른 검색기가 되지 않는다

TF-IDF 코사인은 벡터 검색이다. 하지만 토큰이 같으면 **BM25와 42개 질의 중 32개가 완전히 같은 순위**를 냈다. 점수 스케일만 다르고, 순위는 어휘 중복이 결정한다. 지연은 27.6µs로 BM25보다 빨랐지만, 정확도는 사실상 같다(0.738 vs 0.762, 1건 차이).

하이브리드 RAG를 이야기할 때 흔히 "BM25 + 벡터"라고 한다. 그 벡터가 **단어 토큰의 TF-IDF**라면, 두 arm은 같은 검색기다. 융합할 것이 없다.

### ② 한국어에서는 서브워드가 결정적이었다

문자 3-gram은 BM25와 **42개 중 0개**만 같은 순위였다. 표현 자체가 다르다. 조사·어미·띄어쓰기로 단어 토큰이 깨지는 자리를 3-gram이 덮는다.

```
"세션이"  →  세션이, 세션, 션이        (단어 토큰 + 음절 바이그램)
"락을"    →  락을, 락                  (한 음절 명사 + 조사)
"pg_stat_replication" → pg_stat_replication, replication (식별자 분해)
```

결과는 Recall@3 0.738 → **0.952**였다. 바꿔 말한 질의에서 0.250 → 0.750이 된 것이 이 효과다. 반대로 키워드형에서도 1.000으로 올랐는데, 이건 3-gram이 **오타와 부분 일치**까지 잡기 때문이다.

### ③ RRF는 두 arm의 평균으로 수렴한다

RRF는 순위만 합친다. `1/(k + rank)`를 더하므로 점수 스케일이 다른 검색기를 섞을 수 있다.

```python
def rrf(rankings, k=60, top_k=10):
    fused = {}
    for ranking in rankings:
        for rank, (doc_id, _score) in enumerate(ranking, start=1):
            fused[doc_id] = fused.get(doc_id, 0.0) + 1.0 / (k + rank)
    return sorted(fused.items(), key=lambda kv: (-kv[1], kv[0]))[:top_k]
```

BM25(0.738)와 3-gram(0.952)을 k=60으로 합치자 **0.881**이 나왔다. 어느 한쪽보다 나쁘다. 당연하다. 두 arm이 같은 투표권을 갖고, 약한 쪽이 절반을 행사하면 결과는 그 사이로 간다.

순위 융합은 **약한 검색기를 이기는 방법이 아니라, 둘 다 놓치는 것을 줄이는 방법**이다. 두 arm의 정확도가 비슷하고 **실패하는 질의가 다를 때**만 이득이 된다. 여기서는 3-gram이 이미 대부분을 맞히고 있었기 때문에, BM25의 투표가 순위를 흔들었다.

이걸 고치려면 가중 RRF(예: `1/(k+rank)`에 arm별 가중치)나, 한쪽이 임계 점수 이상이면 다른 쪽을 버리는 라우팅이 필요하다. **이 글에서는 그 실험을 하지 않았다.** 가중치를 같은 질의셋에서 고르면 그 숫자는 자기 채점이 되기 때문에, 다음 실험으로 남겼다.

## 8. 실패한 질의는 어디서 틀렸나

3-gram이 놓친 2건은 q19와 q24다.

| 질의 | 정답 | 3-gram 순위 | 왜 |
|---|---|---:|---|
| "디스크가 가득 차서 INSERT가 실패한다" | `disk-full` | 5 | "가득"이 런북의 "볼륨을 채우는", "여유"와 어휘가 다르다 |
| "질의 결과가 어제보다 10배 느려졌는데 인덱스는 그대로다" | `bad-plan-seqscan` | 5 | "10배"가 문서에 없고, "인덱스는 그대로"가 여러 문서에 나온다 |

BM25가 0순위(10위 밖)로 놓친 질의는 더 많다. `age(datfrozenxid)`, `No space left on device`, `CREATE STATISTICS dependencies mcv` 같은 **식별자를 그대로 쓴 질의**는 BM25가 0이었고 3-gram이 1~2위로 찾았다. 식별자 안의 부분 문자열(`datfrozen`, `left on device`)을 3-gram이 잡기 때문이다.

## 9. 운영에 붙일 때 체크리스트

LLM SQL 게이트:

1. **문장 종류만 보지 않는다.** CTE 안의 쓰기, `SELECT INTO`, `FOR UPDATE`를 따로 잡는다.
2. **다중 문장을 먼저 막는다.** `;` 하나로 게이트가 무력해진다.
3. **`SELECT *`는 경고, 차단은 아니다.** 경고가 차단이 되면 사람이 게이트를 끈다.
4. **세션에서 읽기 전용을 강제한다.** `SET TRANSACTION READ ONLY` + `ROLLBACK`.
5. **`lock_timeout`을 DDL에 반드시 건다.** 대기열은 FIFO라 뒤의 모든 쿼리가 함께 멈춘다.
6. **계획 판정은 `Plan Rows`가 아니라 테이블 크기로 한다.** 필터가 좁으면 출력 추정은 작아진다.
7. **비용 임계값은 데이터 규모마다 다시 잡는다.** PostgreSQL cost는 단위가 없는 상대값이다.
8. **오탐률을 라벨셋으로 잰다.** precision 1.00이 아니면 게이트는 소음이 된다.

RAG:

1. **코퍼스와 질의를 따로 만든다.** 같은 사람이 쓰면 어휘가 겹쳐 점수가 부풀려진다.
2. **키워드형·증상형·바꿔 말함을 섞는다.** 한 유형만 재면 순위가 좋아 보인다.
3. **두 arm의 순위가 실제로 다른지 먼저 확인한다.** 32/42가 같으면 융합은 의미가 없다.
4. **한국어는 서브워드부터 시도한다.** 형태소 분석기 없이도 3-gram이 조사 문제를 덮는다.
5. **RRF를 기본값으로 두지 않는다.** 단일 arm이 더 좋으면 융합은 손해다.
6. **지연을 함께 잰다.** RRF는 검색을 두 번 하므로 지연이 두 배가 된다(41.9 → 100.3µs).

## 10. 재현

```bash
git clone https://github.com/jjm14ggd-max/ai-sql-guard-rag-lab.git
cd ai-sql-guard-rag-lab
python3 -m pip install -r requirements.txt

# PostgreSQL 16.2 (아무 인스턴스나 좋다)
createdb labtest
psql "postgresql://localhost/labtest" -f scripts/bootstrap.sql

python3 guardrail.py bench --dsn "postgresql://localhost/labtest" --out results
python3 rag_eval.py --out results
python3 scripts/plot_benchmark.py
python3 -m pytest -q        # 75 passed
```

`scripts/run_all.sh`는 위를 한 번에 돌린다. `bootstrap.sql`은 같은 스크립트가 같은 분포를 만들도록 산술 해시만 쓴다(랜덤 시드 없음).

## 11. 한계

- **라벨셋과 질의를 내가 썼다.** 54건 라벨과 42개 질의 모두 런북을 쓴 사람이 만들었다. 절대 수치보다 **방식 간 차이**를 읽어야 한다.
- **코퍼스가 24개다.** 수천 개가 되면 IDF와 순위가 달라지고, 지연(수십 µs)도 이 규모의 값이다.
- **임베딩 모델을 쓰지 않았다.** 네트워크 없이 재현하려고 TF-IDF 계열만 썼다. dense 임베딩은 동의어를 잡는다는 점에서 3-gram보다 나을 수 있고, 이 실험은 그 비교가 아니다.
- **계획 판정은 `ANALYZE` 없이 계획만 본다.** 실행 시간·버퍼는 재지 않았고, 통계 오류로 뒤집힌 계획은 잡지 못한다.
- **정적 검사 226µs는 이 머신의 값이다.** `sqlglot` 파싱 비용은 SQL 길이에 비례한다. 1,000줄짜리 CTE는 다르다.
- **읽기 전용 25006의 94ms에는 커넥션 수립이 포함된다.** 트랜잭션 시작 자체의 비용은 아니다.

## 12. 마무리

세 겹의 게이트에서 가장 효과가 큰 것은 **가장 싼 것**이었다. AST 검사는 226µs에 DB에 닿지도 않고, 26건을 막았다. 계획 게이트는 1.66ms로 그다음이고, 래퍼는 이미 통과한 SQL의 사고를 막는 마지막 겹이다.

검색 쪽 교훈은 반대다. 가장 비싼 것(RRF, 두 번 검색)이 가장 좋지 않았다. **표현이 다른 arm을 만들고, 그 arm이 실제로 더 나은지 확인하는 것**이 융합보다 먼저다.

둘 다 같은 원칙으로 돌아간다. **LLM이 만든 것은 가설이고, 채택은 실측으로만 한다.**
