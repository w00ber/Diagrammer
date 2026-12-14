"""Hover names (a part's library name as a tooltip), the Settings page list
and its remembered size, and the two-line label rows in Properties."""
from __future__ import annotations

import json
from pathlib import Path

import pytest
from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QCursor, QEnterEvent, QHelpEvent
from PySide6.QtWidgets import QApplication, QToolTip

from diagrammer.items.component_item import ComponentItem
from diagrammer.models.component_def import ComponentDef

RES1 = (Path(__file__).resolve().parent.parent
        / "src/diagrammer/components/PAPER_2pt/circuits/LCR/RES1.svg")


@pytest.fixture(autouse=True)
def _hide_tips():
    yield
    QToolTip.hideText()
    QApplication.processEvents()


# -- Canvas ---------------------------------------------------------------

@pytest.fixture
def view(scene):
    from diagrammer.canvas.view import DiagramView
    v = DiagramView(scene)
    v.resize(600, 400)
    v.show()
    QApplication.processEvents()
    yield v
    v.hide()
    v.deleteLater()


def _place(scene, view) -> ComponentItem:
    item = ComponentItem(ComponentDef.from_svg(RES1, category="PAPER_2pt/circuits/LCR"))
    scene.addItem(item)
    view.centerOn(item)
    QApplication.processEvents()
    return item


def _point_at(view, scene_point: QPointF) -> QPoint:
    """Put the pointer over *scene_point*; return its viewport position."""
    vp = view.mapFromScene(scene_point)
    QCursor.setPos(view.viewport().mapToGlobal(vp))
    return vp


def test_placed_part_shows_its_name_and_library(scene, view):
    item = _place(scene, view)
    _point_at(view, item.sceneBoundingRect().center())
    assert view._show_part_name()
    assert QToolTip.isVisible()
    assert QToolTip.text() == "RES1\nPAPER 2pt / circuits / LCR"


def test_no_name_over_empty_canvas(scene, view):
    item = _place(scene, view)
    _point_at(view, item.sceneBoundingRect().bottomRight() + QPointF(150, 150))
    assert not view._show_part_name()
    assert not QToolTip.isVisible()


def test_canvas_names_follow_the_setting(scene, view, isolate_app_settings):
    isolate_app_settings.show_hover_names = False
    item = _place(scene, view)
    _point_at(view, item.sceneBoundingRect().center())
    assert not view._show_part_name()
    assert not QToolTip.isVisible()


def _move(view, vp: QPoint):
    from PySide6.QtGui import QMouseEvent
    p = QPointF(vp)
    g = QPointF(view.viewport().mapToGlobal(vp))
    view.viewportEvent(QMouseEvent(QEvent.Type.MouseMove, p, g,
                                   Qt.MouseButton.NoButton,
                                   Qt.MouseButton.NoButton,
                                   Qt.KeyboardModifier.NoModifier))


def test_pointer_rest_starts_the_settings_delay(scene, view, isolate_app_settings):
    isolate_app_settings.hover_name_delay_ms = 1234
    item = _place(scene, view)
    _move(view, _point_at(view, item.sceneBoundingRect().center()))
    assert view._name_timer.isActive()
    assert view._name_timer.interval() == 1234
    view.viewportEvent(QEvent(QEvent.Type.Leave))
    assert not view._name_timer.isActive()


def test_zero_delay_shows_on_the_next_turn(scene, view, isolate_app_settings):
    isolate_app_settings.hover_name_delay_ms = 0
    item = _place(scene, view)
    _move(view, _point_at(view, item.sceneBoundingRect().center()))
    QApplication.processEvents()
    assert QToolTip.isVisible()
    assert QToolTip.text().startswith("RES1")


def test_qt_delayed_tooltip_is_swallowed_over_a_part(scene, view):
    item = _place(scene, view)
    vp = _point_at(view, item.sceneBoundingRect().center())
    ev = QHelpEvent(QEvent.Type.ToolTip, vp, view.viewport().mapToGlobal(vp))
    assert view.viewportEvent(ev) is True


# -- Library panel ----------------------------------------------------------

def _thumbnail():
    from diagrammer.panels.library_panel import _DragThumbnail
    t = _DragThumbnail(ComponentDef.from_svg(RES1, category="PAPER_2pt/circuits/LCR"))
    t.show()
    QApplication.processEvents()
    return t


def _enter(widget):
    c = QPointF(widget.rect().center())
    g = QPointF(widget.mapToGlobal(c.toPoint()))
    QApplication.sendEvent(widget, QEnterEvent(c, c, g))


def test_thumbnail_name_shows_on_entry_without_waiting():
    t = _thumbnail()
    _enter(t)
    assert QToolTip.isVisible()
    assert QToolTip.text() == "RES1"
    t.deleteLater()


def test_thumbnail_swallows_the_delayed_copy():
    t = _thumbnail()
    ev = QHelpEvent(QEvent.Type.ToolTip, QPoint(5, 5), t.mapToGlobal(QPoint(5, 5)))
    from diagrammer.panels.hover_names import instant_tips
    assert instant_tips().eventFilter(t, ev) is True
    t.deleteLater()


def test_thumbnail_falls_back_to_ordinary_tooltip_when_off(isolate_app_settings):
    isolate_app_settings.show_hover_names = False
    t = _thumbnail()
    _enter(t)
    assert not QToolTip.isVisible()
    ev = QHelpEvent(QEvent.Type.ToolTip, QPoint(5, 5), t.mapToGlobal(QPoint(5, 5)))
    from diagrammer.panels.hover_names import instant_tips
    assert instant_tips().eventFilter(t, ev) is False   # Qt shows it as before
    assert t.toolTip() == "RES1"
    t.deleteLater()


