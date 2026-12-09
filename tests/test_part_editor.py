"""Edit Part: the window that replaced canvas isolation mode.

Picking is by each element's real outline, not its bounding box; edits are
undoable commands on the document's stack, and the window follows that stack;
the window belongs to one placed part and closes when the part goes away.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from PySide6.QtCore import QPointF, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

SVG = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 80 40">'
    "<style>.guide { display: none; stroke: #000; }</style>"
    '<g id="artwork">'
    '<path d="M10,10"/>'                                     # bare anchor: artwork/0
    '<line x1="10" y1="20" x2="70" y2="20" stroke="#000" stroke-width="2"/>'   # artwork/1
    '<rect x="30" y="5" width="20" height="30" fill="none" stroke="#000" stroke-width="2"/>'  # artwork/2
    '<rect class="guide" x="0" y="0" width="80" height="40"/>'                # artwork/3
    "</g>"
    '<g id="ports"><circle id="port:a" cx="0" cy="20" r="3"/>'
    '<circle id="port:b" cx="80" cy="20" r="3"/></g>'
    "</svg>"
)


@pytest.fixture
def part_svg(tmp_path) -> Path:
    path = tmp_path / "part.svg"
    path.write_text(SVG)
    return path


@pytest.fixture
def picker(part_svg):
    from diagrammer.models.svg_style_override import ComponentStyleOverrides
    from diagrammer.panels.part_editor import ElementPicker, instance_preview_bytes

    return ElementPicker(instance_preview_bytes(part_svg, ComponentStyleOverrides()))


def test_paths_match_the_file_despite_the_anchor(picker):
    """The bare anchor is stripped for rendering but still counted (#49)."""
    assert picker.order == ["artwork/1", "artwork/2", "artwork/3"]


def test_hidden_guide_is_not_drawn(picker):
    assert picker.drawn == {"artwork/1", "artwork/2"}


def test_thin_line_is_hit_along_its_length_and_just_beside_it(picker):
    assert picker.hits(QPointF(15, 20)) == ["artwork/1"]
    assert picker.hits(QPointF(15, 22.5)) == ["artwork/1"]
    assert picker.hits(QPointF(15, 30)) == []


def test_outline_is_hit_near_its_stroke_not_across_its_box(picker):
    """A bounding-box test would claim the rect's whole interior."""
    assert picker.hits(QPointF(40, 10)) == []          # inside the unfilled rect
    assert picker.hits(QPointF(30, 10)) == ["artwork/2"]


def test_overlap_lists_every_element_topmost_first(picker):
    # Where the line crosses the rect's left edge.
    assert picker.hits(QPointF(30, 20)) == ["artwork/2", "artwork/1"]


# -- the window --------------------------------------------------------------

@pytest.fixture
def win(isolate_component_overlay, _ensure_qapp):
    from diagrammer.main_window import MainWindow
    from diagrammer.panels import part_editor

    w = MainWindow()
    w.resize(1000, 700)
    w.show()
    QApplication.processEvents()
    yield w
    for ed in list(part_editor._open_editors.values()):
        ed.close()
    QApplication.processEvents()
    w._scene.undo_stack.clear()
    w.hide()
    w.deleteLater()


@pytest.fixture
def placed(win, part_svg):
    from diagrammer.commands.add_command import AddComponentCommand
    from diagrammer.models.component_def import ComponentDef

    cmd = AddComponentCommand(win._scene, ComponentDef.from_svg(part_svg), QPointF(200, 200))
    win._scene.undo_stack.push(cmd)
    return cmd.item


def test_list_offers_only_drawn_elements(win, placed):
    from diagrammer.panels.part_editor import open_part_editor

    ed = open_part_editor(placed, win)
    paths = [ed.list.item(i).data(Qt.ItemDataRole.UserRole) for i in range(ed.list.count())]
    assert paths == ["artwork/1", "artwork/2"]


def test_opening_twice_raises_the_same_window(win, placed):
    from diagrammer.panels.part_editor import open_part_editor

    assert open_part_editor(placed, win) is open_part_editor(placed, win)


def test_part_keeps_halo_while_editor_open(win, placed):
    from diagrammer.panels.part_editor import open_part_editor

    ed = open_part_editor(placed, win)
    assert placed._part_editor_open
    ed.close()
    QApplication.processEvents()
    assert not placed._part_editor_open


def test_keys_that_dismiss_a_dialog_do_not_strand_the_halo(win, placed):
    """Return after a colour pick used to accept the (QDialog) editor, which
    hid it without a closeEvent: the halo stayed on with no window to close."""
    from diagrammer.panels.part_editor import open_part_editor

    ed = open_part_editor(placed, win)
    QApplication.processEvents()
    ed.select_paths(["artwork/1"])
    ed.form.set_style("stroke_color", "#ff0000")
    QTest.keyClick(ed, Qt.Key.Key_Return)
    QApplication.processEvents()
    assert ed.isVisible() and placed._part_editor_open

    QTest.keyClick(ed, Qt.Key.Key_Escape)
    QApplication.processEvents()
    assert not placed._part_editor_open, "Escape closes, and the close clears the halo"


def test_edit_is_undoable_and_window_follows_undo(win, placed):
    from diagrammer.panels.part_editor import open_part_editor

    ed = open_part_editor(placed, win)
    ed.select_paths(["artwork/1"])
    ed.form.set_style("stroke_color", "#ff0000")
    assert placed.style_overrides.get("artwork/1").stroke_color == "#ff0000"
    assert ed.list.item(0).text().startswith("●")

    win._scene.undo_stack.undo()
    QApplication.processEvents()
    assert placed.style_overrides.get("artwork/1") is None
    assert not ed.list.item(0).text().startswith("●")
    assert ed.selected_paths == ["artwork/1"], "selection survives an undo"


def test_click_on_preview_selects_and_second_click_steps_down(win, placed):
    from diagrammer.panels.part_editor import open_part_editor

    ed = open_part_editor(placed, win)
    QApplication.processEvents()

    def click(x, y, mods=Qt.KeyboardModifier.NoModifier):
        pos = ed.view.mapFromScene(ed.view.item.mapToScene(QPointF(x, y)))
        QTest.mouseClick(ed.view.viewport(), Qt.MouseButton.LeftButton, mods, pos)

    click(15, 20)
    assert ed.selected_paths == ["artwork/1"]
    click(30, 20)
    assert ed.selected_paths == ["artwork/2"]
    click(30, 20)
    assert ed.selected_paths == ["artwork/1"], "second click steps beneath"
    click(30, 10, Qt.KeyboardModifier.ShiftModifier)
    assert set(ed.selected_paths) == {"artwork/1", "artwork/2"}
    click(40, 10)
    assert ed.selected_paths == []


def test_window_closes_when_part_is_deleted(win, placed):
    from diagrammer.panels import part_editor

    ed = part_editor.open_part_editor(placed, win)
    closed = []
    ed.destroyed.connect(lambda: closed.append(True))
    win._scene.clearSelection()
    placed.setSelected(True)
    win._delete_selected()
    QApplication.processEvents()
    QApplication.sendPostedEvents(None, 0)   # run the deferred delete
    assert closed


def test_double_click_opens_the_editor_only_after_release(win, placed):
    """Opening on the press left the scene's mouse grab on the part when the
    new window took the release, and the part could not be deselected."""
    from PySide6.QtGui import QMouseEvent

    from diagrammer.panels import part_editor

    vp = win._view.viewport()
    pos = QPointF(win._view.mapFromScene(placed.mapToScene(QPointF(15, 20))))
    gpos = QPointF(vp.mapToGlobal(pos.toPoint()))
    left, none = Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton
    mods = Qt.KeyboardModifier.NoModifier
    E = QMouseEvent.Type

    def send(kind, buttons):
        QApplication.sendEvent(vp, QMouseEvent(kind, pos, gpos, left, buttons, mods))

    send(E.MouseButtonPress, left)
    send(E.MouseButtonRelease, none)
    send(E.MouseButtonPress, left)
    send(E.MouseButtonDblClick, left)
    QApplication.processEvents()
    assert part_editor._open_editors.get(placed.instance_id) is None

    send(E.MouseButtonRelease, none)
    QApplication.processEvents()
    assert part_editor._open_editors.get(placed.instance_id) is not None
    assert win._scene.mouseGrabberItem() is None


def test_properties_panel_offers_edit_part(win, placed):
    from PySide6.QtWidgets import QPushButton

    win._scene.clearSelection()
    placed.setSelected(True)
    QApplication.processEvents()
    labels = [b.text() for b in win.findChildren(QPushButton)]
    assert "Edit Part…" in labels


def test_list_keeps_its_scroll_through_a_pick_and_an_edit(win):
    """Picking grew the style form and shrank the list; an edit rebuilt the
    list, which scrolled it to the top. Either lost the row just clicked."""
    import diagrammer
    from diagrammer.commands.add_command import AddComponentCommand
    from diagrammer.models.component_def import ComponentDef
    from diagrammer.panels.part_editor import open_part_editor

    svg = (Path(diagrammer.__file__).parent / "components" / "SLIDES_3pt"
           / "circuits" / "quantum" / "SQUIDs" / "dcSQUID1_flux.svg")
    cmd = AddComponentCommand(win._scene, ComponentDef.from_svg(svg), QPointF(200, 200))
    win._scene.undo_stack.push(cmd)
    ed = open_part_editor(cmd.item, win)
    ed.resize(900, 400)
    QApplication.processEvents()
    sb = ed.list.verticalScrollBar()
    assert sb.maximum() > 0, "the test needs a list that scrolls"
    sb.setValue(sb.maximum())
    QApplication.processEvents()
    list_h, bottom = ed.list.height(), sb.value()

    li = ed.list.item(ed.list.count() - 1)
    QTest.mouseClick(ed.list.viewport(), Qt.MouseButton.LeftButton,
                     Qt.KeyboardModifier.NoModifier, ed.list.visualItemRect(li).center())
    QApplication.processEvents()
    assert ed.selected_paths == [li.data(Qt.ItemDataRole.UserRole)]
    assert ed.list.height() == list_h
    assert sb.value() == bottom

    ed.form.set_style("stroke_color", "#ff0000")
    QApplication.processEvents()
    assert sb.value() == bottom


def test_colour_button_drops_swatches_and_a_swatch_sets_the_style(win, placed):
    from PySide6.QtWidgets import QPushButton

    from diagrammer.panels.color_swatches import ColorSwatchPopup
    from diagrammer.panels.part_editor import open_part_editor

    ed = open_part_editor(placed, win)
    ed.select_paths(["artwork/1"])
    QApplication.processEvents()
    stroke_btn = next(b for b in ed.form.findChildren(QPushButton)
                      if b.isVisible() and b.text() == "")
    QTest.mouseClick(stroke_btn, Qt.MouseButton.LeftButton)
    QApplication.processEvents()
    popup = next(w for w in QApplication.topLevelWidgets()
                 if isinstance(w, ColorSwatchPopup) and w.isVisible())
    # Not a child of the button, whose selector-less stylesheet would paint
    # the whole popup in the button's colour.
    assert popup.parentWidget() is ed
    blue = next(b for b in popup.swatch_buttons() if b.property("swatch") == "#1f77b4")
    QTest.mouseClick(blue, Qt.MouseButton.LeftButton)
    QApplication.processEvents()
    assert placed.style_overrides.get("artwork/1").stroke_color == "#1f77b4"
    assert ed.isVisible() and placed._part_editor_open


def test_element_overrides_count_as_diagram_colours(win, placed):
    from diagrammer.panels.color_swatches import diagram_colors
    from diagrammer.panels.part_editor import open_part_editor

    ed = open_part_editor(placed, win)
    ed.select_paths(["artwork/1"])
    ed.form.set_style("stroke_color", "#336699")
    assert "#336699" in diagram_colors(win._scene)
