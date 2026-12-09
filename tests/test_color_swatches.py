"""The swatch popup that Edit Part uses instead of a modal colour dialog."""

from __future__ import annotations

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QPushButton, QWidget


@pytest.fixture(autouse=True)
def _fresh_recent(monkeypatch):
    from diagrammer.panels import color_swatches
    monkeypatch.setattr(color_swatches, "_recent", [])


@pytest.fixture
def anchor(_ensure_qapp):
    w = QWidget()
    w.resize(80, 30)
    w.show()
    QApplication.processEvents()
    yield w
    w.close()


def test_swatch_click_picks_closes_and_is_remembered(anchor):
    from diagrammer.panels import color_swatches

    got = []
    popup = color_swatches.pick_color(anchor, QColor("#000000"), got.append)
    closed = []
    popup.destroyed.connect(lambda: closed.append(True))
    red = next(b for b in popup.swatch_buttons() if b.property("swatch") == "#d62728")
    QTest.mouseClick(red, Qt.MouseButton.LeftButton)
    QApplication.processEvents()
    QApplication.sendPostedEvents(None, 0)
    assert [c.name() for c in got] == ["#d62728"]
    assert closed
    assert color_swatches.recent_colors() == ["#d62728"]


def test_recent_row_appears_most_recent_first_without_duplicates(anchor):
    from diagrammer.panels import color_swatches

    for name in ("#111111", "#222222", "#111111"):
        color_swatches.remember(QColor(name))
    assert color_swatches.recent_colors() == ["#111111", "#222222"]
    popup = color_swatches.pick_color(anchor, None, lambda c: None)
    names = [b.property("swatch") for b in popup.swatch_buttons()]
    assert names[-2:] == ["#111111", "#222222"]
    assert len(names) == len(color_swatches.PALETTE) + 2
    popup.close()


def test_recent_row_is_capped(anchor):
    from diagrammer.panels import color_swatches

    for i in range(20):
        color_swatches.remember(QColor(i, i, i))
    assert len(color_swatches.recent_colors()) == color_swatches.MAX_RECENT


def test_custom_opens_qt_dialog_not_the_native_panel(anchor, monkeypatch):
    from PySide6.QtWidgets import QColorDialog

    from diagrammer.panels import color_swatches

    seen = {}

    def fake_get(initial, parent, title, options):
        seen["options"] = options
        return QColor("#123456")

    monkeypatch.setattr(QColorDialog, "getColor", staticmethod(fake_get))
    got = []
    popup = color_swatches.pick_color(anchor, QColor("#000000"), got.append)
    custom = next(b for b in popup.findChildren(QPushButton) if b.text() == "Custom…")
    QTest.mouseClick(custom, Qt.MouseButton.LeftButton)
    for _ in range(3):
        QApplication.processEvents()
    assert [c.name() for c in got] == ["#123456"]
    assert seen["options"] & QColorDialog.ColorDialogOption.DontUseNativeDialog


def test_diagram_colors_most_used_first_skipping_palette_and_transparent(_ensure_qapp):
    from PySide6.QtWidgets import QGraphicsScene

    from diagrammer.items.shape_item import RectangleItem
    from diagrammer.panels.color_swatches import diagram_colors

    scene = QGraphicsScene()
    for stroke, fill in (("#336699", "#abcdef"), ("#336699", "#000000"),
                         ("#1f77b4", QColor(0, 0, 0, 0))):
        r = RectangleItem(width=10, height=10)
        r.stroke_color = QColor(stroke)
        r.fill_color = QColor(fill) if isinstance(fill, str) else fill
        scene.addItem(r)
    # #1f77b4 and #000000 are palette colours; the transparent fill is unset.
    assert diagram_colors(scene) == ["#336699", "#abcdef"]
    assert diagram_colors(None) == []


def test_popup_shows_the_diagram_row(anchor):
    from diagrammer.panels.color_swatches import ColorSwatchPopup, PALETTE

    popup = ColorSwatchPopup(None, anchor, in_diagram=["#336699"])
    names = [b.property("swatch") for b in popup.swatch_buttons()]
    assert names == list(PALETTE) + ["#336699"]
    popup.close()
