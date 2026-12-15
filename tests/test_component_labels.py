"""Optional component labels (spec: svg-component-spec.md, *labels*; issue #56).

A slot declared in the SVG's ``labels`` layer becomes a hidden child item the
user can switch on, edit and drag. These tests pin the parts that are easy to
get subtly wrong: the slot attributes the parser reads, where the label lands
under rotate/flip/stretch, that it stays upright, and that state survives undo
and a save/load round trip.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest
from PySide6.QtCore import QPointF, QRectF
from PySide6.QtGui import QFont

from diagrammer import svglint
from diagrammer.canvas.scene import DiagramScene
from diagrammer.commands.label_command import SetLabelsHiddenCommand, change_label
from diagrammer.io.serializer import DiagramSerializer
from diagrammer.items.component_item import ComponentItem
from diagrammer.items.label_item import LabelState, align_point
from diagrammer.models.component_def import ComponentDef
from diagrammer.models.library import ComponentLibrary
from diagrammer.utils.text_size import scene_size

COMPONENTS = Path(__file__).resolve().parent.parent / "src/diagrammer/components"
RES1 = COMPONENTS / "PAPER_2pt/circuits/LCR/RES1.svg"
PROCESS = COMPONENTS / "FLOWCHART_2pt/shapes/process.svg"

SLOTS_SVG = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 40 100">
  <style>.lbl { font-size: 9px; font-family: 'CMU Serif', serif; }</style>
  <g id="artwork"><path d="M20,20v60" stroke="#000" stroke-width="2"/></g>
  <g id="ports">
    <circle id="port:top" cx="20" cy="0" r="3"/>
    <circle id="port:bottom" cx="20" cy="100" r="3"/>
  </g>
  <g id="labels">
    <text id="label:name" class="lbl" x="34" y="50" data-dir="right">R</text>
    <text id="label:value" x="6" y="50" data-dir="LEFT" data-stretch="center">50 Ω</text>
    <text id="label:bad" x="0" y="0" data-dir="sideways"/>
  </g>
</svg>"""


@pytest.fixture
def scene():
    return DiagramScene(library=ComponentLibrary())


def _place(scene, path=RES1) -> ComponentItem:
    item = ComponentItem(ComponentDef.from_svg(path))
    item.setPos(QPointF(100, 100))
    scene.addItem(item)
    return item


def _scene_rect(label):
    """The label's text on the canvas, from cap height to baseline: the box
    the code aligns on the anchor (``_place_rect``). The full line box also
    holds the font's ascender and descender space, which differ with the
    platform's font rasteriser (whole pixels with FreeType and on Windows,
    fractional on macOS), so it is the wrong thing to centre or keep clear."""
    return label.mapRectToScene(label._place_rect())


def _body(item):
    """RES1's zigzag on the canvas: x 9..31, y 21.7..78.1 in its viewBox."""
    return item.mapRectToScene(QRectF(9, 21.7, 22, 56.4))


def _anchor(label):
    """Where the label's anchor sits on the canvas."""
    return label.component.mapToScene(label.pos())


# -- Parsing -------------------------------------------------------------

def test_slot_attributes_are_parsed(tmp_path):
    p = tmp_path / "part.svg"
    p.write_text(SLOTS_SVG, encoding="utf-8")
    labels = {lb.name: lb for lb in ComponentDef.from_svg(p).labels}
    assert labels["name"].default_text == "R"
    assert labels["name"].direction == "right"
    assert labels["name"].font_size == 9.0
    assert labels["name"].font_family == "CMU Serif"
    assert labels["value"].direction == "left"          # case-insensitive
    assert labels["value"].stretch_mode == "center"
    assert labels["value"].default_text == "50 Ω"
    assert labels["bad"].direction == "center"           # unknown -> default


def test_svglint_reports_bad_slot_attributes(tmp_path):
    p = tmp_path / "part.svg"
    p.write_text(SLOTS_SVG.replace(
        '<text id="label:bad"', '<text id="label:name"'), encoding="utf-8")
    ids = {f.check_id for f in svglint.check_file(p, profile=svglint.GENERIC_PROFILE)}
    assert "label-bad-attribute" in ids
    assert "label-duplicate" in ids


def test_align_point_follows_growth_direction():
    assert align_point((1, 0), 20, 10) == QPointF(0, 5)     # grows right
    assert align_point((-1, 0), 20, 10) == QPointF(20, 5)
    assert align_point((0, 1), 20, 10) == QPointF(10, 0)    # grows down
    assert align_point((0, -1), 20, 10) == QPointF(10, 10)
    assert align_point((0, 0), 20, 10) == QPointF(10, 5)


