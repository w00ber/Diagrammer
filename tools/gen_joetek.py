#!/usr/bin/env python3
"""Generate the JOETEK vacuum library (modes phase 4).

JOETEK is Joe's own vacuum symbol set, from the e-gun gas manifold he drew in
2005 (vertical_egun_diagram_abbreviated.ai), redrawn on the 20 pt grid:

* **pumps**: a circle with an inscribed trapezoid body and a crossbar; the
  glyph in the head says which pump. Turbo is two concentric rings, scroll
  is Joe's own spiral (copied curve for curve from the .ai), cryo is a
  six-arm snowflake (Joe picked variant B over his original hexagon), ion
  is a new glyph in the same style.
* **valves**: a bowtie along the flow. Actuated valves add a stem and a
  small square actuator; a gate valve adds a thick bar across the throat.
* **vessels**: domed top and bottom (chambers, gas volume); the load lock
  has a flat top.
* **gas**: gas cylinders (dome top, lettered) and the mass-flow controller.
* **gauges**: a square with a letter.

Twins: one geometry, two weight sets. The pipe weight is the leads' (and so
the attached wire's), the outline is lighter, as in Joe's drawing:

    JOETEK_3pt  (Vacuum · Slides)  pipe 3, outline 2,   gate bar 5   Joe's original
    JOETEK_2pt  (Vacuum · Paper)   pipe 2, outline 1.5, gate bar 3.5

Vessels have no leads: their ports sit on the outline, on the viewBox edge,
so a wire runs straight into the wall the way Joe draws it. Their wire
width comes from the vacuum wire styles (src/diagrammer/modes/vacuum.yaml).

Port kinds (data-kind) say what attaches: ``vac`` on pumping ports, ``gas``
on gas fittings. Valves and the gas volume carry none, so they join either.

Run from the repo root, then add the label slots:

    python3 tools/gen_joetek.py
    python tools/gen_labels.py
"""
from __future__ import annotations

import logging
import math
import sys
from pathlib import Path

from matplotlib.font_manager import FontProperties
from matplotlib.textpath import TextPath

COMPONENTS = Path(__file__).resolve().parent.parent / "src/diagrammer/components"

# --- weight sets: library -> (pipe = lead, outline, gate bar) ----------------
WEIGHTS = {
    "JOETEK_2pt": (2.0, 1.5, 3.5),
    "JOETEK_3pt": (3.0, 2.0, 5.0),
}
GLYPH_FRAC = 0.75          # actuator stem, square and fine glyph strokes vs outline

# --- pump (from the .ai: r = 22.2 pt, sides from 29 deg above to 63 below) ---
PUMP_R = 22.2
PUMP_W, PUMP_CX, PUMP_CY = 60, 30, 40
PUMP_A_TOP, PUMP_A_BOT = 29, 63
PUMP_BAR = 0.47            # crossbar height below centre, in r
GLYPH_Y = -0.22            # glyph centre above the pump centre, in r

# Joe's scroll spiral from the .ai, in units of r about the pump centre:
# a moveto then cubic segments, three points each.
SPIRAL = [(0.5684, -0.3427), (0.5684, -0.0322), (0.3166, 0.2196), (0.0062, 0.2196),
          (-0.2734, 0.2196), (-0.4998, -0.007), (-0.4998, -0.2866), (-0.4998, -0.538),
          (-0.2959, -0.7419), (-0.0445, -0.7419), (0.182, -0.7419), (0.3653, -0.5584),
          (0.3653, -0.3321), (0.3653, -0.1283), (0.2002, 0.0369), (-0.0033, 0.0369),
          (-0.1867, 0.0369), (-0.3354, -0.1118), (-0.3354, -0.2952), (-0.3354, -0.4601),
          (-0.2017, -0.5941), (-0.0366, -0.5941), (0.1118, -0.5941), (0.2322, -0.4736),
          (0.2322, -0.3251)]

# --- valve: bowtie half-length along the flow, half-height across ------------
VALVE_L, VALVE_H = 15, 9
STEM = 10                  # stem length beyond the bowtie
ACT = 6                    # actuator square side

# --- vessels: (width, height, dome rise, flat top) ---------------------------
VESSELS = {
    "chamber": (120, 120, 12, False),
    "chamber_large": (160, 160, 15, False),
    "load_lock": (80, 80, 8, True),
    "gas_volume": (80, 80, 9, False),
}
VESSEL_STEP = 40           # stretch in whole steps: keeps centre ports on grid

