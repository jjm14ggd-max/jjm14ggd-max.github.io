---
title: "pgvector는 왜 기본값에서 3할만 맞히나 — HNSW·IVFFlat 내부 구조부터 WHERE 필터 iterative_scan 설계까지"
date: 2026-12-18
series: "실측 랩 노트 · PostgreSQL pgvector · HNSW / IVFFlat / 필터 검색"
tags: [PostgreSQL, pgvector, HNSW, IVFFlat, 벡터 검색, RAG, 인덱스 튜닝, DBA, Recall, iterative_scan]
summary: "PostgreSQL 16.2 + pgvector 0.6.2에서 60,000개 128차원 벡터로 HNSW·IVFFlat을 직접 빌드하고 Recall@10을 측정했다. 기본 hnsw.ef_search=40에서 Recall은 0.294였고, 2% 선택도 WHERE 필터를 걸면 반환 행이 평균 0.82건까지 무너졌다. 기대 후보 수는 ef_search × 선택도로 예측됐고, 부분 HNSW 인덱스는 Recall 0.95, B-tree 정확 검색은 Recall 1.0으로 빈틈을 메웠다. m·ef_construction·maintenance_work_mem 빌드 병목, /dev/shm 병렬 빌드 함정, pgvector 0.8~1.0 iterative_scan 설정과 1.0 업그레이드 주의사항까지 정리했다."
cards: [assets/2026-12-18_pgvector-hnsw-ivfflat-tuning/01.png, assets/2026-12-18_pgvector-hnsw-ivfflat-tuning/02.png, assets/2026-12-18_pgvector-hnsw-ivfflat-tuning/03.png, assets/2026-12-18_pgvector-hnsw-ivfflat-tuning/04.png, assets/2026-12-18_pgvector-hnsw-ivfflat-tuning/05.png]
source: 2026-12-18_pgvector-hnsw-ivfflat-tuning-연구노트.md
---

> **실측 랩 노트 · PostgreSQL 16.2 + pgvector 0.6.2 · 60,000 벡터 × 128차원 · cosine**
> 실험: 합성 데이터 60,000건 × 128차원(64개 클러스터), 쿼리 100개, 전수 계산한 정답 top-10 대비 **Recall@10**. 빌드는 별도 표기가 없으면 단일 워커(`max_parallel_maintenance_workers=0`), 지연은 워밍업 후 100회 중앙값/p95다.
> 근거: pgvector README v0.6.2 / v0.8.0 / v1.0.0, CHANGELOG, v1.0.0 소스(`hnsw.c`, `hnsw.h`, `ivfflat.c`)의 GUC 기본값, 직접 실행한 `EXPLAIN (ANALYZE, BUFFERS)`.
> **필명**: 미니데이터 (`minidata`). 이 노트는 특정 회사 환경의 자료가 아니라 공개 버전의 pgvector를 같은 조건에서 직접 만져 본 기록이다.
> **주의**: `iterative_scan`은 0.8.0에서 들어온 기능이라 실험에 쓴 0.6.2에는 없다. 실측은 0.6.2 기준, `iterative_scan` 설계 부분은 0.8~1.0 문서·소스 기준으로 구분해 적었다. 1.0.0은 2026-12-08에 나왔고 HNSW iterative scan을 **기본 켜짐**으로 바꿨다.

---

## 1. 문제 상황과 가설

pgvector를 운영 DB에 붙이면 한 주 안에 반드시 세 가지 질문이 올라온다.

1. **"인덱스 만들기 전에는 같은 질문에 늘 같은 문서가 나왔는데, 인덱스 만든 뒤로 답이 조금씩 바뀐다."**
   당연하다. HNSW·IVFFlat은 근사(ANN) 인덱스이고, pgvector 문서도 "일반 인덱스와 달리 근사 인덱스를 붙이면 쿼리 결과가 달라진다"고 먼저 적어 둔다. 문제는 *얼마나* 달라지느냐다.
2. **"`WHERE tenant_id = ?`를 붙이면 `LIMIT 10`인데 결과가 1~2건만 나온다."**
   필터가 인덱스 안에서 적용되는 게 아니라 인덱스가 돌려준 뒤에 적용되기 때문이다. 공식 README(v0.8.0)은 예시로 "선택도 10% 조건이면 `ef_search=40`에서 평균 4행만 맞는다"고 쓴다.
3. **"HNSW 인덱스 빌드가 밤새 걸리거나, 컨테이너에서 shared memory 에러로 죽는다."**
   `maintenance_work_mem`에 그래프가 안 들어가면 빌드가 디스크로 내려가며 몇 배 느려진다. 병렬 빌드는 `/dev/shm` 크기에도 걸린다.

이 노트에서는 세 가지 가설을 세워 직접 측정했다.

- **H1 — 기본값은 "목표 Recall"이 아니라 출발점이다.** `hnsw.ef_search=40`(기본), `ivfflat.probes=1`(0.6.2 기본)은 `LIMIT 10`과 `LIMIT 50`을 모두 커버하지 못한다. Recall은 `ef_search`에 대해 천천히(로그에 가깝게) 오르고, 지연은 거의 선형으로 오른다.
- **H2 — 필터가 붙으면 후보 수가 선택도만큼 곱해져 줄어든다.** HNSW가 `ef_search`개의 가까운 후보를 돌려주고 그 뒤 WHERE를 거르면 기대 매칭 수는 `ef_search × 선택도`다. 2% 필터 × `ef_search=40` = **0.8건**.
- **H3 — 빌드 시간은 그래프 메모리 적재 여부로 갈린다.** `maintenance_work_mem`이 부족하면 NOTICE를 찍고 급격히 느려지며, 그 임계점은 튜플 수로 바로 드러난다.

### 1.1 실험 설계

실제 서비스 임베딩 분포를 흉내 내기 위해 **클러스터 구조**를 가진 합성 데이터를 만들었다. 균일 랜덤 벡터는 ANN이 너무 쉽게/또는 비현실적으로 어렵게 풀리기 때문이다.

| 항목 | 값 |
|---|---|
| 엔진 | PostgreSQL 16.2, pgvector 0.6.2 |
| 차원 / 거리 | `vector(128)`, cosine (`<=>`) |
| 데이터 | 60,000건. 64개 클러스터 중심(디리클레 0.6 가중치) + 가우시안 노이즈 σ=0.35, L2 정규화 |
| 필터 컬럼 | `tenant_id` — 선택도 스펙트럼 50% / 20% / 10% / 5% / 2% / 0.5% (그 외 19개 값 0.65% 내외) |
| 쿼리 | 같은 분포에서 새로 뽑은 100개 |
| 정답(Ground Truth) | DB에서 꺼낸 벡터 그대로 numpy 전수 cosine top-10. 필터 조건별로도 각각 계산 |
| 지표 | Recall@10 = \|근사 top-10 ∩ 정답 top-10\| / 10 (100쿼리 평균), 지연 median / p95 (ms) |
| 호스트 | 4 vCPU, `shared_buffers=512MB`, `maintenance_work_mem=512MB`(별도 표기 제외), `/dev/shm` 64MB |

