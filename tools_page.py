# -*- coding: utf-8 -*-
"""/tools/ — 무료 DBA 미니툴 5종 페이지.

build.py 가 page()/url_path() 를 넘겨 준다(순환 import 를 피하려고 인자로 받는다).
각 도구의 계산·진단 로직은 assets/tools/*.js 에 있고, 이 모듈은 HTML 만 만든다.
"""
from __future__ import annotations

import hashlib
import html
from pathlib import Path

ROOT = Path(__file__).resolve().parent
ASSETS = ROOT / "assets" / "tools"

KO_FI_SHOP = "https://ko-fi.com/minidata/shop"
KO_FI_BUNDLE = "https://ko-fi.com/s/49cace8326"
KO_FI_CHEAT = "https://ko-fi.com/s/8dc31f8af8"
LEAD = "/lead/"
PICKLE = "https://pickle.com/i/8558R5LFKW5W"
MUSE = "https://muse.ai/join"
MUSE_CODE = "GFS97W"
PAYHIP = "https://payhip.com/minidata"

TOOLS = [
    {
        "slug": "sql-checker",
        "no": "01",
        "name": "SQL 포맷터 & 위험 패턴 진단기",
        "short": "SQL 진단기",
        "lede": "SQL 을 붙여넣으면 서식이 정리되고, DBA 관점에서 위험한 패턴 15가지를 그 자리에서 짚습니다. "
                "SELECT *, 인덱스를 못 타는 좌변 가공, WHERE 빠진 UPDATE·DELETE 까지.",
        "card": "붙여넣으면 서식이 정리되고, SELECT *·좌변 가공·WHERE 누락 같은 위험 패턴을 바로 짚어 줍니다.",
        "js": "sql-checker.js",
        "badges": ["설치 없음", "서버 전송 없음", "규칙 15종", "PostgreSQL·MySQL·Oracle"],
    },
    {
        "slug": "db-size-calc",
        "no": "02",
        "name": "DB 테이블·인덱스 용량 계산기",
        "short": "용량 계산기",
        "lede": "컬럼 타입과 행 수를 넣으면 PostgreSQL·MySQL InnoDB·Oracle 의 예상 테이블·인덱스 크기와 "
                "여유율을 포함한 권장 디스크를 계산합니다. TOAST·오버플로로 빠지는 큰 컬럼도 따로 잡습니다.",
        "card": "컬럼 타입과 행 수로 테이블·인덱스 크기와 권장 디스크를 계산합니다. 엔진 3종 지원.",
        "js": "db-size-calc.js",
        "badges": ["엔진 3종", "페이지 구조 반영", "여유율·증가율", "12개월 예측"],
    },
    {
        "slug": "pii-masker",
        "no": "03",
        "name": "개인정보 마스킹(TDM)·정규식 테스트기",
        "short": "마스킹 테스트기",
        "lede": "로그·샘플 데이터에서 주민번호·카드·전화·이메일·계좌·IP·여권을 찾아 부분 마스킹, 전체 마스킹, "
                "가명 토큰(SHA-256)으로 바꿉니다. 체크섬·Luhn 검증으로 오탐을 걸러 냅니다.",
        "card": "로그에서 개인정보를 찾아 마스킹·가명처리합니다. 체크섬으로 오탐을 줄였습니다.",
        "js": "pii-masker.js",
        "badges": ["10개 유형", "체크섬·Luhn 검증", "가명 토큰", "브라우저에서만 처리"],
    },
    {
        "slug": "index-advisor",
        "no": "04",
        "name": "복합 인덱스 컬럼 순서 추천기",
        "short": "인덱스 추천",
        "lede": "WHERE·JOIN·ORDER BY 를 넣으면 등호 → 범위 → 정렬 순서로 복합 인덱스를 제안하고, "
                "열마다 왜 그 자리인지와 대안(정렬 회피·커버링)까지 보여 줍니다.",
        "card": "쿼리 조건을 넣으면 복합 인덱스 열 순서와 이유, CREATE INDEX 문을 만들어 줍니다.",
        "js": "index-advisor.js",
        "badges": ["왼쪽 접두 규칙", "등호→범위→정렬", "대안·커버링", "DDL 복사"],
    },
    {
        "slug": "explain-analyzer",
        "no": "05",
        "name": "PostgreSQL 실행계획 병목 분석기",
        "short": "실행계획 분석",
        "lede": "EXPLAIN ANALYZE 텍스트를 붙여넣으면 노드별 self time 과 비중, 계획 대비 실제 행 수 오차, "
                "Seq Scan·디스크 정렬·반복 조인을 짚어 병목과 할 일을 정리합니다.",
        "card": "EXPLAIN ANALYZE 를 붙여넣으면 병목 노드와 추정 오차, work_mem 부족을 표시합니다.",
        "js": "explain-analyzer.js",
        "badges": ["Seq Scan 탐지", "추정 오차 배수", "work_mem·반복 조인", "계획 트리"],
    },
]

TOOL_BY_SLUG = {t["slug"]: t for t in TOOLS}


def _hash(name: str) -> str:
    p = ASSETS / name
    if not p.exists():
        return "1"
    return hashlib.md5(p.read_bytes()).hexdigest()[:8]


def extra_head() -> str:
    return '<link rel="stylesheet" href="/assets/tools/tools.css?v=%s">' % _hash("tools.css")


def esc(s: str) -> str:
    return html.escape(s, quote=False)


def attr(s: str) -> str:
    return html.escape(s, quote=True)


def _badges(items, muted=()):
    out = []
    for b in items:
        cls = ' class="mute"' if b in muted else ""
        out.append("<li%s>%s</li>" % (cls, esc(b)))
    return '<ul class="tp-badges">%s</ul>' % "".join(out)


def _jsonld(name, desc, path, extra=None):
    import json

    data = {
        "@context": "https://schema.org",
        "@type": "WebApplication",
        "name": name,
        "description": desc,
        "url": "https://jjm14ggd-max.github.io" + path,
        "applicationCategory": "DeveloperApplication",
        "operatingSystem": "Any (browser)",
        "browserRequirements": "JavaScript",
        "offers": {"@type": "Offer", "price": "0", "priceCurrency": "KRW"},
        "author": {"@type": "Person", "name": "미니데이터"},
        "inLanguage": "ko",
    }
    if extra:
        data.update(extra)
    return '<script type="application/ld+json">%s</script>' % json.dumps(data, ensure_ascii=False)


