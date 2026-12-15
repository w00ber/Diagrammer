"""A drop-down grid of colour swatches, with "Custom…" for the full dialog.

Most colour edits pick one of a handful of colours, and a click on a swatch
does that without a modal dialog. "Custom…" opens Qt's own ``QColorDialog``,
not the macOS colour panel: from the Edit Part window the native panel was
seen to take the window, and the canvas zoom, with it on closing.

Below the fixed palette, "In this diagram" offers the colours already used
on the canvas (wires, shapes, annotations, part element styles), most used
first, so an element can be matched to something drawn elsewhere, whichever
picker set that colour. Recent colours live for the session only.

In inverted display polarity the popup works in *displayed* colours: every
swatch, and the Custom… dialog, shows the colour as the canvas paints it, and
a choice is stored as its pre-image (``polarity.canonical_color``), so what
you pick is what you see. The popup's interface stays canonical — ``initial``,
``in_diagram`` and ``picked`` are colours as stored — and the fixed palette
means "this colour on screen". While inverted the popup offers
:data:`PALETTE_DARK`, the same roles tuned for a black page.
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

from diagrammer.utils import polarity

#: Two rows: neutrals and earthy tones, then the saturated hues.
PALETTE: tuple[str, ...] = (
    "#000000", "#404040", "#808080", "#c0c0c0", "#ffffff", "#8c564b", "#e377c2", "#9467bd",
    "#d62728", "#ff7f0e", "#f2c500", "#2ca02c", "#17becf", "#1f77b4", "#004080", "#7030a0",
)
#: The same sixteen roles, tuned for a black page: neutrals run white to
#: black, and every hue is a lighter, brighter cousin of the one above so it
#: reads on dark slides (the dark-text navy becomes a pale periwinkle). The
#: popup offers these while polarity is inverted. Like the swatches above,
#: they are colours *as seen*; what gets stored is their pre-image.
PALETTE_DARK: tuple[str, ...] = (
    "#ffffff", "#c0c0c0", "#808080", "#404040", "#000000", "#d2a679", "#ff9ed8", "#c3a6ff",
    "#ff5c5c", "#ffa040", "#ffe14d", "#5fd35f", "#4fe0f0", "#4da6ff", "#a6c8ff", "#d08cff",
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


def diagram_colors(scene, *, exclude: Iterable[str] = PALETTE,
                   limit: int | None = MAX_DIAGRAM) -> list[str]:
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
    return [name for name, _ in counts.most_common(limit)]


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
                 *, in_diagram: Iterable[str] = (),
                 inverted: bool | None = None) -> None:
        super().__init__(parent, Qt.WindowType.Popup)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        self.setFrameShape(QFrame.Shape.StyledPanel)
        self.setAutoFillBackground(True)
        self._inverted = polarity.is_inverted() if inverted is None else bool(inverted)
        self._initial = QColor(initial) if initial is not None else QColor(0, 0, 0)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(8, 8, 8, 8)
        lay.setSpacing(6)
        if self._inverted:
            note = QLabel("<small>Colors as shown in inverted polarity</small>")
            note.setObjectName("invertedNote")
            lay.addWidget(note)
        palette = PALETTE_DARK if self._inverted else PALETTE
        lay.addLayout(self._grid(palette))
        # The palette already offers these on screen; drop them from the rows
        # below by what they *look* like, so nothing is offered twice.
        on_screen = {QColor(n).name() for n in palette}
        in_diagram = [n for n in (self._shown(n) for n in in_diagram)
                      if n not in on_screen][:MAX_DIAGRAM]
        if in_diagram:
            lay.addWidget(QLabel("<small>In this diagram</small>"))
            lay.addLayout(self._grid(in_diagram))
        recent = [self._shown(n) for n in recent_colors()]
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

    def _shown(self, name: str) -> str:
        """The swatch name for stored colour *name*, as the canvas paints it."""
        return polarity.display_color(QColor(name), self._inverted).name()

    def _stored(self, shown: QColor) -> QColor:
        return polarity.canonical_color(QColor(shown), self._inverted)

    def _choose(self, shown: QColor) -> None:
        color = self._stored(shown)
        remember(color)
        self.picked.emit(color)
        self.close()

    def _custom(self) -> None:
        # Close the popup first: a modal dialog opened from inside a popup
        # fights it for the input grab.
        anchor = self.parentWidget()
        picked = self.picked
        inverted = self._inverted
        initial = polarity.display_color(self._initial, inverted)
        title = "Choose Color (as shown inverted)" if inverted else "Choose Color"
        self.hide()

        def run():
            c = QColorDialog.getColor(
                initial, anchor, title,
                QColorDialog.ColorDialogOption.ShowAlphaChannel
                | QColorDialog.ColorDialogOption.DontUseNativeDialog)
            if c.isValid():
                c = polarity.canonical_color(c, inverted)
                remember(c)
                picked.emit(c)
            self.close()

        QTimer.singleShot(0, self, run)


def swatch_css(color: QColor, inverted: bool | None = None) -> str:
    """Stylesheet for a colour button showing stored *color* as painted."""
    shown = polarity.display_color(QColor(color), inverted)
    return f"background-color: {shown.name()}; border: 1px solid #888;"


def get_color(initial: QColor, parent: QWidget | None, title: str,
              options=QColorDialog.ColorDialogOption(0), *,
              inverted: bool | None = None) -> QColor:
    """``QColorDialog.getColor`` in displayed colours.

    The dialog opens on *initial* as the canvas paints it, and the colour
    returned is the one to store (invalid if cancelled). In normal polarity
    this is exactly ``QColorDialog.getColor``.
    """
    if inverted is None:
        inverted = polarity.is_inverted()
    if inverted:
        title = f"{title} (as shown inverted)"
    c = QColorDialog.getColor(polarity.display_color(QColor(initial), inverted),
                              parent, title, options)
    return polarity.canonical_color(c, inverted) if c.isValid() else c


def pick_color(anchor: QWidget, initial: QColor | None,
               on_pick: Callable[[QColor], None], *, scene=None) -> ColorSwatchPopup:
    """Drop a swatch popup below *anchor*; call *on_pick* with the choice.

    With *scene*, the popup also offers the colours already used in it.
    """
    # Parented to the window, not the anchor: a colour button's own
    # selector-less stylesheet ("background-color: …") would cascade into
    # every widget of the popup.
    # Exclude nothing here: the popup drops palette duplicates by how they
    # look on screen, which depends on polarity.
    popup = ColorSwatchPopup(initial, anchor.window(),
                             in_diagram=diagram_colors(scene, exclude=(), limit=None))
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
