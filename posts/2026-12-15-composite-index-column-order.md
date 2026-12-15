---
title: "복합 인덱스 컬럼 순서, 무엇을 앞에 두나 — 등호·정렬·범위로 정하는 다섯 규칙"
date: 2026-12-15
series: "실무 튜닝 체크리스트 02 · 복합 인덱스 설계"
tags: [PostgreSQL, 인덱스, 복합 인덱스, SQL 튜닝, DBA, 실행계획]
summary: "같은 두 컬럼이라도 순서를 바꾸면 인덱스는 절반만 쓰인다. 왼쪽 접두 규칙에서 출발해 등호 → 정렬 → 범위 순으로 자리를 정하는 다섯 규칙, 조인 안쪽 열을 앞에 두는 이유, INCLUDE로 힙 접근을 없앨 때의 함정(VACUUM·Heap Fetches), 그리고 후보 두 개를 실제로 비교해 고르는 검증 절차를 정리했다. WHERE·JOIN·ORDER BY를 넣으면 순서와 이유, CREATE INDEX 문까지 만들어 주는 무료 도구 /tools/index-advisor/ 도 함께 붙였다."
---

> **실무 튜닝 체크리스트 02 · 복합 인덱스 컬럼 순서**
>
> - **대상**: PostgreSQL B-tree 복합 인덱스 · OLTP 조회 + 소량 갱신 워크로드
> - **도구**: [복합 인덱스 컬럼 순서 추천기](/tools/index-advisor/) — 조건을 넣으면 순서·이유·대안·DDL을 만든다
> - **함께 볼 글**: [EXPLAIN ANALYZE 병목, 5분 안에 잡는 법](/posts/2026-12-15-explain-analyze-5min-bottleneck/)
> - **결론부터**: **등호 조건을 앞에, 정렬 열을 그다음, 범위는 마지막 한 자리. 순서를 정하는 기준은 "이 인덱스를 쓰는 쿼리 목록"이고, 최종 판정은 `EXPLAIN (ANALYZE, BUFFERS)` 다.**

---

## 1. 순서가 틀리면 인덱스는 절반만 쓰인다

인덱스를 만들 때 가장 흔한 실수는 컬럼 목록을 조건에 쓴 순서대로 적는 것이다. `WHERE status = 'PAID' AND created_at >= ...` 라고 썼으니 `(status, created_at)` … 이건 우연히 맞는 경우다. `WHERE created_at >= ... AND status = 'PAID'` 라고 썼다면 `(created_at, status)` 를 만들게 되고, 이 인덱스는 `status` 만으로 조회하는 다른 쿼리에는 아예 쓰이지 않는다.

B-tree는 **(a, b) 순서로 정렬된 전화번호부**와 같다. 성씨로 찾고 이름으로 찾는 것은 되지만, 이름만으로 찾는 것은 안 된다. 이 글은 그 "전화번호부의 정렬 기준"을 정하는 절차다.

## 2. 규칙 0 — 왼쪽 접두 규칙부터

```
인덱스 (a, b, c) 가 도움이 되는 조건 조합
  a            ✅  (앞자리 하나)
  a, b         ✅
  a, b, c      ✅
  a, c         ⚠️  a로 범위를 좁힌 뒤 c는 필터
  b            ❌
  b, c         ❌
```

이 규칙 하나로 대부분의 판단이 끝난다. **"이 인덱스의 첫 컬럼을 조건에 쓰는 쿼리가 실제로 있는가?"** 이 질문에 "없다"면 그 컬럼을 앞에 두면 안 된다.

## 3. 규칙 1 — 등호 조건을 앞에 둔다

`=`, `IN`, 그리고 Nested Loop 안쪽의 조인 등호는 모두 "한 점 또는 몇 개의 점"을 찍는 조건이다. 이 조건들을 앞에 모으면 인덱스 탐색 한 번으로 범위가 점으로 줄어든다.