def cta_block():
    """모든 도구 페이지 하단의 수익화·유입 동선."""
    cards = [
        (
            "KO-FI · DBA 실습팩",
            "MiniData DBA Practice Bundle",
            "정산 트래커 + DBA 체크리스트 + 진단 SQL 치트시트, 3종 묶음.",
            "$24",
            KO_FI_BUNDLE,
            "실습팩 보기",
        ),
        (
            "KO-FI · 진단 SQL",
            "Oracle DBA 진단 SQL 20선",
            "실무에서 실제로 돌리는 20개 쿼리와 기대 결과를 담은 PDF.",
            "$9",
            KO_FI_CHEAT,
            "치트시트 보기",
        ),
        (
            "무료 PDF",
            "이직·이관 프롬프트 10선 + 실행 체크리스트",
            "블로그 무료 자료 페이지에서 PDF 두 종을 바로 받을 수 있습니다.",
            "",
            LEAD,
            "무료 PDF 받기",
        ),
        (
            "초대장",
            "AI 비서 '피클' 초대 링크",
            "이 블로그의 글·도구·배포를 함께 굴리는 도구. 초대 링크로 시작하면 양쪽에 한도 티켓이 들어옵니다.",
            "",
            PICKLE,
            "초대장 받기",
        ),
    ]
    cards_html = ""
    for kicker, title, body, price, url, go in cards:
        cards_html += (
            '<a class="cta-card" href="%s"%s>'
            '<span class="kicker">%s</span><strong>%s</strong>'
            '<span class="body">%s</span>'
            "%s"
            '<span class="go">%s →</span></a>'
        ) % (
            attr(url),
            ' target="_blank" rel="noopener"' if url.startswith("http") else "",
            esc(kicker),
            esc(title),
            esc(body),
            '<span class="price">%s</span>' % esc(price) if price else "",
            esc(go),
        )
    muse = (
        '<a class="cta-card" href="%s" target="_blank" rel="noopener">'
        '<span class="kicker">MUSE 초대 코드</span>'
        "<strong>메타 개인 AI 에이전트 Muse</strong>"
        '<span class="body">가입 48시간 안에 코드를 넣으면 양쪽에 토큰 10억 개가 들어옵니다.</span>'
        '<span class="code-chip">코드 %s</span>'
        '<span class="go">Muse 시작하기 →</span></a>'
    ) % (attr(MUSE), esc(MUSE_CODE))
    cards_html += muse

    shop_url = KO_FI_SHOP
    return f"""<section class="tp-cta" aria-label="자료와 초대">
  <h2>더 깊이 쓰려면</h2>
  <p>도구는 무료로 계속 열어 둡니다. 실습팩·치트시트·무료 PDF 는 아래에 모아 두었습니다.</p>
  <div class="cta-grid">{cards_html}</div>
  <p style="margin-top:12px;font-size:13px;color:var(--muted)">
    카톡에 쓰는 캐릭터 이모티콘 <b>28세트</b> — <a href="https://store.line.me/stickershop/author/6897645" target="_blank" rel="noopener">LINE 스토어 '미니데이터'</a><br>
    캐릭터 이모티콘·다꾸 팩·DBA 키트 전체 — <a href="/shop/">jjm14ggd-max.github.io/shop</a> ·
    <a href="https://ko-fi.com/s/d5a2a67d9c" target="_blank" rel="noopener">무료 $0 실습 랩 받기</a><br>
    Ko-fi 상점 — <a href="{attr(shop_url)}" target="_blank" rel="noopener">ko-fi.com/minidata/shop</a> ·
    Payhip — <a href="{attr(PAYHIP)}" target="_blank" rel="noopener">payhip.com/minidata</a>
  </p>
</section>"""


def other_tools(current=""):
    cards = ""
    for t in TOOLS:
        if t["slug"] == current:
            continue
        cards += (
            '<a class="tool-card" href="/tools/%s/">'
            '<span class="tc-no">%s</span><h3>%s</h3><p>%s</p>'
            '<span class="tc-go">열기 →</span></a>'
        ) % (t["slug"], t["no"], esc(t["name"]), esc(t["card"]))
    title = "다른 도구" if current else "도구"
    return f'<section class="tp-sec"><h2>{title}</h2><div class="tool-cards">{cards}</div></section>'


def _hero(no, title, lede, badges, muted=()):
    return f"""<header class="tp-hero">
  <div class="wrap">
    <p class="tp-crumb"><a href="/tools/">도구</a> / <span>{esc(no)}</span></p>
    <h1>{('<span class="tp-no">%s</span>' % esc(no)) if no else ''}{esc(title)}</h1>
    <p class="tp-lede">{esc(lede)}</p>
    {_badges(badges, muted)}
  </div>
</header>"""


# ---------------------------------------------------------------------------
# 허브
# ---------------------------------------------------------------------------


def render_hub(page, url_path):
    cards = ""
    for t in TOOLS:  # 5종 전체를 허브에 노출한다.
        cards += (
            '<a class="tool-card" href="/tools/%s/">'
            '<span class="tc-no">%s</span><h3>%s</h3><p>%s</p>'
            '<span class="tc-go">바로 쓰기 →</span></a>'
        ) % (t["slug"], t["no"], esc(t["name"]), esc(t["card"]))

    content = (
        _hero(
            "",
            "무료 DBA 미니툴 5종",
            "SQL 진단, 용량 산정, 개인정보 마스킹, 복합 인덱스 설계, 실행계획 병목 분석 — "
            "운영에서 매주 쓰는 다섯 가지를 브라우저 도구로 만들었습니다. "
            "설치도 가입도 서버도 없고, 붙여넣은 SQL·스키마·로그·실행계획은 어디로도 전송되지 않습니다.",
            ["서버 없음", "가입 없음", "무료", "입력은 브라우저에서만"],
        )
        + f"""<div class="wrap tp-body">
  <section class="tp-sec" style="margin-top:6px">
    <h2>도구</h2>
    <p>각 도구는 이 블로그에서 직접 재현·측정한 기준을 코드로 옮긴 것입니다. 결과마다 근거 글과 검증 쿼리를 함께 붙였습니다.</p>
    <div class="tool-cards">{cards}</div>
  </section>

  <section class="tp-sec">
    <h2>왜 무료인가</h2>
    <div class="cards2">
      <div class="mini"><h3>도구는 글의 요약입니다</h3><p>규칙 하나하나가 실측 글에서 나왔습니다. 도구로 먼저 확인하고, 왜 그런지는 글에서 실행 계획과 수치로 확인하실 수 있습니다.</p></div>
      <div class="mini"><h3>서버가 없으니 안전합니다</h3><p>다섯 도구 모두 클라이언트 사이드 JavaScript 로만 동작합니다. SQL·스키마·로그·실행계획이 네트워크로 나가는 경로 자체가 없습니다.</p></div>
      <div class="mini"><h3>유료는 실습 자료로</h3><p>도구는 계속 무료입니다. 실습팩·치트시트·무료 PDF 는 아래 Ko-fi 상점과 무료 자료 페이지에 모아 두었습니다.</p></div>
      <div class="mini"><h3>오픈소스 근거</h3><p>같은 기준을 CLI·랩으로 옮긴 저장소도 공개했습니다 — <a href="https://github.com/jjm14ggd-max/db-doctor" target="_blank" rel="noopener">db-doctor</a>, <a href="https://github.com/jjm14ggd-max/ha-failover-lab" target="_blank" rel="noopener">ha-failover-lab</a>.</p></div>
    </div>
  </section>

  <section class="tp-sec">
    <h2>자주 묻는 것</h2>
    <details class="calc"><summary>입력한 SQL·스키마·로그가 저장되나요?</summary><div>아니요. 다섯 도구는 모두 브라우저 메모리에서만 계산합니다. 입력을 서버로 보내는 코드가 없고, 쿠키나 저장소에도 남기지 않습니다. 새로고침하면 사라집니다.</div></details>
    <details class="calc"><summary>진단 결과가 실행 계획과 같은 건가요?</summary><div>아닙니다. 진단기는 정적 패턴 검사입니다. 인덱스 사용 여부·행 수 추정은 실제 통계와 데이터 분포에 달려 있으므로, 실행 전에는 반드시 <code>EXPLAIN</code>(PostgreSQL·MySQL) 또는 <code>DBMS_XPLAN</code>(Oracle)으로 확인하세요.</div></details>
    <details class="calc"><summary>사내 교육·리뷰에 써도 되나요?</summary><div>네. 출처 표기 없이 사내 리뷰·교육 자료에 쓰셔도 됩니다. 다만 계산 결과는 구조 상수를 이용한 <b>추정</b>이므로, 실제 용량은 운영 DB에서 확인한 값과 함께 비교하시길 권합니다.</div></details>
  </section>

  {cta_block()}
</div>"""
        + _jsonld(
            "미니데이터 무료 DBA 미니툴",
            "SQL 위험 패턴 진단기, DB 테이블·인덱스 용량 계산기, 개인정보 마스킹 테스트기, 복합 인덱스 컬럼 순서 추천기, PostgreSQL 실행계획 병목 분석기 — 서버 없이 브라우저에서 도는 무료 DBA 도구 5종.",
            "/tools/",
        )
    )
    return page(
        "무료 DBA 미니툴 5종 — SQL 진단기·용량 계산기·마스킹·인덱스 추천·실행계획 분석 | 미니데이터",
        "서버 없이 브라우저에서 도는 무료 DBA 도구 5종. SQL 위험 패턴 진단, PostgreSQL·MySQL·Oracle 용량 계산, 개인정보 마스킹, 복합 인덱스 열 순서 추천, EXPLAIN ANALYZE 병목 분석을 설치 없이 씁니다.",
        "https://jjm14ggd-max.github.io/tools/",
        content,
        extra_head=extra_head(),
    )