> 규모에 대한 단서: 6만 건에서 인덱스 없는 정확 검색(Seq Scan + top-N Sort)은 **21.1ms**였다. "인덱스가 필요하다"는 규모는 이보다 훨씬 위다. 이 랩의 목적은 속도 자랑이 아니라 **Recall과 파라미터의 관계를 같은 조건에서 재는 것**이다.

---

## 2. 내부 동작 원리

### 2.1 HNSW — 다층 그래프와 후보 큐

HNSW(Hierarchical Navigable Small World)는 벡터를 정점으로 둔 **다층 그래프**다. 아래 세 가지를 알면 파라미터가 어디에 작용하는지 보인다.

- **레이어 구조**: 0층은 모든 벡터가 있고, 위층으로 갈수록 정점이 기하급수적으로 적어진다. 노드의 최상위 레이어는 `1 / ln(m)`을 스케일로 한 지수분포로 정해진다(pgvector 소스의 `HnswGetMl(m) = 1 / log(m)`). 검색은 최상위의 진입점에서 greedy하게 내려오며 가까워지고, 0층에서 후보 큐(beam)로 주변을 넓힌다.
- **`m` (기본 16)**: 레이어당 최대 연결 수다. pgvector는 0층에서만 `2m`을 허용한다(`HnswGetLayerM(m, layer) = layer == 0 ? m * 2 : m`). 연결이 많으면 이웃 탐색이 촘촘해져 Recall이 오르지만 인덱스 크기와 빌드·쓰기 비용이 커진다.
- **`ef_construction` (기본 64)**: 인덱스를 만들 때 새 노드를 끼워 넣으면서 유지하는 동적 후보 리스트의 크기. 크면 좋은 이웃을 고를 확률이 높아져 *그래프 품질*이 좋아진다. 대가는 빌드 시간과 메모리.
- **`ef_search` (기본 40, 범위 1~1000)**: 질의 시 0층에서 유지하는 후보 리스트 크기. 공식 문서는 "`ef_search`를 최소 `LIMIT`의 2배로 두라"고 권한다. `ef_search`가 작으면 후보가 적어 Recall이 떨어지고, 크면 방문 노드와 버퍼 히트가 늘어 지연이 오른다.

한 줄 요약: **`m`·`ef_construction`은 인덱스라는 지도를 얼마나 정교하게 그릴지, `ef_search`는 검색할 때 지도에서 얼마나 넓게 둘러볼지다.** 지도가 거칠면 현장에서 아무리 둘러봐도 정답 근처를 못 찾는다(3.3 실측).

### 2.2 IVFFlat — k-means 클러스터링과 프로브

IVFFlat(Inverted File Flat)은 벡터 공간을 `lists`개의 셀로 나눈다.

1. **빌드**: 데이터를 k-means로 `lists`개 클러스터로 나누고, 각 클러스터의 중심(centroid)과 그에 배정된 벡터의 리스트(포스팅 리스트)를 저장한다.
2. **검색**: 쿼리 벡터와 가까운 centroid부터 `probes`개 리스트만 열어 그 안의 벡터를 전부 거리 계산한다.
3. **중요한 특성 두 가지**:
   - **빌드 시점에 데이터가 있어야 한다.** 학습할 벡터가 없으면 리스트가 비어 결과가 안 나온다. 공식 권장 `lists`는 100만 행 이하에서 `rows / 1000`, 그 이상은 `sqrt(rows)`, `probes` 시작점은 `sqrt(lists)`다.
   - **centroid는 빌드 후 고정된다.** 나중에 들어온 벡터는 가장 가까운 리스트에 배정될 뿐, centroid를 다시 옮기지 않는다. 분포가 크게 바뀌면 Recall이 서서히 내려가므로 `REINDEX`로 재학습해야 한다.
4. `probes`를 `lists`와 같게 두면 사실상 전수 검색이 되어 Recall 1.0이 된다(플래너가 이 경우 인덱스를 피한다고 문서에 적혀 있다).

기본값은 버전마다 다르다. **0.6.2의 `ivfflat.probes` 기본은 1**이다. **1.0.0부터는 -1이 기본이고 이는 `sqrt(lists)`를 뜻한다**(예: `lists=100`이면 10). 업그레이드만 해도 기본 Recall이 달라지는 이유다.

### 2.3 WHERE 필터는 인덱스 "뒤"에 붙는다

필터 Recall 급락의 원인은 간단하다. PostgreSQL의 실행기는 `<->`(또는 `<=>`) 정렬로 인덱스 스캔을 먼저 돌리고, 튜플이 올라올 때마다 `Filter: (tenant_id = ...)`를 적용해 버린다. `LIMIT 10`은 **필터를 통과한 행**이 10건 쌓여야 멈춘다.

- **HNSW**: 인덱스가 돌려주는 후보는 `ef_search`개(정확히는 후보 큐에서 뽑힌 가장 가까운 노드들)뿐이다. 따라서

  > **기대 반환 행 수 ≈ ef_search × 선택도** (선택도가 크면 LIMIT에서 잘림)

  `ef_search=40`, 선택도 2%면 0.8건. LIMIT 10은커녕 1건도 안 나오는 쿼리가 절반 이상이다.
- **IVFFlat**: `probes`개 리스트를 *전부* 스캔하므로 후보 수는 `probes × (행 수 / lists)`다. `lists=100`, `probes=10`, 60,000행이면 6,000개 후보를 보고 그 안에서 필터를 적용한다. HNSW보다 반환 행 수는 잘 채워지지만, *엉뚱한 리스트에 있는 진짜 최근접*을 놓치기 때문에 Recall은 여전히 낮다.

### 2.4 pgvector 0.8의 iterative scan, 그리고 1.0의 기본값 변화

- **0.8.0 (2024-10-30) — iterative index scan 추가**: 필터 때문에 결과가 부족하면, **충분한 결과가 나올 때까지(또는 `hnsw.max_scan_tuples`, `ivfflat.max_probes`에 닿을 때까지) 인덱스를 더 스캔**한다.
  - `strict_order`: 결과가 거리순 그대로(정확한 정렬).
  - `relaxed_order`: 거리순에서 조금 벗어날 수 있지만 Recall이 더 좋다. 정렬을 엄격히 보장하려면 materialized CTE로 감싸 바깥에서 다시 정렬한다.