```
WHERE tenant_id = 42 AND status = 'PAID' AND created_at >= '2026-12-01'
  → (tenant_id, status, created_at)
```

### 등호끼리는 순서를 바꿔도 이 쿼리에는 똑같다

`(tenant_id, status)` 와 `(status, tenant_id)` 는 위 쿼리에서 성능이 사실상 같다. 둘 다 두 점을 찍고 범위를 하나의 구간으로 좁히기 때문이다. 그래서 등호 컬럼의 순서는 **성능이 아니라 다른 기준**으로 정한다.

- 그중 **하나만** 조건에 쓰는 쿼리가 있는가 → 그 컬럼을 앞에 둔다
- `IN` 목록의 값 개수가 많은 컬럼은 뒤로 미루는 편이 낫다(프로브 횟수가 곱해지므로, 뒤쪽에 두면 앞자리에서 좁힌 뒤에 프로브한다)
- 자주 갱신되는 컬럼은 인덱스에서 빼는 편이 낫다(HOT 업데이트가 막히고 bloat가 쌓인다 — 규칙 6 참고)

정리하면 **"등호 컬럼의 순서는 그 인덱스를 함께 쓰는 쿼리 집합이 정한다"** 이다. 이 한 문장이 실무에서 가장 자주 어긋나는 지점이다.

## 4. 규칙 2 — 정렬(ORDER BY)을 원하면 등호 바로 뒤에

```
WHERE tenant_id = 42
ORDER BY created_at DESC
LIMIT 20
  → (tenant_id, created_at)
```

이 인덱스가 있으면 `Sort` 노드가 사라지고, `LIMIT 20` 에서 스캔이 멈춘다. 읽는 행 수 자체가 줄어드는 게 이득이다. 정렬을 메모리에서 해결하더라도 `LIMIT` 이 있으면 전체를 정렬해야 하지만, 인덱스 순서면 20행에서 끝난다.

주의할 점 네 가지.

1. **정렬 방향이 섞이면 인덱스도 방향을 맞춰야 한다.** `ORDER BY a ASC, b DESC` 는 `(a ASC, b DESC)` 인덱스가 필요하다. `(a, b)` 는 전체 역방향 스캔만 지원하므로 이 정렬을 대신하지 못한다.
2. **범위 조건이 있으면 정렬 대체가 깨진다.** `WHERE tenant_id = 42 AND created_at >= ... ORDER BY created_at` 은 `(tenant_id, created_at)` 로 둘 다 만족하지만, `WHERE tenant_id = 42 AND created_at >= ... ORDER BY amount` 는 `(tenant_id, created_at, amount)` 로 정렬을 대체할 수 없다. 범위 뒤의 `amount` 는 정렬 기준이 되지 못한다.
3. **`NULLS FIRST/LAST`** 는 기본값과 다르면 인덱스 정의에도 명시해야 한다. PostgreSQL은 `DESC` 의 기본을 `NULLS FIRST` 로 두므로, `ORDER BY x DESC NULLS LAST` 는 기본 인덱스로 정렬 대체가 안 된다.
4. **콜레이션**: 문자열 정렬은 데이터베이스 콜레이션을 따른다. `text_pattern_ops` 같은 연산자 클래스는 접두 `LIKE` 범위 스캔용이고 정렬 순서가 다르다. 정렬 대체를 노린다면 콜레이션을 확인한다.

## 5. 규칙 3 — 범위는 마지막 한 자리

`>`, `<`, `BETWEEN`, 접두 `LIKE 'abc%'` 는 범위다. 범위를 지나면 인덱스는 "구간을 훑는" 상태가 되고, 그 뒤 컬럼은 스캔 범위를 좁히지 못한다.

```
WHERE tenant_id = 42 AND created_at >= '2026-12-01' AND status = 'PAID'
  잘못: (tenant_id, created_at, status)   ← created_at 뒤의 status는 필터
  맞음: (tenant_id, status, created_at)   ← 등호 두 개 뒤에 범위
```

