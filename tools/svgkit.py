#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""작은 SVG 빌더 — 블로그 본문 다이어그램용.

- 좌표 계산을 코드로 두어 막대 길이·비율이 데이터와 어긋나지 않게 한다.
- 색은 CSS 변수(var(--surface) 등)를 fallback 과 함께 써서
  페이지에 인라인될 때는 라이트/다크 테마를 따라가고,
  파일만 열어 봐도 읽히게 한다.
- 글자 폭을 어림해 상자 밖으로 넘치는 라벨을 빌드 시점에 잡는다.
"""
from __future__ import annotations

import html
import math

FONT_STACK = (
    "var(--sans,'Pretendard',-apple-system,BlinkMacSystemFont,'Apple SD Gothic Neo',"
    "'Noto Sans KR','Malgun Gothic','Segoe UI',Roboto,sans-serif)"
)
MONO_STACK = (
    "var(--mono,'JetBrains Mono',ui-monospace,SFMono-Regular,'SF Mono',Menlo,Consolas,"
    "'D2Coding',monospace)"
)


def esc(s: str) -> str:
    return html.escape(s, quote=True)


def est_width(s: str, size: float, mono: bool = False) -> float:
    """라벨 폭 어림(px). 한글 1.0em, 영문 소문자 0.52em 기준의 보수적 추정."""
    w = 0.0
    for ch in s:
        if ch == " ":
            w += 0.3
        elif ord(ch) > 0x2E80:  # CJK·한글
            w += 1.0
        elif mono:
            w += 0.6
        elif ch.isupper():
            w += 0.66
        elif ch.isdigit():
            w += 0.57
        elif ch in "il.,:;'|":
            w += 0.3
        elif ch in "mwMW":
            w += 0.85
        else:
            w += 0.55
    return w * size


class Figure:
    """한 장의 SVG. 좌표는 viewBox 기준 픽셀."""

    def __init__(self, width: int, height: int, fig_id: str, title: str, desc: str):
        self.w = width
        self.h = height
        self.id = fig_id
        self.title = title
        self.desc = desc
        self.parts: list[str] = []
        self.warnings: list[str] = []

    # ── 텍스트 ────────────────────────────────────────────────
    def text(self, x, y, s, cls="tx", size=13, anchor="start", weight=None,
             mono=False, op=None, limit=None):
        if limit is not None:
            w = est_width(s, size, mono)
            if anchor == "middle":
                left, right = x - w / 2, x + w / 2
            elif anchor == "end":
                left, right = x - w, x
            else:
                left, right = x, x + w
            if left < limit[0] - 0.5 or right > limit[1] + 0.5:
                self.warnings.append(
                    f"{self.id}: 텍스트 넘침 '{s}' ({left:.0f}~{right:.0f} vs {limit[0]}~{limit[1]})"
                )
        attrs = [
            f'x="{x:.1f}"', f'y="{y:.1f}"', f'class="{cls}"', f'font-size="{size}"',
            f'text-anchor="{anchor}"',
        ]
        if weight:
            attrs.append(f'font-weight="{weight}"')
        if mono:
            attrs.append(f'font-family="{MONO_STACK}"')
        if op is not None:
            attrs.append(f'opacity="{op}"')
        self.parts.append(f'<text {" ".join(attrs)}>{esc(s)}</text>')
        return self

    # ── 도형 ──────────────────────────────────────────────────
    def rect(self, x, y, w, h, cls="panel", r=10, dash=None, stroke=None, fill=None, op=None):
        attrs = [f'x="{x:.1f}"', f'y="{y:.1f}"', f'width="{w:.1f}"', f'height="{h:.1f}"',
                 f'rx="{r}"', f'class="{cls}"']
        if dash:
            attrs.append(f'stroke-dasharray="{dash}"')
        if stroke:
            attrs.append(f'stroke="{stroke}"')
        if fill:
            attrs.append(f'fill="{fill}"')
        if op is not None:
            attrs.append(f'opacity="{op}"')
        self.parts.append(f'<rect {" ".join(attrs)}/>')
        return self

    def circle(self, cx, cy, r, cls="dot-accent", op=None):
        extra = f' opacity="{op}"' if op is not None else ""
        self.parts.append(f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="{r}" class="{cls}"{extra}/>')
        return self

    def line(self, x1, y1, x2, y2, cls="st", dash=None, width=1):
        extra = f' stroke-dasharray="{dash}"' if dash else ""
        self.parts.append(
            f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" '
            f'class="{cls}" stroke-width="{width}"{extra}/>'
        )
        return self

    def path(self, d, cls="st", dash=None, fill="none", width=1.4, marker="arrow"):
        extra = f' stroke-dasharray="{dash}"' if dash else ""
        m = f' marker-end="url(#{self.id}-{marker})"' if marker else ""
        self.parts.append(
            f'<path d="{d}" fill="{fill}" class="{cls}" stroke-width="{width}"{extra}{m}/>'
        )
        return self

    def polyline(self, pts, cls="st", dash=None, width=1.4, marker="arrow"):
        d = "M " + " L ".join(f"{x:.1f} {y:.1f}" for x, y in pts)
        return self.path(d, cls=cls, dash=dash, width=width, marker=marker)

    def arrow(self, x1, y1, x2, y2, cls="st", dash=None, width=1.4):
        return self.path(f"M {x1:.1f} {y1:.1f} L {x2:.1f} {y2:.1f}", cls=cls, dash=dash,
                         width=width)

    # ── 조합 ──────────────────────────────────────────────────
    def box(self, x, y, w, h, title, sub=None, sub2=None, cls="panel", tsize=13,
            ssize=11.5, mono_title=False, title_cls="tx", center=True, pad=10):
        self.rect(x, y, w, h, cls=cls)
        lines = [l for l in (sub, sub2) if l]
        n = 1 + len(lines)
        lh = 15.0 if not lines else 16.0
        if len(lines) == 2:
            lh = 14.0
            start = y + h / 2 - (lh * n) / 2 + 11.5
        else:
            start = y + h / 2 - (lh * n) / 2 + 11
        tx = x + w / 2 if center else x + pad
        anchor = "middle" if center else "start"
        lim = (x + pad, x + w - pad)
        self.text(tx, start, title, cls=title_cls, size=tsize, anchor=anchor,
                  weight=600, mono=mono_title, limit=lim)
        for i, line in enumerate(lines, 1):
            yy = start + lh * i
            self.text(tx, yy, line, cls="ts", size=ssize, anchor=anchor, mono=True, limit=lim)
        return self

    def chip(self, x, y, w, h, label, cls="chip", size=11.5, mono=False, lim=None):
        self.rect(x, y, w, h, cls=cls, r=h / 2)
        self.text(x + w / 2, y + h / 2 + 4, label, cls="tx", size=size, anchor="middle",
                  mono=mono, limit=lim or (x + 3, x + w - 3))
        return self

    def section(self, x, y, label, color_cls="lk"):
        self.circle(x, y - 4, 3, cls=f"dot-{color_cls}")
        self.text(x + 9, y, label, cls="tm", size=12, weight=600)
        return self

    def note(self, x, y, w, text, size=11.5, h=None, cls="note"):
        lines = text if isinstance(text, list) else [text]
        hh = h or (18 + 15 * (len(lines) - 1))
        self.rect(x, y, w, hh, cls=cls, r=8)
        for i, ln in enumerate(lines):
            self.text(x + 11, y + 16 + i * 15, ln, cls="ts", size=size, limit=(x + 8, x + w - 8))
        return self

    # ── 출력 ──────────────────────────────────────────────────
    def render(self) -> str:
        style = f"""
  #{self.id}{{--d-ink:#16202b}}
  #{self.id} text{{font-family:{FONT_STACK};letter-spacing:-0.01em}}
  #{self.id} .tx{{fill:var(--text,#16202b)}}
  #{self.id} .ts{{fill:var(--text-soft,#4a5768)}}
  #{self.id} .tm{{fill:var(--muted,#7b8898)}}
  #{self.id} .lk{{fill:var(--accent,#0d8b7c)}}
  #{self.id} .warn{{fill:var(--warn,#b45309)}}
  #{self.id} .panel{{fill:var(--surface,#fff);stroke:var(--line,#dde4ef);stroke-width:1.2}}
  #{self.id} .panel-soft{{fill:var(--surface-2,#f5f8fc);stroke:var(--line,#dde4ef);stroke-width:1.2}}
  #{self.id} .panel-accent{{fill:var(--accent-soft,rgba(13,139,124,.10));stroke:var(--accent,#0d8b7c);stroke-width:1.4}}
  #{self.id} .panel-warn{{fill:rgba(180,83,9,.08);stroke:var(--warn,#b45309);stroke-width:1.2}}
  #{self.id} .panel-dash{{fill:none;stroke:var(--line,#dde4ef);stroke-width:1.2;stroke-dasharray:5 5}}
  #{self.id} .chip{{fill:var(--surface-2,#f5f8fc);stroke:var(--line,#dde4ef);stroke-width:1.1}}
  #{self.id} .chip-accent{{fill:var(--accent-soft,rgba(13,139,124,.10));stroke:var(--accent-line,rgba(13,139,124,.35));stroke-width:1.1}}
  #{self.id} .note{{fill:var(--surface-2,#f5f8fc);stroke:var(--line,#dde4ef);stroke-width:1.1}}
  #{self.id} .st{{fill:none;stroke:var(--line,#dde4ef);stroke-width:1.4}}
  #{self.id} .st-ink{{fill:none;stroke:var(--text-soft,#4a5768);stroke-width:1.4}}
  #{self.id} .st-accent{{fill:none;stroke:var(--accent,#0d8b7c);stroke-width:1.6}}
  #{self.id} .st-warn{{fill:none;stroke:var(--warn,#b45309);stroke-width:1.5}}
  #{self.id} .dot-accent{{fill:var(--accent,#0d8b7c)}}
  #{self.id} .dot-ink{{fill:var(--text-soft,#4a5768)}}
  #{self.id} .dot-muted{{fill:var(--muted,#7b8898)}}
  #{self.id} .num{{fill:var(--bg,#ffffff)}}
  #{self.id} .bar-before{{fill:var(--muted,#7b8898);opacity:.55}}
  #{self.id} .bar-after{{fill:var(--accent,#0d8b7c)}}
  #{self.id} .bar-warn{{fill:var(--warn,#b45309);opacity:.75}}
  #{self.id} .grid{{stroke:var(--line-soft,#e9eef6);stroke-width:1}}
  #{self.id} .h-acc{{fill:var(--accent,#0d8b7c)}}
  #{self.id} .h-ink{{fill:var(--text-soft,#4a5768)}}
  #{self.id} .h-warn{{fill:var(--warn,#b45309)}}
