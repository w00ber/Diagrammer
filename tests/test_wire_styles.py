"""Wire-style presets (modes phase 2). See src/diagrammer/modes/wire_styles.py,
src/diagrammer/commands/wire_style_command.py and docs/modes.md."""

from __future__ import annotations

import dataclasses
import json

import pytest

from diagrammer.modes import ManifestError, builtin_modes, mode_from_data
from diagrammer.modes.profile import DocumentProfile
from diagrammer.modes.wire_styles import (
    DASH_PATTERNS,
    context_mode,
    default_key,
    document_overrides,
    pattern_name,
    resolve,
    styles_for,
    with_style_edit,
)

PAPER = DocumentProfile(mode="circuits", presentation="paper")
SLIDES = DocumentProfile(mode="circuits", presentation="slides")
CRYO = DocumentProfile(mode="cryo_wiring", presentation="wiring")
PAPER_CAP = "PAPER_2pt/circuits/LCR/CAP1"


def _mode(styles=None, **pres_extra) -> dict:
    return {"id": "m", "wire_styles": styles or {},
            "presentations": {"a": {"libraries": {"L1": None},
                                    **pres_extra},
                              "b": {"libraries": {"L2": None}}}}


# --------------------------------------------------------------------------
# Manifests (no Qt)
# --------------------------------------------------------------------------

def test_shipped_styles():
    ids = [k for k, _s in styles_for("circuits", PAPER, builtin_modes())]
    assert ids == ["circuits/solid", "circuits/dashed", "circuits/long_dash",
                   "circuits/dash_dot", "circuits/dotted"]
    solid = resolve("circuits/solid", PAPER, builtin_modes())
    # The default sets nothing: new wires draw exactly as before styles.
    assert solid.default and solid.to_data() == {"name": "Solid"}
    assert default_key("circuits", PAPER, builtin_modes()) == "circuits/solid"


def test_a_mode_without_styles_offers_opens_under_its_own_id():
    keys = [k for k, _s in styles_for("cryo_wiring", CRYO, builtin_modes())]
    assert keys[:2] == ["cryo_wiring/solid", "cryo_wiring/dashed"]
    assert resolve("cryo_wiring/dashed", CRYO, builtin_modes()).dash == (3, 2)


def test_the_property_panel_patterns_match_the_shipped_styles():
    shipped = {s.name: s.dash for s in
               next(m for m in builtin_modes() if m.id == "circuits").wire_styles}
    assert dict(DASH_PATTERNS) == shipped
    assert pattern_name([3, 2]) == "Dashed" and pattern_name([5, 5]) is None


@pytest.mark.parametrize("bad", [
    {"x": {"routing": "diagonal"}},
    {"x": {"color": "red"}},
    {"x": {"dash": [0, 0]}},
    {"x": {"dash": [-1, 2]}},
    {"x": {"width": 0}},
    {"x": {"default": True}, "y": {"default": True}},
])
def test_bad_styles_are_refused(bad):
    with pytest.raises(ManifestError):
        mode_from_data(_mode(bad))


def test_a_presentation_may_only_override_its_modes_styles():
    with pytest.raises(ManifestError):
        mode_from_data(_mode({"x": {}}, wire_styles={"nope": {"width": 3}}))


def test_resolving_presentation_then_document():
    m = mode_from_data(_mode({"heavy": {"name": "Heavy", "width_scale": 1.5}},
                             wire_styles={"heavy": {"width": 4}}))
    a = DocumentProfile(mode="m", presentation="a")
    b = DocumentProfile(mode="m", presentation="b")
    assert resolve("m/heavy", a, [m]).width == 4          # a's override
    assert resolve("m/heavy", b, [m]).width is None       # the mode's
    assert resolve("m/heavy", b, [m]).width_scale == 1.5
    edited = with_style_edit(b, "m/heavy", dataclasses.replace(
        resolve("m/heavy", b, [m]), color="#c00000"), [m])
    assert document_overrides(edited) == {"m/heavy": {"color": "#c00000"}}
    assert resolve("m/heavy", edited, [m]).color == "#c00000"
    # Back to the mode's: nothing stored.
    assert with_style_edit(edited, "m/heavy", None, [m]) == b
    assert resolve("m/nope", b, [m]) is None
    assert resolve("garbage", b, [m]) is None


