#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
미니데이터 기술 블로그 — 정적 사이트 생성 스크립트 (zero-config)

    python3 build.py && git push

- posts/*.md 를 읽어 index.html, posts/<slug>/index.html, tags/<태그>/index.html,
  feed.xml, sitemap.xml, robots.txt, 404.html 을 만듭니다.
- ../downloads/블로그-연구노트 에 새 원고(-게시본.md / -연구노트.md)와
  {날짜}_카드/ 이미지가 있으면 자동으로 posts/ 로 가져옵니다(한 번만).
  이미 가져온 원고는 front matter 의 source: 값으로 기억합니다.
- 외부 패키지가 없어도 동작합니다(markdown 이 있으면 그걸 쓰고, 없으면 내장 변환기).
"""
from __future__ import annotations

import datetime as dt
import hashlib
import html
import json
import re
import shutil
import sys
import unicodedata
from pathlib import Path
from urllib.parse import quote

ROOT = Path(__file__).resolve().parent
POSTS_DIR = ROOT / "posts"
INBOX = ROOT.parent / "downloads" / "블로그-연구노트"

sys.path.insert(0, str(ROOT))
import roadmap_page  # noqa: E402  (/roadmap/ 노선도 페이지)
import summary_page  # noqa: E402  (/portfolio/summary/ 1장 요약)
import shop_page  # noqa: E402  (/shop/ 통합 샵 허브)
import tools_page  # noqa: E402  (/tools/ 무료 미니툴 7종)

SITE_TITLE = "미니데이터"
SITE_TAGLINE = "DB & AI Engineering Notes"
SITE_DESC = "데이터베이스와 AI 시스템을 운영하며 직접 재현하고 측정한 기록. Oracle·PostgreSQL·MySQL 튜닝, 장애 대응, 벡터 검색, Text-to-SQL."
SITE_URL = "https://jjm14ggd-max.github.io"
PICKLE_INVITE = "https://pickle.com/i/8558R5LFKW5W"
MUSE_INVITE = "https://muse.ai/join"
MUSE_CODE = "GFS97W"
BIRD_INVITE = "https://bird.naver.com/invite/BIRD-N3SNJBWG"
BIRD_CODE = "BIRD-N3SNJBWG"
BIRD_INVITE2 = "https://bird.naver.com/invite/BIRD-H2P3R764"
BIRD_CODE2 = "BIRD-H2P3R764"
AUTHOR = "미니데이터"
LANG = "ko"

# ---------------------------------------------------------------------------
# 작은 유틸
# ---------------------------------------------------------------------------


def esc(s: str) -> str:
    return html.escape(s, quote=False)


def attr(s: str) -> str:
    return html.escape(s, quote=True)


def url_path(path: str) -> str:
    """사이트 내 경로를 URL 로 (한글 슬러그 포함)."""
    return quote(path, safe="/")


def strip_code(text: str) -> str:
    text = re.sub(r"```.*?```", " ", text, flags=re.S)
    return text


def reading_minutes(text: str) -> int:
    body = strip_code(text)
    chars = len(re.sub(r"\s", "", body))
    return max(1, round(chars / 500))


def human_date(d: dt.date) -> str:
    return f"{d.year}.{d.month:02d}.{d.day:02d}"


def rfc822(d: dt.date) -> str:
    return d.strftime("%a, %d %b %Y") + " 09:00:00 +0900"


def file_hash(*paths: Path) -> str:
    h = hashlib.sha1()
    for p in paths:
        if p.exists():
            h.update(p.read_bytes())
    return h.hexdigest()[:8]


# ---------------------------------------------------------------------------
# front matter
# ---------------------------------------------------------------------------

FM_RE = re.compile(r"\A---\n(.*?)\n---\n", re.S)
FENCE_LINE_RE = re.compile(r"^[ \t]*(`{3,}|~{3,})")


def parse_front_matter(text: str):
    meta = {}
    m = FM_RE.match(text)
    if not m:
        return meta, text
    block, body = m.group(1), text[m.end():]
    for line in block.splitlines():
        line = line.rstrip()
        if not line or line.lstrip().startswith("#") or ":" not in line:
            continue
        key, _, value = line.partition(":")
        key, value = key.strip(), value.strip()
        if value.startswith("[") and value.endswith("]"):
            items = [v.strip().strip("'\"") for v in value[1:-1].split(",")]
            meta[key] = [v for v in items if v]
        elif value.lower() in ("true", "false"):
            meta[key] = value.lower() == "true"
        else:
            meta[key] = value.strip("'\"")
    return meta, body


# ---------------------------------------------------------------------------
# 마크다운 → HTML (markdown 패키지가 있으면 사용, 없으면 내장 변환기)
# ---------------------------------------------------------------------------

FENCE_RE = re.compile(r"^([ \t]*)(`{3,}|~{3,})[ \t]*([^\n]*)\n(.*?)^[ \t]*\2[ \t]*$", re.M | re.S)

KW = {
    "sql": """select from where and or not group by order having join left right inner outer full cross
        on as union all distinct case when then else end insert into values update set delete create table
        index view drop alter add column primary key foreign references default null is like between exists
        in limit offset with recursive over partition rows range describe explain analyze commit rollback
        begin transaction lock share exclusive grant revoke user role using asc desc count sum avg min max
        coalesce greatest least cast to_date to_char sysdate systimestamp interval for execute procedure
        function trigger return returns language immutable strict parallel safe materialized concurrently
        enable disable policy level security row force vacuum reindex cluster return table tbl""",
    "python": """def class return if elif else for while in not and or is None True False import from as with try
        except finally raise yield lambda assert pass global nonlocal del await async self print len range
        open str int float dict list set tuple""",
    "bash": """if then else elif fi for while do done case esac function return export local echo cd sudo
        docker psql mysql git sed awk grep cat rm mkdir cp mv ls set unset""",
}
KW = {k: set(v.split()) for k, v in KW.items()}

TOKEN = {
    "sql": re.compile(
        r"(?P<cm>--[^\n]*|/\*.*?\*/)"
        r"|(?P<st>'(?:[^']|'')*')"
        r"|(?P<num>\b\d+(?:\.\d+)?\b)"
        r"|(?P<kw>\b(?:" + "|".join(sorted(KW['sql'], key=len, reverse=True)) + r")\b)",
        re.S | re.I,
    ),
    "python": re.compile(
        r"(?P<cm>#[^\n]*)"
        r"|(?P<st>\"\"\"(?:.|\n)*?\"\"\"|'''(?:.|\n)*?'''|\"[^\"\n]*\"|'[^'\n]*')"
        r"|(?P<num>\b\d+(?:\.\d+)?\b)"
        r"|(?P<kw>\b(?:" + "|".join(sorted(KW['python'], key=len, reverse=True)) + r")\b)",
        re.S,
    ),
    "bash": re.compile(
        r"(?P<cm>#[^\n]*)"
        r"|(?P<st>\"(?:[^\"\\]|\\.)*\"|'[^']*')"
        r"|(?P<kw>\b(?:" + "|".join(sorted(KW['bash'], key=len, reverse=True)) + r")\b)",
        re.S,
    ),
}

LANG_ALIAS = {
    "postgresql": "sql", "postgres": "sql", "psql": "sql", "mysql": "sql", "plsql": "sql",
    "oracle": "sql", "js": "bash", "javascript": "bash", "shell": "bash", "sh": "bash",
    "console": "bash", "py": "python", "json": "text", "text": "text", "plain": "text",
    "txt": "text", "": "text",
}
LANG_LABEL = {"sql": "SQL", "python": "Python", "bash": "Shell", "text": "TEXT"}


def highlight(code: str, lang: str) -> str:
    rx = TOKEN.get(lang)
    if not rx:
        return esc(code)
    out, pos = [], 0
    for m in rx.finditer(code):
        out.append(esc(code[pos:m.start()]))
        out.append(f'<span class="t-{m.lastgroup}">{esc(m.group())}</span>')
        pos = m.end()
    out.append(esc(code[pos:]))
    return "".join(out)


def code_block(code: str, lang: str) -> str:
    label = LANG_LABEL.get(lang, lang.upper() or "TEXT")
    body = highlight(code.rstrip("\n"), lang)
    return (
        '<div class="code">'
        f'<div class="code-head"><span class="code-lang">{esc(label)}</span>'
        '<button class="code-copy" type="button" data-copy>복사</button></div>'
        f'<pre><code class="lang-{esc(lang)}">{body}</code></pre></div>'
    )


def extract_fences(text: str):
    blocks = []

    def repl(m):
        info = (m.group(3) or "").strip().split(" ")[0].lower()
        lang = LANG_ALIAS.get(info, info if info in TOKEN or info in LANG_LABEL else "text")
        blocks.append(code_block(m.group(4), lang))
        return f"\n\n@@CODEBLOCK{len(blocks) - 1}@@\n\n"

    return FENCE_RE.sub(repl, text), blocks


def restore_fences(html_text: str, blocks) -> str:
    for i, block in enumerate(blocks):
        token = f"@@CODEBLOCK{i}@@"
        html_text = html_text.replace(f"<p>{token}</p>", block).replace(token, block)
    return html_text


# --- 내장 마크다운 변환기 (markdown 패키지가 없을 때) -------------------------

INLINE_RULES = [
    (re.compile(r"!\[([^\]]*)\]\(([^)\s]+)\)"), r'<img src="\2" alt="\1" loading="lazy">'),
    (re.compile(r"\[([^\]]+)\]\(([^)\s]+)\)"), r'<a href="\2">\1</a>'),
    (re.compile(r"\*\*([^*]+)\*\*"), r"<strong>\1</strong>"),
    (re.compile(r"(?<!\*)\*([^*\n]+)\*(?!\*)"), r"<em>\1</em>"),
    (re.compile(r"`([^`]+)`"), r"<code>\1</code>"),
]


def inline(text: str) -> str:
    placeholders = {}

    def keep(m):
        key = f"\x00{len(placeholders)}\x00"
        placeholders[key] = m.group(0)
        return key

    text = re.sub(r"`[^`]+`|https?://\S+", keep, text)
    text = esc(text)
    for rx, rep in INLINE_RULES:
        text = rx.sub(rep, text)
    for key, val in placeholders.items():
        if val.startswith("`"):
            text = text.replace(key, f"<code>{esc(val[1:-1])}</code>")
        else:
            text = text.replace(key, f'<a href="{attr(val)}">{esc(val)}</a>')
    return text


