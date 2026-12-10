---
title: "RAG는 벡터DB가 아니라 운영 문제였다 — pgvector 하이브리드 검색과 Text-to-SQL 가드레일"
date: 2026-12-11
series: "연구노트 02 · PostgreSQL"
tags: [PostgreSQL, pgvector, RAG, Text-to-SQL, 인덱스]
summary: "검색 품질을 정한 건 임베딩 모델이 아니라 청킹·필터 결합·적재 동기화였고, Text-to-SQL 안전성은 프롬프트가 아니라 권한과 세션 설정이었다. 12만 문서·100만 청크 규모에서 확인한 기록."
source: 2026-12-11_pgvector-rag-게시본.md
---

> **연구노트 02 · PostgreSQL 16 + pgvector 1.0 · RAG / Text-to-SQL**
> 환경: PostgreSQL 16, pgvector 1.0, 테스트 스키마 `sem` / 문서 12만 건 → 청크 100만 건 규모
> 읽은 것: pgvector README(HNSW·IVFFlat 파라미터), PostgreSQL 문서(FTS, GIN, RLS, `pg_stat_statements`), Postgres.ai·Crunchy Data의 벡터 인덱스 글
> 결론부터: 검색 품질을 정하는 건 임베딩 모델이 아니라 **청킹·필터 결합·적재 동기화**였고, Text-to-SQL 안전성은 프롬프트가 아니라 **권한과 세션 설정**이었다.

---

{{diagram:assets/diagrams/02-pgvector-pipeline.svg|그림 1. 이 글의 지도 — 적재·질의·운영, 세 경로에서 실제로 사고가 나는 지점.}}

## 1. 왜 전용 벡터DB를 쓰지 않았나

RAG를 처음 붙이면 제일 먼저 고민하는 게 "벡터 전용 DB를 하나 더 띄울까"다. 결론부터 말하면 이번에는 **기존 PostgreSQL에 pgvector로 붙였다.** 이유는 벡터 검색 성능이 아니라 요구사항 세 가지였다.

1. **필터와 함께 동작해야 한다** — "이 테넌트 문서 중에서", "2026년 이후 계약서 중에서". 순수 ANN 벤치마크에는 없는 조건이다. 전용 엔진에 필터를 붙이는 순간 벤치마크 순위는 의미가 없어진다.
2. **원본 데이터와 일관성이 있어야 한다** — 문서가 삭제됐는데 청크가 검색되면 그게 바로 개인정보 사고다. 별도 저장소면 삭제 동기화 파이프라인을 직접 만들어야 한다.
3. **기존 조인·트랜잭션·백업 체계 안에 있어야 한다** — PITR, 리플리카, 권한 모델을 하나 더 만들지 않아도 된다.

이 세 가지가 대부분의 국내 SaaS에서 RDB를 고르는 이유다. 벡터 개수가 수백만 건 이하이고, 필터 조건이 붙고, 삭제 요구가 있다면 전용 Vector DB의 우위는 생각보다 작다.

| 판단 항목 | pgvector 유리 | 전용 Vector DB 유리 |
|---|---|---|
| 벡터 규모 | 1,000만 건 이하, 단일 인스턴스에 인덱스가 올라감 | 1억 건 이상, 단일 노드 메모리로 불가 |
| 필터 결합 | 테넌트 단위 파티션·부분 인덱스로 해결 | 필터-페이로드 인덱싱이 제품 기능으로 내장 |
| 삭제·정합성 | 트랜잭션 안에서 원본과 함께 삭제 | 별도 동기화 파이프라인 필요 |
| 운영 인력 | PostgreSQL 운영 경험이 이미 있음 | 전용 클러스터의 백업·업그레이드 절차를 새로 익혀야 함 |
| 지연 목표 | p95 50~100ms면 충분 | p95 10ms 미만, 수만 QPS |
| 비용 | 기존 DB 사양 증설분만 | 노드·복제·메모리 단가가 별도로 붙음 |

---

## 2. 용량부터 손으로 계산했다

벡터 검색을 붙일 때 가장 먼저 하는 실수가 "인덱스는 나중에"다. 저장 크기는 공식이 단순하니 미리 계산하는 게 맞다.

```sql
vector(d)   = 4 * d + 8 bytes   -- 단정밀도
halfvec(d)  = 2 * d + 8 bytes   -- 반정밀도
bit(d)      =     d / 8 + 8     -- 이진 양자화
sparsevec   = 8 * nnz + 16      -- 회소(0이 아닌 원소 기준)
```

1536차원이면 6,152바이트, 3072차원이면 12,296바이트다. 여기에 행 헤더(약 24바이트)와 페이지 여유율 10~20%를 더한다.

| 저장 형태 | 1건 크기 | 100만 건 | 1,000만 건 | HNSW 인덱스(≈1.3배) |
|---|---|---|---|---|
| vector(1536) | 6,152 B | 5.7 GiB | 57 GiB | 7~8 GiB |
| vector(3072) | 12,296 B | 11.5 GiB | 115 GiB | 15~16 GiB |
| halfvec(1536) | 3,080 B | 2.9 GiB | 29 GiB | 4~5 GiB |
| halfvec(3072) | 6,152 B | 5.7 GiB | 57 GiB | 7~8 GiB |
| bit(1536) | 200 B | 190 MiB | 1.9 GiB | 0.3~0.5 GiB |

여기서 실무 함정 하나. **3072차원은 `vector` 타입으로 HNSW 인덱스를 만들 수 없다.** pgvector의 인덱스 차원 상한은 `vector` 2,000, `halfvec` 4,000, `bit` 64,000이다. OpenAI `text-embedding-3-large`를 그대로 쓰려면 (1) 차원을 1536으로 줄이거나(Matryoshka truncation) (2) `halfvec(3072)`로 저장하는 두 가지 중 하나를 골라야 한다. 후자가 정확도 손실이 가장 적고 저장량도 1536 `vector`와 같다.

차원 선택은 정확도와 비용의 교환이다. 실제 문서 검색에서 1536과 3072의 Recall 차이는 1~2%p 수준인 반면, 저장·인덱스·빌드 시간은 두 배다. 처음에는 1536으로 시작하고, 검색 실패 사례가 쌓일 때 차원을 올리는 편이 합리적이다. 반대로 이미 3-small(1536)로 색인해 놓고 3-large(3072)로 바꾸면 기존 벡터와 섞을 수 없으므로 전체 재임베딩이 필요하다. 차원 변경은 "조용한 마이그레이션"이 아니라 별도 프로젝트로 잡는다.

메모리도 같이 계산해야 한다. HNSW는 그래프를 랜덤하게 탐색하므로 인덱스 일부가 디스크로 밀리면 지연이 10배 이상 뛴다.

