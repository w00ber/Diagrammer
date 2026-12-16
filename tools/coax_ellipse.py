#!/usr/bin/env python3
"""Exact ellipse pieces for the coax symbols, so every coax is mirror-symmetric.

The original Illustrator drawings put the face ellipse's handles about 0.4-0.8
pt off their mirror images, which shows when a coax is flipped about its axis.
Each piece here is built from quarter-ellipse cubics (handle factor
4(sqrt 2 - 1)/3, within 0.03 % of a true ellipse), and the open face outline is
cut where it meets y = axis +- gap and mirrored, so top and bottom agree
exactly.

Used by gen_coax_cuts.py and gen_coax_ext.py, and by
``python3 tools/coax_ellipse.py`` to rewrite the hand-drawn base symbols
(COAX1_THIN/MED/FAT, CRYO COAX1/2_MED) in place.
"""
from __future__ import annotations

import math
import re
import sys
from pathlib import Path
K = 4 * (math.sqrt(2) - 1) / 3      # quarter-ellipse handle factor

def num(v):
    s = f"{v:.2f}".rstrip("0").rstrip(".")
    return "0" if s in ("-0", "") else s

def _split(p, t):
    lerp = lambda a, b: (a[0] + (b[0]-a[0])*t, a[1] + (b[1]-a[1])*t)
    a, b, c = lerp(p[0], p[1]), lerp(p[1], p[2]), lerp(p[2], p[3])
    d, e = lerp(a, b), lerp(b, c); f = lerp(d, e)
    return [p[0], a, d, f], [f, e, c, p[3]]

def _bez(p, t):
    mt = 1 - t
    return tuple(mt**3*p[0][i] + 3*mt*mt*t*p[1][i] + 3*mt*t*t*p[2][i] + t**3*p[3][i] for i in range(2))

def C(p):
    return "C" + " ".join(f"{num(x)} {num(y)}" for x, y in p[1:])

def quarters(cx, rx, top, bot):
    cy, ry = (top + bot) / 2, (bot - top) / 2
    R, B, L, T = (cx+rx, cy), (cx, bot), (cx-rx, cy), (cx, top)
    q = {
      "RB": [R, (cx+rx, cy+K*ry), (cx+K*rx, bot), B],
      "BL": [B, (cx-K*rx, bot), (cx-rx, cy+K*ry), L],
      "LT": [L, (cx-rx, cy-K*ry), (cx-K*rx, top), T],
      "TR": [T, (cx+K*rx, top), (cx+rx, cy-K*ry), R],
      "TL": [T, (cx-K*rx, top), (cx-rx, cy-K*ry), L],
      "LB": [L, (cx-rx, cy+K*ry), (cx-K*rx, bot), B],
    }
    return q, cy

def cap(cx, rx, top, bot):
    """Rounded end: top -> left -> bottom (segments only, no M)."""
    q, _ = quarters(cx, rx, top, bot)
    return f"{C(q['TL'])} {C(q['LB'])}"

def face_left(cx, rx, top, bot):
    """Face ellipse's left half: bottom -> left -> top (segments only)."""
    q, _ = quarters(cx, rx, top, bot)
    return f"{C(q['BL'])} {C(q['LT'])}"

def face(cx, rx, top, bot, gap):
    """Visible face outline, open +-gap about the axis on the right."""
    q, cy = quarters(cx, rx, top, bot)
    rb = q["RB"]
    lo, hi = 0.0, 1.0
    for _ in range(60):
        m = (lo+hi)/2
        if _bez(rb, m)[1] < cy + gap: lo = m
        else: hi = m
    _, low = _split(rb, (lo+hi)/2)            # gap point -> bottom
    up = [(x, 2*cy - y) for x, y in reversed(low)]   # mirror: top -> gap point
    return (f"M{num(low[0][0])} {num(low[0][1])} {C(low)} {C(q['BL'])} "
            f"{C(q['LT'])} {C(up)}")

def body(face_cx, cap_cx, rx_face, rx_cap, top, bot):
    """Filled body: face bottom -> face left half -> top edge -> cap -> Z."""
    return (f"M{num(face_cx)} {num(bot)} {face_left(face_cx, rx_face, top, bot)} "
            f"L{num(cap_cx)} {num(top)} {cap(cap_cx, rx_cap, top, bot)} Z")


# --- the hand-drawn base symbols ---------------------------------------------
# (file, face centre x, cap centre x, rx, top, bot, gap): rx is shared by the
# face and the rounded end, gap is half the face outline's opening.
COMPONENTS = Path("src/diagrammer/components")
_PS = "circuits/µwave/coax and twp"
BASE = [
    (f"PAPER_2pt/{_PS}/COAX1_THIN.svg", 24.3, 5.5, 3.9, 12.5, 27.5, 2.3),
    (f"PAPER_2pt/{_PS}/COAX1_MED.svg", 33.5, 9.5, 7.0, 6.4, 33.6, 4.1),
    (f"PAPER_2pt/{_PS}/COAX1_FAT.svg", 31.1, 11.3, 9.6, 1.3, 38.7, 5.6),
    (f"SLIDES_3pt/{_PS}/COAX1_THIN.svg", 26.3, 5.5, 3.9, 12.5, 27.5, 2.3),
    (f"SLIDES_3pt/{_PS}/COAX1_MED.svg", 33.5, 8.5, 7.0, 6.4, 33.6, 4.1),
    (f"SLIDES_3pt/{_PS}/COAX1_FAT.svg", 31.1, 11.3, 9.6, 1.3, 38.7, 5.6),
    ("CRYO_WIRING_6pt/µwave/coax/COAX1_MED.svg", 110.5, 12.5, 7.0, 6.4, 33.6, 4.1),
    ("CRYO_WIRING_6pt/µwave/coax/COAX2_MED.svg", 110.5, 12.5, 7.0, 6.4, 33.6, 4.1),
]


def rewrite(path: Path, fx, cx, rx, top, bot, gap) -> bool:
    """Replace the artwork's body and face path data; every other byte stays."""
    text = path.read_text(encoding="utf-8")
    start = text.index('<g id="artwork">')
    nxt = re.search(r'<g id="(?!artwork)', text[start + 1:])
    end = start + 1 + nxt.start() if nxt else text.index("</svg>")
    art = text[start:end]
    ds = re.findall(r'\sd="([^"]*)"', art)
    if len(ds) != 2:
        raise SystemExit(f"{path}: expected 2 artwork paths, found {len(ds)}")
    body_d, face_d = (ds if ds[0].rstrip().endswith("Z") else ds[::-1])
    art = art.replace(f'd="{body_d}"', f'd="{body(fx, cx, rx, rx, top, bot)}"')
    art = art.replace(f'd="{face_d}"', f'd="{face(fx, rx, top, bot, gap)}"')
    new = text[:start] + art + text[end:]
    if new != text:
        path.write_text(new, encoding="utf-8")
    return new != text


def main(root: Path = COMPONENTS):
    for rel, *geo in BASE:
        if rewrite(root / rel, *geo):
            print("rewrote", root / rel)


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else COMPONENTS)
