#!/usr/bin/env python3
"""Generate the coupled-line components for PAPER_2pt and SLIDES_3pt.

A coupled line is two parallel transmission lines, four ports
(left1/right1 on the upper line, left2/right2 on the lower).  It comes in two
body styles and two sizes:

    style  "COAX"  the sideways-cylinder drawing of COAX1_MED / COAX1_THIN
           "RECT"  a plain rectangle of the same height (a generic line)
    size   "MED"   body height 27.2, as COAX1_MED
           "THIN"  body height 15,   as COAX1_THIN

Geometry is shared by the twins; only line weights differ per library.  Body
weights are copied from the single-line neighbour in each library:

    PAPER_2pt   COAX1_MED body 1 px     COAX1_THIN body 1 px
    SLIDES_3pt  COAX1_MED body 1.6 px   COAX1_THIN body 1.9 px

(The neighbours are not self-consistent -- PAPER's 1 px is an unset CSS
stroke-width, not a choice -- but these sit beside them, so they match.)

The part stretches horizontally like the coax: a gap break at the middle, the
right-hand end face and leads riding with the right ports.

    python tools/gen_coupled_lines.py                # install into the tree
    python tools/gen_coupled_lines.py --out DIR      # write candidates to DIR
    python tools/gen_coupled_lines.py --out DIR --pitch 20 30 40 --length 80 160
"""
from __future__ import annotations

import argparse
import math
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "src/diagrammer/components"
SUBDIR = "circuits/µwave/coax and twp"

FILL = "#cccbcb"          # coax body grey, from COAX1_*
DEFAULT_LENGTH = 80       # viewBox width; circuits footprint
MARGIN = 20               # port of the upper line sits this far below the top


@dataclass(frozen=True)
class Size:
    name: str
    rx: float        # end-face ellipse half-width
    ry: float        # half the body height
    back_x: float    # left (hidden) end ellipse centre
    face_inset: float  # right face centre is at L - face_inset
    rim_gap: float   # half-height of the opening in the face rim for the pin
    pitch: int       # default spacing between the two lines' ports


SIZES = {
    # From COAX1_MED: ellipse rx 7, ry 13.6, back centre 9.5
    "MED": Size("MED", rx=7.0, ry=13.6, back_x=9.0, face_inset=7.5,
                rim_gap=4.1, pitch=40),
    # From COAX1_THIN: ellipse rx 3.9, ry 7.5, back centre 5.5
    "THIN": Size("THIN", rx=3.9, ry=7.5, back_x=5.5, face_inset=4.5,
                 rim_gap=2.3, pitch=20),
}

LIBS = {
    "PAPER_2pt": {"lead": 2, "body": {"MED": 1.0, "THIN": 1.0}},
    "SLIDES_3pt": {"lead": 3, "body": {"MED": 1.6, "THIN": 1.9}},
}

RECT_RX = 0.0
RECT_INSET = 10.0         # rect body inset from the port edges (lead length)
RECT_FILL = FILL
FACE_FILL = "#fff"        # opaque, so an overlapped line is hidden behind it


def f(v: float) -> str:
    s = f"{v:.3f}".rstrip("0").rstrip(".")
    return "0" if s == "-0" else s


def coax_line(s: Size, L: float, cy: float) -> tuple[str, str, str]:
    """(artwork, left lead, right lead) for one cylinder centred on cy."""
    xb, xf = s.back_x, L - s.face_inset
    top, bot = cy - s.ry, cy + s.ry
    # silhouette: top edge, front-face left half (concave side), bottom edge,
    # back-end left half
    body = (f'<path class="st0" d="M{f(xb)},{f(top)} H{f(xf)} '
            f'A{f(s.rx)},{f(s.ry)} 0 0 0 {f(xf)},{f(bot)} H{f(xb)} '
            f'A{f(s.rx)},{f(s.ry)} 0 0 1 {f(xb)},{f(top)} Z"/>')
    # visible end face, open where the centre pin leaves it
    g = s.rim_gap
    dx = s.rx * math.sqrt(1 - (g / s.ry) ** 2)
    face = (f'<path class="st2" d="M{f(xf + dx)},{f(cy + g)} '
            f'A{f(s.rx)},{f(s.ry)} 0 1 1 {f(xf + dx)},{f(cy - g)}"/>')
    lead_l = f'<path class="st3" d="M0,{f(cy)} H{f(xb - s.rx)}"/>'
    lead_r = f'<path class="st3" d="M{f(xf)},{f(cy)} H{f(L)}"/>'
    return body + "\n    " + face, lead_l, lead_r