# ---------------------------------------------------------------------------
# ① SQL 진단기
# ---------------------------------------------------------------------------


def render_sql_checker(page, url_path):
    tool = TOOL_BY_SLUG["sql-checker"]
    rules = [
        ("DBA-01", "치명", "WHERE 없는 UPDATE", "테이블 전체 갱신 · 전 구간 잠금"),
        ("DBA-02", "치명", "WHERE 없는 DELETE", "전체 삭제 · undo/redo 폭증"),
        ("DBA-03", "경고", "SELECT *", "커버링 인덱스 불가 · 네트워크/정렬 비용"),
        ("DBA-04", "경고", "LIKE '%…'", "앞이 열린 패턴은 인덱스 범위를 못 씀"),
        ("DBA-05", "경고", "WHERE 좌변 가공", "UPPER()·DATE()·형변환이 컬럼 통계를 가림"),
        ("DBA-06", "경고", "암묵적 형변환", "문자열↔숫자 비교 시 캐스팅으로 인덱스 상실"),
        ("DBA-07", "경고", "= NULL / <> NULL", "NULL 은 비교가 아니라 IS NULL"),
        ("DBA-08", "참고", "NOT IN (서브쿼리)", "NULL 하나로 결과 전체가 0건"),
        ("DBA-09", "참고", "콤마 조인", "조건 누락 시 카티션 곱"),
        ("DBA-10", "경고", "ORDER BY RANDOM()", "매번 전체 정렬"),
        ("DBA-11", "치명", "파괴적 DDL", "TRUNCATE·DROP 은 롤백이 안 되는 경우가 많음"),
        ("DBA-12", "참고", "ON 없는 JOIN", "카티션 곱 위험"),
        ("DBA-13", "참고", "SELECT 절 스칼라 서브쿼리", "행마다 1회씩 실행"),
        ("DBA-14", "참고", "WHERE 의 OR", "인덱스 두 개를 합치지 못함"),
        ("DBA-15", "참고", "FOR UPDATE", "잠금 범위·대기 정책 확인"),
    ]
    rows = "".join(
        '<tr><td class="mono">%s</td><td><span class="sev %s">%s</span></td><td>%s</td><td>%s</td></tr>'
        % (
            esc(rid),
            {"치명": "sev-critical", "경고": "sev-warn", "참고": "sev-info"}[sev],
            esc(sev),
            esc(title),
            esc(why),
        )
        for rid, sev, title, why in rules
    )

    content = (
        _hero(
            tool["no"],
            tool["name"],
            tool["lede"],
            tool["badges"],
        )
        + f"""<div class="wrap tp-body">
  <div class="tp-grid wide-left">
    <section class="panel">
      <div class="panel-head"><h2>SQL 입력</h2><span class="hint">Ctrl / ⌘ + Enter</span></div>
      <div class="panel-body">
        <label class="fld" for="sql-in">
          <span class="fld-label">SQL <span class="sub">— 여러 문장을 붙여넣어도 됩니다</span></span>
          <textarea id="sql-in" class="sql" spellcheck="false" aria-label="진단할 SQL"
            placeholder="SELECT * FROM orders WHERE ..."></textarea>
        </label>
        <div class="tp-bar">
          <button class="btn" id="btn-diag" type="button">진단 + 서식 정리</button>
          <button class="btn btn-ghost" id="btn-format" type="button">서식만</button>
          <button class="btn btn-ghost" id="btn-sample" type="button">예시 불러오기</button>
          <button class="btn btn-ghost" id="btn-clear" type="button">지우기</button>
        </div>
        <div id="fmt-wrap" hidden style="margin-top:16px">
          <div class="out-head">
            <strong>정리된 SQL</strong>
            <button class="btn btn-ghost btn-sm" id="btn-copy" type="button">복사</button>
          </div>
          <pre class="code" id="fmt-out"></pre>
        </div>
      </div>
      <div class="panel-foot">입력은 이 브라우저 메모리에서만 처리됩니다 · 서버 전송·저장 없음</div>
    </section>

    <section class="panel">
      <div class="panel-head"><h2>진단 결과</h2><span class="hint">DBA 규칙 15종</span></div>
      <div class="panel-body">
        <div id="diag-out">
          <div class="res-empty">SQL 을 붙여넣으면 여기에 진단 결과가 나옵니다.<br>입력은 브라우저 밖으로 나가지 않습니다.</div>
        </div>
      </div>
      <div class="panel-foot">등급 A~D · 항목마다 수정 예시와 근거 글 링크</div>
    </section>
  </div>

  <section class="tp-sec">
    <h2>무엇을 보는가</h2>
    <p>운영 SQL 리뷰에서 실제로 되돌아오는 지적만 규칙으로 만들었습니다. 각 규칙은 이 블로그의 실측 글에서 출발했습니다.</p>
    <div class="tbl-wrap">
      <table class="tbl">
        <thead><tr><th>규칙</th><th>위험도</th><th>패턴</th><th>왜 문제인가</th></tr></thead>
        <tbody>{rows}</tbody>
      </table>
    </div>
    <div class="note" style="margin-top:14px">
      <b>잡지 못하는 것</b> — 실행 계획, 통계 신선도, 락 경합, 데이터 분포(선택도)는 정적 검사로 알 수 없습니다.
      이 도구는 “실행 전에 사람이 한 번 볼 목록”을 만들어 주는 용도이고, 판단의 마지막은 <code>EXPLAIN</code> 과 실제 지표입니다.
      <a href="/posts/2026-12-11-stats-explain-buffers/">EXPLAIN BUFFERS 읽는 법 →</a>
    </div>
  </section>

  {other_tools("sql-checker")}
  {cta_block()}
</div>"""
        + _jsonld(
            "SQL 포맷터 & 위험 패턴 진단기",
            "SQL 을 붙여넣으면 서식을 정리하고 SELECT *, 좌변 가공, WHERE 누락, 암묵적 형변환 등 DBA 위험 패턴 15종을 즉시 진단합니다.",
            "/tools/sql-checker/",
        )
        + '<script src="/assets/tools/sql-checker.js?v=%s" defer></script>' % _hash(tool["js"])
    )
    return page(
        "SQL 포맷터 & 위험 패턴 진단기 — 무료 | 미니데이터",
        "SQL 을 붙여넣으면 서식 정리와 함께 SELECT *, 인덱스를 못 타는 좌변 가공, WHERE 빠진 UPDATE·DELETE 등 위험 패턴 15종을 바로 진단합니다.",
        "https://jjm14ggd-max.github.io/tools/sql-checker/",
        content,
        extra_head=extra_head(),
    )