- **1.0.0 (2026-12-08)**:
  - **HNSW iterative scan이 기본 켜짐** — 소스 기본값은 `hnsw.iterative_scan = strict_order`. 0.8.x에서는 기본 `off`였다.
  - **IVFFlat 기본 `probes`가 -1(= `sqrt(lists)`)** 로 변경. 0.8까지는 1이었다.
  - 그 밖에 인덱스 비동기 I/O, 인덱스 vacuum 진행률, PostgreSQL 13/14 지원 종료 등.
  - **업그레이드 주의**: 거리 필터(`WHERE embedding <=> q < 5 ORDER BY ... LIMIT`)가 있는 쿼리는 iterative scan 기본 켜짐과 맞물려 실행기 동작 때문에 성능이 나빠질 수 있다고 1.0 README가 명시한다. materialized CTE로 거리 필터를 바깥에 두거나, DB 단위로 `hnsw.iterative_scan = off`로 되돌리라고 안내한다.

---

## 3. 실측: 60,000 × 128차원에서 벌어진 일

### 3.1 기본값의 현실 — HNSW Recall 0.294, IVFFlat 0.147

먼저 필터 없이 순수 벡터 검색을 측정했다. 비교 기준은 인덱스 없는 정확 검색이다. **Recall 1.0, median 21.1ms** (Buffers: shared hit 4286 + read 2, Execution 26.3ms로 관측된 1회차 포함).

**HNSW `m=16, ef_construction=64`** — 빌드 25.9초(단일 워커), 인덱스 48MB (힙 34MB보다 크다).

| hnsw.ef_search | Recall@10 | median ms | p95 ms |
|---|---|---|---|
| 10 | 0.128 | 0.34 | 0.56 |
| 20 | 0.215 | 0.54 | 0.80 |
| **40 (기본)** | **0.294** | **0.70** | **0.88** |
| 100 | 0.483 | 1.43 | 1.69 |
| 200 | 0.651 | 2.48 | 2.74 |
| 400 | 0.833 | 4.56 | 5.44 |

**IVFFlat `lists=100`** — 빌드 0.92초(병렬 워커 2), 인덱스 32MB.

| ivfflat.probes | Recall@10 | median ms | p95 ms |
|---|---|---|---|
| **1 (0.6.2 기본)** | **0.147** | **0.31** | **0.78** |
| 2 | 0.211 | 0.55 | 1.06 |
| 5 | 0.322 | 1.30 | 1.98 |
| 10 (0.8+ 권장 시작점 sqrt(100)) | 0.440 | 2.40 | 3.05 |
| 15 | 0.551 | 3.65 | 4.35 |
| 20 | 0.619 | 4.99 | 5.73 |
| 50 | 0.886 | 12.81 | 14.11 |
| 100 (lists 전체) | 1.000 | 25.88 | 27.31 |

**IVFFlat `lists=200`** — 빌드 0.74초, 32MB. 같은 6만 건을 두 배로 잘게 나눈 경우다.

| ivfflat.probes | Recall@10 | median ms | p95 ms |
|---|---|---|---|
| 1 | 0.065 | 0.16 | 0.35 |
| 5 | 0.216 | 0.60 | 0.92 |
| 10 | 0.334 | 1.14 | 1.45 |
| 14 (sqrt(200)≈14) | 0.393 | 1.58 | 2.15 |
| 20 | 0.481 | 2.21 | 2.62 |
| 40 | 0.634 | 4.69 | 5.31 |
| 100 | 0.889 | 11.62 | 12.53 |

이 표에서 읽을 수 있는 것:

1. **기본값은 목표 Recall이 아니다.** HNSW 기본 `ef_search=40`에서 3할(0.294), 0.6.2 IVFFlat 기본 `probes=1`에서 1.5할(0.147)이었다. "인덱스를 붙였으니 알아서 잘 찾겠지"가 가장 위험한 가정이다.
2. **HNSW가 같은 지연에서 더 높은 Recall을 준다.** `ef_search=100`(0.483, 1.43ms) vs IVFFlat `probes=10`(0.440, 2.40ms). 문서의 "HNSW가 speed-recall trade-off에서 더 좋다"는 말이 그대로 나온다. 대신 HNSW는 빌드가 26초 vs 1초, 인덱스 48MB vs 32MB로 더 비싸다.
3. **`ef_search`를 10배로 올려도 Recall은 0.294 → 0.833이다.** Recall은 `ef_search`에 비례하지 않는다. 목표 Recall(예: 0.95)이 있으면 **`ef_search`만으로 버티지 말고** 3.3절의 그래프 품질(`m`, `ef_construction`)이나 모델·차원 전략을 같이 봐야 한다.
4. **IVFFlat은 `lists`를 늘리면 같은 probes에서 Recall이 내려간다.** `lists=200`은 같은 6만 건을 리스트당 300건으로 쪼갠 것이라 `probes=10`이면 3,000건만 본다. 대신 지연이 낮다. `lists`를 키운 만큼 `probes`도 키워야 recall을 유지한다(200개에서 100 probes → 0.889, 100개에서 50 probes → 0.886).
5. **수치는 분포에 민감하다.** 이 데이터는 64개 클러스터에 노이즈 σ=0.35를 더한 합성 셋이다. 절대값을 복사하지 말고 *같은 표를 내 데이터로 다시 그려서* 파라미터를 정해야 한다.

### 3.2 `m`과 `ef_construction`: 빌드 3.8배, Recall +21%p

기본 그래프는 거칠다. 같은 데이터에서 `m=32, ef_construction=128`로 올려 빌드했다.

| 인덱스 옵션 | 빌드(단일 워커) | 크기 | Recall@10 · ef_search=40 | ef_search=200 |
|---|---|---|---|---|
| m=16, ef_construction=64 (기본) | 25.9초 | 48MB | 0.294 | 0.651 |
| m=32, ef_construction=128 | 97.5초 (3.8배) | 59MB (+23%) | 0.504 | 0.906 |

- `ef_search=40`에서 Recall이 **0.294 → 0.504(+21%p)**, `ef_search=200`에서는 **0.651 → 0.906**. 같은 Recall을 얻는 데 필요한 `ef_search`가 훨씬 작아진다.
- 그런데 m=32에서 `ef_search=40`은 1.29ms로, m=16의 `ef_search=100`(1.43ms, 0.483)보다 빨라서 Recall도 높다 — 즉 **m/ef_construction은 빌드 비용을 한 번 지불하고 질의 비용을 영구히 낮춘다**.
- 반대로 기본값을 쓰고 `ef_search`만 올리면 `ef_search=400`에서 0.833 / 4.56ms다. 목표 Recall을 만족하는 `ef_search`가 200~400을 넘어가면 그때 `m`·`ef_construction`을 올리는 순서가 합리적이다.
- **인덱스 INSERT 비용**도 기억해야 한다. HNSW는 새 행이 들어올 때마다 후보 큐(`ef_construction`)로 이웃을 찾아 넣는다. 그래프가 크고 m이 클수록 적재 속도가 느려진다. 대량 적재 후 일회성 빌드가 가능한 배치라면 `m`·`ef_construction`을 올리기 쉽고, 실시간 INSERT가 많은 테이블이면 기본값으로 시작해 질의 쪽(`ef_search`)으로 타협하는 편이 안전하다.

