"""The Tool readout above the canvas, the drawing-mode selector, and the
cursor that must follow the tool.

"Mode" is the document's drawing mode (library panel); Select / Wiring /
Zoom is the canvas *tool*.
"""

from __future__ import annotations

import pytest


@pytest.fixture
def win(isolate_app_settings):
    from diagrammer.main_window import MainWindow
    w = MainWindow()
    yield w
    w.hide()
    w.deleteLater()


def test_indicator_follows_wiring_and_back(win):
    from diagrammer.canvas.tool_indicator import SELECT, WIRING
    ind = win._tool_indicator
    assert ind.tool == SELECT and ind.text() == "Select"
    win._toggle_trace_mode(True)
    assert ind.tool == WIRING and ind.text() == "Wiring"
    win._view._enter_select_mode()
    assert ind.tool == SELECT


def test_indicator_follows_zoom_window(win):
    from diagrammer.canvas.tool_indicator import SELECT, ZOOM
    win._toggle_zoom_window(True)
    assert win._tool_indicator.tool == ZOOM
    win._toggle_zoom_window(False)
    assert win._tool_indicator.tool == SELECT


def test_wiring_frames_the_canvas_and_select_keeps_the_frame_width(win):
    from diagrammer.canvas.tool_indicator import FRAME_PX
    sel = win._view.styleSheet()
    assert f"{FRAME_PX}px solid transparent" in sel
    win._toggle_trace_mode(True)
    wiring = win._view.styleSheet()
    assert f"{FRAME_PX}px solid #" in wiring


def test_colours_follow_the_theme(win):
    from diagrammer.canvas.tool_indicator import PALETTE, WIRING
    win._toggle_trace_mode(True)
    ind = win._tool_indicator
    win._on_theme_selected("dark")
    assert PALETTE["dark"][WIRING][0] in ind._chip.styleSheet()
    win._on_theme_selected("light")
    assert PALETTE["light"][WIRING][0] in ind._chip.styleSheet()


def test_each_tab_has_its_own_indicator(win):
    from diagrammer.canvas.tool_indicator import SELECT, WIRING
    first = win._active_doc
    win._toggle_trace_mode(True)
    win._new_document()
    assert win._tool_indicator is not first.tool_indicator
    assert win._tool_indicator.tool == SELECT
    win._activate_document(first)
    assert first.tool_indicator.tool == WIRING


def test_mode_selector_names_the_mode_without_a_prefix(win):
    btn = win._library_panel._profile_btn
    assert not btn.text().startswith("Mode:")
    assert "font-weight: 700" in btn.styleSheet()
    assert win._library_panel._profile_caption.text() == "DRAWING MODE"


def test_cursor_returns_to_the_tool_after_a_stale_restore(win):
    """Qt restores the cursor it saw when the pointer entered an item with
    its own cursor; if the tool changed meanwhile, that is the old tool's.
    The next move over empty canvas must put the tool's cursor back."""
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtGui import QMouseEvent
    view = win._view
    win._toggle_trace_mode(True)
    view.viewport().setCursor(Qt.CursorShape.ArrowCursor)  # the stale restore
    ev = QMouseEvent(QMouseEvent.Type.MouseMove, QPointF(40, 40),
                     QPointF(40, 40), Qt.MouseButton.NoButton,
                     Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier)
    view.mouseMoveEvent(ev)
    assert view.viewport().cursor().shape() == Qt.CursorShape.CrossCursor


def test_port_leaves_no_cursor_behind(scene, library):
    from diagrammer.items.component_item import ComponentItem
    from diagrammer.items.port_item import PortItem
    cdef = next(iter(library._by_key.values()))
    comp = ComponentItem(cdef)
    scene.addItem(comp)
    port = next(c for c in comp.childItems() if isinstance(c, PortItem))
    port.hoverEnterEvent(_hover())
    assert port.hasCursor()
    port.hoverLeaveEvent(_hover())
    assert not port.hasCursor()


def _hover():
    from PySide6.QtWidgets import QGraphicsSceneHoverEvent
    return QGraphicsSceneHoverEvent(QGraphicsSceneHoverEvent.Type.GraphicsSceneHoverLeave)