# ---------------------------------------------------------------------------
# ② 용량 계산기
# ---------------------------------------------------------------------------


def render_db_size(page, url_path):
    tool = TOOL_BY_SLUG["db-size-calc"]
    type_opts = [
        ("bigint", "bigint (8B)"),
        ("int", "int (4B)"),
        ("smallint", "smallint (2B)"),
        ("numeric", "numeric(p,s)"),
        ("real", "real (4B)"),
        ("double", "double (8B)"),
        ("boolean", "boolean (1B)"),
        ("date", "date (4B)"),
        ("timestamp", "timestamp (8B)"),
        ("uuid", "uuid (16B)"),
        ("char", "char(n)"),
        ("varchar", "varchar(n) 평균"),
        ("text", "text/json 평균"),
        ("blob", "bytea/blob 평균"),
    ]
    key_opts = [
        ("bigint", "bigint (8B)"),
        ("int", "int (4B)"),
        ("smallint", "smallint (2B)"),
        ("uuid", "uuid (16B)"),
        ("timestamp", "timestamp (8B)"),
        ("varchar40", "varchar 40B"),
        ("varchar100", "varchar 100B"),
        ("text64", "text 해시 64B"),
    ]
    type_html = "".join('<option value="%s">%s</option>' % (attr(v), esc(l)) for v, l in type_opts)
    key_html = "".join('<option value="%s">%s</option>' % (attr(v), esc(l)) for v, l in key_opts)

    content = (
        _hero(tool["no"], tool["name"], tool["lede"], tool["badges"])
        + f"""<div class="wrap tp-body">
  <div class="tp-grid wide-left">
    <section class="panel">
      <div class="panel-head"><h2>스키마 입력</h2><span class="hint">값을 바꾸면 바로 다시 계산됩니다</span></div>
      <div class="panel-body">
        <div class="row3">
          <label class="fld"><span class="fld-label">엔진</span>
            <select id="ds-engine" aria-label="DB 엔진">
              <option value="pg">PostgreSQL 16</option>
              <option value="mysql">MySQL 8 InnoDB</option>
              <option value="oracle">Oracle 19c</option>
            </select>
          </label>
          <label class="fld"><span class="fld-label">행 수</span>
            <input type="number" id="ds-rows" min="0" step="1000" value="1000000" aria-label="행 수">
          </label>
          <label class="fld"><span class="fld-label">월 증가율 %</span>
            <input type="number" id="ds-growth" min="0" step="1" value="8" aria-label="월 증가율">
          </label>
        </div>
        <div class="row3">
          <label class="fld"><span class="fld-label">예측 개월</span>
            <input type="number" id="ds-months" min="0" max="120" step="1" value="12" aria-label="예측 개월">
          </label>
          <label class="fld"><span class="fld-label">디스크 여유율 % <span class="sub">백업·복제·블로트</span></span>
            <input type="number" id="ds-headroom" min="0" max="300" step="5" value="30" aria-label="여유율">
          </label>
          <div class="fld"><span class="fld-label">프리셋</span>
            <div class="tp-bar">
              <button class="btn btn-ghost btn-sm" type="button" data-preset="posts">게시글 100만</button>
              <button class="btn btn-ghost btn-sm" type="button" data-preset="orders">주문 5천만</button>
              <button class="btn btn-ghost btn-sm" type="button" data-preset="logs">로그 1억</button>
            </div>
          </div>
        </div>

        <div class="fld-label" style="margin-top:6px">컬럼 <span class="sub">— 가변 길이는 “평균 바이트”로 (한글 UTF-8 = 글자당 3B)</span></div>
        <div class="tbl-wrap">
          <table class="tbl">
            <thead><tr><th class="col-name">이름</th><th class="col-type">타입</th><th class="col-size">크기/평균</th><th>NULL</th><th class="c-del"></th></tr></thead>
            <tbody id="ds-cols"></tbody>
          </table>
        </div>
        <div class="tp-bar" style="margin-top:10px">
          <button class="btn btn-ghost btn-sm" type="button" id="ds-add-col">+ 컬럼 추가</button>
        </div>

        <div class="fld-label" style="margin-top:18px">인덱스 <span class="sub">— 키 타입 × 컬럼 수로 엔트리 크기를 잡습니다</span></div>
        <div class="tbl-wrap">
          <table class="tbl">
            <thead><tr><th class="col-name">이름</th><th class="col-type">키 타입</th><th class="col-size">컬럼 수</th><th>유니크</th><th class="c-del"></th></tr></thead>
            <tbody id="ds-idx"></tbody>
          </table>
        </div>
        <div class="tp-bar" style="margin-top:10px">
          <button class="btn btn-ghost btn-sm" type="button" id="ds-add-idx">+ 인덱스 추가</button>
        </div>
      </div>
      <div class="panel-foot">스키마는 저장되지 않습니다 · 새로고침하면 사라집니다</div>
    </section>

    <section class="panel">
      <div class="panel-head"><h2>예상 용량</h2><span class="hint">추정치 ±10~20%</span></div>
      <div class="panel-body">
        <div id="ds-out">
          <div class="res-empty">행 수와 컬럼을 입력하면 예상 용량이 계산됩니다.</div>
        </div>
      </div>
      <div class="panel-foot">실측은 아래 검증 쿼리로 확인하세요</div>
    </section>
  </div>

  <section class="tp-sec">
    <h2>계산식과 가정</h2>
    <p>용량은 “행 크기 × 행 수 ÷ 페이지 크기”로 잡고, 엔진마다 실제 저장 구조의 헤더·채움률을 반영했습니다. 숨기지 않고 그대로 적습니다.</p>
    <details class="calc" open>
      <summary>엔진별 상수</summary>
      <div>
        <ul>
          <li><b>PostgreSQL 16</b> — 페이지 8KB, 튜플 헤더 23B + NULL 비트맵 + 아이템 포인터 4B, 페이지를 꽉 채우는 기준(갱신 블로트는 여유율로 흡수), B-Tree 엔트리 = 키 + 16B.</li>
          <li><b>MySQL 8 InnoDB</b> — 페이지 16KB, 레코드 헤더 18B(5B 헤더 + 6B TRX_ID + 7B ROLL_PTR), 클러스터드 인덱스에 PK 8B, 리프 채움 15/16, 세컨더리 엔트리 = 키 + 13B(PK 포함).</li>
          <li><b>Oracle 19c</b> — 블록 8KB, 로우 헤더 3B + 컬럼 수 바이트, PCTFREE 10%, 인덱스 엔트리 = 키 + 11B(rowid 6B 포함).</li>
          <li><b>가변 길이</b> — 길이 헤더를 더하고, 2KB 를 넘으면 TOAST/오버플로 영역으로 따로 계산합니다.</li>
          <li><b>권장 디스크</b> — (테이블 + 인덱스 + TOAST) × (1 + 여유율). 여유율은 백업·복제본·블로트·임시 정렬 공간을 함께 보는 값입니다.</li>
        </ul>
      </div>
    </details>
    <details class="calc">
      <summary>실제 크기와 비교하는 쿼리</summary>
      <div>
        <pre class="code">-- PostgreSQL
SELECT pg_size_pretty(pg_total_relation_size('orders'))       AS total,
       pg_size_pretty(pg_relation_size('orders'))             AS heap,
       pg_size_pretty(pg_indexes_size('orders'))              AS indexes;

-- MySQL
SELECT table_name,
       ROUND(data_length / 1024 / 1024, 1)  AS data_mb,
       ROUND(index_length / 1024 / 1024, 1) AS index_mb
FROM information_schema.tables
WHERE table_schema = 'shop' AND table_name = 'orders';

-- Oracle
SELECT segment_name, segment_type,
       ROUND(bytes / 1024 / 1024, 1) AS mb
FROM   user_segments
WHERE  segment_name IN ('ORDERS', 'IDX_ORDERS_CREATED');</pre>
      </div>
    </details>
    <div class="note" style="margin-top:14px">
      <b>운영에서 자주 틀리는 지점</b> — 인덱스는 컬럼 순서와 중복도에 따라 실제 크기가 달라지고,
      PostgreSQL 은 갱신이 많으면 테이블이 1.2~1.5배로 불어납니다. 계산값은 “처음 잡는 디스크 산정”에 쓰고,
      운영 중에는 <a href="/posts/2026-12-13_pg-autovacuum-bloat-wraparound/">블로트 측정</a>과
      <a href="/posts/2026-12-11-innodb-buffer-pool-redo-sizing/">InnoDB 사이징</a> 글로 이어서 확인하세요.
    </div>
  </section>

  {other_tools("db-size-calc")}
  {cta_block()}
</div>"""
        + _jsonld(
            "DB 테이블·인덱스 용량 계산기",
            "컬럼 타입과 행 수로 PostgreSQL·MySQL InnoDB·Oracle 의 예상 테이블·인덱스 크기와 권장 디스크 용량을 계산합니다.",
            "/tools/db-size-calc/",
        )
        + '<script src="/assets/tools/db-size-calc.js?v=%s" defer></script>' % _hash(tool["js"])
    )
    # 옵션 목록은 JS 가 만든다. 위 type_html/key_html 은 서버 렌더 폴백용으로만 쓰지 않는다.
    _ = (type_html, key_html)
    return page(
        "DB 테이블·인덱스 용량 계산기 — PostgreSQL·MySQL·Oracle | 미니데이터",
        "컬럼 타입·행 수·인덱스로 테이블과 인덱스 예상 크기, 여유율을 포함한 권장 디스크, 12개월 후 용량을 계산합니다. 설치 없이 브라우저에서.",
        "https://jjm14ggd-max.github.io/tools/db-size-calc/",
        content,
        extra_head=extra_head(),
    )