### 3.3 `maintenance_work_mem`과 `/dev/shm` — 빌드가 밤새 걸리는 두 함정

**함정 1: 그래프가 `maintenance_work_mem`에 안 들어가면 빌드가 4배 이상 느려진다.**

| maintenance_work_mem (단일 워커) | 빌드 시간 | NOTICE |
|---|---|---|
| 16MB | **102.8초** | `hnsw graph no longer fits into maintenance_work_mem after 13662 tuples` |
| 512MB | **23.7초** | 없음 |

- 16MB에서는 **13,662번째 튜플**에서 NOTICE가 떴다. 16MiB(16,777,216B) ÷ 13,662 ≈ **노드당 약 1.2KB**를 빌드 중에 잡아먹었다는 뜻이다. 벡터 원본은 128차원 × 4B + 헤더 ≈ 520B이므로, 이웃 리스트와 빌드용 작업 구조가 그만큼 더 있다고 보면 된다.
- 실무에서는 대략 **인덱스 예상 크기 이상으로 `maintenance_work_mem`을 잡아 주고**, 빌드 로그에서 NOTICE가 보이면 그 빌드는 버리고 메모리를 올려 다시 돌리거나 `m`·`ef_construction`을 낮추는 게 낫다. 한 번 4배로 느려지면 배포 창 안에 안 끝난다.
- `m=32` 빌드(97.5초)처럼 파라미터가 커지면 필요한 메모리도 같이 커진다. "메모리는 충분한데 왜 느리지?"의 대부분은 이 NOTICE다.
- 모니터링은 `pg_stat_progress_create_index`로 한다. HNSW는 `initializing → loading tuples`, IVFFlat은 `initializing → performing k-means → assigning tuples → loading tuples` 단계가 보인다.

**함정 2: 컨테이너의 `/dev/shm`이 작으면 병렬 HNSW 빌드가 그대로 죽는다.**

이 랩 환경은 Docker 기본값처럼 `/dev/shm`이 64MB였다. `max_parallel_maintenance_workers=2`(기본)로 HNSW를 만들자 다음 에러로 실패했다.

```text
DiskFull: could not resize shared memory segment "/PostgreSQL.2715012252" to 533761504 bytes: No space left on device
```

pgvector README도 "`maintenance_work_mem`을 올렸다면, 병렬 HNSW 빌드 에러를 피하려고 `--shm-size`를 최소 그 크기만큼 잡아라"고 적고 있다. 해결책은 둘 중 하나다.

```sql
-- 1) DB가 아니라 컨테이너/호스트를 고친다
--    docker run --shm-size=1g ...  또는 compose의 shm_size: 1gb
-- 2) 이 세션에서만 병렬 빌드를 끈다 (빌드는 느려지지만 실패하지 않는다)
SET max_parallel_maintenance_workers = 0;
CREATE INDEX CONCURRENTLY idx_items_embedding_hnsw
  ON items USING hnsw (embedding vector_cosine_ops) WITH (m = 16, ef_construction = 64);
```

재미있게도 같은 환경에서 **IVFFlat 빌드는 병렬 워커 2로 정상 완료**됐다(0.92초). HNSW 빌드가 더 많은 공유 메모리를 요구한다는 뜻이니, "IVFFlat은 되는데 HNSW는 죽는다"면 가장 먼저 `/dev/shm`을 본다.

### 3.4 WHERE 필터 실측 — ef_search 40에서 2% 필터는 평균 0.82건

이제 핵심이다. `WHERE tenant_id = :t`를 붙이고 선택도별로 Recall@10과 **반환 행 수**를 측정했다. 표의 값은 `Recall@10 / 평균 반환 행 수 / 10건 미만으로 끝난 쿼리 비율 / median ms`다.

**HNSW(m=16, ef_construction=64) + 필터**

| 선택도 | ef_search=40 (기본) | ef_search=100 | ef_search=200 | ef_search=400 |
|---|---|---|---|---|
| 50% | 0.283 / 10.00 / 0% / 0.77ms | 0.473 / 10.00 / 0% / 1.43ms | 0.638 / 10.00 / 0% / 2.63ms | 0.828 / 10.00 / 0% / 5.08ms |
| 20% | 0.242 / 7.61 / 72% / 0.73ms | 0.415 / 10.00 / 0% / 1.46ms | 0.590 / 10.00 / 0% / 2.81ms | 0.751 / 10.00 / 0% / 5.11ms |
| 10% | 0.209 / 4.09 / 100% / 0.74ms | 0.392 / 9.00 / 43% / 1.51ms | 0.575 / 10.00 / 0% / 2.98ms | 0.763 / 10.00 / 0% / 5.29ms |
| 5% | 0.169 / 2.07 / 100% / 0.72ms | 0.340 / 5.18 / 98% / 1.57ms | 0.510 / 9.07 / 38% / 2.85ms | 0.696 / 10.00 / 0% / 5.26ms |
| 2% | 0.078 / 0.82 / 100% / 0.72ms | 0.170 / 1.78 / 100% / 1.54ms | 0.329 / 3.60 / 99% / 2.92ms | 0.582 / 7.04 / 76% / 5.49ms |
| 0.5% | 0.015 / 0.15 / 100% / 0.70ms | 0.037 / 0.37 / 100% / 1.53ms | 0.078 / 0.78 / 100% / 2.88ms | 0.183 / 1.83 / 100% / 5.52ms |

**이론식 검증 — 기대 매칭 수 = ef_search × 선택도** (ef_search=40)

| 선택도 | 이론값 40 × 선택도 | 실측 평균 반환 행 수 |
|---|---|---|
| 50% | 20 → LIMIT 10에 잘림 | 10.00 |
| 20% | 8 | 7.61 |
| 10% | 4 | 4.09 |
| 5% | 2 | 2.07 |
| 2% | 0.8 | 0.82 |
| 0.5% | 0.2 | 0.15 |

이론과 실측이 거의 일치한다. **필터 Recall은 튜닝 감각의 문제가 아니라 산수의 문제다.** 2% 필터를 ef_search=40으로 쓰면 반환 행이 평균 0.82건, 쿼리 100%가 10건을 못 채운다. 10건을 채우려면 `ef_search`를 10 / 0.02 = **500** 근처로 올려야 하고, 그러면 지연이 5ms대로 올라간다. 실제로 ef_search=400에서도 평균 7.04건, 76%가 10건 미만이었다.