# --- gas cylinder and MFC -----------------------------------------------------
CYL_W, CYL_STUB, CYL_H = 36, 10, 68
CYLINDERS = ["N2", "O2", "Ar", "He", "H2", None]   # None: blank, with a label slot
MFC_LEN, MFC_WID = 46, 26

# --- gauges: square side; letter per file ------------------------------------
GAUGE = 30
GAUGES = {"C": "capacitance manometer", "P": "Pirani gauge",
          "I": "ion gauge", None: "gauge"}

# Joe's drawing used Myriad. Liberation Sans has Arial's metrics and is what
# the shipped files were generated with; Arial or Helvetica stand in on a Mac
# (a regenerated glyph may then move by a hair).
FONT = FontProperties(family=["Liberation Sans", "Arial", "Helvetica"])
logging.getLogger("matplotlib.font_manager").setLevel(logging.ERROR)
TEXT_SIZE = {"cyl": 12, "mfc": 11, "gauge": 15}


def f(v: float) -> str:
    s = f"{v:.2f}".rstrip("0").rstrip(".")
    return "0" if s == "-0" else s


def text_path(s: str, x: float, y: float, size: float, anchor: bool = False) -> str:
    """*s* as a filled outline path, centred on (x, y) (the glyphs' box).
    *anchor*: pin it there for the ``upright`` layer (``data-anchor``)."""
    tp = TextPath((0, 0), s, size=size, prop=FONT)
    bb = tp.get_extents()
    tx, ty = -(bb.x0 + bb.x1) / 2, -(bb.y0 + bb.y1) / 2
    d, verts, codes, i = [], tp.vertices, tp.codes, 0
    while i < len(verts):
        c = codes[i]
        if c == 1:
            d.append(f"M{f(verts[i][0] + tx)},{f(verts[i][1] + ty)}"); i += 1
        elif c == 2:
            d.append(f"L{f(verts[i][0] + tx)},{f(verts[i][1] + ty)}"); i += 1
        elif c == 3:
            d.append("Q" + " ".join(f"{f(verts[i + k][0] + tx)},{f(verts[i + k][1] + ty)}"
                                    for k in range(2))); i += 2
        elif c == 4:
            d.append("C" + " ".join(f"{f(verts[i + k][0] + tx)},{f(verts[i + k][1] + ty)}"
                                    for k in range(3))); i += 3
        else:
            d.append("Z"); i += 1
    pin = f' data-anchor="{f(x)},{f(y)}"' if anchor else ""
    return (f'<path class="txt"{pin} transform="translate({f(x)},{f(y)}) scale(1,-1)" '
            f'd="{"".join(d)}"/>')


def style(pipe: float, ol: float, bar: float) -> str:
    g = ol * GLYPH_FRAC
    return f"""  <style>
    .pipe {{ fill: none; stroke: #000000; stroke-width: {f(pipe)}px; stroke-linecap: butt; stroke-linejoin: miter; }}
    .ol {{ fill: #ffffff; stroke: #000000; stroke-width: {f(ol)}px; stroke-linejoin: miter; stroke-miterlimit: 10; }}
    .ln {{ fill: none; stroke: #000000; stroke-width: {f(ol)}px; stroke-linecap: butt; stroke-linejoin: round; }}
    .fine {{ fill: none; stroke: #000000; stroke-width: {f(g)}px; stroke-linecap: butt; stroke-linejoin: round; }}
    .act {{ fill: #ffffff; stroke: #000000; stroke-width: {f(g)}px; stroke-linejoin: miter; }}
    .bar {{ fill: none; stroke: #000000; stroke-width: {f(bar)}px; stroke-linecap: butt; }}
    .txt {{ fill: #000000; stroke: none; }}
    .knock {{ fill: #ffffff; stroke: none; }}
  </style>"""


def svg(name: str, desc: str, w: float, h: float, css: str, ports: list,
        artwork: list, leads: list | None = None, upright: list | None = None,
        stretch: list | None = None) -> str:
    out = ['<?xml version="1.0" encoding="UTF-8"?>',
           "<!-- Generated by tools/gen_joetek.py; edit the generator, not this file. -->",
           f'<svg xmlns="http://www.w3.org/2000/svg" width="{f(w)}" height="{f(h)}" '
           f'viewBox="0 0 {f(w)} {f(h)}">',
           f"  <title>{name}</title>", f"  <desc>{desc}</desc>", css,
           '  <g id="artwork">'] + ["    " + a for a in artwork] + ["  </g>"]
    if leads:
        out += ['  <g id="leads">'] + ["    " + a for a in leads] + ["  </g>"]
    if upright:
        out += ['  <g id="upright">'] + ["    " + a for a in upright] + ["  </g>"]
    out.append('  <g id="ports">')
    for pname, x, y, kind, *center in ports:
        k = f' data-kind="{kind}"' if kind else ""
        k += ' data-stretch="center"' if center and center[0] else ""
        out.append(f'    <circle id="port:{pname}"{k} fill="#cc6666" cx="{f(x)}" cy="{f(y)}" r="3"/>')
    out.append("  </g>")
    if stretch:
        out += ['  <g id="stretch">'] + ["    " + a for a in stretch] + ["  </g>"]
    out += ["</svg>", ""]
    return "\n".join(out)