def rect_line(s: Size, L: float, cy: float) -> tuple[str, str, str]:
    x0, x1 = RECT_INSET, L - RECT_INSET
    rx = f' rx="{f(RECT_RX)}"' if RECT_RX else ""
    body = (f'<rect class="st1" x="{f(x0)}" y="{f(cy - s.ry)}" '
            f'width="{f(x1 - x0)}" height="{f(2 * s.ry)}"{rx}/>')
    lead_l = f'<path class="st3" d="M0,{f(cy)} H{f(x0)}"/>'
    lead_r = f'<path class="st3" d="M{f(x1)},{f(cy)} H{f(L)}"/>'
    return body, lead_l, lead_r


def build(style: str, size: str, lib: str, *, pitch: int | None = None,
          length: float = DEFAULT_LENGTH) -> str:
    s = SIZES[size]
    p = pitch if pitch is not None else s.pitch
    L = length
    H = 2 * MARGIN + p
    ys = (MARGIN, MARGIN + p)
    lead_w = LIBS[lib]["lead"]
    body_w = LIBS[lib]["body"][size]
    draw = coax_line if style == "COAX" else rect_line

    art, ll, lr = [], [], []
    for cy in ys:   # upper first, so the lower line is in front if they overlap
        a, l1, r1 = draw(s, L, cy)
        art.append(a)
        ll.append(l1)
        lr.append(r1)

    desc = (f"Coupled transmission lines, {style.lower()} style, "
            f"{size.lower()} weight: two parallel lines, four ports. "
            "Stretches horizontally.")
    nl = "\n    "
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<!-- Generated by tools/gen_coupled_lines.py; edit that, not this. -->
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {f(L)} {f(H)}">
  <desc>{desc}</desc>
  <defs>
    <style>
      .st0 {{ fill: {FILL}; stroke: #000; stroke-width: {f(body_w)}px; stroke-linejoin: round; }}
      .st1 {{ fill: {RECT_FILL}; stroke: #000; stroke-width: {f(body_w)}px; stroke-linejoin: round; }}
      .st2 {{ fill: {FACE_FILL}; stroke: #000; stroke-width: {f(body_w)}px; stroke-linecap: butt; stroke-linejoin: round; }}
      .st3 {{ fill: none; stroke: #000; stroke-width: {lead_w}px; stroke-linecap: butt; stroke-linejoin: round; }}
    </style>
  </defs>
  <g id="artwork">
    {nl.join(art)}
  </g>
  <g id="leads-left">
    {nl.join(ll)}
  </g>
  <g id="leads-right">
    {nl.join(lr)}
  </g>
  <g id="ports">
    <circle id="port:left1" cx="0" cy="{f(ys[0])}" r="3"/>
    <circle id="port:right1" cx="{f(L)}" cy="{f(ys[0])}" r="3"/>
    <circle id="port:left2" cx="0" cy="{f(ys[1])}" r="3"/>
    <circle id="port:right2" cx="{f(L)}" cy="{f(ys[1])}" r="3"/>
  </g>
  <g id="stretch">
    <line id="stretch:v" x1="{f(L / 2)}" y1="0" x2="{f(L / 2)}" y2="{f(H)}"/>
  </g>
</svg>
"""


def name(style: str, size: str) -> str:
    return f"CPL_{style}_{size}.svg"


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", type=Path, help="write candidates here instead")
    ap.add_argument("--pitch", type=int, nargs="*")
    ap.add_argument("--length", type=float, nargs="*")
    ap.add_argument("--rect-inset", type=float)
    ap.add_argument("--rect-fill")
    ap.add_argument("--rect-rx", type=float)
    ap.add_argument("--tag", default="", help="suffix for candidate names")
    a = ap.parse_args()
    global RECT_INSET, RECT_FILL, RECT_RX
    if a.rect_inset is not None:
        RECT_INSET = a.rect_inset
    if a.rect_fill:
        RECT_FILL = a.rect_fill
    if a.rect_rx is not None:
        RECT_RX = a.rect_rx

    for lib in LIBS:
        for style in ("COAX", "RECT"):
            for size in SIZES:
                if a.out is None:
                    d = ROOT / lib / SUBDIR
                    d.mkdir(parents=True, exist_ok=True)
                    (d / name(style, size)).write_text(build(style, size, lib))
                    continue
                for p in a.pitch or [None]:
                    for L in a.length or [DEFAULT_LENGTH]:
                        p_ = p if p is not None else SIZES[size].pitch
                        out = a.out / lib / f"{style}_{size}_p{p_}_L{int(L)}{a.tag}.svg"
                        out.parent.mkdir(parents=True, exist_ok=True)
                        out.write_text(build(style, size, lib, pitch=p, length=L))


if __name__ == "__main__":
    main()
