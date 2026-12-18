#!/usr/bin/env python3
"""Draw BUDAK_2pt: circuit parts in the style of a 1970s circuit-theory
textbook (A. Budak, *Circuit Theory Fundamentals and Applications*).

Every number below comes from STYLE.md beside this file. To change the look,
change STYLE.md and the constant here, then run this again: never hand-edit
a generated SVG.

    python gen_budak.py            # writes BUDAK_2pt/ beside this file

Every size was measured off photographs of the book, not judged by eye:
the book's wire is 2 units, every other length is a multiple of it read off
the photo, and the result was checked by overlaying a render on the photo at
the same scale (see the tutorial). In short:

* wires and leads 2; circles, arcs and coils a little lighter (1.75); rays
  lighter still;
* looped coils that end on an arch, arches standing further off the wire
  than the loops dip below it; a dense, narrow zigzag;
* a capacitor of one flat and one curved plate, close together;
* sources and meters as plain circles, the + up and to the left of the
  upper lead, clear of the circle; large, slightly barbed filled arrowheads;
* round joins on bodies, square corners on wires; labels in Times-like
  italic at 21, with Computer Modern math (its italic v is round).

The transistors are new: the book has none. They use the same vocabulary
(circle envelope like the sources, filled barbed arrowheads, one weight).
"""
from __future__ import annotations

import math
from pathlib import Path
from xml.sax.saxutils import escape

from matplotlib.font_manager import FontProperties
from matplotlib.textpath import TextPath

HERE = Path(__file__).resolve().parent
LIBRARY = "BUDAK_2pt"

# --- STYLE.md: weights --------------------------------------------------------
import os
WIRE = 2.0          # lead = wire weight (pt)
BODY = float(os.environ.get("BUDAK_BODY", 1.75))   # symbol outlines
FINE = float(os.environ.get("BUDAK_FINE", 1.3))   # rays, filament, core, arrow shafts
# --- STYLE.md: sizes (pt) ----------------------------------------------------
SPAN = 80           # two-terminal parts: port to port
BODY_LEN = 40       # resistor / inductor / capacitor-plate stack, centred
ZIG_W = 9.5         # resistor zigzag, full width (book 6.5 px)
ZIG_N = 7           # full diagonals (plus a half at each end): 8 points
COIL_W = 10.5       # inductor, arch top to loop bottom (book 7 px)
COIL_OFF = 1.25     # arches stand this much further off the wire than loops
IND_LEN = 47        # inductor length along the wire (book 32-33 px)
COIL_N = 4          # turns on an inductor
COIL_LOOP = 2.7     # loop-back of each turn, d/r of the cycloid (>1 makes loops)
XF_W, XF_N, XF_LOOP = 10, 9, 3.0   # transformer coils: width, turns, loop
PLATE = 18          # capacitor plate length (book 12-12.5 px)
PLATE_SAG = 1.8     # curved plate: its ends this far beyond its middle
PLATE_GAP = 4       # capacitor plate centres apart (book 2.5-3 px)
SRC_R = 18          # source circle radius (book 25.5 px across)
METER_R = 15.5      # meter circle radius (0.86 of a source)
BOX = (12, 26)      # generic element box (w, h), vertical
LAMP_R = 18         # bulb = source circle (Fig. 1-22)
LAMP_RAYS_AT = (-72, -44.5, -17.5, 17.5, 44.5, 72)  # degrees from straight up
LAMP_RAY = (6.5, 21.5)  # rays run from R + this to R + that
HEAD = (13.0, 8.5)  # arrowhead length, full width (book 12.5 x 8.5 px)
JOIN = 3.0          # phantom distance that makes a coil's ends vertical
JFET_P_CLEAR = 4.5   # P-JFET: gap from the arrow's back to the channel bar
BARB = 0.15          # back of an arrowhead swept in by this share of its length
LOOP_ARC = (111, 360)  # it opens at lower left; the head at four o'clock
LOOP_HEAD = HEAD
ISRC_ARROW = (-8.5, 10.5)  # current source arrow: tip, tail (from centre)
TR_HEAD = (7.5, 5.0)  # inside a transistor envelope: the same shape, smaller
PLUS_ARM = 9.5      # the + by a source or meter: arm length (book 6-10 px)
PLUS_W = 1.75       # its stroke
PLUS_AT = (-9, -9)  # its centre from where the upper lead meets the circle
LOOP_R = 34        # mesh-current arrow radius (book 23.3 px)
# --- STYLE.md: lettering -----------------------------------------------------
SERIF = FontProperties(family="STIXGeneral")
SERIF_BOLD = FontProperties(family="STIXGeneral", weight="bold")
PLUS_GAP = 3.5      # the + stands this far clear of a source or meter circle
SIGN = 13            # the + by a source (pt)
METER_LETTER = 17   # V / A inside a meter (cap about 11 units in the book)
LABEL_FONT = "Times New Roman"
MATH_FONT = "cm"    # round italic v, as the book sets it (STIX's reads as nu)
LABEL_SIZE = 21     # book cap height 12.4 units