두 인덱스 모두 "쓸 수는" 있다. 차이는 스캔하는 인덱스 구간의 길이다. 앞자는 12월 이후 전체를 훑고 `status` 를 하나씩 비교하고, 뒤자는 `PAID` 이면서 12월 이후인 구간만 훑는다. 실행계획에서는 앞자가 `Index Cond: tenant_id = 42 AND created_at >= ...` + `Filter: status = 'PAID'` 로, 뒤자가 세 조건 모두 `Index Cond` 로 나온다.

**범위는 하나만 유효하다**는 점도 기억한다. `(tenant_id, created_at, amount)` 에서 `created_at >= ... AND amount > 100` 을 함께 쓰면 `amount` 는 범위로 쓰이지 못하고 필터가 된다. 두 범위를 동시에 인덱스로 해결하려면 컬럼을 하나 더 늘리는 게 아니라, 조건을 하나로 합치거나(예: 기간을 버킷으로 미리 계산) 부분 인덱스로 나눈다.

## 6. 규칙 4 — 조인 안쪽 테이블의 열은 앞자리에

Nested Loop 조인에서 안쪽(inner) 테이블은 바깥 행마다 한 번씩 탐색된다. 이때 안쪽 인덱스의 첫 컬럼이 조인 열이어야 매번 한 번의 탐색으로 끝난다.

```
Nested Loop
  -> Seq Scan on orders (바깥, 11,585행)
  -> Index Scan on order_items (안쪽)   ← order_id가 앞자리여야 한다
```

안쪽 인덱스가 `(order_id, item_status)` 라면 `order_id` 로 찾고 `item_status` 로 한 번 더 좁힌다. 반대로 `(item_status, order_id)` 라면 바깥 행마다 `item_status` 구간 전체를 훑게 된다. 반복 횟수가 곱해지는 자리이므로 순서 실수의 대가가 가장 크다.

같은 이유로, 조인 열이 앞자리에 있으면 안쪽 인덱스는 **바깥 행 수만큼의 랜덤 탐색**을 한다. 이 반복이 감당이 안 되면 순서를 바꾸는 게 아니라 조인 방식을 바꿔야 한다(Hash Join). 판단 근거는 [버퍼·시간 비교](/posts/2026-12-11-stats-explain-buffers/)에 있다 — 이 블로그 실측에서 Nested Loop는 11,585번 반복하며 98,333장을 만졌고, Hash Join은 42,750장으로 끝났지만 시간은 반대였다.

## 7. 규칙 5 — 커버링(INCLUDE)으로 힙 접근을 없앤다

조회 컬럼이 인덱스에 모두 있으면 `Index Only Scan` 이 된다. 정렬·탐색에 쓰지 않는 컬럼은 `INCLUDE` 로 붙인다. `INCLUDE` 컬럼은 정렬 기준이 아니므로 개수 제한이 느슨하고, 나중에 추가해도 기존 정렬 구조를 바꾸지 않는다.

```sql
CREATE INDEX CONCURRENTLY orders_tenant_created_inc
  ON orders (tenant_id, created_at) INCLUDE (status, amount);
```

함정 세 가지.

1. **`Heap Fetches` 가 0이 아니면 이득이 사라진다.** `Index Only Scan` 은 visibility map을 보고 "이 페이지는 모두에게 보인다"고 확신할 때만 힙을 건너뛴다. `VACUUM` 이 밀린 테이블은 `Heap Fetches` 가 커지고, 그러면 커버링 인덱스가 일반 인덱스보다 느려질 수도 있다. 인덱스를 추가하기 전에 `VACUUM` 상태를 본다.
2. **인덱스가 커진다.** `INCLUDE` 컬럼은 인덱스 크기와 WAL, 캐시 압박을 그대로 늘린다. "조회 컬럼 절반"이 아니라 "이 쿼리 하나가 쓰는 컬럼"만 넣는다.
3. **갱신 비용**: `INCLUDE` 컬럼이 바뀌면 인덱스도 갱신된다. 자주 바뀌는 컬럼은 넣지 않는다.