```
필요 RAM ≈ HNSW 인덱스 크기 + 활성 힙 페이지 + shared_buffers 여유
        ≈ N * (4 * d + 8) * 1.3
```

예를 들어 청크 500만 건, 1536차원이면 원본 28.6GiB, HNSW 약 37GiB다. `shared_buffers`를 25%로 잡는 관례를 따르면 128GiB 서버가 필요하다. 여기서 `halfvec`로 바꾸면 원본 14.3GiB, 인덱스 약 19GiB로 줄어 64GiB 서버에 들어간다. 사양을 두 배로 올리는 것보다 저장 타입을 바꾸는 것이 먼저다.

조회 시 메모리도 따로 봐야 한다. 정렬·해시에 쓰는 `work_mem`과 별개로, pgvector는 ANN 스캔에 `work_mem × hnsw.scan_mem_multiplier`(기본 1)만큼을 쓴다. 커넥션이 200개인 서비스에서 `work_mem`을 64MB로 두면 최악의 경우 12GB가 스캔에만 쓰인다. `work_mem`은 세션 단위가 아니라 정렬·해시 노드마다 곱해진다는 점을 기억해야 한다.

---

## 3. IVFFlat인가 HNSW인가 — 파라미터는 측정으로만

### 3.1 내부 동작의 차이

IVFFlat은 벡터를 `lists` 개의 클러스터로 나누고, 각 클러스터의 중심(centroid)을 저장한다. 질의가 오면 중심이 질의 벡터와 가장 가까운 `probes` 개의 리스트만 열어 후보를 비교한다.

- 인덱스를 만들 때 테이블에 데이터가 있어야 한다. k-means 학습이 필요하기 때문이다. 빈 테이블에 만들면 리스트가 무의미해지고, 이후 삽입되는 벡터가 한두 리스트에 몰려 Recall이 붕괴한다.
- 리스트 수의 출발점은 `rows / 1000`(100만 건 이하), 100만 건 초과면 `sqrt(rows)`다.
- `ivfflat.probes`는 1.0부터 기본값이 -1이며 `sqrt(lists)`로 해석된다(그 이전 버전의 기본값은 1). 이 값을 늘리면 Recall이 오르고 순차 스캔에 가까워진다.
- 삽입은 centroid 기준으로 리스트에 추가되므로 학습 이후 데이터 분포가 크게 바뀌면 리스트 균형이 깨진다. 분포가 바뀌면 `REINDEX`가 필요하다.

HNSW는 벡터를 여러 층의 그래프에 배치한다. 최상층은 성긴 그래프(장거리 이동), 하위층으로 갈수록 촘촘해진다. 질의는 최상층에서 탐욕적으로 가까운 노드로 이동하며 내려오고, 최하층에서 `ef_search` 크기의 후보 집합을 유지하며 이웃을 확장한다.

| 파라미터 | 기본값 | 의미 | 올리면 |
|---|---|---|---|
| `m` | 16 | 각 노드가 유지하는 최대 연결 수 | Recall↑, 인덱스 크기↑, 삽입 느려짐 |
| `ef_construction` | 64 | 그래프 구축 시 후보 집합 크기 | Recall↑, 빌드 시간↑ |
| `hnsw.ef_search` | 40 | 질의 시 후보 집합 크기 | Recall↑, 지연↑ (질의마다 `SET LOCAL` 가능) |
| `hnsw.max_scan_tuples` | 20,000 | 한 질의가 훑는 최대 튜플 수 | 필터 결합 시 Recall↑, 지연↑ |
| `hnsw.scan_mem_multiplier` | 1 | 스캔 메모리 = `work_mem` × 이 값 | 필터 결합 시 Recall↑, 메모리↑ |

HNSW는 학습 단계가 없어 빈 테이블에도 만들 수 있고, 필터가 없을 때 속도-재현율 곡선이 IVFFlat보다 좋다. 대신 빌드가 느리고 메모리를 많이 쓴다.

### 3.2 두 인덱스 비교

| 항목 | IVFFlat | HNSW |
|---|---|---|
| 빌드 속도 | 빠름 | 느림(데이터량에 비선형) |
| 메모리 사용 | 적음(중심점만) | 많음(그래프 전체) |
| 삽입 비용 | 낮음 | 높음(이웃 재연결) |
| 무필터 Recall | 0.90~0.95 (튜닝 후 0.97) | 0.95~0.99 |
| 필터 결합 | 취약(리스트 경계) | 취약(그래프가 전역) |
| 삭제 후 상태 | 리스트에 dead tuple 누적 | 그래프에 노드 잔존, VACUUM 느림 |
| 재학습 필요 | 분포 변화 시 필요 | 불필요 |
| 적합한 상황 | 쓰기 많고 Recall 0.95면 충분 | 읽기 중심, Recall 0.98 목표 |

### 3.3 파라미터 튜닝은 측정으로만

감으로 `ef_search = 100`을 걸면 느려지기는 하지만 Recall이 얼마나 올랐는지는 모른다. 아래 순서를 고정한다.

1. 정답 집합(ground truth)을 만든다 — 표본 질의 200개에 대해 인덱스를 끄고 정확 검색 결과와 top-10을 저장한다.
2. Recall@10을 계산한다 — 인덱스 결과와 정답의 교집합 비율이다.
3. 파라미터를 바꿔가며 (지연, Recall) 쌍을 기록한다 — 목표 Recall을 넘는 점들 중, 그 안에서 가장 빠른 조합을 고른다.
4. 운영 표본으로 매일 재측정한다 — 대량 적재·삭제 후 Recall이 조용히 떨어지는 것을 잡는다.

정답 집합을 만드는 가장 간단한 방법은 표본 질의를 테이블에 넣고 정확 검색 결과를 별도 테이블에 저장하는 것이다.

```sql
CREATE TABLE recall_eval (qid int, qvec vector(1536), expected bigint[]);
BEGIN;
SET LOCAL enable_indexscan = off;   -- 인덱스를 끄고 정확 검색을 강제
SET LOCAL enable_bitmapscan = off;
INSERT INTO recall_eval
SELECT 1, v,
       (SELECT array_agg(id ORDER BY embedding <=> v)
          FROM (SELECT id, embedding FROM doc_chunks
                 WHERE tenant_id = 42
                 ORDER BY embedding <=> v LIMIT 10) s)
FROM (SELECT '[0.01,0.02,...]'::vector(1536) AS v) q;
COMMIT;
```