# ---------------------------------------------------------------------------
# ③ 개인정보 마스킹
# ---------------------------------------------------------------------------

PII_OPTIONS = [
    ("rrn", "주민등록번호", True),
    ("card", "카드번호", True),
    ("passport", "여권번호", True),
    ("bizno", "사업자등록번호", True),
    ("mobile", "휴대전화", True),
    ("tel", "일반전화", True),
    ("account", "계좌번호", True),
    ("email", "이메일", True),
    ("ip", "IP 주소", True),
    ("name", "이름(문맥 기반)", True),
]


def render_pii(page, url_path):
    tool = TOOL_BY_SLUG["pii-masker"]
    opts = ""
    for key, label, on in PII_OPTIONS:
        opts += (
            '<label class="pii-opt"><input type="checkbox" class="pii-pat" data-key="%s"%s> %s</label>'
            % (attr(key), " checked" if on else "", esc(label))
        )

    content = (
        _hero(tool["no"], tool["name"], tool["lede"], tool["badges"])
        + f"""<div class="wrap tp-body">
  <div class="tp-grid">
    <section class="panel">
      <div class="panel-head"><h2>샘플 텍스트 / 로그</h2><span class="hint">입력 즉시 마스킹</span></div>
      <div class="panel-body">
        <label class="fld" for="pii-in">
          <span class="fld-label">검사할 텍스트 <span class="sub">— 로그·샘플 데이터·CSV 한 줄</span></span>
          <textarea id="pii-in" spellcheck="false" aria-label="검사할 텍스트" style="min-height:220px"></textarea>
        </label>
        <div class="fld">
          <span class="fld-label">탐지할 유형</span>
          <div class="pii-opts">{opts}</div>
        </div>
        <div class="row2">
          <label class="fld"><span class="fld-label">마스킹 방식</span>
            <select id="pii-mode" aria-label="마스킹 방식">
              <option value="partial">부분 마스킹 (형태 유지)</option>
              <option value="full">전체 마스킹 (****)</option>
              <option value="token">가명 토큰 (SHA-256)</option>
            </select>
          </label>
          <label class="fld" id="pii-salt-wrap" hidden><span class="fld-label">가명키(salt) <span class="sub">운영에서는 별도 보관</span></span>
            <input type="text" id="pii-salt" value="minidata-tdm" aria-label="가명키">
          </label>
        </div>
        <div class="tp-bar">
          <button class="btn btn-ghost" id="pii-sample" type="button">예시 불러오기</button>
          <button class="btn btn-ghost" id="pii-clear" type="button">지우기</button>
        </div>
      </div>
      <div class="panel-foot">입력은 브라우저 메모리에서만 처리 · 전송·저장 없음</div>
    </section>

    <section class="panel">
      <div class="panel-head"><h2>마스킹 결과</h2><span class="hint">원문은 다시 표시하지 않습니다</span></div>
      <div class="panel-body">
        <div id="pii-stats"></div>
        <div id="pii-table" style="margin-top:12px"></div>
        <div class="out-head" style="margin-top:16px">
          <strong>마스킹된 텍스트</strong>
          <span class="tp-bar">
            <button class="btn btn-ghost btn-sm" id="pii-copy" type="button">복사</button>
            <button class="btn btn-ghost btn-sm" id="pii-download" type="button">.txt 저장</button>
          </span>
        </div>
        <pre class="code" id="pii-masked" style="max-height:420px;white-space:pre-wrap;overflow-wrap:anywhere"></pre>
      </div>
      <div class="panel-foot">검출 목록·건수·검증 결과는 위 표에 요약됩니다</div>
    </section>
  </div>

  <section class="tp-sec">
    <h2>TDM(테스트 데이터 관리)에서 이 도구가 하는 일</h2>
    <p>개발·검증 환경으로 데이터를 내릴 때의 순서는 늘 같습니다. 이 도구는 그중 <b>탐지와 마스킹 규칙 검증</b>을 담당합니다.</p>
    <div class="cards2">
      <div class="mini"><h3>1. 탐지</h3><p>주민번호·카드·계좌·전화·이메일·여권·IP·이름을 정규식으로 찾고, 주민번호 체크섬·카드 Luhn·사업자번호 체크섬으로 형식을 검증합니다. 형식이 틀린 값은 “오탐 가능”으로 표시해 규칙을 다듬을 수 있게 했습니다.</p></div>
      <div class="mini"><h3>2. 마스킹 / 가명처리</h3><p>부분 마스킹은 형태를 남겨 화면·디버깅에 쓰고, 가명 토큰은 같은 값이 같은 토큰이 되도록 SHA-256(salt + 값)으로 만들어 조인·집계가 유지됩니다.</p></div>
      <div class="mini"><h3>3. 반출 전 확인</h3><p>마스킹 후 텍스트를 복사해 다시 검사해 보세요. 남은 건수가 0이 될 때까지 규칙을 조정하는 것이 실무의 마지막 단계입니다.</p></div>
      <div class="mini"><h3>4. 운영에서는 컬럼 암호화까지</h3><p>화면·로그 마스킹은 1차 방어입니다. DB 안의 값 자체는 컬럼 암호화·접근 통제가 필요합니다 — <a href="/posts/2026-12-11-safedb-tdm-informatica-governance/">3계층 거버넌스 글</a>.</p></div>
    </div>
    <div class="note privacy" style="margin-top:14px">
      <b>한계</b> — 정규식은 주소·차량번호·희망근무지 같은 자유 서술형 개인정보를 잡지 못합니다.
      이 도구의 통과는 “개인정보가 없다”는 보증이 아니라 “알려진 형식은 지웠다”는 뜻입니다. 반출 승인 전에는 사람이 한 번 더 보세요.
    </div>
  </section>

  {other_tools("pii-masker")}
  {cta_block()}
</div>"""
        + _jsonld(
            "개인정보 마스킹(TDM)·정규식 테스트기",
            "로그·샘플 텍스트에서 주민등록번호, 카드번호, 전화, 이메일, 계좌, IP, 여권번호를 탐지해 부분 마스킹·전체 마스킹·가명 토큰으로 변환합니다.",
            "/tools/pii-masker/",
        )
        + '<script src="/assets/tools/pii-masker.js?v=%s" defer></script>' % _hash(tool["js"])
    )
    return page(
        "개인정보 마스킹 테스트기 — 주민번호·카드·전화 탐지와 가명처리 | 미니데이터",
        "로그에서 주민등록번호·카드번호·전화·이메일·계좌를 찾아 부분 마스킹, 전체 마스킹, SHA-256 가명 토큰으로 바꿉니다. 체크섬·Luhn 검증 포함, 브라우저에서만 처리.",
        "https://jjm14ggd-max.github.io/tools/pii-masker/",
        content,
        extra_head=extra_head(),
    )


