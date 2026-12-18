"""Cable wires: a wire whose style draws it as a coax or a twisted pair.

The geometry itself is covered by ``test_cable_render.py``; these tests are
about the cable as a wire style (``items/cable_wire.py``): the shipped
styles, drawing, end swaps, breaks, copy and save/load.
"""

from __future__ import annotations

import json
import math

import pytest
from PySide6.QtCore import QPointF, QRectF
from PySide6.QtGui import QColor, QImage, QPainter

from diagrammer.canvas.scene import DiagramScene
from diagrammer.io.serializer import DiagramSerializer
from diagrammer.items import cable_render as cr
from diagrammer.items.cable_wire import (
    COAX,
    TWISTED_PAIR,
    CableLook,
    coax_spec,
    look_from_style,
    swap_cable_ends,
    trim_polyline,
    twisted_pair_spec,
)
from diagrammer.items.connection_item import ConnectionItem
from diagrammer.items.junction_item import JunctionItem

MED = CableLook(COAX, 27.2, 1.0)


def _junction(scene, x, y):
    j = JunctionItem()
    j.setPos(QPointF(x, y))
    scene.addItem(j)
    return j


def _cable(scene, look=MED, a=(0, 0), b=(200, 0), width=2.0):
    ja, jb = _junction(scene, *a), _junction(scene, *b)
    conn = ConnectionItem(ja.port, jb.port)
    conn.line_width = width
    scene.addItem(conn)
    scene.register_connection(conn)
    conn.cable = look
    return conn


@pytest.fixture
def scene():
    return DiagramScene()


def _render(scene) -> QImage:
    rect = scene.itemsBoundingRect().adjusted(-10, -10, 10, 10)
    img = QImage(int(rect.width()), int(rect.height()), QImage.Format.Format_ARGB32)
    img.fill(QColor("white"))
    p = QPainter(img)
    scene.render(p, QRectF(0, 0, rect.width(), rect.height()), rect)
    p.end()
    return img


class TestStyles:
    def _styles(self, presentation):
        from diagrammer.modes.profile import DocumentProfile
        from diagrammer.modes.wire_styles import styles_for
        return dict(styles_for(
            "circuits", DocumentProfile("circuits", presentation)))

    @pytest.mark.parametrize("presentation", ["paper", "slides", "lab"])
    def test_circuits_offers_cable_styles(self, presentation):
        styles = self._styles(presentation)
        for sid, kind in (("coax_thin", COAX), ("coax_med", COAX),
                          ("coax_fat", COAX), ("twisted_pair", TWISTED_PAIR)):
            look = look_from_style(styles[f"circuits/{sid}"])
            assert look is not None and look.kind == kind, sid

    def test_coax_sizes_match_the_coax1_drawings(self):
        styles = self._styles("paper")
        sizes = {sid: look_from_style(styles[f"circuits/{sid}"]).size
                 for sid in ("coax_thin", "coax_med", "coax_fat")}
        # Body heights of COAX1_THIN / MED / FAT: 27.5-12.5, 33.6-6.4, 38.7-1.3.
        assert sizes == pytest.approx({"coax_thin": 15.0, "coax_med": 27.2,
                                       "coax_fat": 37.4})

    def test_slides_outline_is_heavier(self):
        paper = look_from_style(self._styles("paper")["circuits/coax_med"])
        slides = look_from_style(self._styles("slides")["circuits/coax_med"])
        assert (paper.outline, slides.outline) == (1.0, 1.6)

    def test_plain_style_draws_no_cable(self):
        assert look_from_style(self._styles("paper")["circuits/solid"]) is None


class TestSpecs:
    def test_med_paper_spec_is_coax1_med(self):
        spec = coax_spec(MED, 2.0)
        assert spec.cap_rx == pytest.approx(7.0)
        assert (spec.pin, spec.back_port) == pytest.approx((6.5, 2.5))

    def test_heavier_lead_pulls_the_body_in(self):
        # Lab COAX1_MED: 6 pt leads, pin 9.5, back lead 5.5.
        spec = coax_spec(MED, 6.0)
        assert (spec.pin, spec.back_port) == pytest.approx((9.5, 5.5))
        # Slides: 3 pt, pin 6.5, back lead 1.5.
        spec = coax_spec(MED, 3.0)
        assert (spec.pin, spec.back_port) == pytest.approx((6.5, 1.5))

    def test_twisted_pair_meets_at_the_port(self):
        spec = twisted_pair_spec(CableLook(TWISTED_PAIR, 8.4), 2.0)
        assert spec.amplitude == pytest.approx(4.2)
        assert spec.period == pytest.approx(cr.PAPER_TWISTED_PAIR.period)
        assert spec.port_half_spacing == 0.0