제 랩(100만 청크, 1536차원)에서 나온 값은 이랬다. `m=16, ef_construction=64` 기본값에서 `ef_search=40`일 때 Recall@10 0.93, p95 12ms. `ef_search=80`에서 0.97, p95 19ms. `ef_construction=128`로 다시 빌드한 뒤 같은 `ef_search=80`에서 0.985, p95 21ms. 빌드는 한 번, 질의는 영원이므로 `ef_construction`을 올려 두는 것이 남는 장사였다.

---

## 4. 필터를 붙이는 순간 Recall이 무너진다

여기서 pgvector에서 가장 많이 밟는 지뢰가 있다. PostgreSQL 실행기는 `WHERE tenant_id = 42 ORDER BY embedding <=> $1 LIMIT 10`을 만나면 HNSW 인덱스로 먼저 후보를 뽑고, 그다음에 `tenant_id` 조건을 적용한다. 즉 **Post-filtering**이다.

테넌트가 200개이고 데이터가 균등하다면 `ef_search=40`으로 뽑은 40개 중 내 테넌트 것은 0.2개꼴이다. 결과는 0~2건, Recall 0.1 수준이 된다. 인덱스가 잘못된 게 아니라 인덱스가 전역 그래프이기 때문에 생기는 구조적 문제다.

증상은 이렇게 나타난다. 필터 없이 테스트하면 잘 되는데, 테넌트 조건을 붙이면 결과 개수가 `LIMIT`보다 적게 나오고, `EXPLAIN`에는 `Index Scan using ...`과 `Rows Removed by Filter`가 함께 보인다.

```
Limit  (cost=... rows=10)
  ->  Index Scan using doc_chunks_embedding_idx on doc_chunks
        Filter: (tenant_id = 42)
        Rows Removed by Filter: 38
```

해법은 네 가지다. 상황별로 고른다.

**(1) 부분 인덱스(Partial Index)** — 테넌트 수가 적고 트래픽이 큰 소수 테넌트가 있을 때 가장 효과적이다.

```sql
CREATE INDEX CONCURRENTLY doc_chunks_emb_t42_idx
  ON doc_chunks USING hnsw (embedding vector_cosine_ops)
  WHERE tenant_id = 42;
```

질의에 `tenant_id = 42`가 상수로 들어가야 플래너가 인덱스를 고른다. 바인드 파라미터($1)로 넘기면 일반 플랜 캐시에서는 매칭되지 않으므로 주의하자. 테넌트가 10~30개 수준이면 이 방식이 가장 단순하고 성능도 좋다.

**(2) 테넌트별 파티셔닝** — 테넌트 수십~수백 개이고 삭제·격리가 중요할 때 쓴다.

```sql
CREATE TABLE doc_chunks (
  tenant_id int NOT NULL, id bigint, content text,
  embedding vector(1536)
) PARTITION BY LIST (tenant_id);
CREATE TABLE doc_chunks_t42 PARTITION OF doc_chunks FOR VALUES IN (42);
CREATE INDEX ON doc_chunks_t42 USING hnsw (embedding vector_cosine_ops);
```

pgvector도 멀티테넌시에서는 리스트 파티셔닝 또는 테이블 분리를 권장한다. 다른 테넌트의 벡터가 Recall과 속도에 영향을 주지 않는 점이 핵심이다. 파티션이 너무 많아지면 플래너 시간과 카탈로그 부하가 늘어나므로 100개 이하로 권한다.

**(3) Iterative Scan** — pgvector 0.8에서 들어온 기능이다. 후보가 부족하면 인덱스를 계속 훑어 조건을 만족하는 행을 더 모은다.

```sql
BEGIN;
SET LOCAL hnsw.iterative_scan = strict_order;   -- 또는 relaxed_order
SET LOCAL hnsw.max_scan_tuples = 40000;
SET LOCAL hnsw.ef_search = 40;
SELECT id, content FROM doc_chunks
WHERE tenant_id = 42
ORDER BY embedding <=> $1 LIMIT 10;
COMMIT;
```

- `strict_order`: 거리 순서를 보장한다. 정확하지만 느리다.
- `relaxed_order`: 순서가 약간 어긋날 수 있는 대신 빠르다. 최종 정렬을 애플리케이션에서 다시 하거나, MATERIALIZED CTE로 감싸 정렬하면 된다.
- 0.8에서는 기본이 `off`라 명시적으로 켜야 하고, 1.0부터는 기본 동작이며 `max_scan_tuples`(기본 20,000)와 `work_mem × scan_mem_multiplier`가 상한 역할을 한다.

**(4) 정확 검색으로 되돌리기** — 필터 선택도가 아주 낮으면(예: 테넌트 문서 3,000건) 인덱스를 포기하는 편이 낫다. 필터 컬럼에 B-tree를 두고, 조건에 맞는 행만 정확 비교한다.

```sql
-- 테넌트당 수천 건 수준이면 이쪽이 더 정확하고 빠를 수 있다
SET LOCAL enable_indexscan = off;
SELECT id FROM doc_chunks
WHERE tenant_id = 42 ORDER BY embedding <=> $1 LIMIT 10;
```

선택 기준은 간단하다. 필터 후 남는 행이 수천 건 이하면 정확 검색, 수만 건 이상이면 부분 인덱스나 파티션, 그 사이는 Iterative Scan이다.

---

## 5. 키워드 검색은 BM25가 아니라 FTS부터

PostgreSQL의 `ts_rank_cd`는 BM25가 아니다. TF-IDF에 가까운 경험적 점수이고, 문서 길이 정규화가 약하다. 그런데도 실무에서 FTS를 먼저 쓰는 이유는 **추가 인프라 없이 동작하고, 정확한 단어 일치에서 벡터보다 강하기 때문**이다. 제품명·에러코드·사람 이름처럼 임베딩이 잘 못 잡는 토큰은 키워드 검색이 압도적이다.

한국어는 함정이 있다. PostgreSQL 기본 설정은 한국어 형태소 분석기가 없어서 `to_tsvector('english', ...)`를 쓰면 조사가 붙은 채로 토큰화된다. 선택지는 세 가지다.

- **bigram 계열 확장**(`pg_bigm`) 또는 **pgroonga** — 한국어·일본어에 강하고 도입이 쉽다. `pg_bigm`은 `gin_bigm_ops`로 LIKE `'%검색어%'`까지 인덱스로 처리한다.
- **mecab-ko 기반 커스텀 텍스트 검색 설정** — 품질이 가장 좋지만 서버에 형태소 분석기를 설치해야 한다.
- **애플리케이션에서 형태소 분석 후 `simple` 설정으로 색인** — DB는 토큰 배열만 받는다. 운영 부담이 가장 적지만 분석기 변경 시 재색인이 필요하다.