def test_document_edits_round_trip_and_clear_fields():
    base = resolve("circuits/dashed", PAPER, builtin_modes())
    solidified = with_style_edit(PAPER, "circuits/dashed",
                                 dataclasses.replace(base, dash=()),
                                 builtin_modes())
    assert resolve("circuits/dashed", solidified, builtin_modes()).dash == ()
    data = solidified.to_data()
    assert data["wire_styles"] == {"circuits/dashed": {"dash": []}}
    again = DocumentProfile.from_data(json.loads(json.dumps(data)))
    assert again == solidified


def test_junk_document_edits_are_dropped():
    prof = DocumentProfile.from_data({"mode": "circuits", "wire_styles": {
        "nokey": {"color": "#ff0000"}, "circuits/dashed": {"bogus": 1},
        "circuits/dotted": "red"}})
    assert prof.wire_styles == ()


def test_context_mode():
    modes = builtin_modes()
    # The start part decides; a junction (None) or a shared library defers.
    assert context_mode(["CRYO_WIRING_6pt", "PAPER_2pt"], PAPER, modes) == "cryo_wiring"
    assert context_mode([None, "PAPER_2pt"], CRYO, modes) == "circuits"
    assert context_mode(["FLAIR", None], CRYO, modes) == "cryo_wiring"
    assert context_mode(["My_Parts"], None, modes) == "open"


def test_dash_pen_pattern_keeps_the_visible_lengths():
    from diagrammer.items.connection_item import dash_pen_pattern
    assert dash_pen_pattern(()) == []
    # Round caps add half a width at each end of a dash.
    assert dash_pen_pattern((3, 2)) == [2.0, 3.0]
    assert dash_pen_pattern((0, 2.5))[0] == pytest.approx(1e-3)
    assert dash_pen_pattern((4,)) == [3.0, 5.0]      # odd repeats, as SVG


# --------------------------------------------------------------------------
# On the canvas (headless)
# --------------------------------------------------------------------------

@pytest.fixture
def d(isolate_app_settings):
    from diagrammer.headless import Diagram, load_library
    lib = load_library(include_overlay=False, include_custom=False)
    dg = Diagram(library=lib)
    dg.set_mode("circuits", "paper")
    dg.add(PAPER_CAP, (0, 0), rotation=90, id="A")
    dg.add(PAPER_CAP, (300, 40), rotation=90, id="B")
    return dg


def _conn(d, wid):
    return d._items[wid]


def test_a_new_wire_is_tagged_and_looks_as_before(d):
    w = _conn(d, d.connect("A", "bottom", "B", "top"))
    assert w.wire_style == "circuits/solid"
    assert w.dash == () and w.line_width == 2.0
    assert not w.style_deliberate


def test_connect_with_a_style(d):
    w = _conn(d, d.connect("A", "bottom", "B", "top", style="dashed"))
    assert (w.wire_style, w.dash, w.line_width) == ("circuits/dashed", (3, 2), 2.0)
    with pytest.raises(Exception, match="unknown wire style"):
        d.connect("A", "bottom", "B", "top", style="wiggly")


def test_apply_is_one_undo_step(d):
    from diagrammer.commands.wire_style_command import apply_wire_style
    w = _conn(d, d.connect("A", "bottom", "B", "top"))
    n = d.undo_stack.count()
    assert apply_wire_style(d.scene, [w], "circuits/dotted")
    assert w.dash == (0, 2.5) and w.wire_style == "circuits/dotted"
    assert d.undo_stack.count() == n + 1
    d.undo_stack.undo()
    assert w.dash == () and w.wire_style == "circuits/solid"
    assert not apply_wire_style(d.scene, [w], "circuits/solid")  # no-op


def test_saved_and_loaded(d, tmp_path):
    d.connect("A", "bottom", "B", "top", style="long_dash")
    path = d.save(tmp_path / "s.dgm")
    data = json.loads(path.read_text())
    (cd,) = data["connections"]
    assert cd["dash"] == [6, 3] and cd["wire_style"] == "circuits/long_dash"
    d.load(path)
    (w,) = [i for i in d.scene.items() if hasattr(i, "wire_style")]
    assert (w.dash, w.wire_style) == ((6, 3), "circuits/long_dash")


