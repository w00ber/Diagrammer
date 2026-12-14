"""Hover names: a part's library name as a tooltip.

The library panel shows it at once, so the pointer can sweep a grid of
thumbnails and read each name. The canvas waits a moment first
(see ``DiagramView.viewportEvent``), so tooltips don't flicker over the
drawing while the pointer is just passing; Settings sets that delay
(``hover_name_delay_ms``). Both follow Settings ▸ Libraries ▸ "Show a
part's name when the pointer rests on it" (``show_hover_names``), which
View ▸ Show Part Names on Hover (T) also toggles; with it off the library
panel falls back to its ordinary, delayed tooltips and the canvas shows
none.
"""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import QEvent, QObject, QRect
from PySide6.QtGui import QCursor
from PySide6.QtWidgets import QApplication, QToolTip, QWidget

from diagrammer.models.component_def import ComponentDef


def part_name(comp_def: ComponentDef) -> str:
    """The name the library panel shows for *comp_def*."""
    return comp_def.name.replace("_", " ")


def canvas_tip(comp_def: ComponentDef) -> str:
    """Tooltip for a placed part: its name, then the library it came from."""
    lib = comp_def.category.replace("/", " / ").replace("_", " ")
    return f"{part_name(comp_def)}\n{lib}" if lib else part_name(comp_def)


def hover_names_on() -> bool:
    from diagrammer.panels.settings_dialog import app_settings
    return bool(getattr(app_settings, "show_hover_names", True))


def hover_name_delay_ms() -> int:
    """Pause before a placed part's name shows on the canvas."""
    from diagrammer.panels.settings_dialog import app_settings
    return max(0, int(getattr(app_settings, "hover_name_delay_ms", 500)))


# (widget, pos in widget) -> (tooltip text, rect it holds for) or None
TipAt = Callable[[QWidget, object], "tuple[str, QRect] | None"]


def _whole_widget(widget: QWidget, _pos) -> tuple[str, QRect] | None:
    text = widget.toolTip()
    return (text, widget.rect()) if text else None


class InstantTips(QObject):
    """Event filter that shows a widget's tooltip as soon as it is hovered.

    *tip_at* says what to show at a point and the rect it covers; Qt hides
    the tip when the pointer leaves that rect, and a move into another
    rect replaces it. The delayed ``ToolTip`` event that would follow is
    swallowed so the same tip doesn't pop twice. While the setting is off
    the filter stands aside and the widget's own tooltips work as before.
    """

    _HOVER = (QEvent.Type.Enter, QEvent.Type.HoverEnter,
              QEvent.Type.HoverMove, QEvent.Type.MouseMove)

    def __init__(self, tip_at: TipAt = _whole_widget, parent: QObject | None = None):
        super().__init__(parent)
        self._tip_at = tip_at

    def eventFilter(self, obj, event) -> bool:
        kind = event.type()
        if kind not in self._HOVER and kind not in (
                QEvent.Type.ToolTip, QEvent.Type.Leave):
            return False
        if not isinstance(obj, QWidget) or not hover_names_on():
            return False
        if kind == QEvent.Type.Leave:
            QToolTip.hideText()
            return False
        if kind == QEvent.Type.ToolTip:
            # Already showing (or deliberately nothing here): don't let Qt
            # pop the delayed copy.
            self._show(obj)
            return True
        # Not while a drag or press is under way.
        if QApplication.mouseButtons():
            return False
        self._show(obj)
        return False

    def _show(self, widget: QWidget) -> None:
        pos = widget.mapFromGlobal(QCursor.pos())
        found = self._tip_at(widget, pos)
        if not found:
            QToolTip.hideText()
            return
        text, rect = found
        QToolTip.showText(QCursor.pos(), text, widget, rect)


_shared: InstantTips | None = None


def instant_tips() -> InstantTips:
    """The filter for widgets whose whole area is one tooltip (thumbnails)."""
    global _shared
    if _shared is None:
        _shared = InstantTips()
    return _shared