def f(x: float) -> str:
    s = f"{x:.2f}".rstrip("0").rstrip(".")
    return "0" if s in ("-0", "") else s


CSS = f"""  <style>
    .wire {{ fill: none; stroke: #000000; stroke-width: {f(WIRE)}px; stroke-linecap: butt; stroke-linejoin: miter; }}
    .ln {{ fill: none; stroke: #000000; stroke-width: {f(BODY)}px; stroke-linecap: butt; stroke-linejoin: round; }}
    .rnd {{ fill: none; stroke: #000000; stroke-width: {f(BODY)}px; stroke-linecap: butt; stroke-linejoin: round; }}
    .fine {{ fill: none; stroke: #000000; stroke-width: {f(FINE)}px; stroke-linecap: butt; stroke-linejoin: round; }}
    .bar {{ fill: none; stroke: #000000; stroke-width: {f(BODY)}px; stroke-linecap: round; }}
    .finebar {{ fill: none; stroke: #000000; stroke-width: {f(FINE)}px; stroke-linecap: round; }}
    .solid {{ fill: #000000; stroke: none; }}
    .open {{ fill: #ffffff; stroke: #000000; stroke-width: {f(BODY)}px; }}
    .lbl {{ font-family: '{LABEL_FONT}'; font-size: {LABEL_SIZE}px; }}
  </style>"""


# --- drawing helpers -----------------------------------------------------------

def path(d: str, cls: str = "ln") -> str:
    return f'<path class="{cls}" d="{d}"/>'


def line(x1, y1, x2, y2, cls="ln") -> str:
    return f'<line class="{cls}" x1="{f(x1)}" y1="{f(y1)}" x2="{f(x2)}" y2="{f(y2)}"/>'


def circle(cx, cy, r, cls="ln") -> str:
    return f'<circle class="{cls}" cx="{f(cx)}" cy="{f(cy)}" r="{f(r)}"/>'


def lead(x1, y1, x2, y2) -> str:
    """From the port (x1, y1) to the body."""
    if x1 == x2:
        return f'<path class="wire" d="M{f(x1)},{f(y1)} V{f(y2)}"/>'
    return f'<path class="wire" d="M{f(x1)},{f(y1)} H{f(x2)}"/>'


def head(tx, ty, dx, dy, size=None) -> str:
    """A filled, slightly barbed arrowhead (the back swept in) with its tip
    at (tx, ty), pointing along (dx, dy)."""
    n = math.hypot(dx, dy)
    ux, uy = dx / n, dy / n
    L, W = size or HEAD
    bx, by = tx - ux * L, ty - uy * L
    nx, ny = tx - ux * L * (1 - BARB), ty - uy * L * (1 - BARB)
    px, py = -uy * W / 2, ux * W / 2
    return (f'<path class="solid" d="M{f(tx)},{f(ty)} L{f(bx + px)},{f(by + py)} '
            f'L{f(nx)},{f(ny)} L{f(bx - px)},{f(by - py)} Z"/>')