진짜 BM25 점수가 필요하면 `pg_search`(ParadeDB) 같은 확장을 검토한다. 다만 하이브리드 검색에서는 순위만 필요하므로, RRF를 쓸 때는 `ts_rank_cd`로도 충분한 경우가 많다.

### 5.1 RRF로 두 순위를 합친다

벡터 점수(코사인 거리)와 키워드 점수는 스케일이 달라서 더할 수 없다. 그래서 점수가 아니라 **순위**를 합치는 RRF(Reciprocal Rank Fusion)를 쓴다. 상수 k=60이 원 논문의 값이고, 실무에서도 그대로 쓴다.

```sql
WITH vec AS (
  SELECT c.id, row_number() OVER (ORDER BY c.embedding <=> $1::vector(1536)) AS rnk
  FROM doc_chunks c
  WHERE c.tenant_id = $3 AND c.embedding IS NOT NULL
  ORDER BY c.embedding <=> $1::vector(1536) LIMIT 50
), kw AS (
  SELECT c.id, row_number() OVER (
           ORDER BY ts_rank_cd(c.tsv, websearch_to_tsquery('simple', $2)) DESC) AS rnk
  FROM doc_chunks c
  WHERE c.tenant_id = $3 AND c.tsv @@ websearch_to_tsquery('simple', $2)
  ORDER BY ts_rank_cd(c.tsv, websearch_to_tsquery('simple', $2)) DESC LIMIT 50
)
SELECT coalesce(v.id, k.id) AS id,
       coalesce(1.0/(60+v.rnk),0) + coalesce(1.0/(60+k.rnk),0) AS rrf
FROM vec v FULL OUTER JOIN kw k ON v.id = k.id
ORDER BY rrf DESC LIMIT 10;
```

RRF의 장점은 정규화가 필요 없다는 것이다. 단점은 상위 순위에 가중치를 주기 어렵다는 것이다. 키워드 일치를 더 신뢰해야 하는 도메인에서는 `1.0 / (60 + rnk)`의 분자에 가중치를 곱해 조정한다. 가중치를 넣으면 로그로 A/B 비교할 수 있게 `rrf_w` 값을 함께 남기자.

여기에도 실무 함정이 있다. 위 SQL의 `vec` CTE는 필터 문제를 그대로 안고 있다. `LIMIT 50` 안에 내 테넌트 결과가 부족하면 RRF 전체가 무너진다. 세션 시작 시 `SET LOCAL hnsw.iterative_scan = relaxed_order`를 걸거나, 테넌트 파티션을 쓰자. 하이브리드 검색에서 "벡터 쪽 후보가 0건"인 장애는 대개 이 설정 하나로 해결된다.

---

## 6. 적재·삭제 동기화 — RAG에서 가장 사고가 나는 지점

RAG에서 가장 사고가 나는 지점은 검색 품질이 아니라 **적재 누락**이다. 문서는 지웠는데 청크가 남아 있으면, 챗봇이 삭제된 계약서를 인용한다. 아래 다섯 가지를 기본 패턴으로 두자.

**(1) 내용 해시로 재임베딩을 건너뛴다** — 임베딩은 토큰 과금이고, 같은 내용을 다시 넣는 것은 순수 낭비다.

```sql
INSERT INTO doc_chunks (tenant_id, doc_id, chunk_no, content, content_hash,
                        token_cnt, meta, embedding)
VALUES ($1, $2, $3, $4, sha256($4::bytea), $5, $6, $7)
ON CONFLICT (doc_id, chunk_no) DO UPDATE
SET content = EXCLUDED.content,
    content_hash = EXCLUDED.content_hash,
    meta = EXCLUDED.meta,
    embedding = EXCLUDED.embedding,
    updated_at = now()
WHERE doc_chunks.content_hash IS DISTINCT FROM EXCLUDED.content_hash;
```

`WHERE` 절이 핵심이다. 해시가 같으면 UPDATE를 하지 않으므로 임베딩과 인덱스 갱신 비용이 0이 된다.

**(2) 문서가 짧아지면 남는 청크를 지운다** — 청크 수가 12개에서 7개로 줄었을 때 upsert만 하면 8~12번 청크가 살아남는다.

```sql
DELETE FROM doc_chunks WHERE doc_id = $1 AND chunk_no >= $2;  -- $2 = 새 청크 수
```

**(3) 삭제는 소프트 삭제 후 배치로** — `documents.deleted_at`을 세우고, 검색 쿼리에서 `deleted_at IS NULL`을 조건에 넣는다. 실제 삭제는 야간 배치가 `DELETE ... WHERE deleted_at < now() - interval '7 days'`로 처리한다. 즉시 삭제가 필요하면 파티션 단위 `DROP PARTITION`이 가장 깔끔하다.

**(4) 변경 이벤트는 outbox로** — 원본 트랜잭션 안에서 `doc_events`에 이벤트를 남기고, 워커가 읽어 임베딩한다. 트랜잭션과 임베딩 호출을 한 흐름에 묶으면 외부 API 장애가 DB 트랜잭션을 잡아먹는다.

```sql
CREATE TABLE doc_events (
  id bigserial PRIMARY KEY,
  doc_id uuid NOT NULL,
  op text NOT NULL CHECK (op IN ('upsert','delete')),
  payload jsonb NOT NULL DEFAULT '{}'::jsonb,
  created_at timestamptz NOT NULL DEFAULT now(),
  processed_at timestamptz
);
CREATE INDEX ON doc_events (created_at) WHERE processed_at IS NULL;
```

**(5) 하루 한 번 정합성 점검** — 아래 쿼리 중 하나라도 0이 아니면 즉시 원인을 찾는다.

```sql
-- 1) 살아 있는 문서에 청크가 없음
SELECT d.id FROM documents d
WHERE d.deleted_at IS NULL
  AND NOT EXISTS (SELECT 1 FROM doc_chunks c WHERE c.doc_id = d.id);
-- 2) 삭제된 문서의 청크가 남음
SELECT c.doc_id, count(*) FROM doc_chunks c
JOIN documents d ON d.id = c.doc_id
WHERE d.deleted_at IS NOT NULL GROUP BY c.doc_id;
-- 3) 임베딩이 비어 있는 청크 (NULL 벡터는 인덱스에 없다)
SELECT count(*) FROM doc_chunks WHERE embedding IS NULL;
```

3번은 `NULL` 벡터가 인덱스에 들어가지 않는다는 점과 연결된다. 임베딩 API가 일부 실패한 채로 적재가 끝나면, 그 청크는 **영원히 검색되지 않는다.** `embedding IS NULL` 모니터링은 선택이 아니라 필수다.

---

## 7. Text-to-SQL 가드레일 — 프롬프트가 아니라 권한

