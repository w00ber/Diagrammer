"""Which point a rotation turns about.

Rotation (90-degree and fine) turns about the port under the pointer
(drawn orange) when that port belongs to the selection, else a port
pinned with Shift+click, else the selection's centre. Fine rotation
used to fall back to a lone part's *first* port, which looked arbitrary.
"""

from __future__ import annotations

import pytest
from PySide6.QtCore import QPointF

from diagrammer.commands.connect_command import CreateConnectionCommand
from diagrammer.items.component_item import ComponentItem
from tests.test_transform_invariants import _make_transform_host, _two_port_def

GRID = 20.0


@pytest.fixture
def view(scene):
    """A view with the default grid and snapping on."""
    from diagrammer.canvas.view import DiagramView

    v = DiagramView(scene)
    yield v
    import shiboken6
    v.setScene(None)
    shiboken6.delete(v)


def _place(scene, library, port_at=QPointF(200, 200)) -> ComponentItem:
    comp = ComponentItem(_two_port_def(library))
    scene.addItem(comp)
    comp.setPos(port_at - (comp.ports[0].scene_center() - comp.pos()))
    comp.setSelected(True)
    return comp


def _hover(scene, port):
    """What PortItem.hoverEnterEvent does, without synthesising events."""
    port.setVisible(True)
    scene.note_port_hover(port, True)


def _close(a: QPointF, b: QPointF, tol=1e-6) -> bool:
    return abs(a.x() - b.x()) <= tol and abs(a.y() - b.y()) <= tol


def _centre(comp) -> QPointF:
    return comp.mapToScene(comp.intrinsic_anchor())


ROTATIONS = [("_rotate_selected", 90), ("_rotate_selected", -90),
             ("_fine_rotate_selected", 15), ("_fine_rotate_selected", -15)]


class TestHoveredPort:
    @pytest.mark.parametrize("op,deg", ROTATIONS)
    @pytest.mark.parametrize("which", [0, 1])
    def test_hovered_port_stays_put(self, scene, library, view, op, deg, which):
        comp = _place(scene, library)
        port = comp.ports[which]
        before = port.scene_center()
        _hover(scene, port)
        getattr(_make_transform_host(scene, library), op)(deg)
        assert comp.rotation_angle % 360 == pytest.approx(deg % 360)
        assert _close(port.scene_center(), before)

    def test_hover_beats_pinned_port(self, scene, library, view):
        comp = _place(scene, library)
        scene.set_rotation_pivot(comp.ports[0])
        _hover(scene, comp.ports[1])
        before = comp.ports[1].scene_center()
        _make_transform_host(scene, library)._fine_rotate_selected(15)
        assert _close(comp.ports[1].scene_center(), before)
        scene.clear_rotation_pivot()

    def test_left_port_no_longer_counts(self, scene, library, view):
        comp = _place(scene, library)
        port = comp.ports[0]
        _hover(scene, port)
        scene.note_port_hover(port, False)
        centre = _centre(comp)
        _make_transform_host(scene, library)._fine_rotate_selected(15)
        assert _close(_centre(comp), centre)

    def test_hidden_port_no_longer_counts(self, scene, library, view):
        comp = _place(scene, library)
        port = comp.ports[0]
        _hover(scene, port)
        port.setVisible(False)  # its part lost hover and selection
        assert scene.hovered_port is None

    def test_port_on_an_unselected_part_is_ignored(self, scene, library, view):
        comp = _place(scene, library)
        other = ComponentItem(_two_port_def(library))
        scene.addItem(other)
        other.setPos(QPointF(600, 600))
        _hover(scene, other.ports[0])
        centre = _centre(comp)
        other_pos = QPointF(other.pos())
        _make_transform_host(scene, library)._fine_rotate_selected(15)
        assert _close(_centre(comp), centre)
        assert _close(other.pos(), other_pos)

    def test_group_turns_about_hovered_port(self, scene, library, view):
        a = _place(scene, library, QPointF(200, 200))
        b = _place(scene, library, QPointF(400, 300))
        _hover(scene, b.ports[1])
        pivot = b.ports[1].scene_center()
        a_port = a.ports[0].scene_center()
        _make_transform_host(scene, library)._rotate_selected(90)
        assert _close(b.ports[1].scene_center(), pivot)
        # a's port orbited the pivot by +90 (y-down scene: (dx,dy)->(-dy,dx))
        dx, dy = a_port.x() - pivot.x(), a_port.y() - pivot.y()
        assert _close(a.ports[0].scene_center(),
                      QPointF(pivot.x() - dy, pivot.y() + dx))

    def test_wire_on_pivot_port_keeps_its_end(self, scene, library, view):
        a = _place(scene, library, QPointF(200, 200))
        b = ComponentItem(_two_port_def(library))
        scene.addItem(b)
        b.setPos(QPointF(500, 200))
        cmd = CreateConnectionCommand(scene, a.ports[1], b.ports[0])
        scene.undo_stack.push(cmd)
        conn = cmd.connection
        scene.update_connections()
        end = conn.routed_points()[0]
        _hover(scene, a.ports[1])
        _make_transform_host(scene, library)._rotate_selected(90)
        assert conn.source_port is a.ports[1]
        assert _close(conn.routed_points()[0], end)


class TestCentre:
    def test_fine_rotation_of_a_lone_part_turns_about_its_centre(
            self, scene, library, view):
        comp = _place(scene, library)
        centre = _centre(comp)
        _make_transform_host(scene, library)._fine_rotate_selected(15)
        assert _close(_centre(comp), centre)

    def test_quarter_turn_without_port_keeps_grid(self, scene, library, view):
        comp = _place(scene, library)
        _make_transform_host(scene, library)._rotate_selected(90)
        for port in comp.ports:
            p = port.scene_center()
            assert abs(p.x() - round(p.x() / GRID) * GRID) < 1e-6
            assert abs(p.y() - round(p.y() / GRID) * GRID) < 1e-6

    def test_pinned_port_still_works(self, scene, library, view):
        comp = _place(scene, library)
        scene.set_rotation_pivot(comp.ports[1])
        before = comp.ports[1].scene_center()
        _make_transform_host(scene, library)._rotate_selected(90)
        assert _close(comp.ports[1].scene_center(), before)
        scene.clear_rotation_pivot()
