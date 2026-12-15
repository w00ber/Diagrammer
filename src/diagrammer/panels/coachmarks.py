"""A short tour of the window on first launch: coach marks.

Adapted from fabulator's ``app/coachmarks.py``. One callout at a time, each
beside the widget it explains, with *Got it* and *Skip tips*; skipping ends
the whole series, because a first-run hint the user has to dismiss over and
over is an obstacle, not an aid. Help ▸ Show Tour plays it again.

The marks explain what is unusual about this window rather than what every
editor has: the Mode button, single-key tools instead of palettes, wires
that take their look from the part, and **?**. Keys are read from the
shortcut registry when a mark is shown, so a rebinding shows up here too.

Each mark is a frameless top-level tool window rather than a child overlay,
so it never disturbs the window's layout or the dock state saved with it.

The series is data (:class:`Mark`) and the classes take it as an argument,
so this module has no Diagrammer-specific code outside :data:`MARKS` and can
move to a shared library as it is.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from PySide6.QtCore import QPoint, Qt, QTimer
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)


@dataclass(frozen=True)
class Mark:
    """One coach mark: what it points at and what it says.

    *target* returns the widget, or None to skip the mark (a panel the user
    closed). *body* may be a callable, so text naming a shortcut is built
    when the mark is shown, from the binding in force then.
    """

    target: Callable[[QWidget], QWidget | None]
    title: str
    body: str | Callable[[], str]

    def text(self) -> str:
        return self.body() if callable(self.body) else self.body


class CoachMark(QFrame):
    """One callout: a title, a sentence or two, Got it / Skip tips."""

    def __init__(self, title: str, body: str, index: int, total: int,
                 on_next, on_skip, parent: QWidget | None = None) -> None:
        super().__init__(parent, Qt.WindowType.Tool
                         | Qt.WindowType.FramelessWindowHint
                         | Qt.WindowType.WindowStaysOnTopHint)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setFrameShape(QFrame.Shape.StyledPanel)
        self.setMaximumWidth(340)
        self.setObjectName("CoachMark")

        root = QVBoxLayout(self)
        root.addWidget(QLabel(f"<b>{title}</b>"))
        text = QLabel(body)
        text.setWordWrap(True)
        text.setTextFormat(Qt.TextFormat.RichText)
        root.addWidget(text)

        row = QHBoxLayout()
        row.addWidget(QLabel(f"<small>{index + 1} of {total}</small>"))
        row.addStretch(1)
        self.skip_button = QPushButton("Skip tips")
        self.skip_button.clicked.connect(on_skip)
        row.addWidget(self.skip_button)
        self.next_button = QPushButton("Got it" if index + 1 < total else "Done")
        self.next_button.setDefault(True)
        self.next_button.clicked.connect(on_next)
        row.addWidget(self.next_button)
        root.addLayout(row)


class CoachSeries:
    """Shows *marks* one at a time, then calls *on_finish* once.

    Held by the window (the marks are not parented into its layout), so
    dropping the series drops the marks with it.
    """

    def __init__(self, window: QWidget, marks, on_finish=None) -> None:
        self._window = window
        self._on_finish = on_finish
        self._marks = [m for m in marks if _resolve(window, m) is not None]
        self._i = 0
        self.current: CoachMark | None = None
        self._done = False
        # Owned by the window and stopped by stop(), so a series dropped
        # before its first mark appears never fires into a dead window.
        self._timer = QTimer(window)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._show_current)

    @property
    def count(self) -> int:
        return len(self._marks)

    def start(self, delay_ms: int = 400) -> None:
        if not self._marks:
            self._finish()
            return
        # After the first layout pass: a mark placed against a widget that
        # has not been positioned yet lands in the corner.
        self._timer.start(delay_ms)

    def _show_current(self) -> None:
        if self._done:
            return
        if self._i >= len(self._marks):
            self._finish()
            return
        mark = self._marks[self._i]
        target = _resolve(self._window, mark)
        if target is None:
            self._advance()
            return
        self.current = CoachMark(mark.title, mark.text(), self._i,
                                 len(self._marks), self._advance, self._skip,
                                 parent=self._window)
        self.current.adjustSize()
        self.current.move(_beside(target, self.current))
        self.current.show()
        self.current.raise_()

    def _close_current(self) -> None:
        if self.current is not None:
            self.current.close()
            self.current.deleteLater()
            self.current = None

    def _advance(self) -> None:
        self._close_current()
        self._i += 1
        self._show_current()

    def _skip(self) -> None:
        self._close_current()
        self._finish()

    def stop(self) -> None:
        """End the series now, as Skip does."""
        self._skip()

    def _finish(self) -> None:
        self._done = True
        self._timer.stop()
        if self._on_finish is not None:
            on_finish, self._on_finish = self._on_finish, None
            on_finish()


def _resolve(window: QWidget, mark: Mark) -> QWidget | None:
    """The widget a mark points at, if it is there to point at.

    ``isVisibleTo`` rather than ``isVisible``: a panel the user has closed
    is skipped, but the series may be built before the window is shown, and
    ``isVisible`` cannot tell those two apart.
    """
    try:
        widget = mark.target(window)
    except Exception:  # a mark must never break a launch
        return None
    if not isinstance(widget, QWidget):
        return None
    return widget if widget.isVisibleTo(window) else None


def _beside(target: QWidget, mark: QWidget) -> QPoint:
    """Place the mark next to *target*, kept on the same screen.

    Inside the target when it is big enough to hold the callout (the
    canvas), otherwise just below it, or just above it near the bottom of
    the screen.
    """
    top_left = target.mapToGlobal(QPoint(0, 0))
    size, area = mark.size(), target.size()
    if (area.width() >= size.width() + 24
            and area.height() >= size.height() + 24):
        point = top_left + QPoint(24, max(24, area.height() // 4))
    else:
        point = top_left + QPoint(0, area.height() + 8)

    screen = target.screen()
    if screen is not None:
        bounds = screen.availableGeometry()
        if point.y() + size.height() > bounds.bottom():
            point.setY(top_left.y() - size.height() - 8)
        x = min(max(point.x(), bounds.left()), bounds.right() - size.width())
        y = min(max(point.y(), bounds.top()), bounds.bottom() - size.height())
        point = QPoint(x, y)
    return point


# ---------------------------------------------------------------------------
# Diagrammer's tour
# ---------------------------------------------------------------------------

def _key(action_id: str) -> str:
    """A shortcut as bound now, as a key cap."""
    from html import escape
    from diagrammer.shortcuts import SHORTCUTS
    s = SHORTCUTS.get(action_id)
    text = s.display_text if s is not None else ""
    return f"<b>{escape(text)}</b>" if text else "(unbound)"


def _mode_body() -> str:
    return (
        "Every diagram has a mode, what you are drawing, and a "
        "presentation: Paper (2 pt lines) or Slides (3 pt). This button "
        "picks them, and the library below offers only the parts that "
        "match. Switching Paper ⇄ Slides swaps every part for its twin in "
        "one step.")


def _canvas_body() -> str:
    return (
        "There are no tool palettes: tools are single keys. "
        f"{_key('routing.trace')} draws wires, "
        f"{_key('canvas.select_mode')} or {_key('canvas.escape')} goes "
        f"back to the Select tool, {_key('edit.rotate_ccw')} rotates, "
        f"{_key('edit.flip_h')} flips and {_key('view.fit_all2')} fits the "
        "diagram in view. Right-click anything for the rest. Alt-drag "
        "(Option-drag) copies.")


def _regularize_body() -> str:
    return (
        "A wire takes its width and colour from the lead it starts at, so "
        "Slides parts get 3 pt wires and Paper parts 2 pt. Wire two "
        "different weights together and a notice offers to fix it. "
        f"{_key('routing.regularize')} turns this off.")


def _help_body() -> str:
    return (
        f"Press {_key('overlay.toggle')} any time for the keys that apply "
        f"to what you have selected. {_key('help.help')} opens the help, "
        "and <b>Help ▸ Tutorials</b> starts with a ten-minute walkthrough.")


def _library_mode_button(w):
    return w._library_panel._profile_btn


def _canvas(w):
    return w._view


def _regularize_checkbox(w):
    return w._regularize_cb


def _shortcut_hint(w):
    return w._overlay_hint_label


MARKS: tuple[Mark, ...] = (
    Mark(_library_mode_button, "What are you drawing?", _mode_body),
    Mark(_canvas, "Keys, not palettes", _canvas_body),
    Mark(_regularize_checkbox, "Wires follow their parts", _regularize_body),
    Mark(_shortcut_hint, "Forgot a key?", _help_body),
)
