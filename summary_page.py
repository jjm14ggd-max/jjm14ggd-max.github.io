# -*- coding: utf-8 -*-
"""서류 제출용 1장 요약(/portfolio/summary/) — 공개용.

채용담당자가 3분 안에 읽는 한 장. 개인정보(본명·연락처·회사명)는 넣지 않고 필명 minidata 로만 쓴다.
인쇄(브라우저 PDF 저장)했을 때 A4 2쪽 안에 들어가도록 짰다.
"""
from __future__ import annotations

import html


def esc(s: str) -> str:
    return html.escape(s, quote=False)


def attr(s: str) -> str:
    return html.escape(s, quote=True)


METRICS = [
    ("390×", "쿼리 실행 시간", "50.1ms → 0.129ms (70만 건 편향 데이터)"),
    ("150~245ms", "Failover RTO p50", "PG 16.2 · 5 시나리오 × 23회 실측"),
    ("0.077% / 0건", "Failover 유실", "async / sync — 커밋 ack 기준"),
    ("×170 → ×1.02", "카디널리티 추정 오차", "CREATE STATISTICS 전후, 같은 데이터"),
    ("439 → 5.3", "알람 오탐/일", "고정 임계값 → EWMA, 43,200분 데이터"),
    ("141", "자동화 테스트", "db-doctor · 런타임 의존성 0"),
]

STACK = [
    ("Oracle", "AWR 대기 이벤트 · 바인드 피킹/SPM · ORA-01555 · SCT/DMS 이관"),
    ("PostgreSQL", "VACUUM/XID/bloat · 스트리밍 복제 failover · pgvector · 확장 통계"),
    ("MySQL·InnoDB", "Gap/Next-Key Lock · 데드락 로그 · Online DDL · 청크 삭제"),
    ("AWS·K8s", "RDS/Aurora 운영 패턴 · Terraform 재현 · CloudNativePG 3노드 HA"),
    ("AI×DB", "LLM SQL 3겹 가드레일 · 하이브리드 검색 · MCP 진단 서버(진행 중)"),
    ("통계×운영", "q-error · 조인 비용 모델 · 임계값/Z/MAD/EWMA/KS 비교"),
]

PRINCIPLES = [
    ("재현", "결론 전에 랩에서 같은 장애를 만든다. 70만 건 편향 데이터, 60만 dead tuple, 23회 failover."),
    ("측정", "전→후 숫자와 측정 창을 함께 적는다. 측정 방법을 말할 수 없는 숫자는 쓰지 않는다."),
    ("남김", "절차·알람·런북·테스트로 바꿔 남긴다. db-doctor 141 테스트, 알람 10종 + 런북, CI 계약 검증."),
]


