# -*- coding: utf-8 -*-
"""커리어·프로젝트 노선도(/roadmap/) 페이지.

세 개 노선이 가운데 환승역에서 교차하는 지하철 노선도형 SVG 를 만들고,
각 역을 누르면 그 역의 실측 글이 열린다. 역 아래 목록에는 GitHub 저장소 링크가 붙는다.

build.py 가 page()/url_path() 를 넘겨 준다(순환 import 를 피하려고 인자로 받는다).
"""
from __future__ import annotations

import html

# ---------------------------------------------------------------------------
# 노선 데이터
#   t      : 노선 위 위치(0~1). A·B 는 (90,120)→(1030,680) / (90,680)→(1030,120),
#            C 는 (920,60)→(200,740). 세 노선 모두 t=0.5 가 환승역(560,400).
#   post   : 블로그 글 slug (없으면 링크 없이 '준비 중')
#   repo   : GitHub 저장소
#   extra  : 같은 역에서 함께 볼 글
# ---------------------------------------------------------------------------

LINES = [
    {
        "id": "l1",
        "no": "1호선",
        "name": "인프라·고가용성",
        "color": "#0d8b7c",
        "desc": "장애가 나도 서비스가 서 있게 — 이중화·이관·컨테이너·모니터링",
        "stations": [
            {
                "t": 0.08,
                "name": "AWS 이관",
                "full": "Oracle → AWS RDS/Aurora 무중단 이관",
                "metric": "SCT 스키마 변환 · DMS CDC · 정합성 검증 3단",
                "post": "2026-12-11-oracle-to-aws-dms-migration",
            },
            {
                "t": 0.24,
                "name": "Aurora·RDS",
                "full": "관리형 DB에서 처음 만나는 장애 패턴 7가지",
                "metric": "Blue/Green · Parameter Group · Replica Lag",
                "post": "2026-12-11-aurora-rds-failure-patterns",
            },
            {
                "t": 0.38,
                "name": "PG Failover",
                "full": "PostgreSQL 16.2 Failover RTO·유실 23회 실측",
                "metric": "RTO p50 150~245ms · async 유실 0.077% · sync 0건",
                "post": "2026-12-11-pg-failover-rto",
                "repo": "https://github.com/jjm14ggd-max/ha-failover-lab",
            },
            {
                "t": 0.62,
                "name": "K8s HA",
                "full": "CloudNativePG 3노드 HA 클러스터",
                "metric": "매니페스트 1개로 선언 · anti-affinity · PVC",
                "post": "2026-12-11-k8s-cnpg-monitoring",
                "repo": "https://github.com/jjm14ggd-max/k8s-db-monitoring-lab",
            },
            {
                "t": 0.76,
                "name": "알람·런북",
                "full": "DBA가 실제로 조치하는 10개 지점의 알람과 런북",
                "metric": "PromQL 10종 · Grafana 27패널 · CI 계약 검증",
                "post": "2026-12-11-k8s-cnpg-monitoring",
                "repo": "https://github.com/jjm14ggd-max/k8s-db-monitoring-lab",
            },
            {
                "t": 0.90,
                "name": "CDC 컷오버",
                "full": "PostgreSQL Logical Replication CDC · 무중단 컷오버",
                "metric": "컷오버 p50 761ms · 유실 0행 · 슬롯 WAL 적체 3.34MB/s",
                "post": "2026-12-11-zero-downtime-cutover-761ms",
                "repo": "https://github.com/jjm14ggd-max/cdc-zero-downtime-lab",
                "extra": [("2026-12-11-cdc-lab-checklist-retro", "13편 체크리스트")],
            },
        ],
    },
    {
        "id": "l2",
        "no": "2호선",
        "name": "튜닝·내부구조",
        "color": "#3b7ddd",
        "desc": "왜 느린지를 감이 아니라 숫자로 — 실행계획·통계·MVCC",
        "stations": [
            {
                "t": 0.08,
                "name": "Oracle 바인드",
                "full": "새벽 배치 41분, 범인은 인덱스가 아니라 바인드",
                "metric": "41분 → 11분 · 통계 복원 + SPM",
                "post": "2026-12-11-oracle-bind-peeking",
            },
            {
                "t": 0.24,
                "name": "AWR·ORA-01555",
                "full": "AWR 대기 이벤트 Top 5와 Snapshot too old 재발 방지",
                "metric": "언두·리텐션·배치 트랜잭션 설계",
                "post": "2026-12-11-oracle-awr-ora01555",
            },
            {
                "t": 0.38,
                "name": "InnoDB 락·DDL",
                "full": "Gap Lock·Next-Key Lock 데드락과 Online DDL",
                "metric": "락 4단 해부 · MDL 대기열 · 청크 삭제",
                "post": "2026-12-11-innodb-gap-lock-deadlock",
                "extra": [("2026-12-11-online-ddl-chunk-delete", "Online DDL·청크 삭제")],
            },
            {
                "t": 0.62,
                "name": "VACUUM·XID",
                "full": "PostgreSQL 16.2 dead tuple·autovacuum·XID wraparound 실측",
                "metric": "bloat 2.62× · xmin 고정 시 제거 0건 · VACUUM FULL −85.3%",
                "post": "2026-12-11-pg-vacuum-xid-bloat",
                "repo": "https://github.com/jjm14ggd-max/pg-vacuum-xid-bloat-lab",
            },
            {
                "t": 0.76,
                "name": "카디널리티",
                "full": "옵티마이저 추정 오차 q-error와 확장 통계",
                "metric": "×170 → ×1.02 · 같은 데이터에서 573.5ms → 103.6ms",
                "post": "2026-12-11-stats-cardinality-gap",
                "repo": "https://github.com/jjm14ggd-max/db-stats-anomaly-lab",
                "extra": [("2026-12-11-stats-cost-constants", "비용 상수 보정")],
            },
            {
                "t": 0.90,
                "name": "이상 탐지",
                "full": "임계값·Z·MAD·EWMA·KS를 같은 조건에서 비교",
                "metric": "오탐 439 → 5.3건/일 · F1 0.248 → 0.673",
                "post": "2026-12-11-stats-anomaly-comparison",
                "repo": "https://github.com/jjm14ggd-max/db-stats-anomaly-lab",
                "extra": [("2026-12-11-stats-anomaly-threshold", "정적 임계값의 성적표")],
            },
        ],
    },
    {
        "id": "l3",
        "no": "3호선",
        "name": "AI·자동화",
        "color": "#8b5cf6",
        "desc": "AI를 운영에 안전하게 붙이기 — 검색·가드레일·진단 자동화",
        "stations": [
            {
                "t": 0.121,
                "name": "pgvector RAG",
                "full": "pgvector 하이브리드 검색 — RAG는 벡터DB가 아니라 운영 문제",
                "metric": "12만 문서/100만 청크 · 테넌트 필터 후필터링 해결",
                "post": "2026-12-11-pgvector-rag",
            },
            {
                "t": 0.273,
                "name": "Text-to-SQL",
                "full": "LLM SQL을 AST·세션·계획 세 겹으로 거른다",
                "metric": "54 라벨 · 정적 검사 226µs · 계획 판정 14/14",
                "post": "2026-12-11-ai-db-guardrail-rag-measure",
                "repo": "https://github.com/jjm14ggd-max/ai-sql-guard-rag-lab",
            },
            {
                "t": 0.727,
                "name": "db-doctor",
                "full": "운영 DB 30초 헬스체크 CLI와 MCP 진단 서버",
                "metric": "검사 6종 · SQL 12문장 · 테스트 266건 · MCP 툴 4개",
                "post": "2026-12-11-db-doctor-cli",
                "repo": "https://github.com/jjm14ggd-max/db-doctor",
                "extra": [("2026-12-11-db-doctor-mcp", "MCP 서버 글")],
            },
            {
                "t": 0.879,
                "name": "AI 리뷰 룰",
                "full": "AI 코딩 에이전트에 운영 SQL 리뷰를 맡길 때의 5가지 규칙",
                "metric": "금지 구문 코드 차단 · EXPLAIN JSON 판정 · 읽기 전용 롤",
                "post": "2026-12-11-ai-sql-review-guardrails",
            },
        ],
    },
]