# ---------------------------------------------------------------------------
# ④ 복합 인덱스 컬럼 순서 추천기
# ---------------------------------------------------------------------------

def render_index_advisor(page, url_path):
    tool = TOOL_BY_SLUG["index-advisor"]
    roles = [
        ("등호(=)", "eq", "인덱스 앞자리", "값 하나로 범위를 한 점으로 좁힙니다. 여러 개면 순서를 바꿔도 이 쿼리에선 같습니다."),
        ("IN 목록", "eq", "인덱스 앞자리", "등호 여러 개를 한 번에 훑는 것과 같습니다. 값이 수백 개를 넘으면 범위 스캔에 가까워집니다."),
        ("조인 등호", "join", "인덱스 앞자리 · 조인 열", "Nested Loop 안쪽에서 매 행마다 찾는 값입니다. 반복 회수만큼 이득이 커집니다."),
        ("범위(>, BETWEEN)", "range", "등호 뒤 한 자리", "범위를 좁힌 뒤의 열은 인덱스에서 정렬·범위 역할을 하지 못합니다. 범위는 하나만."),
        ("접두 LIKE 'abc%'", "range", "등호 뒤 한 자리", "문자열 앞부분 일치만 범위 스캔입니다. PostgreSQL 은 로캘이 C 가 아니면 text_pattern_ops 가 필요합니다."),
        ("IS NULL", "eq", "인덱스 앞자리", "등호처럼 찾을 수 있지만 NULL 이 적을 때만 선택도가 있습니다."),
        ("ORDER BY 열", "order", "등호·범위 뒤", "앞자리가 등호로 고정돼야 인덱스 순서가 정렬을 대신합니다(Sort 노드 제거)."),
        ("좌변 가공·부정·'%abc'", "skip", "인덱스 못 씀", "함수·캐스트로 감싼 열, ≠·NOT IN, 앞이 열린 LIKE 는 범위 탐색이 안 됩니다."),
    ]
    role_rows = "".join(
        '<tr><td class="mono">%s</td><td><span class="sev %s">%s</span></td><td>%s</td><td>%s</td></tr>'
        % (
            esc(name),
            {"eq": "sev-ok", "join": "sev-ok", "range": "sev-info", "order": "sev-info", "skip": "sev-warn"}[kind],
            esc({"eq": "등호", "join": "조인", "range": "범위", "order": "정렬", "skip": "사용 불가"}[kind]),
            esc(place),
            esc(why),
        )
        for name, kind, place, why in roles
    )

    content = (
        _hero(tool["no"], tool["name"], tool["lede"], tool["badges"])
        + f"""<div class="wrap tp-body">
  <div class="tp-grid wide-left">
    <section class="panel">
      <div class="panel-head"><h2>쿼리 입력</h2><span class="hint">Ctrl / ⌘ + Enter</span></div>
      <div class="panel-body">
        <label class="fld" for="ia-in">
          <span class="fld-label">SQL <span class="sub">— WHERE·JOIN·ORDER BY 가 들어 있는 한 문장</span></span>
          <textarea id="ia-in" class="sql" spellcheck="false" aria-label="인덱스를 설계할 SQL"
            placeholder="SELECT * FROM orders WHERE status = 'PAID' AND created_at >= '2026-11-01' ORDER BY created_at DESC"></textarea>
        </label>
        <div class="tp-bar">
          <button class="btn" id="ia-run" type="button">인덱스 추천</button>
          <button class="btn btn-ghost" id="ia-sample" type="button">예시 불러오기</button>
          <button class="btn btn-ghost" id="ia-clear" type="button">지우기</button>
        </div>
        <p class="fld-label" style="margin-top:14px">해석하는 조건</p>
        <div class="ia-legend">
          <span>= · IN · IS NULL</span><span>&gt; · &lt; · BETWEEN</span><span>접두 LIKE</span>
          <span>JOIN … ON</span><span>ORDER BY</span><span>함수·캐스트 감지</span>
        </div>
      </div>
      <div class="panel-foot">입력은 이 브라우저 메모리에서만 처리됩니다 · 서버 전송·저장 없음</div>
    </section>

    <section class="panel">
      <div class="panel-head"><h2>추천 결과</h2><span class="hint">등호 → 범위 → 정렬</span></div>
      <div class="panel-body">
        <div id="ia-out">
          <div class="res-empty">쿼리를 붙여넣으면 여기에 추천 인덱스 순서와<br>CREATE INDEX 문이 나옵니다.</div>
        </div>
      </div>
      <div class="panel-foot">결과는 정적 해석입니다 · 실제 선택도는 통계로 확인하세요</div>
    </section>
  </div>

  <section class="tp-sec">
    <h2>열 순서를 정하는 규칙</h2>
    <p>복합 인덱스는 <b>왼쪽부터</b>만 쓸 수 있습니다(<code>(a, b, c)</code> 인덱스는 <code>a</code>, <code>a+b</code>, <code>a+b+c</code> 조건에만 범위 탐색이 됩니다).
    그래서 “자주 쓰는 등호 조건을 앞에, 범위는 하나, 정렬 열은 그 뒤에”가 기본 순서입니다.</p>
    <div class="tbl-wrap">
      <table class="tbl">
        <thead><tr><th>조건</th><th>분류</th><th>자리</th><th>이유</th></tr></thead>
        <tbody>{role_rows}</tbody>
      </table>
    </div>
    <div class="cards2" style="margin-top:16px">
      <div class="mini"><h3>등호 열의 순서는 이 쿼리에선 거의 같습니다</h3><p>모두 등호면 인덱스는 어느 순서로도 같은 범위를 잡습니다. 순서는 <b>다른 쿼리와 인덱스를 공유</b>하거나 <b>선택도(값이 얼마나 고른지)</b>가 크게 다를 때 의미가 생깁니다. 그래서 이 도구는 선택도가 높은 열을 앞에 두라는 일반론을 이유와 함께 적고, 실제 측정은 EXPLAIN 으로 확인하라고 안내합니다.</p></div>
      <div class="mini"><h3>범위 뒤의 열은 필터입니다</h3><p><code>(status, created_at, user_id)</code> 에서 <code>created_at &gt; …</code> 는 범위 열이라, 그 뒤의 <code>user_id</code> 는 인덱스 안에서 범위를 좁히지 못하고 필터로만 남습니다. 그 열을 살리려면 범위를 뒤로 옮기거나 INCLUDE 로 커버링하세요.</p></div>
      <div class="mini"><h3>정렬을 인덱스에 맡기기</h3><p><code>WHERE a = ? ORDER BY b</code> 는 <code>(a, b)</code> 인덱스로 Sort 노드를 없앱니다. 대신 <code>b</code> 에도 범위 조건이 있으면 둘 중 하나만 인덱스 순서를 쓸 수 있어, 어느 쪽이 비쌀지 비교해야 합니다. 도구가 A안(필터)과 B안(정렬)을 함께 제시하는 이유입니다.</p></div>
      <div class="mini"><h3>인덱스도 비용입니다</h3><p>열을 4개 넘기면 크기·쓰기·VACUUM 비용이 커지고 캐시 적중이 떨어집니다. 읽기 쿼리 하나 때문에 쓰기 부하를 크게 늘리는지 늘 확인하세요. 갱신이 많은 테이블이면 <code>CREATE INDEX CONCURRENTLY</code> 로 락 없이 만들고, 만든 뒤 <code>pg_stat_user_indexes.idx_scan</code> 으로 실제로 쓰이는지 보세요.</p></div>
    </div>
  </section>

  <section class="tp-sec">
    <h2>인덱스를 만든 뒤 확인하는 쿼리</h2>
    <details class="calc" open>
      <summary>지금 있는 인덱스와 사용 횟수</summary>
      <div>
        <pre class="code">-- 테이블의 인덱스 정의(PostgreSQL)
SELECT indexname, indexdef
FROM   pg_indexes
WHERE  schemaname = 'public' AND tablename = 'orders';

-- 실제로 스캔된 횟수 — 0에 가까우면 지울 후보
SELECT relname, indexrelname, idx_scan, idx_tup_read
FROM   pg_stat_user_indexes
WHERE  relname = 'orders'
ORDER  BY idx_scan DESC;

-- 락 없이 만들기(운영 중)
CREATE INDEX CONCURRENTLY idx_orders_status_created
    ON orders (status, created_at DESC);</pre>
      </div>
    </details>
    <details class="calc">
      <summary>만든 인덱스가 실제로 선택되는지</summary>
      <div>
        <pre class="code">EXPLAIN (ANALYZE, BUFFERS)
SELECT id, created_at FROM orders
WHERE status = 'PAID' AND created_at &gt;= '2026-11-01'
ORDER BY created_at DESC
LIMIT 50;
-- Index Scan using idx_orders_status_created → 기대한 인덱스를 탑니다
-- Seq Scan 이면 선택도·통계를 먼저 보세요(ANALYZE, pg_stats)</pre>
        <p style="margin:8px 0 0;font-size:13px;color:var(--text-soft)">나온 실행계획은 <a href="/tools/explain-analyzer/">실행계획 병목 분석기</a>에 붙이면 노드별 시간과 추정 오차로 정리됩니다.</p>
      </div>
    </details>
    <div class="note" style="margin-top:14px">
      <b>이 도구가 하지 않는 것</b> — 데이터 분포·선택도를 실제로 재지 않습니다. 같은 SQL 이라도 값 분포에 따라 최적 순서가 달라지므로,
      제안은 “후보와 이유”이고 최종 판단은 <code>EXPLAIN (ANALYZE, BUFFERS)</code> 와 <code>pg_stats</code> 로 하셔야 합니다.
      조건 자체의 위험(WHERE 없는 UPDATE, 좌변 가공)은 <a href="/tools/sql-checker/">SQL 진단기</a>에서 먼저 보세요.
    </div>
  </section>

  {other_tools("index-advisor")}
  {cta_block()}
</div>"""
        + _jsonld(
            "복합 인덱스 컬럼 순서 추천기",
            "WHERE·JOIN·ORDER BY 조건을 넣으면 복합 인덱스 열 순서를 추천하고 이유와 CREATE INDEX 문, 정렬 회피·커버링 대안을 보여 줍니다.",
            "/tools/index-advisor/",
        )
        + '<script src="/assets/tools/index-advisor.js?v=%s" defer></script>' % _hash(tool["js"])
    )
    return page(
        "복합 인덱스 컬럼 순서 추천기 — 무료 | 미니데이터",
        "쿼리의 WHERE·JOIN·ORDER BY 를 읽어 복합 인덱스 열 순서를 추천합니다. 등호→범위→정렬 규칙, 정렬 회피안, 커버링 INCLUDE 와 CREATE INDEX 문까지 브라우저에서.",
        "https://jjm14ggd-max.github.io/tools/index-advisor/",
        content,
        extra_head=extra_head(),
    )