def shaft_end(L=None) -> float:
    """How far back from an arrow's tip its shaft must reach: into the
    barbed head's notch, with a little overlap, so no white shows between."""
    return (L or HEAD[0]) * (1 - BARB) - 0.6


def glyph(text: str, cx: float, cy: float, size: float, prop=SERIF) -> str:
    """Outlined serif lettering centred on (cx, cy), for the upright layer."""
    tp = TextPath((0, 0), text, size=size, prop=prop)
    bb = tp.get_extents()
    ox, oy = cx - (bb.x0 + bb.x1) / 2, cy + (bb.y0 + bb.y1) / 2
    parts = []
    for verts, code in tp.iter_segments():
        pts = [(ox + verts[i], oy - verts[i + 1]) for i in range(0, len(verts), 2)]
        if code == 1:
            parts.append("M" + " ".join(f"{f(x)},{f(y)}" for x, y in pts))
        elif code == 2:
            parts.append("L" + " ".join(f"{f(x)},{f(y)}" for x, y in pts))
        elif code == 3:
            parts.append("Q" + " ".join(f"{f(x)},{f(y)}" for x, y in pts))
        elif code == 4:
            parts.append("C" + " ".join(f"{f(x)},{f(y)}" for x, y in pts))
        elif code == 79:
            parts.append("Z")
    return (f'<path class="solid" data-anchor="{f(cx)},{f(cy)}" '
            f'd="{" ".join(parts)}"/>')


def plus(cx, cy) -> str:
    """A plain + (a filled cross, so it stays upright and crisp)."""
    h, t = PLUS_ARM / 2, PLUS_W / 2
    pts = [(-t, -h), (t, -h), (t, -t), (h, -t), (h, t), (t, t), (t, h),
           (-t, h), (-t, t), (-h, t), (-h, -t), (-t, -t)]
    d = "M" + " L".join(f"{f(cx + x)},{f(cy + y)}" for x, y in pts) + " Z"
    return f'<path class="solid" data-anchor="{f(cx)},{f(cy)}" d="{d}"/>'


def plus_on(cx, cy, R) -> str:
    """The + of a source or meter: up and to the left of where the upper
    lead meets the circle, as the book sets it, clear of both."""
    return plus(cx + PLUS_AT[0], cy - R + PLUS_AT[1])


def label(slot, x, y, direction, text) -> str:
    return (f'<text id="label:{slot}" class="lbl" x="{f(x)}" y="{f(y)}" '
            f'data-dir="{direction}" font-family="{LABEL_FONT}" '
            f'font-size="{f(LABEL_SIZE)}" data-math-font="{MATH_FONT}">'
            f'{escape(text)}</text>')


def svg(name, desc, w, h, ports, artwork, leads=(), upright=(), labels=(),
        extra=()) -> str:
    out = ['<?xml version="1.0" encoding="UTF-8"?>',
           f"<!-- Generated by gen_budak.py; edit the generator, not this file. -->",
           f'<svg xmlns="http://www.w3.org/2000/svg" width="{f(w)}" height="{f(h)}" '
           f'viewBox="0 0 {f(w)} {f(h)}">',
           f"  <title>{name}</title>", f"  <desc>{escape(desc)}</desc>", CSS]
    out += ['  <g id="artwork">'] + ["    " + a for a in artwork] + ["  </g>"]
    if leads:
        out += ['  <g id="leads">'] + ["    " + a for a in leads] + ["  </g>"]
    if upright:
        out += ['  <g id="upright">'] + ["    " + a for a in upright] + ["  </g>"]
    if ports:
        out.append('  <g id="ports">')
        for pname, x, y in ports:
            out.append(f'    <circle id="port:{pname}" fill="#cc6666" '
                       f'cx="{f(x)}" cy="{f(y)}" r="3"/>')
        out.append("  </g>")
    if labels:
        out += ['  <g id="labels">'] + ["    " + a for a in labels] + ["  </g>"]
    out += ["  " + e for e in extra]
    out += ["</svg>", ""]
    return "\n".join(out)


# --- shapes ------------------------------------------------------------------

