"""The Tool readout above each canvas: Select, Direct Select, Wiring or Zoom.

"Mode" means the document's drawing mode (Circuits, Vacuum, ... with its
presentation), shown on the library panel. What the mouse does on the canvas
is the *tool*. Select is the resting tool and is drawn quietly; any other
tool gets a filled chip and a thin frame around the canvas in the same
colour, so it can be seen out of the corner of an eye. The frame belongs to
the view widget, not the scene, so it never reaches an export.

Colours follow the interface theme (not the canvas colour): soft pastel
tones in the spirit of Zenburn, darker text on the chip in both themes.
"""

from __future__ import annotations

from PySide6.QtCore import QEvent, Qt
from PySide6.QtWidgets import QHBoxLayout, QLabel, QWidget

SELECT = "select"
WIRING = "wiring"
ZOOM = "zoom"
DIRECT = "direct"

#: Chip text for each tool. The glyph is only on the non-resting tools.
TOOL_TEXT = {
    SELECT: "Select",
    DIRECT: "◇ Direct Select",
    WIRING: "✎ Wiring",
    ZOOM: "⌕ Zoom",
}

#: theme -> tool -> (chip background, chip text, canvas frame).
#: Light theme uses a deeper tint so the chip still separates from a light
#: window; dark theme uses Zenburn's own pastel red and blue.
PALETTE = {
    "light": {
        WIRING: ("#F0C0C0", "#6E2A2A", "#D98888"),
        ZOOM: ("#C6DEEC", "#1E4A66", "#7FB0CF"),
        DIRECT: ("#D3E6C1", "#2F4A1C", "#93BD73"),
    },
    "dark": {
        WIRING: ("#DCA3A3", "#2B2B2B", "#DCA3A3"),
        ZOOM: ("#8CD0D3", "#2B2B2B", "#8CD0D3"),
        DIRECT: ("#9FC59F", "#2B2B2B", "#9FC59F"),
    },
}

#: Width of the canvas frame. Present (transparent) in Select too, so the
#: canvas does not shift by a pixel when the tool changes.
FRAME_PX = 2


def tool_for(view, scene) -> str:
    """The tool a canvas is in, from its view and scene state."""
    from diagrammer.canvas.scene import InteractionMode
    if getattr(view, "zoom_window_mode", False):
        return ZOOM
    if getattr(view, "direct_select", False):
        return DIRECT
    if (getattr(view, "trace_routing", False)
            or scene.mode == InteractionMode.CONNECT):
        return WIRING
    return SELECT


def _chrome_is_dark() -> bool:
    from diagrammer.panels.library_panel import chrome_is_dark
    return chrome_is_dark()


class ToolIndicator(QWidget):
    """"Tool" caption plus a chip naming the current tool.

    ``sync(view, scene)`` reads the state; ``frame_target`` (the view) gets
    the coloured frame. Restyles itself when the theme changes.
    """

    def __init__(self, frame_target: QWidget | None = None,
                 parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._frame_target = frame_target
        self._tool = SELECT
        self._dark: bool | None = None

        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)
        self._caption = QLabel("Tool")
        self._chip = QLabel()
        self._chip.setTextFormat(Qt.TextFormat.RichText)
        self._chip.setToolTip(
            "The canvas tool: Select, Direct Select (A, wire segments), "
            "Wiring (W) or Zoom (Z). "
            "Esc returns to Select.")
        lay.addWidget(self._caption)
        lay.addWidget(self._chip)
        self._restyle()

    # -- state ---------------------------------------------------------

    @property
    def tool(self) -> str:
        return self._tool

    def text(self) -> str:
        """The tool's plain name, e.g. ``"Wiring"`` or ``"Direct Select"``."""
        text = TOOL_TEXT[self._tool]
        return text if self._tool == SELECT else text.split(" ", 1)[1]

    def set_tool(self, tool: str) -> None:
        if tool not in TOOL_TEXT:
            tool = SELECT
        if tool == self._tool and self._dark is not None:
            return
        self._tool = tool
        self._restyle()

    def sync(self, view, scene) -> None:
        self.set_tool(tool_for(view, scene))

    # -- look ----------------------------------------------------------

    def refresh_theme(self) -> None:
        """Re-apply the theme-dependent colours (after a theme switch)."""
        self._restyle()

    def _restyle(self) -> None:
        dark = _chrome_is_dark()
        self._dark = dark
        muted = "#9a9a9a" if dark else "#6b6b6b"
        self._caption.setStyleSheet(f"color: {muted}; font-size: 12px;")
        base = ("font-size: 13px; font-weight: 700; padding: 2px 10px;"
                " border-radius: 9px;")
        if self._tool == SELECT:
            outline = "#6a6a6a" if dark else "#a0a0a0"
            self._chip.setStyleSheet(f"{base} border: 1px solid {outline};")
            self._chip.setText(TOOL_TEXT[SELECT])
            frame = "transparent"
        else:
            bg, fg, frame = PALETTE["dark" if dark else "light"][self._tool]
            self._chip.setStyleSheet(
                f"{base} border: 1px solid {bg}; background: {bg}; color: {fg};")
            self._chip.setText(
                f"<b>{TOOL_TEXT[self._tool]}</b>&nbsp;&nbsp;"
                "<span style='font-weight:400; font-size:11px'>"
                "Esc to exit</span>")
        if self._frame_target is not None:
            self._frame_target.setStyleSheet(
                f"QGraphicsView {{ border: {FRAME_PX}px solid {frame}; }}")

    def changeEvent(self, event) -> None:  # noqa: N802
        # Restyle on a theme switch. Compare the cached flag so a palette
        # change our own stylesheet causes can't loop.
        if event.type() in (QEvent.Type.PaletteChange,
                            QEvent.Type.ApplicationPaletteChange):
            if _chrome_is_dark() != self._dark:
                self._restyle()
        super().changeEvent(event)