# -- Placement -----------------------------------------------------------

def test_labels_are_off_until_switched_on(scene):
    item = _place(scene)
    assert set(item.labels) == {"name", "value"}
    assert not any(lb.isVisible() for lb in item.labels.values())
    assert change_label(item, "name", shown=True)
    assert item.labels["name"].isVisible()
    scene.undo_stack.undo()
    assert not item.labels["name"].isVisible()


def test_label_grows_away_from_a_vertical_part(scene):
    item = _place(scene)
    change_label(item, "name", shown=True)
    change_label(item, "value", shown=True)
    body = _body(item)
    name, value = _scene_rect(item.labels["name"]), _scene_rect(item.labels["value"])
    assert name.left() >= body.right()          # "R" to the right
    assert value.right() <= body.left()         # "50 Ω" to the left
    anchor = item.mapToScene(QPointF(35, 50))
    assert name.center().y() == pytest.approx(anchor.y(), abs=0.5)


@pytest.mark.parametrize("rotation", [90, 180, 270])
@pytest.mark.parametrize("flip", [False, True])
def test_label_stays_upright_and_clear_of_the_part(scene, rotation, flip):
    item = _place(scene)
    change_label(item, "name", shown=True)
    if flip:
        item.set_flip_h(True)
    item.rotate_by(rotation)
    label = item.labels["name"]
    t = label.sceneTransform()
    # The text's own frame is unrotated and unmirrored on the canvas.
    assert t.m11() == pytest.approx(1) and t.m22() == pytest.approx(1)
    assert t.m12() == pytest.approx(0, abs=1e-9) and t.m21() == pytest.approx(0, abs=1e-9)
    # It still grows away from the body, whichever way that now points.
    body = _body(item)
    assert not _scene_rect(label).intersects(body)


def test_rigid_labels_turn_with_the_part(scene, monkeypatch):
    from diagrammer.panels.settings_dialog import app_settings
    monkeypatch.setattr(app_settings, "label_orientation", "rigid")
    item = _place(scene)
    change_label(item, "name", shown=True)
    item.rotate_by(90)
    t = item.labels["name"].sceneTransform()
    assert t.m11() == pytest.approx(0, abs=1e-9)


@pytest.mark.parametrize("rotation,lean", [
    (30, 30), (150, -30), (210, 30), (-30, -30), (120, 30), (60, -30),
    (90, 0), (180, 0)])
@pytest.mark.parametrize("flip", [False, True])
def test_smart_label_leans_with_the_part_but_never_upside_down(
        scene, rotation, lean, flip):
    import math
    item = _place(scene)
    change_label(item, "name", shown=True)
    if flip:
        item.set_flip_h(True)
    item.rotate_by(rotation)
    t = item.labels["name"].sceneTransform()
    # Pure rotation on the page: no mirroring, no scale.
    assert t.m11() * t.m22() - t.m12() * t.m21() == pytest.approx(1)
    assert t.m11() == pytest.approx(t.m22())
    # The text's baseline runs left-to-right, tilted by the part's lean.
    x_axis = t.map(QPointF(1, 0)) - t.map(QPointF(0, 0))
    assert x_axis.x() > 0
    expected = lean
    if rotation % 90 == 0:
        expected = 0
    assert math.degrees(math.atan2(x_axis.y(), x_axis.x())) == pytest.approx(
        expected, abs=1e-6)
    # Tilted, so compare the true outlines rather than their bounding boxes.
    label = item.labels["name"]
    outline = label.mapToScene(label._place_rect())
    body = item.mapToScene(QRectF(9, 21.7, 22, 56.4))
    assert not outline.intersects(body)


def test_horizontal_mode_keeps_slanted_labels_level(scene, monkeypatch):
    from diagrammer.panels.settings_dialog import app_settings
    monkeypatch.setattr(app_settings, "label_orientation", "horizontal")
    item = _place(scene)
    change_label(item, "name", shown=True)
    item.rotate_by(30)
    t = item.labels["name"].sceneTransform()
    assert t.m12() == pytest.approx(0, abs=1e-9)
    assert t.m11() == pytest.approx(1)