Text-to-SQL 데모는 잘 된다. 문제는 데모에 없는 질문이 들어올 때다. 현장에서 실제로 관측되는 사고는 다음 다섯 가지다.

| 사고 유형 | 구체적 형태 | 결과 |
|---|---|---|
| 풀스캔 폭주 | 인덱스 없는 컬럼 조건, `LIKE '%키워드%'` | 커넥션 점유, 전체 응답 지연 |
| Cartesian Join | 조인 조건 누락, `CROSS JOIN` 생성 | 행 수 폭발, 임시 파일 가득 참 |
| DDL/DML 실행 | "정리해줘"를 DELETE로 해석 | 데이터 유실 |
| 함수 악용 | `pg_sleep`, `pg_read_file`, 서비스 중가 | 서비스 정지, 정보 노출 |
| 범위 초과 조회 | 테넌트 조건 누락, 전체 고객 조회 | 개인정보 사고 |

방어는 한 겹으로는 부족하다. 권한으로 막고, 세션으로 제한하고, 문장으로 검증한다.

### 7.1 1겹 — Read-Only 전용 Role

LLM이 쓰는 계정은 애플리케이션 계정과 반드시 분리한다. 슈퍼유저나 테이블 소유자 계정을 쓰면 read-only 설정도 우회 가능하다.

```sql
CREATE ROLE ai_ro LOGIN PASSWORD 'change-me';
ALTER ROLE ai_ro SET default_transaction_read_only = on;
ALTER ROLE ai_ro SET statement_timeout = '5s';
ALTER ROLE ai_ro SET lock_timeout = '2s';
ALTER ROLE ai_ro SET idle_in_transaction_session_timeout = '10s';
ALTER ROLE ai_ro SET work_mem = '32MB';
ALTER ROLE ai_ro SET temp_file_limit = '512MB';
ALTER ROLE ai_ro SET search_path = sem, pg_catalog;
ALTER ROLE ai_ro SET log_statement = 'all';
GRANT CONNECT ON DATABASE appdb TO ai_ro;
REVOKE ALL ON SCHEMA public FROM PUBLIC;
GRANT USAGE ON SCHEMA sem TO ai_ro;
GRANT SELECT ON ALL TABLES IN SCHEMA sem TO ai_ro;
ALTER DEFAULT PRIVILEGES IN SCHEMA sem GRANT SELECT ON TABLES TO ai_ro;
```

포인트는 `sem` 스키마에 뷰만 두고 물리 테이블은 노출하지 않는 것이다. `pg_read_all_data` 롤(PostgreSQL 14+)은 절대 주지 않는다. 이름은 읽기 전용처럼 보이지만 모든 스키마의 모든 테이블을 읽을 수 있다.

부여 후에는 **반드시 실패하는지 확인**한다. 확인하지 않은 가드레일은 가드레일이 아니다.

```sql
-- ai_ro로 접속 후 실행. 모두 실패해야 정상이다.
SELECT current_user, current_setting('transaction_read_only'); -- on 이어야 함
CREATE TABLE sem.should_fail (id int);      -- ERROR: read-only transaction
UPDATE sem.v_orders SET amount = 0;         -- ERROR: cannot update view
SELECT pg_read_file('/etc/passwd');         -- ERROR: permission denied
SELECT pg_sleep(30);                        -- ERROR: statement timeout (5s)
SELECT has_table_privilege('ai_ro','public.orders','SELECT'); -- false
```

`SECURITY DEFINER` 함수는 소유자 권한으로 실행되므로 읽기 전용 롤이 우회된다. `sem` 스키마에 이런 함수를 두지 말고, 있다면 `REVOKE EXECUTE ... FROM PUBLIC`으로 회수한다. 또한 `search_path`에 `pg_temp`가 앞서면 임시 객체로 함수를 가로챌 수 있으므로 `search_path`를 명시적으로 고정한다.

### 7.2 2겹 — 세션 가드레일

권한이 있어도 오래 도는 쿼리는 서비스를 잡는다. 세션 단위 상한을 걸자. 애플리케이션은 요청마다 트랜잭션을 열고 `SET LOCAL`로 요청에만 적용한다.

| 설정 | 권장값 | 막는 것 |
|---|---|---|
| `statement_timeout` | 5s (대화형), 30s (리포트) | 폭주 쿼리, Cartesian Join |
| `lock_timeout` | 2s | DDL 대기로 인한 연쇄 락 |
| `idle_in_transaction_session_timeout` | 10s | 열린 채 방치된 트랜잭션 |
| `work_mem` | 32MB | 정렬·해시 메모리 폭증 |
| `temp_file_limit` | 512MB | 임시 파일로 디스크 고갈 |
| `default_transaction_read_only` | on | DDL/DML |
| `row_security` | on | RLS 우회 |

```sql
BEGIN;
SET LOCAL statement_timeout = '5s';
SET LOCAL transaction_read_only = on;
SET LOCAL hnsw.ef_search = 40;
SELECT ...;
COMMIT;
```

MySQL·Oracle을 쓴다면 대응 설정이 다르다. MySQL은 `SET SESSION max_execution_time = 5000`(밀리초), `SET SESSION transaction_read_only = 1`, 쿼리 힌트 `MAX_EXECUTION_TIME(5000)`, 그리고 `sql_safe_updates`(UPDATE/DELETE에 키 조건 강제)를 쓴다. Oracle은 `ALTER PROFILE ... LIMIT CPU_PER_CALL, IDLE_TIME`, `ALTER SESSION SET optimizer_goal`보다 읽기 전용 사용자 + VPD/RLS 조합이 실무적이다.

### 7.3 3겹 — 문장 검증 파이프라인

LLM이 만든 SQL을 그대로 실행하지 않는다. 실행 전에 네 단계를 통과시킨다.

1. **파서 검증** — `pglast` 같은 파서로 단일 문장인지, `SELECT/WITH`만 있는지 확인한다. 정규식으로 `DROP`을 찾는 방식은 주석·대소문자·`WITH ... DELETE`에 뚫린다.
2. **비용 사전 검사** — `EXPLAIN (FORMAT JSON, COSTS TRUE)`만 실행해 예상 비용과 계획 노드를 본다. `Seq Scan`이 붙은 대형 테이블, `Nested Loop`에 조인 조건이 없는 노드, `Total Cost` 상한 초과를 걸러낸다. `EXPLAIN`은 실행하지 않으므로 안전하다.
3. **행 수 상한 주입** — 결과를 `SELECT * FROM (<sql>) t LIMIT 1000`으로 감싼다. 집계 쿼리에는 영향이 없고, 원시 목록 조회의 폭주를 막는다. 단, `LIMIT`은 스캔 비용을 줄이지 않으므로 2단계와 함께 써야 한다.
4. **결과 반환 상한** — 커서로 `fetchmany(1000)`까지만 읽고, 초과 시 잘랐다는 사실을 응답에 명시한다.