class TestDrawing:
    def test_body_height_matches_end_ellipse(self, scene):
        """The outline is centred on the body's edge, as in the SVG, so the
        body is exactly as tall as the face ellipse (Joe, 2026-12-16)."""
        conn = _cable(scene)
        geo = conn._cable_body.geo
        body_h = geo.outline.boundingRect().height()
        face_h = geo.faces[0].boundingRect().height()
        assert body_h == pytest.approx(27.2 + 1.0, abs=0.05)
        assert face_h == pytest.approx(27.2, abs=0.05)

    def test_face_pin_ends_on_the_port(self, scene):
        conn = _cable(scene)
        ports = conn._cable_body.geo.ports
        assert (ports[0].x(), ports[0].y()) == pytest.approx((0, 0))
        assert (ports[1].x(), ports[1].y()) == pytest.approx((200, 0))

    def test_end_points_along_last_segment(self, scene):
        """A cable leaving downward ends with its face square to that leg."""
        conn = _cable(scene, b=(200, 200))
        conn.routing_mode = "ortho"
        conn.update_route()
        pts = conn.all_points()
        smp = cr.sample_path(conn._cable_body.centre, 1.0)
        last = len(smp) - 1
        leg = (pts[-1].x() - pts[-2].x(), pts[-1].y() - pts[-2].y())
        n = math.hypot(*leg)
        assert (smp.tx[last], smp.ty[last]) == pytest.approx(
            (leg[0] / n, leg[1] / n), abs=1e-3)

    def test_cable_paints_grey_body(self, scene):
        _cable(scene)
        img = _render(scene)
        mid = img.pixelColor(img.width() // 2, img.height() // 2)
        assert mid.name() == "#cccbcb"

    def test_plain_wire_again_when_cable_cleared(self, scene):
        conn = _cable(scene)
        conn.cable = None
        assert not conn.is_cable and conn._cable_body is None
        assert conn.shape().boundingRect().height() < 27

    def test_cable_never_hops(self, scene):
        conn = _cable(scene)
        assert conn.is_cable
        other = ConnectionItem(_junction(scene, 100, -60).port,
                               _junction(scene, 100, 60).port)
        scene.addItem(other)
        scene.register_connection(other)
        other.update_route()
        assert conn._compute_hops() == []

    def test_twisted_pair_strands_meet_at_ports(self, scene):
        conn = _cable(scene, CableLook(TWISTED_PAIR, 8.4))
        (a0, b0), (a1, b1) = conn._cable_body.geo.ports
        assert (a0.x(), a0.y()) == pytest.approx((b0.x(), b0.y()))
        assert (a1.x(), a1.y()) == pytest.approx((b1.x(), b1.y()))


class TestEnds:
    def test_swap_is_one_undo_step(self, scene):
        conn = _cable(scene)
        assert conn.cable_ends == (cr.END_BACK, cr.END_FACE)
        assert swap_cable_ends(scene, [conn])
        assert conn.cable_ends == (cr.END_FACE, cr.END_BACK)
        scene.undo_stack.undo()
        assert conn.cable_ends == (cr.END_BACK, cr.END_FACE)

    def test_swap_ignores_a_mixed_selection(self, scene):
        conn = _cable(scene)
        plain = ConnectionItem(_junction(scene, 0, 100).port,
                               _junction(scene, 100, 100).port)
        scene.addItem(plain)
        assert not swap_cable_ends(scene, [conn, plain])

    def test_flip_key_swaps_selected_cable(self, scene):
        from diagrammer.transform_ops import TransformMixin
        conn = _cable(scene)
        conn.setSelected(True)
        ops = TransformMixin.__new__(TransformMixin)
        ops._scene = scene
        ops._flip_selected(True)
        assert conn.cable_ends == (cr.END_FACE, cr.END_BACK)


class TestBreaks:
    def test_break_cuts_the_body_and_adds_dots(self, scene):
        conn = _cable(scene, b=(400, 0))
        conn.add_arrow_at(QPointF(200, 0))
        assert len(conn.arrows) == 1
        assert len(conn._cable_body.geo.dots) == 3
        scene.undo_stack.undo()
        assert conn._cable_body.geo.dots == []

    def test_break_has_no_direction(self, scene):
        conn = _cable(scene, b=(400, 0))
        conn.add_arrow_at(QPointF(200, 0))
        before = conn.arrows[0].forward
        conn._flip_arrow(0)
        assert conn.arrows[0].forward == before


class TestPersistence:
    def test_save_and_load_round_trip(self, scene, tmp_path):
        conn = _cable(scene, CableLook(COAX, 15.0, 1.9), width=3.0)
        conn.cable_ends = (cr.END_CUT, cr.END_FACE)
        conn.add_arrow_at(QPointF(100, 0))
        path = tmp_path / "c.dgm"
        DiagramSerializer.save(scene, path)
        data = json.loads(path.read_text())
        (cd,) = data["connections"]
        assert cd["cable"] == {"kind": "coax", "size": 15.0, "outline": 1.9,
                               "ends": ["cut", "face"]}
        new = DiagramScene()
        DiagramSerializer.load(new, path)
        (loaded,) = [i for i in new.items() if isinstance(i, ConnectionItem)]
        assert loaded.cable == CableLook(COAX, 15.0, 1.9)
        assert loaded.cable_ends == (cr.END_CUT, cr.END_FACE)
        assert loaded.line_width == 3.0
        assert len(loaded.arrows) == 1

    def test_v29_cable_object_loads_as_cable_wire(self, tmp_path):
        """A 2.9 file's cable (two cable-end junctions and a cable between
        them, a wire on its pin) loads as a cable wire."""
        data = {
            "version": "2.9",
            "components": [],
            "junctions": [
                {"id": "e1", "pos": [0, 0], "cable_end": "coax"},
                {"id": "e2", "pos": [200, 0], "cable_end": "coax"},
                {"id": "j3", "pos": [300, 0]},
            ],
            "connections": [
                {"id": "c1",
                 "source": {"component_id": "e1", "port_name": "center"},
                 "target": {"component_id": "e2", "port_name": "center"},
                 "waypoints": [], "line_width": 1.0, "line_color": "#000000",
                 "corner_radius": 30, "routing_mode": "ortho",
                 "cable": {"kind": "coax", "spec": "slides",
                           "ends": ["face", "back"]}},
                {"id": "w1",
                 "source": {"component_id": "e2", "port_name": "pin"},
                 "target": {"component_id": "j3", "port_name": "center"},
                 "waypoints": [], "line_width": 3.0, "line_color": "#000000",
                 "corner_radius": 4, "routing_mode": "ortho"},
            ],
        }
        path = tmp_path / "old.dgm"
        path.write_text(json.dumps(data))
        scene = DiagramScene()
        DiagramSerializer.load(scene, path)
        conns = {c.instance_id: c for c in scene.items()
                 if isinstance(c, ConnectionItem)}
        assert set(conns) == {"c1", "w1"}
        cable = conns["c1"]
        assert cable.cable == CableLook(COAX, 27.2, 1.6)
        assert cable.cable_ends == (cr.END_FACE, cr.END_BACK)
        assert cable.line_width == 3.0
        assert not conns["w1"].is_cable
        assert conns["w1"].source_port is cable.target_port


class TestCopy:
    def test_copy_paste_keeps_the_cable(self, scene):
        from diagrammer.clipboard_ops import ClipboardMixin
        conn = _cable(scene)
        conn.cable_ends = (cr.END_FACE, cr.END_FACE)
        for it in (conn, conn.source_port.component, conn.target_port.component):
            it.setSelected(True)
        ops = ClipboardMixin.__new__(ClipboardMixin)
        ops._scene = scene
        ops._clipboard = []
        ops._note_internal_copy = lambda: None
        ops._copy()
        assert any(e.get("cable") for e in ops._clipboard
                   if e["type"] == "connection")


def test_trim_polyline_keeps_a_stub():
    pts = [QPointF(0, 0), QPointF(10, 0)]
    out = trim_polyline(pts, 8, 8)
    assert len(out) == 2 and out[0].x() < out[1].x()


class TestPresentationChange:
    def test_cable_follows_the_new_presentation(self, scene):
        """Joe, 2026-12-16: switching Paper to Slides left cables as they
        were. A wire still looking as its style says takes the new
        presentation's version of it; one changed by hand keeps its look."""
        from diagrammer.commands.wire_style_command import (
            apply_wire_style,
            reapply_styles,
            unmodified_styled_wires,
        )
        from diagrammer.modes.profile import DocumentProfile
        scene.set_profile(DocumentProfile("circuits", "paper"))
        conn = _cable(scene, look=None)
        edited = _cable(scene, look=None, a=(0, 100), b=(200, 100))
        assert apply_wire_style(scene, [conn, edited], "circuits/coax_med")
        assert conn.cable == CableLook(COAX, 27.2, 1.0) and conn.line_width == 2.0
        edited.line_width = 5.0
        pending = unmodified_styled_wires(scene)
        assert [c for c, _k in pending] == [conn]
        scene.set_profile(DocumentProfile("circuits", "slides"))
        assert reapply_styles(scene, pending)
        assert conn.cable == CableLook(COAX, 27.2, 1.6)
        assert conn.line_width == 3.0      # Slides leads, no part to follow
        assert edited.line_width == 5.0 and edited.cable.outline == 1.0
        scene.undo_stack.undo()
        assert conn.cable.outline == 1.0 and conn.line_width == 2.0


class TestColors:
    def test_fill_and_outline_colour(self, scene, tmp_path):
        """Joe, 2026-12-16: the fill and the outline colour are settable;
        the centre pin keeps the wire's colour."""
        conn = _cable(scene, CableLook(COAX, 27.2, 1.0, fill="#ffcc00",
                                       outline_color="#0000ff"))
        conn.line_color = QColor("#ff0000")
        img = _render(scene)
        assert img.pixelColor(img.width() // 2, img.height() // 2).name() == "#ffcc00"
        path = tmp_path / "c.dgm"
        DiagramSerializer.save(scene, path)
        cd = json.loads(path.read_text())["connections"][0]["cable"]
        assert (cd["fill"], cd["outline_color"]) == ("#ffcc00", "#0000ff")
        new = DiagramScene()
        DiagramSerializer.load(new, path)
        (loaded,) = [i for i in new.items() if isinstance(i, ConnectionItem)]
        assert loaded.cable.fill == "#ffcc00"
        assert loaded.cable.outline_color == "#0000ff"

    def test_style_carries_colours(self):
        from diagrammer.modes import mode_from_data
        m = mode_from_data({"id": "m", "wire_styles": {"c": {
            "cable": "coax", "cable_fill": "#FFCC00"}},
            "presentations": {"a": {"libraries": {}}}})
        look = look_from_style(m.wire_styles[0])
        assert look.fill == "#ffcc00" and look.outline_color is None


def test_switching_cable_kind_in_the_panel_does_not_crash(scene):
    """The Cable combo rebuilds the form; doing so inside the combo's own
    signal deleted it mid-emission and crashed the app."""
    from PySide6.QtWidgets import QApplication, QComboBox

    from diagrammer.panels.properties_panel import PropertiesPanel
    conn = _cable(scene, look=None, b=(200, 100))
    conn.setSelected(True)
    panel = PropertiesPanel()
    panel.show()
    panel.update_for_selection(scene)
    QApplication.processEvents()
    for kind in (COAX, TWISTED_PAIR, None, TWISTED_PAIR, COAX):
        combo = [c for c in panel.findChildren(QComboBox)
                 if c.findData(TWISTED_PAIR) >= 0][-1]
        combo.setCurrentIndex(combo.findData(kind))
        QApplication.processEvents()
        assert (conn.cable.kind if conn.cable else None) == kind
        _render(scene)
    panel.deleteLater()


def test_short_port_stub_leads_meet_the_ports(scene):
    """Joe, 2026-12-17: wired to ports with a short stub up to the run, the
    pin stopped beside the port, with a gap and a jog. The cable now ends on
    the run and each lead follows the route round the corner to its port."""
    ja, jb = _junction(scene, 0, 10), _junction(scene, 500, 10)
    conn = ConnectionItem(ja.port, jb.port)
    conn._waypoints = [QPointF(0, 0), QPointF(500, 0)]
    scene.addItem(conn)
    scene.register_connection(conn)
    conn.cable = MED
    geo = conn._cable_body.geo
    ends = sorted((pts[-1].x(), pts[-1].y()) for pts, _round in geo.leads)
    assert ends == [pytest.approx((0, 10)), pytest.approx((500, 10))]
    # The body stays on the run: it does not try to bend into the stub.
    body = geo.outline.boundingRect()
    assert body.bottom() < 15 and body.left() > 0 and body.right() < 500
    _render(scene)