def test_old_upright_setting_migrates(tmp_path, monkeypatch):
    from diagrammer.panels import settings_dialog
    s = settings_dialog.app_settings
    f = tmp_path / "settings.json"
    monkeypatch.setattr(settings_dialog, "_SETTINGS_FILE", f)
    f.write_text(json.dumps({"keep_labels_upright": False}))
    s.load()
    assert s.label_orientation == "rigid"
    s.reset_all()
    f.write_text(json.dumps({"keep_labels_upright": True}))
    s.load()
    assert s.label_orientation == "smart"


def test_drag_offset_is_in_the_part_frame(scene):
    item = _place(scene)
    change_label(item, "name", shown=True, offset_x=0.0, offset_y=-10.0)
    label = item.labels["name"]
    before = _anchor(label)
    item.rotate_by(90)
    after = _anchor(label)
    # The anchor+offset point is a fixed point of the part, so it moves
    # exactly as the part's own point (anchor - 10 in y) does.
    d = label.label_def
    assert after == item.mapToScene(QPointF(d.x, d.y - 10))
    assert before != after


def test_center_slot_tracks_the_middle_of_a_stretched_body(scene):
    item = _place(scene, PROCESS)
    change_label(item, "title", shown=True)
    item.set_stretch(40, 0)
    label = item.labels["title"]
    mid = item.mapToScene(QPointF((120 + 40) / 2, 30))
    assert _anchor(label) == mid


# -- Persistence and document toggle ---------------------------------------

def test_label_state_round_trips_through_dgm(scene, tmp_path):
    item = _place(scene)
    change_label(item, "value", shown=True, text="$R_s$", knockout=True,
                 offset_x=2.0, offset_y=-3.0)
    scene.undo_stack.push(SetLabelsHiddenCommand(scene, True))
    out = tmp_path / "labels.dgm"
    DiagramSerializer.save(scene, out)
    data = json.loads(out.read_text())
    assert data["labels_hidden"] is True
    assert list(data["components"][0]["labels"]) == ["value"]

    fresh = DiagramScene(library=ComponentLibrary())
    DiagramSerializer.load(fresh, out)
    [loaded] = [i for i in fresh.items() if isinstance(i, ComponentItem)]
    assert loaded.label_state("value") == LabelState(
        shown=True, text="$R_s$", offset_x=2.0, offset_y=-3.0, knockout=True)
    assert fresh.labels_hidden
    assert not loaded.labels["value"].isVisible()
    fresh.set_labels_hidden(False)
    assert loaded.labels["value"].isVisible()


def test_document_toggle_is_undoable_and_keeps_slot_state(scene):
    item = _place(scene)
    change_label(item, "name", shown=True)
    scene.undo_stack.push(SetLabelsHiddenCommand(scene, True))
    assert not item.labels["name"].isVisible()
    assert item.label_state("name").shown
    scene.undo_stack.undo()
    assert item.labels["name"].isVisible()


def test_unknown_slot_in_a_file_is_ignored(scene):
    item = _place(scene)
    item.labels_from_dict({"gone": {"shown": True}, "name": {"shown": True}})
    assert item.label_state("name").shown


# -- On the canvas ------------------------------------------------------------

@pytest.fixture
def win(isolate_component_overlay, _ensure_qapp):
    from PySide6.QtWidgets import QApplication

    from diagrammer.main_window import MainWindow

    w = MainWindow()
    w.resize(1000, 700)
    w.show()
    QApplication.processEvents()
    yield w
    # Not close(): a dirty diagram would prompt and block under offscreen Qt.
    w._scene.undo_stack.clear()
    w.hide()
    w.deleteLater()


def _shown_resistor(win):
    item = _place(win._scene)
    change_label(item, "name", shown=True)
    win._view.centerOn(item)
    return item, item.labels["name"]


def _vp(win, scene_pt):
    return win._view.mapFromScene(scene_pt)


def test_dragging_a_label_moves_only_the_label(win):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest

    item, label = _shown_resistor(win)
    part_pos = QPointF(item.pos())
    start = _vp(win, label.mapToScene(label._text_rect().center()))
    end = start + type(start)(0, -30)
    vp = win._view.viewport()
    QTest.mousePress(vp, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, start)
    QTest.mouseMove(vp, end)
    QTest.mouseRelease(vp, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, end)
    assert item.pos() == part_pos
    assert item.isSelected()
    assert item.label_state("name").offset_y < -10
    assert win._scene.undo_stack.undoText() == "Move Label"
    win._scene.undo_stack.undo()
    assert item.label_state("name").offset_y == 0