def test_list_row_tip_is_the_part_row_only(library):
    from diagrammer.panels.library_panel import _DragTree
    tree = _DragTree(library, set())
    tree.expandAll()
    tree.resize(300, 600)
    tree.show()
    QApplication.processEvents()
    top = tree.topLevelItem(0)
    # A category row has no tooltip of its own.
    assert tree._row_tip(tree.viewport(), tree.visualItemRect(top).center()) is None
    part = top
    while part.childCount():
        part = part.child(0)
    found = tree._row_tip(tree.viewport(), tree.visualItemRect(part).center())
    assert found is not None
    text, rect = found
    assert text == part.toolTip(0)
    assert rect == tree.visualItemRect(part)
    tree.deleteLater()


# -- Settings ---------------------------------------------------------------

def test_setting_round_trips(isolate_app_settings):
    from diagrammer.panels import settings_dialog as sd
    assert isolate_app_settings.show_hover_names is True
    isolate_app_settings.show_hover_names = False
    isolate_app_settings.save()
    assert sd.AppSettings().show_hover_names is False


def test_pages_listed_in_full():
    from diagrammer.panels import settings_dialog as sd
    dlg = sd.SettingsDialog(sd.app_settings)
    titles = [dlg._pages.tabText(i) for i in range(dlg._pages.count())]
    assert titles[0] == "Line Styles"
    assert "Keyboard Shortcuts" in titles
    # The list is wide enough for its longest title.
    fm = dlg._pages._list.fontMetrics()
    assert dlg._pages._list.width() > max(fm.horizontalAdvance(t) for t in titles)
    dlg.deleteLater()


def test_dialog_size_and_page_survive_reopening(isolate_app_settings):
    from diagrammer.panels import settings_dialog as sd
    dlg = sd.SettingsDialog(isolate_app_settings)
    dlg.show()
    QApplication.processEvents()
    dlg.resize(640, 500)
    dlg._pages.setCurrentIndex(2)
    QApplication.processEvents()
    dlg.reject()
    saved = json.loads(sd._SETTINGS_FILE.read_text())
    assert saved["settings_dialog_size"] == [640, 500]
    assert saved["settings_dialog_page"] == 2

    again = sd.SettingsDialog(sd.AppSettings())
    again.show()
    QApplication.processEvents()
    assert (again.width(), again.height()) == (640, 500)
    assert again._pages.currentIndex() == 2
    again.reject()
    again.deleteLater()
    dlg.deleteLater()


def test_bad_saved_size_is_ignored(isolate_app_settings):
    from diagrammer.panels import settings_dialog as sd
    sd._SETTINGS_FILE.write_text(json.dumps({"settings_dialog_size": "wide"}))
    assert sd.AppSettings().settings_dialog_size == []


# -- Properties: label rows -------------------------------------------------

def test_label_tools_sit_on_a_second_line_under_the_size(scene):
    from PySide6.QtWidgets import QCheckBox, QDoubleSpinBox

    from diagrammer.panels.properties_panel import PropertiesPanel
    item = ComponentItem(ComponentDef.from_svg(RES1))
    scene.addItem(item)
    panel = PropertiesPanel()
    item.setSelected(True)
    panel.update_for_selection(scene)
    panel.show()
    QApplication.processEvents()
    sizes = [s for s in panel.findChildren(QDoubleSpinBox) if s.suffix() == " pt"
             and s.maximum() == 72.0]
    knocks = [c for c in panel.findChildren(QCheckBox) if c.text() == "KO"]
    assert sizes and len(sizes) == len(knocks)
    for size, knock in zip(sizes, knocks, strict=True):
        s = size.mapTo(panel, QPoint(0, 0))
        k = knock.mapTo(panel, QPoint(0, 0))
        assert k.x() == s.x()                      # left-aligned with size
        assert k.y() >= s.y() + size.height()      # on the next line
    panel.deleteLater()


# -- View menu toggle and its key ---------------------------------------------

@pytest.fixture
def win(isolate_component_overlay):
    from diagrammer.main_window import MainWindow
    w = MainWindow()
    w.resize(1000, 700)
    yield w
    w._scene.undo_stack.clear()
    w.hide()
    w.deleteLater()


def test_view_menu_toggles_hover_names(win, isolate_app_settings):
    from diagrammer.panels import settings_dialog as sd
    act = win._hover_names_act
    assert act.isCheckable() and act.isChecked()
    act.trigger()
    assert isolate_app_settings.show_hover_names is False
    assert json.loads(sd._SETTINGS_FILE.read_text())["show_hover_names"] is False
    act.trigger()
    assert isolate_app_settings.show_hover_names is True


def test_hover_names_key_is_t_and_on_the_cheat_sheet(win):
    from PySide6.QtGui import QKeySequence

    from diagrammer.shortcuts import get_shortcut
    assert get_shortcut("view.toggle_hover_names").key_sequence == QKeySequence("T")
    assert win._hover_names_act.shortcut() == QKeySequence("T")
    ids = [row[0] for row in win._SHORTCUT_HINTS["none"]]
    assert "view.toggle_hover_names" in ids


def test_settings_change_updates_the_menu_check(win, isolate_app_settings):
    isolate_app_settings.show_hover_names = False
    win._apply_appearance()
    assert not win._hover_names_act.isChecked()


def test_delay_round_trips_and_is_clamped(isolate_app_settings):
    from diagrammer.panels import settings_dialog as sd
    isolate_app_settings.hover_name_delay_ms = 250
    isolate_app_settings.save()
    assert sd.AppSettings().hover_name_delay_ms == 250
    sd._SETTINGS_FILE.write_text(json.dumps({"hover_name_delay_ms": 99999}))
    assert sd.AppSettings().hover_name_delay_ms == 5000
