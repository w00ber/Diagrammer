#!/usr/bin/env python3
"""Generate the cut-end coax symbols COAX1_{FAT,MED}_{LCUT,RCUT}.

They ship as twins in PAPER_2pt (2 px leads) and SLIDES_3pt (3 px leads), each
drawn from that library's own COAX1_FAT / COAX1_MED. A cut coax is that
plain cylinder with one end broken off
along an S-shaped wave, the usual "continues indefinitely" mark:

    LCUT  left end is the cut, the face and port stay on the right
    RCUT  right end is the cut, the rounded end and port stay on the left

The cut is real geometry, not a white mask, so it reads on any background:

  * the grey body is a closed path whose cut side *is* the wave;
  * the top and bottom outlines are filled bands (a stroke turned into its
    outline), so their ends follow the wave instead of stopping square;
  * the rest of the outline (face ellipse, rounded end) stays a stroke and
    meets the bands where its tangent is horizontal, so the join is invisible.

LCUT and RCUT use the same wave with the same phase, so the two pieces of a
broken line would fit back together. The wave is a chain of cubics with
vertical tangents at its extremes (a sine look-alike); its half period is half
the body height, so it crosses each outline at mid-swing, which slants the
outline's end.

Run from the repo root:  python3 tools/gen_coax_cuts.py
"""
from __future__ import annotations

from pathlib import Path

COMPONENTS = Path("src/diagrammer/components")
SUBDIR = "circuits/µwave/coax and twp"
LIBRARIES = {"PAPER_2pt": 2.0, "SLIDES_3pt": 3.0}   # lead width

# --- wave ------------------------------------------------------------------
WAVE_AMP_FRAC = 0.065   # half peak-to-peak swing, as a fraction of body height
WAVE_HANDLE = 0.5       # control-point reach, as a fraction of the half period
WAVE_PHASE = -1         # -1: the wave first bulges left (toward -x) below the top

# --- per-size geometry, copied from PAPER_2pt COAX1_FAT.svg / COAX1_MED.svg --
SIZES = {
    "FAT": dict(
        top=1.3, bot=38.7, stroke=1.6,
        # rounded (left) end, from the top outline round to the bottom one
        cap_x=11.3,
        cap="C6.1 1.3 1.7 9.7 1.7 20 C1.7 30.3 6 38.7 11.3 38.7",
        # face ellipse (right end): its left half, bottom to top ...
        face_x=31.1,
        face_left="C25.9 38.7 21.5 30.3 21.5 20 C21.5 9.7 25.8 1.3 31.1 1.3",
        # ... and the visible outline, open where the inner conductor leaves
        face="M40.2 25.6 C39 33.2 35.4 38.7 31.1 38.7 C26.8 38.7 21.5 30.3 21.5 20 "
             "C21.5 9.7 25.8 1.3 31.1 1.3 C36.4 1.3 39.1 6.8 40.2 14.4",
        lead_right="M40 20 L32.2 20",
        lead_left="M1.2 20 L0 20",
        # centre line of the wave for each cut
        lcut_x=11.5, rcut_x=23.2,
    ),
    "MED": dict(
        top=6.4, bot=33.6, stroke=1.0,
        cap_x=9.5,
        cap="C5.7 6.4 2.5 12.5 2.5 20 S5.6 33.6 9.5 33.6",
        face_x=33.5,
        face_left="C29.7 33.6 26.5 27.5 26.5 20 S29.6 6.4 33.5 6.4",
        face="M40.1 24.1 C39.2 29.6 36.6 33.6 33.5 33.6 S26.5 27.5 26.5 20 "
             "S29.6 6.4 33.5 6.4 S39.3 10.4 40.1 15.9",
        lead_right="M40 20 L34.3 20",
        lead_left="M2 20 L0 20",
        lcut_x=9.75, rcut_x=24.85,
    ),
}

# Where a library's own COAX1_<size>.svg differs from the PAPER_2pt drawing.
LIBRARY_OVERRIDES = {
    ("SLIDES_3pt", "FAT"): dict(lead_left="M1 20 L0 20"),
    ("SLIDES_3pt", "MED"): dict(
        stroke=1.6,
        cap_x=8.5,
        cap="C4.7 6.4 1.5 12.5 1.5 20 S4.6 33.6 8.5 33.6",
        lead_left="M0.5 20 L0 20",
        lead_right="M40 20 L33.2 20",
    ),
}