# ---------------------------------------------------------------------------
# ⑤ PostgreSQL 실행계획 병목 분석기
# ---------------------------------------------------------------------------

def render_explain(page, url_path):
    tool = TOOL_BY_SLUG["explain-analyzer"]
    signals = [
        ("Seq Scan", "스캔 행 1,000 이상", "Filter 열을 인덱스 앞자리로 · 조건이 좁으면 부분 인덱스"),
        ("행 수 추정 오차", "계획 대비 실제 10배 이상", "ANALYZE · 통계 목표 상향 · 상관 열은 CREATE STATISTICS"),
        ("필터 낭비", "버린 행이 반환 행의 5배 이상", "조건을 인덱스 술어로 옮기기 · 열 순서 재검토"),
        ("디스크 정렬", "Sort Method: external merge", "work_mem 상향 또는 ORDER BY 를 인덱스로 대체"),
        ("Hash 배치", "Batches 2 이상", "work_mem 상향 · 조인 순서·조인 열 조정"),
        ("반복 조인", "loops 100 이상 & 비중 15% 이상", "안쪽 조인 열 인덱스 · Hash Join 검토"),
        ("힙 조회", "Index Only Scan 인데 Heap Fetches 1,000 이상", "VACUUM 으로 Visibility Map 갱신"),
        ("캐시 미스", "read 5,000 블록 이상 & 읽기 비중 30% 이상", "반복 실행으로 확인 · 인덱스·버퍼 크기 검토"),
    ]
    sig_rows = "".join(
        '<tr><td><span class="sev sev-warn">%s</span></td><td class="mono">%s</td><td>%s</td></tr>'
        % (esc(a), esc(b), esc(c))
        for a, b, c in signals
    )

    content = (
        _hero(tool["no"], tool["name"], tool["lede"], tool["badges"])
        + f"""<div class="wrap tp-body">
  <div class="tp-grid wide-left">
    <section class="panel">
      <div class="panel-head"><h2>실행계획 붙여넣기</h2><span class="hint">Ctrl / ⌘ + Enter</span></div>
      <div class="panel-body">
        <label class="fld" for="ec-in">
          <span class="fld-label">EXPLAIN / EXPLAIN ANALYZE 텍스트</span>
          <textarea id="ec-in" class="sql" spellcheck="false" aria-label="분석할 실행계획"
            placeholder="EXPLAIN (ANALYZE, BUFFERS) SELECT … 실행 결과를 그대로 붙여넣으세요"></textarea>
        </label>
        <div class="tp-bar">
          <button class="btn" id="ec-run" type="button">병목 분석</button>
          <button class="btn btn-ghost" id="ec-sample" type="button">예시 불러오기</button>
          <button class="btn btn-ghost" id="ec-clear" type="button">지우기</button>
        </div>
      </div>
      <div class="panel-foot">계획 텍스트는 브라우저 메모리에서만 처리 · 서버 전송 없음</div>
    </section>

    <section class="panel">
      <div class="panel-head"><h2>병목 결과</h2><span class="hint">self time · 추정 오차 기준</span></div>
      <div class="panel-body">
        <div id="ex-out">
          <div class="res-empty">계획을 붙여넣으면 노드별 시간 비중과<br>병목 · 할 일이 여기에 나옵니다.</div>
        </div>
      </div>
      <div class="panel-foot">치명 · 주의 · 참고 순으로 정리합니다</div>
    </section>
  </div>

  <section class="tp-sec">
    <h2>짚는 신호와 판단 기준</h2>
    <p>실행계획을 눈으로 읽을 때 사람이 매번 같은 곳을 봅니다. 그 기준을 규칙으로 옮겼습니다. 임계값은 “여기서부터는 확인해 볼 만하다”는 선이고, 절대 기준이 아닙니다.</p>
    <div class="tbl-wrap">
      <table class="tbl">
        <thead><tr><th>신호</th><th>판단 기준</th><th>할 일</th></tr></thead>
        <tbody>{sig_rows}</tbody>
      </table>
    </div>
    <div class="cards2" style="margin-top:16px">
      <div class="mini"><h3>1. self time 부터 봅니다</h3><p>부모 노드의 시간은 자식 시간을 포함합니다. 그래서 “자기 시간(self) = 노드 시간 − 자식 시간 합”으로 봐야 진짜 병목이 보입니다. 이 도구는 loops 를 곱해 총 시간을 만들고 self time 비중을 막대로 보여 줍니다.</p></div>
      <div class="mini"><h3>2. 계획과 실제 행 수를 비교합니다</h3><p>옵티마이저가 12행이라던 노드에서 8,421행이 나오면 그 위의 조인 방식 선택이 전부 틀어집니다. 추정 오차는 인덱스보다 <b>통계</b>의 문제인 경우가 많습니다.</p></div>
      <div class="mini"><h3>3. 접근 방식과 반복을 봅니다</h3><p>Seq Scan 은 나쁜 게 아니라 조건이 넓다는 신호입니다. 반대로 Nested Loop 의 안쪽이 8,000회 반복되면 회차당 2µs 여도 총 17초가 됩니다. loops 와 총 시간을 함께 봐야 합니다.</p></div>
      <div class="mini"><h3>4. 메모리와 I/O 를 확인합니다</h3><p><code>Sort Method: external merge</code>·<code>Batches &gt; 1</code>·<code>temp read=</code> 는 work_mem 부족, <code>Buffers: read=</code> 는 캐시 미스, <code>Heap Fetches</code> 는 VACUUM 신호입니다.</p></div>
    </div>
  </section>

  <section class="tp-sec">
    <h2>내 DB에서 다시 재는 방법</h2>
    <details class="calc" open>
      <summary>계획을 뽑는 명령</summary>
      <div>
        <pre class="code">-- 실제 시간 · 행 수 · 버퍼까지 (PostgreSQL 12~18)
EXPLAIN (ANALYZE, BUFFERS, FORMAT TEXT)
SELECT o.id, o.created_at, o.amount
FROM   orders o
JOIN   customers c ON c.id = o.customer_id
WHERE  o.status = 'PAID' AND o.created_at &gt;= '2026-11-01'
ORDER  BY o.created_at DESC
LIMIT  50;

-- I/O 시간까지 보려면(리눅스는 대개 꺼져 있음)
SET track_io_timing = on;

-- 정렬을 디스크로 내려보내지 않으려면 세션 단위로
SET work_mem = '64MB';   -- EXPLAIN 후 원래 값으로 되돌리세요</pre>
      </div>
    </details>
    <details class="calc">
      <summary>같은 쿼리가 반복해서 느릴 때</summary>
      <div>
        <pre class="code">-- 누적 시간으로 범인 찾기
SELECT queryid, calls, round(total_exec_time::numeric, 1) AS total_ms,
       round(mean_exec_time::numeric, 1) AS mean_ms, rows,
       left(query, 90) AS query
FROM   pg_stat_statements
ORDER  BY total_exec_time DESC
LIMIT  10;</pre>
      </div>
    </details>
    <div class="note" style="margin-top:14px">
      <b>한계</b> — 이 도구는 PostgreSQL 의 <b>텍스트 형식</b> 계획만 읽습니다. JSON·YAML 출력이나 <code>JIT:</code>·<code>SubPlan</code> 내부는 일부만 반영됩니다.
      임계값은 경험칙이라, 실제로는 같은 쿼리를 두 번 실행해 캐시가 데워진 상태의 숫자를 비교하는 편이 정확합니다.
      인덱스 순서를 바꿀 때는 <a href="/tools/index-advisor/">인덱스 추천기</a>로 후보를 잡고, 여기서 효과를 확인하세요.
    </div>
  </section>

  {other_tools("explain-analyzer")}
  {cta_block()}
</div>"""
        + _jsonld(
            "PostgreSQL 실행계획 병목 분석기",
            "EXPLAIN ANALYZE 텍스트에서 Seq Scan, 계획 대비 실제 행 수 오차, 필터 낭비, 디스크 정렬, 반복 조인을 찾아 병목 노드와 할 일을 보여 줍니다.",
            "/tools/explain-analyzer/",
        )
        + '<script src="/assets/tools/explain-analyzer.js?v=%s" defer></script>' % _hash(tool["js"])
    )
    return page(
        "PostgreSQL 실행계획 병목 분석기 — 무료 | 미니데이터",
        "EXPLAIN ANALYZE 를 붙여넣으면 노드별 self time 과 비중, 계획 대비 실제 행 수 오차, Seq Scan·디스크 정렬·반복 조인을 짚어 병목과 할 일을 정리합니다.",
        "https://jjm14ggd-max.github.io/tools/explain-analyzer/",
        content,
        extra_head=extra_head(),
    )


RENDERERS = {
    "sql-checker": render_sql_checker,
    "db-size-calc": render_db_size,
    "pii-masker": render_pii,
    "index-advisor": render_index_advisor,
    "explain-analyzer": render_explain,
}


def render_all(page, url_path):
    """build.py 에서 호출: (경로, html) 목록을 돌려준다."""
    out = [("tools/index.html", render_hub(page, url_path))]
    for slug, fn in RENDERERS.items():
        out.append(("tools/%s/index.html" % slug, fn(page, url_path)))
    return out