def zigzag(cx, y0, length, width, n) -> str:
    """Resistor: a half diagonal, n full ones, a half one; along +y."""
    step = length / (n + 1)
    a = width / 2
    # Start and end with a stub over the lead, so the turn onto the first
    # diagonal is a round join, not two butt ends meeting at an angle.
    pts = [(cx, y0 - BODY), (cx, y0), (cx + a, y0 + step / 2)]
    for i in range(1, n + 1):
        pts.append((cx + (a if i % 2 == 0 else -a), y0 + step / 2 + i * step))
    pts[-1] = (pts[-1][0], pts[-1][1])
    pts.append((cx, y0 + length))
    pts.append((cx, y0 + length + BODY))
    return "M" + " L".join(f"{f(x)},{f(y)}" for x, y in pts)


def _smooth(pts, start=None, end=None) -> str:
    """A smooth path through *pts* (Catmull-Rom as cubic Beziers). *start*
    and *end*, if given, are phantom points before and after, which set the
    tangent at each end (so a coil leaves its lead in line with it)."""
    ext = ([start] if start else [pts[0]]) + list(pts) + ([end] if end else [pts[-1]])
    d = [f"M{f(pts[0][0])},{f(pts[0][1])}"]
    for i in range(len(pts) - 1):
        p0, p1, p2, p3 = ext[i], ext[i + 1], ext[i + 2], ext[i + 3]
        c1 = (p1[0] + (p2[0] - p0[0]) / 6, p1[1] + (p2[1] - p0[1]) / 6)
        c2 = (p2[0] - (p3[0] - p1[0]) / 6, p2[1] - (p3[1] - p1[1]) / 6)
        d.append(f"C{f(c1[0])},{f(c1[1])} {f(c2[0])},{f(c2[1])} "
                 f"{f(p2[0])},{f(p2[1])}")
    return " ".join(d)


def coil_points(length, width, turns, loop=COIL_LOOP, side=1, off=0.0):
    """Looped turns (a prolate cycloid) from (0, 0) to (0, length) in a
    local frame: axial = r t - d sin t, lateral = -side * w/2 * cos t.
    *turns* arches bulge to +side, with a loop between each two (turns - 1
    loops) and none at the ends, as the book draws them: t runs from pi/2
    to 2 pi turns - pi/2, so both ends sit on the centre line, leaving an
    arch. *loop* is d / r; above 1 the curve crosses itself."""
    r = length / (2 * math.pi * turns - math.pi + 2 * loop)
    d = loop * r
    a = width / 2
    n = 32 * turns
    t0, t1 = math.pi / 2, 2 * math.pi * turns - math.pi / 2
    pts = []
    for i in range(n + 1):
        t = t0 + (t1 - t0) * i / n
        axial = r * (t - t0) - d * math.sin(t) + d
        # Arches stand further off the wire than the loops dip below it;
        # the shift fades in over the first and last half turn so both ends
        # stay on the centre line.
        ramp = min(1.0, (t - t0) / math.pi, (t1 - t) / math.pi)
        ramp = ramp * ramp * (3 - 2 * ramp)
        pts.append((-side * (a * math.cos(t) - off * ramp), axial))
    return pts


def coil(cx, y0, length, width, turns, loop=COIL_LOOP, side=1, off=0.0) -> str:
    """Looped coil along +y from (cx, y0). It leaves and meets its leads
    vertically, in line with them, so the butt ends join without a notch."""
    pts = [(cx + x, y0 + y)
           for x, y in coil_points(length, width, turns, loop, side, off)]
    return _smooth(pts, start=(cx, y0 - JOIN), end=(cx, y0 + length + JOIN))


# --- parts -------------------------------------------------------------------

def two_terminal(name, desc, art, *, body=BODY_LEN, W=40, H=SPAN,
                 upright=(), labels=None):
    cx, y0, y1 = W / 2, (H - body) / 2, (H + body) / 2
    leads = [lead(cx, 0, cx, y0), lead(cx, H, cx, y1)]
    ports = [("top", cx, 0), ("bottom", cx, H)]
    if labels is None:
        labels = []
    return svg(name, desc, W, H, ports, art, leads, upright, labels)


