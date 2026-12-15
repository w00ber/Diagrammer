"""The library table tab: its panel button toggles it, and a double-clicked
part goes back to the last diagram, held under the cursor until a click
places it (canvas/placement.py)."""

from __future__ import annotations

import pytest
from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import QApplication

from diagrammer.items.component_item import ComponentItem


@pytest.fixture
def win(isolate_component_overlay, _ensure_qapp):
    from diagrammer.main_window import MainWindow

    w = MainWindow()
    w.resize(1000, 700)
    w.show()
    QApplication.processEvents()
    yield w
    for doc in w._documents():
        doc.view.cancel_library_placement()
        doc.scene.undo_stack.clear()
    w.hide()
    w.deleteLater()


def _part(win):
    return next(c for c in win._library.all_defs()
                if len(c.ports) >= 2 and not c.compound_manifest_path)


def _components(scene):
    return [i for i in scene.items() if isinstance(i, ComponentItem)]


def _click(view, pos: QPoint, button=Qt.MouseButton.LeftButton,
           modifiers=Qt.KeyboardModifier.NoModifier):
    vp = view.viewport()
    local = QPointF(pos)
    glob = QPointF(vp.mapToGlobal(pos))
    for kind in (QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonRelease):
        buttons = button if kind == QEvent.Type.MouseButtonPress else Qt.MouseButton.NoButton
        QApplication.sendEvent(vp, QMouseEvent(kind, local, glob, button,
                                               buttons, modifiers))


def _move(view, pos: QPoint):
    vp = view.viewport()
    QApplication.sendEvent(vp, QMouseEvent(
        QEvent.Type.MouseMove, QPointF(pos), QPointF(vp.mapToGlobal(pos)),
        Qt.MouseButton.NoButton, Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier))


# -- toggle ---------------------------------------------------------------

def test_table_button_toggles_the_table_and_returns_to_the_diagram(win):
    category = next(iter(win._library.categories))
    diagram = win._active_doc
    tabs = win._tab_widget

    win._toggle_library_table(category)
    assert tabs.count() == 2
    assert getattr(tabs.currentWidget(), "_library_category", None) == category

    win._toggle_library_table(category)
    assert tabs.count() == 1
    assert tabs.currentWidget() is diagram.container


def test_toggle_from_the_diagram_focuses_an_open_table(win):
    category = next(iter(win._library.categories))
    win._toggle_library_table(category)
    table = win._tab_widget.currentWidget()
    win._show_next_tab()  # back to the diagram, table still open

    win._toggle_library_table(category)
    assert win._tab_widget.currentWidget() is table
    assert win._tab_widget.count() == 2


def test_toggle_returns_to_the_last_diagram_not_the_first(win):
    category = next(iter(win._library.categories))
    win._file_new()
    second = win._active_doc
    win._toggle_library_table(category)
    win._toggle_library_table(category)
    assert win._active_doc is second
    assert win._tab_widget.currentWidget() is second.container


def test_header_button_shows_pressed_while_its_table_is_in_front(win):
    from diagrammer.panels.library_panel import _CategorySection

    panel = win._library_panel
    sections = panel._grid.findChildren(_CategorySection)
    category = sections[0]._category
    win._toggle_library_table(category)
    lit = [s._category for s in sections if s._table_btn.isChecked()]
    assert lit == [category]

    win._toggle_library_table(category)
    assert not any(s._table_btn.isChecked() for s in sections)


def test_view_all_button_toggles_the_all_libraries_table(win):
    btn = win._library_panel._table_all_btn
    btn.click()
    assert win._tab_widget.count() == 2 and btn.isChecked()
    btn.click()
    assert win._tab_widget.count() == 1 and not btn.isChecked()


# -- double-click to place -------------------------------------------------

def test_double_click_returns_to_the_diagram_holding_the_part(win):
    category = next(iter(win._library.categories))
    diagram = win._active_doc
    win._toggle_library_table(category)

    win._place_from_library_table(_part(win))

    assert win._tab_widget.currentWidget() is diagram.container
    assert diagram.view.placing
    assert _components(diagram.scene) == []  # nothing placed yet
    # The table stays open, for the next part.
    assert win._tab_widget.count() == 2


def test_double_click_on_a_table_cell_hands_over_its_part(win):
    category = next(iter(win._library.categories))
    win._toggle_library_table(category)
    table = win._tab_widget.currentWidget()
    win._tab_widget.resize(1000, 700)
    table.fit_all()
    got = []
    table.set_place_handler(got.append)

    cell = next(i for i in table.scene().items()
                if getattr(i, "comp_def", None) is not None)
    pos = table.mapFromScene(cell.sceneBoundingRect().center())
    vp = table.viewport()
    QApplication.sendEvent(vp, QMouseEvent(
        QEvent.Type.MouseButtonDblClick, QPointF(pos),
        QPointF(vp.mapToGlobal(pos)), Qt.MouseButton.LeftButton,
        Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier))
    QApplication.processEvents()
    # Not yet: the button is still down and this view holds the grab.
    assert got == []

    QApplication.sendEvent(vp, QMouseEvent(
        QEvent.Type.MouseButtonRelease, QPointF(pos),
        QPointF(vp.mapToGlobal(pos)), Qt.MouseButton.LeftButton,
        Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier))
    QApplication.processEvents()

    assert got == [cell.comp_def]


