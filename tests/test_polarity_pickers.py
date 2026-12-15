"""Colour pickers work in displayed colours while the canvas is inverted.

What is stored stays canonical (as drawn on a white page); a picker shows the
colour as painted and stores its pre-image, so the colour you pick is the
colour you see. See ``utils/polarity.py`` and ``panels/color_swatches.py``.
"""

from __future__ import annotations

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QColorDialog, QLabel, QWidget

from diagrammer.utils import polarity as P


@pytest.fixture(autouse=True)
def _state(monkeypatch):
    from diagrammer.panels import color_swatches
    monkeypatch.setattr(color_swatches, "_recent", [])
    P.set_inverted(False)
    yield
    P.set_inverted(False)


@pytest.fixture
def anchor(_ensure_qapp):
    w = QWidget()
    w.resize(80, 30)
    w.show()
    QApplication.processEvents()
    yield w
    w.close()


def _click(popup, name):
    b = next(b for b in popup.swatch_buttons() if b.property("swatch") == name)
    QTest.mouseClick(b, Qt.MouseButton.LeftButton)
    QApplication.processEvents()
    QApplication.sendPostedEvents(None, 0)


def test_canonical_color_undoes_display_color_exactly() -> None:
    # Exhaustive over 8 bits per channel was checked once (0 misses of 16.7M);
    # a stride keeps the test fast.
    for r in range(0, 256, 5):
        for g in range(0, 256, 5):
            for b in range(0, 256, 5):
                c = QColor(r, g, b, 200)
                back = P.display_color(P.canonical_color(c, True), True)
                assert (back.red(), back.green(), back.blue(), back.alpha()) == (r, g, b, 200)


def test_normal_polarity_is_unchanged(anchor) -> None:
    from diagrammer.panels import color_swatches
    got = []
    popup = color_swatches.pick_color(anchor, QColor("#000000"), got.append)
    assert popup.findChild(QLabel, "invertedNote") is None
    _click(popup, "#000000")
    assert [c.name() for c in got] == ["#000000"]


def test_inverted_swatch_stores_the_pre_image_of_what_was_clicked(anchor) -> None:
    from diagrammer.panels import color_swatches
    P.set_inverted(True)
    got = []
    popup = color_swatches.pick_color(anchor, QColor("#000000"), got.append)
    assert popup.findChild(QLabel, "invertedNote") is not None
    _click(popup, "#000000")
    # Black on screen means white on the page.
    assert [c.name() for c in got] == ["#ffffff"]
    assert P.display_color(got[0]).name() == "#000000"
    # Recent remembers the stored colour, and shows it as painted.
    assert color_swatches.recent_colors() == ["#ffffff"]
    popup = color_swatches.pick_color(anchor, None, lambda c: None)
    names = [b.property("swatch") for b in popup.swatch_buttons()]
    assert names[-1] == "#000000"
    popup.close()


def test_diagram_row_shows_painted_colours_and_skips_palette_lookalikes(anchor) -> None:
    from diagrammer.panels.color_swatches import PALETTE_DARK, ColorSwatchPopup
    pale = QColor("#cce0ff")
    shown = P.display_color(pale, True).name()
    # #ffffff paints as #000000, which the dark palette already offers.
    popup = ColorSwatchPopup(None, anchor, in_diagram=["#ffffff", pale.name()],
                             inverted=True)
    names = [b.property("swatch") for b in popup.swatch_buttons()]
    assert names[len(PALETTE_DARK):] == [shown]
    popup.close()


def test_get_color_opens_on_the_painted_colour_and_returns_the_stored(monkeypatch) -> None:
    from diagrammer.panels import color_swatches
    seen = {}

    def fake(initial, parent, title, options=None):
        seen["initial"] = QColor(initial).name()
        seen["title"] = title
        return QColor("#202020")

    monkeypatch.setattr(QColorDialog, "getColor", staticmethod(fake))
    c = color_swatches.get_color(QColor("#ffffff"), None, "Stroke Color", inverted=True)
    assert seen["initial"] == "#000000"
    assert "inverted" in seen["title"]
    assert c.name() == P.canonical_color(QColor("#202020"), True).name() == "#dfdfdf"

    c = color_swatches.get_color(QColor("#ffffff"), None, "Stroke Color", inverted=False)
    assert seen["initial"] == "#ffffff" and seen["title"] == "Stroke Color"
    assert c.name() == "#202020"


def test_swatch_css_shows_the_painted_colour() -> None:
    from diagrammer.panels.color_swatches import swatch_css
    assert "#ffffff" in swatch_css(QColor("#ffffff"), False)
    assert "#000000" in swatch_css(QColor("#ffffff"), True)


def test_inverted_popup_offers_the_dark_palette(anchor) -> None:
    from diagrammer.panels import color_swatches as cs
    assert len(cs.PALETTE_DARK) == len(cs.PALETTE)
    P.set_inverted(True)
    popup = cs.pick_color(anchor, None, lambda c: None)
    names = [b.property("swatch") for b in popup.swatch_buttons()]
    assert names == list(cs.PALETTE_DARK)
    got = []
    popup.picked.connect(got.append)
    _click(popup, "#4da6ff")
    # Stored as the pre-image, painted as the bright blue that was clicked.
    assert P.display_color(got[0]).name() == "#4da6ff"