def side_labels(name, value, reach=8, W=40, H=SPAN):
    cx = W / 2
    return [label("name", cx + reach, H / 2, "right", name),
            label("value", cx - reach, H / 2, "left", value)]


def parts() -> dict[str, str]:
    W, H = 40, SPAN
    cx, cy = W / 2, H / 2
    y0 = (H - BODY_LEN) / 2
    out: dict[str, str] = {}

    out["passive/RES.svg"] = two_terminal(
        "RES", "Resistor, zigzag, textbook style (Budak): dense narrow teeth.",
        [path(zigzag(cx, y0, BODY_LEN, ZIG_W, ZIG_N))],
        labels=side_labels("$R$", "1 Ω", ZIG_W / 2 + 3))

    out["passive/IND.svg"] = two_terminal(
        "IND", "Inductor, looped coil turns, textbook style (Budak).",
        [path(coil(cx, (SPAN - IND_LEN) / 2, IND_LEN, COIL_W, COIL_N,
                   off=COIL_OFF), "rnd")], body=IND_LEN,
        labels=side_labels("$L$", "1 H", COIL_W / 2 + 3))

    g = PLATE_GAP / 2
    out["passive/CAP.svg"] = two_terminal(
        "CAP", "Capacitor, one flat and one curved plate, textbook style "
        "(Budak).",
        [line(cx - PLATE / 2, cy - g, cx + PLATE / 2, cy - g, "bar"),
         path(f"M{f(cx - PLATE / 2)},{f(cy + g + PLATE_SAG)} "
              f"Q{f(cx)},{f(cy + g - PLATE_SAG)} {f(cx + PLATE / 2)},"
              f"{f(cy + g + PLATE_SAG)}", "bar")],
        body=PLATE_GAP, labels=side_labels("$C$", "1 F", PLATE / 2 + 3))

    bw, bh = BOX
    out["passive/ELEMENT.svg"] = two_terminal(
        "ELEMENT", "Generic two-terminal element: a small box with its number "
        "inside (textbook network diagrams, Budak).",
        [f'<rect class="ln" x="{f(cx - bw / 2)}" y="{f(cy - bh / 2)}" '
         f'width="{f(bw)}" height="{f(bh)}"/>'],
        body=bh, labels=[label("name", cx, cy, "center", "1"),
                         label("value", cx - bw / 2 - 3, cy, "left", "$v_1$")])

    # Sources and meters: a plain circle, + outside by the upper lead.
    out["sources/VSRC.svg"] = two_terminal(
        "VSRC", "Independent voltage source: a plain circle, + outside by the "
        "upper lead (textbook style, Budak).",
        [circle(cx, cy, SRC_R)], body=2 * SRC_R, upright=[plus_on(cx, cy, SRC_R)],
        labels=side_labels("$v$", "", SRC_R + 3))
    out["sources/ISRC.svg"] = two_terminal(
        "ISRC", "Independent current source: a circle with an arrow inside, "
        "filled head (textbook style, Budak).",
        [circle(cx, cy, SRC_R),
         line(cx, cy + ISRC_ARROW[1], cx, cy + ISRC_ARROW[0] + shaft_end(), "ln"),
         head(cx, cy + ISRC_ARROW[0], 0, -1)],
        body=2 * SRC_R, labels=side_labels("$I$", "10 A", SRC_R + 3))
    for letter, nm, what in (("V", "VOLTMETER", "Voltmeter"),
                             ("A", "AMMETER", "Ammeter")):
        out[f"meters/{nm}.svg"] = two_terminal(
            nm, f"{what}: a small circle with {letter} inside, + by the upper "
            "lead (textbook style, Budak).",
            [circle(cx, cy, METER_R)], body=2 * METER_R,
            upright=[glyph(letter, cx, cy, METER_LETTER),
                     plus_on(cx, cy, METER_R)],
            labels=[label("name", cx + METER_R + 3, cy, "right", "")])

    # Lamp (Fig. 1-22): two legs straight up through the bulb, joined at
    # the top by a filament that twists into one small hanging loop; rays
    # fan over the top with a gap at twelve o'clock. Measured off the book,
    # in units of the bulb radius (18).
    lw, lh = 85, 80
    lcx, lcy = lw / 2, 40
    fx = 12.5                                   # legs at lcx -+ fx (ports on the grid)
    rays = []
    for deg in LAMP_RAYS_AT:
        ang = math.radians(-90 + deg)
        r1, r2 = LAMP_R + LAMP_RAY[0], LAMP_R + LAMP_RAY[1]
        rays.append(line(lcx + r1 * math.cos(ang), lcy + r1 * math.sin(ang),
                         lcx + r2 * math.cos(ang), lcy + r2 * math.sin(ang),
                         "fine"))
    hump = -6.8                                  # top of the filament's two humps
    leg_top = -1.5
    pts = [(-fx, leg_top), (-fx + 2.2, hump + 1.6), (-5.6, hump), (-2.2, -5.0),
           (0, -3.0), (2.6, 1.0), (2.4, 4.6), (0, 6.6), (-2.4, 4.6),
           (-2.6, 1.0), (0, -3.0), (2.2, -5.0), (5.6, hump),
           (fx - 2.2, hump + 1.6), (fx, leg_top)]
    pts = [(lcx + x, lcy + y) for x, y in pts]
    fil = _smooth(pts, start=(lcx - fx, lcy + 4), end=(lcx + fx, lcy + 4))
    filament = (f"M{f(lcx - fx)},{f(lh)} V{f(lcy + leg_top)} "
                + fil.split(" ", 1)[1] + f" V{f(lh)}")
    base = lcy + math.sqrt(LAMP_R ** 2 - fx ** 2)
    out["loads/LAMP.svg"] = svg(
        "LAMP", "Incandescent lamp: legs straight up through the bulb, joined "
        "by a filament with one hanging loop; rays over the top; both leads "
        "at the base (textbook style, Budak).", lw, lh,
        [("bottom1", lcx - fx, lh), ("bottom2", lcx + fx, lh)],
        [circle(lcx, lcy, LAMP_R), path(filament, "ln")] + rays,
        [lead(lcx - fx, lh, lcx - fx, base), lead(lcx + fx, lh, lcx + fx, base)],
        labels=[label("name", lcx + LAMP_R + 10, lcy, "right", "")])

    # Transformer: tightly wound coils, a core of two lines between.
    tw, th = 60, SPAN
    xl, xr = 15, 45
    tl = 52
    ty0 = (th - tl) / 2
    core = [line(28, ty0 - 2, 28, ty0 + tl + 2, "finebar"), line(32, ty0 - 2, 32, ty0 + tl + 2, "finebar")]
    for nm, with_core, what in (("XFMR", True, "iron-core"),
                                ("XFMR_AIR", False, "air-core")):
        art = [path(coil(xl, ty0, tl, XF_W, XF_N, XF_LOOP, side=-1), "rnd"),
               path(coil(xr, ty0, tl, XF_W, XF_N, XF_LOOP, side=1), "rnd")]
        if with_core:
            art += core
        out[f"passive/{nm}.svg"] = svg(
            nm, f"Transformer, {what}: two tightly wound looped coils"
            + (", core of two parallel lines" if with_core else "")
            + " (textbook style, Budak).", tw, th,
            [("top_left", xl, 0), ("bottom_left", xl, th),
             ("top_right", xr, 0), ("bottom_right", xr, th)],
            art,
            [lead(xl, 0, xl, ty0), lead(xl, th, xl, ty0 + tl),
             lead(xr, 0, xr, ty0), lead(xr, th, xr, ty0 + tl)],
            labels=[label("name", tw / 2, ty0 - 6, "up", "$n:1$")])

    # Terminal: the book's small open circle at a port of a network.
    out["terminals/TERMINAL.svg"] = svg(
        "TERMINAL", "Terminal: small open circle where a network's port is "
        "taken out (textbook style, Budak).", 20, 20, [("right", 20, 10)],
        [circle(10, 10, 3, "open")], [lead(20, 10, 13, 10)],
        labels=[label("name", 10, 4, "up", "1")])

    # Annotations: the mesh-current loop arrow and a current arrow.
    r = LOOP_R
    a0, a1 = math.radians(LOOP_ARC[0]), math.radians(LOOP_ARC[1])
    c = r + 4                                   # centre of a (2c x 2c) box
    sx, sy = c + r * math.cos(a0), c + r * math.sin(a0)
    # The arc runs to its rightmost point; the head carries on straight
    # down from there, so its tip stands a little outside the circle.
    ex, ey = c + r, c
    tx, ty = c + r, c + LOOP_HEAD[0]
    tang = (0.0, 1.0)
    ex, ey = ex, ey + LOOP_HEAD[0] - shaft_end(LOOP_HEAD[0])
    arc = (f"M{f(sx)},{f(sy)} A{f(r)},{f(r)} 0 1 1 {f(c + r)},{f(c)} V{f(ey)}")
    out["annotations/LOOP_CW.svg"] = svg(
        "LOOP_CW", "Mesh (loop) current arrow, clockwise: an open circular arc "
        "with a filled head (textbook style, Budak). Decorative.", 2 * c, 2 * c, [],
        [path(arc, "rnd"), head(tx, ty, *tang, size=LOOP_HEAD)],
        labels=[label("name", c, c, "center", "$i_1$")],
        extra=['<g id="decorative"/>',
               f'<g id="snap"><circle cx="{f(c)}" cy="{f(c)}" r="2"/></g>'])
    out["annotations/CURRENT_ARROW.svg"] = svg(
        "CURRENT_ARROW", "Current arrow: a short straight arrow with a filled "
        "head, set beside a wire (textbook style, Budak). Decorative.", 30, 10, [],
        [line(1, 5, 29 - shaft_end(), 5, "ln"), head(29, 5, 1, 0)],
        labels=[label("name", 15, 0, "up", "$i$")],
        extra=['<g id="decorative"/>', '<g id="snap"><circle cx="15" cy="5" r="2"/></g>'])

    out.update(transistors())
    return out


