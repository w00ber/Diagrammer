"""Dragging a free wire end moves that end, not the whole wire."""

from __future__ import annotations

import os

import pytest
from PySide6.QtCore import QEvent, QPointF, Qt

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from tests.test_wire_end_dots import _connect  # noqa: E402


def _add_junction(scene, x, y):
    from diagrammer.items.junction_item import JunctionItem

    j = JunctionItem()
    j.setPos(QPointF(x, y))
    scene.addItem(j)
    return j


def _mouse(view, kind, scene_pos, buttons=Qt.MouseButton.LeftButton):
    from PySide6.QtGui import QMouseEvent

    vp = QPointF(view.mapFromScene(scene_pos))
    ev = QMouseEvent(kind, vp, view.viewport().mapToGlobal(vp),
                     Qt.MouseButton.LeftButton, buttons,
                     Qt.KeyboardModifier.NoModifier)
    {QEvent.Type.MouseButtonPress: view.mousePressEvent,
     QEvent.Type.MouseMove: view.mouseMoveEvent,
     QEvent.Type.MouseButtonRelease: view.mouseReleaseEvent}[kind](ev)


def _drag(view, start, end):
    _mouse(view, QEvent.Type.MouseButtonPress, start)
    mid = (start + end) / 2
    _mouse(view, QEvent.Type.MouseMove, mid)
    _mouse(view, QEvent.Type.MouseMove, end)
    _mouse(view, QEvent.Type.MouseButtonRelease, end,
           Qt.MouseButton.NoButton)


@pytest.fixture
def free_wire(scene):
    from diagrammer.canvas.view import DiagramView

    view = DiagramView(scene)
    view.resize(600, 600)
    view.setSceneRect(-200, -200, 600, 600)
    a = _add_junction(scene, 0, 0)
    b = _add_junction(scene, 200, 0)
    conn = _connect(scene, a.port, b.port)
    scene.update_connections()
    yield view, conn, a, b
    import shiboken6
    view.setScene(None)
    shiboken6.delete(view)


@pytest.mark.parametrize("select_first", [False, True])
def test_drag_free_end_moves_only_that_end(free_wire, select_first):
    view, conn, a, b = free_wire
    if select_first:
        conn.setSelected(True)
    _drag(view, QPointF(200, 0), QPointF(200, 100))
    assert (b.pos().x(), b.pos().y()) == (200, 100)
    assert (a.pos().x(), a.pos().y()) == (0, 0)


def test_drag_free_end_of_chain_moves_only_that_end(free_wire, scene):
    """A free wire drawn with a junction mid-run (two wires) still
    lets either free end move alone."""
    view, conn, a, b = free_wire
    c = _add_junction(scene, 200, 200)
    _connect(scene, b.port, c.port)
    scene.update_connections()
    _drag(view, QPointF(200, 200), QPointF(300, 200))
    assert (c.pos().x(), c.pos().y()) == (300, 200)
    assert (a.pos().x(), a.pos().y()) == (0, 0)
    assert (b.pos().x(), b.pos().y()) == (200, 0)