**IVFFlat(lists=100, probes=10) + 필터** — 리스트를 통째로 스캔하기 때문에 행 수는 채워지지만 Recall은 그대로 낮다.

| 선택도 | Recall@10 | 평균 반환 행 수 | median ms |
|---|---|---|---|
| 50% | 0.410 | 10.00 | 2.70 |
| 20% | 0.380 | 10.00 | 2.41 |
| 10% | 0.368 | 10.00 | 2.62 |
| 5% | 0.338 | 10.00 | 2.86 |
| 2% | 0.310 | 10.00 | 3.00 |
| 0.5% | 0.277 | 10.00 | 3.14 |

`lists=200, probes=10`도 비슷하다(0.328 → 0.153, 0.5%에서만 9.9건·4% 미달). 필터 없이 ef/probes를 고정했을 때(0.44~0.48)보다 필터를 걸면 Recall이 조금 더 내려간다 — 필터가 인덱스 스캔 범위를 넓혀 주지 않기 때문이다.

### 3.5 해결 1 — 부분 HNSW 인덱스 (2% 테넌트에서 Recall 0.078 → 0.952)

필터 값의 종류가 적다면(테넌트 몇 개, 카테고리 몇 개) **부분 인덱스**가 가장 깔끔한 해법이다. 공식 문서도 권장하는 방법이다.

```sql
CREATE INDEX idx_items_tenant4_hnsw
  ON items USING hnsw (embedding vector_cosine_ops)
  WHERE tenant_id = 4;
```

실측 결과(선택도 2%, 1,200행):

| 방식 | 빌드 | 크기 | Recall@10 | median ms | 10건 미만 |
|---|---|---|---|---|---|
| 전체 HNSW + 필터 (ef_search=40) | — | 48MB(전체) | 0.078 | 0.72 | 100% |
| **부분 HNSW** (ef_search=40) | **0.19초** | **984kB** | **0.952** | **0.28** | 0% |
| 부분 HNSW (ef_search=100) | — | — | 0.998 | 0.42 | 0% |

- 전체 인덱스에 필터를 걸던 Recall 0.078이 **0.952**로 뛰고, 지연은 0.72ms → 0.28ms로 오히려 줄었다. 인덱스 크기도 48MB → 984kB다.
- 이유는 실행계획에 `Filter:` 노드가 **사라지기** 때문이다. 부분 인덱스는 애초에 해당 테넌트 벡터만 그래프에 넣었으므로 후보 큐 전체가 조건을 만족한다.
- 단점: 테넌트마다 인덱스를 따로 만들면 DDL·유지비용이 늘어난다. **상위 핫 테넌트 몇 개**에만 적용하고 나머지는 다른 전략을 쓰는 게 현실적이다.

### 3.6 해결 2 — B-tree 정확 검색 (5% 이하에서 Recall 1.0, 1.4ms)

필터 값이 아주 많거나 선택도가 낮다면 **벡터 인덱스를 아예 거치지 않고, 필터 컬럼 B-tree로 후보를 줄인 뒤 정확 거리 정렬**하는 편이 더 낫다. Recall은 100%다.

```sql
CREATE INDEX idx_items_tenant ON items (tenant_id);

-- 플래너가 Bitmap Index Scan → Bitmap Heap Scan → top-N Sort(거리) 순으로 실행
SELECT id
FROM items
WHERE tenant_id = 4
ORDER BY embedding <=> $1::vector
LIMIT 10;
```

실측(B-tree만 있고 벡터 인덱스가 없는 상태):

| 선택도(행 수) | Recall@10 | median ms | p95 ms | 실제 계획 |
|---|---|---|---|---|
| 5% (3,000행) | **1.000** | 1.40 | 1.56 | Bitmap Index Scan on idx_tenant → Sort top-N |
| 2% (1,200행) | **1.000** | 0.56 | 0.62 | 같은 형태, Heap Blocks exact 1054, shared hit 1057 |
| 0.5% (300행) | **1.000** | 0.16 | 0.19 | 같은 형태, shared hit 294 |

- 선택도 5%까지는 B-tree 정확 검색이 1.4ms 이하로, 부분 인덱스·전체 HNSW보다 빠르고 Recall도 완벽하다.
- 당연히 선택도가 커지면 후보 행 수에 비례해 느려진다(위 표에서 300행 0.16ms → 1,200행 0.56ms → 3,000행 1.40ms로 거의 선형). **10% 이상에서는 벡터 인덱스·파티션·iterative scan으로 넘어가는 기준선**을 내 데이터에서 측정해 두는 게 좋다.
- 실무 팁: `WHERE` 컬럼이 여러 개면 복합 B-tree(`CREATE INDEX ON items (location_id, category_id)`)로 후보를 더 좁힐 수 있다(공식 문서 권장). 거리 조건은 4.3절처럼 materialized CTE 바깥으로 뺀다.

### 3.7 EXPLAIN (ANALYZE, BUFFERS) — 실제 실행계획을 읽는 법

도구 출력에서 질문의 답을 찾는 순서는 이렇다. **(a) `Index Scan using ... on items`인지 `Seq Scan`인지 → (b) `Filter:`와 `Rows Removed by Filter:` → (c) `actual rows`가 LIMIT와 같은지 → (d) `Buffers: shared hit`와 `Execution Time`.** 긴 벡터 리터럴은 가려서 옮겼다.

**HNSW, 필터 없음 — 0.678ms**
```text
Limit  (cost=36.60..39.58 rows=10 width=12) (actual time=0.654..0.666 rows=10 loops=1)
  Buffers: shared hit=1422
  -> Index Scan using idx_hnsw on items (cost=36.60..17938.60 rows=60000 width=12)
       Order By: (embedding <=> '[...]'::vector)
       Buffers: shared hit=1422
Execution Time: 0.678 ms
```

**HNSW + `WHERE tenant_id = 4` (2%), ef_search=40 — 빠르지만 1건**
```text
Limit  (cost=36.60..183.60 rows=10 width=12) (actual time=0.492..0.515 rows=1 loops=1)
  -> Index Scan using idx_hnsw on items (actual time=0.491..0.514 rows=1 loops=1)
       Order By: (embedding <=> '[...]'::vector)
       Filter: (tenant_id = 4)
       Rows Removed by Filter: 39
       Buffers: shared hit=1452
Execution Time: 0.523 ms
```
`Rows Removed by Filter: 39` — HNSW 후보 40개(ef_search)를 꺼내 39개가 필터에 탈락하고 1개만 남았다는 뜻이다. 같은 쿼리를 ef_search=400으로 올리면 `rows=9`, `Rows Removed by Filter: 391`, `shared hit=10679`, **Execution 5.312ms**가 된다. 후보 400개를 보느라 버퍼 히트가 7배 넘게 늘고도 10건을 못 채운다.

