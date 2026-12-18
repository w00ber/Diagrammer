"""Clicking a wired part must not leave gaps at its leads (Dec 2026).

A wire meeting a part's lead at a right angle paints a short stub back
along the lead (the lead is shortened to match) so the corner rounds.
Stubs are left off while a drag is live. A click that jittered by less
than a grid step, or a drag that came back to where it began, used to
re-route the wires mid-drag and then commit nothing, so the wires kept
their stub-less paths: a gap at every lead of the clicked part and of
the parts at the wires' other ends, until something else re-routed them.
"""

from __future__ import annotations

import os

import pytest
from PySide6.QtCore import QEvent, QPointF, Qt

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from diagrammer.items.component_item import ComponentItem  # noqa: E402


def _mouse(view, kind, scene_pos, buttons=Qt.MouseButton.LeftButton):
    from PySide6.QtGui import QMouseEvent

    vp = QPointF(view.mapFromScene(scene_pos))
    ev = QMouseEvent(kind, vp, view.viewport().mapToGlobal(vp),
                     Qt.MouseButton.LeftButton, buttons,
                     Qt.KeyboardModifier.NoModifier)
    {QEvent.Type.MouseButtonPress: view.mousePressEvent,
     QEvent.Type.MouseMove: view.mouseMoveEvent,
     QEvent.Type.MouseButtonRelease: view.mouseReleaseEvent}[kind](ev)


@pytest.fixture
def lc_loop(scene, library):
    """A capacitor and an inductor, side by side, joined top and bottom
    by straight wires that meet both parts' vertical leads at right
    angles. Ports sit on the grid so a small jitter snaps to nothing."""
    from diagrammer.canvas.view import DiagramView
    from diagrammer.commands.connect_command import CreateConnectionCommand

    scene._library = library
    parts = []
    for key, x in (("SLIDES_3pt/circuits/LCR/CAP1", 0.0),
                   ("SLIDES_3pt/circuits/LCR/IND1", 200.0)):
        cdef = library.get(key)
        if cdef is None:
            pytest.skip(f"{key} not in the library")
        c = ComponentItem(cdef)
        scene.addItem(c)
        top = min(c.ports, key=lambda p: p.scene_center().y())
        off = top.scene_center() - c.pos()
        c.setPos(QPointF(x, 0.0) - off)
        parts.append(c)
    cap, ind = parts
    wires = []
    for pick in (min, max):
        a = pick(cap.ports, key=lambda p: p.scene_center().y())
        b = pick(ind.ports, key=lambda p: p.scene_center().y())
        cmd = CreateConnectionCommand(scene, a, b)
        scene.undo_stack.push(cmd)
        wires.append(cmd.connection)
    view = DiagramView(scene)
    view.resize(800, 800)
    view.setSceneRect(-300, -300, 900, 900)
    yield view, cap, wires
    view.setScene(None)


def _body(cap):
    a, b = (p.scene_center() for p in cap.ports)
    return (a + b) / 2


def _segments(wire):
    return wire.path().elementCount()


def test_wires_have_corner_stubs_to_begin_with(lc_loop):
    _, _, wires = lc_loop
    for w in wires:
        assert len(w._painted_points()) == 4  # stub, port, port, stub


@pytest.mark.parametrize("moves", [
    [QPointF(2, 2)],                      # jitter under a grid step
    [QPointF(60, 0), QPointF(0, 0)],      # a drag that came back
], ids=["jitter", "there-and-back"])
def test_click_leaves_wire_paths_whole(lc_loop, moves):
    view, cap, wires = lc_loop
    before = [_segments(w) for w in wires]
    depth = view._diagram_scene.undo_stack.count()
    start = _body(cap)
    _mouse(view, QEvent.Type.MouseButtonPress, start)
    for m in moves:
        _mouse(view, QEvent.Type.MouseMove, start + m)
    _mouse(view, QEvent.Type.MouseButtonRelease, start + moves[-1],
           Qt.MouseButton.NoButton)
    assert cap.isSelected()
    assert view._drag is None
    assert [_segments(w) for w in wires] == before
    # Nothing moved, so nothing went on the undo stack.
    assert view._diagram_scene.undo_stack.count() == depth


def test_jitter_does_not_drop_stubs_mid_press(lc_loop):
    """Holding the button on a part with a little mouse jitter keeps the
    wires as they were: nothing has moved yet."""
    view, cap, wires = lc_loop
    before = [_segments(w) for w in wires]
    start = _body(cap)
    _mouse(view, QEvent.Type.MouseButtonPress, start)
    _mouse(view, QEvent.Type.MouseMove, start + QPointF(2, 2))
    assert [_segments(w) for w in wires] == before
    _mouse(view, QEvent.Type.MouseButtonRelease, start + QPointF(2, 2),
           Qt.MouseButton.NoButton)
