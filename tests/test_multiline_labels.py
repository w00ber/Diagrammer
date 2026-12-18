"""Multi-line component labels: Shift+Return breaks a line, Return commits,
and the lines line up on the side of the label that faces the part, for plain
text and math alike (help.md, *Component Labels*)."""
from __future__ import annotations

from pathlib import Path

import pytest
from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QImage, QKeyEvent, QPainter

from diagrammer.canvas.scene import DiagramScene
from diagrammer.commands.label_command import change_label
from diagrammer.items.component_item import ComponentItem
from diagrammer.items.label_item import line_alignment
from diagrammer.models.component_def import ComponentDef
from diagrammer.models.library import ComponentLibrary

RES1 = (Path(__file__).resolve().parent.parent
        / "src/diagrammer/components/PAPER_2pt/circuits/LCR/RES1.svg")
NO = Qt.KeyboardModifier.NoModifier
SHIFT = Qt.KeyboardModifier.ShiftModifier
CTRL = Qt.KeyboardModifier.ControlModifier


@pytest.fixture
def scene():
    return DiagramScene(library=ComponentLibrary())


def _resistor(scene) -> ComponentItem:
    """RES1 declares ``name`` to its right and ``value`` to its left."""
    item = ComponentItem(ComponentDef.from_svg(RES1))
    scene.addItem(item)
    return item


def _key(target, key, mods=NO, text=""):
    target.keyPressEvent(QKeyEvent(QEvent.Type.KeyPress, key, mods, text))


def _type(target, text):
    for ch in text:
        _key(target, Qt.Key.Key_A, NO, ch)


def _line_edges(label):
    """(left, right) of every laid-out line of the label's document."""
    out = []
    block = label.document().firstBlock()
    while block.isValid():
        lay = block.layout()
        for i in range(lay.lineCount()):
            line = lay.lineAt(i)
            x = lay.position().x() + line.naturalTextRect().x()
            out.append((round(x, 2), round(x + line.naturalTextWidth(), 2)))
        block = block.next()
    return out


# -- Keys -----------------------------------------------------------------

def test_shift_return_breaks_the_line_and_return_commits(scene):
    item = _resistor(scene)
    change_label(item, "name", shown=True)
    label = item.labels["name"]
    label.start_editing()
    _type(label, "R1")
    _key(label, Qt.Key.Key_Return, SHIFT, "\r")
    _type(label, "load")
    assert label.is_editing
    _key(label, Qt.Key.Key_Return, NO, "\r")
    assert not label.is_editing
    assert label.text == "R1\nload"
    assert scene.undo_stack.undoText() == "Edit Label"
    scene.undo_stack.undo()
    assert label.text == "R"


def test_ctrl_return_commits_too_and_a_trailing_break_is_dropped(scene):
    item = _resistor(scene)
    change_label(item, "name", shown=True)
    label = item.labels["name"]
    label.start_editing()
    _type(label, "R1")
    _key(label, Qt.Key.Key_Return, SHIFT, "\r")
    _key(label, Qt.Key.Key_Return, CTRL, "\r")
    assert not label.is_editing
    assert label.text == "R1"


def test_ctrl_return_commits_an_annotation_and_return_breaks_its_line(scene):
    from diagrammer.items.annotation_item import AnnotationItem
    note = AnnotationItem("a")
    scene.addItem(note)
    note.start_editing()
    _key(note, Qt.Key.Key_Return, NO, "\r")
    assert note._editing
    _key(note, Qt.Key.Key_Return, CTRL, "\r")
    assert not note._editing


# -- Alignment --------------------------------------------------------------

@pytest.mark.parametrize("direction, rotation, expected", [
    ((1, 0), 0, "left"),
    ((-1, 0), 0, "right"),
    ((0, 1), 0, "center"),
    ((0, -1), 0, "center"),
    ((0, 0), 0, "center"),
    ((1, 0), 180, "right"),
    ((1, 0), 90, "center"),
    ((0, 1), 90, "right"),
])
def test_line_alignment_faces_the_part(direction, rotation, expected):
    assert line_alignment(direction, rotation) == expected