def line(x1, y1, x2, y2, cls):
    return f'<line class="{cls}" x1="{f(x1)}" y1="{f(y1)}" x2="{f(x2)}" y2="{f(y2)}"/>'


# ---------------------------------------------------------------- pumps
def pump_glyph(kind: str, cx: float, cy: float, r: float) -> list[str]:
    gy = cy + GLYPH_Y * r
    if kind == "turbo":
        return [f'<circle class="ln" cx="{f(cx)}" cy="{f(gy)}" r="{f(0.50 * r)}"/>',
                f'<circle class="ln" cx="{f(cx)}" cy="{f(gy)}" r="{f(0.30 * r)}"/>']
    if kind == "scroll":
        d = f"M{f(cx + SPIRAL[0][0] * r)},{f(cy + SPIRAL[0][1] * r)}"
        for i in range(1, len(SPIRAL), 3):
            d += " C" + " ".join(f"{f(cx + u * r)},{f(cy + v * r)}" for u, v in SPIRAL[i:i + 3])
        return [f'<path class="ln" d="{d}"/>']
    if kind == "cryo":       # six-arm snowflake (Joe's pick, variant B)
        gyc, R, out = gy - 0.02 * r, 0.5 * r, []
        for k in range(6):
            a = math.radians(90 + 60 * k)
            out.append(line(cx, gyc, cx + R * math.cos(a), gyc + R * math.sin(a), "fine"))
            px, py = cx + 0.62 * R * math.cos(a), gyc + 0.62 * R * math.sin(a)
            for sgn in (-1, 1):
                b = a + sgn * math.radians(45)
                out.append(line(px, py, px + 0.17 * r * math.cos(b),
                                py + 0.17 * r * math.sin(b), "fine"))
        return out
    if kind == "ion":        # three coils between two plates
        out = [f'<circle class="fine" cx="{f(cx + j * r)}" cy="{f(gy)}" r="{f(0.09 * r)}"/>'
               for j in (-0.2, 0, 0.2)]
        out += [line(cx - 0.36 * r, gy + s * 0.2 * r, cx + 0.36 * r, gy + s * 0.2 * r, "fine")
                for s in (-1, 1)]
        return out
    raise ValueError(kind)


PUMPS = {   # name: (glyph, ports below the inlet, description)
    "turbo_pump": ("turbo", ["foreline"], "Turbomolecular pump: inlet at top, foreline at bottom."),
    "scroll_pump": ("scroll", [], "Scroll (backing / roughing) pump."),
    "cryo_pump": ("cryo", ["rough"], "Cryopump: inlet at top, roughing port at bottom."),
    "ion_pump": ("ion", [], "Ion pump."),
}


def pump(name: str, css: str) -> str:
    glyph, lower, desc = PUMPS[name]
    cx, cy, r = PUMP_CX, PUMP_CY, PUMP_R
    a1, a2 = math.radians(PUMP_A_TOP), math.radians(PUMP_A_BOT)
    tl = (cx - r * math.cos(a1), cy - r * math.sin(a1))
    tr = (cx + r * math.cos(a1), cy - r * math.sin(a1))
    bl = (cx - r * math.cos(a2), cy + r * math.sin(a2))
    br = (cx + r * math.cos(a2), cy + r * math.sin(a2))
    yc = cy + PUMP_BAR * r

    def xat(p, q, y):
        return p[0] + (y - p[1]) / (q[1] - p[1]) * (q[0] - p[0])

    art = [f'<circle class="ol" cx="{f(cx)}" cy="{f(cy)}" r="{f(r)}"/>',
           line(*tl, *bl, "ln"), line(*tr, *br, "ln"),
           line(xat(tl, bl, yc), yc, xat(tr, br, yc), yc, "ln")]
    art += pump_glyph(glyph, cx, cy, r)
    h = 80 if lower else 64
    leads = [f'<path class="pipe" d="M{f(cx)},0 V{f(cy - r)}"/>']
    ports = [("inlet", cx, 0, "vac")]
    if lower:
        leads.append(f'<path class="pipe" d="M{f(cx)},{f(cy + r)} V{f(h)}"/>')
        ports.append((lower[0], cx, h, "vac"))
    return svg(name, desc, PUMP_W, h, css, ports, art, leads)