**IVFFlat, 필터 없음 / 필터 있음**
```text
Limit  (cost=1060.00..1062.39 rows=10 width=12) (actual time=2.599..2.608 rows=10 loops=1)
  Buffers: shared hit=537
  -> Index Scan using idx_ivf100 on items (cost=1060.00..15394.00 rows=60000 width=12)
       Order By: (embedding <=> '[...]'::vector)
       Buffers: shared hit=537
Execution Time: 2.624 ms
```
```text
Limit  (cost=1060.00..1179.14 rows=10 width=12) (actual time=6.452..7.527 rows=10 loops=1)
  -> Index Scan using idx_ivf100 on items (actual time=6.451..7.524 rows=10 loops=1)
       Order By: (embedding <=> '[...]'::vector)
       Filter: (tenant_id = 4)
       Rows Removed by Filter: 1085
       Buffers: shared hit=1622
Execution Time: 7.545 ms
```
프로브한 리스트에서 **1,085건을 버리고** 10건을 건졌다. 같은 10건이라도 그 10건이 "정답 10건"인지는 보장되지 않는다(3.4절 Recall 0.31).

**부분 HNSW (tenant 4) ef_search=40 — `Filter:` 노드가 없다**
```text
Limit  (cost=28.48..63.63 rows=10 width=12) (actual time=0.371..0.391 rows=10 loops=1)
  Buffers: shared hit=806
  -> Index Scan using idx_partial on items (actual time=0.370..0.389 rows=10 loops=1)
       Order By: (embedding <=> '[...]'::vector)
       Buffers: shared hit=806
Execution Time: 0.416 ms
```

**B-tree 정확 검색 (tenant 4) — Bitmap Index Scan → top-N Sort**
```text
Limit  (cost=2613.49..2613.52 rows=10 width=12) (actual time=0.984..0.985 rows=10 loops=1)
  -> Sort (cost=2613.49..2616.33 rows=1134 width=12) (actual time=0.983..0.984 rows=10 loops=1)
       Sort Key: ((embedding <=> '[...]'::vector))
       Sort Method: top-N heapsort  Memory: 25kB
       -> Bitmap Heap Scan on items (actual time=0.145..0.902 rows=1200 loops=1)
            Recheck Cond: (tenant_id = 4)
            Heap Blocks: exact=1054
            -> Bitmap Index Scan on idx_tenant (rows=1200 loops=1)
Execution Time: 0.994 ms
```

**정확 검색(인덱스 없음) — 비교 기준**
```text
Limit  (cost=6334.58..6334.60 rows=10 width=12) (actual time=26.211..26.215 rows=10 loops=1)
  -> Sort (actual time=26.202..26.204 rows=10 loops=1)
       Sort Method: top-N heapsort  Memory: 25kB
       -> Seq Scan on items (actual time=0.008..22.361 rows=60000 loops=1)
Execution Time: 26.285 ms
```

**읽는 법 정리**
- `Rows Removed by Filter`가 크다 = 필터가 인덱스 밖에서 일하는 중. HNSW는 후보가 `ef_search`로 상한이 걸려 있어 이 숫자가 `ef_search`를 넘을 수 없다.
- `actual rows`가 `LIMIT`보다 작다 = 후보가 바닥났다. 이 경우 `ef_search` 상향, 부분 인덱스, B-tree 정확 검색, iterative scan 중 하나를 골라야 한다.
- `Buffers: shared hit`가 `ef_search` 상향과 함께 수천 단위로 뛴다 = 메모리 I/O가 병목이 되기 시작한 신호. 지연 p95를 같이 보라.

---

## 4. iterative_scan 실무 설계 (pgvector 0.8 ~ 1.0)

> 아래는 0.6.2 랩 환경에는 없는 기능이라 **문서·소스 기준 설계**다. 측정값이 아닌 부분은 근거를 함께 적었다.

### 4.1 동작 원리

0.8.0의 공식 설명은 이렇다. "근사 인덱스에서 필터가 붙은 쿼리는 인덱스 스캔 *뒤에* 필터가 적용되므로 결과가 적을 수 있다. iterative index scan을 켜면 충분한 결과가 나올 때까지(또는 `hnsw.max_scan_tuples`, `ivfflat.max_probes`에 도달할 때까지) 자동으로 인덱스를 더 스캔한다."

- **HNSW**: 첫 후보 큐(`ef_search`)로 결과가 부족하면 그래프를 이어서 더 탐색하며 후보를 채운다. 상한은 `hnsw.max_scan_tuples`(기본 20,000, 근사치이며 첫 스캔에는 영향 없음)와 `work_mem × hnsw.scan_mem_multiplier`(기본 1). `max_scan_tuples`를 올려도 Recall이 안 오르면 `scan_mem_multiplier`를 올리라고 문서에 적혀 있다.
- **IVFFlat**: 프로브한 리스트에서 결과가 부족하면 다음 리스트로 프로브를 이어 간다. 상한은 `ivfflat.max_probes`(이 값이 `ivfflat.probes`보다 작으면 `probes`가 적용됨).
- **정렬 모드**:
  - `strict_order` — 결과가 거리순 그대로. 가장 예측 가능한 대신 더 느릴 수 있다.
  - `relaxed_order` — 거리순에서 조금 벗어나는 대신 Recall이 더 좋다. 화면에 보여 줄 때 순서가 중요하면 materialized CTE로 감싸 바깥에서 다시 정렬한다. (IVFFlat은 `relaxed_order`만 지원)
- **버전 기본값 (v1.0.0 소스 확인)**:
  - `hnsw.iterative_scan` — 0.8.x까지 `off`, **1.0.0부터 `strict_order`** (기본 켜짐)
  - `ivfflat.iterative_scan` — **1.0.0에서도 `off`** (원하면 명시적으로 켠다)
  - `ivfflat.probes` — 0.6.2~0.8은 `1`, **1.0.0부터 `-1`(=`sqrt(lists)`)**
  - `hnsw.max_scan_tuples = 20000`, `hnsw.scan_mem_multiplier = 1`, `hnsw.ef_search = 40` (0.6.2~1.0 동일)

### 4.2 설정값 요약

| GUC | 기본값 (0.6.2 / 0.8.x) | 기본값 (1.0.0) | 실무 출발점 |
|---|---|---|---|
| `hnsw.ef_search` | 40 (범위 1~1000) | 40 | `LIMIT×2` 이상, 목표 Recall 만족하는 값으로 쿼리별 `SET LOCAL` |
| `hnsw.iterative_scan` | 없음 / `off` | **`strict_order`** | 필터 쿼리 있으면 `strict_order` 또는 `relaxed_order`+재정렬 |
| `hnsw.max_scan_tuples` | 없음 / 20000 | 20000 | 필터가 희소하면 상향(단, p99 확인) |
| `hnsw.scan_mem_multiplier` | 없음 / 1 | 1 | `max_scan_tuples`로도 Recall 부족할 때 2~4 |
| `ivfflat.probes` | 1 | -1 (`sqrt(lists)`) | `sqrt(lists)` 이상에서 측정으로 |
| `ivfflat.iterative_scan` | 없음 / `off` | `off` | 필요 시 `relaxed_order` |
| `ivfflat.max_probes` | 없음 | max lists | 예: 100 (프로브 상한 제한) |

