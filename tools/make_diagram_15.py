#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""연구노트 15편 그림 — 게이트 3층 · 검색 정확도 · 강제 집행.

숫자는 downloads/ai-sql-guard-rag-lab/results/*.json 실측값이다.
    python3 tools/make_diagram_15.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

from svgkit import Figure  # noqa: E402

LAB = ROOT.parent / "downloads" / "ai-sql-guard-rag-lab"
rag = json.loads((LAB / "results" / "rag_summary.json").read_text(encoding="utf-8"))
gd = json.loads((LAB / "results" / "guardrail_summary.json").read_text(encoding="utf-8"))

W, H = 780, 632
f = Figure(W, H, "n15", "AI×DB 가드레일과 하이브리드 RAG 실측",
           "LLM SQL을 거르는 세 겹의 게이트, 네 가지 검색 방식의 Recall@3, 그리고 래퍼가 실제로 끊은 시간.")

# ── 1. 게이트 3층 ────────────────────────────────────────────
f.section(24, 26, "① LLM SQL이 운영 DB에 닿기 전의 세 겹", "lk")
boxes = [
    (24, "LLM 초안", "SELECT ...", "dot-muted"),
    (162, "① AST 게이트", "sqlglot · DB 0회", "dot-accent"),
    (320, "② 읽기 전용 래퍼", "READ ONLY + timeout", "dot-accent"),
    (478, "③ EXPLAIN 게이트", "FORMAT JSON", "dot-accent"),
    (636, "운영 DB", "읽기 전용", "dot-muted"),
]
for x, title, sub, dot in boxes:
    w = 120 if x in (24, 636) else 138
    f.box(x, 44, w, 56, title, sub, cls="panel", tsize=11.5, ssize=10.5)
    f.circle(x + 10, 44 + 12, 3, cls=dot)

for x1, x2 in [(144, 160), (300, 318), (458, 476), (616, 634)]:
    f.arrow(x1, 72, x2, 72, cls="st")

f.text(24, 122, "① 차단 26/26 · 오탐 0 · 경고 10/10 · 226 µs", cls="ts", size=10.5)
f.text(24, 138, "② 쓰기 25006 · 타임아웃 57014 · 락 55P03", cls="ts", size=10.5)
f.text(24, 154, "③ 계획 판정 14/14 · 왕복 p50 1.66 ms", cls="ts", size=10.5)

st = gd["static"]
f.note(24, 164, 732,
       ["정적 54건: 차단 26 · 경고 10 · 통과 18 → precision 1.00 / recall 1.00 (라벨셋 기준)",
        "EXPLAIN 은 Plan Rows(필터 통과 추정)가 아니라 pg_class.reltuples(테이블 크기)로 판정한다"],
       size=10.5)

# ── 2. 검색 정확도 ──────────────────────────────────────────
f.section(24, 236, "② 같은 42개 질의, 네 가지 검색 — Recall@3 / MRR@10", "lk")
methods = [("bm25", "BM25 (단어)"), ("tfidf", "TF-IDF (단어)"),
           ("charvec", "3-gram 벡터"), ("rrf", "RRF 융합")]
x0, cw = 152, 430
top = 254
axis = top + len(methods) * 38 + 2
for tick in (0.0, 0.25, 0.5, 0.75, 1.0):
    x = x0 + tick * cw
    f.line(x, top - 6, x, axis, cls="grid")
    f.text(x, axis + 14, f"{tick:.2f}", cls="tm", size=9.5, anchor="middle")

for i, (key, label) in enumerate(methods):
    y = top + i * 38
    m = rag["methods"][key]
    f.text(144, y + 14, label, cls="tx", size=11, anchor="end", weight=600)
    f.rect(x0, y + 2, m["recall@3"] * cw, 12, cls="bar-after", r=3)
    f.text(x0 + cw + 8, y + 12, f"{m['recall@3']:.3f}", cls="tx", size=10, mono=True)
    f.rect(x0, y + 18, m["mrr@10"] * cw, 7, cls="bar-before", r=2)
    f.text(x0 + cw + 8, y + 26, f"MRR {m['mrr@10']:.3f}", cls="tm", size=9, mono=True)

f.text(x0, axis + 26, "24개 런북 · 질의 42개 · 바꿔 말한 질의 8개에서 BM25 0.250 → 3-gram 0.750",
       cls="tm", size=10)

# ── 3. 강제 집행 ────────────────────────────────────────────
f.section(24, 486, "③ 래퍼가 실제로 끊은 시간 — 상한 vs 실제", "lk")
rows = [
    ("statement_timeout", gd["enforcement"]["statement_timeout"]["limit_ms"],
     gd["enforcement"]["statement_timeout"]["elapsed_ms"], "57014"),
    ("lock_timeout", gd["enforcement"]["lock_timeout"]["limit_ms"],
     gd["enforcement"]["lock_timeout"]["elapsed_ms"], "55P03"),
]
track_x, track_w = 250, 350
scale = track_w / 340.0  # 0~340ms
for i, (label, limit, actual, code) in enumerate(rows):
    y = 508 + i * 40
    f.text(24, y + 12, label, cls="tx", size=11, mono=True, weight=600)
    f.rect(track_x, y, track_w, 16, cls="chip", r=8)
    f.rect(track_x, y, limit * scale, 16, cls="bar-before", r=8)
    f.rect(track_x + limit * scale - 1.5, y - 3, 3, 22, cls="bar-warn", r=1)
    f.rect(track_x, y, actual * scale, 5, cls="bar-after", r=2)
    f.text(track_x + track_w + 8, y + 12,
           f"{limit} → {actual:.1f}ms · {code}", cls="ts", size=10, mono=True)

f.text(24, 600, "읽기 전용 INSERT: SQLSTATE 25006 · cannot execute INSERT in a read-only transaction (94ms)",
       cls="ts", size=10)
f.text(24, 618, "정적 검사 226 µs — LLM 왕복(수백 ms)의 0.1% 미만. 게이트 비용은 시간이 아니라 오탐이 결정한다.",
       cls="tm", size=10)

out = ROOT / "assets" / "diagrams" / "15-ai-db-guardrail-rag.svg"
out.write_text(f.render(), encoding="utf-8")
for warning in f.warnings:
    print("WARN", warning)
print(f"wrote {out} ({out.stat().st_size} bytes)")