```python
# 검증 순서(의사 코드)
ast = pglast.parse_sql(sql)                  # 1) 단일 SELECT인지
assert len(ast) == 1 and is_select_only(ast)
plan = conn.execute(f"EXPLAIN (FORMAT JSON) {sql}")  # 2) 비용 사전 검사
if plan.total_cost > 5_000_000 or has_unbounded_nested_loop(plan):
    raise Rejected("계획 비용 초과")
cur = conn.execute(f"SELECT * FROM ({sql}) t LIMIT 1000")  # 3) 상한 주입
```

### 7.4 시맨틱 레이어 — LLM에게 물리 테이블을 주지 않는다

Text-to-SQL 정확도를 올리는 가장 효과적인 방법은 프롬프트 개선이 아니라 스키마를 줄이는 것이다. 물리 테이블 200개를 보여주면 LLM은 엉뚱한 테이블을 고른다. 대신 질문이 실제로 묻는 개념 단위로 뷰를 만든다.

```sql
CREATE SCHEMA sem;
CREATE VIEW sem.v_orders_daily AS
SELECT date_trunc('day', o.created_at)::date AS order_date,
       o.channel,
       count(*)          AS order_count,
       sum(o.amount)     AS gross_amount,
       sum(o.amount - o.refund) AS net_amount
FROM public.orders o
WHERE o.status != 'cancelled'
GROUP BY 1, 2;
COMMENT ON VIEW sem.v_orders_daily IS
  '일자·채널별 주문 집계. gross_amount는 부가세 포함, net_amount는 환불 차감 후.';
COMMENT ON COLUMN sem.v_orders_daily.net_amount IS
  '환불 반영 매출. 경영 지표로 쓰는 값은 반드시 이 컬럼을 사용할 것.';
```

`COMMENT ON`은 장식이 아니다. `information_schema`와 `col_description()`으로 그대로 읽히므로, 스키마 설명을 프롬프트에 자동으로 넣는 파이프라인의 입력이 된다.

```sql
SELECT c.table_name, c.column_name, c.data_type,
       col_description(format('%I.%I', c.table_schema, c.table_name)::regclass::oid,
                       c.ordinal_position) AS comment
FROM information_schema.columns c
WHERE c.table_schema = 'sem'
ORDER BY c.table_name, c.ordinal_position;
```

시맨틱 레이어에 함께 두면 좋은 것들:

- **지표 정의 테이블** — `metric_key, definition, formula, owner`. "활성 사용자가 30일인지 7일인지" LLM이 추측하지 않게 한다.
- **값 목록 뷰** — `channel` 코드값처럼 LLM이 모르는 도메인 값을 보여준다.
- **질문-쿼리 예시 5~10개** — few-shot이 선택도에 가장 크게 기여한다. 실제 사용 로그에서 성공한 쿼리를 골라 넣는다.
- **금지 표현** — "전체", "모두"가 들어온 질문은 테넌트 조건을 강제하는 뷰로만 답하게 한다.

### 7.5 테넌트 격리는 RLS로 마지막에 막는다

프롬프트로 "테넌트 조건을 꼭 넣어라"고 부탁하는 것은 통제가 아니다. DB가 막아야 한다.

```sql
-- 뷰에는 정책을 걸 수 없다. 기반 테이블에 건다.
ALTER TABLE public.orders ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.orders FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON public.orders
  USING (tenant_id = current_setting('app.tenant_id', true)::int);
```

애플리케이션은 요청마다 `SET LOCAL app.tenant_id = '42'`를 걸고, 그 값이 없으면 `current_setting(..., true)`가 NULL이 되어 어떤 행도 반환하지 않는다. 기본값이 "차단"이라는 점이 중요하다. 정책을 깜빡한 코드 경로가 데이터를 흘리지 않는다.

뷰를 통해 노출하는 경우에는 뷰 소유자 권한으로 RLS가 우회될 수 있으므로, 뷰에 `security_invoker = true`(PostgreSQL 15+)를 설정하거나 `security_barrier`를 함께 검토한다.

```sql
ALTER VIEW sem.v_orders_daily SET (security_invoker = true);
```

---

## 8. AI에게 무엇을 넘기고 무엇을 빼는가

LLM에게 실행계획을 주면 초보 DBA도 빠르게 가설을 세운다. 동시에, 프롬프트에 남은 것은 전부 외부로 나간다는 사실도 같이 받아들여야 한다. 판단 기준은 **"이 값이 없어도 분석이 되는가"**다. 대부분의 분석은 값 없이 된다. 필요한 것은 구조와 통계다.

| 넘겨도 되는 것 | 넘으면 안 되는 것 |
|---|---|
| `EXPLAIN (FORMAT JSON)` 계획 트리 | 실제 행 데이터, 샘플 10건 |
| 정규화된 쿼리($1, $2) | 바인드 값, 리터럴 상수 |
| 테이블·인덱스 이름, DDL | 고객명, 이메일, 전화번호, 주민번호 |
| 행 수, 블록 수, 카디널리티 | 접속 정보, 비밀번호, API 키 |
| 대기 이벤트 상위 10개 | 세션의 클라이언트 IP, 호스트명 |
| 슬로우 쿼리 실행 시간·횟수 | `pg_stat_activity`의 원문 전체 |

가장 안전한 습관은 `pg_stat_statements`의 **정규화된 텍스트**를 쓰는 것이다. 이 뷰는 상수를 `$1`로 치환해 저장하므로 리터럴이 애초에 들어 있지 않다. 반대로 슬로우 쿼리 로그(`log_min_duration_statement`)는 원문을 남기므로 마스킹이 필요하다.

```sql
-- 로그에 바인드 값을 남기지 않도록 (PostgreSQL 13+)
ALTER SYSTEM SET log_parameter_max_length = 0;
ALTER SYSTEM SET log_parameter_max_length_on_error = 0;
SELECT pg_reload_conf();
```

### 8.1 실행계획은 텍스트가 아니라 JSON으로

텍스트 계획은 사람이 읽기 좋고, JSON은 기계(LLM)도 두루 다루기 쉽다. 분석용으로는 JSON을 권한다. 필드 이름이 고정되어 있어 "여기서 Plan Rows와 Actual Rows가 1,000배 차이 난다"는 지시를 정확히 줄 수 있다.

```sql
EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON)
SELECT ...;
```

읽는 포인트는 네 가지다.