def basic_markdown(text: str):
    """heading / list / table / blockquote / hr / paragraph 최소 구현."""
    lines = text.split("\n")
    out, toc = [], []
    i, n = 0, len(lines)

    def heading_id(t):
        s = re.sub(r"[^\w가-힣\s-]", "", t).strip().replace(" ", "-").lower()
        return s or "section"

    while i < n:
        line = lines[i]
        if not line.strip():
            i += 1
            continue
        m = re.match(r"^(#{1,4})\s+(.*)$", line)
        if m:
            level, text_ = len(m.group(1)), m.group(2).strip()
            if level == 1:
                i += 1
                continue  # 제목은 템플릿이 그린다
            hid = heading_id(text_)
            out.append(f'<h{level} id="{attr(hid)}">{inline(text_)}</h{level}>')
            toc.append({"level": level, "name": text_, "id": hid})
            i += 1
            continue
        if re.match(r"^(---+|\*\*\*+)\s*$", line):
            out.append("<hr>")
            i += 1
            continue
        if line.startswith(">"):
            buf = []
            while i < n and lines[i].startswith(">"):
                buf.append(re.sub(r"^>\s?", "", lines[i]))
                i += 1
            out.append("<blockquote>" + basic_markdown("\n".join(buf))[0] + "</blockquote>")
            continue
        if line.lstrip().startswith("|") and i + 1 < n and re.match(r"^\s*\|[\s:|-]+\|\s*$", lines[i + 1]):
            header = [c.strip() for c in line.strip().strip("|").split("|")]
            i += 2
            rows = []
            while i < n and lines[i].lstrip().startswith("|"):
                rows.append([c.strip() for c in lines[i].strip().strip("|").split("|")])
                i += 1
            thead = "".join(f"<th>{inline(c)}</th>" for c in header)
            tbody = "".join("<tr>" + "".join(f"<td>{inline(c)}</td>" for c in r) + "</tr>" for r in rows)
            out.append(f'<div class="table-wrap"><table><thead><tr>{thead}</tr></thead><tbody>{tbody}</tbody></table></div>')
            continue
        m = re.match(r"^(\s*)([-*+])\s+(.*)$", line)
        mo = re.match(r"^(\s*)(\d+)[.)]\s+(.*)$", line)
        if m or mo:
            ordered = bool(mo)
            items = []
            base_indent = len((m or mo).group(1))
            while i < n:
                mm = re.match(r"^(\s*)([-*+])\s+(.*)$", lines[i])
                mn = re.match(r"^(\s*)(\d+)[.)]\s+(.*)$", lines[i])
                cur = mm or mn
                if not cur or len(cur.group(1)) < base_indent:
                    break
                depth = (len(cur.group(1)) - base_indent) // 2
                content = cur.group(3)
                while i + 1 < n and lines[i + 1].startswith(" " * (base_indent + 2)) and not re.match(r"^\s*([-*+]|\d+[.)])\s", lines[i + 1]):
                    content += " " + lines[i + 1].strip()
                    i += 1
                items.append((depth, content))
                i += 1
            closing = "ol" if ordered else "ul"
            buf, stack = [f"<{closing}>"], 0
            for depth, content in items:
                while depth > stack:
                    buf.append(f"<{closing}>")
                    stack += 1
                while depth < stack:
                    buf.append(f"</{closing}>")
                    stack -= 1
                buf.append(f"<li>{inline(content)}</li>")
            while stack > 0:
                buf.append(f"</{closing}>")
                stack -= 1
            buf.append(f"</{closing}>")
            out.append("".join(buf))
            continue
        buf = []
        while i < n and lines[i].strip() and not re.match(r"^(#{1,4}\s|>|\s*[-*+]\s|\s*\d+[.)]\s|\|)", lines[i]) and not re.match(r"^---+$", lines[i]):
            buf.append(lines[i].strip())
            i += 1
        out.append("<p>" + inline(" ".join(buf)) + "</p>")
    return "\n".join(out), toc


def blockquote_linebreaks(text: str) -> str:
    """인용문 안에서 줄을 바꿔 쓴 것은 의도한 줄바꿈이다 (메타 정보 블록 등).
    마크다운은 한 문단으로 붙여 버리므로, 줄 끝에 공백 두 개를 붙여 <br> 로 만든다."""
    lines = text.split("\n")
    out = []
    for i, line in enumerate(lines):
        m = re.match(r"^(\s*>\s?)(.*)$", line)
        nxt = lines[i + 1] if i + 1 < len(lines) else ""
        if m and nxt.startswith(">") and m.group(2).strip() and not m.group(2).rstrip().endswith("  "):
            out.append(line.rstrip() + "  ")
        else:
            out.append(line)
    return "\n".join(out)


def numbered_linebreaks(text: str) -> str:
    """`1) ...` `2) ...` 처럼 번호를 붙여 줄바꿈한 줄은 의도된 줄나눔이다.
    마크다운이 한 문단으로 붙이기 전에 줄 끝에 공백 두 개를 붙인다."""
    lines = text.split("\n")
    for i in range(1, len(lines)):
        if re.match(r"^\d\)\s", lines[i]) and lines[i - 1].strip() and not lines[i - 1].rstrip().endswith("  "):
            lines[i - 1] = lines[i - 1].rstrip() + "  "
    return "\n".join(lines)


def markdown_to_html(text: str):
    text, blocks = extract_fences(text)
    text = numbered_linebreaks(blockquote_linebreaks(text))
    try:
        import markdown  # type: ignore

        md = markdown.Markdown(
            extensions=["tables", "sane_lists", "toc"],
            extension_configs={"toc": {"slugify": lambda v, s: re.sub(r"[^\w가-힣\s-]", "", v).strip().replace(" ", "-").lower() or "section"}},
        )
        body = md.convert(text)
        toc = [{"level": t["level"], "name": t["name"], "id": t["id"]} for t in md.toc_tokens]
    except Exception:  # pragma: no cover - markdown 없음/오류
        body, toc = basic_markdown(text)
    body = restore_fences(body, blocks)
    # 표를 감싸 가로 스크롤
    body = re.sub(r"<table>", '<div class="table-wrap"><table>', body)
    body = body.replace("</table>", "</table></div>")
    # {{diagram:...}} 자리에 인라인 SVG 를 넣는다
    body = expand_diagrams(body)
    return body, toc


# ---------------------------------------------------------------------------
# 글 읽기 / 인박스 가져오기
# ---------------------------------------------------------------------------

TAG_RULES = [
    ("Oracle", ["oracle", "오라클", "v$sql", "awr", "spm", "bind peeking", "바인드"]),
    ("PostgreSQL", ["postgresql", "postgres", "pgvector", "pg_", "vacuum", "autovacuum"]),
    ("MySQL", ["mysql", "innodb"]),
    ("락·데드락", ["데드락", "deadlock", "갭락", "gap lock", "next-key", "락 대기"]),
    ("SQL 튜닝", ["튜닝", "실행계획", "인덱스", "index", "explain", "카디널리티"]),
    ("장애 대응", ["장애", "배치", "지연", "복구", "rca"]),
    ("RAG", ["rag", "임베딩", "embedding", "벡터", "vector", "청크"]),
    ("Text-to-SQL", ["text-to-sql", "text to sql", "nl2sql", "guardrail", "가드레일"]),
    ("AI", ["llm", "ai ", "프롬프트", "prompt"]),
    ("데이터 모델링", ["스키마", "정합성", "모델링"]),
    ("실습·강의", ["실습", "강의", "랩", "lab", "튜토리얼"]),
]


def derive_tags(text: str):
    low = text.lower()
    tags = [name for name, keys in TAG_RULES if any(k in low for k in keys)]
    return tags[:6] or ["DB"]


def derive_summary(body: str, title: str) -> str:
    body = strip_code(body)
    for para in re.split(r"\n\s*\n", body):
        p = para.strip()
        if not p or p.startswith("#") or p.startswith(">") or p.startswith("|") or p.startswith("-") or p.startswith("*"):
            continue
        p = re.sub(r"[*_`]", "", p)
        if len(p) > 20:
            return p[:180].rstrip() + ("…" if len(p) > 180 else "")
    return title


def split_leading_h1(text: str):
    """본문 앞부분의 H1(코드펜스 **밖**의 첫 `# ` 줄)을 제목 후보로 떼어낸다.

    코드펜스 안의 `# ` 줄은 셸·YAML·파이썬 주석이므로 건드리지 않는다
    (예: `# 파라미터 그룹에 남은 pending-reboot 확인`).
    """
    title = None
    removed = False
    in_code = False
    out = []
    for line in text.splitlines():
        if FENCE_LINE_RE.match(line):
            in_code = not in_code
            out.append(line)
            continue
        if not in_code and not removed and line.startswith("# "):
            title = line[2:].strip()
            removed = True
            continue
        out.append(line)
    return title, "\n".join(out)


def load_posts():
    posts = []
    for path in sorted(POSTS_DIR.glob("*.md")):
        raw = path.read_text(encoding="utf-8")
        meta, body = parse_front_matter(raw)
        # 본문 첫 h1 은 템플릿 제목과 중복되므로 제거 (코드펜스 밖의 `# ` 줄만)
        h1_title, body = split_leading_h1(body)
        body = body.strip("\n")
        title = meta.get("title") or h1_title

        date = None
        if meta.get("date"):
            date = dt.date.fromisoformat(str(meta["date"])[:10])
        else:
            m = re.match(r"(\d{4}-\d{2}-\d{2})", path.name)
            date = dt.date.fromisoformat(m.group(1)) if m else dt.date.today()

        tags = meta.get("tags") or derive_tags(title + "\n" + body)
        if isinstance(tags, str):
            tags = [t for t in re.split(r"[,;]", tags) if t.strip()]
        cards = meta.get("cards")
        if isinstance(cards, str):
            cards = [cards] if cards else []
        posts.append(
            {
                "path": path,
                "slug": meta.get("slug") or path.stem,
                "title": title or path.stem,
                "date": date,
                "tags": [str(t).strip() for t in tags],
                "series": meta.get("series", ""),
                "summary": meta.get("summary") or derive_summary(body, title or path.stem),
                "body_md": body,
                "cards": cards or [],
                "source": meta.get("source", ""),
                "hide_footer_cta": meta.get("hide_footer_cta") is True,
                "hide_footer_promo": meta.get("hide_footer_promo") is True,
                "hide_post_nav": meta.get("hide_post_nav") is True,
            }
        )
    posts.sort(key=lambda p: (p["date"], p["slug"]), reverse=True)
    return posts


