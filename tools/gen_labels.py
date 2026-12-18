#!/usr/bin/env python3
"""Add optional label slots to the twin libraries (issue #56): Circuits'
PAPER_2pt / SLIDES_3pt, Vacuum's JOETEK_2pt / JOETEK_3pt, Plumbing's
PLUMBING_2pt / PLUMBING_3pt, HVAC's HVAC_2pt / HVAC_3pt and House
electrical's ELECTRICAL_2pt / ELECTRICAL_3pt.

Labels must exist in *both* libraries with the same slot names, or Convert
to Library drops them on the switch. So slots are generated per twin pair
from one table, never hand-authored, and ``svglint --twins`` flags a pair
whose slot names differ.

Placement is computed from each file's own drawing, so a SLIDES twin with a
wider viewBox or heavier strokes still gets clear labels:

* a label never goes on a side that has a port (its lead runs there);
* ``name`` takes the first free side of top, bottom, right, left, and
  ``value`` the opposite side when that is free, so they flank the body:
  above/below a horizontal part, right/left of a vertical one.

On a stretchable part the slots are ``data-stretch="center"``.

"The body" is the bounding box of ``artwork``, the lead layers and any
``upright`` lettering, padded by ``GAP``. Leads are included because some
parts draw body detail there (XFORMER1's coils); they only reach out along
sides that have ports, and labels never go on those.

The ``labels`` group is replaced wholesale, so the script is idempotent and a
change to the table or to ``GAP`` is one re-run. **Re-run it after any family
generator** (gen_splitters, gen_switches_v2, gen_mixers, gen_coax_cuts, …):
those rewrite whole files and drop the slots.

Run from the repo root:  python tools/gen_labels.py [--check]
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
COMPONENTS = ROOT / "src/diagrammer/components"
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

from diagrammer.modes import label_defaults  # noqa: E402

#: Label defaults per library, from the mode manifests
#: (``src/diagrammer/modes/*.yaml``, each presentation's ``labels:``). Edit
#: them there, then re-run this script.
_LABELS = label_defaults()

#: The libraries this script writes: every one whose presentation declares
#: ``labels`` (today PAPER_2pt and SLIDES_3pt, Circuits' twins).
LIBRARIES = tuple(_LABELS)

#: Clearance between the body and a label anchor, in points.
GAP = 4.0

#: Line spacing when two labels share the only free side.
LINE = 16.0

#: Default label size per library (font-size on each slot); manifest
#: ``labels.size``. The user can override it per label in the Properties panel.
LABEL_SIZE: dict[str, float] = {lib: s.size for lib, s in _LABELS.items()}

#: Default label font per library (font-family on each slot), or None to
#: follow the app's default annotation font (Settings); manifest
#: ``labels.font``. The user can override it per label in the Properties panel.
LABEL_FONT: dict[str, str | None] = {lib: s.font for lib, s in _LABELS.items()}
#: Math font set per library (data-math-font on each slot); manifest
#: ``labels.math_font``. None follows Settings > Math font.
LABEL_MATH_FONT: dict[str, str | None] = {
    lib: s.math_font for lib, s in _LABELS.items()}

#: (name, value) sizes on a "port" placement: the name fills the box, and
#: the value (its impedance, a signal name) is secondary; manifest
#: ``labels.port_sizes``. Joe's settings from port_prefs.dgm, 2026-12-10.
PORT_SIZES: dict[str, tuple[float, float]] = {
    lib: s.port_sizes for lib, s in _LABELS.items() if s.port_sizes}

#: Size of the "G" on an "amp" placement: the letter fills the triangle as
#: the baked-in G of the retired AMPG1a did. Same in both twins (same geometry).
AMP_SIZE = 32.0

#: (file-name pattern, name default, value default or None for no value slot
#: [, placement]). "inside" centres ``name`` in the body, for empty boxes.
#: "port" is the port pentagon (a box with its point at the bottom): ``name``
#: is centred on the pentagon's centroid, ``value`` sits outside beside it,
#: level with the name; sizes from ``PORT_SIZES``. "amp" is a right-pointing
#: amplifier triangle: ``name`` (its G) is centred on the triangle's centroid
#: at ``AMP_SIZE``, ``value`` keeps its normal place below.
#: First match wins. Patterns match the file stem, case-sensitively.
#: A part matching nothing gets no slots.
TABLE: list[tuple] = [
    # LCR
    (r"^RES", "R", "50 Ω"),
    (r"^CAP", "C", "1 pF"),
    (r"^IND", "L", "1 nH"),
    (r"^XFORMER", "T", "1:1"),
    # quantum
    (r"^(JJ|SNTJ)", "J", "$L_J$"),
    (r"^QPS", "QPS", "$E_S$"),
    (r"^SNAIL", "SNAIL", "$\\Phi$"),
    (r"^(dc|rf)SQUID", "SQUID", "$\\Phi$"),
    # sources
    (r"^VAC", "V", "$V_{ac}$"),
    (r"^VDC", "V", "$V_{dc}$"),
    (r"^current", "I", "$I_b$"),
    # terminals (cross_over is a wire crossing, not a part)
    (r"^port_blank", "IN", "50 Ω", "port"),
    (r"^terminal_", "IN", None),
    # µwave
    (r"^AMPG_(HEMT|TWPA)", "", "G = 20 dB"),  # lettering is baked in
    (r"^AMPG1$", "G", "20 dB", "amp"),       # the G is a label, not lettering
    (r"^JPA", "", None),                    # lettering is baked in
    (r"^90degHYBRID", "90° hybrid", None),
    (r"^ATTENUATOR", "ATT", "−20 dB"),
    (r"^BIAS_TEE", "bias tee", None),
    (r"^CIRC", "CIRC", None),
    (r"^DIR_COUPLER", "DC", "−20 dB"),
    (r"^(DUT|QPU)_BOX", "", None),
    (r"^ISOLATOR", "ISO", None),
    (r"^MIXER", "MIX", None),
    (r"^(COAX|CPL_COAX)", "", "$Z_\\mathrm{tx}= 50$ Ω"),
    (r"^(CPL_|TWP)", "", "1 m"),
    (r"^FILTER_BP", "BP", "4–8 GHz"),
    (r"^FILTER_HP", "HP", "4 GHz"),
    (r"^FILTER_LP", "LP", "12 GHz"),
    (r"^FILTER_IR", "IR", None),
    (r"^FILTER_POWDER", "Cu powder", None),
    (r"^FILTER_BLANK", "F", None, "inside"),
    (r"^SPLITTER", "", None),
    (r"^SP[\dD]T", "SW", None),
    (r"^blank_box", "DUT", None, "inside"),
    # vacuum (JOETEK, tools/gen_joetek.py)
    (r"^turbo_pump", "TP", None),
    (r"^scroll_pump", "SP", None),
    (r"^cryo_pump", "CP", None),
    (r"^ion_pump", "IP", None),
    (r"^gate_valve", "GV", None),
    (r"^valve", "V", None),
    (r"^chamber", "main chamber", None, "inside"),
    (r"^load_lock", "load lock", None, "inside"),
    (r"^gas_volume", "", None, "inside"),
    (r"^cylinder$", "gas", None, "inside"),
    (r"^cylinder_", "", None),             # lettering is baked in
    (r"^MFC", "", "10 sccm"),               # lettering is baked in
    (r"^gauge$", "G", None, "inside"),
    (r"^gauge_", "", None),                 # lettering is baked in
    # plumbing (PLUMBING, tools/gen_plumbing.py); gate_valve takes GV above
    (r"^(globe|ball)_valve", "V", None),
    (r"^check_valve", "CV", None),
    (r"^pressure_reducing_valve", "PRV", None),
    (r"^mixing_valve", "TMV", None),
    (r"^hose_bib", "HB", None),
    (r"^vent_terminal", "VTR", None),
    (r"^lavatory", "LAV", None),
    (r"^kitchen_sink", "SINK", None),
    (r"^toilet", "WC", None),
    (r"^bathtub", "TUB", None),
    (r"^shower", "SH", None),
    (r"^floor_drain", "FD", None),
    (r"^expansion_tank", "ET", None),
    (r"^(circulator|sump)_pump", "P", None),
    (r"^(backflow_preventer|cleanout|dishwasher|washing_machine)", "", None),
    (r"^(tankless_)?water_heater", "", "50 gal"),   # lettering is baked in
    (r"^(water|gas)_meter|^water_(softener|filter)", "", None),
    (r"^(union|cap)$", "", None),
    (r"^gas_cock", "", None),
    (r"^gas_regulator", "REG", None),
    (r"^sediment_trap", "", None),
    (r"^range$", "RANGE", None),
    (r"^fireplace", "FP", None),
    (r"^boiler", "", "80 kBTU/h"),         # lettering is baked in
    (r"^solar_collector", "SC", None),
    (r"^solar_tank", "ST", "80 gal"),
    (r"^heat_exchanger", "HX", None),
    (r"^relief_valve", "RV", None),
]

#: Rows for one library family only, tried before ``TABLE``: the family's
#: parts share stems with other modes' (``water_heater``, ``dishwasher`` are
#: in PLUMBING too) but want other defaults. Keyed by library name prefix.
LIBRARY_TABLE: dict[str, list[tuple]] = {
    # house electrical (ELECTRICAL, tools/gen_electrical.py): a breaker is
    # named by its circuit number and rated in amps; everything else gets
    # an empty slot for the room or circuit it belongs to.
    "ELECTRICAL_": [
        (r"^main_breaker", "MAIN", "200 A"),
        (r"^breaker_2p", "1", "30 A"),
        (r"^breaker_", "1", "20 A"),
        (r"^subpanel", "", "100 A"),
        (r"^transformer", "", "16 V"),
        (r"^generator", "", "7.5 kW"),
        (r".", "", None),
    ],
    # HVAC (tools/gen_hvac.py): equipment rated in its own units, duct
    # terminals and fittings sized (the duct's size goes in a label, not in
    # its line weight), the rest named by the usual abbreviation.
    "HVAC_": [
        (r"^air_handler", "AH", "3 ton"),
        (r"^heat_pump", "", "3 ton"),          # lettering is baked in
        (r"^furnace", "F", "60 kBTU/h"),
        (r"^mini_split", "MS", "12 kBTU/h"),
        (r"^erv", "ERV", None),
        (r"^heat_strips", "EH", "10 kW"),
        (r"^supply_diffuser", "", '6"'),
        (r"^return_grille", "", "20×20"),
        (r"^floor_register", "", "4×10"),
        (r"^exhaust_fan", "EF", None),
        (r"^range_hood", "HOOD", None),
        (r"^filter$", "", "MERV 11"),
        (r"^damper", "VD", None),
        (r"^motorized_damper", "ZD", None),
        (r"^transition", "", '8"→6"'),
        (r"^service_valve", "SV", None),
        (r"^filter_drier", "FD", None),
        (r"^expansion_valve", "TXV", None),
        (r"^condensate_pump", "CP", None),
        (r"^thermostat", "", None),            # lettering is baked in
        (r".", "", None),
    ],
}

_GROUP_RE = re.compile(r'\n?[ \t]*<g\s+id="labels"[^>]*>.*?</g>[ \t]*', re.DOTALL)


def _defaults(stem: str, library: str | None = None
              ) -> tuple[str, str | None, str | None] | None:
    rows = [row for prefix, extra in LIBRARY_TABLE.items()
            if library and library.startswith(prefix) for row in extra]
    for pattern, name, value, *placement in rows + TABLE:
        if re.search(pattern, stem):
            if stem.endswith("_LBL"):     # lettering is baked into the part
                name = ""
            return name, value, (placement[0] if placement else None)
    return None


def _body_and_ports(path: Path):
    """(body rect, ports, viewBox size) from the app's own renderer/parser."""
    from PySide6.QtCore import QRectF
    from PySide6.QtSvg import QSvgRenderer

    from diagrammer.models.component_def import ComponentDef

    cdef = ComponentDef.from_svg(path)
    r = QSvgRenderer(str(path))
    body = QRectF()
    for layer in ("artwork", "leads", "leads-left", "leads-right",
                  "leads-top", "leads-bottom", "upright"):
        if r.elementExists(layer):
            b = r.boundsOnElement(layer)
            if r.transformForElement(layer) is not None:
                b = r.transformForElement(layer).mapRect(b)
            body = body.united(b) if not body.isNull() else b
    if body.isNull():
        body = QRectF(0, 0, cdef.width, cdef.height)
    stretches = cdef.stretch_h or cdef.stretch_v
    return body, cdef.ports, (cdef.width, cdef.height), stretches


