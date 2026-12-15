"""Text sizes in scene units, the same on every platform.

A diagram is drawn in points: one scene unit is 1 pt, the artwork's line
weights and the label sizes are all in that unit, and a 12 pt label should be
12 scene units tall next to a part, whatever machine it is opened on.

``QFont.setPointSizeF`` does not give that. Qt turns a point size into pixels
at the primary screen's *logical* DPI, which is 72 on macOS (so 1 pt is one
scene unit and everything lines up) but 96 on Windows and Linux, where the same
call makes text 96/72 = 1.33 times too large against the artwork. That carries
into PNG and PDF export, which reuse the screen's text layout.

So every canvas font is sized through :func:`set_scene_size`, which asks Qt for
``pt * 72 / dpi`` points: exactly ``pt`` scene units at any DPI, and on macOS,
where the factor is 1, the same call as before. :func:`scene_size` reads it
back. SVG export is the one place that converts points on its own, at the
generator's resolution; :func:`font_dpi` is what to set that resolution to (see
``io/exporter.py``).

``setPixelSize`` would also be DPI-proof, but it takes an int, and label sizes
like 10.5 pt are allowed.
"""

from __future__ import annotations

from PySide6.QtGui import QFont, QGuiApplication

#: The DPI at which one point is one scene unit.
SCENE_DPI = 72.0


def font_dpi() -> float:
    """The DPI Qt converts font points at: the primary screen's logical DPI,
    rounded as Qt's own ``qt_defaultDpiY`` does. 72 without a screen."""
    if QGuiApplication.instance() is None:
        return SCENE_DPI
    screen = QGuiApplication.primaryScreen()
    if screen is None:
        return SCENE_DPI
    dpi = round(screen.logicalDotsPerInchY())
    return float(dpi) if dpi > 0 else SCENE_DPI


def set_scene_size(font: QFont, size: float) -> None:
    """Size *font* so its text is *size* scene units (points of the
    diagram), not *size* screen points."""
    font.setPointSizeF(float(size) * SCENE_DPI / font_dpi())


def scene_size(font: QFont) -> float:
    """The inverse of :func:`set_scene_size`. Rounded so a size survives the
    round trip without float noise (12 stays 12, not 12.000000000000002)."""
    return round(font.pointSizeF() * font_dpi() / SCENE_DPI, 4)