def transistors() -> dict[str, str]:
    """New parts, not in the book: the same vocabulary. Envelope circle as
    the sources; base or gate at the left, collector/drain up, emitter/
    source down, on the 5 pt grid."""
    W, H = 40, 80
    cx, cy, r = 22, 40, 16
    xo = 30                                   # outer leads
    yin = cy - math.sqrt(r * r - (xo - cx) ** 2)   # where they cross the circle
    out = {}
    bar_x = 14

    def bjt(name, npn):
        top_in, bot_in = (bar_x, cy - 5), (bar_x, cy + 5)
        c_end, e_end = (xo, cy - 13), (xo, cy + 13)
        art = [circle(cx, cy, r),
               f'<rect class="solid" x="{f(bar_x - 1.25)}" y="{f(cy - 10)}" '
               f'width="2.5" height="20"/>',
               path(f"M{f(top_in[0])},{f(top_in[1])} L{f(c_end[0])},{f(c_end[1])} "
                    f"V{f(c_end[1] - BODY)}"),
               path(f"M{f(bot_in[0])},{f(bot_in[1])} L{f(e_end[0])},{f(e_end[1])} "
                    f"V{f(e_end[1] + BODY)}")]
        ux, uy = e_end[0] - bot_in[0], e_end[1] - bot_in[1]
        n = math.hypot(ux, uy)
        if npn:   # arrow out of the transistor, at the emitter end
            tip = (bot_in[0] + ux * 0.85, bot_in[1] + uy * 0.85)
            art.append(head(*tip, ux, uy, size=TR_HEAD))
        else:     # into it, pointing at the base
            tip = (bot_in[0] + ux * 0.35, bot_in[1] + uy * 0.35)
            art.append(head(*tip, -ux, -uy, size=TR_HEAD))
        leads = [lead(0, cy, bar_x - 1.25, cy), lead(xo, 0, xo, c_end[1]),
                 lead(xo, H, xo, e_end[1])]
        kind = "NPN" if npn else "PNP"
        return svg(name, f"{kind} bipolar junction transistor (BJT) in a "
                   "circle envelope; base left, collector up, emitter down; "
                   "textbook style after Budak.", W, H,
                   [("base", 0, cy), ("collector", xo, 0), ("emitter", xo, H)],
                   art, leads, labels=[label("name", cx + r + 3, cy, "right", "$Q$")])

    out["transistors/NPN.svg"] = bjt("NPN", True)
    out["transistors/PNP.svg"] = bjt("PNP", False)

    def jfet(name, nch):
        ch = 19
        art = [circle(cx, cy, r), line(ch, cy - 11, ch, cy + 11, "bar"),
               f'<path class="ln" d="M{f(ch)},{f(cy - 8)} H{f(xo)} V{f(cy - 8 - BODY)}"/>',
               f'<path class="ln" d="M{f(ch)},{f(cy + 8)} H{f(xo)} V{f(cy + 8 + BODY)}"/>']
        if nch:
            art.append(head(ch - 0.5, cy, 1, 0, size=TR_HEAD))
        else:
            # Points away from the channel, its back well clear of the bar.
            art.append(head(ch - JFET_P_CLEAR - TR_HEAD[0], cy, -1, 0, size=TR_HEAD))
        leads = [lead(0, cy, ch if not nch else ch - 0.5 - shaft_end(TR_HEAD[0]), cy),
                 lead(xo, 0, xo, cy - 8), lead(xo, H, xo, cy + 8)]
        kind = "N-channel" if nch else "P-channel"
        return svg(name, f"{kind} junction FET (JFET) in a circle envelope; "
                   "gate left, drain up, source down; textbook style after "
                   "Budak.", W, H,
                   [("gate", 0, cy), ("drain", xo, 0), ("source", xo, H)],
                   art, leads, labels=[label("name", cx + r + 3, cy, "right", "$Q$")])

    out["transistors/NJFET.svg"] = jfet("NJFET", True)
    out["transistors/PJFET.svg"] = jfet("PJFET", False)

    def mosfet(name, nch):
        gx, ch = 13, 17
        art = [circle(cx, cy, r), line(gx, cy - 9, gx, cy + 9, "bar")]
        for ya, yb in ((cy - 11, cy - 5), (cy - 3, cy + 3), (cy + 5, cy + 11)):
            art.append(line(ch, ya, ch, yb, "bar"))
        art += [f'<path class="ln" d="M{f(ch)},{f(cy - 8)} H{f(xo)} V{f(cy - 8 - BODY)}"/>',
                f'<path class="ln" d="M{f(ch)},{f(cy + 8)} H{f(xo)} V{f(cy + 8 + BODY)}"/>',
                f'<path class="ln" d="M{f(ch)},{f(cy)} H{f(xo)} V{f(cy + 8)}"/>']
        if nch:
            art.append(head(ch + 0.5, cy, -1, 0, size=TR_HEAD))
        else:
            art.append(head(xo - 1, cy, 1, 0, size=TR_HEAD))
        leads = [lead(0, cy + 9, gx, cy + 9) if False else lead(0, cy, gx, cy),
                 lead(xo, 0, xo, cy - 8), lead(xo, H, xo, cy + 8)]
        kind = "N-channel" if nch else "P-channel"
        return svg(name, f"{kind} enhancement MOSFET in a circle envelope, body "
                   "tied to source; gate left, drain up, source down; textbook "
                   "style after Budak.", W, H,
                   [("gate", 0, cy), ("drain", xo, 0), ("source", xo, H)],
                   art, leads, labels=[label("name", cx + r + 3, cy, "right", "$Q$")])

    out["transistors/NMOS.svg"] = mosfet("NMOS", True)
    out["transistors/PMOS.svg"] = mosfet("PMOS", False)
    return out


def main() -> None:
    root = HERE / LIBRARY
    for rel, text in parts().items():
        out = root / rel
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text, encoding="utf-8")
    print(f"wrote {len(parts())} parts to {root}")


if __name__ == "__main__":
    main()
