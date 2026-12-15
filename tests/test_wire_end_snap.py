"""The free end of a wire being drawn, and taking anchors back.

The rubber band's free end is drawn where a click would put the anchor,
so the preview never disagrees with the result: the grid, or the fine
grid with Shift, or a horizontal / vertical lock with Ctrl. Esc (and
Backspace / Delete) while wiring take back the last anchor, then drop the
wire; only an Esc with no wire in progress leaves trace mode.
"""

from __future__ import annotations

import pytest
from PySide6.QtCore import QEvent, QPointF, Qt
from PySide6.QtGui import QKeyEvent, QMouseEvent
from PySide6.QtTest import QTest

from diagrammer.canvas.grid import fine_grid_step
from diagrammer.canvas.view import DiagramView
from diagrammer.items.junction_item import JunctionItem

NONE = Qt.KeyboardModifier.NoModifier
SHIFT = Qt.KeyboardModifier.ShiftModifier
CTRL = Qt.KeyboardModifier.ControlModifier


@pytest.mark.parametrize("spacing, fine", [
    (20, 5), (10, 5), (25, 5), (50, 5), (100, 5), (15, 5),
    (5, 1), (2, 1), (12, 1), (8, 1),
    (1, 0.5), (7.5, 0.5), (2.5, 0.5), (0.5, 0.1),
])
def test_fine_grid_step(spacing, fine):
    assert fine_grid_step(spacing) == pytest.approx(fine)


def test_fine_grid_step_divides_and_subdivides():
    for spacing in (1, 2, 3, 4, 5, 6, 7.5, 8, 10, 12, 15, 20, 25, 40, 50):
        step = fine_grid_step(spacing)
        n = spacing / step
        assert n >= 2 and abs(n - round(n)) < 1e-6, (spacing, step)


def test_fine_grid_step_odd_spacing_falls_back_to_quarters():
    assert fine_grid_step(0.37) == pytest.approx(0.37 / 4)
    assert fine_grid_step(200) == pytest.approx(50)


@pytest.fixture
def wiring(scene):
    """A view in trace mode with a wire started from a junction at (0, 0)."""
    view = DiagramView(scene)
    view.resize(800, 600)
    view.grid_spacing = 20
    view.trace_routing = True
    start = JunctionItem()
    start.setPos(QPointF(0, 0))
    scene.addItem(start)
    scene.adopt_pending_junction(start)
    scene.begin_connection(start.port)
    yield view, scene, start
    if scene.is_connecting:
        scene._cancel_connection()
    view.setScene(None)


def _free_end(scene) -> QPointF:
    path = scene._rubberband_path.path()
    e = path.elementAt(path.elementCount() - 1)
    return QPointF(e.x, e.y)


def test_landing_point_snaps_to_grid(wiring):
    view, _scene, _start = wiring
    assert view.wire_landing_point(QPointF(33, 47), NONE) == QPointF(40, 40)


def test_shift_snaps_to_fine_grid(wiring):
    view, _scene, _start = wiring
    assert view.wire_landing_point(QPointF(33, 47), SHIFT) == QPointF(35, 45)
    view.grid_spacing = 5
    assert view.wire_landing_point(QPointF(33.4, 47.6), SHIFT) == QPointF(33, 48)


def test_ctrl_locks_to_the_origin_line(wiring):
    view, _scene, start = wiring
    start.setPos(QPointF(3, 3))           # an off-grid port
    assert view.wire_landing_point(QPointF(47, 9), CTRL) == QPointF(40, 3)
    assert view.wire_landing_point(QPointF(9, 47), CTRL) == QPointF(3, 40)
    assert view.wire_landing_point(QPointF(47, 9), CTRL | SHIFT) == QPointF(45, 3)


def test_snapping_off_follows_the_cursor(wiring):
    view, _scene, _start = wiring
    view._snap_enabled = False
    assert view.wire_landing_point(QPointF(33, 47), NONE) == QPointF(33, 47)


def test_angle_snap_diagonal_stays_on_the_ray(wiring):
    view, _scene, _start = wiring
    view._angle_snap = True
    view._angle_snap_increment = 45.0
    p = view.wire_landing_point(QPointF(38, 44), NONE)
    assert p == QPointF(40, 40)


def test_rubber_band_end_is_the_landing_point(wiring):
    view, scene, _start = wiring
    vp = QPointF(view.mapFromScene(QPointF(33, 47)))
    view.mouseMoveEvent(QMouseEvent(
        QEvent.Type.MouseMove, vp, view.viewport().mapToGlobal(vp),
        Qt.MouseButton.NoButton, Qt.MouseButton.NoButton, NONE))
    cursor = view._last_wire_cursor
    assert cursor is not None
    assert _free_end(scene) == view.wire_landing_point(cursor, NONE)


def test_click_puts_the_anchor_where_the_preview_showed(wiring):
    view, scene, _start = wiring
    vp = view.mapFromScene(QPointF(33, 47))
    QTest.mouseClick(view.viewport(), Qt.MouseButton.LeftButton, SHIFT, vp)
    assert view._trace_vertices
    anchor = view._trace_vertices[-1]
    assert anchor.x() % 5 == 0 and anchor.y() % 5 == 0


def test_escape_takes_back_anchors_then_the_wire(wiring):
    view, scene, _start = wiring
    view._trace_vertices[:] = [QPointF(40, 0), QPointF(40, 40)]
    QTest.keyClick(view, Qt.Key.Key_Escape)
    assert view._trace_vertices == [QPointF(40, 0)]
    assert scene.is_connecting
    QTest.keyClick(view, Qt.Key.Key_Escape)
    assert view._trace_vertices == []
    assert scene.is_connecting, "the wire survives until its anchors are gone"
    QTest.keyClick(view, Qt.Key.Key_Escape)
    assert not scene.is_connecting
    assert view.trace_routing, "dropping the wire stays in trace mode"
    QTest.keyClick(view, Qt.Key.Key_Escape)
    assert not view.trace_routing


def test_cancelled_wire_leaves_no_start_junction(wiring):
    view, scene, start = wiring
    QTest.keyClick(view, Qt.Key.Key_Escape)
    assert start.scene() is None


def test_backspace_takes_back_an_anchor(wiring):
    view, scene, _start = wiring
    view._trace_vertices[:] = [QPointF(40, 0), QPointF(40, 40)]
    QTest.keyClick(view, Qt.Key.Key_Backspace)
    assert view._trace_vertices == [QPointF(40, 0)]


def test_backspace_mid_wire_is_claimed_from_the_delete_shortcut(wiring):
    view, _scene, _start = wiring
    ev = QKeyEvent(QEvent.Type.ShortcutOverride, Qt.Key.Key_Backspace, NONE)
    ev.ignore()
    assert view.event(ev) and ev.isAccepted()


def test_backspace_without_a_wire_is_left_to_delete(scene):
    view = DiagramView(scene)
    ev = QKeyEvent(QEvent.Type.ShortcutOverride, Qt.Key.Key_Backspace, NONE)
    ev.ignore()
    view.event(ev)
    assert not ev.isAccepted()
    view.setScene(None)
