"""A wired part's stretch handles must still be grabbable.

On an inline part the stretch handle sits exactly on a port — the
``port_blank`` terminal's vertical handles are its top and bottom ports,
a coax's horizontal handles its left and right ones. A wire attached
there ends on the handle and stacks above the component, so the press
used to land on the wire and the view dragged the whole part instead of
stretching it. These replay the gesture through the real viewport.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from PySide6.QtCore import QPointF, Qt
from PySide6.QtTest import QTest

from diagrammer.canvas.scene import DiagramScene
from diagrammer.canvas.view import DiagramView
from diagrammer.items.component_item import ComponentItem
from diagrammer.items.connection_item import ConnectionItem
from diagrammer.models.component_def import ComponentDef

COMPONENTS = Path(__file__).parent.parent / "src" / "diagrammer" / "components"
PORT = COMPONENTS / "PAPER_2pt" / "circuits" / "terminals" / "port_blank.svg"
COAX = COMPONENTS / "PAPER_2pt" / "circuits" / "µwave" / "coax and twp" / "COAX1_MED.svg"
TERMINAL = COMPONENTS / "PAPER_2pt" / "circuits" / "terminals" / "terminal_open.svg"


def _wired(library, svg: Path):
    """A selected part at (200, 200) with a wire on every port."""
    scene = DiagramScene(library=library)
    view = DiagramView(scene)
    view.resize(800, 600)
    view.show()
    part = ComponentItem(ComponentDef.from_svg(svg))
    scene.addItem(part)
    part.setPos(200, 200)
    for i, port in enumerate(part.ports):
        end = ComponentItem(ComponentDef.from_svg(TERMINAL))
        scene.addItem(end)
        end.setPos(60 + 400 * i, 420)
        scene.addItem(ConnectionItem(port, end.ports[0]))
    scene.update_connections()
    part.setSelected(True)
    return scene, view, part


def _drag(view, start: QPointF, delta: QPointF) -> None:
    vp = view.viewport()
    at = lambda p: view.mapFromScene(p)  # noqa: E731
    QTest.mousePress(vp, Qt.MouseButton.LeftButton,
                     Qt.KeyboardModifier.NoModifier, at(start))
    for k in range(1, 9):
        QTest.mouseMove(vp, at(start + delta * (k / 8)))
    QTest.mouseRelease(vp, Qt.MouseButton.LeftButton,
                       Qt.KeyboardModifier.NoModifier, at(start + delta))


@pytest.mark.parametrize("svg, side, delta, expect", [
    (PORT, "bottom", QPointF(0, 40), (0.0, 40.0)),
    (PORT, "top", QPointF(0, -40), (0.0, 40.0)),
    (COAX, "right", QPointF(40, 0), (40.0, 0.0)),
    (COAX, "left", QPointF(-40, 0), (40.0, 0.0)),
], ids=["port-bottom", "port-top", "coax-right", "coax-left"])
def test_handle_under_wire_stretches(library, svg, side, delta, expect):
    scene, view, part = _wired(library, svg)
    try:
        rect = (part._v_stretch_handle_rect(side) if side in ("top", "bottom")
                else part._h_stretch_handle_rect(side))
        handle = part.mapToScene(rect.center())
        assert any(isinstance(i, ConnectionItem) for i in scene.items(handle)), \
            "precondition: a wire ends on the handle"
        start_pos = QPointF(part.pos())
        _drag(view, handle, delta)
        assert (part._stretch_dx, part._stretch_dy) == expect
        # A bottom/right stretch leaves the part where it was; a top/left
        # one moves it so the far edge stays put — never a plain drag.
        if side in ("bottom", "right"):
            assert part.pos() == start_pos
        scene.undo_stack.undo()
        assert (part._stretch_dx, part._stretch_dy) == (0.0, 0.0)
    finally:
        view.setScene(None)


def test_unselected_part_leaves_the_wire_alone(library):
    """Handles exist only on a selected part; otherwise the wire keeps the press."""
    scene, view, part = _wired(library, PORT)
    try:
        part.setSelected(False)
        handle = part.mapToScene(part._v_stretch_handle_rect("bottom").center())
        wire = next(i for i in scene.items(handle) if isinstance(i, ConnectionItem))
        assert wire._stretch_handle_under(handle) is None
        part.setSelected(True)
        assert wire._stretch_handle_under(handle) == Qt.CursorShape.SizeVerCursor
    finally:
        view.setScene(None)