모두 세션/트랜잭션 GUC(`PGC_USERSET`)라 `SET LOCAL`로 쿼리 단위 제어가 된다. 1.0은 `EXPLAIN (SETTINGS)` 출력에 이 GUC들이 함께 찍히므로 어떤 파라미터로 실행됐는지 계획에서 바로 확인할 수 있다.

### 4.3 패턴별 SQL

**① HNSW + 필터, 거리순을 그대로 보여 줄 때 (strict_order)**
```sql
BEGIN;
SET LOCAL hnsw.iterative_scan = strict_order;
SET LOCAL hnsw.ef_search = 100;
SET LOCAL hnsw.max_scan_tuples = 20000;  -- 기본값. 희소 필터면 상향
SELECT id, title
FROM items
WHERE tenant_id = 4
ORDER BY embedding <=> $1::vector
LIMIT 10;
COMMIT;
```

**② HNSW + 필터, Recall을 우선할 때 (relaxed_order + 바깥 재정렬)**
```sql
BEGIN;
SET LOCAL hnsw.iterative_scan = relaxed_order;
SET LOCAL hnsw.ef_search = 100;
WITH relaxed_results AS MATERIALIZED (
  SELECT id, embedding <=> $1::vector AS distance
  FROM items
  WHERE tenant_id = 4
  ORDER BY distance
  LIMIT 10
)
SELECT id, distance
FROM relaxed_results
ORDER BY distance;
COMMIT;
```

**③ 거리 임계값 필터 — CTE 바깥에서 거리 조건**
```sql
-- 1.0에서 iterative scan이 기본 켜진 뒤 거리 필터가 느려졌다면 이 형태로
WITH nearest_items AS MATERIALIZED (
  SELECT id, embedding <=> $1::vector AS distance
  FROM items
  -- 다른 WHERE 조건은 여기 안에
  ORDER BY distance
  LIMIT 10
)
SELECT id, distance
FROM nearest_items
WHERE distance < 0.35
ORDER BY distance;
```

**④ IVFFlat + 필터**
```sql
BEGIN;
SET LOCAL ivfflat.iterative_scan = relaxed_order;
SET LOCAL ivfflat.probes = 10;       -- 출발점 sqrt(lists)
SET LOCAL ivfflat.max_probes = 100;  -- 이 값을 넘겨서는 더 프로브하지 않는다
SELECT id
FROM items
WHERE tenant_id = 4
ORDER BY embedding <=> $1::vector
LIMIT 10;
COMMIT;
```

**⑤ 1.0 업그레이드 전 점검**
```sql
-- 1.0에서 기본값 확인
SHOW hnsw.iterative_scan;       -- strict_order
SHOW ivfflat.probes;            -- -1 (sqrt(lists))
SHOW ivfflat.iterative_scan;    -- off
SHOW hnsw.max_scan_tuples;      -- 20000
SHOW hnsw.scan_mem_multiplier;  -- 1

-- 거리 필터 쿼리를 그대로 둘 경우: DB 단위로 예전 동작 고정
ALTER DATABASE mydb SET hnsw.iterative_scan = off;
-- 예전 기본 probes(1)로 되돌리려면
ALTER DATABASE mydb SET ivfflat.probes = 1;
```
- 1.0 README는 거리 필터 쿼리(`WHERE embedding <=> q < 5 ORDER BY ... LIMIT`)가 iterative scan 기본 켜짐과 만나면 실행기 때문에 오히려 느려질 수 있다고 경고한다. 업그레이드 전에 ③ 형태로 고치거나 `hnsw.iterative_scan=off`로 고정한다.
- IVFFlat 기본 `probes`가 `sqrt(lists)`로 바뀐 것은 대체로 반가운 변화(Recall 상승)지만, 지연이 민감한 서비스라면 기본값 하나로 p95가 오를 수 있다. 업그레이드 후 반드시 같은 쿼리로 전후 비교를 남긴다.

### 4.4 전략 선택 가이드 — 같은 표를 내 데이터로 그린 뒤 결정한다

| 필터 상황 | 1순위 | 2순위 / 비고 |
|---|---|---|
| 선택도 대략 5% 이하 (희소 테넌트, 특정 문서 ID) | **B-tree 정확 검색** (Recall 1.0, 실측 0.16~1.40ms) | 필요하면 그 값만 부분 HNSW 인덱스 |
| 필터 값 종류가 적고(핫 테넌트 소수) 각 값 비중 큼 | **값별 부분 HNSW 인덱스** (Recall 0.95@ef40, 0.28ms) | 파티션 + 파티션별 벡터 인덱스 |
| 필터 값이 많고 선택도 중간(2~20%) | **pgvector 0.8+ `hnsw.iterative_scan`**(strict/relaxed) | `ef_search` 상향, `probes` 상향, 파티션 |
| 필터 선택도가 큼(20% 이상) 또는 필터 없음 | 전체 HNSW + `ef_search` 목표 Recall값 | `m`·`ef_construction` 상향, `halfvec`/양자화로 크기 절감 |
| 거리 임계값 필터 | materialized CTE로 바깥 조건 | 필요 시 `hnsw.iterative_scan=off` 고정 |
| 필터 값이 하나도 없고 테이블이 작음 | 정확 검색(Seq Scan) | 실측 6만건 21ms. 인덱스 유지비보다 나을 수 있음 |

핵심 원칙: **필터를 인덱스 밖으로 옮길 수 있으면 옮기고(부분 인덱스·파티션·B-tree), 못 옮기면 iterative scan으로 "부족한 후보를 더 스캔"하게 하되 `max_scan_tuples`로 지연 상한을 건다.** 어느 쪽이든 전제는 내 데이터에서 recall/latency 표를 재는 것이다.

---

## 5. 운영 체크리스트

**설계 전 (측정)**
- [ ] 목표 Recall@10(예: ≥0.95)과 p95 지연 SLA를 먼저 숫자로 정한다.
- [ ] 대표 쿼리 100개로 **정확 검색 top-10을 정답으로 저장**하고, 인덱스·파라미터별 Recall 표를 만든다.
- [ ] 필터 컬럼의 선택도 분포를 뽑는다(가장 흔한 값, 가장 희소한 값, 비중 상위 몇 개).
- [ ] `SELECT version(), extversion FROM pg_extension WHERE extname='vector';`로 pgvector 버전을 확인한다. **0.8 미만이면 필터 해결 전략이 달라지고, 1.0은 HNSW iterative scan이 기본 켜짐**이다.

