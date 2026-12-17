"""A part's dangling stub is not part of the part (Dec 2026).

* Dragging a part leaves the stub's free end where it is; the stub
  re-routes from the part's new port position.
* Option/Alt-drag copies the part alone, not its stub.
* Dropping a part's port onto a free wire end connects them: the wire
  end moves onto the port and the free-end junction goes, in one undo
  step with the move.
* A wire with nothing attached moves as one piece when its body is
  dragged.
"""

from __future__ import annotations

import os

import pytest
from PySide6.QtCore import QEvent, QPointF, Qt

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from diagrammer.canvas.closure import movable_closure  # noqa: E402
from diagrammer.items.component_item import ComponentItem  # noqa: E402
from diagrammer.items.connection_item import ConnectionItem  # noqa: E402
from diagrammer.items.junction_item import JunctionItem  # noqa: E402


def _connect(scene, port_a, port_b):
    from diagrammer.commands.connect_command import CreateConnectionCommand

    cmd = CreateConnectionCommand(scene, port_a, port_b)
    scene.undo_stack.push(cmd)
    return cmd.connection


def _junction(scene, x, y):
    j = JunctionItem()
    j.setPos(QPointF(x, y))
    scene.addItem(j)
    return j


def _part(scene, library, x, y):
    cdef = library.get("TWO_PORTS/blank_box_100pt")
    if cdef is None:
        cdef = next(d for d in library.all_defs() if len(d.ports) >= 2)
    c = ComponentItem(cdef)
    c.setPos(QPointF(x, y))
    scene.addItem(c)
    return c


def _rightmost(comp):
    return max(comp.ports, key=lambda p: p.scene_center().x())


def _leftmost(comp):
    return min(comp.ports, key=lambda p: p.scene_center().x())


def _mouse(view, kind, scene_pos, mods=Qt.KeyboardModifier.NoModifier,
           buttons=Qt.MouseButton.LeftButton):
    from PySide6.QtGui import QMouseEvent

    vp = QPointF(view.mapFromScene(scene_pos))
    ev = QMouseEvent(kind, vp, view.viewport().mapToGlobal(vp),
                     Qt.MouseButton.LeftButton, buttons, mods)
    {QEvent.Type.MouseButtonPress: view.mousePressEvent,
     QEvent.Type.MouseMove: view.mouseMoveEvent,
     QEvent.Type.MouseButtonRelease: view.mouseReleaseEvent}[kind](ev)


def _drag(view, start, end, mods=Qt.KeyboardModifier.NoModifier):
    _mouse(view, QEvent.Type.MouseButtonPress, start, mods)
    _mouse(view, QEvent.Type.MouseMove, (start + end) / 2, mods)
    _mouse(view, QEvent.Type.MouseMove, end, mods)
    _mouse(view, QEvent.Type.MouseButtonRelease, end, mods,
           Qt.MouseButton.NoButton)


@pytest.fixture
def view(scene):
    from diagrammer.canvas.view import DiagramView

    v = DiagramView(scene)
    v.resize(800, 800)
    v.setSceneRect(-300, -300, 900, 900)
    yield v
    import shiboken6
    v.setScene(None)
    shiboken6.delete(v)


@pytest.fixture
def stub(scene, library):
    """A part at the origin with a wire from its right port to a free end."""
    part = _part(scene, library, 0, 0)
    port = _rightmost(part)
    c = port.scene_center()
    end = _junction(scene, c.x() + 200, c.y())
    wire = _connect(scene, port, end.port)
    scene.update_connections()
    return part, port, end, wire


def _wires(scene):
    return [i for i in scene.items() if isinstance(i, ConnectionItem)]


def _parts(scene):
    return [i for i in scene.items() if isinstance(i, ComponentItem)]


# -- the rule ------------------------------------------------------------

def test_closure_leaves_a_free_end_behind(scene, stub):
    part, _port, end, wire = stub
    cl = movable_closure(scene.items(), [part])
    assert end not in cl.junctions
    assert wire in cl.boundary_wires and wire not in cl.internal_wires


def test_copy_closure_leaves_a_free_end_behind(scene, stub):
    part, _port, end, wire = stub
    cl = movable_closure(scene.items(), [part], include_touching=True)
    assert end not in cl.junctions
    assert wire not in cl.internal_wires


def test_selected_stub_still_travels(scene, stub):
    """Boxing the part *and* its stub moves both, as before."""
    part, _port, end, wire = stub
    cl = movable_closure(scene.items(), [part, wire, end])
    assert wire in cl.internal_wires


def test_wire_between_two_parts_is_unchanged(scene, library):
    """A junction between two selected parts is not a free end."""
    a = _part(scene, library, 0, 0)
    b = _part(scene, library, 400, 0)
    pa, pb = _rightmost(a), _leftmost(b)
    mid = _junction(scene, 300, pa.scene_center().y())
    _connect(scene, pa, mid.port)
    _connect(scene, mid.port, pb)
    cl = movable_closure(scene.items(), [a, b])
    assert mid in cl.junctions


# -- gestures ------------------------------------------------------------

def test_dragging_the_part_leaves_the_free_end(scene, view, stub):
    part, port, end, wire = stub
    before = QPointF(end.pos())
    grab = part.sceneBoundingRect().center()
    _drag(view, grab, grab + QPointF(0, 100))
    assert part.pos().y() == pytest.approx(100)
    assert end.pos() == before
    assert wire.source_port is port or wire.target_port is port
    pts = wire.all_points()
    ends = {(round(pts[0].x()), round(pts[0].y())),
            (round(pts[-1].x()), round(pts[-1].y()))}
    c = port.scene_center()
    assert (round(c.x()), round(c.y())) in ends
    assert (round(before.x()), round(before.y())) in ends