- **Plan Rows vs Actual Rows 불일치** — 통계 문제이거나, 인덱스 추가가 아니라 `ANALYZE`가 먼저다.
- **Rows Removed by Filter** — 필터로 버린 행 수다. 인덱스 컬럼 후보를 알려준다.
- **Buffers: shared read** — 디스크에서 읽은 블록이다. 캐시 적중률을 저하의 직접 증거다.
- **loops** — Nested Loop 안쪽 노드가 몇 번 실행됐는지다. `loops=10000`에 `read=1`이면 인덱스 스캔 10,000번이다.

주의: `EXPLAIN ANALYZE`는 쿼리를 실제로 실행한다. 운영 DB에서 `DELETE`나 무거운 집계에 걸면 그 자체가 장애입니다. 리플리카나 스테이징에서 실행하고, 운영에서는 `EXPLAIN`(실행 없이 계획만) 또는 `auto_explain`의 샘플링을 쓰세요. `auto_explain.log_analyze = on`은 실행 결과를 로그에 남기므로 개인정보 관점에서도 신중해야 한다.

### 8.2 마스킹은 코드가 아니라 파이프라인에 둔다

사람이 프롬프트를 복사해 붙이는 방식은 반드시 한 번은 새어 나간다. 마스킹은 자동화 단계에 넣고, 마스킹되지 않은 원문은 외부로 나가지 못하게 한다.

```python
import re
RULES = [
    (re.compile(r"\b\d{6}-?[1-4]\d{6}\b"), "rrn"),
    (re.compile(r"\b01[016789]-?\d{3,4}-?\d{4}\b"), "phone"),
    (re.compile(r"[\w.+-]+@[\w-]+[\w.]+"), "email"),
    (re.compile(r"\b(?:\d{4}-?){3}\d{4}\b"), "card"),
    (re.compile(r"\b\d{1,3}(?:\.\d{1,3}){3}\b"), "ip"),
    (re.compile(r"\bAKIA[0-9A-Z]{16}\b"), "aws_key"),
    (re.compile(r"\beyJ[\w-]{10,}\.[\w-]{10,}\.[\w-]{10,}\b"), "jwt"),
]
def mask(text: str) -> str:
    for rx, token in RULES:
        text = rx.sub(token, text)
    return text
```

정규식만으로는 부족하다. 한글 이름, 주소, 계좌번호는 패턴이 일정하지 않다. 그래서 다음 세 가지를 함께 쓴다.

1. **허용 목록 방식** — 계획 JSON에서 `Node Type, Relation Name, Plan Rows, Total Cost, Buffers` 등 필요한 키만 추출해 재구성한다. 화이트리스트가 블랙리스트보다 항상 안전하다.
2. **`Filter`·`Index Cond` 문자열은 마스킹 후 포함** — 계획 텍스트에는 쿼리 상수가 그대로 들어간다. SQL만 마스킹하고 계획을 그대로 보내면 의미가 없다.
3. **사람 검토 게이트** — 처음 도입한 2주간은 전송 전 원문을 로그에 남기지 말고, 마스킹 결과만 검토 화면에 띄운다. Oracle이라면 AWR 리포트의 Top SQL 텍스트에 리터럴이 들어 있을 수 있으므로(`cursor_sharing = EXACT`인 경우), `V$SQL·DBA_HIST_SQLTEXT`에서 뽑은 SQL은 같은 규칙으로 마스킹하고, 가능하면 `SQL_ID`와 통계만 넘긴다.

### 8.3 프롬프트 템플릿 3종

좋은 프롬프트는 역할이 아니라 **입력 형식과 출력 형식**을 고정한다. 아래 세 개를 그대로 쓰고, 마지막 항목만 도메인에 맞게 바꾼다.

**(1) 실행계획 튜닝**

```
역할: PostgreSQL 16 성능 엔지니어.
입력: 아래는 한 쿼리의 EXPLAIN(ANALYZE, BUFFERS, FORMAT JSON) 결과다.
      스키마와 테이블을 통계(pg_class.reltuples)를 함께 준다.
요청:
  1) 계획에서 비용이 큰 지점 3개를 근거(노드, actual rows, loops, buffers)와 함께 지목한다.
  2) 병목의 원인을 통계 / 인덱스 / 쿼리 형태 / 락 중 하나로 분류한다.
  3) 개선안을 최대 3개 제시하고, 각각 예상되는 계획 변화와 부작용(쓰기 비용, 인덱스 크기)을 적는다.
제약:
  - DDL에 없는 컬럼·인덱스를 만들어내지 말 것. 없으면 "없음"이라고 말할 것.
  - "빠를 것"이라고 단정하지 말고, 확인 방법(SQL)을 함께 제시할 것.
  - 답변은 한국어, 표 1개 + 목록으로.
```

**(2) 장애 RCA**

```
역할: 10년차 DBA. 아래는 장애 시간대의 관측값이다.
입력: (1) 5분 단위 시계열: CPU, 활성 세션, TPS, p95, 디스크 IOPS
      (2) 상위 대기 이벤트 10개와 비중
      (3) 같은 시간대 배포·배치·DDL 이력
      (4) 상위 5개 쿼리의 정규화 텍스트와 실행 횟수
요청:
  1) 시간순 타임라인으로 정리하고, 최초 이상 신호가 무엇인지 하나만 고른다.
  2) 원인 후보를 3개로 압축해 각각 "찬성 근거 / 반대 근거"를 적는다.
  3) 지금 바로 할 완화 조치와, 재발 방지를 위한 항목을 분리해 적는다.
제약: 데이터에 없는 사실을 추측으로 채우지 말고, 확인이 필요한 항목을 별도 목록으로 분리할 것.
```

**(3) 인덱스 후보 검토**

```
역할: 인덱스 설계 리뷰어.
입력: 테이블 DDL, 현재 인덱스 목록, 상위 10개 쿼리(정규화)와 각 실행 횟수·평균 시간.
요청: 쿼리별로 (a) 기존 인덱스로 커버되는지, (b) 새 인덱스가 필요하면 컬럼 순서와 근거,
      (c) 그 인덱스가 다른 쿼리에 주는 쓰기 비용 영향을 표로 정리한다.
제약: 컬럼 순서는 등가 조건 → 범위 조건 → 정렬 순으로 정당화할 것. 근거가 없는 후보는 제외.
```

### 8.4 제안은 반드시 검증한다 — hypopg와 카탈로그

LLM이 "orders(user_id, created_at) 인덱스를 추가하세요"라고 답하면, 세 가지를 기계적으로 확인한다.

**(1) 컬럼이 실제로 있는가** — 없는 컬럼을 제안하는 것은 흔한 실패 모드다.