**인덱스 생성**
- [ ] IVFFlat은 데이터를 먼저 적재한 뒤 만든다. `lists` 시작점은 100만 행 이하 `rows/1000`, 그 이상 `sqrt(rows)`.
- [ ] HNSW는 대량 적재 후 만들고, `maintenance_work_mem`을 예상 인덱스 크기 이상으로 잡는다.
- [ ] 빌드 로그에서 `NOTICE: hnsw graph no longer fits into maintenance_work_mem`를 확인한다. 보이면 그 빌드는 시간만 버린 것 — 메모리를 올리거나 `m`·`ef_construction`을 낮춘다.
- [ ] 병렬 빌드가 컨테이너에서 `could not resize shared memory segment ... No space left on device`로 죽으면 `/dev/shm`을 키우거나 `SET max_parallel_maintenance_workers = 0`.
- [ ] 운영에서는 `CREATE INDEX CONCURRENTLY`, 인덱스 생성 진행률은 `pg_stat_progress_create_index`로 본다.
- [ ] 빌드 후 `ANALYZE items`. (HNSW는 빈 테이블에도 만들 수 있지만 IVFFlat은 빈 테이블이면 못 쓴다)

**질의 파라미터**
- [ ] `hnsw.ef_search`는 기본 40을 그대로 두지 않는다. 최소 `LIMIT×2`(공식 권장)에서 시작해 목표 Recall에 닿는 값으로 쿼리별 `SET LOCAL`.
- [ ] `ef_search`를 크게 올려도 부족하면 `m=32, ef_construction=128` 같은 상향을 검토한다(실측: 빌드 3.8배, 인덱스 +23%, ef40 Recall 0.294→0.504).
- [ ] IVFFlat은 `probes`를 `sqrt(lists)`에서 시작해 표를 보고 결정한다. 1.0이면 기본 `-1`이 `sqrt(lists)`임을 기억한다.
- [ ] 필터 쿼리는 선택도별로 4.4절 표처럼 분기한다: B-tree 정확 검색 / 부분 HNSW / iterative scan / 파티션.
- [ ] 0.8+이면 `hnsw.iterative_scan`(strict_order 또는 relaxed_order+바깥 재정렬), `hnsw.max_scan_tuples`로 p99 상한을 건다. IVFFlat은 `ivfflat.iterative_scan = relaxed_order` + `ivfflat.max_probes`.
- [ ] 1.0 업그레이드 전: 거리 필터 쿼리를 materialized CTE로 바꾸거나 `ALTER DATABASE ... SET hnsw.iterative_scan = off`; IVFFlat 기본 `probes` 변경에 따른 지연 변화 측정.

**모니터링·유지보수**
- [ ] 배포 전후로 같은 100쿼리 Recall을 다시 잰다. `SET LOCAL enable_indexscan=off; SET LOCAL enable_bitmapscan=off;`로 정확 검색을 만든 뒤 교집합을 센다.
- [ ] `EXPLAIN (ANALYZE, BUFFERS)`(1.0은 `EXPLAIN (ANALYZE, BUFFERS, SETTINGS)`)에서 `Rows Removed by Filter`, `actual rows`, `shared hit`를 본다.
- [ ] IVFFlat은 분포가 바뀌면 Recall이 서서히 내려간다 — 정기적으로 Recall을 재측정하고 필요하면 `REINDEX`.
- [ ] HNSW는 INSERT·UPDATE·DELETE가 많으면 vacuum이 느려질 수 있다(문서: 먼저 `REINDEX INDEX CONCURRENTLY` 후 `VACUUM`).
- [ ] `halfvec`·바이너리 양자화로 작업 집합을 줄일 여지가 있는지 검토한다(차원 상한도 `vector` 2,000 / `halfvec` 4,000 / `bit` 64,000).

---

## 6. 정리 — Recall은 인덱스가 아니라 파라미터와 선택도의 함수다

- 6만 × 128차원 실측에서 **기본 HNSW `ef_search=40`의 Recall@10은 0.294**, **IVFFlat `probes=1`은 0.147**이었다. 인덱스를 붙였다고 검색 품질이 자동으로 보장되지는 않는다.
- `ef_search`를 10배(40→400) 올려도 Recall은 0.833이었다. 목표 Recall이 높으면 **`m`·`ef_construction`으로 그래프 품질을 먼저 올리는 게** 질의 비용을 낮춘다(실측 m=32/efc=128: ef40에서 0.504, ef200에서 0.906).
- 필터는 인덱스 뒤에 붙는다. **기대 반환 행 수 ≈ `ef_search` × 선택도**가 이론과 실측 모두에서 맞았다(2% × 40 = 0.82건). 필터가 있는 쿼리는 선택도로 분기해 **B-tree 정확 검색(≤5%, Recall 1.0) · 부분 HNSW(핫 값, Recall 0.95) · 파티션 · iterative scan** 중에서 고른다.
- 빌드의 두 함정: `maintenance_work_mem` 부족은 16MB에서 13,662 튜플 만에 NOTICE를 찍고 빌드를 4.3배(102.8초 vs 23.7초) 느리게 했고, 컨테이너의 64MB `/dev/shm`은 병렬 HNSW 빌드를 `could not resize shared memory segment ... No space left on device`(DiskFull)로 죽였다. 빌드 전에 메모리와 `--shm-size`를 확인하자.
- 2026-12-08의 **pgvector 1.0.0**은 HNSW iterative scan을 기본 켜짐(`strict_order`)으로 바꿨고 IVFFlat 기본 `probes`를 `sqrt(lists)`로 바꿨다. 업그레이드 전에 거리 필터 쿼리(→ materialized CTE)와 p95를 반드시 확인하자.

핵심은 간단하다. **같은 데이터, 같은 쿼리 100개로 정확 검색 정답을 만들어 두고, 파라미터별 Recall·지연 표를 내 손으로 그려 두면** 어떤 필터가 들어와도 당황하지 않는다.

---

*추천 블로그 제목 (네이버/티스토리용)*
1. `pgvector HNSW vs IVFFlat Recall 튜닝 실측 — ef_search·probes 기본값이 3할만 맞는 이유와 WHERE 필터 iterative_scan 설계`
2. `pgvector에서 WHERE 필터가 결과를 1건으로 만드는 이유 — 부분 인덱스·B-tree 정확 검색·iterative_scan으로 해결하기`

*추천 태그*: `PostgreSQL, pgvector, HNSW, IVFFlat, 벡터검색, RAG, 인덱스튜닝, DBA, Recall, iterative_scan`

---

> 이 내용을 포함해 실무 치트시트로 정리한 전자책 시리즈도 준비해 두었습니다.