def test_double_click_edits_the_label_text(win):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest

    _item, label = _shown_resistor(win)
    pos = _vp(win, label.mapToScene(label._text_rect().center()))
    vp = win._view.viewport()
    QTest.mouseDClick(vp, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, pos)
    assert label.is_editing
    label.setPlainText("R_load")
    QTest.keyClick(vp, Qt.Key.Key_Return)
    if label.is_editing:          # focus may not have reached the item offscreen
        label.finish_editing()
    assert label.text == "R_load"
    assert win._scene.undo_stack.undoText() == "Edit Label"


def test_context_menu_offers_the_part_labels(win):
    from PySide6.QtCore import QTimer
    from PySide6.QtGui import QContextMenuEvent
    from PySide6.QtWidgets import QApplication

    item, label = _shown_resistor(win)
    pos = _vp(win, label.mapToScene(label._text_rect().center()))
    vp = win._view.viewport()
    seen: list[str] = []

    def grab():
        menu = QApplication.activePopupWidget()
        if menu is not None:
            seen.extend(a.text() for a in menu.actions() if a.text())
            menu.close()

    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    QTest.mousePress(vp, Qt.MouseButton.RightButton, Qt.KeyboardModifier.NoModifier, pos)
    QTest.mouseRelease(vp, Qt.MouseButton.RightButton, Qt.KeyboardModifier.NoModifier, pos)
    QTimer.singleShot(50, win, grab)
    QApplication.sendEvent(vp, QContextMenuEvent(
        QContextMenuEvent.Reason.Mouse, pos, vp.mapToGlobal(pos)))
    assert "Labels" in seen
    assert "Edit Label Text" in seen
    assert item.isSelected()


def test_math_font_setting_overrides_the_text_font(monkeypatch):
    from diagrammer.items.annotation_item import _math_fontset_for
    from diagrammer.panels.settings_dialog import app_settings
    monkeypatch.setattr(app_settings, "math_fontset", "auto")
    assert _math_fontset_for("Helvetica") == "stixsans"     # follows the text
    assert _math_fontset_for("STIX Two Text") == "stix"
    monkeypatch.setattr(app_settings, "math_fontset", "cm")
    assert _math_fontset_for("Helvetica") == "cm"
    monkeypatch.setattr(app_settings, "math_fontset", "bogus")
    assert _math_fontset_for("Helvetica") == "stixsans"


# -- Twins: labels survive Convert to Library ---------------------------------

def test_convert_to_library_keeps_labels(isolate_app_settings):
    from diagrammer.headless import Diagram, load_library
    from diagrammer.wirecheck.scene import convert_diagram

    d = Diagram(library=load_library(include_overlay=False, include_custom=False))
    d.add("PAPER_2pt/circuits/LCR/RES1", (0, 0), id="R")
    d.add("PAPER_2pt/circuits/quantum/JJ1", (200, 0), rotation=90, id="J")
    parts = {i.instance_id: i for i in d.scene.items() if isinstance(i, ComponentItem)}
    r_id = next(k for k, v in parts.items() if "RES1" in v.library_key)
    j_id = next(k for k, v in parts.items() if "JJ1" in v.library_key)
    change_label(parts[r_id], "value", shown=True, text="1 kΩ", offset_x=3.0)
    change_label(parts[j_id], "name", shown=True, knockout=True)

    assert convert_diagram(d.scene, "SLIDES_3pt")[0] == 2
    now = {i.instance_id: i for i in d.scene.items() if isinstance(i, ComponentItem)}
    assert now[r_id].library_key.startswith("SLIDES_3pt/")
    assert now[r_id].label_state("value") == LabelState(
        shown=True, text="1 kΩ", offset_x=3.0)
    assert now[r_id].labels["value"].isVisible()
    assert now[j_id].label_state("name") == LabelState(shown=True, knockout=True)

    convert_diagram(d.scene, "PAPER_2pt")
    back = {i.instance_id: i for i in d.scene.items() if isinstance(i, ComponentItem)}
    assert back[r_id].label_state("value").text == "1 kΩ"


def test_every_twin_pair_declares_the_same_label_slots():
    from diagrammer.svglint.twins import check_twins
    bad = [tf for tf in check_twins(COMPONENTS)
           if tf.finding.check_id == "twin-label-slots"]
    assert bad == []