# 노선별 좌표 계산용 끝점
LINE_ENDS = {
    "l1": ((90.0, 120.0), (1030.0, 680.0)),
    "l2": ((90.0, 680.0), (1030.0, 120.0)),
    "l3": ((560.0, 70.0), (560.0, 730.0)),
}

# 라벨을 노선의 어느 쪽에 붙일지 (dx, dy, text-anchor)
LABEL_SIDE = {
    "l1": [(-18, -16, "end"), (-18, -16, "end"), (-18, -16, "end"),
           (18, -16, "start"), (18, -16, "start"), (18, -16, "start")],
    "l2": [(-18, 24, "end"), (-18, 24, "end"), (-18, 24, "end"),
           (18, -22, "start"), (18, -22, "start"), (18, -22, "start")],
    "l3": [(-24, 4, "end"), (-24, 4, "end"),
           (24, 4, "start"), (24, 4, "start")],
}

HUB = (560.0, 400.0)


def esc(s: str) -> str:
    return html.escape(s, quote=False)


def attr(s: str) -> str:
    return html.escape(s, quote=True)


def _pos(line_id: str, t: float) -> tuple[float, float]:
    (x0, y0), (x1, y1) = LINE_ENDS[line_id]
    return (x0 + (x1 - x0) * t, y0 + (y1 - y0) * t)