# ---------------------------------------------------------------- valves
VALVES = {
    "valve": ("plain", "Manual valve."),
    "valve_actuated": ("actuated", "Actuated valve: stem and actuator square on top."),
    "gate_valve": ("gate", "Gate valve: actuated, with a bar across the throat."),
}


def valve(name: str, css: str, bar_w: float) -> str:
    kind, desc = VALVES[name]
    W = 40
    H = 40 if kind == "plain" else 60
    cx, cy = 20, H / 2 if kind == "plain" else 30
    L, Hh = VALVE_L, VALVE_H
    art = [f'<polygon class="ol" points="{f(cx - L)},{f(cy - Hh)} {f(cx)},{f(cy)} {f(cx - L)},{f(cy + Hh)}"/>',
           f'<polygon class="ol" points="{f(cx + L)},{f(cy - Hh)} {f(cx)},{f(cy)} {f(cx + L)},{f(cy + Hh)}"/>']
    top = cy - Hh - STEM
    if kind == "gate":
        art.append(line(cx, cy + Hh + 1, cx, top, "bar"))
    if kind in ("actuated", "gate"):
        art.append(line(cx, cy, cx, top, "fine"))
        art.append(f'<rect class="act" x="{f(cx - ACT / 2)}" y="{f(top - ACT)}" '
                   f'width="{ACT}" height="{ACT}"/>')
    leads = [f'<path class="pipe" d="M0,{f(cy)} H{f(cx - L)}"/>',
             f'<path class="pipe" d="M{f(cx + L)},{f(cy)} H{W}"/>']
    ports = [("left", 0, cy, None), ("right", W, cy, None)]
    return svg(name, desc, W, H, css, ports, art, leads)


# ---------------------------------------------------------------- vessels
def vessel(name: str, css: str, ol: float) -> str:
    """A vessel with no leads: ports on the wall, on the viewBox edge.

    Stretchable both ways in whole steps of VESSEL_STEP. The break lines
    run through the middle; each dome is drawn as two halves meeting at the
    apex, so a stretch opens a flat run there and the domes keep their
    shape. The apex ports and the mid-wall ports ride the middle
    (``data-stretch="center"``), which a step of twice the grid keeps on
    the grid.
    """
    W, H, rise, flat = VESSELS[name]
    o = ol / 2
    x0, x1, y0, y1 = o, W - o, o, H - o
    bx, by = W / 2, H / 2
    top_c = y0 if flat else y0 + rise
    bot_c = y1 - rise
    # Each dome is one quadratic from corner to corner through the apex,
    # split at the apex (de Casteljau at t = 1/2). The right half starts a
    # hair past the break so it rides the stretch; the left half stays.
    lc, rc = (x0 + bx) / 2, (bx + x1) / 2
    eps = 0.01
    d = f"M{f(x0)},{f(bot_c)} V{f(top_c)}"
    if flat:
        d += f" H{f(x1)}"
    else:
        d += (f" Q{f(lc)},{f(y0)} {f(bx)},{f(y0)} H{f(bx + eps)}"
              f" Q{f(rc)},{f(y0)} {f(x1)},{f(top_c)}")
    d += (f" V{f(bot_c)} Q{f(rc)},{f(y1)} {f(bx + eps)},{f(y1)} H{f(bx)}"
          f" Q{f(lc)},{f(y1)} {f(x0)},{f(bot_c)} Z")
    kind = None if name == "gas_volume" else "vac"
    ports = []
    if flat:
        ports += [(f"top{i + 1}", x, 0, kind, x == bx) for i, x in enumerate(range(20, W, 20))]
    else:
        ports.append(("top", bx, 0, kind, True))
    ports.append(("bottom", bx, H, kind, True))
    side = [y for y in range(20, H, 20) if top_c + 4 <= y <= bot_c - 4]
    many = len(side) > 1
    for edge, x in (("left", 0), ("right", W)):
        ports += [(f"{edge}{i + 1}" if many else edge, x, y, kind, y == by)
                  for i, y in enumerate(side)]
    desc = {"chamber": "Vacuum chamber, domed top and bottom. Stretches both ways.",
            "chamber_large": "Large vacuum chamber, domed top and bottom. Stretches both ways.",
            "load_lock": "Load lock: flat top, domed bottom. Stretches both ways.",
            "gas_volume": "Gas volume (reservoir), domed top and bottom. Stretches both ways. "
                          "Ports carry no kind: it sits on gas and pumping lines alike."}[name]
    stretch = [f'<line id="stretch:v" data-step="{VESSEL_STEP}" x1="{f(bx)}" y1="0" '
               f'x2="{f(bx)}" y2="{f(H)}"/>',
               f'<line id="stretch:h" data-step="{VESSEL_STEP}" x1="0" y1="{f(by)}" '
               f'x2="{f(W)}" y2="{f(by)}"/>']
    return svg(name, desc, W, H, css, ports, [f'<path class="ol" d="{d}"/>'],
               stretch=stretch)