def import_inbox(posts):
    if not INBOX.is_dir():
        return posts
    used = {p["source"] for p in posts if p["source"]}
    candidates = []
    for f in sorted(INBOX.glob("*.md")):
        if not re.match(r"\d{4}-\d{2}-\d{2}", f.name):
            continue  # 날짜로 시작하는 원고만 글감으로 본다 (안내문·메모 제외)
        if f.name in used or "-연구노트" in f.stem and (INBOX / (f.stem.replace("-연구노트", "-게시본") + ".md")).exists():
            continue
        if f.stem.endswith("-복사용") or f.stem.endswith("-copy"):
            continue
        candidates.append(f)
    added = []
    for src in candidates:
        raw = src.read_text(encoding="utf-8")
        meta, body = parse_front_matter(raw)
        if meta.get("source"):
            # 이미 다른 파일이 가져간 원고
            if meta["source"] in used:
                continue
        title = split_leading_h1(body)[0] or ""
        slug = src.stem
        for suffix in ("-게시본", "-연구노트"):
            slug = slug.replace(suffix, "")
        date = dt.date.fromisoformat(slug[:10]) if re.match(r"\d{4}-\d{2}-\d{2}", slug) else dt.date.today()
        if not title:
            # 제목 줄이 없으면 파일명에서 만든다 (글을 조용히 건너뛰지 않도록)
            title = slug[11:].replace("_", " ").replace("-", " ").strip() or slug

        cards = []
        card_dir = INBOX / f"{date.isoformat()}_카드"
        if card_dir.is_dir():
            images = sorted(card_dir.glob("*.png")) + sorted(card_dir.glob("*.jpg")) + sorted(card_dir.glob("*.webp"))
            if images:
                dest_dir = ROOT / "assets" / slug
                dest_dir.mkdir(parents=True, exist_ok=True)
                for img in images:
                    shutil.copy2(img, dest_dir / img.name)
                cards = [f"assets/{slug}/{img.name}" for img in images]

        fm = [
            "---",
            f"title: \"{title.replace(chr(34), chr(39))}\"",
            f"date: {date.isoformat()}",
            "tags: [" + ", ".join(derive_tags(title + "\n" + body)) + "]",
            f"summary: \"{derive_summary(body, title).replace(chr(34), chr(39))}\"",
        ]
        if cards:
            fm.append("cards: [" + ", ".join(cards) + "]")
        fm.append(f"source: {src.name}")
        fm.append("---")
        out = POSTS_DIR / f"{slug}.md"
        if out.exists():
            continue
        POSTS_DIR.mkdir(exist_ok=True)
        out.write_text("\n".join(fm) + "\n\n" + body.strip("\n") + "\n", encoding="utf-8")
        added.append(out.name)
    if added:
        print(f"· 인박스에서 {len(added)}편 가져옴: {', '.join(added)}")
    return load_posts()


# ---------------------------------------------------------------------------
# 템플릿
# ---------------------------------------------------------------------------

NAV = [
    ("/shop/", "샵"),
    ("/tools/", "도구"),
    ("/portfolio/", "포트폴리오"),
    ("/roadmap/", "노선도"),
    ("/portfolio/summary/", "1장 요약"),
    ("/", "글"),
    ("/study/", "스터디"),
    ("/tags/", "태그"),
    ("/feed.xml", "RSS"),
]

HEAD = """<!doctype html>
<html lang="ko" data-theme="auto">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="p:domain_verify" content="edbedab0f49fe1a7c9840fbae40e0e2f"/>
<title>{title}</title>
<meta name="description" content="{desc}">
<meta name="author" content="{author}">
<meta property="og:type" content="{og_type}">
<meta property="og:title" content="{title}">
<meta property="og:description" content="{desc}">
<meta property="og:url" content="{url}">
<meta property="og:site_name" content="{site_title}">
<meta property="og:locale" content="ko_KR">
{og_image}
<meta name="twitter:card" content="{twitter_card}">
<meta name="twitter:title" content="{title}">
<meta name="twitter:description" content="{desc}">
{twitter_image}
<link rel="canonical" href="{canonical}">
<meta name="google-adsense-account" content="ca-pub-4746179211579459">
<link rel="alternate" type="application/rss+xml" title="{site_title} RSS" href="/feed.xml">
<link rel="icon" href="/assets/favicon.svg" type="image/svg+xml">
<link rel="stylesheet" href="/style.css?v={css_hash}">
{extra_head}
<script>try{{var t=localStorage.getItem('theme');if(t==='light'||t==='dark')document.documentElement.setAttribute('data-theme',t);}}catch(e){{}}</script>
<script async src="https://pagead2.googlesyndication.com/pagead/js/adsbygoogle.js?client=ca-pub-4746179211579459" crossorigin="anonymous"></script>
</head>
<body>
<a class="skip" href="#main">본문으로</a>
<header class="site-head">
  <div class="wrap head-inner">
    <a class="brand" href="/">
      <span class="brand-mark" aria-hidden="true">{mark}</span>
      <span class="brand-text"><strong>{site_title}</strong><small>{tagline}</small></span>
    </a>
    <nav class="nav" aria-label="주요 메뉴">
      {nav}
    </nav>
    <button class="theme-toggle" type="button" aria-label="테마 전환" title="라이트/다크 전환">
      <svg class="i-sun" viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="4.2"/><path d="M12 2.4v2.2M12 19.4v2.2M2.4 12h2.2M19.4 12h2.2M4.9 4.9l1.6 1.6M17.5 17.5l1.6 1.6M19.1 4.9l-1.6 1.6M6.5 17.5l-1.6 1.6"/></svg>
      <svg class="i-moon" viewBox="0 0 24 24" aria-hidden="true"><path d="M20 14.5A8.2 8.2 0 0 1 9.5 4a8.5 8.5 0 1 0 10.5 10.5z"/></svg>
    </button>
  </div>
</header>
<main id="main">
"""

FOOT = """</main>
<footer class="site-foot">
  <div class="wrap foot-inner">
    <div class="foot-brand"><strong>{site_title}</strong><span>{tagline}</span></div>
    <p class="foot-tools"><a href="/tools/">무료 DBA 미니툴 7종</a> — SQL 진단기 · 용량 계산기 · 개인정보 마스킹 · 인덱스 추천 · 실행계획 분석 · autovacuum 계산 · 락 진단</p>
{promo_foot}    <p class="foot-note">글은 직접 재현·측정한 것만 적습니다. 잘못된 부분은 <a href="/feed.xml">RSS</a>로 새 글과 함께 확인하실 수 있습니다.</p>
    <p class="foot-copy">© {year} {site_title}. Built with a plain-Python static generator.</p>
  </div>
</footer>
<script src="/app.js?v={js_hash}" defer></script>
</body>
</html>
"""

# 사이트 공통 푸터의 초대 링크·결산표 줄. 글에 `hide_footer_promo: true` 를 선언하면 그 글에서만 뺀다.
FOOT_PROMO = """    <p class="foot-tools foot-invite">함께 쓰는 초대 링크 — 피클(Pickle) <a href="{pickle_url}" target="_blank" rel="noopener">pickle.com/i/8558R5LFKW5W</a> · 네이버 버드 <a href="{bird_url}" target="_blank" rel="noopener">bird.naver.com/invite/{bird_code}</a> · 새 초대 링크 <a href="{bird_url2}" target="_blank" rel="noopener">bird.naver.com/invite/{bird_code2}</a> · Muse 초대 코드 <a href="{muse_url}" target="_blank" rel="noopener">muse.ai/join · {muse_code}</a></p>
    <p class="foot-tools"><a href="https://ko-fi.com/s/e71c6f0645">미니데이터 무료 결산표 1주일치 →</a></p>
"""

MARK = '<svg viewBox="0 0 32 32" aria-hidden="true"><ellipse cx="16" cy="8" rx="9" ry="4"/><path d="M7 8v8c0 2.2 4 4 9 4s9-1.8 9-4V8"/><path d="M7 16v8c0 2.2 4 4 9 4s9-1.8 9-4v-8"/></svg>'


def meta_desc(s: str, limit: int = 155) -> str:
    """검색 결과 스니펫·OG 설명에 쓰는 길이 제한(기본 155자). 문장 경계가 있으면 거기서 자른다."""
    s = re.sub(r"\s+", " ", (s or "")).strip()
    if len(s) <= limit:
        return s
    cut = s[: limit - 1]
    best = -1
    for mm in re.finditer(r"[.?!](?=\s)", cut):
        best = mm.end()
    if best >= 70:
        return cut[:best].strip()
    if " " in cut:
        cut = cut[: cut.rfind(" ")]
    return cut.rstrip(" ,·—–-") + "…"


def page(title, desc, url, content, og_type="website", og_image="", extra_head="", footer_promo=True):
    nav = "".join(
        '<a href="%s">%s</a>' % (url_path(href), esc(label)) for href, label in NAV
    )
    desc = meta_desc(desc)
    head = HEAD.format(
        title=attr(title),
        desc=attr(desc),
        author=attr(AUTHOR),
        site_title=esc(SITE_TITLE),
        tagline=esc(SITE_TAGLINE),
        url=attr(url),
        canonical=attr(url),
        og_type=og_type,
        og_image=f'<meta property="og:image" content="{attr(og_image)}">' if og_image else "",
        twitter_card="summary_large_image" if og_image else "summary",
        twitter_image=f'<meta name="twitter:image" content="{attr(og_image)}">' if og_image else "",
        mark=MARK,
        nav=nav,
        css_hash=CSS_HASH,
        extra_head=extra_head,
    )
    foot_vals = dict(
        site_title=esc(SITE_TITLE),
        tagline=esc(SITE_TAGLINE),
        year=dt.date.today().year,
        js_hash=JS_HASH,
        pickle_url=PICKLE_INVITE,
        bird_url=BIRD_INVITE,
        bird_code=BIRD_CODE,
        bird_url2=BIRD_INVITE2,
        bird_code2=BIRD_CODE2,
        muse_url=MUSE_INVITE,
        muse_code=MUSE_CODE,
    )
    foot = FOOT.format(
        **foot_vals,
        promo_foot=FOOT_PROMO.format(**foot_vals) if footer_promo else "",
    )
    return head + content + foot


def tag_chip(tag, count=None):
    href = "/tags/" + url_path(tag) + "/"
    c = f'<span class="chip-n">{count}</span>' if count else ""
    return f'<a class="chip" href="{href}">#{esc(tag)}{c}</a>'


def post_card(p):
    tags = "".join(f'<span class="tag">#{esc(t)}</span>' for t in p["tags"])
    series = f'<span class="series">{esc(p["series"])}</span>' if p["series"] else ""
    return f"""<article class="card" data-tags="{attr('|'.join(p["tags"]))}">
  <a class="card-hit" href="/posts/{url_path(p["slug"])}/">
    <div class="card-top">
      <time datetime="{p['date'].isoformat()}">{human_date(p['date'])}</time>
      <span class="dot"></span>
      <span>{reading_minutes(p['body_md'])}분</span>
      {series}
    </div>
    <h2>{esc(p['title'])}</h2>
    <p class="card-desc">{esc(p['summary'])}</p>
    <div class="card-tags">{tags}</div>
  </a>
</article>"""