def _post_by_slug(posts):
    return {p["slug"]: p for p in posts}


def _post_by_hint(posts, hint: str):
    """slug 이 정확히 없을 때 앞부분으로 찾는다(CDC 글처럼 나중에 들어오는 글)."""
    hits = [p for p in posts if p["slug"].startswith(hint)]
    return hits[0] if hits else None


def _station_link(st, posts, url_path):
    """(href, 실제 글, 준비중 여부)"""
    if not st.get("post"):
        return None, None, True
    post = posts.get(st["post"]) or _post_by_hint(list(posts.values()), st["post"])
    if post:
        return f"/posts/{url_path(post['slug'])}/", post, False
    return None, None, True


def render_map(posts, url_path) -> str:
    by_slug = _post_by_slug(posts)
    parts = [
        '<svg class="rm-map" viewBox="0 0 1120 800" role="img" aria-labelledby="rm-t rm-d" '
        'data-focus="all">',
        '<title id="rm-t">미니데이터 커리어 노선도</title>',
        '<desc id="rm-d">인프라·고가용성, 튜닝·내부구조, AI·자동화 세 노선이 가운데 환승역에서 '
        '교차한다. 각 역은 블로그의 실측 연구노트로 연결된다.</desc>',
    ]

    # 노선 케이싱(흰 테두리) → 노선 색 → 역 순서로 그려야 교차부가 지하철 노선도처럼 보인다.
    for line in LINES:
        (x0, y0), (x1, y1) = LINE_ENDS[line["id"]]
        parts.append(
            f'<path class="rm-casing" d="M {x0} {y0} L {x1} {y1}" />'
        )
    for line in LINES:
        (x0, y0), (x1, y1) = LINE_ENDS[line["id"]]
        parts.append(
            f'<path class="rm-line rm-{line["id"]}" data-line="{line["id"]}" '
            f'd="M {x0} {y0} L {x1} {y1}" style="--c:{line["color"]}" />'
        )

    # 노선 이름표(노선 시작 쪽)
    labels = {
        "l1": (96, 96, "start", "1호선 · 인프라·고가용성"),
        "l2": (96, 714, "start", "2호선 · 튜닝·내부구조"),
        "l3": (560, 44, "middle", "3호선 · AI·자동화"),
    }
    for lid, (lx, ly, anchor, text) in labels.items():
        color = next(l["color"] for l in LINES if l["id"] == lid)
        parts.append(
            f'<text class="rm-lineta" data-line="{lid}" x="{lx}" y="{ly}" text-anchor="{anchor}" '
            f'style="--c:{color}">{esc(text)}</text>'
        )

    # 역
    for line in LINES:
        sides = LABEL_SIDE[line["id"]]
        for i, st in enumerate(line["stations"]):
            x, y = _pos(line["id"], st["t"])
            dx, dy, anchor = sides[i % len(sides)]
            href, post, pending = _station_link(st, by_slug, url_path)
            cls = "rm-station" + (" is-pending" if pending else "")
            aria = st["full"] + (" — 실측 글 보기" if href else " — 실측 준비 중")
            open_tag = (
                f'<a class="{cls}" href="{attr(href)}" data-line="{line["id"]}" '
                f'aria-label="{attr(aria)}" style="--c:{line["color"]}">'
                if href
                else f'<g class="{cls}" data-line="{line["id"]}" style="--c:{line["color"]}">'
            )
            close_tag = "</a>" if href else "</g>"
            title = st["full"] + ("\n" + st["metric"] if st["metric"] else "")
            if pending:
                title += "\n(실측 글 준비 중)"
            parts.append(open_tag)
            parts.append(f"<title>{esc(title)}</title>")
            parts.append(f'<circle class="rm-halo" cx="{x}" cy="{y}" r="17" />')
            parts.append(f'<circle class="rm-dot" cx="{x}" cy="{y}" r="8" />')
            parts.append(
                f'<text class="rm-name" x="{x + dx}" y="{y + dy}" text-anchor="{anchor}">{esc(st["name"])}</text>'
            )
            parts.append(close_tag)
            if st.get("repo"):
                ry = dy - 21 if dy < 0 else dy + 22
                parts.append(
                    f'<a class="rm-repo" href="{attr(st["repo"])}" rel="noopener" '
                    f'aria-label="{attr(st["name"])} GitHub 저장소 열기">'
                    f'<text x="{x + dx}" y="{y + ry}" text-anchor="{anchor}">GitHub ↗</text></a>'
                )

    # 환승역
    hx, hy = HUB
    parts.append(
        f'<a class="rm-hub" href="/portfolio/" aria-label="환승역 — 포트폴리오 허브로">'
        f"<title>환승역 — 세 노선이 만나는 곳. 포트폴리오 허브로 이동</title>"
        f'<circle class="rm-hub-ring" cx="{hx}" cy="{hy}" r="23" />'
        f'<circle class="rm-hub-core" cx="{hx}" cy="{hy}" r="9" />'
        f'<text class="rm-hub-label" x="{hx + 34}" y="{hy + 6}" text-anchor="start">환승 · 진단과 판단</text>'
        f"</a>"
    )

    parts.append("</svg>")
    return "".join(parts)