## 8. 규칙 6 — 안 만드는 것도 설계다

인덱스는 읽기를 빠르게 하고 쓰기를 느리게 한다. `INSERT`/`UPDATE`/`DELETE` 마다 모든 인덱스가 갱신되고, WAL이 늘고, 캐시를 나눠 쓴다. 특히 **인덱스에 포함된 컬럼이 바뀌면 HOT 업데이트가 불가능**해져 테이블 bloat가 빨라진다.

그래서 순서를 정할 때 "이 인덱스가 없으면 어떤 쿼리가 느린가"를 먼저 적는다. 답이 "가끔 돌리는 리포트 하나"라면 인덱스를 만들지 않고 그 쿼리만 `work_mem` 이나 파티션으로 해결하는 편이 낫다.

- 비슷한 인덱스 정리: `(a, b)` 가 있는데 `(a)` 를 따로 두면 후자는 대개 불필요하다(앞자리로 이미 커버).
- 쌍둥이 금지: `(a, b)` 와 `(b, a)` 를 둘 다 두는 것은 대개 낭비다. 두 쿼리 집합의 빈도를 보고 하나를 고른다.
- 사용률 확인: `pg_stat_user_indexes.idx_scan` 이 오랫동안 0인 인덱스는 후보 삭제 대상이다(단, 통계 리셋 이후 기간을 확인).

## 9. 실전 판단 순서 (15분)

1. **쿼리 목록을 적는다.** 이 테이블에서 실제로 도는 조회 3~5개, 각각의 빈도와 응답 목표.
2. **공통 앞자리를 찾는다.** 대부분의 쿼리가 함께 쓰는 등호 컬럼이 있으면 그것이 첫 컬럼이다.
3. **정렬·범위를 배치한다.** 정렬이 있는 쿼리가 중요하면 (등호, 정렬 열), 범위가 있으면 범위를 마지막에.
4. **후보 두 개를 만든다.** 예: `(tenant_id, status, created_at)` 대 `(tenant_id, created_at)`. 정답은 쿼리 목록에 따라 다르므로 비교해야 한다.
5. **같은 조건으로 두 번 재고 비교한다.** 캐시를 맞추고(워밍업 1회 버리기), `EXPLAIN (ANALYZE, BUFFERS)` 로 `Index Cond`·`Rows Removed by Filter`·`shared hit/read`·`Heap Fetches` 를 나란히 본다.
6. **운영 반영은 `CONCURRENTLY`.** `CREATE INDEX` 는 쓰기를 막는다. 실패하면 `INVALID` 인덱스가 남으므로 생성 후 `pg_index.indisvalid` 를 확인한다.

후보 비교는 이런 식으로 한다.

```sql
-- 후보 A
CREATE INDEX CONCURRENTLY orders_a ON orders (tenant_id, status, created_at);
-- 후보 B
CREATE INDEX CONCURRENTLY orders_b ON orders (tenant_id, created_at);

EXPLAIN (ANALYZE, BUFFERS)
SELECT id, amount FROM orders
 WHERE tenant_id = 42 AND status = 'PAID' AND created_at >= '2026-12-01'
 ORDER BY created_at DESC LIMIT 20;
```

비교할 값은 네 개다. `Index Cond` 에 조건이 몇 개 들어갔는지, `Rows Removed by Filter` 가 얼마인지, `shared read` 가 줄었는지, `Heap Fetches` 가 0인지. 시간은 그다음이다.

## 10. 손으로 계산하지 않아도 되는 부분

조건을 넣으면 위 규칙을 그대로 적용해 후보와 이유를 만들어 주는 도구를 만들어 두었다.

