"""Grid rendering and snap-to-grid logic for the diagram canvas."""

from __future__ import annotations

from PySide6.QtCore import QLineF, QPointF, QRectF
from PySide6.QtGui import QColor, QPainter, QPen


# Grid appearance defaults
DEFAULT_GRID_SPACING = 20.0
MIN_GRID_SPACING_PX = 8  # Don't draw grid when spacing is less than 8 px on screen

# Colors
GRID_DOT_COLOR = QColor(180, 180, 180)
GRID_LINE_COLOR = QColor(220, 220, 220)
GRID_MAJOR_LINE_COLOR = QColor(190, 190, 190)
MAJOR_GRID_EVERY = 5  # Major gridline every N minor lines


def snap_to_grid(pos: QPointF, spacing: float) -> QPointF:
    """Snap a scene position to the nearest grid point."""
    x = round(pos.x() / spacing) * spacing
    y = round(pos.y() / spacing) * spacing
    return QPointF(x, y)


# Fine-snap ladder, largest first. 5 pt leads because it is the house port
# pitch (svg-component-spec, House Conventions): any grid that is a multiple
# of 5 subdivides onto the lines every port sits on. Below that, decimal
# steps. A grid whose spacing is on none of these falls back to quarters.
_FINE_STEPS = (5.0, 1.0, 0.5, 0.1, 0.05, 0.01)
# More subdivisions than this is no longer a grid you can aim at.
_MAX_FINE_DIVISIONS = 20


def fine_grid_step(spacing: float) -> float:
    """The Shift-snap subdivision for a grid of *spacing* points.

    The largest step from ``_FINE_STEPS`` that is smaller than *spacing*
    and divides it evenly, so every coarse grid point is also a fine one:
    20 and 10 pt give 5 pt, 5 pt gives 1 pt, 2 pt gives 1 pt, 1 pt gives
    0.5 pt, 7.5 pt gives 0.5 pt. A spacing none of them divides into at
    most ``_MAX_FINE_DIVISIONS`` parts (200 pt, 0.37 pt) gives a quarter
    of the spacing.
    """
    if spacing <= 0:
        return spacing
    for step in _FINE_STEPS:
        if step >= spacing - 1e-9:
            continue
        n = spacing / step
        if n > _MAX_FINE_DIVISIONS + 1e-6:
            break
        if abs(n - round(n)) < 1e-6:
            return step
    return spacing / 4.0


def draw_grid(
    painter: QPainter,
    rect: QRectF,
    spacing: float,
    scale: float,
    *,
    minor_color: QColor | None = None,
    major_color: QColor | None = None,
) -> None:
    """Draw a grid of lines within the given rectangle.

    Args:
        painter: The QPainter to draw with.
        rect: The exposed rectangle in scene coordinates.
        spacing: Grid spacing in scene units.
        scale: Current view scale factor (used to skip drawing when zoomed out too far).
    """
    # Don't draw grid if spacing would be less than MIN_GRID_SPACING_PX on screen
    if spacing * scale < MIN_GRID_SPACING_PX:
        return

    left = rect.left()
    right = rect.right()
    top = rect.top()
    bottom = rect.bottom()

    # Align to grid boundaries
    first_x = (left // spacing) * spacing
    first_y = (top // spacing) * spacing

    # Minor grid lines
    minor_pen = QPen(minor_color or GRID_LINE_COLOR, 0)  # cosmetic pen (width=0 means 1px regardless of zoom)
    major_pen = QPen(major_color or GRID_MAJOR_LINE_COLOR, 0)

    # Draw vertical lines
    x = first_x
    while x <= right:
        grid_index = round(x / spacing)
        if grid_index % MAJOR_GRID_EVERY == 0:
            painter.setPen(major_pen)
        else:
            painter.setPen(minor_pen)
        painter.drawLine(QLineF(x, top, x, bottom))
        x += spacing

    # Draw horizontal lines
    y = first_y
    while y <= bottom:
        grid_index = round(y / spacing)
        if grid_index % MAJOR_GRID_EVERY == 0:
            painter.setPen(major_pen)
        else:
            painter.setPen(minor_pen)
        painter.drawLine(QLineF(left, y, right, y))
        y += spacing
