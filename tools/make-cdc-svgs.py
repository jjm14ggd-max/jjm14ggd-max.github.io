#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""CDC 랩 실측 SVG 생성기.

../downloads/cdc-zero-downtime-lab/results/2026-12-11 의 원자료를 읽어
assets/diagrams/13~20,25-*.svg 를 만든다. 숫자를 손으로 옮겨 적지 않기 위한 스크립트.
"""
from __future__ import annotations

import csv
import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RES = ROOT.parent / "downloads" / "cdc-zero-downtime-lab" / "results" / "2026-12-11"
OUT = ROOT / "assets" / "diagrams"

INK = "#16202b"
SOFT = "#4a5768"
MUTED = "#7b8898"
LINE = "#dde4ef"
GRID = "#eef2f8"
ACCENT = "#0d8b7c"
ACCENT_S = "rgba(13,139,124,.10)"
WARN = "#b45309"
PANEL = "#ffffff"
BG = "#f7f9fc"

FONT = ("Pretendard,-apple-system,BlinkMacSystemFont,'Apple SD Gothic Neo',"
        "'Noto Sans KR','Malgun Gothic','Segoe UI',Roboto,sans-serif")


def head(w, h, title, desc):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" role="img" '
            f'aria-labelledby="t d" font-family="{FONT}">\n<title id="t">{title}</title>\n'
            f'<desc id="d">{desc}</desc>\n<rect width="{w}" height="{h}" fill="{BG}"/>\n')


def t(x, y, s, size=11, fill=SOFT, anchor="start", weight="400", op=1.0, italic=False):
    style = ' font-style="italic"' if italic else ""
    return (f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" fill="{fill}" text-anchor="{anchor}"'
            f' font-weight="{weight}" opacity="{op}"{style}>{s}</text>\n')


def box(x, y, w, h, fill=PANEL, stroke=LINE, rx=9, sw=1.1, dash=""):
    d = f' stroke-dasharray="{dash}"' if dash else ""
    return (f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{rx}" fill="{fill}" '
            f'stroke="{stroke}" stroke-width="{sw}"{d}/>\n')


def arrow(x1, y1, x2, y2, color=ACCENT, w=1.6, dash=""):
    d = f' stroke-dasharray="{dash}"' if dash else ""
    return (f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="{color}" stroke-width="{w}" '
            f'marker-end="url(#a)"{d}/>\n')


def scale(d0, d1, r0, r1):
    def f(v):
        if d1 == d0:
            return r0
        return r0 + (v - d0) * (r1 - r0) / (d1 - d0)
    return f


def axes(x0, x1, y0, y1, ymax, label, fmt=lambda v: f"{v:.0f}", ticks=4):
    s = []
    for i in range(ticks + 1):
        v = ymax * i / ticks
        y = scale(0, ymax, y1, y0)(v)
        s.append(f'<line x1="{x0}" y1="{y:.1f}" x2="{x1}" y2="{y:.1f}" stroke="{GRID}"/>')
        s.append(t(x0 - 8, y + 3.5, fmt(v), 10, MUTED, anchor="end"))
    s.append(t(x0 - 8, y0 - 10, label, 10, MUTED, anchor="end"))
    s.append(f'<line x1="{x0}" y1="{y0}" x2="{x0}" y2="{y1}" stroke="{LINE}"/>')
    s.append(f'<line x1="{x0}" y1="{y1}" x2="{x1}" y2="{y1}" stroke="{LINE}"/>')
    return "".join(s)


def line(pts, color, w=2.2, dash=""):
    d = " ".join(f"{'M' if i == 0 else 'L'}{x:.1f},{y:.1f}" for i, (x, y) in enumerate(pts))
    dd = f' stroke-dasharray="{dash}"' if dash else ""
    return (f'<path d="{d}" fill="none" stroke="{color}" stroke-width="{w}" '
            f'stroke-linejoin="round" stroke-linecap="round"{dd}/>\n')


def dots(pts, color, r=3.6):
    return "".join(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{r}" fill="{color}"/>\n' for x, y in pts)


def defs():
    return ('<defs><marker id="a" viewBox="0 0 10 10" refX="8.5" refY="5" markerWidth="6" '
            'markerHeight="6" orient="auto-start-reverse"><path d="M0 0 L10 5 L0 10 z" '
            f'fill="{ACCENT}"/></marker>'
            '<marker id="aw" viewBox="0 0 10 10" refX="8.5" refY="5" markerWidth="6" '
            'markerHeight="6" orient="auto-start-reverse"><path d="M0 0 L10 5 L0 10 z" '
            f'fill="{WARN}"/></marker></defs>\n')


# ---------------------------------------------------------------- 13. 구조


def arch():
    w, h = 760, 300
    s = head(w, h, "논리 복제 실측 랩 구조",
             "게시자 1대와 구독자 2대를 같은 호스트에 띄우고 하트비트로 커밋→적용 지연을 잰다.")
    s += defs()
    s += box(16, 16, 728, 268, PANEL)
    s += t(32, 40, "랩 구성 — 한 호스트, 포트만 다르게", 13, INK, weight="600")
    # app
    s += box(32, 58, 150, 78, "#fff", LINE)
    s += t(46, 80, "부하 생성기", 11, INK, weight="600")
    s += t(46, 98, "psycopg3 · 워커 2~16", 10, MUTED)
    s += t(46, 114, "INSERT 80 · 갱신 15 · 삭제 5", 9.5, MUTED)
    s += t(46, 128, "2KB 비압축 페이로드", 9.5, MUTED)
    # publisher
    s += box(228, 58, 190, 118, "#fff", LINE)
    s += t(242, 80, "게시자 :15432", 11, INK, weight="600")
    s += t(242, 98, "wal_level=logical", 9.5, MUTED)
    s += t(242, 114, "shop 6테이블", 9.5, MUTED)
    s += t(242, 130, "PUBLICATION pub_shop", 9.5, MUTED)
    s += t(242, 146, "hb 테이블 (하트비트)", 9.5, MUTED)
    s += t(242, 162, "pg_replication_slots", 9.5, MUTED)
    # slot
    s += box(452, 58, 118, 56, ACCENT_S, ACCENT, sw=1.3)
    s += t(461, 78, "sub1_slot", 10.5, ACCENT, weight="600")
    s += t(461, 94, "restart_lsn", 9, SOFT)
    s += t(461, 107, "confirmed_flush_lsn", 9, SOFT)
    # sub1
    s += box(604, 52, 124, 92, "#fff", LINE)
    s += t(616, 72, "구독자 A :15433", 10.5, INK, weight="600")
    s += t(616, 90, "apply worker 1개", 9.5, MUTED)
    s += t(616, 106, "shop.hb 트리거", 9.5, MUTED)
    s += t(616, 122, "→ t_applied 기록", 9.5, ACCENT)
    # sub2
    s += box(604, 164, 124, 92, "#fff", LINE)
    s += t(616, 184, "구독자 B :15434", 10.5, INK, weight="600")
    s += t(616, 202, "적용 중단 실험", 9.5, MUTED)
    s += t(616, 218, "(슬롯 WAL 적체)", 9.5, MUTED)

    s += arrow(182, 96, 226, 96)
    s += t(186, 88, "WAL", 9, ACCENT)
    s += arrow(418, 84, 450, 84)
    s += arrow(570, 80, 602, 80)
    s += arrow(570, 96, 602, 190)
    s += t(578, 128, "pgoutput", 8.5, MUTED)

    s += box(32, 176, 150, 92, "#fff", LINE, dash="4 4")
    s += t(46, 196, "계측", 11, INK, weight="600")
    s += t(46, 214, "· 100ms 샘플링", 9.5, MUTED)
    s += t(46, 230, "· 슬롯 잔량(bytes)", 9.5, MUTED)
    s += t(46, 246, "· 하트비트 지연(ms)", 9.5, MUTED)
    s += t(46, 262, "· n_tup_ins 증분", 9.5, MUTED)

    s += box(228, 196, 190, 72, "#fff", LINE, dash="4 4")
    s += t(242, 216, "앱(컷오버 실험)", 11, INK, weight="600")
    s += t(242, 234, "orders + outbox 한 트랜잭션", 9.5, MUTED)
    s += t(242, 250, "실패 시 같은 멱등키로 재시도", 9.5, MUTED)
    s += t(228, 286, "지연 = 커밋 시각 → 적용 워커가 t_applied를 찍은 시각 (폴링 오차 없음)", 9.5, MUTED)
    s += "</svg>\n"
    return s


# ------------------------------------------------------- 14. 지연 vs 처리량


def lag_tps():
    runs = []
    for p in sorted(RES.glob("a_run_w*.json")):
        runs.append(json.load(open(p, encoding="utf-8")))
    by = {}
    for r in runs:
        by.setdefault(r["scenario"], []).append(r)
    order = ["w2_200", "w4_500", "w8_1200", "w16_max"]
    labels = {"w2_200": "요청 200", "w4_500": "요청 500", "w8_1200": "요청 1,200", "w16_max": "무제한"}
    w, h = 700, 330
    s = head(w, h, "처리량 대비 동기화 지연", "20초 × 2회, 게시자 실제 TPS와 하트비트 지연 p50/p95.")
    s += box(12, 12, 676, 306, PANEL)
    s += t(28, 38, "처리량을 5배로 올려도 p50은 5ms 근처, p95만 벌어진다", 12.5, INK, weight="600")
    s += t(28, 56, "가로: 게시자 실측 TPS · 세로: 커밋 → 적용 지연(ms) · 점 2개 = 2회 측정", 9.5, MUTED)
    x0, x1, y0, y1 = 86, 654, 92, 268
    ymax = 700
    s += axes(x0, x1, y0, y1, ymax, "지연(ms)", lambda v: f"{v:.0f}", ticks=4)
    tps_all = [max(r["pub_tps_steady"] for r in by[k]) for k in order]
    sx = scale(0, 1150, x0, x1)
    sy = scale(0, ymax, y1, y0)
    for k in order:
        rs = by[k]
        xl = sum(r["pub_tps_steady"] for r in rs) / len(rs)
        s += f'<line x1="{sx(xl):.1f}" y1="{y0}" x2="{sx(xl):.1f}" y2="{y1}" stroke="{GRID}"/>'
        s += t(sx(xl), y1 + 16, f"{xl:.0f}", 10, MUTED, anchor="middle")
        s += t(sx(xl), y1 + 30, labels[k], 9.5, SOFT, anchor="middle")
    for k, color in (("w2_200", ACCENT), ("w4_500", ACCENT), ("w8_1200", ACCENT), ("w16_max", WARN)):
        pass
    p50 = [(sx(r["pub_tps_steady"]), sy(r["hb_lag_p50_ms"])) for k in order for r in by[k]]
    p95 = [(sx(r["pub_tps_steady"]), sy(r["hb_lag_p95_ms"])) for k in order for r in by[k]]
    s += line([(sx(sum(r["pub_tps_steady"] for r in by[k]) / len(by[k])),
                sy(sum(r["hb_lag_p50_ms"] for r in by[k]) / len(by[k]))) for k in order], ACCENT, 2.4)
    s += line([(sx(sum(r["pub_tps_steady"] for r in by[k]) / len(by[k])),
                sy(sum(r["hb_lag_p95_ms"] for r in by[k]) / len(by[k]))) for k in order], WARN, 2.4)
    s += dots(p50, ACCENT, 3.4)
    s += dots(p95, WARN, 3.4)
    s += t(x0 + 10, y0 + 14, "p50", 10, ACCENT)
    s += t(x0 + 44, y0 + 14, "p95", 10, WARN)
    s += t(28, 300, "무제한(16워커)에서 p95가 121~672ms로 튄다 — 적용 워커 1개가 1,000건/s 근처에서 포화된다.", 9.5, SOFT)
    s += "</svg>\n"
    return s


# ---------------------------------------------------------- 17. 슬롯 적체


def slot_bloat():
    rows = list(csv.DictReader(open(RES / "b_slot.csv", encoding="utf-8")))
    inv = list(csv.DictReader(open(RES / "b_invalidate.csv", encoding="utf-8")))
    series = {}
    for r in rows:
        series.setdefault(r["phase"], []).append((float(r["el_s"]), int(r["wal_retained_bytes"] or 0) / 1e6))
    for k, pts in series.items():
        peak = max(range(len(pts)), key=lambda i: pts[i][1])
        series[k] = pts[:peak + 1]
    invp = [(float(r["el_s"]), int(r["wal_retained_bytes"] or 0) / 1e6) for r in inv]
    w, h = 700, 320
    s = head(w, h, "구독자 중단 시 슬롯 WAL 적체",
             "게시자가 슬롯 때문에 보관하는 WAL. 가드 유무에 따라 3.3MB/s 증가와 상한이 갈린다.")
    s += box(12, 12, 676, 296, PANEL)
    s += t(28, 38, "슬롯 하나가 붙잡은 WAL — 30초에 100MB, 가드를 켜면 11~29초에 상한", 12.5, INK, weight="600")
    s += t(28, 56, "세로: current_insert_lsn − restart_lsn (MB) · 가로: 구독자 중단 후 경과(s)", 9.5, MUTED)
    x0, x1, y0, y1 = 78, 640, 84, 258
    s += axes(x0, x1, y0, y1, 112, "MB", lambda v: f"{v:.0f}", ticks=4)
    allpts = [p for v in series.values() for p in v] + invp
    xmax = max(p[0] for p in allpts)
    sx = scale(0, xmax, x0, x1)
    sy = scale(0, 112, y1, y0)
    for tt in range(0, int(xmax) + 1, 15):
        s += t(sx(tt), y1 + 16, f"{tt}s", 10, MUTED, anchor="middle")
    # 64MB limit line
    s += f'<line x1="{x0}" y1="{sy(64):.1f}" x2="{x1}" y2="{sy(64):.1f}" stroke="{LINE}" stroke-dasharray="4 4"/>'
    s += t(x1 - 4, sy(64) - 6, "가드 64MB", 9, MUTED, anchor="end")
    s += f'<line x1="{x0}" y1="{sy(16):.1f}" x2="{x1}" y2="{sy(16):.1f}" stroke="{LINE}" stroke-dasharray="2 3"/>'
    s += t(x1 - 4, sy(16) - 6, "가드 16MB", 9, MUTED, anchor="end")
    for k, color, lab in (("b1_unguarded", WARN, "가드 없음(−1) 3.34MB/s"),
                          ("b3_guarded", ACCENT, "가드 64MB → unreserved")):
        pts = series.get(k, [])
        if not pts:
            continue
        s += line([(sx(a), sy(b)) for a, b in pts], color, 2.3)
        ax, ay = pts[-1]
        s += t(sx(ax) - 6, sy(ay) - 8, lab, 9.5, color, anchor="end")
    if invp:
        s += line([(sx(a), sy(b)) for a, b in invp], INK, 2.1, "4 3")
        ax, ay = invp[-1]
        s += t(sx(ax) + 6, sy(ay) + 4, "가드 16MB → 11.5s에 lost", 9.5, INK)
    s += t(28, 292, "게시자는 세 경우 모두 쓰기 오류 0건이었다 — 가드는 디스크를 지키고, 대신 구독자의 재개 가능성을 포기한다.", 9.5, SOFT)
    s += "</svg>\n"
    return s


# -------------------------------------------------------- 18. 슬롯 상태


def slot_states():
    w, h = 700, 220
    s = head(w, h, "슬롯 wal_status 상태 전이",
             "reserved → unreserved → lost. 가드를 넘겨도 즉시 죽지 않고, WAL 제거가 지나야 lost가 된다.")
    s += defs()
    s += box(12, 12, 676, 196, PANEL)
    s += t(28, 38, "가드를 넘겨도 바로 죽지 않는다 — 상태가 두 단계로 나뉜다", 12.5, INK, weight="600")
    for i, (name, desc, color, fill) in enumerate([
        ("reserved", "보관량 ≤ max_slot_wal_keep_size\n구독자 재개 보장", ACCENT, ACCENT_S),
        ("unreserved", "상한 초과 · WAL 제거 가능\n복구는 운에 달림", "#c98a2e", "rgba(201,138,46,.10)"),
        ("lost", "restart_lsn 사라짐\n재동기화만 가능", "#9c2b1e", "rgba(156,43,30,.09)"),
    ]):
        x = 34 + i * 218
        s += box(x, 62, 190, 76, fill, color, sw=1.4)
        s += t(x + 12, 84, name, 11.5, color, weight="600")
        for j, ln in enumerate(desc.split("\n")):
            s += t(x + 12, 104 + j * 16, ln, 9.5, SOFT)
        if i < 2:
            s += arrow(x + 192, 100, x + 214, 100)
    s += t(34, 168, "측정: 64MB 가드 → 29.4초에 unreserved(보관 78.9MB) · 16MB 가드 → 11.5초에 lost · 게시자 쓰기 오류 0건", 9.5, SOFT)
    s += t(34, 188, "unreserved에서 재개하면 WAL이 아직 남아 0.1초에 따라잡았다. lost는 DROP → 스키마부터 재동기화(167만 행 28초).", 9.5, MUTED)
    s += "</svg>\n"
    return s


# ------------------------------------------------------- 20. 컷오버 타임라인


def cutover():
    rounds = []
    for p in sorted(RES.glob("c_round_safe_*.json")):
        rounds.append(json.load(open(p, encoding="utf-8")))
    w, h = 700, 300
    s = head(w, h, "무중단 컷오버 단계 분해",
             "5회 컷오버의 단계별 소요. 총 759~868ms 중 drain이 79%.")
    s += box(12, 12, 676, 276, PANEL)
    s += t(28, 38, "컷오버 761ms의 내역 — 5회 중 4회가 760ms 근처", 12.5, INK, weight="600")
    s += t(28, 56, "동결 50ms · drain 603ms · 시퀀스 32ms · 승격 39ms · 첫 쓰기 24ms", 9.5, MUTED)
    parts = [("freeze_ms", "#9aa6b5", "동결"), ("drain_ms", ACCENT, "drain"),
             ("seqsync_ms", "#7cc3b7", "시퀀스"), ("promote_ms", "#3f5a75", "승격"),
             ("first_write_ms", WARN, "첫 쓰기")]
    x0, x1, y0, y1 = 70, 660, 92, 236
    ymax = 950
    s += axes(x0, x1, y0, y1, ymax, "ms", lambda v: f"{v:.0f}", ticks=4)
    n = len(rounds)
    bw = 46
    for i, r in enumerate(rounds):
        x = x0 + (i + 0.5) * (x1 - x0) / n - bw / 2
        acc = 0
        for key, color, _ in parts:
            v = r.get(key) or 0
            top = scale(0, ymax, y1, y0)(acc + v)
            bot = scale(0, ymax, y1, y0)(acc)
            s += f'<rect x="{x:.1f}" y="{top:.1f}" width="{bw}" height="{max(0.8, bot - top):.1f}" fill="{color}"/>'
            acc += v
        s += t(x + bw / 2, scale(0, ymax, y1, y0)(acc) - 6, f"{acc:.0f}", 9.5, INK, anchor="middle", weight="600")
        s += t(x + bw / 2, y1 + 16, r["round"].replace("safe_", "r"), 9.5, MUTED, anchor="middle")
    for j, (_, color, lab) in enumerate(parts):
        lx = x0 + j * 96
        s += f'<rect x="{lx}" y="{258}" width="9" height="9" rx="2" fill="{color}"/>'
        s += t(lx + 14, 266, lab, 9.5, SOFT)
    s += t(28, 284, "유실 0행 · 중복 0건 · 아웃박스 중복 0건 (5/5). 단계를 빼면: 동결 생략 4~5행 유실, 시퀀스 생략 시 첫 쓰기 실패.", 9.5, SOFT)
    s += "</svg>\n"
    return s


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "13-cdc-arch.svg").write_text(arch(), encoding="utf-8")
    (OUT / "14-lag-tps.svg").write_text(lag_tps(), encoding="utf-8")
    (OUT / "17-slot-bloat.svg").write_text(slot_bloat(), encoding="utf-8")
    (OUT / "18-slot-states.svg").write_text(slot_states(), encoding="utf-8")
    (OUT / "20-cutover.svg").write_text(cutover(), encoding="utf-8")
    print("written")


if __name__ == "__main__":
    main()
