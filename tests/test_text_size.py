"""Text is sized in scene units, so it matches the artwork at any screen DPI.

Qt converts font points at the screen's logical DPI: 72 on macOS, 96 on
Windows and Linux. Sized with a bare ``setPointSizeF``, a 12 pt label was 16
scene units tall on Windows. These tests run at whatever DPI the platform
reports (96 under the offscreen platform), which is the case that was broken.
"""

from __future__ import annotations

import pytest
from PySide6.QtCore import QByteArray, QPointF, QRectF
from PySide6.QtGui import QColor, QFont, QFontInfo, QImage, QPainter
from PySide6.QtSvg import QSvgRenderer

from diagrammer.utils.text_size import font_dpi, scene_size, set_scene_size

# CMU Serif is registered for the session by conftest, as the app does.


def _ink_rows(img: QImage) -> tuple[int, int]:
    rows = [y for y in range(img.height())
            if any(QColor(img.pixel(x, y)).red() < 128 for x in range(img.width()))]
    assert rows, "nothing was drawn"
    return rows[0], rows[-1]


def test_a_scene_size_is_that_many_pixels():
    f = QFont("CMU Serif")
    set_scene_size(f, 40)
    assert QFontInfo(f).pixelSize() == 40


@pytest.mark.parametrize("size", [12, 10.5, 7.25, 40])
def test_scene_size_round_trips(size):
    f = QFont("CMU Serif")
    set_scene_size(f, size)
    assert scene_size(f) == size


def test_annotation_font_size_round_trips():
    from diagrammer.items.annotation_item import AnnotationItem
    a = AnnotationItem("x")
    assert a.font_size == 12
    a.font_size = 10.5
    assert a.font_size == 10.5
    assert QFontInfo(a.font()).pixelSize() in (10, 11)


def _scene_with_text(size: float):
    from PySide6.QtWidgets import QGraphicsScene

    from diagrammer.items.annotation_item import AnnotationItem
    sc = QGraphicsScene()
    a = AnnotationItem("HHH")
    a.font_family = "CMU Serif"
    a.font_size = size
    a.setPos(QPointF(0, 0))
    sc.addItem(a)
    return sc


def test_svg_export_text_matches_the_canvas():
    """QSvgGenerator converts points at its own resolution; the exporter
    matches it to the screen so exported text is the size it is on screen."""
    from diagrammer.io.exporter import _render_svg_bytes
    sc = _scene_with_text(40)
    src = QRectF(0, 0, 200, 100)

    screen = QImage(200, 100, QImage.Format.Format_RGB32)
    screen.fill(0xFFFFFFFF)
    p = QPainter(screen)
    sc.render(p, QRectF(0, 0, 200, 100), src)
    p.end()

    data = _render_svg_bytes(sc, src)
    assert data
    svg = QImage(200, 100, QImage.Format.Format_RGB32)
    svg.fill(0xFFFFFFFF)
    p = QPainter(svg)
    QSvgRenderer(QByteArray(data)).render(p)
    p.end()

    top, bottom = _ink_rows(screen)
    cap = bottom - top + 1
    # CMU Serif's cap height is 0.683 em: 27 px for 40 pt text.
    assert cap == pytest.approx(0.683 * 40, abs=1.5)
    stop, sbottom = _ink_rows(svg)
    assert sbottom - stop + 1 == pytest.approx(cap, abs=1.5)


def test_svg_export_keeps_its_size_in_points():
    """Raising the generator's resolution must not shrink the page."""
    import re

    from diagrammer.io.exporter import _render_svg_bytes
    data = _render_svg_bytes(_scene_with_text(12), QRectF(0, 0, 144, 72))
    head = data.decode("utf-8", "replace")
    w = float(re.search(r'width="([\d.]+)mm"', head).group(1))
    assert w == pytest.approx(144 / 72 * 25.4, abs=0.2)
    assert font_dpi() > 0


def test_default_font_is_available():
    """STIX Two Text, the default label font, ships with the app: Windows
    has no copy of its own."""
    from PySide6.QtGui import QFontDatabase
    assert "STIX Two Text" in QFontDatabase.families()
    assert "CMU Serif" in QFontDatabase.families()


def test_matplotlib_finds_the_default_font():
    """Text around inline math is set by matplotlib, which has its own font
    list; without the bundled file it fell back to DejaVu Sans."""
    from matplotlib import font_manager

    from diagrammer.utils.bundled_fonts import register_matplotlib_fonts
    register_matplotlib_fonts()
    path = font_manager.findfont(
        font_manager.FontProperties(family="STIX Two Text"),
        fallback_to_default=False)
    assert "stix" in path.lower()