def test_an_old_file_opens_unchanged(d, tmp_path):
    d.connect("A", "bottom", "B", "top")
    path = d.save(tmp_path / "old.dgm")
    data = json.loads(path.read_text())
    for cd in data["connections"]:
        cd.pop("wire_style", None)
        cd["line_color"] = "#123456"
        cd["line_width"] = 5
    data["version"] = "2.6"
    path.write_text(json.dumps(data))
    d.load(path)
    (w,) = [i for i in d.scene.items() if hasattr(i, "wire_style")]
    assert w.wire_style is None and w.dash == ()
    assert (w.line_width, w.line_color.name()) == (5, "#123456")


def test_editing_a_document_style_restyles_its_wires(d):
    from diagrammer.commands.wire_style_command import edit_document_styles
    from diagrammer.panels.settings_dialog import app_settings
    tagged = _conn(d, d.connect("A", "bottom", "B", "top", style="dashed"))
    custom = _conn(d, d.connect("A", "top", "B", "bottom", style="dashed"))
    custom.corner_radius = 9.0                     # hand-edited earlier
    prof = d.scene.profile
    st = resolve("circuits/dashed", prof)
    new = with_style_edit(prof, "circuits/dashed",
                          dataclasses.replace(st, color="#c00000", width=4.0))
    assert edit_document_styles(d.scene, new)
    assert tagged.line_color.name() == "#c00000" and tagged.line_width == 4
    assert tagged.style_deliberate                 # not the leads' width
    assert custom.line_color.name() == app_settings.default_line_color.name()
    d.undo_stack.undo()                            # one step for both
    assert d.scene.profile == prof
    assert tagged.line_width == 2 and not tagged.style_deliberate


def test_splitting_a_wire_keeps_its_style(d):
    from diagrammer.items.connection_item import ConnectionItem
    w = _conn(d, d.connect("A", "bottom", "B", "top", style="dash_dot"))
    pts = w.all_points()
    d.node(((pts[0].x() + pts[1].x()) / 2, pts[0].y()), id="N")
    d.scene.split_connection_at_junction(w, d._items["N"])
    halves = [i for i in d.scene.items() if isinstance(i, ConnectionItem)
              and i.scene() is d.scene and i is not w]
    assert len(halves) == 2
    assert all(h.wire_style == "circuits/dash_dot"
               and h.dash == (6, 2, 1, 2) for h in halves)


def test_compound_svg_export_writes_the_dasharray(d):
    import xml.etree.ElementTree as ET

    from diagrammer.io.compound_export import _render_connection
    w = _conn(d, d.connect("A", "bottom", "B", "top", style="dashed"))
    root = ET.Element("g")
    _render_connection(root, w, 0, 0)
    assert root[0].get("stroke-dasharray") == "4,6"   # 2 pt: 6 visible, 4 gap


def test_summary_and_style_list(d):
    d.connect("A", "bottom", "B", "top", style="dotted")
    (wire,) = d.summary()["wires"]
    assert wire["style"] == "circuits/dotted" and wire["dash"] == [0, 2.5]
    keys = [s["key"] for s in d.wire_styles("circuits")]
    assert "circuits/dotted" in keys


# --------------------------------------------------------------------------
# The properties panel
# --------------------------------------------------------------------------

def test_a_hand_edit_marks_the_style_modified(d):
    from diagrammer.commands.wire_style_command import (
        apply_wire_style,
        style_state,
    )
    from diagrammer.panels.properties_panel import PropertiesPanel
    w = _conn(d, d.connect("A", "bottom", "B", "top", style="dashed"))
    assert style_state(d.scene, w)[1] is False
    panel = PropertiesPanel()
    panel._scene = d.scene
    panel._push_style(w, "line_width", w.line_width, 3.0)
    assert w.wire_style == "circuits/dashed" and w.line_width == 3.0
    assert style_state(d.scene, w)[1] is True
    # Picking the style again drops the change.
    assert apply_wire_style(d.scene, [w], "circuits/dashed")
    assert w.line_width == 2.0 and style_state(d.scene, w)[1] is False
    panel.deleteLater()


