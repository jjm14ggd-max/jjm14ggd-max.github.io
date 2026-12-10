---
title: "EXPLAIN JSON을 q-error 지표로 바꾸는 40줄 — 플랜을 자동으로 채점하기"
date: 2026-12-11
series: "통계 시리즈 09 · 카디널리티 추정"
tags: [PostgreSQL, 실행계획, 파이썬, 자동화, DBA]
summary: "EXPLAIN (ANALYZE, FORMAT JSON)의 결과는 중첩된 dict다. 여기서 'orders를 읽는 노드'를 찾아 추정·실제 행 수를 뽑고, q-error와 조인 방식을 계산하면 플랜을 자동으로 채점할 수 있다. 이 랩의 측정 스크립트에서 실제로 쓰는 40줄과, 그 위에 얹은 단계·쿼리·반복 루프를 공개한다."
---

> **통계 시리즈 09 · 실행계획 자동 채점**
> 결과물: 5단계 × 7쿼리 × 5회 측정 → `runs.csv`(175행) · `summary.csv` · `forced_plans.csv` · `plans/*.json`(35개)
> 도구: Python 3.12 · psycopg 3.3 · 외부 파서 없음

---

## 1. 왜 JSON인가

`EXPLAIN` 텍스트를 정규식으로 긁는 방법은 깨지기 쉽다. 노드 이름·들여쓰기·커스텀 스캔이 조금만 달라져도 파싱이 무너진다. `FORMAT JSON` 은 계획을 구조화된 dict로 준다.

```sql
EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON)
SELECT count(*) FROM orders WHERE region_id = 1;
```

psycopg로 받으면 `list[dict]` 한 겹 안에 계획이 들어 있다.

```python
cur.execute("EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) " + sql)
plan = cur.fetchone()[0][0]      # dict
plan["Plan"]["Node Type"]        # 'Aggregate'
plan["Execution Time"]           # 28.08
```

## 2. 노드를 걸어 다니는 10줄

계획은 트리다. `Plans` 키에 자식이 리스트로 들어 있다. 재귀로 훑으면 된다.

```python
def walk(node: dict, out: list[dict]) -> None:
    out.append(node)
    for child in node.get("Plans", []) or []:
        walk(child, out)
```

이걸로 모든 노드를 평평한 리스트로 만들 수 있다. 그러면 "orders 테이블을 읽는 노드"를 찾을 수 있다.

```python
root = plan["Plan"]
nodes = []
walk(root, nodes)

order_scan = next(
    (n for n in nodes if n.get("Relation Name") == "orders"),
    root,
)
```

`Relation Name` 은 스캔 노드에만 있다. Seq Scan, Index Scan, Bitmap Heap Scan 모두 해당된다. 조인 노드나 Aggregate는 `None` 이므로 건너뛴다.

## 3. 지표로 바꾸는 20줄

```python
def summarize_plan(plan_json: dict) -> dict:
    root = plan_json["Plan"]
    nodes: list[dict] = []
    walk(root, nodes)
    scan = next((n for n in nodes if n.get("Relation Name") == "orders"), root)

    joins = sorted({
        n["Node Type"] for n in nodes
        if n["Node Type"].endswith("Join") or n["Node Type"] == "Nested Loop"
    })
    return {
        "plan_rows":      int(scan.get("Plan Rows", 0)),
        "actual_rows":    int(scan.get("Actual Rows", 0)),
        "root_rows":      int(root.get("Plan Rows", 0)),
        "root_actual":    int(root.get("Actual Rows", 0)),
        "join_types":     "+".join(joins) or "none",
        "planning_ms":    round(plan_json.get("Planning Time", 0.0), 3),
        "exec_ms":        round(plan_json.get("Execution Time", 0.0), 3),
        "buffers_hit":    int(root.get("Shared Hit Blocks", 0)),
        "buffers_read":   int(root.get("Shared Read Blocks", 0)),
        "temp_written":   int(root.get("Temp Written Blocks", 0) or 0),
    }
```

여기서 조심할 점 두 가지.

**(1) `Nested Loop` 는 `"Join"` 이라는 글자를 포함하지 않는다.** `"Join" in node_type` 으로 거르면 Nested Loop를 놓친다. 이 랩에서 실제로 그 버그를 냈고, `plan_shape` 가 전부 `none` 으로 나왔다.

```python
# 잘못된 필터
[... for n in nodes if "Join" in n.get("Node Type", "")]
# Nested Loop 가 빠진다

# 올바른 필터
[... for n in nodes if n["Node Type"].endswith("Join")
                     or n["Node Type"] == "Nested Loop"]
```

**(2) 버퍼는 루트에만 합산된다.** 노드별 `Shared Hit Blocks` 는 자기 몫이다. 전체를 보려면 루트 값을 읽어야 한다. 노드별로 보면 "어디서 많이 읽었나"를 알 수 있지만, 합계는 루트가 정확하다.

## 4. q-error 계산

```python
def qerror(est: float, actual: float) -> float:
    est, actual = max(float(est), 1.0), max(float(actual), 1.0)
    return round(max(est / actual, actual / est), 2)
```