BODY_FILL = "#cccbcb"
OVERLAP = 0.2   # bands run this far under the stroke they meet, so no seam shows


# --- cubic helpers -----------------------------------------------------------
def _bez(p, t):
    mt = 1 - t
    return tuple(mt**3 * p[0][i] + 3 * mt * mt * t * p[1][i]
                 + 3 * mt * t * t * p[2][i] + t**3 * p[3][i] for i in range(2))


def _split(p, t):
    lerp = lambda a, b: (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)
    a, b, c = lerp(p[0], p[1]), lerp(p[1], p[2]), lerp(p[2], p[3])
    d, e = lerp(a, b), lerp(b, c)
    f = lerp(d, e)
    return [p[0], a, d, f], [f, e, c, p[3]]


def _t_at_y(p, y):
    """Parameter where a y-monotonic cubic reaches y (None if outside it)."""
    if not min(p[0][1], p[3][1]) <= y <= max(p[0][1], p[3][1]):
        return None
    lo, hi = 0.0, 1.0
    for _ in range(60):
        m = (lo + hi) / 2
        if _bez(p, m)[1] < y:
            lo = m
        else:
            hi = m
    return (lo + hi) / 2


def wave_chain(xc, top, bot):
    """The S-wave as y-monotonic cubics, running downward past both outlines."""
    h = bot - top
    half = h / 2                       # half period
    amp = WAVE_AMP_FRAC * h
    yc = (top + bot) / 2
    k = WAVE_HANDLE * half
    # extremes at yc -3/2 half, -1/2, +1/2, +3/2 half: outlines fall mid-swing
    nodes = []
    for i, f in enumerate((-1.5, -0.5, 0.5, 1.5)):
        side = WAVE_PHASE * (-1) ** (i + 1)
        nodes.append((xc + side * amp, yc + f * half))
    return [[a, (a[0], a[1] + k), (b[0], b[1] - k), b] for a, b in zip(nodes, nodes[1:])]


def trim(chain, y0, y1):
    """The part of a downward chain between y0 and y1."""
    out = []
    for seg in chain:
        lo, hi = seg[0][1], seg[3][1]
        if hi <= y0 or lo >= y1:
            continue
        if lo < y0:
            seg = _split(seg, _t_at_y(seg, y0))[1]
        if seg[3][1] > y1:
            seg = _split(seg, _t_at_y(seg, y1))[0]
        out.append(seg)
    return out


def rev(chain):
    return [[s[3], s[2], s[1], s[0]] for s in reversed(chain)]


def num(v):
    s = f"{v:.2f}".rstrip("0").rstrip(".")
    return "0" if s == "-0" else s


def pt(p):
    return f"{num(p[0])} {num(p[1])}"


def curves(chain):
    return " ".join(f"C{pt(s[1])} {pt(s[2])} {pt(s[3])}" for s in chain)


# --- symbol assembly ---------------------------------------------------------
GUIDE = """  <g id="guide" display="none">
    <path d="M80 0 L80 40" fill="none" stroke="#999999" stroke-width="0.2" stroke-linejoin="round"/>
    <path d="M-40 40 L-40 0" fill="none" stroke="#999999" stroke-width="0.2" stroke-linejoin="round"/>
    <path d="M-20 0 L-20 40" fill="none" stroke="#999999" stroke-width="0.2" stroke-linejoin="round"/>
    <path d="M0 0 L0 40" fill="none" stroke="#999999" stroke-width="0.2" stroke-linejoin="round"/>
    <path d="M20 0 L20 40" fill="none" stroke="#999999" stroke-width="0.2" stroke-linejoin="round"/>
    <path d="M40 0 L40 40" fill="none" stroke="#999999" stroke-width="0.2" stroke-linejoin="round"/>
    <path d="M60 0 L60 40" fill="none" stroke="#999999" stroke-width="0.2" stroke-linejoin="round"/>
    <path d="M-40 0 L80 0" fill="none" stroke="#999999" stroke-width="0.2" stroke-linejoin="round"/>
    <path d="M-40 20 L80 20" fill="none" stroke="#999999" stroke-width="0.2" stroke-linejoin="round"/>
    <path d="M-40 40 L80 40" fill="none" stroke="#999999" stroke-width="0.2" stroke-linejoin="round"/>
  </g>"""

