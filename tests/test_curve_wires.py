"""Curved wires (routing "curve") and arrowheads at a wire's ends.

The curve is a chain of cubic Beziers whose ends leave each port along
its lead (graphulator's port-to-node wire); see the "Curved routing"
section of ``utils/geometry.py``.
"""

from __future__ import annotations

import math

import pytest
from PySide6.QtCore import QPointF
from PySide6.QtGui import QPainterPath

from diagrammer.headless import Diagram, load_library
from diagrammer.utils.geometry import (
    curve_pieces,
    curve_reach,
    curve_tangents,
    sample_curve,
)

CAP = "PAPER_2pt/circuits/LCR/CAP1"   # ports "top" (points up), "bottom" (down)


@pytest.fixture(scope="module")
def lib():
    return load_library(include_overlay=False, include_custom=False)


@pytest.fixture
def d(lib):
    return Diagram(library=lib)


def _unit(dx, dy):
    n = math.hypot(dx, dy)
    return dx / n, dy / n


def _close(a, b, tol=1e-6):
    return abs(a.x() - b.x()) < tol and abs(a.y() - b.y()) < tol


# -- geometry -----------------------------------------------------------------

class TestGeometry:
    def test_reach_is_clamped(self):
        assert curve_reach(100) == pytest.approx(45)
        assert curve_reach(10) == pytest.approx(18)       # 0.9 grid
        assert curve_reach(10_000) == pytest.approx(80)   # 4 grid

    def test_ends_are_tangent_to_the_given_directions(self):
        (p, c0, c1, q), = curve_pieces(
            [QPointF(0, 0), QPointF(100, 80)], (1, 0), (0, 1))
        # B'(0) = 3 (C0 - P) runs along +x, B'(1) = 3 (Q - C1) along +y.
        assert _unit(c0.x() - p.x(), c0.y() - p.y()) == pytest.approx((1, 0))
        assert _unit(q.x() - c1.x(), q.y() - c1.y()) == pytest.approx((0, 1))

    def test_facing_ports_draw_a_straight_line(self):
        pts = sample_curve(curve_pieces(
            [QPointF(0, 0), QPointF(200, 0)], (1, 0), (1, 0)))
        assert all(abs(p.y()) < 1e-9 for p in pts)

    def test_no_directions_and_no_waypoints_is_straight(self):
        pts = sample_curve(curve_pieces([QPointF(0, 0), QPointF(60, 80)]))
        for p in pts:
            assert p.x() * 80 - p.y() * 60 == pytest.approx(0, abs=1e-6)

    def test_waypoints_are_passed_through_smoothly(self):
        kps = [QPointF(0, 0), QPointF(100, 100), QPointF(200, 0)]
        pieces = curve_pieces(kps, (1, 0), (1, 0))
        assert len(pieces) == 2
        assert _close(pieces[0][3], kps[1]) and _close(pieces[1][0], kps[1])
        # G1 at the waypoint: incoming and outgoing tangents agree.
        a = pieces[0][3] - pieces[0][2]
        b = pieces[1][1] - pieces[1][0]
        assert _unit(a.x(), a.y()) == pytest.approx(_unit(b.x(), b.y()))

    def test_arm_override(self):
        (p, c0, c1, q), = curve_pieces(
            [QPointF(0, 0), QPointF(300, 0)], (1, 0), (1, 0), arms=(10, None))
        assert c0.x() == pytest.approx(10)
        assert q.x() - c1.x() == pytest.approx(curve_reach(300))

    def test_samples_hit_the_ends_exactly(self):
        kps = [QPointF(3, 4), QPointF(120, -40)]
        pts = sample_curve(curve_pieces(kps, (0, 1), (-1, 0)))
        assert _close(pts[0], kps[0]) and _close(pts[-1], kps[-1])

    def test_closed_tangents_wrap(self):
        sq = [QPointF(0, 0), QPointF(100, 0), QPointF(100, 100), QPointF(0, 100)]
        t = curve_tangents(sq, closed=True)
        assert t[0] == pytest.approx(_unit(100, -100))


# -- wires on the canvas -------------------------------------------------------

def _curve_between_caps(d, heads=None):
    a = d.add(CAP, at=(0, 0))
    b = d.add(CAP, at=(200, 200))
    w = d.connect(a, "bottom", b, "top", routing="curve", heads=heads)
    return d._items[w], d._items[a], d._items[b]