0행을 1로 올리는 이유는 두 가지다. 0으로 나눌 수 없고, "실제 0행에 700행 추정"과 "실제 700행에 0행 추정"을 같은 크기로 세고 싶기 때문이다. 다만 이 처리는 **실제 0행인 경우 q-error가 추정값 자체가 된다**는 부작용이 있다. 모순 조건 쿼리(q7)에서 723, 8,032 같은 숫자가 나온 이유다.

정확한 비율을 보고 싶으면 원래 값을 따로 남긴다.

```python
rec["est_rows"] = 680
rec["actual_rows"] = 0
rec["q_error"] = 680.0          # 참고용
rec["zero_row_case"] = actual == 0
```

## 5. 단계·쿼리·반복을 돌리는 루프

측정 스크립트의 뼈대는 이렇다.

```python
for stage, desc in STAGES:
    apply_stage(cur, stage)          # 통계 변경 + ANALYZE
    for qid, q in QUERIES.items():
        explain(cur, q["sql"])       # 워밍업 1회 (기록 안 함)
        for run in range(1, RUNS + 1):
            plan = explain(cur, q["sql"])
            rows.append({"stage": stage, "query": qid, "run": run, **summarize_plan(plan)})
            if run == 1:
                save_plan_json(plan, stage, qid)
```

세 가지 설계 결정이 들어 있다.

* **워밍업 1회를 버린다.** 첫 실행은 콜드 캐시라 시간이 10배까지 튄다.
* **플랜 JSON은 1회차만 저장한다.** 같은 단계·쿼리에서 플랜은 안 바뀌므로 35개면 충분하다.
* **세션 설정을 고정한다.** 병렬 쿼리와 JIT을 끄지 않으면 실행마다 플랜이 달라진다.

```python
cur.execute("SET max_parallel_workers_per_gather = 0")
cur.execute("SET jit = off")
cur.execute("SET statement_timeout = '120s'")
```

## 6. 결과를 요약 통계로

원자료 175행을 그대로 보면 판단이 어렵다. 단계·쿼리별 중앙값으로 접는다.

```python
import statistics

summary = []
for stage, desc in STAGES:
    for qid in QUERIES:
        sub = [r for r in rows if r["stage"] == stage and r["query"] == qid]
        med = lambda k: statistics.median(r[k] for r in sub)
        summary.append({
            "stage": stage, "query": qid,
            "est_rows": int(med("est_rows")),
            "actual_rows": int(med("actual_rows")),
            "q_error": round(med("q_error"), 2),
            "exec_ms": round(med("exec_ms"), 2),
            "buffers_hit": int(med("buffers_hit")),
        })
```

중앙값을 쓰는 이유는 이 환경의 I/O 변동이 크기 때문이다. 평균은 한 번의 콜드 실행에 끌려간다.

## 7. 강제 플랜 비교도 자동으로

`enable_*` 를 껐다 켜는 것도 같은 루프에 넣을 수 있다.

```python
for mode, settings in (
    ("nestloop_forced", ["SET enable_hashjoin = off", "SET enable_mergejoin = off"]),
    ("hash_forced",     ["SET enable_nestloop = off"]),
):
    for stmt in settings:
        cur.execute(stmt)
    explain(cur, sql)                      # 워밍업
    runs = [summarize_plan(explain(cur, sql)) for _ in range(2)]
    for stmt in ("SET enable_hashjoin = on", "SET enable_mergejoin = on",
                 "SET enable_nestloop = on"):
        cur.execute(stmt)
    forced.append({"query": qid, "mode": mode, "exec_ms": statistics.median(r["exec_ms"] for r in runs)})
```

이렇게 만든 `forced_plans.csv` 가 이 랩의 핵심 증거다. "옵티마이저가 고른 플랜"과 "실제로 더 빠른 플랜"을 같은 조건에서 비교한 표다.

| query | mode | plan | exec_ms |
|---|---|---|---|
| q1 | nestloop_forced | Nested Loop | 97.66 |
| q1 | hash_forced | Hash Join | 475.53 |
| q6 | nestloop_forced | Nested Loop | 73.47 |
| q6 | hash_forced | Hash Join | 497.63 |

## 8. 이 도구를 운영에 붙인다면

그대로는 위험하다. `EXPLAIN ANALYZE` 는 **쿼리를 실제로 실행**한다. 운영에서 무거운 쿼리에 걸면 그 자체가 장애다.

운영에 붙일 때의 안전장치:

```sql
SET statement_timeout = '5s';        -- 반드시
SET transaction_read_only = on;      -- 쓰기 쿼리 차단
EXPLAIN (ANALYZE, BUFFERS) <쿼리>;   -- ANALYZE 없이 계획만 볼 땐 빼기
```

읽기 전용 복제본에서 돌리는 것이 가장 안전하다. 또는 `EXPLAIN`(ANALYZE 없이)만으로 추정치를 수집하고, 실제 행 수는 `pg_stat_statements` 의 `rows` 로 대체할 수 있다.

```sql
SELECT query, calls, rows / calls AS avg_rows, mean_exec_time
  FROM pg_stat_statements ORDER BY total_exec_time DESC LIMIT 20;
```

이 랩의 스크립트는 `results/2026-12-11/cardinality/` 에 원자료를 그대로 남긴다. 남의 환경에서 같은 숫자가 안 나와도 **비율과 방향은 재현된다**는 것이 이 저장소의 주장이다.