def _panel_for(d, w):
    from PySide6.QtWidgets import QApplication

    from diagrammer.panels.properties_panel import PropertiesPanel
    d.scene.clearSelection()
    w.setSelected(True)
    panel = PropertiesPanel()
    panel.show()
    panel.update_for_selection(d.scene)
    QApplication.processEvents()
    return panel


def test_the_panel_shows_a_modified_style_with_a_star(d):
    w = _conn(d, d.connect("A", "bottom", "B", "top", style="dashed"))
    panel = _panel_for(d, w)
    ui = panel._style_ui
    assert ui["combo"].currentText() == "Dashed"
    assert not ui["note"].isVisible()
    panel._push_wire_style(w, "line_color", __import__(
        "PySide6.QtGui", fromlist=["QColor"]).QColor("#990000"))
    assert ui["combo"].currentText() == "Dashed*"
    assert ui["note"].isVisible() and "Not saved" in ui["note"].text()
    # The Regularize note about the leads stays out of it.
    assert not panel._wire_note.isVisible()
    panel.hide()
    panel.deleteLater()


def _answer(monkeypatch, name="", yes=True):
    from PySide6.QtWidgets import QInputDialog, QMessageBox
    monkeypatch.setattr(QInputDialog, "getText",
                        staticmethod(lambda *a, **k: (name, True)))
    monkeypatch.setattr(QMessageBox, "question", staticmethod(
        lambda *a, **k: QMessageBox.StandardButton.Yes if yes
        else QMessageBox.StandardButton.No))


def test_save_style_as_a_new_one(d, monkeypatch, isolate_app_settings):
    from PySide6.QtGui import QColor

    from diagrammer.commands.wire_style_command import style_state
    w = _conn(d, d.connect("A", "bottom", "B", "top", style="dashed"))
    panel = _panel_for(d, w)
    panel._push_wire_style(w, "line_color", QColor("#990000"))
    panel._push_wire_style(w, "line_width", 3.0)
    _answer(monkeypatch, "Red bias")
    panel._save_style(w)
    assert w.wire_style == "circuits/red_bias"
    assert style_state(d.scene, w) [1] is False
    st = resolve("circuits/red_bias", d.scene.profile)
    assert (st.color, st.width_scale, st.dash) == ("#990000", 1.5, (3, 2))
    # Saved in the settings, offered to every diagram.
    assert "circuits/red_bias" in isolate_app_settings.user_wire_styles
    assert "circuits/red_bias" in [k for k, _s in styles_for("circuits", SLIDES)]
    # The shipped Dashed is untouched.
    assert resolve("circuits/dashed", d.scene.profile).color is None
    panel.hide()
    panel.deleteLater()


def test_saving_under_its_own_name_updates_the_style_and_its_wires(
        d, monkeypatch):
    from PySide6.QtGui import QColor
    w = _conn(d, d.connect("A", "bottom", "B", "top", style="dashed"))
    other = _conn(d, d.connect("A", "top", "B", "bottom", style="dashed"))
    panel = _panel_for(d, w)
    panel._push_wire_style(w, "line_color", QColor("#0000aa"))
    _answer(monkeypatch, "Dashed")
    panel._save_style(w)
    assert resolve("circuits/dashed", d.scene.profile).color == "#0000aa"
    assert other.line_color.name() == "#0000aa"       # it followed
    d.undo_stack.undo()                               # the re-style
    assert other.line_color.name() != "#0000aa"
    panel.hide()
    panel.deleteLater()


def test_delete_style_and_reset_to_factory(d, monkeypatch, isolate_app_settings):
    from diagrammer.panels.settings_dialog import SettingsDialog
    w = _conn(d, d.connect("A", "bottom", "B", "top", style="dotted"))
    panel = _panel_for(d, w)
    assert panel._style_ui["delete"].isEnabled()
    _answer(monkeypatch)
    panel._delete_style(w)
    assert "circuits/dotted" not in dict(styles_for("circuits", PAPER))
    assert w.dash == (0, 2.5)                         # keeps its look
    assert isolate_app_settings.user_wire_styles == {"circuits/dotted": None}
    dlg = SettingsDialog(isolate_app_settings)
    assert dlg._wire_styles_reset.isEnabled()
    dlg._reset_wire_styles()
    assert isolate_app_settings.user_wire_styles == {}
    assert "circuits/dotted" in dict(styles_for("circuits", PAPER))
    dlg.deleteLater()
    panel.hide()
    panel.deleteLater()