def test_alt_drag_copies_the_part_alone(scene, view, stub):
    part, _port, _end, _wire = stub
    n_wires = len(_wires(scene))
    n_juncs = len([i for i in scene.items() if isinstance(i, JunctionItem)])
    grab = part.sceneBoundingRect().center()
    _drag(view, grab, grab + QPointF(0, 200), Qt.KeyboardModifier.AltModifier)
    assert len(_parts(scene)) == 2
    assert len(_wires(scene)) == n_wires
    assert len([i for i in scene.items()
                if isinstance(i, JunctionItem)]) == n_juncs


def test_dropping_a_port_on_a_free_end_connects(scene, view, library, stub):
    _part_a, port_a, end, wire = stub
    b = _part(scene, library, 600, 200)
    pb = _leftmost(b)
    target = end.port.scene_center()
    offset = target - pb.scene_center()
    undo = scene.undo_stack
    idx = undo.index()
    grab = b.sceneBoundingRect().center()
    _drag(view, grab, grab + offset)

    assert pb.scene_center() == target
    assert end.scene() is None, "the free-end junction is gone"
    assert {wire.source_port, wire.target_port} == {port_a, pb}
    assert len(_wires(scene)) == 1
    assert undo.index() == idx + 1, "move and connect are one undo step"

    undo.undo()
    assert end.scene() is scene
    assert {wire.source_port, wire.target_port} == {port_a, end.port}
    assert b.pos() == QPointF(600, 200)
    undo.redo()
    assert end.scene() is None
    assert {wire.source_port, wire.target_port} == {port_a, pb}


def test_stub_from_the_same_port_does_not_loop(scene, view, stub):
    """Dragging a part so its own stub's end lands on the *same* port
    must not make a wire from the port to itself."""
    part, port, end, wire = stub
    target = end.port.scene_center()
    grab = part.sceneBoundingRect().center()
    _drag(view, grab, grab + (target - port.scene_center()))
    assert end.scene() is scene
    assert {wire.source_port, wire.target_port} == {port, end.port}


def test_dragging_a_free_wire_body_moves_the_whole_wire(scene, view):
    a = _junction(scene, 0, 0)
    b = _junction(scene, 200, 0)
    wire = _connect(scene, a.port, b.port)
    scene.update_connections()
    idx = scene.undo_stack.index()
    _drag(view, QPointF(100, 0), QPointF(100, 100))
    assert (a.pos().x(), a.pos().y()) == (0, 100)
    assert (b.pos().x(), b.pos().y()) == (200, 100)
    assert wire.isSelected()
    assert scene.undo_stack.index() == idx + 1
    scene.undo_stack.undo()
    assert (a.pos().y(), b.pos().y()) == (0, 0)


def test_dragging_a_bent_free_wire_keeps_its_shape(scene, view):
    a = _junction(scene, 0, 0)
    b = _junction(scene, 200, 200)
    wire = _connect(scene, a.port, b.port)
    wire.vertices = [QPointF(200, 0)]
    scene.update_connections()
    before = [QPointF(p) for p in wire.all_points()]
    _drag(view, QPointF(100, 0), QPointF(140, 100))
    after = wire.all_points()
    d = after[0] - before[0]
    assert (d.x(), d.y()) == (40, 100)
    assert [p - d for p in after] == before


def test_attached_wire_body_still_drags_a_segment(scene, view, stub):
    """A wire touching a part keeps the segment drag: only free wires
    move whole."""
    part, port, end, wire = stub
    wire.setSelected(True)
    c = port.scene_center()
    mid = QPointF(c.x() + 100, c.y())
    _drag(view, mid, mid + QPointF(0, 60))
    assert part.pos() == QPointF(0, 0)


def test_dragging_a_free_cable_body_moves_the_whole_cable(scene, view):
    from tests.test_cable_wire import MED, _cable

    cable = _cable(scene, MED, a=(0, 0), b=(200, 0))
    scene.update_connections()
    ends = cable.endpoint_junctions()
    starts = [QPointF(e.pos()) for e in ends]
    pts = cable.all_points()
    mid = (pts[0] + pts[-1]) / 2
    _drag(view, mid, mid + QPointF(0, 100))
    for e, s in zip(ends, starts):
        assert e.pos() - s == QPointF(0, 100)


# -- regressions ---------------------------------------------------------

def test_dragging_a_lone_part_moves_it(scene, view, library):
    """A part with no wires at all drags. The free-end rule once imported
    a module that cables-as-wire-styles had removed, so every part drag
    raised before it started (Dec 2026)."""
    part = _part(scene, library, 0, 0)
    c = part.sceneBoundingRect().center()
    _drag(view, c, c + QPointF(100, 40))
    assert part.pos() == QPointF(100, 40)


def test_cable_free_end_travels_with_its_part(scene, library):
    """A cable's free end is the cable's own end, not a stub left behind."""
    from tests.test_cable_wire import MED

    part = _part(scene, library, 0, 0)
    port = _rightmost(part)
    c = port.scene_center()
    end = _junction(scene, c.x() + 200, c.y())
    wire = _connect(scene, port, end.port)
    wire.cable = MED
    cl = movable_closure(scene.items(), [part])
    assert end in cl.junctions
    assert wire in cl.internal_wires