def test_ghost_follows_the_pointer_without_move_events(win):
    """Moves can be swallowed by a grab left elsewhere; the ghost tracks
    the pointer position itself."""
    from unittest import mock

    view = win._view
    win._place_from_library_table(_part(win))
    p = view._placement
    vp = view.viewport()
    for local in (QPoint(150, 150), QPoint(400, 300)):
        with mock.patch("PySide6.QtGui.QCursor.pos",
                        return_value=vp.mapToGlobal(local)):
            p._track_pointer()
        assert p.ghost.pos() == p.ghost_pos(p.drop_point(QPointF(local)))


def test_click_places_the_part_where_the_ghost_was(win):
    view = win._view
    scene = win._scene
    win._place_from_library_table(_part(win))
    target = QPoint(400, 300)
    _move(view, target)
    ghost_at = QPointF(view._placement.ghost.pos())

    _click(view, target)

    placed = _components(scene)
    assert len(placed) == 1
    assert placed[0].pos() == ghost_at
    assert not view.placing
    assert view._placement is None
    # The ghost is gone and one undo removes the part.
    assert all(isinstance(i, ComponentItem) or i.zValue() < 1e5
               for i in scene.items())
    scene.undo_stack.undo()
    assert _components(scene) == []


def test_shift_click_keeps_placing(win):
    view = win._view
    win._place_from_library_table(_part(win))
    _click(view, QPoint(300, 300), modifiers=Qt.KeyboardModifier.ShiftModifier)
    _click(view, QPoint(500, 300), modifiers=Qt.KeyboardModifier.ShiftModifier)
    assert len(_components(win._scene)) == 2
    assert view.placing
    _click(view, QPoint(500, 450))
    assert len(_components(win._scene)) == 3
    assert not view.placing


def test_escape_and_right_click_cancel(win):
    from PySide6.QtGui import QKeyEvent

    view = win._view
    win._place_from_library_table(_part(win))
    QApplication.sendEvent(view, QKeyEvent(
        QEvent.Type.KeyPress, Qt.Key.Key_Escape, Qt.KeyboardModifier.NoModifier))
    assert not view.placing

    win._place_from_library_table(_part(win))
    _click(view, QPoint(300, 300), button=Qt.MouseButton.RightButton)
    assert not view.placing
    assert _components(win._scene) == []


def test_switching_tabs_drops_the_held_part(win):
    view = win._view
    win._place_from_library_table(_part(win))
    win._toggle_library_table(next(iter(win._library.categories)))
    assert not view.placing
    assert _components(win._scene) == []


# -- double-click to place, from the library panel ---------------------------

def _send(widget, kind, pos, buttons):
    widget_pos = QPointF(pos)
    QApplication.sendEvent(widget, QMouseEvent(
        kind, widget_pos, QPointF(widget.mapToGlobal(pos)),
        Qt.MouseButton.LeftButton, buttons, Qt.KeyboardModifier.NoModifier))


def test_double_click_on_a_grid_tile_holds_the_part(win):
    from diagrammer.panels.library_panel import _DragThumbnail

    tile = win._library_panel._grid.findChildren(_DragThumbnail)[0]
    centre = tile.rect().center()
    down, none = Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton
    _send(tile, QEvent.Type.MouseButtonPress, centre, down)
    _send(tile, QEvent.Type.MouseButtonRelease, centre, none)
    assert not win._view.placing  # a single click does nothing
    _send(tile, QEvent.Type.MouseButtonDblClick, centre, down)
    assert not win._view.placing  # not until the button is released
    _send(tile, QEvent.Type.MouseButtonRelease, centre, none)

    assert win._view.placing
    assert win._view._placement.comp_def is tile._comp_def
    assert _components(win._scene) == []


def test_double_click_on_a_list_row_holds_the_part(win):
    tree = win._library_panel._tree
    item = None
    it = tree.invisibleRootItem()
    stack = [it.child(i) for i in range(it.childCount())]
    while stack:
        node = stack.pop(0)
        if node.data(0, Qt.ItemDataRole.UserRole) is not None:
            item = node
            break
        stack.extend(node.child(i) for i in range(node.childCount()))
    assert item is not None

    tree.itemDoubleClicked.emit(item, 0)
    QApplication.processEvents()

    assert win._view.placing
    key = item.data(0, Qt.ItemDataRole.UserRole)
    assert win._view._placement.comp_def is win._library.get(key)


def test_panel_double_click_from_a_table_returns_to_the_diagram(win):
    diagram = win._active_doc
    win._toggle_library_table(next(iter(win._library.categories)))
    win._library_panel.request_place(_part(win))
    assert win._tab_widget.currentWidget() is diagram.container
    assert diagram.view.placing


def test_ghost_stays_hidden_until_the_pointer_reaches_the_canvas(win):
    """Armed from the library panel, the ghost is never drawn anywhere but
    under the pointer: no parking in the middle, so no jump to the cursor."""
    from unittest import mock

    view = win._view
    vp = view.viewport()
    outside = vp.mapToGlobal(QPoint(-50, -50))
    with mock.patch("PySide6.QtGui.QCursor.pos", return_value=outside):
        win._place_from_library_table(_part(win))
        p = view._placement
        assert view.placing
        assert not p.ghost.isVisible()
        assert "click on the canvas to place" in win.statusBar().currentMessage()
        p._track_pointer()
        assert not p.ghost.isVisible()
    local = QPoint(200, 160)
    with mock.patch("PySide6.QtGui.QCursor.pos",
                    return_value=vp.mapToGlobal(local)):
        p._track_pointer()
    assert p.ghost.isVisible()
    assert p.ghost.pos() == p.ghost_pos(p.drop_point(QPointF(local)))
    view.cancel_library_placement()
    assert win.statusBar().currentMessage() == ""