class TestCurveWire:
    def test_route_leaves_along_the_leads(self, d):
        conn, a, b = _curve_between_caps(d)
        pts = conn.all_points()
        src = a.port_by_name("bottom").scene_center()
        tgt = b.port_by_name("top").scene_center()
        assert _close(pts[0], src) and _close(pts[-1], tgt)
        # Leaves downward (the bottom lead's direction), arrives downward
        # (into the top lead, which points up).
        (p, c0, c1, q), = conn._curve_pieces()
        assert _unit(c0.x() - p.x(), c0.y() - p.y()) == pytest.approx((0, 1))
        assert _unit(q.x() - c1.x(), q.y() - c1.y()) == pytest.approx((0, 1))

    def test_painted_path_is_exact_cubics(self, d):
        conn, _a, _b = _curve_between_caps(d)
        path = conn.path()
        kinds = {path.elementAt(i).type for i in range(path.elementCount())}
        assert QPainterPath.ElementType.CurveToElement in kinds

    def test_leads_are_not_shortened_for_a_curve(self, d):
        conn, a, b = _curve_between_caps(d)
        assert a._compute_lead_shortening() == {}
        assert b._compute_lead_shortening() == {}

    def test_arm_handles_and_undo(self, d):
        conn, _a, _b = _curve_between_caps(d)
        (e0, p0, c0), (e1, p1, c1) = conn.arm_handles()
        assert (e0, e1) == (0, 1)
        old = conn.curve_arms
        conn._push_arms_change(old, (100.0, None))
        assert conn.arm_handles()[0][2].y() == pytest.approx(p0.y() + 100)
        d.undo()
        assert conn.curve_arms == old

    def test_arm_projection_is_along_the_tangent_and_not_negative(self, d):
        conn, _a, _b = _curve_between_caps(d)
        (_e, p0, _c), _ = conn.arm_handles()
        # A point 60 below the port and off to the side -> arm 60.
        assert conn._arm_for(0, QPointF(p0.x() + 37, p0.y() + 60)) == pytest.approx(60)
        assert conn._arm_for(0, QPointF(p0.x(), p0.y() - 50)) == 0.0

    def test_no_segment_dragging_or_pruning(self, d):
        conn, _a, _b = _curve_between_caps(d)
        conn.vertices = [QPointF(100, 100)]
        assert conn.simplify_waypoints() is False
        assert len(conn.vertices) == 1

    def test_scene_default_routing_leaves_curves_alone(self, d):
        conn, _a, _b = _curve_between_caps(d)
        d.scene.default_routing_mode = "ortho_45"
        assert conn.routing_mode == "curve"


class TestHeads:
    def test_curve_stops_at_the_head_base(self, d):
        conn, _a, b = _curve_between_caps(d, heads="end")
        tgt = b.port_by_name("top").scene_center()
        length, _w = conn.head_size()
        end = conn.path().currentPosition()
        assert tgt.y() - end.y() == pytest.approx(length)
        tri, = conn.head_polygons()
        assert _close(tri[0], tgt)                      # tip on the port
        base_mid = (tri[1] + tri[2]) / 2
        assert _close(base_mid, end, 1e-6)              # base where the line stops

    def test_head_keeps_the_control_points(self, d):
        conn, _a, _b = _curve_between_caps(d)
        full = conn._curve_pieces()
        conn.heads = "both"
        trimmed = conn._curve_pieces(trim=True)
        assert _close(full[0][1], trimmed[0][1]) and _close(full[0][2], trimmed[0][2])

    def test_ortho_wire_is_trimmed_too(self, d):
        a = d.add(CAP, at=(0, 0))
        b = d.add(CAP, at=(0, 200))
        w = d.connect(a, "bottom", b, "top", routing="ortho", heads="end")
        conn = d._items[w]
        length, _w = conn.head_size()
        tgt = d._items[b].port_by_name("top").scene_center()
        assert tgt.y() - conn.path().currentPosition().y() == pytest.approx(length)

    def test_unknown_heads_value_is_none(self, d):
        conn, _a, _b = _curve_between_caps(d)
        conn.heads = "sideways"
        assert conn.heads == "none"

    def test_headless_rejects_bad_values(self, d):
        from diagrammer.headless import DiagramError
        a = d.add(CAP, at=(0, 0))
        b = d.add(CAP, at=(0, 200))
        with pytest.raises(DiagramError):
            d.connect(a, "bottom", b, "top", routing="wiggly")
        with pytest.raises(DiagramError):
            d.connect(a, "bottom", b, "top", heads="sideways")


class TestPersistence:
    def test_save_and_load_round_trip(self, d, lib, tmp_path):
        conn, _a, _b = _curve_between_caps(d, heads="both")
        conn.curve_arms = (40.0, None)
        path = d.save(tmp_path / "c.dgm")
        d2 = Diagram(library=lib)
        d2.load(path)
        wire, = d2.summary()["wires"]
        assert wire["routing"] == "curve" and wire["heads"] == "both"
        conn2 = next(i for i in d2.scene.items() if hasattr(i, "curve_arms"))
        assert conn2.curve_arms == (40.0, None)

    def test_svg_export_keeps_true_curves(self, d, tmp_path):
        _curve_between_caps(d)
        out = d.export(tmp_path / "c.svg").read_text()
        import re
        assert re.search(r'd="M[^"]*C', out)

    def test_compound_export_writes_cubic_commands(self, d):
        import xml.etree.ElementTree as ET

        from diagrammer.io.compound_export import _render_connection
        conn, _a, _b = _curve_between_caps(d, heads="end")
        root = ET.Element("g")
        _render_connection(root, conn, 0.0, 0.0)
        path = root.find("path")
        assert path is not None and "C" in path.get("d")
        assert root.find("polygon") is not None


class TestStyles:
    def test_style_heads_field(self):
        from diagrammer.modes import ManifestError, _wire_style
        st = _wire_style("flow", {"routing": "curve", "heads": "end"}, "t")
        assert st.routing == "curve" and st.heads == "end"
        assert st.to_data()["heads"] == "end"
        with pytest.raises(ManifestError):
            _wire_style("bad", {"heads": "sideways"}, "t")



def test_direct_select_passes_over_curves(d):
    """Direct Select edits drawn runs; a curve's samples are not runs."""
    from diagrammer.canvas.view import DiagramView
    conn, _a, _b = _curve_between_caps(d)
    view = DiagramView(d.scene)
    assert conn not in view._direct_wires()
    conn.routing_mode = "ortho"
    assert conn in view._direct_wires()