```sql
SELECT column_name, data_type
FROM information_schema.columns
WHERE table_schema = 'public' AND table_name = 'orders'
  AND column_name IN ('user_id', 'created_at');
```

**(2) 가상 인덱스로 계획이 실제로 바뀌는가** — `hypopg`를 쓰면 인덱스를 만들지 않고 계획만 비교할 수 있다. 운영 중인 대형 테이블에 인덱스를 만들기 전에 반드시 이 단계를 거친다.

```sql
CREATE EXTENSION IF NOT EXISTS hypopg;
SELECT * FROM hypopg_create_index(
  'CREATE INDEX ON orders (user_id, created_at)');
EXPLAIN SELECT id FROM orders
WHERE user_id = 42 ORDER BY created_at DESC LIMIT 20;
SELECT * FROM hypopg_reset();   -- 검증 후 반드시 정리
```

**(3) 비용이 실제로 줄었는가** — 계획 비교는 `Total Cost`와 예상 `rows`로 한다. 비용이 비슷하거나 커지면 인덱스는 쓰기 비용만 늘린다.

마지막은 사람의 승인이다. 자동화해도 되는 일은 "후보 생성과 계획 비교"까지이고, `CREATE INDEX`는 승인 후 실행한다. 운영 시간대에는 `CONCURRENTLY`, 인덱스 크기의 1.3배 디스크 확보, 실패 시 INVALID 인덱스 정리 절차를 체크리스트로 보이게 해야 한다.

### 8.5 주간 자동화 파이프라인

매주 월요일 아침에 도는 구조를 권한다. 사람이 매번 프롬프트를 쓰지 않아도 되고, 변화 추이를 볼 수 있다.

```
[1] 수집   pg_stat_statements 상위 20개 + auto_explain 샘플 + 대기 이벤트
           (AWR을 쓰는 환경이면 DBA_HIST_* 에서 같은 항목 추출)
[2] 정규화 상수 치환 확인, 계획 JSON 화이트리스트 추출
[3] 마스킹 정규식 + 화이트리스트 재구성, 원문 폐기
[4] 분석   프롬프트 (1)·(2)·(3) 병렬 호출, 출력은 표 형식으로 고정
[5] 검증   컬럼 존재 확인 → hypopg 계획 비교 → 비용 델타 계산
[6] 보고   "이번 주 개선 후보 3건, 검증 통과 2건, 예상 지연 p95 180ms↓"
[7] 승인   DBA 확인 후 CREATE INDEX CONCURRENTLY, 다음 주에 효과 측정
```

효과 측정은 같은 지표로 해야 한다. 인덱스를 추가한 주와 그 전주의 p95, `examined`/`returned` 비율, 쓰기 지연을 나란히 비교한다. 측정하지 않은 개선은 개선이 아니라 변경이다.

---

## 9. 배포 전 체크리스트

**A-1. pgvector 도입과 인덱스**

- [ ] 인덱스와 힙 크기를 합쳐 RAM 예산 안에 들어오는가
- [ ] 저장 타입(vector / halfvec / 양자화)을 정했는가 — 3072차원은 `halfvec` 필수
- [ ] 테넌트 필터 방식(부분 인덱스 / 파티션 / Iterative Scan)을 정했는가
- [ ] 표본 200건으로 Recall@10을 측정했고, 목표 Recall과 p95를 숫자로 합의했는가
- [ ] `CREATE INDEX CONCURRENTLY` 실패 시 INVALID 인덱스 정리 절차가 있는가
- [ ] dead tuple 20% 초과, 대량 적재 후 Recall 재측정 기준이 있는가

**A-2. RAG 동기화**

- [ ] 문서 삭제 시 청크가 함께 삭제되는가(`ON DELETE CASCADE` 또는 배치)
- [ ] 문서가 짧아질 때 남는 청크를 지우는가
- [ ] 내용 해시로 재임베딩을 건너뛰는가
- [ ] outbox 이벤트가 미처리로 쌓이지 않았는지 알람이 있는가
- [ ] `embedding IS NULL`과 문서-청크 정합성 점검을 매일 도는가

**A-3. Text-to-SQL 배포**

- [ ] LLM 계정이 슈퍼유저·테이블 소유자가 아니고, `public` 스키마 권한을 회수했는가
- [ ] `statement_timeout`·`lock_timeout`이 걸려 있고 DDL/DML이 실제로 실패하는지 확인했는가
- [ ] 파서 단계에서 단일 SELECT만 통과하고, `EXPLAIN` 비용·`LIMIT` 상한이 있는가
- [ ] RLS 테넌트 정책이 기본 차단으로 동작하는가
- [ ] `security_invoker` 뷰 또는 `security_barrier`를 검토했는가

---

## 10. 정리 — 벡터는 결국 데이터다

AI 기능을 붙이는 일은 새로운 세계를 만드는 일처럼 보이지만, 운영 단계에 들어가면 결국 익숙한 문제로 돌아온다. 인덱스가 메모리에 올라가는가, 삭제가 제때 반영되는가, 권한이 최소인가, 장애 때 무엇을 먼저 보는가.

이번에 정리한 것도 도구 선택이 아니라 숫자로 확인하는 습관이었다. 1536과 3072 중 무엇을 쓸지는 저장량을 계산하면 결정된다. `ef_search`를 얼마로 둘지는 Recall을 재면 결정된다. Text-to-SQL 안전성은 DDL을 던져 보면 압박된다. 벡터 검색은 유행이 지나도 DB에 남는다. 남는 것을 제대로 설계해 두면, 다음 모델이 나와도 바뀌는 것은 임베딩뿐이다.

다음에 확인할 것들:

- **Sparse 벡터(`sparsevec`)와 하이브리드** — BM25를 DB 안에서 흉내 낼 수 있는지, `ts_rank_cd`와의 품질 차이는 어느 정도인지 재보고 싶다.
- **`pgvectorscale`·StreamingDiskANN** — 1,000만 건 이상에서 HNSW 메모리 문제를 디스크 기반 인덱스가 얼마나 완화하는지.
- **pgvector 1.1의 새 기능** — 반복 스캔 기본값 변경과 `max_scan_tuples` 동작이 실측 Recall에 주는 영향.

읽으면서 정리한 것 중 확실한 것만 적었습니다. 틀린 부분이나 "우리 시스템은 이렇게 다르다"는 사례가 있으면 알려 주세요. 다음 노트에 반영하겠습니다.

---

*이 노트에서 정리한 인덱스 튜닝·동기화 점검 쿼리는 실무 치트시트 시리즈(Vol.3 MySQL·PostgreSQL 심화, Vol.4 AI×DB 실무 가이드)에 케이스와 함께 묶어 두었습니다*