TEMPLATE = """<?xml version="1.0" encoding="UTF-8"?>
<!-- Generated by tools/gen_coax_cuts.py; edit the generator, not this file. -->
<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" width="40" height="40" viewBox="0 0 40 40">
  <title>{name}</title>
{guide}
  <g id="ports">
    <circle id="port:{port}" fill="#cc6666" cx="{port_x}" cy="20" r="3"/>
  </g>
  <g id="artwork">
{artwork}
  </g>
  <g id="stretch">
    <line id="stretch:v" fill="none" stroke="#cc0033" stroke-width="0.9" stroke-miterlimit="10" x1="20" y1="0" x2="20" y2="40"/>
  </g>
  <g id="leads">
    <path d="{lead}" fill="none" stroke="#000000" stroke-width="{lead_w}" stroke-linecap="round" stroke-linejoin="round"/>
  </g>
</svg>
"""


def band(chain, y, w, x_end, cut_on_left):
    """An outline of width w centred on y, from the wave to x_end."""
    seg = trim(chain, y - w / 2, y + w / 2)       # wave, downward
    a, b = seg[0][0], seg[-1][3]
    if cut_on_left:   # wave is the band's left end: go down it, back along the right
        return (f"M{pt(a)} {curves(seg)} L{num(x_end)} {num(b[1])} "
                f"L{num(x_end)} {num(a[1])} Z")
    return (f"M{pt(a)} L{num(x_end)} {num(a[1])} L{num(x_end)} {num(b[1])} "
            f"L{pt(b)} {curves(rev(seg))} Z")


def build(library, size, cut):
    g = {**SIZES[size], **LIBRARY_OVERRIDES.get((library, size), {})}
    top, bot, w = g["top"], g["bot"], g["stroke"]
    stroke = f'fill="none" stroke="#000000" stroke-width="{num(w)}" stroke-linejoin="round"'
    fill_black = 'fill="#000000"'
    if cut == "LCUT":
        chain = wave_chain(g["lcut_x"], top, bot)
        wave = trim(chain, top, bot)
        body = (f"M{num(g['face_x'])} {num(bot)} {g['face_left']} "
                f"L{pt(wave[0][0])} {curves(wave)} Z")
        x_end = g["face_x"] + OVERLAP
        art = [
            f'    <path d="{body}" fill="{BODY_FILL}"/>',
            f'    <path d="{band(chain, top, w, x_end, True)}" {fill_black}/>',
            f'    <path d="{band(chain, bot, w, x_end, True)}" {fill_black}/>',
            f'    <path d="{g["face"]}" {stroke}/>',
        ]
        port, port_x, lead = "right", 40, g["lead_right"]
    else:
        chain = wave_chain(g["rcut_x"], top, bot)
        wave = trim(chain, top, bot)
        cap_x = g["cap_x"]
        body = (f"M{pt(wave[0][0])} L{num(cap_x)} {num(top)} {g['cap']} "
                f"L{pt(wave[-1][3])} {curves(rev(wave))} Z")
        x_end = cap_x - OVERLAP
        art = [
            f'    <path d="{body}" fill="{BODY_FILL}"/>',
            f'    <path d="M{num(cap_x)} {num(top)} {g["cap"]}" {stroke}/>',
            f'    <path d="{band(chain, top, w, x_end, False)}" {fill_black}/>',
            f'    <path d="{band(chain, bot, w, x_end, False)}" {fill_black}/>',
        ]
        port, port_x, lead = "left", 0, g["lead_left"]
    name = f"COAX1_{size}_{cut}.svg"
    return name, TEMPLATE.format(name=name, guide=GUIDE, port=port, port_x=port_x,
                                 artwork="\n".join(art), lead=lead,
                                 lead_w=num(LIBRARIES[library]))


def main(root: Path = COMPONENTS):
    for library in LIBRARIES:
        out = root / library / SUBDIR
        for size in SIZES:
            for cut in ("LCUT", "RCUT"):
                name, text = build(library, size, cut)
                (out / name).write_text(text, encoding="utf-8")
                print("wrote", out / name)


if __name__ == "__main__":
    import sys
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else COMPONENTS)