def _station_row(line, st, posts, url_path) -> str:
    href, post, pending = _station_link(st, posts, url_path)
    if href:
        title = f'<a class="rm-row-name" href="{attr(href)}">{esc(st["name"])}</a>'
    else:
        title = f'<span class="rm-row-name is-pending">{esc(st["name"])}</span>'
    links = []
    if href:
        links.append(f'<a href="{attr(href)}">실측 글</a>')
    if st.get("repo"):
        links.append(f'<a href="{attr(st["repo"])}" rel="noopener">GitHub ↗</a>')
    for slug, label in st.get("extra") or []:
        p = posts.get(slug)
        if p:
            links.append(f'<a href="/posts/{url_path(p["slug"])}/">{esc(label)}</a>')
    if pending:
        links.append('<span class="rm-soon">준비 중</span>')
    return (
        f'<li class="rm-row">'
        f'<span class="rm-row-dot" style="--c:{line["color"]}"></span>'
        f'<div class="rm-row-body">'
        f'<p class="rm-row-top">{title}<span class="rm-row-full">{esc(st["full"])}</span></p>'
        f'<p class="rm-row-metric">{esc(st["metric"])}</p>'
        f'<p class="rm-row-links">{" · ".join(links)}</p>'
        f"</div></li>"
    )


