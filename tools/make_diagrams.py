#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""블로그 본문 다이어그램 생성기 — tools/make_diagrams.py

    python3 tools/make_diagrams.py

assets/diagrams/*.svg 를 다시 만든다. 글 본문에서는

    {{diagram:assets/diagrams/02-pgvector-pipeline.svg|그림 1. 캡션}}

한 줄로 인라인된다(build.py 가 치환).
수치는 각 글 본문의 실측값과 같게 맞춰 두었다.
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from svgkit import Figure, log_scale  # noqa: E402

OUT = Path(__file__).resolve().parent.parent / "assets" / "diagrams"


# ───────────────────────────────────────────────────────────────────────────
# 2편 — pgvector RAG 파이프라인
# ───────────────────────────────────────────────────────────────────────────
def fig_pgvector() -> Figure:
    f = Figure(740, 456, "fig-rag", "pgvector 하이브리드 RAG 파이프라인",
               "적재 경로와 질의 경로, 그리고 적재 누락을 막는 운영 장치 세 가지.")

    # ① 적재
    f.section(14, 26, "① 적재 — 해시가 같으면 임베딩을 다시 부르지 않는다")
    y, h = 38, 60
    f.box(14, y, 118, h, "원본 문서", "PDF · HTML · MD")
    f.box(158, y, 112, h, "청킹", "512~1,024 tok")
    f.box(296, y, 118, h, "임베딩 API", "batch 96")
    f.box(440, y, 160, h, "doc_chunks", "vector(1536) · tsv", mono_title=True)
    f.box(626, y, 100, h, "HNSW", "m=16 · ef=40")
    for x1, x2 in ((132, 158), (270, 296), (414, 440), (600, 626)):
        f.arrow(x1, y + h / 2, x2 - 2, y + h / 2)

    # ② 질의
    f.section(14, 130, "② 질의 — 점수는 못 더해도 순위는 합칠 수 있다")
    f.box(14, 180, 110, 54, "사용자 질의", "한국어 + 필터")
    f.box(150, 146, 150, 54, "벡터 후보 Top 50", "<=> · ef_search=40")
    f.box(150, 214, 150, 54, "키워드 후보 Top 50", "websearch_to_tsquery", ssize=10.5)
    f.box(330, 160, 118, 94, "RRF", "k=60", "순위 합산")
    f.box(480, 160, 118, 94, "RLS", "tenant_id", "iterative_scan")
    f.box(630, 160, 96, 94, "Top 10", "LLM 컨텍스트")
    f.polyline([(124, 207), (136, 207), (136, 173), (148, 173)], width=1.4)
    f.polyline([(124, 207), (136, 207), (136, 241), (148, 241)], width=1.4)
    f.polyline([(300, 173), (314, 173), (314, 190), (328, 190)])
    f.polyline([(300, 241), (314, 241), (314, 224), (328, 224)])
    f.arrow(448, 207, 478, 207)
    f.arrow(598, 207, 628, 207)

    # ③ 운영
    f.section(14, 300, "③ 운영 — 사고는 검색 품질이 아니라 적재 누락에서 난다")
    f.box(14, 314, 170, 58, "doc_events (outbox)", "원본 트랜잭션 안에서 기록", "워커가 읽어 임베딩", mono_title=True)
    f.box(204, 314, 120, 58, "임베딩 워커", "해시 같으면 skip")
    f.box(344, 314, 190, 58, "야간 정합성 점검 3종", "고아 청크 · 삭제 문서 청크", "embedding IS NULL")
    f.box(558, 314, 168, 58, "삭제는 소프트 → 배치", "7일 뒤 DELETE", "파티션이면 DROP")
    f.arrow(184, 343, 202, 343)

    f.note(14, 392, 712, ["필터를 WHERE에 그대로 붙이면 후보 50건이 내 테넌트 0건이 된다.",
                          "→ SET LOCAL hnsw.iterative_scan = relaxed_order (또는 테넌트 파티션)"], cls="panel-warn")
    return f


# ───────────────────────────────────────────────────────────────────────────
# 3편 — 청크 삭제 루프 + DDL/MDL
# ───────────────────────────────────────────────────────────────────────────
def fig_online_ddl() -> Figure:
    f = Figure(740, 486, "fig-ddl", "청크 삭제 루프와 DDL 메타데이터 락 대기열",
               "PK 워터마크로 5만 건씩 커밋하는 삭제 루프와, DDL이 세우는 MDL 대기열이 SELECT까지 막는 구조.")

    f.text(14, 30, "원칙 2 — 불가피하면 PK 워터마크로 잘라 지운다", cls="tx", size=13.5, weight=600)
    f.box(14, 46, 402, 50, "delete_job — 워터마크", "last_pk · target_max", mono_title=True)
    f.box(14, 116, 402, 58, "DELETE … WHERE id BETWEEN last_pk+1 AND last_pk+N",
          "N = 50,000 · 조건 인덱스 먼저 확인", mono_title=True, tsize=11.5, ssize=10.5)
    f.box(14, 194, 402, 42, "COMMIT — 청크마다 따로")
    f.box(14, 256, 402, 58, "지표 샘플링", "Seconds_Behind_Source · HLL", "data_lock_waits · undo")
    f.box(14, 334, 402, 56, "중단 기준 초과?", "복제 5초 · HLL 100만 · 대기 세션", cls="panel-warn")
    f.box(14, 412, 402, 46, "잔여 0 → ANALYZE → 공간 회수 판단", cls="panel-accent", tsize=12.5)

    for a, b in ((96, 116), (174, 194), (236, 256), (314, 334)):
        f.arrow(215, a, 215, b - 2)
    # 계속: 다음 청크로 되돌아가는 루프
    f.path("M 416 362 H 426 V 141 H 418", cls="st-accent", dash="6 5", width=1.3)
    f.text(430, 150, "계속", cls="lk", size=11, weight=600)
    f.arrow(215, 390, 215, 410)

    # 오른쪽: DDL
    f.text(456, 30, "원칙 3 — DDL은 알고리즘 선택 + 락 대기열", cls="tx", size=13.5, weight=600)
    f.box(456, 46, 270, 44, "ALTER TABLE …", mono_title=True, tsize=12)
    f.box(456, 104, 128, 62, "INPLACE", "재작성 없음", "짧게 끝난다")
    f.box(598, 104, 128, 62, "COPY", "테이블 재작성", "MDL 길게 잡는다")
    f.arrow(520, 90, 520, 102, cls="st")
    f.arrow(662, 90, 662, 102, cls="st")

    f.text(456, 196, "MDL 대기열 — 먼저 온 트랜잭션이 끝나야 열린다", cls="tm", size=11.5, weight=600)
    f.box(456, 206, 270, 40, "세션 A — 긴 SELECT (트랜잭션 열림)", cls="panel", tsize=11.5)
    f.box(456, 254, 270, 40, "세션 B — ALTER TABLE (MDL 대기)", cls="panel-warn", tsize=11.5)
    f.box(456, 302, 270, 40, "세션 C — SELECT (B 뒤에 줄 섬)", cls="panel-warn", tsize=11.5)
    f.arrow(591, 246, 591, 252, cls="st-warn")
    f.arrow(591, 294, 591, 300, cls="st-warn")
    f.text(456, 364, "→ 대기열 뒤에 서면 읽기까지 같이 멈춘다", cls="warn", size=11.5)
    f.note(456, 378, 270, ["lock_timeout = 3s", "배포 창구에서만 실행"], h=52)
    return f


# ───────────────────────────────────────────────────────────────────────────
# 4편 — 인덱스 전/후 (로그 눈금)
# ───────────────────────────────────────────────────────────────────────────
LAB_ROWS = [
    ("관리자 목록 (status, created_at)", 50.1, 0.129, "390배"),
    ("조인 + 컬럼 함수", 51.8, 3.0, "17배"),
    ("앞 와일드카드 LIKE", 20.1, 5.4, "3.7배"),
    ("OR 조건", 42.6, 15.3, "2.8배"),
    ("부정 조건", 65.5, 14.4, "4.5배"),
    ("콜레이션 불일치", 13.5, 0.019, "700배"),
]


def fig_index_chart() -> Figure:
    f = Figure(740, 516, "fig-index", "복합 인덱스 적용 전후 실행 시간",
               "70만 건 편향 데이터 랩의 6개 실습. 세로축은 로그 눈금(ms)이다.")
    x0, x1 = 214, 556
    top, bottom = 76, 340
    f.rect(14, 42, 712, 306, cls="panel-soft", r=12)

    # 눈금
    for v in (0.01, 0.1, 1, 10, 100):
        gx = log_scale(v, 0.01, 100, x0, x1)
        f.line(gx, top - 6, gx, bottom, cls="grid")
        f.text(gx, 64, f"{v:g}", cls="tm", size=10.5, anchor="middle")
    f.text(x1 + 16, 64, "ms", cls="tm", size=10.5)

    y = 84
    for label, before, after, ratio in LAB_ROWS:
        f.text(202, y + 21, label, cls="ts", size=11.5, anchor="end")
        bx = log_scale(before, 0.01, 100, x0, x1)
        ax = log_scale(after, 0.01, 100, x0, x1)
        f.rect(x0, y + 6, bx - x0, 8, cls="bar-before", r=4)
        f.rect(x0, y + 21, ax - x0, 8, cls="bar-after", r=4)
        f.text(714, y + 16, f"{before} → {after} ms", cls="tx", size=11, anchor="end")
        f.text(714, y + 31, ratio, cls="lk", size=11, anchor="end", weight=600)
        y += 42

    f.text(14, 372, "B. 인덱스가 공짜가 아니라는 두 숫자", cls="tx", size=13, weight=600)

    # 카드 1 — 읽은 행 vs 반환 행
    f.rect(14, 384, 348, 112, cls="panel", r=12)
    f.text(28, 408, "관리자 목록이 실제로 한 일", cls="tm", size=11)
    f.text(28, 436, "474,837행 읽고 50행 반환", cls="tx", size=15, weight=700)
    f.rect(28, 450, 320, 10, cls="bar-before", r=5)
    f.rect(28, 450, 4, 10, cls="bar-after", r=2)
    f.text(28, 480, "Rows Removed by Filter 474,837 · 반환은 0.01%", cls="ts", size=10.5)

    # 카드 2 — 쓰기 비용
    f.rect(378, 384, 348, 112, cls="panel", r=12)
    f.text(392, 408, "같은 랩 · 주문 2만 건 적재", cls="tm", size=11)
    f.text(392, 436, "29ms → 138ms", cls="tx", size=15, weight=700)
    f.rect(392, 450, 46, 10, cls="bar-after", r=5)
    f.rect(392, 466, 220, 10, cls="bar-warn", r=5)
    f.text(444, 459, "인덱스 0개", cls="ts", size=10)
    f.text(618, 475, "인덱스 4개", cls="ts", size=10)
    f.text(392, 490, "읽기를 사고 쓰기를 산다 — 4.7배", cls="warn", size=10.5)
    return f


# ───────────────────────────────────────────────────────────────────────────
# 5편 — db-doctor 구조
# ───────────────────────────────────────────────────────────────────────────
def fig_dbdoctor() -> Figure:
    f = Figure(740, 512, "fig-dbdoctor", "db-doctor 모듈 구조",
               "cli → engine → checks → sql → drivers 로 이어지는 단방향 의존. 검사 하나는 SQL 묶음과 판정 함수의 쌍이다.")
    f.text(14, 26, "검사 하나 = (SQL 묶음, 판정 함수)의 쌍 — 판정 코드는 엔진을 모른다", cls="tm", size=11.5)

    y, h = 38, 66
    f.box(14, y, 100, h, "cli.py", "인자 · 종료코드", ssize=10.5)
    f.box(134, y, 120, h, "engine.py", "실행 · 점수")
    f.box(274, y, 176, h, "sql/", "postgres.py | mysql.py", "두 엔진이 같은 컬럼 이름", mono_title=True)
    f.box(470, y, 130, h, "drivers/", "psycopg · PyMySQL", "연결할 때만 import")
    f.box(620, y, 106, h, "대상 DB", "PG 13+ / MySQL 8", cls="panel-accent", ssize=10)
    for a, b in ((114, 134), (254, 274), (450, 470), (600, 620)):
        f.arrow(a, y + h / 2, b - 2, y + h / 2)

    f.text(14, 136, "checks/ — 6개 검사, 12문장", cls="tm", size=11.5, weight=600)
    checks = [("locks", "1"), ("transactions", "1"), ("indexes", "4"),
              ("bloat", "1"), ("cache", "4"), ("seqscan", "1")]
    cw, gap = 110, 10.4
    for i, (name, n) in enumerate(checks):
        x = 14 + i * (cw + gap)
        f.rect(x, 146, cw, 46, cls="chip-accent", r=9)
        f.text(x + cw / 2, 166, name, cls="tx", size=11.5, anchor="middle", mono=True, weight=600)
        f.text(x + cw / 2, 182, f"{n}문장", cls="ts", size=10.5, anchor="middle")
    f.arrow(194, 104, 194, 144, cls="st")
    f.text(200, 128, "6종 검사 실행", cls="tm", size=10)

    f.text(14, 222, "지원 모듈", cls="tm", size=11.5, weight=600)
    f.box(14, 232, 168, 58, "models.py", "QuerySpec · Finding", "CheckResult · Thresholds", mono_title=True, tsize=12, ssize=10.5)
    f.box(194, 232, 150, 58, "dsn.py", "DSN 파싱", "비밀번호 마스킹", mono_title=True, tsize=12)
    f.box(356, 232, 150, 58, "sqlset.py", "--export-sql", "12문장 그대로", mono_title=True, tsize=12)
    f.box(518, 232, 208, 58, "render/", "table · markdown · json", "CI는 JSON을 읽는다", mono_title=True, tsize=12)

    f.rect(14, 310, 712, 66, cls="panel-soft", r=12)
    f.text(28, 334, "안전 모델", cls="tm", size=11)
    safe = ["SELECT 만", "read_only 세션", "statement_timeout", "쓰기 0건"]
    sw = 160
    for i, label in enumerate(safe):
        x = 28 + i * (sw + 8)
        f.rect(x, 344, sw, 24, cls="chip", r=12)
        f.text(x + sw / 2, 360, label, cls="tx", size=11, anchor="middle")

    f.rect(14, 392, 712, 106, cls="panel", r=12)
    stats = [("6", "검사"), ("12", "SQL 문장"), ("141", "자동화 테스트"), ("0", "런타임 의존성")]
    for i, (num, label) in enumerate(stats):
        cx = 14 + 712 / 8 + i * (712 / 4)
        f.text(cx, 444, num, cls="lk", size=26, anchor="middle", weight=800)
        f.text(cx, 468, label, cls="ts", size=11.5, anchor="middle")
    f.text(370, 490, "PostgreSQL 16.2 / MySQL 8.0.43 에서 검증", cls="tm", size=10.5, anchor="middle")
    return f


# ───────────────────────────────────────────────────────────────────────────
# 7편 — AI SQL 리뷰 5대 가드레일
# ───────────────────────────────────────────────────────────────────────────
GATES = [
    ("계획 없는 제안은 반려", "증거는 EXPLAIN ANALYZE 하나 — Rows Removed by Filter, Buffers, actual rows",
     "evidence", "EXPLAIN ANALYZE"),
    ("실행은 읽기 전용 샌드박스에서만", "read-only 롤 + 3중 타임아웃, 운영과 같은 cost 설정의 복제본",
     "evidence", "read_only"),
    ("인덱스는 가설 → 가상 검증 → 승인", "hypopg 로 비용을 먼저 보고, 중복·접두사·쓰기 증폭을 계산",
     "evidence", "hypopg"),
    ("DDL은 락 계산서 없이 실행하지 않는다", "ACCESS EXCLUSIVE / MDL 대기열과 lock_timeout 을 먼저 적는다",
     "evidence", "lock_timeout"),
    ("AI 출력은 '제안'으로만", "금지 구문은 코드로 차단 — DROP · TRUNCATE · WHERE 없는 UPDATE",
     "evidence", "금지 구문 차단"),
]


def fig_guardrails() -> Figure:
    f = Figure(740, 614, "fig-guard", "AI SQL 리뷰 5대 가드레일",
               "느린 쿼리에서 배포까지. 각 단계는 앞 단계의 증거를 통과해야 다음으로 넘어간다.")
    f.section(14, 24, "후보 생성 → 판정 → 사람 승인 → 배포: 증거가 없으면 다음 단계로 못 간다")
    y = 44
    for i, (title, detail, _, tag) in enumerate(GATES, 1):
        f.rect(14, y, 712, 76, cls="panel")
        f.circle(40, y + 38, 13, cls="dot-accent")
        f.text(40, y + 43, str(i), cls="num", size=13, anchor="middle", weight=700)
        f.text(64, y + 30, title, cls="tx", size=13.5, weight=700)
        f.text(64, y + 50, detail, cls="ts", size=11)
        f.rect(556, y + 27, 158, 22, cls="chip-accent", r=11)
        f.text(635, y + 42, tag, cls="lk", size=10.5, anchor="middle", weight=600)
        if i < len(GATES):
            f.arrow(40, y + 76, 40, y + 92, cls="st-accent")
        y += 98

    f.arrow(370, 534, 370, 552, cls="st-accent")
    f.box(14, 554, 348, 48, "사람 — 기준표로 채택 / 기각", "속도·쓰기 비용·락 시간을 나란히 놓고 정한다", tsize=12.5, ssize=10.5)
    f.box(378, 554, 348, 48, "배포 — 별도 권한 · lock_timeout", "PR 게이트가 판정 JSON 없으면 막는다", cls="panel-accent", tsize=12.5, ssize=10.5)
    return f


# ───────────────────────────────────────────────────────────────────────────
# 8편 — Failover RTO
# ───────────────────────────────────────────────────────────────────────────
RTO_ROWS = [
    ("async-local", 227.9, 149.8, 256.7, "유실 3건"),
    ("async-wan", 152.2, 145.1, 433.5, "유실 15건"),
    ("async-wan-drop", 151.5, 142.1, 328.8, "유실 22건"),
    ("sync-local", 245.3, 142.5, 428.5, "유실 0건"),
    ("sync-wan", 149.0, 147.8, 561.8, "유실 0건 · TPS 82"),
]


def fig_rto() -> Figure:
    f = Figure(740, 540, "fig-rto", "PostgreSQL Failover RTO 분해와 시나리오별 실측",
               "크래시에서 첫 커밋까지를 검지·promote·재연결로 나눈 타임라인과 23회 실측 분포.")
    # 타임라인
    f.rect(14, 34, 712, 160, cls="panel-soft", r=12)
    bx, bw = 30, 680
    segs = [(28.3, "검지"), (212.3, "promote"), (4.3, "재연결")]
    total = sum(s[0] for s in segs)
    x = bx
    classes = ["bar-warn", "bar-after", "bar-before"]
    for (v, name), cls in zip(segs, classes):
        w = v / total * bw
        f.rect(x, 72, max(w, 5), 34, cls=cls, r=3)
        if name == "재연결":
            f.line(704, 108, 704, 118, cls="st-ink", width=1)
            f.text(710, 130, f"{name} {v:.1f}ms", cls="tm", size=10.5, anchor="end")
        else:
            f.text(x + w / 2, 94, f"{name} {v:.0f}ms", cls="num", size=10.5, anchor="middle")
        x += w

    f.text(bx, 60, "크래시", cls="tm", size=10.5)
    f.text(710, 60, "새 primary 첫 커밋", cls="tm", size=10.5, anchor="end")
    f.line(bx, 140, 710, 140, cls="st-ink", width=1)
    f.line(bx, 136, bx, 144, cls="st-ink", width=1)
    f.line(710, 136, 710, 144, cls="st-ink", width=1)
    f.text(370, 160, "RTO = 227.9ms (p50) — 그중 promote 가 212ms", cls="tx", size=12, anchor="middle", weight=600)
    f.text(370, 178, "커넥션 풀·재시도 보정으로 줄일 수 있는 건 최대 43ms", cls="tm", size=10.5, anchor="middle")

    # 시나리오 차트
    f.text(14, 216, "시나리오별 RTO p50 (ms) · 막대는 min~max · 23회", cls="tx", size=13, weight=600)
    x0, x1 = 214, 566
    f.line(x0, 238, x1, 238, cls="grid", width=1)
    for v in (0, 200, 400, 600):
        gx = x0 + v / 600 * (x1 - x0)
        f.text(gx, 232, str(v), cls="tm", size=10, anchor="middle")
    y = 250
    for name, p50, lo, hi, loss in RTO_ROWS:
        f.text(202, y + 13, name, cls="ts", size=11, anchor="end", mono=True)
        f.line(x0 + lo / 600 * (x1 - x0), y + 12, x0 + hi / 600 * (x1 - x0), y + 12, cls="st-ink", width=1)
        for v in (lo, hi):
            gx = x0 + v / 600 * (x1 - x0)
            f.line(gx, y + 7, gx, y + 17, cls="st-ink", width=1)
        bw_ = max(p50 / 600 * (x1 - x0), 3)
        f.rect(x0, y + 4, bw_, 16, cls="bar-after", r=3)
        f.text(x0 + bw_ - 7, y + 16, f"{p50}", cls="num", size=10.5, anchor="end", weight=600)
        f.text(726, y + 16, loss, cls="ts", size=10.5, anchor="end")
        y += 44

    f.note(14, 474, 712, ["RTO 는 promote 가 지배한다 — 같은 조건에서도 112~124ms 군과 212~245ms 군으로 갈렸다.",
                          "sync 는 유실 0건 대신 커밋 p50 3.75→46.98ms, TPS 765→82 를 지불했다."], h=50)
    return f


# ───────────────────────────────────────────────────────────────────────────
# 포트폴리오 — 프로젝트 3종 미니 구조도
# ───────────────────────────────────────────────────────────────────────────
def fig_pj_dbdoctor() -> Figure:
    f = Figure(740, 128, "pj-dbdoctor", "db-doctor 구조",
               "진단 CLI 가 검사 6종의 SQL 을 읽기 전용 세션에서 실행하고 3가지 형식으로 내보낸다.")
    f.box(10, 34, 118, 60, "cli", "exit 0 / 2 / 3", mono_title=True, tsize=12, ssize=10.5)
    f.box(146, 34, 140, 60, "engine", "checks 실행 · 점수", mono_title=True, tsize=12)
    f.box(304, 24, 190, 80, "checks × 6", "locks · tx · indexes", "bloat · cache · seqscan", tsize=12)
    f.box(512, 34, 108, 60, "sql/", "PG · MySQL", mono_title=True, tsize=12)
    f.box(638, 34, 92, 60, "DB", "read-only", cls="panel-accent", tsize=12)
    for a, b in ((128, 146), (286, 304), (494, 512), (620, 638)):
        f.arrow(a, 64, b - 2, 64)
    f.text(370, 120, "12문장 · 141 tests · 무의존성", cls="tm", size=10.5, anchor="middle")
    return f


def fig_pj_ha() -> Figure:
    f = Figure(740, 132, "pj-ha", "ha-failover-lab 구조",
               "2노드 스트리밍 복제에서 크래시 후 promote 까지의 RTO 를 재는 하네스.")
    f.box(24, 30, 150, 54, "primary :15432", "4 워커 INSERT", tsize=12)
    f.box(248, 30, 150, 54, "standby :15433", "hot_standby", tsize=12)
    f.arrow(174, 57, 246, 57)
    f.text(210, 48, "WAL", cls="lk", size=10, anchor="middle")
    f.box(452, 30, 132, 54, "pg_ctl promote", "-w · 112~546ms", mono_title=True, tsize=11.5)
    f.box(610, 30, 120, 54, "앱 재연결", "0.2~43ms", cls="panel-accent", tsize=12)
    f.arrow(398, 57, 450, 57, cls="st-warn")
    f.text(424, 48, "크래시", cls="warn", size=10, anchor="middle")
    f.arrow(584, 57, 608, 57)
    f.text(374, 108, "RTO = 크래시 → 새 primary 첫 커밋 · 23회 측정 · 유실 커밋까지 집계", cls="tm", size=10.5, anchor="middle")
    f.text(374, 124, "async 15회 0.077% 유실 / sync 8회 0건", cls="tm", size=10.5, anchor="middle")
    return f


def fig_pj_cnpg() -> Figure:
    f = Figure(740, 150, "pj-cnpg", "CloudNativePG 3노드 랩",
               "선언 1개로 3노드 HA 클러스터를 만들고, 알람 10종과 런북·대시보드를 붙인 구조.")
    f.rect(20, 18, 386, 114, cls="panel-dash", r=12)
    f.text(34, 36, "Kubernetes · namespace: database", cls="tm", size=10.5)
    f.box(34, 46, 106, 34, "pg-orders-1", "primary", cls="panel-accent", tsize=11)
    f.box(148, 46, 106, 34, "pg-orders-2", "standby", tsize=11)
    f.box(262, 46, 106, 34, "pg-orders-3", "standby", tsize=11)
    f.box(34, 86, 334, 40, "Service pg-orders-rw → r / ro / rw", "안티어피니티 · PVC 50Gi · barman", tsize=10.5, ssize=10.5)
    f.arrow(410, 74, 450, 74)
    f.box(452, 40, 130, 68, "Prometheus", "PromQL 알람 10종", "런북 annotation", tsize=11.5)
    f.box(600, 40, 126, 68, "Grafana", "패널 27개", "DBA 대시보드", cls="panel-accent", tsize=11.5)
    f.arrow(582, 74, 598, 74)
    return f


FIGS = {
    "02-pgvector-pipeline.svg": fig_pgvector,
    "03-online-ddl-flow.svg": fig_online_ddl,
    "04-index-before-after.svg": fig_index_chart,
    "05-db-doctor-architecture.svg": fig_dbdoctor,
    "07-ai-sql-guardrails.svg": fig_guardrails,
    "08-failover-rto.svg": fig_rto,
    "pj-db-doctor.svg": fig_pj_dbdoctor,
    "pj-ha-failover.svg": fig_pj_ha,
    "pj-k8s-cnpg.svg": fig_pj_cnpg,
}


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    bad = 0
    for name, factory in FIGS.items():
        fig = factory()
        (OUT / name).write_text(fig.render(), encoding="utf-8")
        warn = [w for w in fig.warnings]
        print(f"· {name:38s} {fig.w:4d}×{fig.h:<4d} {'OK' if not warn else 'WARN'}")
        for w in warn:
            bad += 1
            print("    !", w)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