#: Preference order for the side a label goes on.
SIDE_ORDER = ("top", "bottom", "right", "left")

_OPPOSITE = {"top": "bottom", "bottom": "top", "left": "right", "right": "left"}


def _pair(free: list[str]) -> list[str]:
    """Sides for name and value: the first free side, then its opposite if
    that is free too (so the two flank the body), else the next free one."""
    first = free[0]
    rest = [s for s in free if s != first]
    second = _OPPOSITE[first] if _OPPOSITE[first] in rest else (rest[0] if rest else first)
    return [first, second]


def _anchor(side: str, body, ports) -> tuple[float, float, str]:
    """Anchor and growth direction for a label on *side* of *body*. Beside a
    part, the label sits level with its ports' midpoint (the body's middle
    when there are none)."""
    if side in ("left", "right"):
        y = body.center().y()
        if ports and all(abs(p.x - ports[0].x) < 2 for p in ports):
            y = sum(p.y for p in ports) / len(ports)
        x = body.right() + GAP if side == "right" else body.left() - GAP
        return x, y, side
    y = body.top() - GAP if side == "top" else body.bottom() + GAP
    return body.center().x(), y, "up" if side == "top" else "down"


def _fmt(v: float) -> str:
    return f"{v:.1f}".rstrip("0").rstrip(".")


