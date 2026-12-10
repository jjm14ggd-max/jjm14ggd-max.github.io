#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""다이어그램 미리보기 — SVG 를 PNG 로 렌더해 눈으로 확인한다(빌드 산출물 아님).

    python3 tools/preview_diagrams.py [--dark]
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

import resvg_py

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "assets" / "diagrams"
OUT = ROOT.parent / "tool-results" / "diagram-preview"

LIGHT = {
    "--bg": "#fbfcfe", "--surface": "#ffffff", "--surface-2": "#f5f8fc",
    "--line": "#dde4ef", "--line-soft": "#e9eef6", "--text": "#16202b",
    "--text-soft": "#4a5768", "--muted": "#7b8898", "--accent": "#0d8b7c",
    "--accent-line": "rgba(13,139,124,.35)", "--warn": "#b45309",
    "--sans": "sans-serif", "--mono": "monospace",
}
DARK = {
    "--bg": "#0b1018", "--surface": "#121a27", "--surface-2": "#16202f",
    "--line": "#223047", "--line-soft": "#1b2637", "--text": "#e8eef7",
    "--text-soft": "#b3c1d3", "--muted": "#8394a9", "--accent": "#2ee6c5",
    "--accent-line": "rgba(46,230,197,.4)", "--warn": "#e08b3a",
    "--sans": "sans-serif", "--mono": "monospace",
}

VAR_RE = re.compile(r"var\((--[a-z0-9-]+)(?:,([^()]*(?:\([^()]*\)[^()]*)*))?\)")


def substitute(svg: str, theme: dict) -> str:
    """resvg 는 CSS 사용자 변수를 못 읽으므로 미리보기용으로 값을 박아 넣는다."""
    def rep(m):
        name, fallback = m.group(1), m.group(2)
        if name in theme:
            return theme[name]
        return fallback if fallback else "#000"
    return VAR_RE.sub(rep, svg)


def main() -> int:
    dark = "--dark" in sys.argv
    theme = DARK if dark else LIGHT
    OUT.mkdir(parents=True, exist_ok=True)
    for f in sorted(SRC.glob("*.svg")):
        svg = substitute(f.read_text(encoding="utf-8"), theme)
        png = resvg_py.svg_to_bytes(svg_string=svg, background=theme["--surface"], zoom=1.4)
        dest = OUT / f"{f.stem}{'-dark' if dark else ''}.png"
        dest.write_bytes(bytes(png))
        print(dest)
    return 0


if __name__ == "__main__":
    sys.exit(main())