def test_twin_check_flags_a_missing_slot(tmp_path):
    from diagrammer.svglint.twins import check_twins
    no_value = SLOTS_SVG.replace(
        '<text id="label:value" x="6" y="50" data-dir="LEFT" data-stretch="center">50 Ω</text>', "")
    assert no_value != SLOTS_SVG
    for lib, text in (("PAPER_2pt", SLOTS_SVG), ("SLIDES_3pt", no_value)):
        p = tmp_path / lib / "X.svg"
        p.parent.mkdir()
        p.write_text(text, encoding="utf-8")
    ids = [tf.finding.check_id for tf in check_twins(tmp_path)]
    assert "twin-label-slots" in ids


def test_generated_label_slots_are_up_to_date():
    """tools/gen_labels.py owns the twins' labels layers."""
    import importlib.util
    root = COMPONENTS.parent.parent.parent
    spec = importlib.util.spec_from_file_location("gen_labels", root / "tools/gen_labels.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    stale = []
    for lib in mod.LIBRARIES:
        for path in sorted((COMPONENTS / lib).rglob("*.svg")):
            text = path.read_text(encoding="utf-8")
            if mod.rewrite(text, mod.slots_for(path)) != text:
                stale.append(path.name)
    assert stale == []


def test_hidden_labels_do_not_pad_the_export_bounds(scene):
    item = _place(scene)
    bare = scene.itemsBoundingRect()
    assert bare == item.sceneBoundingRect()
    change_label(item, "value", shown=True)       # "50 Ω", left of the body
    assert scene.itemsBoundingRect().left() < bare.left()
    scene.undo_stack.undo()
    assert scene.itemsBoundingRect() == bare


# -- Label size: per-library default, per-label override -------------------

@pytest.mark.parametrize("lib, size", [("PAPER_2pt", 10.0), ("SLIDES_3pt", 14.0)])
def test_generated_slots_carry_the_library_label_size(scene, lib, size):
    item = _place(scene, COMPONENTS / lib / "circuits/LCR/RES1.svg")
    for label in item.labels.values():
        assert label.default_size == size
        assert scene_size(label.font()) == size


def test_size_override_is_undoable_and_round_trips(scene, tmp_path):
    item = _place(scene)
    label = item.labels["value"]
    before = label._text_rect().height()
    change_label(item, "value", title="Label Size", shown=True, size=18.0)
    assert label.size == 18.0
    assert scene_size(label.font()) == 18.0
    assert label._text_rect().height() > before

    out = tmp_path / "size.dgm"
    DiagramSerializer.save(scene, out)
    data = json.loads(out.read_text())
    assert data["components"][0]["labels"]["value"]["size"] == 18.0
    fresh = DiagramScene(library=ComponentLibrary())
    DiagramSerializer.load(fresh, out)
    [loaded] = [i for i in fresh.items() if isinstance(i, ComponentItem)]
    assert scene_size(loaded.labels["value"].font()) == 18.0

    scene.undo_stack.undo()
    assert label.size == label.default_size == 10.0
    assert scene_size(label.font()) == 10.0


def test_default_size_is_not_written_to_the_file():
    assert "size" not in LabelState(shown=True).to_dict()
    assert LabelState.from_dict({"shown": True}).size is None


# -- Label rotation ----------------------------------------------------------

@pytest.mark.parametrize("part_rotation", [0, 90])
def test_rotated_label_reads_bottom_to_top_and_stays_clear(scene, part_rotation):
    item = _place(scene)
    item.rotate_by(part_rotation)
    change_label(item, "name", shown=True, rotation=90.0)
    label = item.labels["name"]
    t = label.sceneTransform()
    # Text x axis points up the page, whatever the part's own rotation.
    assert t.m11() == pytest.approx(0, abs=1e-9)
    assert t.m12() == pytest.approx(-1)
    assert not _scene_rect(label).intersects(_body(item))
    scene.undo_stack.undo()
    assert label.sceneTransform().m11() == pytest.approx(1)


def test_centred_label_rotates_about_its_anchor(scene):
    item = _place(scene, PROCESS)
    change_label(item, "title", shown=True)
    label = item.labels["title"]
    before = _scene_rect(label).center()
    change_label(item, "title", rotation=90.0)
    after = _scene_rect(label)
    assert after.center().x() == pytest.approx(before.x(), abs=0.5)
    assert after.center().y() == pytest.approx(before.y(), abs=0.5)
    assert after.height() > after.width()


def test_rotation_round_trips_and_is_omitted_when_zero():
    assert "rotation" not in LabelState(shown=True).to_dict()
    st = LabelState(shown=True, rotation=270.0)
    assert LabelState.from_dict(st.to_dict()) == st
    assert LabelState.from_dict({"rotation": 450}).rotation == 90.0


def test_blank_filter_box_labels_its_middle(scene):
    path = COMPONENTS / "PAPER_2pt/circuits/µwave/filters/FILTER_BLANK0.svg"
    item = _place(scene, path)
    change_label(item, "name", shown=True)
    box = item.mapRectToScene(QRectF(0, 0, item.component_def.width,
                                     item.component_def.height))
    c = _scene_rect(item.labels["name"]).center()
    assert c.x() == pytest.approx(box.center().x(), abs=1.0)
    assert c.y() == pytest.approx(box.center().y(), abs=1.0)


def test_justify_from_the_panel_and_the_context_menu(win):
    """Multi-line labels: the Properties combo and the label's right-click
    menu both set the per-label justification (test_multiline_labels.py)."""
    from PySide6.QtWidgets import QApplication, QComboBox, QMenu

    item = _place(win._scene)
    change_label(item, "name", shown=True, text="a\nbb")
    item.setSelected(True)
    QApplication.processEvents()
    combos = [c for c in win.findChildren(QComboBox) if c.findText("Centre") >= 0]
    assert combos, "justify combo not found"
    combos[0].setCurrentIndex(combos[0].findText("Centre"))
    assert item.labels["name"].alignment == "center"
    menu = QMenu()
    win._view._add_label_actions(menu, item, item.labels["name"])
    sub = [m for m in menu.findChildren(QMenu) if m.title() == "Justify Label Lines"][0]
    acts = {a.text(): a for a in sub.actions()}
    assert acts["Centre"].isChecked()
    acts["Right"].trigger()
    assert item.labels["name"].alignment == "right"


@pytest.mark.parametrize("lib, name_size, value_size",
                         [("PAPER_2pt", 24.0, 16.0), ("SLIDES_3pt", 26.0, 18.0)])
def test_port_name_sits_in_its_box_and_value_outside_smaller(lib, name_size, value_size):
    """The port pentagon reads its name inside the box; the value (e.g. its
    impedance) is secondary, so it sits outside beside the box, smaller."""
    cdef = ComponentDef.from_svg(COMPONENTS / lib / "circuits/terminals/port_blank.svg")
    slots = {s.name: s for s in cdef.labels}
    name, value = slots["name"], slots["value"]
    # The box is x 9.75..50.25, y 0..42.3; the point runs on to y 59.
    assert 9.75 < name.x < 50.25 and 0 < name.y < 42.3
    assert name.direction == "center" and name.font_size == name_size
    assert value.x > 50.25 and value.direction == "right"
    assert value.y == name.y and value.font_size == value_size


# -- Label font: per-library default, per-label override -------------------

def test_font_override_is_undoable_and_round_trips(scene, tmp_path):
    item = _place(scene)
    label = item.labels["value"]
    default = label.default_family
    other = "Courier New" if default != "Courier New" else "Menlo"
    change_label(item, "value", title="Label Font", shown=True, font=other)
    assert label.font_family == other
    assert label.font().family() == QFont(other).family()

    out = tmp_path / "font.dgm"
    DiagramSerializer.save(scene, out)
    assert json.loads(out.read_text())["components"][0]["labels"]["value"]["font"] == other
    s2 = DiagramScene(library=ComponentLibrary())
    DiagramSerializer.load(s2, out)
    loaded = next(i for i in s2.items() if isinstance(i, ComponentItem))
    assert loaded.labels["value"].font_family == other

    scene.undo_stack.undo()
    assert label.state.font is None
    assert label.font_family == default
    assert label.font().family() == QFont(default).family()


def test_generator_emits_a_library_font(monkeypatch):
    import importlib.util
    root = COMPONENTS.parent.parent.parent
    spec = importlib.util.spec_from_file_location("gen_labels", root / "tools/gen_labels.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    monkeypatch.setitem(mod.LABEL_FONT, "PAPER_2pt", "Helvetica")
    block = mod.slots_for(RES1)
    assert 'font-family="Helvetica"' in block
    svg = RES1.read_text(encoding="utf-8")
    cdef = ComponentDef.from_svg_text(mod.rewrite(svg, block), path=RES1)
    assert cdef.labels and all(s.font_family == "Helvetica" for s in cdef.labels)