def test_plain_lines_line_up_on_the_side_facing_the_part(scene):
    item = _resistor(scene)
    change_label(item, "name", shown=True, text="R1\nload resistor")
    change_label(item, "value", shown=True, text="50 ohm\n1 W")
    name, value = item.labels["name"], item.labels["value"]
    assert name.alignment == "left" and value.alignment == "right"
    lefts = [e[0] for e in _line_edges(name)]
    rights = [e[1] for e in _line_edges(value)]
    # Exact on macOS. With hinted glyph advances (FreeType, DirectWrite) Qt
    # places an aligned line on a whole pixel and its reported width can be
    # a pixel off, so a line may end 1 unit from its neighbour. Lines that
    # did not line up at all would be apart by most of a word.
    assert max(lefts) - min(lefts) <= 1.01, _line_edges(name)
    assert max(rights) - min(rights) <= 1.01, _line_edges(value)


def test_alignment_follows_the_part_when_it_turns(scene):
    item = _resistor(scene)
    change_label(item, "name", shown=True, text="R1\nload")
    item.rotate_by(180)
    for lbl in item.labels.values():
        lbl.refresh()
    # Upright: the name now sits to the part's left on the page.
    assert item.labels["name"].alignment == "right"


def test_math_is_rendered_with_the_same_alignment(scene, monkeypatch):
    import diagrammer.items.annotation_item as ann
    seen = []

    def fake(text, size, color, font_family="serif", align="center",
             math_font=None):
        seen.append(align)
        return None

    monkeypatch.setattr(ann, "_render_latex_svg", fake)
    item = _resistor(scene)
    change_label(item, "value", shown=True, text="$R$\n$50\\,\\Omega$")
    assert seen and seen[-1] == "right"


def test_editing_paints_without_error(scene):
    item = _resistor(scene)
    change_label(item, "name", shown=True, text="R1\nload")
    item.labels["name"].start_editing()
    img = QImage(200, 200, QImage.Format.Format_ARGB32)
    p = QPainter(img)
    scene.render(p)
    p.end()
    item.labels["name"].finish_editing(commit=False)


# -- Properties field --------------------------------------------------------

def test_multiline_field_keys_and_height(_ensure_qapp):
    from diagrammer.panels.multiline_field import MultilineField
    f = MultilineField("R")
    one_line = f.height()
    done = []
    f.editingFinished.connect(lambda: done.append(f.text()))
    f.moveCursor(f.textCursor().MoveOperation.End)
    _key(f, Qt.Key.Key_Return, SHIFT, "\r")
    f.insertPlainText("load")
    assert f.text() == "R\nload"
    assert f.height() > one_line
    _key(f, Qt.Key.Key_Return, NO, "\r")
    assert done == ["R\nload"]
    f.insertPlainText(" x")
    _key(f, Qt.Key.Key_Escape, NO)
    assert f.text() == "R\nload"


# -- Justify override ----------------------------------------------------------

def test_justify_overrides_the_automatic_alignment_and_undoes(scene):
    item = _resistor(scene)
    change_label(item, "name", shown=True, text="R1\nload resistor")
    name = item.labels["name"]
    assert name.alignment == "left"
    change_label(item, "name", "Justify Label", justify="right")
    assert name.alignment == "right"
    rights = {e[1] for e in _line_edges(name)}
    assert len(rights) == 1, _line_edges(name)
    # An explicit choice survives turning the part.
    item.rotate_by(180)
    name.refresh()
    assert name.alignment == "right"
    scene.undo_stack.undo()
    name.refresh()
    assert name.alignment == "right"      # automatic again: now facing left
    item.rotate_by(180)
    name.refresh()
    assert name.alignment == "left"


def test_justify_round_trips_and_is_omitted_when_automatic():
    from diagrammer.items.label_item import LabelState
    assert "justify" not in LabelState(shown=True).to_dict()
    st = LabelState(shown=True, justify="center")
    assert LabelState.from_dict(st.to_dict()) == st
    assert LabelState.from_dict({"shown": True, "justify": "sideways"}).justify is None


def test_properties_and_menu_offer_every_choice():
    from diagrammer.commands.label_command import JUSTIFY_ITEMS
    from diagrammer.items.label_item import JUSTIFY_CHOICES
    assert [v for _t, v in JUSTIFY_ITEMS] == [None, *JUSTIFY_CHOICES]
