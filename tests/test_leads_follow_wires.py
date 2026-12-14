"""Leads and wires never paint over a part's outline, and a lead takes the
colour of the wire on it.

Joe's report (vacuum diagram): a grey gas line ending on a valve, or a
recoloured lead, painted over the black outline it ended on. Leads now paint
beneath ``artwork`` (``leads_beneath_artwork``), a wire stacks beneath the
parts it ends on (``DiagramScene.tuck_wires_under_parts``, covered in
test_stacking_order.py), and a lead draws in its wire's colour. The width is
left alone on purpose: a width mismatch is how a part from the other library
shows itself.
"""

from __future__ import annotations

import xml.etree.ElementTree as ET

from PySide6.QtCore import QPointF
from PySide6.QtGui import QColor

from diagrammer.canvas.scene import DiagramScene
from diagrammer.commands.add_command import AddComponentCommand
from diagrammer.commands.connect_command import CreateConnectionCommand
from diagrammer.items.component_item import (
    ComponentItem,
    leads_beneath_artwork,
    prepare_svg_bytes_from_root,
)

VALVE = "JOETEK_3pt/valves/valve"
CHAMBER = "JOETEK_3pt/vessels/load_lock"


def _ids(root) -> list[str]:
    return [k.get("id") for k in root if k.get("id")]


def test_leads_move_ahead_of_artwork():
    root = ET.fromstring(
        '<svg xmlns="http://www.w3.org/2000/svg"><style/>'
        '<g id="artwork"/><g id="leads-left"/><g id="leads"/>'
        '<g id="upright"/><g id="ports"/></svg>')
    leads_beneath_artwork(root)
    assert _ids(root) == ["leads-left", "leads", "artwork", "upright", "ports"]


def test_a_lead_group_can_stay_over_the_artwork():
    root = ET.fromstring(
        '<svg xmlns="http://www.w3.org/2000/svg">'
        '<g id="artwork"/><g id="leads-left"/>'
        '<g id="leads-right" data-stack="over"/></svg>')
    leads_beneath_artwork(root)
    assert _ids(root) == ["leads-left", "artwork", "leads-right"]


def test_rendered_bytes_paint_leads_first(library):
    cdef = library.get(VALVE)
    root = ET.parse(cdef.svg_path).getroot()
    out = ET.fromstring(prepare_svg_bytes_from_root(root))
    ids = _ids(out)
    assert ids.index("leads") < ids.index("artwork")


def _setup(library):
    scene = DiagramScene(library=library)
    parts = []
    for key, x in ((VALVE, 0), (CHAMBER, 200)):
        cmd = AddComponentCommand(scene, library.get(key), QPointF(x, 0))
        scene.undo_stack.push(cmd)
        parts.append(cmd.item)
    valve, chamber = parts
    cmd = CreateConnectionCommand(scene, valve.port_by_name("right"),
                                  chamber.port_by_name("left1"))
    scene.undo_stack.push(cmd)
    scene.update_connections()
    return scene, valve, chamber, cmd.connection


def _right_lead_paths(valve):
    return tuple(valve.port_by_name("right").port_def.lead_paths)


def test_lead_takes_the_wire_colour(library):
    scene, valve, _, wire = _setup(library)
    paths = _right_lead_paths(valve)
    assert paths
    wire.line_color = QColor("#3070d0")
    ovr = valve._render_overrides()
    assert all(ovr.get(p).stroke_color == "#3070d0" for p in paths)
    # The other lead has no wire: untouched.
    left = valve.port_by_name("left").port_def.lead_paths
    assert all(ovr.get(p) is None for p in left)
    # Derived, never saved with the part.
    assert valve.style_overrides.is_empty()


def test_lead_width_is_not_touched(library):
    _, valve, _, wire = _setup(library)
    wire.line_color = QColor("#3070d0")
    wire.line_width = 7.0
    for p in _right_lead_paths(valve):
        assert valve._render_overrides().get(p).stroke_width is None


def test_lead_colour_follows_undo(library):
    scene, valve, _, wire = _setup(library)
    from diagrammer.commands.style_command import ChangeStyleCommand
    scene.undo_stack.push(ChangeStyleCommand(
        wire, "line_color", QColor(wire.line_color), QColor("#aaaaaa")))
    path = _right_lead_paths(valve)[0]
    assert valve._render_overrides().get(path).stroke_color == "#aaaaaa"
    scene.undo_stack.undo()
    assert valve._render_overrides().get(path).stroke_color == wire.line_color.name()


def test_lead_returns_to_library_colour_when_unwired(library):
    scene, valve, _, wire = _setup(library)
    wire.line_color = QColor("#3070d0")
    scene.undo_stack.undo()          # the connection
    scene.update_connections()
    assert valve._render_overrides().is_empty()


def test_a_colour_set_on_the_lead_wins(library):
    scene, valve, _, wire = _setup(library)
    from diagrammer.commands.lead_override import set_lead_override
    set_lead_override(scene.undo_stack, valve, "right", color="#00aa00")
    wire.line_color = QColor("#3070d0")
    for p in _right_lead_paths(valve):
        assert valve._render_overrides().get(p).stroke_color == "#00aa00"


def test_wiring_checks_do_not_report_a_lead_colour_that_follows(library):
    from diagrammer.wirecheck import check
    from diagrammer.wirecheck.scene import snapshot
    scene, valve, _, wire = _setup(library)
    wire.line_color = QColor("#3070d0")
    wire.style_deliberate = False
    findings = check(snapshot(scene))
    assert not [f for f in findings if "color" in f.check_id]


def test_wiring_checks_still_report_width(library):
    from diagrammer.wirecheck import check
    from diagrammer.wirecheck.scene import snapshot
    scene, valve, _, wire = _setup(library)
    wire.line_width = 9.0
    wire.style_deliberate = False
    findings = check(snapshot(scene))
    assert [f for f in findings if f.check_id == "wire-width"]


def test_lead_colour_reaches_the_canvas(library):
    """End to end: the valve's right lead pixels come out in the wire's
    colour, and its outline stays black where the lead meets it."""
    from PySide6.QtCore import QRectF
    from PySide6.QtGui import QImage, QPainter
    scene, valve, _, wire = _setup(library)
    wire.line_color = QColor("#ff0000")
    renderer = valve._get_lead_renderer()
    w, h = int(valve._width) * 8, int(valve._height) * 8
    img = QImage(w, h, QImage.Format.Format_ARGB32)
    img.fill(QColor("white"))
    p = QPainter(img)
    renderer.render(p, QRectF(0, 0, w, h))
    p.end()
    # valve.svg: right lead M35,20 H40; outline edge at x=35.
    y = 20 * 8
    lead = img.pixelColor(int(38 * 8), y)
    assert lead.red() > 200 and lead.green() < 60
    edge = img.pixelColor(int(35 * 8) - 2, y)
    assert edge.red() < 60  # black outline, not red


def test_double_circulator_leads_are_leads(library):
    """CIRC2_2X drew its four leads inside ``artwork``, so they stayed black
    under a coloured wire while CIRC1 beside it followed. Every port now has
    a lead, in both twins."""
    for lib in ("PAPER_2pt", "SLIDES_3pt"):
        cdef = library.get(f"{lib}/circuits/µwave/PASSIVE/CIRC2_2X")
        assert cdef is not None
        for port in cdef.ports:
            assert port.lead_paths, (lib, port.name)