def render_roadmap(posts, page, url_path):
    by_slug = _post_by_slug(posts)
    repo_count = len({st["repo"] for l in LINES for st in l["stations"] if st.get("repo")})
    total = sum(len(l["stations"]) for l in LINES)
    ready = 0
    for l in LINES:
        for st in l["stations"]:
            if _station_link(st, by_slug, url_path)[0]:
                ready += 1

    legend = "".join(
        f'<li style="--c:{l["color"]}"><span class="rm-legend-line"></span>'
        f'<b>{esc(l["no"])}</b><span>{esc(l["name"])}</span>'
        f'<small>{esc(l["desc"])}</small></li>'
        for l in LINES
    )
    filters = (
        '<button class="rm-filter on" type="button" data-focus="all">전체 노선</button>'
        + "".join(
            f'<button class="rm-filter" type="button" data-focus="{l["id"]}" '
            f'style="--c:{l["color"]}">{esc(l["no"])} {esc(l["name"])}</button>'
            for l in LINES
        )
    )
    cards = []
    for l in LINES:
        rows = "".join(_station_row(l, st, by_slug, url_path) for st in l["stations"])
        cards.append(
            f'<section class="rm-linecard" style="--c:{l["color"]}" id="line-{l["id"]}">'
            f'<header><span class="rm-badge">{esc(l["no"])}</span>'
            f'<h2>{esc(l["name"])}</h2>'
            f'<span class="rm-count">역 {len(l["stations"])}개</span></header>'
            f'<p class="rm-linecard-desc">{esc(l["desc"])}</p>'
            f'<ul class="rm-rows">{rows}</ul>'
            f"</section>"
        )

    content = f"""
<section class="rm-hero">
  <div class="wrap">
    <p class="eyebrow">CAREER MAP · 2024.07 →</p>
    <h1>내 경력의 노선도</h1>
    <p class="lede">
      세 개 노선이 가운데 환승역에서 만납니다. 역을 누르면 그 역에서 실제로 잰 숫자와
      재현 절차가 있는 글이 열리고, 역 옆에 붙은 <b>GitHub ↗</b> 를 누르면 그 실험의 코드와
      원자료가 있는 저장소가 열립니다. 지금 <b>역 {total}개 중 {ready}개</b>가 실측 글로 연결돼 있습니다.
    </p>
    <p class="rm-hero-links">
      <a class="btn" href="/portfolio/summary/">1장 요약 (서류 제출용)</a>
      <a class="rm-link" href="/portfolio/">포트폴리오 허브 →</a>
    </p>
  </div>
</section>

<section class="wrap rm-section">
  <div class="rm-filters" role="group" aria-label="노선 필터">{filters}</div>
  <p class="rm-hint">좁은 화면에서는 노선도를 옆으로 밀어 볼 수 있습니다.</p>
  <div class="rm-map-wrap">{render_map(posts, url_path)}</div>
  <ul class="rm-legend">{legend}</ul>
  <p class="rm-note">
    <b>읽는 법</b> — 역 하나가 프로젝트·연구노트 한 건입니다. 역을 누르면 실측 글, 옆의
    <b>GitHub ↗</b> 는 코드와 원자료, 역 아래 목록은 둘을 한 줄로 정리한 것입니다.
    흐린 점선 역은 실측 글이 아직 없는 자리이고, 글이 올라오면 이 페이지가 자동으로 링크를 겁니다.
    가운데 환승역을 누르면 포트폴리오 허브로 갑니다.
  </p>
</section>

<section class="wrap rm-section" id="stations">
  <h2 class="rm-h2">역별로 보기</h2>
  <div class="rm-lines">{''.join(cards)}</div>
</section>

<section class="wrap rm-section rm-cta">
  <h2 class="rm-h2">이 노선도로 바로 지원하기</h2>
  <p>채용담당자에게 보낼 것은 <a href="/portfolio/summary/">1장 요약</a> 하나면 됩니다.
  실측 글 {len(posts)}편과 코드 {repo_count}개 저장소가 그 뒤에 있습니다.</p>
  <p class="rm-hero-links">
    <a class="btn" href="/portfolio/summary/">1장 요약 보기</a>
    <a class="rm-link" href="/portfolio/">프로젝트 {repo_count}종 상세 →</a>
    <a class="rm-link" href="https://github.com/jjm14ggd-max" rel="noopener">github.com/jjm14ggd-max</a>
  </p>
  <p class="rm-study">이 노선들의 교재가 된 공부 기록 — <a href="/study/">스터디 아카이브 (SQLP · AWS DB · SQL 코딩테스트 30제) →</a></p>
</section>"""

    desc = (
        "인프라·고가용성, 튜닝·내부구조, AI·자동화 세 노선으로 정리한 DBA 커리어·프로젝트 노선도. "
        "각 역에서 실측 연구노트와 GitHub 저장소로 연결됩니다."
    )
    return page("커리어 노선도 — 미니데이터", desc, "https://jjm14ggd-max.github.io/roadmap/", content)
