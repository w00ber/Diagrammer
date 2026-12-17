"""A library grid tile's hover highlight must clear once the pointer has gone,
even when a drag or a context menu held the mouse and swallowed the Leave
event (the tile used to stay lit light blue until it was crossed again)."""
from __future__ import annotations

from pathlib import Path

import pytest
from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QColor, QCursor, QEnterEvent, QMouseEvent
from PySide6.QtWidgets import QApplication

from diagrammer.models.component_def import ComponentDef

RES1 = (Path(__file__).resolve().parent.parent
        / "src/diagrammer/components/PAPER_2pt/circuits/LCR/RES1.svg")


@pytest.fixture
def tile():
    from diagrammer.panels.library_panel import _DragThumbnail
    t = _DragThumbnail(ComponentDef.from_svg(RES1, category="PAPER_2pt/circuits/LCR"))
    t.move(200, 200)
    t.show()
    QApplication.processEvents()
    yield t
    t.hide()
    t.deleteLater()


def _enter(widget):
    c = QPointF(widget.rect().center())
    g = QPointF(widget.mapToGlobal(c.toPoint()))
    QApplication.sendEvent(widget, QEnterEvent(c, c, g))


def _corner_is_lit(widget) -> bool:
    # The corner pixel lies outside the part's pixmap, so it shows only the
    # tile's own background.
    image = widget.grab().toImage()
    return image.pixelColor(2, image.height() // 2) == QColor("#ddeeff")


def _pointer_away(widget):
    QCursor.setPos(widget.mapToGlobal(QPoint(-500, -500)))


def test_enter_lights_the_tile_and_leave_clears_it(tile):
    _enter(tile)
    assert tile._hovered and _corner_is_lit(tile)
    QApplication.sendEvent(tile, QEvent(QEvent.Type.Leave))
    assert not tile._hovered and not _corner_is_lit(tile)


def test_stale_under_mouse_flag_does_not_light_the_tile(tile):
    # What a swallowed Leave leaves behind: Qt still thinks the pointer is
    # over the tile. A ``:hover`` style rule followed this flag and stuck.
    tile.setAttribute(Qt.WidgetAttribute.WA_UnderMouse, True)
    tile.update()
    assert not _corner_is_lit(tile)


def test_highlight_clears_after_a_drag_ends_elsewhere(tile, monkeypatch):
    from PySide6.QtGui import QDrag

    def drop_on_canvas(drag, *_args):
        _pointer_away(tile)  # the part was dropped somewhere else
        return Qt.DropAction.CopyAction

    monkeypatch.setattr(QDrag, "exec", drop_on_canvas)
    _enter(tile)
    centre = tile.rect().center()
    far = centre + QPoint(QApplication.startDragDistance() + 5, 0)
    for kind, pos, buttons in (
            (QEvent.Type.MouseButtonPress, centre, Qt.MouseButton.LeftButton),
            (QEvent.Type.MouseMove, far, Qt.MouseButton.LeftButton)):
        QApplication.sendEvent(tile, QMouseEvent(
            kind, QPointF(pos), QPointF(tile.mapToGlobal(pos)),
            Qt.MouseButton.LeftButton, buttons, Qt.KeyboardModifier.NoModifier))
    assert not tile._hovered and not _corner_is_lit(tile)


def test_highlight_stays_when_the_drag_ends_back_on_the_tile(tile, monkeypatch):
    from PySide6.QtGui import QDrag

    def cancelled(drag, *_args):
        QCursor.setPos(tile.mapToGlobal(tile.rect().center()))
        return Qt.DropAction.IgnoreAction

    monkeypatch.setattr(QDrag, "exec", cancelled)
    _enter(tile)
    tile._press_pos = QPointF(tile.rect().center())
    far = tile.rect().center() + QPoint(QApplication.startDragDistance() + 5, 0)
    QApplication.sendEvent(tile, QMouseEvent(
        QEvent.Type.MouseMove, QPointF(far), QPointF(tile.mapToGlobal(far)),
        Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier))
    assert tile._hovered


def test_hiding_a_lit_tile_clears_it(tile):
    _enter(tile)
    tile.hide()
    assert not tile._hovered