def slots_for(path: Path) -> str | None:
    """The ``<g id="labels">`` block for *path*, or None for no slots."""
    from xml.sax.saxutils import escape

    d = _defaults(path.stem, next((p for p in path.parts if p in LIBRARIES), None))
    if d is None:
        return None
    name, value, placement = d
    body, ports, (w, h), stretches = _body_and_ports(path)
    # Sides with a port on them carry a lead; a label there would sit on it.
    taken = set()
    for p in ports:
        if p.y < 2:
            taken.add("top")
        if p.y > h - 2:
            taken.add("bottom")
        if p.x < 2:
            taken.add("left")
        if p.x > w - 2:
            taken.add("right")
    free = [side for side in SIDE_ORDER if side not in taken] or list(SIDE_ORDER)
    texts = [("name", name)] + ([("value", value)] if value is not None else [])
    slots = []
    sides = _pair(free)
    for i, ((slot, text), side) in enumerate(zip(texts, sides)):
        x, y, direction = _anchor(side, body, ports)
        if i and side == sides[0]:
            # Only one free side: stack the value a line further out.
            if side == "top":
                y -= LINE
            else:
                y += LINE         # below, or beside: the next line down
        slots.append((slot, x, y, direction, text))
    lib = next((lb for lb in LABEL_SIZE if lb in path.parts), None)
    sizes = {slot: LABEL_SIZE[lib] for slot, *_ in slots} if lib else {}
    if placement == "inside":
        c = body.center()
        slots = [("name", c.x(), c.y(), "center", name)]
    elif placement == "port":
        # A square box at the top of the body with a triangular point below
        # it: the name sits on the centroid of the whole pentagon, which
        # reads as centred better than the middle of the square does.
        from PySide6.QtSvg import QSvgRenderer
        art = QSvgRenderer(str(path)).boundsOnElement("artwork")  # no leads
        side_len = art.width()
        tip = art.height() - side_len
        square, tri = side_len * side_len, side_len * tip / 2
        cx = art.center().x()
        cy = art.top() + (square * side_len / 2 + tri * (side_len + tip / 3)) / (square + tri)
        side = next(s for s in ("right", "left") if s in free)
        vx = body.right() + GAP if side == "right" else body.left() - GAP
        slots = [("name", cx, cy, "center", name)]
        if lib:
            sizes["name"] = PORT_SIZES[lib][0]
        if value is not None:
            slots.append(("value", vx, cy, side, value))
            if lib:
                sizes["value"] = PORT_SIZES[lib][1]
    elif placement == "amp":
        # Centroid of a right-pointing triangle: a third of the way from its
        # vertical back edge to the tip, level with the tip.
        from PySide6.QtSvg import QSvgRenderer
        art = QSvgRenderer(str(path)).boundsOnElement("artwork")
        slots[0] = ("name", art.left() + art.width() / 3, art.center().y(),
                    "center", name)
        sizes["name"] = AMP_SIZE
    # A stretchable part's labels ride the middle of the stretched body.
    attrs = ' data-stretch="center"' if stretches else ""
    if lib and LABEL_FONT.get(lib):
        attrs += f' font-family="{escape(LABEL_FONT[lib], {chr(34): "&quot;"})}"'
    if lib and LABEL_MATH_FONT.get(lib):
        attrs += f' data-math-font="{LABEL_MATH_FONT[lib]}"'
    lines = ['  <g id="labels">']
    for slot, x, y, direction, text in slots:
        size = f' font-size="{_fmt(sizes[slot])}"' if slot in sizes else ""
        lines.append(f'    <text id="label:{slot}" x="{_fmt(x)}" y="{_fmt(y)}" '
                     f'data-dir="{direction}"{attrs}{size}>{escape(text)}</text>')
    lines.append("  </g>")
    return "\n".join(lines) + "\n"


def rewrite(text: str, block: str | None) -> str:
    """*text* with its labels group replaced by *block* (or removed)."""
    text = _GROUP_RE.sub("", text)
    if block is None:
        return text
    i = text.rindex("</svg>")
    return text[:i] + block + text[i:]


def main(argv: list[str]) -> int:
    from PySide6.QtWidgets import QApplication
    _app = QApplication.instance() or QApplication([])

    check = "--check" in argv
    stale: list[Path] = []
    for lib in LIBRARIES:
        for path in sorted((COMPONENTS / lib).rglob("*.svg")):
            old = path.read_text(encoding="utf-8")
            new = rewrite(old, slots_for(path))
            if new != old:
                stale.append(path)
                if not check:
                    path.write_text(new, encoding="utf-8")
    for p in stale:
        print(("stale  " if check else "wrote  ") + str(p.relative_to(ROOT)))
    print(f"{len(stale)} file(s) {'out of date' if check else 'updated'}")
    return 1 if (check and stale) else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
