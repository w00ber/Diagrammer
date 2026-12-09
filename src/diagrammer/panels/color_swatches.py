"""A drop-down grid of colour swatches, with "Custom…" for the full dialog.

Most colour edits pick one of a handful of colours, and a click on a swatch
does that without a modal dialog. "Custom…" opens Qt's own ``QColorDialog``,
not the macOS colour panel: from the Edit Part window the native panel was
seen to take the window, and the canvas zoom, with it on closing.

Below the fixed palette, "In this diagram" offers the colours already used
on the canvas (wires, shapes, annotations, part element styles), most used
first, so an element can be matched to something drawn elsewhere, whichever
picker set that colour. Recent colours live for the session only.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Iterable

from PySide6.QtCore import QPoint, Qt, QTimer, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QColorDialog,
    QFrame,
    QGridLayout,
    QLabel,
    QPushButton,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

#: Two rows: neutrals and earthy tones, then the saturated hues.
PALETTE: tuple[str, ...] = (
    "#000000", "#404040", "#808080", "#c0c0c0", "#ffffff", "#8c564b", "#e377c2", "#9467bd",
    "#d62728", "#ff7f0e", "#f2c500", "#2ca02c", "#17becf", "#1f77b4", "#004080", "#7030a0",
)
COLUMNS = 8
MAX_RECENT = COLUMNS
MAX_DIAGRAM = 2 * COLUMNS
SWATCH = 22

_recent: list[str] = []


def recent_colors() -> list[str]:
    return list(_recent)


def remember(color: QColor) -> None:
    """Put *color* at the front of the recent row (opaque name; alpha is a
    per-pick choice, not part of the colour you come back for)."""
    name = color.name()
    if name in _recent:
        _recent.remove(name)
    _recent.insert(0, name)
    del _recent[MAX_RECENT:]


def _item_colors(item) -> Iterable:
    """Every colour *item* is drawn with, as QColor or CSS strings.

    Duck-typed on the items' public colour properties, so this module needs
    none of the item classes.
    """
    for attr in ("line_color", "stroke_color", "fill_color", "text_color"):
        try:
            value = getattr(item, attr, None)
        except RuntimeError:
            continue
        if value is not None and not callable(value):
            yield value
    overrides = getattr(item, "style_overrides", None)
    for ovr in getattr(overrides, "overrides", {}).values():
        yield ovr.stroke_color
        yield ovr.fill_color


def diagram_colors(scene, *, exclude: Iterable[str] = PALETTE) -> list[str]:
    """Colours used in *scene*, most used first, as ``#rrggbb``.

    Transparent and unset colours are skipped; so are those in *exclude*
    (by default the fixed palette, which already offers them).
    """
    if scene is None:
        return []
    skip = {QColor(n).name() for n in exclude}
    counts: Counter[str] = Counter()
    for item in scene.items():
        for value in _item_colors(item):
            if isinstance(value, str):
                if not value or value.lower() == "none":
                    continue
                value = QColor(value)
            if not isinstance(value, QColor) or not value.isValid() or value.alpha() == 0:
                continue
            name = value.name()
            if name not in skip:
                counts[name] += 1
    return [name for name, _ in counts.most_common(MAX_DIAGRAM)]


def _swatch(name: str) -> QToolButton:
    b = QToolButton()
    b.setFixedSize(SWATCH, SWATCH)
    b.setToolTip(name)
    b.setStyleSheet(f"QToolButton {{ background-color: {name}; border: 1px solid #888; }}"
                    "QToolButton:hover { border: 2px solid #3a7bd5; }")
    b.setProperty("swatch", name)
    return b


class ColorSwatchPopup(QFrame):
    """Emits ``picked`` with the chosen colour, then closes."""

    picked = Signal(QColor)

    def __init__(self, initial: QColor | None = None, parent: QWidget | None = None,
                 *, in_diagram: Iterable[str] = ()) -> None:
        super().__init__(parent, Qt.WindowType.Popup)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        self.setFrameShape(QFrame.Shape.StyledPanel)
        self.setAutoFillBackground(True)
        self._initial = QColor(initial) if initial is not None else QColor(0, 0, 0)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(8, 8, 8, 8)
        lay.setSpacing(6)
        lay.addLayout(self._grid(PALETTE))
        in_diagram = list(in_diagram)
        if in_diagram:
            lay.addWidget(QLabel("<small>In this diagram</small>"))
            lay.addLayout(self._grid(in_diagram))
        recent = recent_colors()
        if recent:
            lay.addWidget(QLabel("<small>Recent</small>"))
            lay.addLayout(self._grid(recent))
        custom = QPushButton("Custom…")
        custom.setAutoDefault(False)
        custom.clicked.connect(self._custom)
        lay.addWidget(custom)

    def _grid(self, names) -> QGridLayout:
        g = QGridLayout()
        g.setSpacing(3)
        for i, name in enumerate(names):
            b = _swatch(name)
            b.clicked.connect(lambda _=False, n=name: self._choose(QColor(n)))
            g.addWidget(b, i // COLUMNS, i % COLUMNS)
        # A short recent row stays packed to the left, not spread across.
        g.setColumnStretch(COLUMNS, 1)
        return g

    def swatch_buttons(self) -> list[QToolButton]:
        return [w for w in self.findChildren(QToolButton) if w.property("swatch")]

    def _choose(self, color: QColor) -> None:
        remember(color)
        self.picked.emit(color)
        self.close()

    def _custom(self) -> None:
        # Close the popup first: a modal dialog opened from inside a popup
        # fights it for the input grab.
        anchor = self.parentWidget()
        picked = self.picked
        initial = self._initial
        self.hide()

        def run():
            c = QColorDialog.getColor(
                initial, anchor, "Choose Color",
                QColorDialog.ColorDialogOption.ShowAlphaChannel
                | QColorDialog.ColorDialogOption.DontUseNativeDialog)
            if c.isValid():
                remember(c)
                picked.emit(c)
            self.close()

        QTimer.singleShot(0, self, run)


def pick_color(anchor: QWidget, initial: QColor | None,
               on_pick: Callable[[QColor], None], *, scene=None) -> ColorSwatchPopup:
    """Drop a swatch popup below *anchor*; call *on_pick* with the choice.

    With *scene*, the popup also offers the colours already used in it.
    """
    # Parented to the window, not the anchor: a colour button's own
    # selector-less stylesheet ("background-color: …") would cascade into
    # every widget of the popup.
    popup = ColorSwatchPopup(initial, anchor.window(),
                             in_diagram=diagram_colors(scene))
    popup.picked.connect(on_pick)
    popup.adjustSize()
    pos = anchor.mapToGlobal(QPoint(0, anchor.height()))
    screen = anchor.screen().availableGeometry() if anchor.screen() else None
    if screen is not None:
        pos.setX(max(screen.left(), min(pos.x(), screen.right() - popup.width())))
        if pos.y() + popup.height() > screen.bottom():
            pos.setY(anchor.mapToGlobal(QPoint(0, 0)).y() - popup.height())
    popup.move(pos)
    popup.show()
    return popup