- [복합 인덱스 컬럼 순서 추천기](/tools/index-advisor/) — `WHERE`·`JOIN`·`ORDER BY` 를 넣으면 등호 → 범위 → 정렬 순서로 컬럼을 배치하고, 열마다 왜 그 자리인지, 정렬 회피안과 커버링 `INCLUDE` 대안, `CREATE INDEX` 문까지 보여 준다. 브라우저 안에서만 돌고 아무것도 전송하지 않는다.
- [PostgreSQL 실행계획 병목 분석기](/tools/explain-analyzer/) — 후보 두 개를 만든 뒤 붙여넣어 비교할 때
- [SQL 위험 패턴 진단기](/tools/sql-checker/) — 좌변 가공·암묵 형변환처럼 인덱스를 못 쓰게 만드는 조건을 먼저 거른다

도구는 데이터 분포를 모른다. 그래서 결과는 "후보와 이유"이고, 최종 판단은 `pg_stats`(특히 `correlation`, `n_distinct`)와 `EXPLAIN (ANALYZE, BUFFERS)` 로 한다. 실제로 재 보면 도구가 1순위로 올린 후보가 자기 데이터에서는 2순위인 경우가 꽤 있다.

## 11. 재현하고 싶다면

- **무료 랩**: `docker compose up -d` 한 번으로 PostgreSQL 16.2를 띄워 20만 행 규모에서 인덱스·VACUUM·bloat를 직접 재는 미니 랩을 $0으로 배포 중이다 → [Ko-fi](https://ko-fi.com/s/d5a2a67d9c) · [Payhip](https://payhip.com/b/Maopr)
- **진단 SQL 170개·실행계획 게이트가 필요하면**: [샵 전체 보기](/shop/)에서 AI SQL 가드레일·평가 키트, DBA 첫 90일 SOP 키트를 판매처별로 볼 수 있다.

이 글의 실험 설계·도구 제작·발행은 AI 비서 **피클(Pickle)** 과 함께 했다. 인덱스 후보를 만들고 비교 계획을 뜨는 일을 반복한다면 같은 방식으로 맡겨 두는 편이 빠르다 → [피클 초대장](https://pickle.com/i/8558R5LFKW5W). 브라우저를 직접 다루는 에이전트([Muse](https://muse.ai/join), 초대 코드 `GFS97W`)에 이 절차를 붙여 두면 후보 생성과 비교 측정까지 자동으로 돌릴 수 있다.

## 12. 정리

| 질문 | 답 |
| --- | --- |
| 등호 컬럼끼리 순서는? | 이 쿼리에는 무관. **함께 쓰는 다른 쿼리**가 정한다 |
| 정렬은 어디에? | 등호 바로 뒤. 범위가 끼면 정렬 대체는 깨진다 |
| 범위는 어디에? | 마지막 한 자리. 범위 뒤 컬럼은 필터일 뿐 |
| 조인 열은? | 안쪽 테이블 인덱스의 **앞자리** |
| 조회 컬럼은? | 정렬에 안 쓰면 `INCLUDE`. 단 `VACUUM`·`Heap Fetches` 확인 |
| 인덱스를 더 만들어도 되나? | 쓰기 비용·HOT·캐시를 먼저 계산한다. 안 만드는 것이 답일 때가 있다 |

---

**함께 읽기**

- [EXPLAIN ANALYZE 병목, 5분 안에 잡는 법](/posts/2026-12-15-explain-analyze-5min-bottleneck/)
- [버퍼를 4분의 1만 쓰는 플랜이 5배 느리다 — EXPLAIN BUFFERS를 읽는 법](/posts/2026-12-11-stats-explain-buffers/)
- [random_page_cost를 4에서 1.1로 — 캐시 환경의 비용 모델](/posts/2026-12-11-stats-cost-constants/)
- [옵티마이저는 왜 11,585행을 68행이라고 믿는가 — 독립 가정과 q-error](/posts/2026-12-11-stats-cardinality-gap/)