"""
        defs = f"""<defs>
  <marker id="{self.id}-arrow" viewBox="0 0 10 10" refX="8.5" refY="5" markerWidth="6.5" markerHeight="6.5" orient="auto-start-reverse"><path d="M0 0 L10 5 L0 10 z" class="h-acc"/></marker>
  <marker id="{self.id}-arrow-ink" viewBox="0 0 10 10" refX="8.5" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse"><path d="M0 0 L10 5 L0 10 z" class="h-ink"/></marker>
  <marker id="{self.id}-arrow-warn" viewBox="0 0 10 10" refX="8.5" refY="5" markerWidth="6.5" markerHeight="6.5" orient="auto-start-reverse"><path d="M0 0 L10 5 L0 10 z" class="h-warn"/></marker>
</defs>"""
        body = "\n  ".join(self.parts)
        return (
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {self.w} {self.h}" '
            f'id="{self.id}" role="img" aria-labelledby="{self.id}-t {self.id}-d">\n'
            f'<title id="{self.id}-t">{esc(self.title)}</title>\n'
            f'<desc id="{self.id}-d">{esc(self.desc)}</desc>\n'
            f"<style>{style}</style>\n{defs}\n  {body}\n</svg>\n"
        )


def log_scale(v, vmin, vmax, x0, x1):
    lo, hi = math.log10(vmin), math.log10(vmax)
    t = (math.log10(v) - lo) / (hi - lo)
    return x0 + t * (x1 - x0)