def render_summary(posts, page, url_path, projects):
    nums = "".join(
        f'<li><b>{esc(v)}</b><span class="sm-k">{esc(k)}</span>'
        f'<span class="sm-s">{esc(s)}</span></li>'
        for v, k, s in METRICS
    )
    rows = []
    for p in projects:
        slug = _post_slug(posts, p)
        if slug:
            post_cell = f'<a href="/posts/{url_path(slug)}/">실측 글</a>'
        else:
            post_cell = "—"
        facts = " · ".join(esc(v) + " " + esc(k) for v, k in p["facts"][:3])
        rows.append(
            f'<tr><td class="sm-pj"><a href="{attr(p["repo"])}" rel="noopener">{esc(p["name"])}</a>'
            f'<span>{esc(p["kicker"])}</span></td>'
            f'<td>{esc(p["lead"])}</td>'
            f'<td class="sm-fact">{facts}</td>'
            f'<td class="sm-post">{post_cell}</td></tr>'
        )
    proj_rows = "".join(rows)
    stack = "".join(
        f'<div class="sm-stack-item"><h3>{esc(name)}</h3><p>{esc(s)}</p></div>'
        for name, s in STACK
    )
    prin = "".join(
        f'<li><b>{esc(k)}</b><span>{esc(v)}</span></li>' for k, v in PRINCIPLES
    )

    content = f"""
<article class="sm-sheet">
  <header class="sm-head">
    <div>
      <p class="sm-eyebrow">DBA · DATABASE RELIABILITY ENGINEER</p>
      <h1>미니데이터 <span>minidata</span></h1>
      <p class="sm-sub">Oracle·PostgreSQL·MySQL 운영 2년 반 (2024.07~) · 재현과 측정으로 장애를 줄이는 DBA</p>
    </div>
    <div class="sm-head-links">
      <a href="https://jjm14ggd-max.github.io/portfolio/">포트폴리오</a>
      <a href="https://jjm14ggd-max.github.io/roadmap/">노선도</a>
      <a href="https://github.com/jjm14ggd-max" rel="noopener">GitHub</a>
    </div>
  </header>

  <section class="sm-block">
    <h2>3줄 요약</h2>
    <ol class="sm-lines">
      <li><b>운영에서 출발했습니다.</b> 2024년 7월부터 Oracle 중심 운영 DB 의 성능 저하와 장애를 진단했고,
      같은 문제가 다시 나지 않도록 절차와 도구로 남기는 일을 했습니다.</li>
      <li><b>결론 전에 직접 재현합니다.</b> 70만 건 편향 데이터로 실행계획 변동을, PG 16.2 에서 failover RTO 를 23회,
      dead tuple·XID wraparound 를 실서버에서 쟀습니다. 이 블로그의 모든 숫자는 실험 조건과 원자료가 함께 있습니다.</li>
      <li><b>AI를 운영에 안전하게 붙입니다.</b> LLM 이 만든 SQL 을 AST·읽기 전용 세션·EXPLAIN 세 겹으로 거르고,
      읽기 전용 진단 CLI(db-doctor)로 장애 첫 5분을 자동화합니다. 같은 진단을 AI 에이전트가 호출하는
      MCP 서버로 넓히는 작업을 진행 중입니다.</li>
    </ol>
  </section>

  <section class="sm-block">
    <h2>핵심 수치 6</h2>
    <ul class="sm-metrics">{nums}</ul>
  </section>

  <section class="sm-block">
    <h2>프로젝트 {len(projects)}종 — 코드·원자료 공개</h2>
    <div class="sm-table-wrap">
      <table class="sm-table">
        <thead><tr><th>저장소</th><th>무엇을</th><th>측정값</th><th>글</th></tr></thead>
        <tbody>{proj_rows}</tbody>
      </table>
    </div>
    <p class="sm-caption">모든 저장소에 재현 스크립트·원자료 CSV·테스트가 함께 있습니다.
    실측 글 {len(posts)}편이 블로그에 있고, 노선도에서 역 단위로 연결됩니다.</p>
  </section>

  <section class="sm-block">
    <h2>다루는 것 — 도구 이름보다 무엇을 보고 판단하는지</h2>
    <div class="sm-stack">{stack}</div>
  </section>

  <section class="sm-block">
    <h2>일하는 방식</h2>
    <ul class="sm-principles">{prin}</ul>
  </section>

  <footer class="sm-foot">
    <p><b>지원 포지션</b> — 서비스 DBA · DBRE · 데이터 플랫폼 (PostgreSQL/Aurora 중심, 2~5년 차)</p>
    <p>이 요약의 모든 수치는 <a href="https://jjm14ggd-max.github.io/portfolio/">/portfolio/</a> 와
    <a href="https://jjm14ggd-max.github.io/roadmap/">/roadmap/</a> 에서 원문으로 확인할 수 있습니다.
    공부 기록(SQLP · AWS DB · SQL 30제)은 <a href="https://jjm14ggd-max.github.io/study/">/study/</a> 에 있습니다.</p>
    <p class="sm-print-hint">인쇄하거나 PDF 로 저장하려면 <button type="button" class="sm-print-btn" onclick="window.print()">PDF 로 저장 / 인쇄</button></p>
  </footer>
</article>"""

    desc = (
        "채용담당자용 1장 요약 — Oracle·PostgreSQL·MySQL 운영 DBA 미니데이터. 핵심 수치 6개, "
        f"프로젝트 {len(projects)}종, 다루는 스택과 일하는 방식."
    )
    return page("1장 요약 — 미니데이터", desc, "https://jjm14ggd-max.github.io/portfolio/summary/", content)


def _post_slug(posts, project):
    """PF_PROJECTS 의 post 값('06', '통계 01', 'P1')을 실제 글 slug 로 바꾼다."""
    key = (project.get("post") or "").strip()
    if not key:
        return None
    # 프로젝트 글은 series 표기가 없어서 slug 로 직접 찾는다.
    name = project["name"]
    if name == "db-doctor":
        return "2026-12-11-db-doctor-cli"
    if name == "ha-failover-lab":
        return "2026-12-11-pg-failover-rto"
    if name == "k8s-db-monitoring-lab":
        return "2026-12-11-k8s-cnpg-monitoring"
    if name == "ai-sql-guard-rag-lab":
        return "2026-12-11-ai-db-guardrail-rag-measure"
    if name == "pg-vacuum-xid-bloat-lab":
        return "2026-12-11-pg-vacuum-xid-bloat"
    if name == "db-stats-anomaly-lab":
        return "2026-12-11-stats-cardinality-gap"
    if name == "cdc-zero-downtime-lab":
        return "2026-12-11-zero-downtime-cutover-761ms"
    return None