def test_the_default_style_cannot_be_deleted(d):
    w = _conn(d, d.connect("A", "bottom", "B", "top"))
    panel = _panel_for(d, w)
    assert not panel._style_ui["delete"].isEnabled()
    panel.hide()
    panel.deleteLater()


def test_right_click_wire_style_menu(d):
    from PySide6.QtWidgets import QMenu

    from diagrammer.canvas.view import DiagramView
    w = _conn(d, d.connect("A", "bottom", "B", "top"))
    view = DiagramView(d.scene)
    menu = QMenu()
    view._add_wire_style_menu(menu, w)
    (sub,) = [m for m in menu.findChildren(QMenu) if m.title() == "Wire Style"]
    names = [a.text() for a in sub.actions()]
    assert names[:2] == ["Solid", "Dashed"]
    assert sub.actions()[0].isChecked()
    sub.actions()[4].trigger()                         # Dotted
    assert w.wire_style == "circuits/dotted" and w.dash == (0, 2.5)
    menu.deleteLater()
    view.deleteLater()


def test_the_panel_offers_the_wires_mode(d):
    from PySide6.QtWidgets import QComboBox

    from diagrammer.panels.properties_panel import PropertiesPanel
    w = _conn(d, d.connect("A", "bottom", "B", "top"))
    d.scene.clearSelection()
    w.setSelected(True)
    panel = PropertiesPanel()
    panel.update_for_selection(d.scene)
    combos = panel.findChildren(QComboBox)
    style = next(c for c in combos if c.findData("circuits/dashed") >= 0)
    assert style.currentData() == "circuits/solid"
    style.activated.emit(style.findData("circuits/dashed"))
    assert w.wire_style == "circuits/dashed" and w.dash == (3, 2)
    panel.deleteLater()


def test_the_dialog_edits_this_documents_styles(d):
    from diagrammer.commands.wire_style_command import edit_document_styles
    from diagrammer.panels.wire_styles_dialog import WireStylesDialog
    w = _conn(d, d.connect("A", "bottom", "B", "top", style="dashed"))
    dlg = WireStylesDialog(d.scene)
    assert dlg._mode_combo.currentData() == "circuits"
    rows = [dlg._list.item(i).text() for i in range(dlg._list.count())]
    assert rows[:2] == ["Solid", "Dashed"]
    dlg._list.setCurrentRow(1)
    dlg._dash.setText("4, 1")
    dlg._store()
    dlg._dash.setText("4, -1")                      # refused, kept 4, 1
    dlg._store()
    assert dlg._error.text()
    prof = dlg.edited_profile()
    assert document_overrides(prof) == {"circuits/dashed": {"dash": [4, 1]}}
    assert edit_document_styles(d.scene, prof)
    assert w.dash == (4, 1)
    dlg._revert_style()
    assert dlg.edited_profile().wire_styles == ()
    dlg.deleteLater()


def test_picking_a_style_from_the_popup_does_not_crash(d):
    """The form is rebuilt after a pick; doing it inside the combo's own
    signal deleted the combo mid-emission and crashed the app."""
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication, QComboBox

    from diagrammer.panels.properties_panel import PropertiesPanel
    w = _conn(d, d.connect("A", "bottom", "B", "top"))
    d.scene.clearSelection()
    w.setSelected(True)
    panel = PropertiesPanel()
    panel.show()
    panel.update_for_selection(d.scene)
    QApplication.processEvents()
    for key in ("circuits/dashed", "circuits/dotted"):
        combo = next(c for c in panel.findChildren(QComboBox)
                     if c.findData(key) >= 0 and c.isVisible())
        combo.showPopup()
        combo.view().setCurrentIndex(combo.model().index(combo.findData(key), 0))
        QTest.keyClick(combo.view(), Qt.Key.Key_Return)
        QApplication.processEvents()   # the deferred rebuild
        QApplication.processEvents()   # its new widgets show
        assert w.wire_style == key
    panel.hide()
    panel.deleteLater()