# ---------------------------------------------------------------- gas
def cylinder(gas: str | None, css: str, ol: float) -> str:
    W = 40
    o = ol / 2
    x0, x1 = (W - CYL_W) / 2, (W + CYL_W) / 2
    R = CYL_W / 2
    top = CYL_STUB
    yb = CYL_H - o
    d = (f"M{f(x0)},{f(yb)} V{f(top + R)} A{f(R)},{f(R)} 0 0 1 {f(x1)},{f(top + R)} "
         f"V{f(yb)} Z")
    art = [f'<path class="ol" d="{d}"/>']
    up = []
    if gas:
        cy = (top + R + yb) / 2 + 3
        up.append(text_path(gas, W / 2, cy, TEXT_SIZE["cyl"], anchor=True))
    leads = [f'<path class="pipe" d="M{f(W / 2)},0 V{f(top)}"/>']
    name = f"cylinder_{gas}" if gas else "cylinder"
    desc = f"{gas} gas cylinder." if gas else "Gas cylinder; turn on its label for the gas."
    return svg(name, desc, W, CYL_H, css, [("outlet", W / 2, 0, "gas")], art, leads, up)


def mfc(css: str) -> str:
    W, H = 80, 40
    x0, x1 = (W - MFC_LEN) / 2, (W + MFC_LEN) / 2
    y0 = (H - MFC_WID) / 2
    art = [f'<rect class="ol" x="{f(x0)}" y="{f(y0)}" width="{MFC_LEN}" height="{MFC_WID}"/>',
           text_path("MFC", W / 2, H / 2, TEXT_SIZE["mfc"])]
    leads = [f'<path class="pipe" d="M0,{f(H / 2)} H{f(x0)}"/>',
             f'<path class="pipe" d="M{f(x1)},{f(H / 2)} H{W}"/>']
    ports = [("in", 0, H / 2, "gas"), ("out", W, H / 2, "gas")]
    return svg("MFC", "Mass-flow controller. The lettering turns with the part, "
               "so a vertical MFC reads along its length.", W, H, css, ports, art, leads)


# ---------------------------------------------------------------- gauges
def gauge(letter: str | None, css: str) -> str:
    W, H = 40, 50
    s = GAUGE
    x0, y0 = (W - s) / 2, 5
    art = [f'<rect class="ol" x="{f(x0)}" y="{f(y0)}" width="{s}" height="{s}"/>']
    up = []
    if letter:
        cx, cy = W / 2, y0 + s / 2
        up.append(text_path(letter, cx, cy, TEXT_SIZE["gauge"], anchor=True))
    leads = [f'<path class="pipe" d="M{f(W / 2)},{f(y0 + s)} V{H}"/>']
    name = f"gauge_{letter}" if letter else "gauge"
    desc = (f"Gauge, {GAUGES[letter]} ({letter})." if letter
            else "Gauge; turn on its label for the letter.")
    return svg(name, desc, W, H, css, [("port", W / 2, H, "vac")], art, leads, up)


# ---------------------------------------------------------------- main
def build(library: str) -> dict[str, str]:
    pipe, ol, bar = WEIGHTS[library]
    css = style(pipe, ol, bar)
    files = {}
    for name in PUMPS:
        files[f"pumps/{name}.svg"] = pump(name, css)
    for name in VALVES:
        files[f"valves/{name}.svg"] = valve(name, css, bar)
    for name in VESSELS:
        files[f"vessels/{name}.svg"] = vessel(name, css, ol)
    for gas in CYLINDERS:
        files[f"gas/cylinder{'_' + gas if gas else ''}.svg"] = cylinder(gas, css, ol)
    files["gas/MFC.svg"] = mfc(css)
    for letter in GAUGES:
        files[f"gauges/gauge{'_' + letter if letter else ''}.svg"] = gauge(letter, css)
    return files


def main(root: Path = COMPONENTS) -> None:
    for library in WEIGHTS:
        for rel, text in build(library).items():
            path = root / library / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
        print("wrote", root / library)


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else COMPONENTS)