def render_index(posts):
    tags = {}
    for p in posts:
        for t in p["tags"]:
            tags[t] = tags.get(t, 0) + 1
    chips = '<button class="chip chip-btn on" type="button" data-filter="all">전체<span class="chip-n">%d</span></button>' % len(posts)
    chips += "".join(
        f'<button class="chip chip-btn" type="button" data-filter="{attr(t)}">#{esc(t)}<span class="chip-n">{c}</span></button>'
        for t, c in sorted(tags.items(), key=lambda kv: (-kv[1], kv[0]))
    )
    cards = "\n".join(post_card(p) for p in posts)
    latest = posts[0]["date"] if posts else dt.date.today()
    content = f"""
<section class="hero">
  <div class="wrap">
    <p class="eyebrow">DB &amp; AI ENGINEERING NOTES</p>
    <h1>데이터베이스와 AI 시스템을<br>운영하며 남긴 기록</h1>
    <p class="lede">Oracle·PostgreSQL·MySQL 튜닝과 장애 대응, 벡터 검색과 Text-to-SQL까지.
    직접 재현하고 숫자로 확인한 것만 적습니다.</p>
    <p class="hero-cta"><a class="btn" href="/portfolio/">포트폴리오 · 프로젝트 {len(PF_PROJECTS)}종</a>
      <a class="btn btn-ghost" href="/tools/">무료 도구 7종</a>
      <a class="btn btn-ghost" href="/roadmap/">커리어 노선도</a>
      <a class="btn btn-ghost" href="/portfolio/summary/">1장 요약</a></p>
    <p class="hero-promo">
      <a class="hero-promo-calc" href="/shop/rent_tax_calc.html">🧮 무료 월세 세액공제 계산기 →</a>
      <a class="hero-promo-coupon" href="/shop/">🎟️ LAUNCH30 30% OFF · 주력 3종 →</a>
    </p>
    <div class="hero-meta">
      <span>최근 업데이트 {human_date(latest)}</span>
      <span class="dot"></span>
      <span>{len(posts)}편</span>
      <span class="dot"></span>
      <a href="/feed.xml">RSS 구독</a>
      <span class="dot"></span>
      <a href="{PICKLE_INVITE}" target="_blank" rel="noopener">지금 쓰는 AI 비서 · 피클 초대장</a>
      <span class="dot"></span>
      <a href="{MUSE_INVITE}" target="_blank" rel="noopener" title="가입 48시간 이내 설정에서 코드 {MUSE_CODE} 입력">메타 Muse 초대 코드 {MUSE_CODE}</a>
    </div>
  </div>
</section>
<section class="wrap"><p>이 블로그의 운영자는 미니데이터라는 이름으로 디지털 상품도 만들고 있습니다.
DBA 실무 자료와 부업 결산 템플릿을 판매하며, 쓴 시간·번 돈·쓴 돈을 매주 수요일 숫자로 결산합니다.
무료 결산표 1주일치는 여기서 받으실 수 있습니다: <a href="https://ko-fi.com/s/e71c6f0645">https://ko-fi.com/s/e71c6f0645</a></p></section>
<section class="wrap listing" aria-label="글 목록">
  <div class="filter" role="group" aria-label="태그 필터">{chips}</div>
  <div class="cards" id="cards">
{cards}
  </div>
  <p class="empty" id="empty" hidden>해당 태그의 글이 아직 없습니다.</p>
</section>"""
    return page(f"{SITE_TITLE} — {SITE_TAGLINE}", SITE_DESC, SITE_URL + "/", content)


def render_toc(toc):
    items = [t for t in toc if t["level"] in (2, 3)]
    if not items:
        return ""
    lis = "".join(
        f'<li class="lvl-{t["level"]}"><a href="#{attr(t["id"])}">{esc(t["name"])}</a></li>' for t in items
    )
    return f'<nav class="toc" aria-label="목차"><p class="toc-title">목차</p><ol>{lis}</ol></nav>'


def render_gallery(cards):
    if not cards:
        return ""
    items = []
    for i, src in enumerate(cards, 1):
        items.append(
            f'<button class="shot" type="button" data-full="/{url_path(src)}" aria-label="카드뉴스 {i} 크게 보기">'
            f'<img src="/{url_path(src)}" alt="카드뉴스 {i}" loading="lazy" width="1080" height="1350"></button>'
        )
    return (
        '<div class="gallery" aria-label="카드뉴스">'
        '<div class="gallery-head"><span class="gallery-label">카드뉴스</span>'
        f'<span class="gallery-hint">{len(cards)}장 · 눌러서 크게 보기</span></div>'
        f'<div class="shots">{"".join(items)}</div></div>'
    )


def pickle_cta(variant="top"):
    """피클 초대장 CTA 카드. AI·피클 글 상·하단에 붙인다."""
    url = PICKLE_INVITE
    if variant == "top":
        kicker = "PICKLE 초대장"
        head = "이 글의 리서치·빌드·배포는 AI 비서 '피클'이 함께 합니다"
        body = "밤사이 블로그 발행과 테스트, 이모티콘 제작까지 맡겨 둔 그 도구입니다. 초대 링크로 가입을 마치면 나와 친구 모두 한도 초기화 티켓을 받습니다."
        label = "피클 초대장 받기"
    else:
        kicker = "써 보겠다면"
        head = "여기까지 읽고 직접 써 보려면 초대 링크로 시작하면 됩니다"
        body = "같은 방식으로 쓰는 데는 초대 링크가 필요합니다. 친구가 가입을 마치면 양쪽에 한도 초기화 티켓이 들어옵니다."
        label = "초대 링크로 시작하기"
    return f'''<a class="pk-cta" href="{url}" target="_blank" rel="noopener">
  <p class="pk-kicker">{kicker}</p>
  <strong>{head}</strong>
  <p>{body}</p>
  <span class="pk-btn">{label} →</span>
  <span class="pk-url">{url}</span>
</a>'''


def shop_cta():
    """모든 글 하단에 붙는 통합 샵 CTA 밴드. 글을 다 읽은 사람을 상품으로 넘긴다."""
    return '''<div class="wrap-narrow"><a class="shop-band" href="/shop/">
  <p class="shop-kicker">SHOP · 미니데이터</p>
  <strong>캐릭터 이모티콘 44세트 · 다꾸 PNG/GIF 팩 · DBA 실무 키트</strong>
  <p>이 글을 쓰며 만든 것들입니다. 무료 웹 도구 7종과 부업 PDF도 같은 페이지에서 받아 가세요.</p>
  <span class="shop-btn">샵 전체 보기 →</span>
  <span class="shop-url">jjm14ggd-max.github.io/shop</span>
</a></div>'''


def muse_cta(variant="top"):
    """메타 Muse 초대 코드 CTA 카드. Muse 글에 붙인다."""
    url = MUSE_INVITE
    if variant == "top":
        kicker = "MUSE 초대 코드"
        head = "가입 48시간 안에 코드를 넣으면 양쪽에 토큰 10억 개"
        body = "메타의 개인 AI 에이전트 Muse. 가입 후 48시간 이내 설정에서 아래 코드를 입력하면 내 계정과 초대한 사람 모두에게 토큰이 들어옵니다."
        label = "Muse 시작하기"
    else:
        kicker = "써 보겠다면"
        head = "48시간이 지나면 코드 입력 창이 닫힙니다"
        body = "가입만 하고 코드를 넣지 않으면 아무 일도 일어나지 않습니다. 가입 직후 설정에서 코드를 넣어 두세요."
        label = "초대 링크로 시작하기"
    return f'''<a class="pk-cta ms-cta" href="{url}" target="_blank" rel="noopener">
  <p class="pk-kicker">{kicker}</p>
  <strong>{head}</strong>
  <p>{body}</p>
  <span class="pk-btn">{label} →</span>
  <span class="pk-code">코드 {MUSE_CODE}</span>
  <span class="pk-url">{url}</span>
</a>'''



def product_footer(tags):
    """주제별 상품 연결 블록 (문안 A DBA / B 부업)."""
    dba_tags = {"Oracle", "PostgreSQL", "MySQL", "DBA", "SQL", "데이터베이스", "장애 대응", "튜닝"}
    side_tags = {"부업", "결산", "자동화", "AI 에이전트", "피클", "기록"}
    if dba_tags & set(tags):
        return """<div class="wrap-narrow"><hr>
<p><strong>미니데이터의 DBA 자료</strong> — 제가 실무 점검 순서를 표로 정리한 자료입니다. 가상 환경·범용 개념 기준으로 만들었습니다.</p>
<ul>
  <li>DBA 실무 체크리스트 108항목 ($12): <a href="https://ko-fi.com/s/62e9dce847">https://ko-fi.com/s/62e9dce847</a></li>
  <li>SQL 치트시트 ($9): <a href="https://ko-fi.com/s/8dc31f8af8">https://ko-fi.com/s/8dc31f8af8</a></li>
</ul>
<p>구성과 가격은 링크 페이지에서 확인해 주세요.</p></div>"""
    if side_tags & set(tags):
        return """<div class="wrap-narrow"><hr>
<p><strong>미니데이터의 결산 기록</strong> — 쓴 시간·번 돈·쓴 돈, 하루 3개 숫자로 부업을 기록합니다. 매주 수요일 결산합니다.</p>
<ul>
  <li>무료 결산표 1주일치 (무료): <a href="https://ko-fi.com/s/e71c6f0645">https://ko-fi.com/s/e71c6f0645</a></li>
  <li>결산 트래커 Notion 템플릿: <a href="https://ko-fi.com/s/8e5c3fa73c">https://ko-fi.com/s/8e5c3fa73c</a></li>
  <li>인스타그램 @minidata_life: <a href="https://www.instagram.com/minidata_life/">https://www.instagram.com/minidata_life/</a></li>
</ul></div>"""
    return ""


FAQ_HEAD_RE = re.compile(r"^##\s+(?:\d+\.\s*)?(?:자주\s*묻는\s*질문.*|.*FAQ.*)$", re.M)


