"""Live label preview: text typed in the Properties panel shows on the canvas
as it is typed, and a math label edited on the canvas shows its rendering
below the edit box. Neither reaches the undo stack before the edit commits,
and a commit is one undo step."""
from __future__ import annotations

from pathlib import Path

import pytest
from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QImage, QKeyEvent, QPainter

from diagrammer.canvas.scene import DiagramScene
from diagrammer.commands.label_command import change_label
from diagrammer.items.component_item import ComponentItem
from diagrammer.models.component_def import ComponentDef
from diagrammer.models.library import ComponentLibrary

RES1 = (Path(__file__).resolve().parent.parent
        / "src/diagrammer/components/PAPER_2pt/circuits/LCR/RES1.svg")


@pytest.fixture
def scene():
    return DiagramScene(library=ComponentLibrary())


@pytest.fixture
def fake_math(monkeypatch):
    """Count math renders; render a tiny valid SVG so a preview exists."""
    import diagrammer.items.annotation_item as ann
    calls = []

    def fake(text, size, color, font_family="serif", align="center",
             math_font=None):
        calls.append(text)
        return (b'<svg xmlns="http://www.w3.org/2000/svg" width="20" '
                b'height="10" viewBox="0 0 20 10"><rect width="20" '
                b'height="10"/></svg>')

    monkeypatch.setattr(ann, "_render_latex_svg", fake)
    return calls


def _resistor(scene) -> ComponentItem:
    item = ComponentItem(ComponentDef.from_svg(RES1))
    scene.addItem(item)
    return item


def _panel_for(scene, item):
    from diagrammer.panels.multiline_field import MultilineField
    from diagrammer.panels.properties_panel import PropertiesPanel
    panel = PropertiesPanel()
    item.setSelected(True)
    panel.update_for_selection(scene)
    fields = panel.findChildren(MultilineField)
    names = list(item.labels)
    return panel, dict(zip(names, fields, strict=True))


def test_plain_text_shows_at_once_with_nothing_on_the_stack(scene):
    item = _resistor(scene)
    panel, fields = _panel_for(scene, item)
    label = item.labels["name"]
    assert not label.isVisible()
    fields["name"].setPlainText("R12")
    # Shown on the canvas, even though the slot was off ...
    assert label.toPlainText() == "R12"
    assert label.isVisible()
    # ... but not committed.
    assert label.text != "R12"
    assert not label.state.shown
    assert scene.undo_stack.count() == 0
    fields["name"].editingFinished.emit()
    assert label.text == "R12" and label.state.shown
    assert not label.is_previewing
    assert scene.undo_stack.count() == 1
    scene.undo_stack.undo()
    assert label.text == "R" and not label.state.shown
    assert not label.isVisible()
    panel.deleteLater()


def test_many_keystrokes_make_one_undo_step(scene):
    item = _resistor(scene)
    change_label(item, "name", shown=True)
    panel, fields = _panel_for(scene, item)
    base = scene.undo_stack.count()
    f = fields["name"]
    f.moveCursor(f.textCursor().MoveOperation.End)
    for ch in "load":
        f.insertPlainText(ch)
    assert item.labels["name"].toPlainText().endswith("load")
    f.editingFinished.emit()
    assert scene.undo_stack.count() == base + 1
    assert scene.undo_stack.undoText() == "Edit Label"
    panel.deleteLater()


def test_math_is_debounced(scene, fake_math):
    item = _resistor(scene)
    change_label(item, "value", shown=True)
    panel, fields = _panel_for(scene, item)
    fake_math.clear()
    for text in ("$R", "$R_", "$R_1$"):
        fields["value"].setPlainText(text)
    assert fake_math == []                 # nothing rendered while typing
    assert panel._label_preview_timer.isActive()
    panel._label_preview_timer.stop()
    panel._flush_label_preview()
    assert fake_math and fake_math[-1] == "$R_1$"
    assert item.labels["value"].shown_text == "$R_1$"
    assert scene.undo_stack.count() == 1   # only the change_label above
    panel.deleteLater()


def test_reverting_or_reselecting_drops_the_preview(scene):
    item = _resistor(scene)
    change_label(item, "name", shown=True, text="R1")
    panel, fields = _panel_for(scene, item)
    label = item.labels["name"]
    fields["name"].setPlainText("R2")
    assert label.is_previewing
    fields["name"].setPlainText("R1")      # Escape puts the old text back
    assert not label.is_previewing
    fields["name"].setPlainText("R3")
    item.setSelected(False)
    panel.update_for_selection(scene)      # leaves an uncommitted edit
    assert not label.is_previewing
    assert label.toPlainText() == "R1"
    panel.deleteLater()


def test_canvas_edit_shows_math_below_the_edit_box(scene, fake_math):
    item = _resistor(scene)
    change_label(item, "value", shown=True, text="$R$")
    label = item.labels["value"]
    label.start_editing()
    plain = label.boundingRect()
    assert label._edit_renderer is not None    # the starting text's math
    cur = label.textCursor()
    cur.movePosition(cur.MoveOperation.End)
    label.setTextCursor(cur)
    label.keyPressEvent(QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_A,
                                  Qt.KeyboardModifier.NoModifier, "x"))
    assert label._edit_timer.isActive()        # debounced
    label._edit_timer.stop()
    label._update_edit_preview()
    assert fake_math[-1] == "$R$x"
    assert label.boundingRect().height() >= plain.height()
    img = QImage(200, 200, QImage.Format.Format_ARGB32)
    p = QPainter(img)
    scene.render(p)
    p.end()
    label.finish_editing(commit=False)
    assert label._edit_renderer is None
    assert label.text == "$R$"
