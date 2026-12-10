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

SITE_TITLE = "미니데이터"
SITE_TAGLINE = "DB & AI Engineering Notes"
SITE_DESC = "데이터베이스와 AI 시스템을 운영하며 직접 재현하고 측정한 기록. Oracle·PostgreSQL·MySQL 튜닝, 장애 대응, 벡터 검색, Text-to-SQL."
SITE_URL = "https://jjm14ggd-max.github.io"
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
    ("/", "글"),
    ("/tags/", "태그"),
    ("/feed.xml", "RSS"),
]

HEAD = """<!doctype html>
<html lang="ko" data-theme="auto">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>
<meta name="description" content="{desc}">
<meta name="author" content="{author}">
<meta property="og:type" content="{og_type}">
<meta property="og:title" content="{title}">
<meta property="og:description" content="{desc}">
<meta property="og:url" content="{url}">
<meta property="og:site_name" content="{site_title}">
{og_image}
<meta name="twitter:card" content="summary_large_image">
<link rel="alternate" type="application/rss+xml" title="{site_title} RSS" href="/feed.xml">
<link rel="icon" href="/assets/favicon.svg" type="image/svg+xml">
<link rel="stylesheet" href="/style.css?v={css_hash}">
<script>try{{var t=localStorage.getItem('theme');if(t==='light'||t==='dark')document.documentElement.setAttribute('data-theme',t);}}catch(e){{}}</script>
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
    <p class="foot-note">글은 직접 재현·측정한 것만 적습니다. 잘못된 부분은 <a href="/feed.xml">RSS</a>로 새 글과 함께 확인하실 수 있습니다.</p>
    <p class="foot-copy">© {year} {site_title}. Built with a plain-Python static generator.</p>
  </div>
</footer>
<script src="/app.js?v={js_hash}" defer></script>
</body>
</html>
"""

MARK = '<svg viewBox="0 0 32 32" aria-hidden="true"><ellipse cx="16" cy="8" rx="9" ry="4"/><path d="M7 8v8c0 2.2 4 4 9 4s9-1.8 9-4V8"/><path d="M7 16v8c0 2.2 4 4 9 4s9-1.8 9-4v-8"/></svg>'


def page(title, desc, url, content, og_type="website", og_image=""):
    nav = "".join(
        '<a href="%s">%s</a>' % (url_path(href), esc(label)) for href, label in NAV
    )
    head = HEAD.format(
        title=attr(title),
        desc=attr(desc),
        author=attr(AUTHOR),
        site_title=esc(SITE_TITLE),
        tagline=esc(SITE_TAGLINE),
        url=attr(url),
        og_type=og_type,
        og_image=f'<meta property="og:image" content="{attr(og_image)}">' if og_image else "",
        mark=MARK,
        nav=nav,
        css_hash=CSS_HASH,
    )
    foot = FOOT.format(
        site_title=esc(SITE_TITLE),
        tagline=esc(SITE_TAGLINE),
        year=dt.date.today().year,
        js_hash=JS_HASH,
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
    <div class="hero-meta">
      <span>최근 업데이트 {human_date(latest)}</span>
      <span class="dot"></span>
      <span>{len(posts)}편</span>
      <span class="dot"></span>
      <a href="/feed.xml">RSS 구독</a>
    </div>
  </div>
</section>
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


def render_post(p, prev_p, next_p):
    body, toc = markdown_to_html(p["body_md"])
    tags = "".join(tag_chip(t) for t in p["tags"])
    series = f'<p class="post-series">{esc(p["series"])}</p>' if p["series"] else ""
    gallery = render_gallery(p["cards"])
    toc_html = render_toc(toc)
    nav = []
    if prev_p:
        nav.append(f'<a class="pn prev" href="/posts/{url_path(prev_p["slug"])}/"><span>이전 글</span><strong>{esc(prev_p["title"])}</strong></a>')
    if next_p:
        nav.append(f'<a class="pn next" href="/posts/{url_path(next_p["slug"])}/"><span>다음 글</span><strong>{esc(next_p["title"])}</strong></a>')
    pn = f'<nav class="post-nav">{"".join(nav)}</nav>' if nav else ""
    og_image = f"{SITE_URL}/{url_path(p['cards'][0])}" if p["cards"] else ""
    jsonld = json.dumps(
        {
            "@context": "https://schema.org",
            "@type": "BlogPosting",
            "headline": p["title"],
            "datePublished": p["date"].isoformat(),
            "dateModified": p["date"].isoformat(),
            "author": {"@type": "Person", "name": AUTHOR},
            "publisher": {"@type": "Person", "name": AUTHOR},
            "description": p["summary"],
            "mainEntityOfPage": f"{SITE_URL}/posts/{quote(p['slug'])}/",
            "keywords": ", ".join(p["tags"]),
        },
        ensure_ascii=False,
    )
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
  <div class="wrap-narrow">{gallery}</div>
  <div class="wrap-narrow">{('<details class="toc-inline"><summary>목차 열기</summary>' + toc_html + '</details>') if toc_html else ''}</div>
  <div class="post-body-wrap wrap">
    <aside class="post-side">{toc_html}</aside>
    <div class="post-body">
      {body}
    </div>
  </div>
  <div class="wrap-narrow">{pn}</div>
  <script type="application/ld+json">{jsonld}</script>
</article>"""
    return page(f"{p['title']} — {SITE_TITLE}", p["summary"], f"{SITE_URL}/posts/{quote(p['slug'])}/", content, "article", og_image)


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
    return page(f"#{tag} — {SITE_TITLE}", f"{tag} 태그의 글 {len(posts)}편", f"{SITE_URL}/tags/{quote(tag)}/", content)


def render_404():
    content = """<section class="wrap-narrow page-head">
  <p class="eyebrow">404</p>
  <h1>찾는 페이지가 없습니다</h1>
  <p class="lede">주소가 바뀌었거나 글이 내려갔을 수 있습니다.</p>
  <p><a class="btn" href="/">글 목록으로</a></p>
</section>"""
    return page(f"404 — {SITE_TITLE}", "페이지를 찾을 수 없습니다", SITE_URL + "/404.html", content)


def render_feed(posts):
    items = []
    for p in posts:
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
    urls = [(SITE_URL + "/", dt.date.today()), (SITE_URL + "/tags/", dt.date.today())]
    for p in posts:
        urls.append((f"{SITE_URL}/posts/{quote(p['slug'])}/", p["date"]))
        for t in p["tags"]:
            urls.append((f"{SITE_URL}/tags/{quote(t)}/", p["date"]))
    seen, rows = set(), []
    for u, d in urls:
        if u in seen:
            continue
        seen.add(u)
        rows.append(f"  <url><loc>{esc(u)}</loc><lastmod>{d.isoformat()}</lastmod></url>")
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