def plain_md(text: str) -> str:
    """FAQ 답변용 평문: 마크다운 강조·링크·목록 기호·태그를 걷어낸다."""
    t = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", text)
    t = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", t)
    t = re.sub(r"\*\*(.+?)\*\*", r"\1", t)
    t = re.sub(r"`([^`]+)`", r"\1", t)
    t = re.sub(r"<[^>]+>", "", t)
    t = re.sub(r"(?:^|\s)[-*]\s+", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def extract_faq(body_md: str):
    """본문의 FAQ 섹션에서 (질문, 답변) 쌍을 뽑는다.
    형식 1: `### 질문` + 답 문단 / 형식 2: `**Q. 질문**` + `A. 답`."""
    m = FAQ_HEAD_RE.search(body_md)
    if not m:
        return []
    rest = body_md[m.end():]
    m2 = re.search(r"^##\s+", rest, re.M)
    if m2:
        rest = rest[: m2.start()]
    pairs = []
    for qm in re.finditer(r"^###\s+(.+?)\s*\n(.*?)(?=^###\s|\Z)", rest, re.M | re.S):
        q = plain_md(qm.group(1))
        a = plain_md(qm.group(2))
        if q and a:
            pairs.append((q, a))
    if pairs:
        return pairs
    for qm in re.finditer(r"^\*\*Q\.?\s*(.+?)\*\*\s*\n+(.+?)(?=\n\s*\n|\Z)", rest, re.M | re.S):
        q = plain_md(qm.group(1))
        a = re.sub(r"^A\.?\s*", "", plain_md(qm.group(2)))
        if q and a:
            pairs.append((q, a))
    return pairs


def jsonld_script(obj) -> str:
    return '<script type="application/ld+json">' + json.dumps(obj, ensure_ascii=False).replace("</", "<\\/") + "</script>"


def render_post(p, prev_p, next_p):
    body, toc = markdown_to_html(p["body_md"])
    # 본문 이미지에 지연 로딩·비동기 디코딩을 붙인다 (갤러리 이미지는 render_gallery 가 이미 처리)
    def _lazy_img(m):
        tag = m.group(0)
        if "loading=" in tag:
            return tag
        inner = tag[:-1].rstrip()
        if inner.endswith("/"):
            inner = inner[:-1].rstrip()
        return inner + ' loading="lazy" decoding="async">'
    body = re.sub(r"<img\b[^>]*>", _lazy_img, body)
    tags = "".join(tag_chip(t) for t in p["tags"])
    series = f'<p class="post-series">{esc(p["series"])}</p>' if p["series"] else ""
    is_ai_post = any(t in ("피클", "AI 에이전트") for t in p["tags"]) or p["slug"] in {
        "2026-12-18-sidework-setup-checklist",
    }
    is_muse_post = any(t.lower() == "muse" for t in p["tags"])
    if is_muse_post:
        # Muse 글은 위에 Muse 초대 카드, 아래에 피클 초대 카드를 함께 둔다
        cta_top = f'<div class="wrap-narrow">{muse_cta("top")}</div>'
        cta_bottom = f'<div class="wrap-narrow">{pickle_cta("bottom")}</div>'
    else:
        cta_top = f'<div class="wrap-narrow">{pickle_cta("top")}</div>' if is_ai_post else ""
        cta_bottom = f'<div class="wrap-narrow">{pickle_cta("bottom")}</div>' if is_ai_post else ""
    # 모든 글 하단에 통합 샵 CTA (피클 카드가 있으면 그 아래)
    # 단, 글이 자체 CTA 하나만 두겠다고 `hide_footer_cta: true`를 선언하면 자동 푸터는 넣지 않는다.
    if not p.get("hide_footer_cta"):
        cta_bottom = product_footer(p["tags"]) + shop_cta() + cta_bottom
    gallery = render_gallery(p["cards"])
    toc_html = render_toc(toc)
    nav = []
    if p.get("hide_post_nav"):
        prev_p = next_p = None
    if prev_p:
        nav.append(f'<a class="pn prev" href="/posts/{url_path(prev_p["slug"])}/"><span>이전 글</span><strong>{esc(prev_p["title"])}</strong></a>')
    if next_p:
        nav.append(f'<a class="pn next" href="/posts/{url_path(next_p["slug"])}/"><span>다음 글</span><strong>{esc(next_p["title"])}</strong></a>')
    pn = f'<nav class="post-nav">{"".join(nav)}</nav>' if nav else ""
    post_url = f"{SITE_URL}/posts/{quote(p['slug'])}/"
    og_image = f"{SITE_URL}/{url_path(p['cards'][0])}" if p["cards"] else ""
    if not og_image:
        # 카드뉴스가 없는 글: 본문 첫 이미지 → 없으면 사이트 기본 OG 이미지(있을 때만)
        m_img = re.search(r"!\[[^\]]*\]\((/[^)\s]+)\)", p["body_md"])
        if m_img:
            og_image = f"{SITE_URL}{m_img.group(1)}"
        elif (ROOT / "assets" / "og-default.png").is_file():
            og_image = f"{SITE_URL}/assets/og-default.png"
    blogposting = {
        "@context": "https://schema.org",
        "@type": "BlogPosting",
        "headline": p["title"],
        "datePublished": p["date"].isoformat(),
        "dateModified": p["date"].isoformat(),
        "author": {"@type": "Person", "name": AUTHOR, "url": SITE_URL + "/"},
        "publisher": {"@type": "Person", "name": AUTHOR, "url": SITE_URL + "/"},
        "description": p["summary"],
        "mainEntityOfPage": {"@type": "WebPage", "@id": post_url},
        "url": post_url,
        "inLanguage": "ko",
        "keywords": ", ".join(p["tags"]),
    }
    if og_image:
        blogposting["image"] = [og_image]
    breadcrumb = {
        "@context": "https://schema.org",
        "@type": "BreadcrumbList",
        "itemListElement": [
            {"@type": "ListItem", "position": 1, "name": SITE_TITLE, "item": SITE_URL + "/"},
            {"@type": "ListItem", "position": 2, "name": p["title"], "item": post_url},
        ],
    }
    extra_ld = jsonld_script(breadcrumb)
    # 본문에 FAQPage JSON-LD 를 직접 넣은 글이면 자동 생성은 건너뛴다 (중복 방지)
    if '"FAQPage"' not in p["body_md"]:
        faq = extract_faq(p["body_md"])
        if len(faq) >= 2:
            extra_ld += jsonld_script(
                {
                    "@context": "https://schema.org",
                    "@type": "FAQPage",
                    "mainEntity": [
                        {
                            "@type": "Question",
                            "name": q,
                            "acceptedAnswer": {"@type": "Answer", "text": a},
                        }
                        for q, a in faq
                    ],
                }
            )
    jsonld = json.dumps(blogposting, ensure_ascii=False)
    content = f"""
<article class="post">
  <header class="post-head wrap-narrow">
    <a class="back" href="/">← 글 목록</a>
    {series}
    <h1>{esc(p['title'])}</h1>
    <div class="post-meta">
      <time datetime="{p['date'].isoformat()}">{human_date(p['date'])}</time>
      <span class="dot"></span>
      <span>{reading_minutes(p['body_md'])}분 읽기</span>
    </div>
    <div class="post-tags">{tags}</div>
  </header>
  {cta_top}
  <div class="wrap-narrow">{gallery}</div>
  <div class="wrap-narrow">{('<details class="toc-inline"><summary>목차 열기</summary>' + toc_html + '</details>') if toc_html else ''}</div>
  <div class="post-body-wrap wrap">
    <aside class="post-side">{toc_html}</aside>
    <div class="post-body">
      {body}
    </div>
  </div>
  {cta_bottom}
  <div class="wrap-narrow">{pn}</div>
  <script type="application/ld+json">{jsonld}</script>
  {extra_ld}
</article>"""
    content = content.replace("\n  \n", "\n")
    return page(f"{p['title']} — {SITE_TITLE}", p["summary"], post_url, content, "article", og_image, footer_promo=not p.get("hide_footer_promo"))


def render_tag_index(posts):
    tags = {}
    for p in posts:
        for t in p["tags"]:
            tags.setdefault(t, []).append(p)
    blocks = []
    for t, ps in sorted(tags.items(), key=lambda kv: (-len(kv[1]), kv[0])):
        items = "".join(
            f'<li><a href="/posts/{url_path(p["slug"])}/">{esc(p["title"])}</a>'
            f'<span class="tag-date">{human_date(p["date"])}</span></li>'
            for p in ps
        )
        blocks.append(
            f'<section class="tag-block"><h2><a href="/tags/{url_path(t)}/">#{esc(t)}</a>'
            f'<span class="chip-n">{len(ps)}</span></h2><ul class="tag-list">{items}</ul></section>'
        )
    content = f"""<section class="wrap-narrow page-head">
  <h1>태그</h1>
  <p class="lede">주제별로 모아 봅니다. 모두 {len(tags)}개.</p>
</section>
<section class="wrap-narrow tag-index">
  {''.join(blocks)}
</section>"""
    return page(f"태그 — {SITE_TITLE}", "주제별 글 모음", f"{SITE_URL}/tags/", content)


def render_tag_page(tag, posts):
    cards = "\n".join(post_card(p) for p in posts)
    content = f"""<section class="wrap-narrow page-head">
  <a class="back" href="/tags/">← 전체 태그</a>
  <h1>#{esc(tag)}</h1>
  <p class="lede">{len(posts)}편의 글</p>
</section>
<section class="wrap listing">
  <div class="cards">{cards}</div>
</section>"""
    # 글 1~2편짜리 태그 페이지(전체의 70% 이상)는 얇은 중복 페이지 — 색인은 허용하되 noindex 로 크롤 예산을 지킨다
    extra = '<meta name="robots" content="noindex, follow">' if len(posts) < 3 else ""
    return page(f"#{tag} — {SITE_TITLE}", f"{tag} 태그의 글 {len(posts)}편", f"{SITE_URL}/tags/{quote(tag)}/", content, extra_head=extra)


def render_404():
    content = """<section class="wrap-narrow page-head">
  <p class="eyebrow">404</p>
  <h1>찾는 페이지가 없습니다</h1>
  <p class="lede">주소가 바뀌었거나 글이 내려갔을 수 있습니다.</p>
  <p><a class="btn" href="/">글 목록으로</a></p>
</section>"""
    return page(f"404 — {SITE_TITLE}", "페이지를 찾을 수 없습니다", SITE_URL + "/404.html", content, extra_head='<meta name="robots" content="noindex">')


# ---------------------------------------------------------------------------
# 인라인 SVG 다이어그램
# ---------------------------------------------------------------------------

DIAGRAM_RE = re.compile(r"(?:<p>\s*)?\{\{diagram:([^|}]+?)(?:\|([^}]*))?\}\}\s*(?:</p>)?")


def inline_svg(rel: str) -> str:
    """assets/ 아래 SVG 파일을 페이지 안에 그대로 넣는다.

    인라인이라 라이트/다크 테마의 CSS 변수를 그대로 받고, 글자도 선명하다.
    파일이 없으면 조용히 빈 칸을 두지 않고 빌드를 세운다.
    """
    path = ROOT / rel
    if not path.is_file():
        raise FileNotFoundError(f"다이어그램 파일이 없습니다: {rel}")
    svg = path.read_text(encoding="utf-8").strip()
    if svg.startswith("<?xml"):
        svg = svg[svg.index("?>") + 2:].strip()
    return svg


def expand_diagrams(html_text: str) -> str:
    def rep(m):
        src, caption = m.group(1).strip(), (m.group(2) or "").strip()
        cap = f"<figcaption>{esc(caption)}</figcaption>" if caption else ""
        return (
            '<figure class="diagram">'
            f'<div class="diagram-scroll">{inline_svg(src)}</div>{cap}'
            "</figure>"
        )

    return DIAGRAM_RE.sub(rep, html_text)


def series_key(p):
    m = re.search(r"(\d{2})", p.get("series") or "")
    return (0, int(m.group(1))) if m else (1, 0)


PF_PROJECTS = [
    {
        "id": "db-doctor",
        "name": "db-doctor",
        "kicker": "진단 CLI",
        "lead": "운영 DB 30초 헬스체크",
        "body": (
            "장애 첫 5분에 실제로 던지는 질문 여섯 개를 (SQL 묶음, 판정 함수) 쌍으로 만들었습니다. "
            "모든 문장은 읽기 전용 세션과 statement_timeout 안에서만 돌고, 연결 없이 "
            "<code>--export-sql</code>로 같은 12문장을 뽑아 쓸 수 있습니다. "
            "출력은 터미널·Markdown·JSON 세 가지라 장애 채널과 CI 가 같은 결과를 봅니다."
        ),
        "svg": "assets/diagrams/pj-db-doctor.svg",
        "facts": [("6", "검사"), ("12", "SQL 문장"), ("266", "테스트"), ("0", "런타임 의존성")],
        "tags": ["Python", "PostgreSQL 13+", "MySQL 8.0", "CLI"],
        "repo": "https://github.com/jjm14ggd-max/db-doctor",
        "post": "06",
    },
    {
        "id": "ha-failover-lab",
        "name": "ha-failover-lab",
        "kicker": "실측 하네스",
        "lead": "Failover RTO 를 내 환경에서 다시 잰다",
        "body": (
            "PostgreSQL 16.2 스트리밍 복제를 띄우고, 부하가 흐르는 중에 primary 를 죽이고, "
            "standby 를 promote 해서 앱이 다시 커밋을 받기까지를 23회 쟀습니다. "
            "유실은 '커밋 성공 응답을 받은 행' 기준으로 세고, RTO 는 검지·promote·재연결로 쪼개서 봅니다. "
            "결과 원자료와 RDS Multi-AZ Terraform 이 함께 있습니다."
        ),
        "svg": "assets/diagrams/pj-ha-failover.svg",
        "facts": [("23회", "5 시나리오"), ("150~245ms", "RTO p50"), ("0.077%", "async 유실"), ("0건", "sync 유실")],
        "tags": ["PostgreSQL 16.2", "Streaming Replication", "Terraform", "RDS Multi-AZ"],
        "repo": "https://github.com/jjm14ggd-max/ha-failover-lab",
        "post": "08",
    },
    {
        "id": "k8s-db-monitoring-lab",
        "name": "k8s-db-monitoring-lab",
        "kicker": "K8s · 모니터링",
        "lead": "쿠버네티스에서 DB 를 운영한다는 것",
        "body": (
            "CloudNativePG 3노드 HA 클러스터를 매니페스트 하나로 선언하고, DBA 가 실제로 조치해야 하는 "
            "10개 지점에 PromQL 알람·런북·Grafana 대시보드(27패널)를 붙였습니다. "
            "매니페스트와 알람이 같은 메트릭 이름을 쓰는지 validate.py 가 CI 에서 검사합니다."
        ),
        "svg": "assets/diagrams/pj-k8s-cnpg.svg",
        "facts": [("3노드", "HA 클러스터"), ("10종", "알람 + 런북"), ("27개", "대시보드 패널"), ("CI", "계약 검증")],
        "tags": ["Kubernetes", "CloudNativePG", "Prometheus", "Grafana"],
        "repo": "https://github.com/jjm14ggd-max/k8s-db-monitoring-lab",
        "post": "12",
    },
    {
        "id": "ai-sql-guard-rag-lab",
        "name": "ai-sql-guard-rag-lab",
        "kicker": "AI × DB · 실측",
        "lead": "LLM SQL을 세 겹으로 거르고, 검색을 같은 질의로 잰다",
        "body": (
            "sqlglot AST로 SELECT 외 문장과 숨은 쓰기(데이터 수정 CTE·SELECT INTO·FOR UPDATE)를 "
            "DB에 닿기 전에 막고, 읽기 전용 트랜잭션과 statement_timeout/lock_timeout을 강제한 뒤, "
            "EXPLAIN (FORMAT JSON)의 총비용과 Seq Scan 규모로 마지막 판정을 합니다. "
            "Plan Rows(필터 통과 추정)가 아니라 pg_class.reltuples(테이블 크기)로 보는 것이 핵심입니다. "
            "같은 하네스에서 DBA 런북 24개·질의 42개로 BM25·TF-IDF·3-gram 벡터·RRF를 비교했습니다."
        ),
        "svg": "assets/diagrams/pj-ai-sql-guard.svg",
        "facts": [("54", "라벨 SQL"), ("226µs", "정적 검사 p50"), ("14/14", "계획 판정"), ("0.952", "3-gram Recall@3")],
        "tags": ["Python", "PostgreSQL 16.2", "sqlglot", "RAG"],
        "repo": "https://github.com/jjm14ggd-max/ai-sql-guard-rag-lab",
        "post": "15",
    },
    {
        "id": "pg-vacuum-xid-bloat-lab",
        "name": "pg-vacuum-xid-bloat-lab",
        "kicker": "실측 랩",
        "lead": "bloat 는 VACUUM 으로 안 줄어든다 — 그걸 숫자로",
        "body": (
            "PostgreSQL 16.2 를 띄우고 20만 행 테이블에 12패스 UPDATE 를 돌려 dead tuple 과 "
            "bloat 를 실제로 만들었습니다. 기본(0.2/200)과 튜닝(0.02/1000) autovacuum 을 같은 "
            "부하로 비교하고, 커밋 안 한 트랜잭션 하나로 xmin horizon 을 고정해 60만 dead tuple 이 "
            "하나도 안 지워지는 것을 재현했습니다. VACUUM 과 VACUUM FULL 의 잠금·소요·파일 크기를 "
            "같은 테이블에서 재고, freeze_max_age 를 낮춰 XID wraparound 방어 vacuum 이 스스로 "
            "뜨는 것까지 확인했습니다. 원자료 CSV·서버 로그·재현 스크립트가 함께 있습니다."
        ),
        "svg": "assets/diagrams/pj-pg-vacuum.svg",
        "facts": [("2.62×", "bloat 배수 (기본)"), ("0건", "xmin 고정 시 제거"), ("−85.3%", "VACUUM FULL 후"), ("3.4초", "wraparound vacuum 발동")],
        "tags": ["PostgreSQL 16.2", "autovacuum", "MVCC", "Bloat", "XID"],
        "repo": "https://github.com/jjm14ggd-max/pg-vacuum-xid-bloat-lab",
        "post": "14",
    },
    {
        "id": "db-stats-anomaly-lab",
        "name": "db-stats-anomaly-lab",
        "kicker": "통계 × DB",
        "lead": "옵티마이저의 170배 추정 오차를 재고, 알람의 오탐을 83배 줄이다",
        "body": (
            "PostgreSQL 16.2 에 60만 행 + 300만 행짜리 Zipf 편향·계층 종속 데이터를 만들어 "
            "카디널리티 추정 오차를 EXPLAIN (ANALYZE, FORMAT JSON) 으로 쟀습니다. "
            "CREATE STATISTICS (dependencies, mcv) 가 q-error 를 ×170 에서 ×1.02 로 떨어뜨리지만, "
            "플랜이 바뀌며 4.2배 느려지는 것까지 실측하고, 원인이 random_page_cost 라는 것을 "
            "강제 플랜 비교로 분리했습니다. 같은 저장소에 30일 43,200분 DB 메트릭에서 고정 임계값·"
            "이동 Z·MAD·EWMA·KS 검정을 같은 조건으로 비교한 하네스(anomaly_bench.py)가 있고, "
            "모든 원자료 CSV·플랜 JSON·18개 테스트가 함께 있습니다."
        ),
        "svg": "assets/diagrams/pj-db-stats-anomaly.svg",
        "facts": [("×170→×1.02", "q-error"), ("4.2배", "플랜이 느려진 폭"), ("439→5.3", "오탐/일 (EWMA)"), ("43,200분", "이상 탐지 데이터")],
        "tags": ["PostgreSQL 16.2", "CREATE STATISTICS", "EXPLAIN", "이상 탐지", "numpy"],
        "repo": "https://github.com/jjm14ggd-max/db-stats-anomaly-lab",
        "post": "통계 01",
    },
    {
        "id": "cdc-zero-downtime-lab",
        "name": "cdc-zero-downtime-lab",
        "kicker": "CDC · 무중단 전환",
        "lead": "논리 복제 지연과 컷오버를 내 환경 숫자로",
        "body": (
            "PostgreSQL 16.2 게시자 1대·구독자 2대를 띄우고 부하를 흘리며 논리 복제 지연을 "
            "하트비트로 쟀습니다(적용 시각을 apply worker 트리거로 찍어 폴링 오차 제거). "
            "구독자를 죽여 슬롯 WAL 적체를 재고, <code>max_slot_wal_keep_size</code>가 언제 "
            "슬롯을 포기하는지(<code>unreserved</code>→<code>lost</code>) 확인한 뒤, 읽기전용 동결·"
            "drain·시퀀스 동기화·승격·재지정 6단계 컷오버를 5회 돌렸습니다. "
            "유실 0행·중복 0건, 총 761ms — 그중 79%가 drain 입니다."
        ),
        "svg": "assets/diagrams/13-cdc-arch.svg",
        "facts": [("5회", "컷오버 · 유실 0행"), ("761ms", "컷오버 p50"), ("3.34MB/s", "슬롯 WAL 적체"), ("1,050 TPS", "적용 한계")],
        "tags": ["PostgreSQL 16.2", "Logical Replication", "CDC", "Slot WAL", "Zero-downtime"],
        "repo": "https://github.com/jjm14ggd-max/cdc-zero-downtime-lab",
        "post": "13",
    },
]

PF_STACK = [
    ("Oracle", [
        "AWR 대기 이벤트 Top 5 분해와 병목 추적",
        "바인드 피킹·히스토그램·SPM 으로 계획 고정",
        "ORA-01555 — 언두·리텐션·배치 트랜잭션 설계",
        "SCT · DMS CDC 로 무중단 이관 설계",
    ]),
    ("PostgreSQL", [
        "VACUUM·autovacuum, bloat 추정과 회수 판단",
        "pgvector HNSW/IVFFlat 선택과 RRF 하이브리드 검색",
        "스트리밍 복제와 failover RTO·유실 측정",
        "pg_stat_statements · HypoPG 로 계획 검증",
    ]),
    ("MySQL · InnoDB", [
        "Gap Lock·Next-Key Lock 과 데드락 로그 4단 해부",
        "Online DDL 알고리즘 선택과 MDL 대기열",
        "PK 워터마크 청크 삭제 · purge/HLL 관측",
        "파티션 DROP 으로 삭제 비용 없애기",
    ]),
    ("AWS", [
        "RDS · Aurora Blue/Green 과 Parameter Group 함정",
        "Replica Lag, RDS Proxy pinning, failover 패턴",
        "DMS CDC + 정합성 검증(체크섬·카운트)",
        "Terraform 으로 Multi-AZ · Read Replica 재현",
    ]),
    ("Kubernetes", [
        "CloudNativePG 3노드 HA, anti-affinity · PVC",
        "Prometheus 알람 10종 + 런북 annotation",
        "Grafana DBA 대시보드와 SLO 지표",
        "매니페스트·알람 계약을 CI 로 검증",
    ]),
    ("AI × DB 운영", [
        "Claude Code 에 운영 SQL 리뷰를 맡기는 5단 가드레일",
        "계획(EXPLAIN JSON) 기반 판정, 금지 구문 코드 차단",
        "Text-to-SQL 읽기 전용 롤 · 세션 · RLS 3겹",
        "하루 1회 정합성 점검 파이프라인",
    ]),
    ("통계 × 운영", [
        "선택도 추정과 q-error — 확장 통계(dependencies·mcv·ndistinct)",
        "조인 비용 모델 — random_page_cost·effective_cache_size 보정",
        "시계열 이상 탐지 — 임계값·Z·MAD·EWMA·KS 를 같은 조건에서 비교",
        "알람 예산 — 오탐을 '사람의 시간'으로 환산해 층을 나누기",
    ]),
    ("엔터프라이즈 스택", [
        "ZFS 스토리지 — recordsize·ashift·ARC·ZIL/SLOG·스냅샷·클론",
        "SafeDB 컬럼 암호화 — 방식별 검색 가능 범위와 인덱스·성능 트레이드오프",
        "TDM — 참조 무결성을 지키는 서브세팅과 재현되는 마스킹",
        "Informatica — 푸시다운·파티셔닝·커밋 간격으로 배치 병목 분리",
        "RemoteSQL — 접속 경로 일원화, SQL 결재, 대량 조회 통제, 감사 로그",
    ]),
]

# 거버넌스·스토리지 운영 트랙 — 실측 대신 구조·제약·체크리스트를 남긴 설계 노트 묶음
PF_TRACKS = [
    {
        "id": "governance",
        "name": "엔터프라이즈 거버넌스 · 스토리지 운영 트랙",
        "desc": (
            "운영 DB를 지키는 세 겹 — 스토리지(ZFS), 데이터(SafeDB · TDM), 접근(RemoteSQL). "
            "이 묶음은 랩 실측 대신 구조와 제약, 운영 체크리스트를 정리한 설계 노트입니다. "
            "숫자 대신 \"무엇을 포기하는지\"를 적었습니다."
        ),
        "items": [
            (
                "2026-12-11-zfs-db-storage-tuning",
                "ZFS 기반 DB 스토리지 운영과 튜닝",
                "recordsize 8K · 16K · 128K 정합 / ashift / ARC 이중 캐싱 / ZIL · SLOG / 스냅샷 · 클론",
            ),
            (
                "2026-12-11-safedb-tdm-informatica-governance",
                "SafeDB 암호화 · TDM 마스킹 · Informatica ETL 거버넌스",
                "암호 방식별 검색 가능 범위 / LIKE 우회 설계 / 서브셋 · 마스킹 6검증 / 배치 병목 5지점",
            ),
            (
                "2026-12-11-remotesql-db-access-governance",
                "RemoteSQL 접근제어 · SQL 결재 · 감사 운영",
                "경로 일원화 / SQL 지문 결재 / 대량 조회 임계값 / 감사 로그 이상 탐지",
            ),
        ],
    },
]

PF_RESULTS = [
    ("관리자 목록 쿼리", "50.1ms → 0.129ms", "약 390배", "70만 건 편향 데이터 랩, EXPLAIN ANALYZE BUFFERS"),
    ("Failover RTO", "p50 150~245ms", "142.1~561.8ms", "PG 16.2 스트리밍 복제, 5 시나리오 × 23회"),
    ("Failover 유실", "async 0.077%", "sync 0건", "커밋 ack 를 받은 행 집합의 차집합"),
    ("CDC 동기화 지연", "p50 4.7ms", "p95 121~672ms @1,000 TPS", "PG 16.2 논리 복제, 하트비트 20초 × 2회"),
    ("무중단 컷오버", "761ms p50", "유실 0행 · 중복 0건", "5회, 동결→drain→시퀀스→승격→재지정"),
    ("인덱스의 쓰기 비용", "29ms → 138ms", "4.7배 느려짐", "주문 2만 건 적재, 인덱스 0 → 4개"),
    ("Oracle 배치 지연", "41분 → 11분", "통계 복원 + SPM", "바인드 피킹으로 뒤집힌 계획 되돌리기"),
    ("진단 자동화", "12문장 · 6검사", "266 테스트", "장애를 실제로 만들어 통합 테스트 33건"),
    ("LLM SQL 차단", "26/26 · 오탐 0", "226µs p50", "AST 규칙 12개, 라벨 54건"),
    ("하이브리드 검색", "BM25 0.738 → 3-gram 0.952", "RRF 0.881", "런북 24개 · 질의 42개 Recall@3"),
    ("카디널리티 추정 오차", "×170 → ×1.02", "추정 68 → 11,585행", "PG 16.2 상관 3컬럼, CREATE STATISTICS"),
    ("정확해진 추정이 고른 플랜", "573.5ms → 103.6ms", "NL 97.7 vs Hash 475.5", "같은 데이터에서 조인 알고리즘만 강제 비교"),
    ("알람 오탐", "439 → 5.3건/일", "F1 0.248 → 0.673", "EWMA 이론 한계식을 실측 표준편차로 교체"),
]



def render_portfolio(posts):
    metrics = "".join(
        f'<li><b>{esc(v)}</b><span>{esc(k)}</span></li>'
        for v, k in [
            ("390×", "쿼리 실행 시간 개선 (50.1→0.129ms)"),
            ("150~245ms", "Failover RTO p50 (23회 실측)"),
            ("761ms", "무중단 컷오버 p50 (5회, 유실 0행)"),
            ("266", "자동화 테스트 (db-doctor)"),
            (f"{len(posts)}편", "연구노트 · 설계 노트"),
        ]
    )

    projects = []
    for i, pj in enumerate(PF_PROJECTS, 1):
        facts = "".join(f"<li><b>{esc(v)}</b>{esc(k)}</li>" for v, k in pj["facts"])
        tags = "".join(f'<span class="pf-tag">{esc(t)}</span>' for t in pj["tags"])
        projects.append(
            f"""<article class="pf-project" id="{pj['id']}">
  <header>
    <span class="pf-badge">{i:02d}</span>
    <h3>{esc(pj['name'])}</h3>
    <span class="pf-kicker">{esc(pj['kicker'])}</span>
    <a class="pf-repo" href="{attr(pj['repo'])}" rel="noopener">GitHub ↗</a>
  </header>
  <p class="pf-lead">{esc(pj['lead'])}</p>
  <p>{pj['body']}</p>
  <figure class="diagram pf-diagram"><div class="diagram-scroll">{inline_svg(pj['svg'])}</div></figure>
  <ul class="pf-facts">{facts}</ul>
  <div class="pf-tags">{tags}</div>
</article>"""
        )

    stack = "".join(
        f'<div class="pf-card"><h3>{esc(name)}</h3><ul>'
        + "".join(f"<li>{esc(item)}</li>" for item in items)
        + "</ul></div>"
        for name, items in PF_STACK
    )

    slug_map = {p["slug"]: p for p in posts}
    track_sections = []
    for tr in PF_TRACKS:
        entries = []
        for slug, name, line in tr["items"]:
            post = slug_map.get(slug)
            if post:
                title = f'<a href="/posts/{url_path(post["slug"])}/">{esc(name)}</a>'
            else:
                title = esc(name)
            entries.append(
                f'<li><h4>{title}</h4><p>{esc(line)}</p></li>'
            )
        track_sections.append(
            f'<div class="pf-track" id="{tr["id"]}">'
            f'<h3>{esc(tr["name"])}</h3><p class="pf-sub">{esc(tr["desc"])}</p>'
            f'<ul class="pf-track-list">{"".join(entries)}</ul></div>'
        )

    rows = "".join(
        f"<tr><td>{esc(a)}</td><td class=\"pf-num-cell\">{esc(b)}</td>"
        f"<td>{esc(c)}</td><td class=\"pf-how\">{esc(d)}</td></tr>"
        for a, b, c, d in PF_RESULTS
    )

    ordered = sorted(posts, key=series_key)
    notes = []
    project_no = 0
    for p in ordered:
        m = re.search(r"(\d{2})", p.get("series") or "")
        if m:
            num = m.group(1)
            if "통계 시리즈" in (p.get("series") or ""):
                num = "통계 " + num
            elif "설계 노트" in (p.get("series") or ""):
                num = "설계 " + num
        else:
            project_no += 1
            num = f"P{project_no}"
        notes.append(
            f'<li><span class="pf-num">{num}</span>'
            f'<a href="/posts/{url_path(p["slug"])}/">{esc(p["title"])}</a>'
            f'<span class="pf-note-tag">{esc(p["tags"][0] if p["tags"] else "")}</span></li>'
        )

    jsonld = json.dumps(
        {
            "@context": "https://schema.org",
            "@type": "ProfilePage",
            "mainEntity": {
                "@type": "Person",
                "name": "미니데이터",
                "alternateName": "minidata",
                "jobTitle": "Database Engineer",
                "description": "Oracle·PostgreSQL·MySQL 운영과 장애 대응, 벡터 검색과 Text-to-SQL 가드레일을 재현·측정으로 정리하는 DBA.",
                "url": "https://github.com/jjm14ggd-max",
                "knowsAbout": [
                    "Oracle", "PostgreSQL", "MySQL", "InnoDB", "AWS RDS", "Aurora",
                    "Kubernetes", "CloudNativePG", "pgvector", "Text-to-SQL", "Database Reliability",
                    "ZFS", "Test Data Management", "Data Masking", "Database Encryption", "Database Access Control",
                ],
            },
        },
        ensure_ascii=False,
    )

    content = f"""
<section class="pf-hero">
  <div class="wrap">
    <p class="eyebrow">PORTFOLIO · DATABASE RELIABILITY</p>
    <h1>장애를 재현하고,<br>숫자로 증명합니다</h1>
    <p class="lede">
      Oracle·PostgreSQL·MySQL 을 운영하며 겪은 문제를 그대로 두지 않고, 다시 만들어 재고 기록합니다.
      문서에 적힌 RTO 대신 내 환경의 RTO 를 재고, AI 가 제안한 인덱스를 계획과 실측으로 검증합니다.
      그 위에서 ZFS 스토리지, 컬럼 암호화, 테스트 데이터, DB 접근 통제를 함께 운영합니다.
      아래 {len(PF_PROJECTS)}개 프로젝트는 코드·원자료·재현 절차가 모두 공개 저장소에 있습니다.
    </p>
    <ul class="pf-metrics">{metrics}</ul>
    <p class="pf-hero-links">
      <a class="btn" href="/portfolio/summary/">1장 요약 (서류 제출용)</a>
      <a class="btn btn-ghost" href="/roadmap/">노선도로 보기</a>
      <a class="pf-link" href="#notes">글 {len(posts)}편 보기 →</a>
    </p>
  </div>
</section>

<section class="wrap pf-section" id="projects">
  <h2>오픈소스·인프라 프로젝트</h2>
  <p class="pf-sub">모두 “설치해 봤다”에서 끝내지 않고, 측정값과 런북을 남기는 것을 목표로 했습니다.</p>
  {''.join(projects)}
</section>

<section class="wrap pf-section" id="tracks">
  <h2>거버넌스 · 스토리지 운영 트랙</h2>
  <p class="pf-sub">실측 글과 별도로, 사내에서 운영하는 엔터프라이즈 스택의 구조와 제약을 정리한 설계 노트입니다.
  수치 대신 판단 순서와 체크리스트를 남겼습니다.</p>
  {''.join(track_sections)}
</section>

<section class="wrap pf-section" id="stack">
  <h2>다루는 스택</h2>
  <p class="pf-sub">도구 이름보다, 그 도구에서 무엇을 보고 무엇을 판단하는지를 적었습니다.</p>
  <div class="pf-stack">{stack}</div>
</section>

<section class="wrap pf-section" id="results">
  <h2>검증된 성과</h2>
  <p class="pf-sub">모두 이 블로그의 연구노트에 실험 조건과 원자료가 함께 있는 숫자입니다.</p>
  <div class="table-wrap pf-table">
    <table>
      <thead><tr><th>검증한 것</th><th>실측</th><th>비교 · 범위</th><th>어떻게 쟀나</th></tr></thead>
      <tbody>{rows}</tbody>
    </table>
  </div>
</section>

<section class="wrap pf-section" id="notes">
  <h2>연구노트 · 설계 노트 · {len(ordered)}편</h2>
  <p class="pf-sub">가설 → 실험 → 실측 → 체크리스트 순서로 쓴 기록입니다. 연구노트(숫자)는 실측값이 없는 글을 올리지 않았고,
  설계 노트(설계 NN)는 실측 대신 구조·제약·체크리스트를 정리한 글입니다.
  번호는 글에 적힌 연구노트 번호이고, P 는 프로젝트 글입니다.</p>
  <ol class="pf-notes">{''.join(notes)}</ol>
</section>

<section class="wrap pf-section pf-cta">
  <h2>코드와 원자료</h2>
  <p class="pf-sub">글에 쓴 실험 조건과 원자료, 랩 스크립트를 저장소에 함께 두었습니다.
  질문이나 피드백은 GitHub 이슈로 주시면 됩니다.</p>
  <p><a class="btn" href="https://github.com/jjm14ggd-max" rel="noopener">github.com/jjm14ggd-max</a></p>
</section>
<script type="application/ld+json">{jsonld}</script>"""
    desc = (
        "Oracle·PostgreSQL·MySQL 운영과 장애 대응을 재현·측정으로 정리한 DBA 포트폴리오. "
        "db-doctor, ha-failover-lab, k8s-db-monitoring-lab 과 실측 성과, "
        "ZFS·SafeDB·TDM·RemoteSQL 엔터프라이즈 거버넌스 설계 노트."
    )
    return page("포트폴리오 — 미니데이터", desc, f"{SITE_URL}/portfolio/", content)


def render_study():
    md = (ROOT / "study.md").read_text(encoding="utf-8")
    body, _toc = markdown_to_html(md)
    content = f"""
<article class="post">
  <header class="post-head wrap-narrow">
    <a class="back" href="/">← 글 목록</a>
    <p class="post-series">스터디 아카이브 · SQLP · AWS DB · SQL 30제</p>
    <h1>공부한 것을 한곳에 — SQLP · AWS DB · SQL 코딩테스트 30제</h1>
    <div class="post-meta">
      <span>핵심 요약 공개</span>
      <span class="dot"></span>
      <span>유료 PDF 전문 비공개</span>
    </div>
  </header>
  <div class="post-body-wrap wrap">
    <div class="post-body">
      {body}
    </div>
  </div>
</article>"""
    return page(
        f"스터디 아카이브 — SQLP · AWS DB · SQL 30제 — {SITE_TITLE}",
        "SQLP 시험 구조와 과락 계산, AWS SAA·DEA 도메인 비중과 RDS 판단표, SQL 코딩테스트 30제 구성과 실측 함정을 정리한 스터디 아카이브.",
        SITE_URL + "/study/",
        content,
    )


def _mtime_date(rel: str):
    """정적 파일의 마지막 수정 날짜 (없으면 None → lastmod 생략)."""
    try:
        return dt.date.fromtimestamp((ROOT / rel).stat().st_mtime)
    except OSError:
        return None


def render_feed(posts):
    items = []
    # 전체 본문 RSS 가 2.3MB 를 넘어 크롤러가 부담을 느낀다 → 최신 30편만 본문 포함
    for p in posts[:30]:
        body, _ = markdown_to_html(p["body_md"])
        body = body.replace("]]>", "]]&gt;")
        link = f"{SITE_URL}/posts/{quote(p['slug'])}/"
        items.append(
            f"""  <item>
    <title>{esc(p['title'])}</title>
    <link>{esc(link)}</link>
    <guid isPermaLink="true">{esc(link)}</guid>
    <pubDate>{rfc822(p['date'])}</pubDate>
    <description>{esc(p['summary'])}</description>
    <content:encoded><![CDATA[{body}]]></content:encoded>
  </item>"""
        )
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0" xmlns:content="http://purl.org/rss/1.0/modules/content/" xmlns:atom="http://www.w3.org/2005/Atom">
<channel>
  <title>{esc(SITE_TITLE)} — {esc(SITE_TAGLINE)}</title>
  <link>{SITE_URL}/</link>
  <description>{esc(SITE_DESC)}</description>
  <language>ko</language>
  <atom:link href="{SITE_URL}/feed.xml" rel="self" type="application/rss+xml"/>
  <lastBuildDate>{rfc822(dt.date.today())}</lastBuildDate>
{chr(10).join(items)}
</channel>
</rss>
"""


def render_sitemap(posts):
    urls = [
        (SITE_URL + "/", dt.date.today()),
        (SITE_URL + "/shop/", dt.date.today()),
        (SITE_URL + "/stickers/", dt.date.today()),
        (SITE_URL + "/portfolio/", dt.date.today()),
        (SITE_URL + "/portfolio/summary/", dt.date.today()),
        (SITE_URL + "/roadmap/", dt.date.today()),
        (SITE_URL + "/tools/", dt.date.today()),
        (SITE_URL + "/tools/sql-checker/", dt.date.today()),
        (SITE_URL + "/tools/db-size-calc/", dt.date.today()),
        (SITE_URL + "/tools/pii-masker/", dt.date.today()),
        (SITE_URL + "/tools/index-advisor/", dt.date.today()),
        (SITE_URL + "/tools/explain-analyzer/", dt.date.today()),
        (SITE_URL + "/tools/vacuum-bloat-calc/", dt.date.today()),
        (SITE_URL + "/tools/lock-diag/", dt.date.today()),
        (SITE_URL + "/study/", dt.date.today()),
        (SITE_URL + "/tags/", dt.date.today()),
        # 무료 돈 계산기 3종 (build.py 밖 정적 파일) · 하뿌 허브 — 마지막 수정일은 파일 mtime
        (SITE_URL + "/shop/rent_tax_calc.html", _mtime_date("shop/rent_tax_calc.html")),
        (SITE_URL + "/shop/fixed_cost_calc.html", _mtime_date("shop/fixed_cost_calc.html")),
        (SITE_URL + "/shop/salary_split_calc.html", _mtime_date("shop/salary_split_calc.html")),
        (SITE_URL + "/happu/", _mtime_date("happu/index.html")),
    ]
    tag_counts = {}
    for p in posts:
        for t in p["tags"]:
            tag_counts[t] = tag_counts.get(t, 0) + 1
    for p in posts:
        urls.append((f"{SITE_URL}/posts/{quote(p['slug'])}/", p["date"]))
        for t in p["tags"]:
            # noindex 처리한 얇은 태그 페이지(글 2편 이하)는 사이트맵에서도 뺀다
            if tag_counts.get(t, 0) >= 3:
                urls.append((f"{SITE_URL}/tags/{quote(t)}/", p["date"]))
    seen, rows = set(), []
    for u, d in urls:
        if u in seen:
            continue
        seen.add(u)
        lm = f"<lastmod>{d.isoformat()}</lastmod>" if d else ""
        rows.append(f"  <url><loc>{esc(u)}</loc>{lm}</url>")
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        + "\n".join(rows)
        + "\n</urlset>\n"
    )


FAVICON = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">
<rect width="32" height="32" rx="8" fill="#0d1420"/>
<g fill="none" stroke="#2ee6c5" stroke-width="2" stroke-linecap="round">
<ellipse cx="16" cy="9" rx="7.5" ry="3.2"/>
<path d="M8.5 9v7c0 1.8 3.4 3.2 7.5 3.2s7.5-1.4 7.5-3.2V9"/>
<path d="M8.5 16v7c0 1.8 3.4 3.2 7.5 3.2s7.5-1.4 7.5-3.2v-7"/>
</g></svg>
"""


# ---------------------------------------------------------------------------
# 실행
# ---------------------------------------------------------------------------

CSS_HASH = "dev"
JS_HASH = "dev"


def main():
    global CSS_HASH, JS_HASH
    CSS_HASH = file_hash(ROOT / "style.css")
    JS_HASH = file_hash(ROOT / "app.js")

    posts = load_posts()
    posts = import_inbox(posts)

    # 글 페이지
    for i, p in enumerate(posts):
        prev_p = posts[i + 1] if i + 1 < len(posts) else None
        next_p = posts[i - 1] if i > 0 else None
        out = ROOT / "posts" / p["slug"] / "index.html"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(render_post(p, prev_p, next_p), encoding="utf-8")

    # 태그 페이지
    tags = {}
    for p in posts:
        for t in p["tags"]:
            tags.setdefault(t, []).append(p)
    for t, ps in tags.items():
        out = ROOT / "tags" / t / "index.html"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(render_tag_page(t, ps), encoding="utf-8")

    (ROOT / "index.html").write_text(render_index(posts), encoding="utf-8")
    (ROOT / "portfolio").mkdir(exist_ok=True)
    (ROOT / "portfolio" / "index.html").write_text(render_portfolio(posts), encoding="utf-8")
    (ROOT / "portfolio" / "summary").mkdir(parents=True, exist_ok=True)
    (ROOT / "portfolio" / "summary" / "index.html").write_text(
        summary_page.render_summary(posts, page, url_path, PF_PROJECTS), encoding="utf-8"
    )
    (ROOT / "roadmap").mkdir(exist_ok=True)
    (ROOT / "roadmap" / "index.html").write_text(
        roadmap_page.render_roadmap(posts, page, url_path), encoding="utf-8"
    )
    for rel, html_text in tools_page.render_all(page, url_path):
        out = ROOT / rel
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(html_text, encoding="utf-8")
    (ROOT / "shop").mkdir(exist_ok=True)
    (ROOT / "shop" / "index.html").write_text(
        shop_page.render_shop(page, url_path), encoding="utf-8"
    )
    (ROOT / "study").mkdir(exist_ok=True)
    (ROOT / "study" / "index.html").write_text(render_study(), encoding="utf-8")
    (ROOT / "tags").mkdir(exist_ok=True)
    (ROOT / "tags" / "index.html").write_text(render_tag_index(posts), encoding="utf-8")
    (ROOT / "404.html").write_text(render_404(), encoding="utf-8")
    (ROOT / "feed.xml").write_text(render_feed(posts), encoding="utf-8")
    (ROOT / "sitemap.xml").write_text(render_sitemap(posts), encoding="utf-8")
    (ROOT / "robots.txt").write_text(
        "User-agent: *\nAllow: /\n\nSitemap: %s/sitemap.xml\n" % SITE_URL, encoding="utf-8"
    )
    (ROOT / "assets" / "favicon.svg").parent.mkdir(parents=True, exist_ok=True)
    (ROOT / "assets" / "favicon.svg").write_text(FAVICON, encoding="utf-8")

    # 사라진 글·태그의 산출물 정리 (다시 빌드했을 때 옛 페이지가 남지 않게)
    keep_posts = {p["slug"] for p in posts}
    for d in (ROOT / "posts").iterdir() if (ROOT / "posts").is_dir() else []:
        if d.is_dir() and d.name not in keep_posts:
            shutil.rmtree(d)
    for d in (ROOT / "tags").iterdir() if (ROOT / "tags").is_dir() else []:
        if d.is_dir() and d.name not in tags:
            shutil.rmtree(d)

    print(f"· {len(posts)}편 · 태그 {len(tags)}개 → index.html / posts/ / tags/ / feed.xml / sitemap.xml")
    for p in posts:
        print(f"    - {p['date']}  /posts/{p['slug']}/  ({','.join(p['tags'])})")


if __name__ == "__main__":
    sys.exit(main())
