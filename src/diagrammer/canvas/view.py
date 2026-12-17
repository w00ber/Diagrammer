"""DiagramView — the QGraphicsView that provides zoom, pan, grid rendering, and drop handling."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt


def _terminal_junctions_to_auto_include(scene_items, selected_items) -> list:
    """Junctions that travel with *selected_items*.

    Thin wrapper kept for the tests; the rule lives in
    :func:`diagrammer.canvas.closure.movable_closure`.
    """
    from diagrammer.canvas.closure import movable_closure
    return movable_closure(scene_items, selected_items).junctions


from PySide6.QtGui import QBrush, QColor, QPainter, QPen
from PySide6.QtWidgets import QGraphicsItem, QGraphicsView, QWidget

from diagrammer.canvas.grid import (
    DEFAULT_GRID_SPACING,
    draw_grid,
    fine_grid_step,
    snap_to_grid,
)
from diagrammer.canvas.scene import DiagramScene
from diagrammer.items.annotation_item import AnnotationItem
from diagrammer.items.component_item import ComponentItem
from diagrammer.items.connection_item import ConnectionItem
from diagrammer.items.junction_item import JunctionItem
from diagrammer.items.label_item import ComponentLabelItem
from diagrammer.items.port_item import PortItem
from diagrammer.panels.library_panel import COMPONENT_MIME_TYPE

ZOOM_MIN = 0.05
ZOOM_MAX = 20.0
ZOOM_FACTOR = 1.15

# Free wire end markers, in the order the end-dot key / gesture cycles them.
END_DOT_CYCLE = ("none", "filled", "open")
# Ctrl+Alt+click (or the end-dot key) within this many screen pixels of a
# free wire end acts on that end's dot; farther along the wire,
# Ctrl+Alt+click places a direction arrow instead.
FREE_END_PICK_PX = 10.0
# Right-click reach for the Wire End / Lead End submenu, in screen px
# (the same reach a wire end has for extension).
END_MENU_PICK_PX = 15.0


class DiagramView(QGraphicsView):
    """Zoomable, pannable view with background grid, drop support, and rubber-band selection."""

    def __init__(self, scene: DiagramScene, parent: QWidget | None = None):
        super().__init__(scene, parent)
        self._diagram_scene = scene
        self._grid_spacing = DEFAULT_GRID_SPACING
        # Click-to-place from a library table (canvas/placement.py).
        self._placement = None
        self._swallow_placement_release = False
        self._suppress_placement_menu = False
        self._grid_visible = True
        self._snap_enabled = True
        self._panning = False
        self._pan_start = QPointF()
        # The in-progress move, if any: one DragSession whatever started
        # it (plain drag, grouped wire, Alt-clone, unified waypoints).
        # The view decides the movers and the delta; the session owns
        # the snapshot, the per-move placement and the undo macro.
        self._drag = None
        # Dragging one component label: (label, press scene pos, start state)
        self._label_drag = None
        self._drag_mouse_start: QPointF | None = None
        self._drag_macro_open = False  # an Alt-drag's "Duplicate" macro spans the drag
        # Waypoint selection (rubber band / shift-click), shared by the
        # wires' own handlers and the unified drag.
        self._selected_waypoint_set: dict[str, set[int]] = {}  # conn instance_id → selected wp indices
        self._selected_waypoint_conns: dict = {}  # conn instance_id → ConnectionItem
        self._trace_routing = False
        self._trace_vertices: list[QPointF] = []
        # Direct Select tool (canvas/segment_select.py): segments, not wires.
        self._direct_select = False
        self._direct_press = None      # (scene pos, anchor) of a press on a selected segment
        self._direct_drag = None       # DragSession while dragging segments
        self._direct_box_start: QPointF | None = None
        self._direct_box_item = None   # QGraphicsRectItem while box-selecting
        self._direct_hover_conn = None
        # Last cursor position of a wire in progress, for redrawing it
        # when a modifier changes or an anchor is taken back.
        self._last_wire_cursor: QPointF | None = None
        self._extending_wire = None      # ConnectionItem being extended
        self._extending_end: str = ""    # "source" or "target"
        self._rubber_band_active = False
        self._rubber_band_rect = QRectF()  # scene-coords rect of last rubber-band
        self._zoom_window_mode = False
        self._zoom_rect_start: QPointF | None = None
        self._zoom_rect_item = None  # QGraphicsRectItem for the zoom rectangle
        self._angle_snap = False
        self._angle_snap_increment = 45.0
        # Group resize state
        self._group_resizing: bool = False
        self._group_resize_handle: int = -1  # handle index 0-7
        self._group_resize_gid: str | None = None
        self._group_resize_start_rect: QRectF | None = None
        self._group_resize_start_mouse: QPointF | None = None
        self._group_resize_member_starts: list[tuple] = []  # (item, pos, w, h, verts)

        self.setRenderHints(
            QPainter.RenderHint.Antialiasing
            | QPainter.RenderHint.SmoothPixmapTransform
        )
        # Force a light canvas regardless of the chrome theme. The
        # diagram artwork, grid, and component SVGs are all authored
        # against a white background, so even in dark mode the canvas
        # itself stays light for legibility.
        from diagrammer.panels.settings_dialog import app_settings
        from diagrammer.utils.polarity import display_color
        self.setBackgroundBrush(
            QBrush(display_color(app_settings.current_background_color())))
        self.setViewportUpdateMode(QGraphicsView.ViewportUpdateMode.FullViewportUpdate)
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.NoAnchor)
        self.setResizeAnchor(QGraphicsView.ViewportAnchor.NoAnchor)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        # Enable rubber-band selection for group selection
        self.setDragMode(QGraphicsView.DragMode.RubberBandDrag)
        self.rubberBandChanged.connect(self._on_rubber_band_changed)
        self.setAcceptDrops(True)
        self._watch_scene_selection(scene)
        # Accept native gestures (pinch-to-zoom on trackpad)
        self.viewport().setAttribute(Qt.WidgetAttribute.WA_AcceptTouchEvents, True)
        self.grabGesture(Qt.GestureType.PinchGesture)

    @property
    def _dragging_components(self) -> list:
        """Items being moved right now (empty when idle).

        Read by ``ConnectionItem._build_expanded`` to suppress render
        stubs on wires whose endpoints are mid-drag.
        """
        return list(self._drag.movers) if self._drag is not None else []

    # -- Rubber-band tracking --

    def _on_rubber_band_changed(self, rubberBandRect, fromScenePoint, toScenePoint):  # noqa: ANN001, N803
        """Track the rubber-band rect in scene coordinates."""
        if not rubberBandRect.isNull():
            self._rubber_band_rect = self.mapToScene(rubberBandRect).boundingRect()
        # When the rect goes null, the drag has ended — keep the last valid rect

    # -- Unified waypoint selection helpers --

    def _clear_waypoint_selection(self) -> None:
        """Drop the waypoint selection now, not on the deferred slot."""
        for conn in self._selected_waypoint_conns.values():
            conn._selected_waypoints.clear()
            conn.update()
        self._selected_waypoint_set.clear()
        self._selected_waypoint_conns.clear()

    def _sync_waypoint_selection(self) -> None:
        """Rebuild unified waypoint selection from individual ConnectionItems."""
        self._selected_waypoint_set.clear()
        self._selected_waypoint_conns.clear()
        for item in self._diagram_scene.selectedItems():
            if isinstance(item, ConnectionItem) and item._selected_waypoints:
                self._selected_waypoint_set[item.instance_id] = set(item._selected_waypoints)
                self._selected_waypoint_conns[item.instance_id] = item

    def _on_scene_selection_changed(self) -> None:
        """Remove stale entries when connections are deselected.

        Deferred by one event-loop turn rather than done inline: a
        QGraphicsScene emits ``selectionChanged`` from its destructor
        as it deletes selected items, and touching the scene from the
        slot at that moment segfaults before any Python guard can run.
        By the time the deferred call executes the scene is either
        alive or fully gone (``self.scene()`` is None).
        """
        # With the view as context, Qt drops the call if the view is
        # destroyed first. Without it the timer fired into a deleted view
        # (``Internal C++ object (DiagramView) already deleted``).
        from PySide6.QtCore import QTimer
        QTimer.singleShot(0, self, self._prune_stale_waypoint_selection)

    def _prune_stale_waypoint_selection(self) -> None:
        try:
            if self.scene() is None:
                return
            scene_items = self._diagram_scene.selectedItems()
        except RuntimeError:            # view or scene already deleted
            return
        selected_conn_ids = set()
        for item in scene_items:
            if isinstance(item, ConnectionItem):
                selected_conn_ids.add(item.instance_id)
        stale = [cid for cid in self._selected_waypoint_set if cid not in selected_conn_ids]
        for cid in stale:
            del self._selected_waypoint_set[cid]
            self._selected_waypoint_conns.pop(cid, None)

    def _find_selected_waypoint_at(self, scene_pos: QPointF):
        """Check if scene_pos is near a waypoint in the unified selection.

        Returns (ConnectionItem, waypoint_index) or (None, None).
        """
        from diagrammer.utils.geometry import point_distance
        tolerance = self.pick_tolerance(16.0)
        for conn_id, indices in self._selected_waypoint_set.items():
            conn = self._selected_waypoint_conns.get(conn_id)
            if conn is None:
                continue
            for idx in indices:
                if 0 <= idx < len(conn.vertices):
                    if point_distance(scene_pos, conn.vertices[idx]) < tolerance:
                        return conn, idx
        return None, None

    def _find_any_waypoint_at(self, scene_pos: QPointF):
        """Find any waypoint handle near scene_pos on any selected connection."""
        for item in self._diagram_scene.selectedItems():
            if isinstance(item, ConnectionItem):
                wi = item._find_waypoint_at(scene_pos)
                if wi is not None:
                    return item, wi
        return None, None

    # -- Properties --

    @property
    def grid_spacing(self) -> float:
        return self._grid_spacing

    @grid_spacing.setter
    def grid_spacing(self, value: float) -> None:
        self._grid_spacing = max(1.0, value)
        self.viewport().update()

    @property
    def grid_visible(self) -> bool:
        return self._grid_visible

    @grid_visible.setter
    def grid_visible(self, value: bool) -> None:
        self._grid_visible = value
        self.viewport().update()

    @property
    def snap_enabled(self) -> bool:
        return self._snap_enabled

    @snap_enabled.setter
    def snap_enabled(self, value: bool) -> None:
        self._snap_enabled = value

    @property
    def zoom_window_mode(self) -> bool:
        return self._zoom_window_mode

    @zoom_window_mode.setter
    def zoom_window_mode(self, value: bool) -> None:
        if value and self._direct_select:
            self.direct_select = False
        self._zoom_window_mode = value
        if value:
            self.setDragMode(QGraphicsView.DragMode.NoDrag)
            # Override cursor for zoom mode (setDragMode→_update_cursor skips zoom)
            zoom_cursor = self._make_zoom_cursor(zoom_in=True)
            self.setCursor(zoom_cursor)
            self.viewport().setCursor(zoom_cursor)
        else:
            # Clean up any in-progress zoom rect
            if self._zoom_rect_item:
                self.scene().removeItem(self._zoom_rect_item)
                self._zoom_rect_item = None
            self._zoom_rect_start = None
            # Restore normal drag mode — _update_cursor handles the cursor
            self.setDragMode(QGraphicsView.DragMode.RubberBandDrag)
        # Notify main window to update mode label and checkbox
        self._diagram_scene.mode_changed.emit(self._diagram_scene.mode)

    @staticmethod
    def _make_zoom_cursor(zoom_in: bool = True):
        """Create a magnifying glass cursor with + or - sign."""
        from PySide6.QtGui import QCursor, QPixmap
        size = 28
        pixmap = QPixmap(size, size)
        pixmap.fill(Qt.GlobalColor.transparent)
        p = QPainter(pixmap)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        # Lens circle
        p.setPen(QPen(QColor(0, 0, 0), 2))
        p.setBrush(QBrush(QColor(255, 255, 255, 160)))
        p.drawEllipse(1, 1, 18, 18)
        # Handle
        p.setPen(QPen(QColor(60, 60, 60), 3))
        p.drawLine(16, 16, 25, 25)
        # Plus or minus sign inside the lens
        p.setPen(QPen(QColor(0, 0, 0), 2))
        p.drawLine(7, 10, 13, 10)  # horizontal bar (both + and -)
        if zoom_in:
            p.drawLine(10, 7, 10, 13)  # vertical bar (+ only)
        p.end()
        return QCursor(pixmap, 10, 10)

    @property
    def trace_routing(self) -> bool:
        return self._trace_routing

    @trace_routing.setter
    def trace_routing(self, value: bool) -> None:
        if value and self._direct_select:
            self.direct_select = False
        self._trace_routing = value
        self._trace_vertices.clear()
        if not value and self._diagram_scene.is_connecting:
            self._diagram_scene._cancel_connection()
        self._update_cursor()

    @property
    def direct_select(self) -> bool:
        """True while the Direct Select tool (wire segments) is on."""
        return self._direct_select

    @direct_select.setter
    def direct_select(self, value: bool) -> None:
        from diagrammer.canvas.segment_select import clear_segment_selection
        value = bool(value)
        if value == self._direct_select:
            return
        self._cancel_direct_gesture()
        if value:
            self._enter_select_mode()
            # The tool works on segments; a whole-wire selection left
            # standing would take Delete and arrow keys away from them.
            self._diagram_scene.clearSelection()
            self._direct_select = True
            self.setDragMode(QGraphicsView.DragMode.NoDrag)
        else:
            self._direct_select = False
            clear_segment_selection(self._diagram_scene)
            self.setDragMode(QGraphicsView.DragMode.RubberBandDrag)
        self._set_direct_hover(None)
        self._update_cursor()
        # The Tool chip and the menu check follow the scene's signal.
        self._diagram_scene.mode_changed.emit(self._diagram_scene.mode)

    def _watch_scene_selection(self, scene) -> None:
        self._watched_scene = scene
        if scene is not None:
            scene.selectionChanged.connect(self._on_scene_selection_changed)

    def setScene(self, scene) -> None:  # noqa: N802
        """Swap scenes, letting go of the old one's selection signal first.

        A QGraphicsScene emits ``selectionChanged`` from its destructor
        as it deletes selected items. If this view is still connected,
        the slot runs against a half-destroyed scene and the process
        segfaults before any Python guard can fire. Disconnecting here
        means ``view.setScene(None)`` is a safe way to tear a canvas
        down in any order, which the tests rely on.
        """
        old = getattr(self, "_watched_scene", None)
        if old is not None:
            try:
                old.selectionChanged.disconnect(self._on_scene_selection_changed)
            except (RuntimeError, TypeError):
                pass
        super().setScene(scene)
        self._watch_scene_selection(scene)

    def setDragMode(self, mode) -> None:  # noqa: N802, ANN001
        """Override to re-apply the mode-appropriate cursor after Qt resets it."""
        super().setDragMode(mode)
        self._update_cursor()

    def _update_cursor(self) -> None:
        """Set the cursor to match the current interaction mode."""
        if self._zoom_window_mode:
            return  # zoom window manages its own cursor
        if self._panning:
            return  # pan manages its own cursor
        cursor = self._tool_cursor_shape()
        self.setCursor(cursor)
        self.viewport().setCursor(cursor)

    def _tool_cursor_shape(self):
        if self._direct_select:
            return _direct_select_cursor()
        return (Qt.CursorShape.CrossCursor if self._trace_routing
                else Qt.CursorShape.ArrowCursor)

    def _reassert_tool_cursor(self, event) -> None:
        """Put the tool's cursor back once the pointer is off any item that
        has a cursor of its own.

        Hovering an item with a cursor (a port, a wire, a stretch handle)
        makes QGraphicsView remember the viewport's cursor and restore that
        remembered cursor when the pointer leaves. If the tool changed in
        between (W or Esc pressed over a port), the restored cursor is the
        *old* tool's, and stays until something else resets it.
        """
        if (event.buttons() != Qt.MouseButton.NoButton
                or self._zoom_window_mode or self._panning
                or self._placement is not None):
            return
        pos = event.position().toPoint()
        if any(it.hasCursor() for it in self.items(pos)):
            return
        want = self._tool_cursor_shape()
        want_shape = want.shape() if hasattr(want, "shape") else want
        if self.viewport().cursor().shape() != want_shape:
            self.viewport().setCursor(want)

    def current_scale(self) -> float:
        return self.transform().m11()

    def pick_tolerance(self, pixels: float) -> float:
        """Convert a screen-pixel pick/snap tolerance to scene units.

        Hit targets and snap distances should be constant on screen: a
        fixed scene-unit tolerance is untouchable zoomed out and grabby
        zoomed in.
        """
        return pixels / max(self.current_scale(), 1e-6)

    def snap(self, scene_pos: QPointF) -> QPointF:
        return snap_to_grid(scene_pos, self._grid_spacing)

    def _snap_if_enabled(self, scene_pos: QPointF) -> QPointF:
        if self._snap_enabled:
            return self.snap(scene_pos)
        return scene_pos

    def _find_wire_endpoint_for_extend(self, scene_pos: QPointF):
        """Find an existing wire endpoint near *scene_pos* for extension.

        Returns (ConnectionItem, end_name, port) where end_name is 'source'
        or 'target', or (None, '', None) if nothing nearby.
        """
        from diagrammer.utils.geometry import point_distance
        ENDPOINT_SNAP = 15.0  # screen px
        best_conn = None
        best_end = ""
        best_port = None
        best_dist = self.pick_tolerance(ENDPOINT_SNAP)
        scene = self._diagram_scene
        for item in scene.items():
            if not isinstance(item, ConnectionItem):
                continue
            for end_name, port in [("source", item.source_port), ("target", item.target_port)]:
                # Only a free end extends. Extending one wire out of a
                # corner join or tee would detach the others from it;
                # the caller branches from that junction instead.
                if not scene.is_free_end(port):
                    continue
                d = point_distance(scene_pos, port.scene_center())
                if d < best_dist:
                    best_dist = d
                    best_conn = item
                    best_end = end_name
                    best_port = port
        return best_conn, best_end, best_port

    def _shared_junction_port_at(self, scene_pos: QPointF):
        """The port of a junction near *scene_pos* that two or more wires
        already share (a corner join or a tee), or None.

        A trace started there branches from it, so the junction becomes
        a real tee instead of a second junction stacked on top of it.
        """
        from diagrammer.items.junction_item import JunctionItem
        from diagrammer.utils.geometry import point_distance
        scene = self._diagram_scene
        best_port = None
        best_dist = self.pick_tolerance(15.0)
        for item in scene.items():
            if not isinstance(item, JunctionItem):
                continue
            port = item.port
            if len(scene.connections_on_port(port)) < 2:
                continue
            d = point_distance(scene_pos, port.scene_center())
            if d < best_dist:
                best_dist = d
                best_port = port
        return best_port

    # Modifiers while a wire is being drawn. Shift asks for the fine grid
    # (``fine_grid_step``); Ctrl (Cmd on macOS) locks the segment to
    # horizontal or vertical. Not Alt: on Windows a bare Alt press and
    # release hands focus to the menu bar.
    _WIRE_FINE_MOD = Qt.KeyboardModifier.ShiftModifier
    _WIRE_HV_MOD = Qt.KeyboardModifier.ControlModifier

    def _wire_origin(self) -> QPointF | None:
        """The fixed end of the segment being drawn: the last anchor, or
        the port the wire started from."""
        if self._trace_vertices:
            return self._trace_vertices[-1]
        port = self._diagram_scene._connecting_from_port
        return port.scene_center() if port is not None else None

    def wire_landing_point(self, cursor: QPointF, modifiers) -> QPointF:
        """Where an anchor placed with the cursor at *cursor* lands.

        This one point is both what the rubber band draws as the wire's
        free end and what a click puts down, so the preview never lies.
        With grid snapping on it is a grid point (the fine grid with
        Shift). A Ctrl lock or an angle-snap ray keeps the segment on its
        line and snaps the distance along it instead, so a wire leaving an
        off-grid port horizontally stays straight. Port and wire targets
        are decided by the scene and win over all of this.
        """
        import math
        step = self._grid_spacing
        if modifiers & self._WIRE_FINE_MOD:
            step = fine_grid_step(step)
        snap = self._snap_enabled and step > 0

        def q(v: float) -> float:
            return round(v / step) * step if snap else v

        origin = self._wire_origin()
        if origin is None:
            return QPointF(q(cursor.x()), q(cursor.y()))
        dx = cursor.x() - origin.x()
        dy = cursor.y() - origin.y()

        if modifiers & self._WIRE_HV_MOD:
            if abs(dx) >= abs(dy):
                return QPointF(q(cursor.x()), origin.y())
            return QPointF(origin.x(), q(cursor.y()))

        if self._angle_snap and math.hypot(dx, dy) >= 1.0:
            inc = self._angle_snap_increment or 90.0
            ang = round(math.degrees(math.atan2(dy, dx)) / inc) * inc
            quarter = ang / 90.0
            if abs(quarter - round(quarter)) < 1e-6:
                # Horizontal or vertical ray.
                if round(quarter) % 2 == 0:
                    return QPointF(q(cursor.x()), origin.y())
                return QPointF(origin.x(), q(cursor.y()))
            if abs(quarter * 2 - round(quarter * 2)) < 1e-6:
                # Diagonal: equal steps on both axes, snapped per axis.
                rad = math.radians(ang)
                sx = 1.0 if math.cos(rad) > 0 else -1.0
                sy = 1.0 if math.sin(rad) > 0 else -1.0
                d = q((dx * sx + dy * sy) / 2.0)
                return QPointF(origin.x() + sx * d, origin.y() + sy * d)
            # Any other ray can't meet the grid: keep the snapped
            # point's distance along it, as anchors always have.
            sp = QPointF(q(cursor.x()), q(cursor.y()))
            dist = math.hypot(sp.x() - origin.x(), sp.y() - origin.y())
            rad = math.radians(ang)
            return QPointF(origin.x() + dist * math.cos(rad),
                           origin.y() + dist * math.sin(rad))

        return QPointF(q(cursor.x()), q(cursor.y()))

    def _refresh_wire_preview(self, modifiers=None) -> None:
        """Redraw the in-progress wire at the last cursor position, e.g.
        after a modifier changed or an anchor was taken back."""
        if not self._diagram_scene.is_connecting:
            return
        pos = self._last_wire_cursor
        if pos is None:
            port = self._diagram_scene._connecting_from_port
            if port is None:
                return
            pos = port.scene_center()
        if modifiers is None:
            from PySide6.QtGui import QGuiApplication
            modifiers = QGuiApplication.queryKeyboardModifiers()
        self._diagram_scene.update_connection_rubberband(
            pos,
            trace_vertices=self._trace_vertices if self._trace_routing else None,
            free_end=self.wire_landing_point(pos, modifiers),
        )

    def take_back_wire_anchor(self) -> bool:
        """Esc / Backspace while drawing a wire: remove the last anchor,
        or, with none left, drop the wire (trace mode stays on, so a
        second Esc returns to Select). False when no wire is in progress.
        """
        scene = self._diagram_scene
        if not scene.is_connecting:
            return False
        if self._trace_routing and self._trace_vertices:
            self._trace_vertices.pop()
            self._refresh_wire_preview()
            return True
        self._trace_vertices.clear()
        self._extending_wire = None
        self._extending_end = ""
        scene._cancel_connection()
        self._last_wire_cursor = None
        self.setDragMode(QGraphicsView.DragMode.RubberBandDrag)
        return True

    def zoom_centered(self, factor: float) -> None:
        """Zoom by factor, centered on the current view center."""
        new_scale = self.current_scale() * factor
        if new_scale < ZOOM_MIN or new_scale > ZOOM_MAX:
            return
        center = self.mapToScene(self.viewport().rect().center())
        self.scale(factor, factor)
        new_center = self.mapToScene(self.viewport().rect().center())
        delta = new_center - center
        self.translate(delta.x(), delta.y())

    def zoom_at(self, factor: float, scene_pos: QPointF) -> None:
        """Zoom by factor, keeping scene_pos visually stationary.

        Uses the same anchor technique as the original wheelEvent:
        record the viewport pixel position, scale, then measure how
        that pixel now maps to a different scene point, and translate
        to compensate.
        """
        new_scale = self.current_scale() * factor
        if new_scale < ZOOM_MIN or new_scale > ZOOM_MAX:
            return
        # Convert scene_pos to a viewport pixel BEFORE scaling
        view_point = self.mapFromScene(scene_pos)
        self.scale(factor, factor)
        # That same viewport pixel now maps to a new scene point
        new_scene_pos = self.mapToScene(view_point)
        # Translate so the original scene_pos lands back under that pixel
        delta = new_scene_pos - scene_pos
        self.translate(delta.x(), delta.y())

    # -- Background grid --

    def drawBackground(self, painter: QPainter, rect) -> None:
        super().drawBackground(painter, rect)
        if self._grid_visible:
            from diagrammer.panels.settings_dialog import app_settings
            from diagrammer.utils.polarity import display_color
            draw_grid(
                painter,
                rect,
                self._grid_spacing,
                self.current_scale(),
                minor_color=display_color(app_settings.current_grid_color()),
                major_color=display_color(app_settings.current_grid_major_color()),
            )

    def drawForeground(self, painter: QPainter, rect) -> None:
        """Draw group bounding box and resize handles when a group is selected."""
        super().drawForeground(painter, rect)
        selected = self._diagram_scene.selectedItems()
        if not selected:
            return
        # Check if any selected item belongs to a group
        from diagrammer.commands.group_command import get_top_group
        group_ids = set()
        for item in selected:
            gid = get_top_group(item)
            if gid:
                group_ids.add(gid)
        if not group_ids:
            return
        # Draw a combined bounding box + resize handles for each selected group
        inv_scale = 1.0 / self.current_scale()
        handle_size = 8.0 * inv_scale
        for gid in group_ids:
            members = self._diagram_scene.get_group_members(gid)
            if len(members) < 2:
                continue
            union = QRectF()
            for m in members:
                union = union.united(m.sceneBoundingRect())
            if union.isNull():
                continue
            margin = 4.0 * inv_scale
            box = union.adjusted(-margin, -margin, margin, margin)
            # Dashed selection rectangle
            pen = QPen(QColor(0, 120, 215, 120), 1.0 * inv_scale)
            pen.setDashPattern([6, 4])
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            painter.setPen(pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRect(box)
            # Resize handles (8 squares)
            painter.setPen(QPen(QColor(0, 120, 215), 1.0 * inv_scale))
            painter.setBrush(QBrush(QColor(255, 255, 255)))
            hs = handle_size
            for hp in self._group_handle_positions(box):
                painter.drawRect(QRectF(hp.x() - hs / 2, hp.y() - hs / 2, hs, hs))

    # -- Group resize helpers --

    @staticmethod
    def _group_handle_positions(box: QRectF) -> list[QPointF]:
        """8 handle positions (TL, TC, TR, ML, MR, BL, BC, BR) for a rect."""
        x, y, w, h = box.x(), box.y(), box.width(), box.height()
        return [
            QPointF(x, y), QPointF(x + w / 2, y), QPointF(x + w, y),
            QPointF(x, y + h / 2), QPointF(x + w, y + h / 2),
            QPointF(x, y + h), QPointF(x + w / 2, y + h), QPointF(x + w, y + h),
        ]

    def _group_handle_hit(self, scene_pos: QPointF):
        """Test if scene_pos hits a group resize handle.

        Returns (group_id, handle_index, group_box) or (None, -1, None).
        """
        from diagrammer.commands.group_command import get_top_group
        selected = self._diagram_scene.selectedItems()
        if not selected:
            return None, -1, None
        inv_scale = 1.0 / self.current_scale()
        hit_radius = 10.0 * inv_scale
        margin = 4.0 * inv_scale
        group_ids = set()
        for item in selected:
            gid = get_top_group(item)
            if gid:
                group_ids.add(gid)
        for gid in group_ids:
            members = self._diagram_scene.get_group_members(gid)
            if len(members) < 2:
                continue
            union = QRectF()
            for m in members:
                union = union.united(m.sceneBoundingRect())
            if union.isNull():
                continue
            box = union.adjusted(-margin, -margin, margin, margin)
            for i, hp in enumerate(self._group_handle_positions(box)):
                if abs(scene_pos.x() - hp.x()) < hit_radius and abs(scene_pos.y() - hp.y()) < hit_radius:
                    return gid, i, union  # return content rect, not margin box
        return None, -1, None

    def _snapshot_group_members(self, gid: str) -> list[tuple]:
        """Capture position, size, scene center, scale, and vertices for all group members."""
        from diagrammer.items.connection_item import ConnectionItem
        from diagrammer.items.svg_image_item import SvgImageItem
        from diagrammer.items.shape_item import ShapeItem, LineItem
        snaps = []
        for m in self._diagram_scene.get_group_members(gid):
            pos = QPointF(m.pos())
            center = m.sceneBoundingRect().center()
            orig_scale = m.scale()
            w = getattr(m, '_width', None) or getattr(m, 'image_width', None)
            h = getattr(m, '_height', None) or getattr(m, 'image_height', None)
            verts = [QPointF(v) for v in m.vertices] if isinstance(m, ConnectionItem) else None
            # For LineItem, capture start/end points
            if isinstance(m, LineItem):
                w = QPointF(m._start)
                h = QPointF(m._end)
            snaps.append((m, pos, center, orig_scale, w, h, verts))
        return snaps

    def _apply_group_resize(self, anchor: QPointF, sx: float, sy: float) -> None:
        """Scale all group members' positions and sizes relative to anchor.

        Uses each item's sceneBoundingRect center (not pos()) to compute
        the move delta, so rotated/transformed items stay visually coherent.
        Items that support explicit resize (SvgImageItem, ShapeItem) get
        width/height scaled; others (ComponentItem, etc.) get setScale().
        """
        from diagrammer.items.connection_item import ConnectionItem
        from diagrammer.items.svg_image_item import SvgImageItem
        from diagrammer.items.shape_item import ShapeItem, LineItem

        # Uniform scale for items that use setScale()
        uniform = max(sx, sy) if sx == sy else (sx + sy) / 2.0

        for m, orig_pos, orig_center, orig_scale, orig_w, orig_h, orig_verts in self._group_resize_member_starts:
            # Where this item's visual center should end up
            desired_cx = anchor.x() + (orig_center.x() - anchor.x()) * sx
            desired_cy = anchor.y() + (orig_center.y() - anchor.y()) * sy

            if isinstance(m, ConnectionItem) and orig_verts is not None:
                new_verts = []
                for v in orig_verts:
                    new_verts.append(QPointF(
                        anchor.x() + (v.x() - anchor.x()) * sx,
                        anchor.y() + (v.y() - anchor.y()) * sy,
                    ))
                m._set_waypoints_from_scene(new_verts)
                m.update_route()
                continue

            # 1) Restore original state so we can measure correctly
            m.setPos(orig_pos)
            m.setScale(orig_scale)
            if isinstance(m, SvgImageItem) and isinstance(orig_w, (int, float)):
                m.prepareGeometryChange()
                m._width = orig_w
                m._height = orig_h
            elif isinstance(m, ShapeItem) and isinstance(orig_w, (int, float)):
                m.prepareGeometryChange()
                m._width = orig_w
                m._height = orig_h
            elif isinstance(m, LineItem) and isinstance(orig_w, QPointF):
                m.prepareGeometryChange()
                m._start = QPointF(orig_w)
                m._end = QPointF(orig_h)

            # 2) Apply size/scale changes
            if isinstance(m, SvgImageItem) and isinstance(orig_w, (int, float)):
                m.prepareGeometryChange()
                m._width = max(10.0, orig_w * sx)
                m._height = max(10.0, orig_h * sy)
            elif isinstance(m, LineItem) and isinstance(orig_w, QPointF):
                m.prepareGeometryChange()
                m._start = QPointF(orig_w.x() * sx, orig_w.y() * sy)
                m._end = QPointF(orig_h.x() * sx, orig_h.y() * sy)
            elif isinstance(m, ShapeItem) and isinstance(orig_w, (int, float)):
                m.prepareGeometryChange()
                m._width = max(10.0, orig_w * sx)
                m._height = max(10.0, orig_h * sy)
            else:
                m.setScale(orig_scale * uniform)

            # 3) Ask Qt where the center is NOW (after size/scale change
            #    but before position change), then nudge pos to place it
            #    at the desired center.
            current_center = m.sceneBoundingRect().center()
            nudge_x = desired_cx - current_center.x()
            nudge_y = desired_cy - current_center.y()
            m.setPos(orig_pos.x() + nudge_x, orig_pos.y() + nudge_y)

            m.update()

        self._diagram_scene.update_connections()

    def _finalize_group_resize(self) -> None:
        """Push an undo command that captures the before/after state of a group resize."""
        from PySide6.QtGui import QUndoCommand
        from diagrammer.items.connection_item import ConnectionItem
        from diagrammer.items.svg_image_item import SvgImageItem

        class _GroupResizeCommand(QUndoCommand):
            def __init__(self, members_before, scene):
                super().__init__()
                self.setText("Resize group")
                self._scene = scene
                # Capture before and after state for each member
                self._states = []
                for m, orig_pos, orig_center, orig_scale, orig_w, orig_h, orig_verts in members_before:
                    after_pos = QPointF(m.pos())
                    after_scale = m.scale()
                    after_w = getattr(m, '_width', None) or getattr(m, 'image_width', None)
                    after_h = getattr(m, '_height', None) or getattr(m, 'image_height', None)
                    after_verts = [QPointF(v) for v in m.vertices] if isinstance(m, ConnectionItem) else None
                    self._states.append((
                        m, orig_pos, orig_scale, orig_w, orig_h, orig_verts,
                        after_pos, after_scale, after_w, after_h, after_verts,
                    ))

            def redo(self):
                for (m, _, _, _, _, _,
                     a_pos, a_scale, a_w, a_h, a_verts) in self._states:
                    m.setPos(a_pos)
                    m.setScale(a_scale)
                    if isinstance(m, SvgImageItem) and a_w is not None:
                        m.prepareGeometryChange()
                        m._width = a_w
                        m._height = a_h
                        m.update()
                    elif isinstance(m, ConnectionItem) and a_verts is not None:
                        m._set_waypoints_from_scene(a_verts)
                        m.update_route()
                self._scene.update_connections()

            def undo(self):
                for (m, o_pos, o_scale, o_w, o_h, o_verts,
                     _, _, _, _, _) in self._states:
                    m.setPos(o_pos)
                    m.setScale(o_scale)
                    if isinstance(m, SvgImageItem) and isinstance(o_w, (int, float)):
                        m.prepareGeometryChange()
                        m._width = o_w
                        m._height = o_h
                        m.update()
                    elif isinstance(m, ConnectionItem) and o_verts is not None:
                        m._set_waypoints_from_scene(o_verts)
                        m.update_route()
                self._scene.update_connections()

        # Only push if something actually changed
        changed = any(
            m.pos() != orig_pos or m.scale() != orig_scale
            for m, orig_pos, _, orig_scale, _, _, _ in self._group_resize_member_starts
        )
        if changed:
            cmd = _GroupResizeCommand(self._group_resize_member_starts, self._diagram_scene)
            self._diagram_scene.undo_stack.push(cmd)

    # -- Scroll / Zoom --

    def event(self, event) -> bool:
        """Handle gesture events (pinch-to-zoom on trackpad)."""
        from PySide6.QtCore import QEvent
        if event.type() == QEvent.Type.Gesture:
            return self._handle_gesture(event)
        # While a wire is being drawn, Esc and Backspace / Delete take back
        # anchors. Claim them before the window's Delete action sees them,
        # or Backspace would delete the selection mid-wire.
        if (event.type() == QEvent.Type.ShortcutOverride
                and self._diagram_scene.is_connecting
                and event.key() in (Qt.Key.Key_Escape, Qt.Key.Key_Backspace,
                                    Qt.Key.Key_Delete)
                and not event.modifiers()):
            event.accept()
            return True
        return super().event(event)

    def viewportEvent(self, event) -> bool:
        """A placed part's tooltip is its library name, after the delay set
        in Settings (``hover_name_delay_ms``) rather than Qt's own."""
        from PySide6.QtCore import QEvent
        kind = event.type()
        if kind in (QEvent.Type.MouseMove, QEvent.Type.HoverMove):
            self._restart_name_timer()
        elif kind == QEvent.Type.Leave:
            self._stop_name_timer()
        elif kind == QEvent.Type.ToolTip and self._part_name_wanted(event.pos()):
            # Ours comes from the timer; don't let Qt's delay pop a second.
            return True
        return super().viewportEvent(event)

    def _restart_name_timer(self) -> None:
        from PySide6.QtWidgets import QApplication

        from diagrammer.panels.hover_names import hover_name_delay_ms, hover_names_on
        if not hover_names_on() or QApplication.mouseButtons():
            self._stop_name_timer()
            return
        timer = getattr(self, "_name_timer", None)
        if timer is None:
            from PySide6.QtCore import QTimer
            timer = self._name_timer = QTimer(self)
            timer.setSingleShot(True)
            timer.timeout.connect(self._show_part_name)
        timer.start(hover_name_delay_ms())

    def _stop_name_timer(self) -> None:
        timer = getattr(self, "_name_timer", None)
        if timer is not None:
            timer.stop()

    def _part_under(self, viewport_pos) -> ComponentItem | None:
        """The placed part at *viewport_pos*, counting its ports and labels."""
        item = self._item_at_pos(QPointF(viewport_pos))
        while item is not None and not isinstance(item, ComponentItem):
            item = item.parentItem()
        return item

    def _part_name_wanted(self, viewport_pos) -> bool:
        from diagrammer.panels.hover_names import hover_names_on
        return hover_names_on() and self._part_under(viewport_pos) is not None

    def _show_part_name(self) -> bool:
        """Show the name of the part under the pointer, if there is one."""
        from PySide6.QtGui import QCursor
        from PySide6.QtWidgets import QApplication, QToolTip

        from diagrammer.panels.hover_names import canvas_tip, hover_names_on
        if not hover_names_on() or QApplication.mouseButtons():
            return False
        gpos = QCursor.pos()
        vpos = self.viewport().mapFromGlobal(gpos)
        if not self.viewport().rect().contains(vpos):
            return False
        part = self._part_under(vpos)
        if part is None:
            return False
        # Held while the pointer stays over the part, gone once it leaves.
        rect = self.mapFromScene(part.sceneBoundingRect()).boundingRect()
        QToolTip.showText(gpos, canvas_tip(part.component_def),
                          self.viewport(), rect)
        return True

    def _handle_gesture(self, event) -> bool:
        from PySide6.QtWidgets import QPinchGesture
        pinch = event.gesture(Qt.GestureType.PinchGesture)
        if pinch is not None:
            flags = pinch.changeFlags()
            if flags & QPinchGesture.ChangeFlag.ScaleFactorChanged:
                factor = pinch.scaleFactor()
                center = self.mapToScene(self.mapFromGlobal(pinch.centerPoint().toPoint()))
                self.zoom_at(factor, center)
            return True
        return False

    def wheelEvent(self, event) -> None:
        # Pinch-to-zoom on trackpad (phase-based gesture)
        if event.phase() in (Qt.ScrollPhase.NoScrollPhase,):
            # Discrete mouse wheel: zoom toward cursor
            angle = event.angleDelta().y()
            if angle == 0:
                return
            factor = ZOOM_FACTOR if angle > 0 else 1.0 / ZOOM_FACTOR
            cursor_scene_pos = self.mapToScene(event.position().toPoint())
            self.zoom_at(factor, cursor_scene_pos)
            return

        # Trackpad two-finger scroll: pan (like graphulator)
        dx = event.pixelDelta().x()
        dy = event.pixelDelta().y()
        if dx == 0 and dy == 0:
            # Fall back to angle delta if pixel delta unavailable
            dx = event.angleDelta().x()
            dy = event.angleDelta().y()
        if dx != 0 or dy != 0:
            scale = self.current_scale()
            self.translate(dx / scale, dy / scale)

    # -- Mouse event handling --

    def _item_at_pos(self, viewport_pos) -> object:
        """Return the top scene item at the position, skipping rubberband overlays."""
        scene_pos = self.mapToScene(viewport_pos.toPoint() if hasattr(viewport_pos, 'toPoint') else viewport_pos)
        # Use items() to get all items at the position, then skip overlays
        first = None
        for item in self.scene().items(scene_pos, Qt.ItemSelectionMode.IntersectsItemShape,
                                        Qt.SortOrder.DescendingOrder, self.transform()):
            # Skip rubberband path and dot overlays
            if item is self._diagram_scene._rubberband_path:
                continue
            if item in self._diagram_scene._rubberband_dots:
                continue
            if first is None:
                first = item
            # A junction under the cursor outranks the wires meeting
            # there. Wires stack just above junctions and carry a hit
            # halo wider than the junction's pick disc, so by z-order a
            # free end could never be grabbed through its own wire.
            if isinstance(item, JunctionItem):
                return item
            if not isinstance(item, ConnectionItem):
                return item
        if first is not None:
            return first

        # Fallback: check AnnotationItems by bounding rect manually.
        # When math is rendered, QGraphicsTextItem's internal shape may be
        # empty (document cleared), so scene.items() misses them even though
        # our shape() override returns the full rect.
        for item in self.scene().items():
            if isinstance(item, AnnotationItem):
                if item.mapToScene(item.boundingRect()).containsPoint(scene_pos, Qt.FillRule.WindingFill):
                    return item
        return None

    def mousePressEvent(self, event) -> None:
        if self._placement is not None and self._placement.press(event):
            event.accept()
            return
        # Zoom window mode — start rectangle (don't change selection)
        if self._zoom_window_mode and event.button() == Qt.MouseButton.LeftButton:
            self._zoom_rect_start = self.mapToScene(event.position().toPoint())
            # Save current selection so we can restore it after super() runs
            self._zoom_saved_selection = list(self._diagram_scene.selectedItems())
            from PySide6.QtWidgets import QGraphicsRectItem
            self._zoom_rect_item = QGraphicsRectItem(QRectF(self._zoom_rect_start, self._zoom_rect_start))
            self._zoom_rect_item.setPen(QPen(QColor(0, 120, 215, 180), 1.0, Qt.PenStyle.DashLine))
            self._zoom_rect_item.setBrush(QBrush(QColor(0, 120, 215, 30)))
            self._zoom_rect_item.setZValue(200)
            self.scene().addItem(self._zoom_rect_item)
            event.accept()
            # Restore selection in case Qt cleared it
            for item in self._zoom_saved_selection:
                item.setSelected(True)
            return

        if self._direct_select and event.button() == Qt.MouseButton.LeftButton:
            self._direct_press_event(event)
            event.accept()
            return

        # Middle-click pan
        if event.button() == Qt.MouseButton.MiddleButton:
            self._panning = True
            self._pan_start = event.position()
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
            # Temporarily disable rubber-band during pan
            self.setDragMode(QGraphicsView.DragMode.NoDrag)
            event.accept()
            return

        # Right-click during connection → cancel
        if event.button() == Qt.MouseButton.RightButton:
            if self._diagram_scene.is_connecting:
                self._trace_vertices.clear()
                self._extending_wire = None
                self._extending_end = ""
                self._diagram_scene._cancel_connection()
                event.accept()
                return
            self._select_for_context_menu(event.position())
            event.accept()
            return

        if event.button() == Qt.MouseButton.LeftButton:
            item = self._item_at_pos(event.position())
            scene_pos = self.mapToScene(event.position().toPoint())

            # Group resize handle check — before any item-specific handling
            gid, hi, gbox = self._group_handle_hit(scene_pos)
            if gid is not None and hi >= 0:
                self._group_resizing = True
                self._group_resize_handle = hi
                self._group_resize_gid = gid
                self._group_resize_start_rect = QRectF(gbox)
                self._group_resize_start_mouse = QPointF(scene_pos)
                self._group_resize_member_starts = self._snapshot_group_members(gid)
                self.setDragMode(QGraphicsView.DragMode.NoDrag)
                event.accept()
                return

            # -- Component label: a label being edited takes its own clicks;
            # a plain click selects the part and drags just the label; any
            # other click acts on the part, as a port click does.
            if isinstance(item, ComponentLabelItem):
                if item.is_editing:
                    super().mousePressEvent(event)
                    return
                if not self._trace_routing and not event.modifiers():
                    comp = item.component
                    if not comp.isSelected():
                        self._diagram_scene.clearSelection()
                        comp.setSelected(True)
                        self._expand_group_selection(comp)
                    self._label_drag = (item, scene_pos, item.state)
                    self.setDragMode(QGraphicsView.DragMode.NoDrag)
                    event.accept()
                    return
                item = item.component

            # Resolve PortItem to its parent component for drag/selection
            # purposes (ports sit at z=10, above their parent, so they
            # intercept clicks meant for the component/junction).
            if isinstance(item, PortItem) and not self._trace_routing:
                item = item.component

            # -- Trace routing mode: start from empty space or wire endpoint --
            if self._trace_routing and not self._diagram_scene.is_connecting:
                # Not currently connecting — start a new trace
                if isinstance(item, PortItem):
                    # Clicking a port starts normally
                    pass  # fall through to the port handler below
                elif item is None or not isinstance(item, (PortItem, ComponentItem)):
                    # Check if we're near an existing wire's endpoint
                    snapped = self.wire_landing_point(scene_pos, event.modifiers())
                    ext_conn, ext_end, ext_port = self._find_wire_endpoint_for_extend(snapped)
                    if ext_port is not None:
                        # Enter continuation mode: extend the existing wire
                        self._extending_wire = ext_conn
                        self._extending_end = ext_end
                        self._trace_vertices.clear()
                        self._diagram_scene.begin_connection(ext_port)
                        self.setDragMode(QGraphicsView.DragMode.NoDrag)
                        event.accept()
                        return
                    # A corner join or tee: branch from its junction
                    shared = self._shared_junction_port_at(snapped)
                    if shared is not None:
                        self._trace_vertices.clear()
                        self._diagram_scene.begin_connection(shared)
                        self.setDragMode(QGraphicsView.DragMode.NoDrag)
                        event.accept()
                        return
                    # Clicking empty space: create a free junction and start from it
                    from diagrammer.items.junction_item import JunctionItem as _JI
                    junc = _JI()
                    junc.setPos(snapped)
                    self._diagram_scene.addItem(junc)
                    self._diagram_scene.adopt_pending_junction(junc)
                    if hasattr(self._diagram_scene, 'assign_active_layer'):
                        self._diagram_scene.assign_active_layer(junc)
                    self._trace_vertices.clear()
                    self._diagram_scene.begin_connection(junc.port)
                    self.setDragMode(QGraphicsView.DragMode.NoDrag)
                    event.accept()
                    return

            # -- Trace routing mode: place waypoints or finish --
            if self._trace_routing and self._diagram_scene.is_connecting:

                # If a target port is highlighted (green pulse), clicking
                # ANYWHERE finishes the connection to that port — the user
                # doesn't need to click precisely on the small port circle.
                target_port = self._diagram_scene._current_target_port
                if target_port is not None or isinstance(item, PortItem):
                    self._finish_trace(scene_pos)
                    event.accept()
                    return
                elif isinstance(item, ConnectionItem):
                    # Click on an existing wire → finish with junction
                    self._finish_trace(scene_pos)
                    event.accept()
                    return
                else:
                    # Click on empty space → add a waypoint where the
                    # preview showed the free end.
                    snapped = self.wire_landing_point(scene_pos, event.modifiers())
                    self._trace_vertices.append(snapped)
                    event.accept()
                    return

            # -- Ctrl+click on port → toggle alignment selection --
            if isinstance(item, PortItem) and event.modifiers() & Qt.KeyboardModifier.ControlModifier:
                self._diagram_scene.toggle_alignment_port(item)
                event.accept()
                return

            # -- Shift+click on port → set as rotation pivot --
            if isinstance(item, PortItem) and event.modifiers() & Qt.KeyboardModifier.ShiftModifier:
                self._diagram_scene.set_rotation_pivot(item)
                event.accept()
                return

            # -- Click on a port → start connection drag --
            if isinstance(item, PortItem):
                self._trace_vertices.clear()
                self._diagram_scene.begin_connection(item)
                # Disable rubber-band during connection
                self.setDragMode(QGraphicsView.DragMode.NoDrag)
                event.accept()
                return

            # -- Shift+click → toggle multi-select (group-aware) --
            # Exception: if Shift+clicking an already-selected ConnectionItem,
            # let the event pass through so the connection's own handler can
            # do waypoint-level Shift+Click selection.
            if event.modifiers() & Qt.KeyboardModifier.ShiftModifier:
                from diagrammer.items.shape_item import LineItem, ShapeItem
                from diagrammer.items.svg_image_item import SvgImageItem
                if isinstance(item, ConnectionItem) and item.isSelected():
                    pass  # fall through to let ConnectionItem handle waypoint selection
                elif isinstance(item, (ComponentItem, ConnectionItem, ShapeItem, LineItem, JunctionItem, AnnotationItem, SvgImageItem)):
                    if item.isSelected():
                        self._deselect_with_group(item)
                    else:
                        self._select_with_group(item)
                    event.accept()
                    return

            # -- Click on a selected waypoint with components also selected → unified drag --
            elif (not event.modifiers()
                  and self._selected_waypoint_set):
                clicked_wp_conn, clicked_wp_idx = self._find_selected_waypoint_at(scene_pos)
                if clicked_wp_conn is not None:
                    has_components = any(
                        isinstance(i, (ComponentItem, JunctionItem, AnnotationItem))
                        for i in self._diagram_scene.selectedItems()
                    )
                    has_multi_conn_wps = len(self._selected_waypoint_set) > 1
                    if has_components or has_multi_conn_wps:
                        self._setup_unified_drag(scene_pos)
                        event.accept()
                        return

            # -- Ctrl+Alt+click → cycle a free end's (or a part lead end's) dot, or place a
            # direction arrow on a wire --
            # Must precede the Alt+click duplicate branch below: that
            # check is bitwise, so any Alt-containing combo matches it.
            # On a miss the event falls through (the duplicate branch
            # swallows any remaining Alt-combo on an item, so the wire's
            # Alt-ignoring Ctrl+click waypoint-insert can't fire).
            if (event.modifiers() & Qt.KeyboardModifier.AltModifier
                    and event.modifiers() & Qt.KeyboardModifier.ControlModifier):
                end_target = self._free_end_at(scene_pos)
                if end_target is None:
                    end_target = self._lead_end_at(scene_pos)
                if end_target is not None:
                    self._cycle_end_dots([end_target], 1)
                    event.accept()
                    return
                tee = self._tee_junction_at(scene_pos)
                if tee is not None:
                    self._set_junction_dot_hidden(tee, not tee.hide_dot)
                    event.accept()
                    return
                hit = self._diagram_scene.find_wire_at(
                    scene_pos, self.pick_tolerance(15.0))
                if hit is not None:
                    conn, proj = hit
                    conn.add_arrow_at(proj)
                    event.accept()
                    return

            # -- Option/Alt+click → duplicate and drag (selected items or single item) --
            from diagrammer.items.shape_item import (
                LineItem as _AltLineItem,
                ShapeItem as _AltShapeItem,
            )
            from diagrammer.items.svg_image_item import SvgImageItem as _AltSvgItem
            if event.modifiers() & Qt.KeyboardModifier.AltModifier and (
                isinstance(
                    item,
                    (ComponentItem, AnnotationItem, ConnectionItem,
                     _AltShapeItem, _AltLineItem, _AltSvgItem),
                )
            ):
                # For grouped wires, redirect to a component in the group
                if isinstance(item, ConnectionItem) and getattr(item, '_group_id', None):
                    from diagrammer.commands.group_command import get_top_group
                    gid = get_top_group(item)
                    if gid:
                        for m in self._diagram_scene.get_group_members(gid):
                            if isinstance(m, ComponentItem):
                                item = m
                                break
                # For free wires, pass the ConnectionItem directly —
                # _duplicate_selection will auto-include endpoint junctions
                if isinstance(item, ConnectionItem) and not getattr(item, '_group_id', None):
                    pass  # handled inside _duplicate_selection
                # The clone and the move are one undo entry: the
                # "Duplicate" macro stays open across the drag and the
                # release closes it. Undoing just the move used to leave
                # the clones sitting exactly on their originals — an
                # invisible stack that the next drag's port auto-join
                # then wired together pairwise.
                result = self._duplicate_selection(item, scene_pos,
                                                   leave_macro_open=True)
                clones, _cloned_conns = result if result else ([], [])
                if clones:
                    self._drag_macro_open = True
                    self._diagram_scene.clearSelection()
                    # The waypoint selection belongs to the *originals'*
                    # wires; handing it to the clone drag moved those
                    # waypoints along with the copy.
                    self._clear_waypoint_selection()
                    for c in clones:
                        c.setSelected(True)
                    # The clones' own wires are internal to the closure;
                    # nothing else is attached to them yet.
                    self._begin_item_drag(clones[0], clones, scene_pos,
                                          drive_selected_waypoints=False)
                event.accept()
                return

            # (Annotation/shape/line drags are handled by the unified
            # "movable item" branch below — see the isinstance() check
            # that also covers ComponentItem and JunctionItem.)

            # -- Click on a grouped connection → redirect to group drag --
            elif isinstance(item, ConnectionItem) and getattr(item, '_group_id', None):
                from diagrammer.commands.group_command import get_top_group as _conn_gtg
                gid = _conn_gtg(item)
                if gid:
                    members = self._diagram_scene.get_group_members(gid)
                    # Find a movable member to use as drag anchor
                    anchor = None
                    for m in members:
                        if isinstance(m, ComponentItem):
                            anchor = m
                            break
                    if anchor is None:
                        for m in members:
                            if isinstance(m, JunctionItem):
                                anchor = m
                                break
                    if anchor is not None:
                        if isinstance(anchor, ComponentItem):
                            anchor.set_snap_anchor_closest_to(scene_pos)
                        selected = self._expand_group_selection(anchor)
                        group_wires = [
                            m for m in self._diagram_scene.get_group_members(gid)
                            if isinstance(m, ConnectionItem)
                        ]
                        self._begin_item_drag(anchor, selected, scene_pos,
                                              group_wires=group_wires)
                        event.accept()
                        return

            # -- Press on a free wire's body → move the whole wire --
            # A wire (or cable) with nothing attached has no part to grab,
            # so its body is the handle: the drag carries both ends and
            # every bend. Handles, arrows and arms keep their own
            # gestures; Direct Select (A) still slides one segment.
            elif (isinstance(item, ConnectionItem) and not event.modifiers()
                  and self._free_wire_body_hit(item, scene_pos)):
                if not item.isSelected():
                    self._diagram_scene.clearSelection()
                    self._clear_waypoint_selection()
                    item.setSelected(True)
                ends = item.endpoint_junctions()
                self._begin_item_drag(ends[0], [item], scene_pos,
                                      drive_selected_waypoints=False)
                event.accept()
                return

            # -- Click on a movable item → set up group-aware drag --
            # Covers ComponentItem, JunctionItem, AnnotationItem, and
            # ShapeItem/LineItem so that grouped shapes and annotations
            # move in lockstep with the rest of the group instead of
            # drifting off on their own via Qt's default item drag.
            else:
                from diagrammer.items.shape_item import (
                    LineItem as _DragLineItem,
                    ShapeItem as _DragShapeItem,
                )
                from diagrammer.items.svg_image_item import (
                    SvgImageItem as _DragSvgItem,
                )
                _movable_types = (
                    ComponentItem, JunctionItem, AnnotationItem,
                    _DragShapeItem, _DragLineItem, _DragSvgItem,
                )
                # If the click lands on a shape's resize handle or a
                # line's endpoint, defer to the item's own mousePress
                # so resize / endpoint-edit gestures still work.
                _handle_hit = False
                if isinstance(item, (_DragShapeItem, _DragSvgItem)) and item.isSelected():
                    _local = item.mapFromScene(scene_pos)
                    if item._handle_at(_local) is not None:
                        _handle_hit = True
                elif isinstance(item, _DragLineItem) and item.isSelected():
                    _local = item.mapFromScene(scene_pos)
                    if item._endpoint_at(_local) is not None:
                        _handle_hit = True

                if isinstance(item, _movable_types) and not _handle_hit:
                    if isinstance(item, ComponentItem):
                        item.set_snap_anchor_closest_to(scene_pos)

                    # Expand selection to include group members
                    selected = self._expand_group_selection(item)

                    from diagrammer.commands.group_command import get_top_group
                    gid = get_top_group(item)
                    group_wires = [
                        m for m in self._diagram_scene.get_group_members(gid)
                        if isinstance(m, ConnectionItem)
                    ] if gid else []
                    self._begin_item_drag(item, selected, scene_pos,
                                          group_wires=group_wires)

        # Save selection before Qt's default handler clears it (Qt deselects
        # everything on a plain click, but we need multi-select to survive).
        _saved_selection = (
            list(self._diagram_scene.selectedItems())
            if self._drag is not None and len(self._drag.movers) > 1
            else None
        )

        super().mousePressEvent(event)

        # Restore the multi-selection that Qt's click handler cleared
        if _saved_selection is not None:
            for sel_item in _saved_selection:
                if not sel_item.isSelected():
                    sel_item.setSelected(True)

        # After Qt's default selection handling, expand selection to full groups.
        from diagrammer.commands.group_command import get_top_group as _gtg
        for item in list(self._diagram_scene.selectedItems()):
            gid = _gtg(item)
            if gid:
                for m in self._diagram_scene.get_group_members(gid):
                    if not m.isSelected():
                        m.setSelected(True)

        # Sync view-level waypoint selection from ConnectionItems
        # (picks up shift+click waypoint toggles handled by ConnectionItem)
        self._sync_waypoint_selection()

        scene_pos = self.mapToScene(event.position().toPoint())
        self._diagram_scene.cursor_scene_pos_changed.emit(scene_pos.x(), scene_pos.y())

    def mouseMoveEvent(self, event) -> None:
        if self._placement is not None:
            self._placement.move(event)
        if (self._direct_select and not self._panning
                and self._placement is None):
            self._direct_move_event(event)
            event.accept()
            return
        if self._label_drag is not None:
            label, start, st = self._label_drag
            comp = label.component
            now = self.mapToScene(event.position().toPoint())
            d = comp.mapFromScene(now) - comp.mapFromScene(start)
            label.set_state(label.with_changes(
                offset_x=st.offset_x + d.x(), offset_y=st.offset_y + d.y()))
            event.accept()
            return
        # Group resize drag
        if self._group_resizing and self._group_resize_start_mouse is not None:
            scene_pos = self.mapToScene(event.position().toPoint())
            delta = QPointF(scene_pos.x() - self._group_resize_start_mouse.x(),
                            scene_pos.y() - self._group_resize_start_mouse.y())
            r = self._group_resize_start_rect
            hi = self._group_resize_handle

            # Compute new box dimensions based on handle
            new_left, new_top = r.left(), r.top()
            new_right, new_bottom = r.right(), r.bottom()
            # Left handles (0, 3, 5)
            if hi in (0, 3, 5):
                new_left = min(r.left() + delta.x(), r.right() - 10)
            # Right handles (2, 4, 7)
            if hi in (2, 4, 7):
                new_right = max(r.right() + delta.x(), r.left() + 10)
            # Top handles (0, 1, 2)
            if hi in (0, 1, 2):
                new_top = min(r.top() + delta.y(), r.bottom() - 10)
            # Bottom handles (5, 6, 7)
            if hi in (5, 6, 7):
                new_bottom = max(r.bottom() + delta.y(), r.top() + 10)

            # Corner handles: proportional by default, Shift = free-form
            is_corner = hi in (0, 2, 5, 7)
            free_form = bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier)
            if is_corner and not free_form:
                aspect = r.width() / r.height() if r.height() > 0 else 1.0
                nw = new_right - new_left
                nh = new_bottom - new_top
                sw = nw / r.width() if r.width() > 0 else 1.0
                sh = nh / r.height() if r.height() > 0 else 1.0
                if abs(sw - 1.0) >= abs(sh - 1.0):
                    nh = nw / aspect
                else:
                    nw = nh * aspect
                if hi in (0, 5):
                    new_left = new_right - nw
                else:
                    new_right = new_left + nw
                if hi in (0, 2):
                    new_top = new_bottom - nh
                else:
                    new_bottom = new_top + nh

            sx = (new_right - new_left) / r.width() if r.width() > 0 else 1.0
            sy = (new_bottom - new_top) / r.height() if r.height() > 0 else 1.0
            anchor = QPointF(
                new_right if hi in (0, 3, 5) else new_left if hi in (2, 4, 7) else r.left(),
                new_bottom if hi in (0, 1, 2) else new_top if hi in (5, 6, 7) else r.top(),
            )
            # Anchor in original coords for scaling member positions
            orig_anchor = QPointF(
                r.right() if hi in (0, 3, 5) else r.left(),
                r.bottom() if hi in (0, 1, 2) else r.top(),
            )
            self._apply_group_resize(orig_anchor, sx, sy)
            self.viewport().update()
            event.accept()
            return

        # Zoom window — update rectangle
        if self._zoom_window_mode and self._zoom_rect_item and self._zoom_rect_start:
            current = self.mapToScene(event.position().toPoint())
            rect = QRectF(self._zoom_rect_start, current).normalized()
            self._zoom_rect_item.setRect(rect)
            event.accept()
            return

        if self._panning:
            delta = event.position() - self._pan_start
            self._pan_start = event.position()
            self.translate(
                delta.x() / self.current_scale(),
                delta.y() / self.current_scale(),
            )
            event.accept()
            return

        # Update rubber-band polyline during connection drag
        if self._diagram_scene.is_connecting:
            scene_pos = self.mapToScene(event.position().toPoint())
            # The free end is drawn where a click would put the anchor
            # (grid, fine grid with Shift, H/V lock with Ctrl); ports and
            # wires are still found from the raw cursor.
            self._last_wire_cursor = QPointF(scene_pos)
            self._diagram_scene.update_connection_rubberband(
                scene_pos,
                trace_vertices=self._trace_vertices if self._trace_routing else None,
                free_end=self.wire_landing_point(scene_pos, event.modifiers()),
            )
            self._diagram_scene.cursor_scene_pos_changed.emit(scene_pos.x(), scene_pos.y())
            event.accept()
            return

        # Check if a stretch drag is in progress on any dragged component
        _stretch_active = False
        if self._dragging_components:
            for comp in self._dragging_components:
                if (getattr(comp, '_dragging_stretch_h', False) or
                        getattr(comp, '_dragging_stretch_v', False)):
                    _stretch_active = True
                    break

        # If we're handling a position drag ourselves, skip Qt's move.
        # But always call super for stretch drags (handled by ComponentItem)
        # and when not dragging at all (rubber-band, etc.).
        if _stretch_active or not self._dragging_components:
            super().mouseMoveEvent(event)
            self._reassert_tool_cursor(event)

        # Skip position drag code when a stretch drag is active
        if _stretch_active:
            # Just update connections for the stretch
            self._diagram_scene.update_connections()
            return

        # Update connections if components are being dragged
        if self._drag is not None:
            mouse_scene = self.mapToScene(event.position().toPoint())
            if self._drag_mouse_start is None:
                self._drag_mouse_start = mouse_scene
            self._drag.move_to(self._snapped_drag_delta(mouse_scene))

        scene_pos = self.mapToScene(event.position().toPoint())
        self._diagram_scene.cursor_scene_pos_changed.emit(scene_pos.x(), scene_pos.y())

    def mouseReleaseEvent(self, event) -> None:
        if self._swallow_placement_release:
            # The release of the click that placed (or cancelled) a part.
            self._swallow_placement_release = False
            event.accept()
            return
        if self._direct_select and event.button() == Qt.MouseButton.LeftButton:
            self._direct_release_event(event)
            event.accept()
            return
        if self._label_drag is not None and event.button() == Qt.MouseButton.LeftButton:
            label, _start, old = self._label_drag
            self._label_drag = None
            self.setDragMode(QGraphicsView.DragMode.RubberBandDrag)
            new = label.state
            if new != old:
                from diagrammer.commands.label_command import SetLabelStateCommand
                label.set_state(old)
                self._diagram_scene.undo_stack.push(SetLabelStateCommand(
                    label.component, label.name, old, new, "Move Label"))
            event.accept()
            return
        # Zoom window — complete
        if self._zoom_window_mode and event.button() == Qt.MouseButton.LeftButton:
            if self._zoom_rect_item and self._zoom_rect_start:
                rect = self._zoom_rect_item.rect()
                self.scene().removeItem(self._zoom_rect_item)
                self._zoom_rect_item = None
                click_pos = self._zoom_rect_start
                self._zoom_rect_start = None
                if rect.width() > 5 and rect.height() > 5:
                    # Drag box: zoom to fit the rectangle
                    self.fitInView(rect, Qt.AspectRatioMode.KeepAspectRatio)
                else:
                    # Click: zoom in at cursor (Shift+click = zoom out)
                    if event.modifiers() & Qt.KeyboardModifier.ShiftModifier:
                        self.zoom_at(0.5, click_pos)
                    else:
                        self.zoom_at(2.0, click_pos)
                # Stay in zoom mode (don't exit — user can click repeatedly)
            event.accept()
            return

        if event.button() == Qt.MouseButton.MiddleButton and self._panning:
            self._panning = False
            self.setCursor(Qt.CursorShape.ArrowCursor)
            self.setDragMode(QGraphicsView.DragMode.RubberBandDrag)
            event.accept()
            return

        if event.button() == Qt.MouseButton.LeftButton:
            # Finish group resize — push undo command
            if self._group_resizing:
                try:
                    self._finalize_group_resize()
                finally:
                    self._group_resizing = False
                    self._group_resize_handle = -1
                    self._group_resize_gid = None
                    self._group_resize_start_rect = None
                    self._group_resize_start_mouse = None
                    self._group_resize_member_starts = []
                    self.setDragMode(QGraphicsView.DragMode.RubberBandDrag)
                    self.viewport().update()
                event.accept()
                return

            # In trace routing mode, connection finishes on click in mousePressEvent
            if self._trace_routing and self._diagram_scene.is_connecting:
                event.accept()
                return

            # Finish standard connection drag
            if self._diagram_scene.is_connecting:
                release_pos = self.mapToScene(event.position().toPoint())
                self._diagram_scene.finish_connection(cursor_pos=release_pos)
                self.setDragMode(QGraphicsView.DragMode.RubberBandDrag)
                event.accept()
                return

            # Finish the move: one macro from the session's diff, or
            # nothing at all for a click that moved nothing.
            if self._drag is not None:
                session, self._drag = self._drag, None
                self._drag_mouse_start = None
                if self._drag_macro_open:
                    # Alt-drag. An Alt-*click* still means "copy": give
                    # it one grid step so the copy is visible and never
                    # a stack on the original.
                    if not session.changed:
                        g = self._grid_spacing
                        session.move_to(QPointF(g, g))
                    try:
                        session.commit("Move group")
                    finally:
                        self._drag_macro_open = False
                        self._diagram_scene.undo_stack.endMacro()
                else:
                    session.commit("Move group")
                self.setDragMode(QGraphicsView.DragMode.RubberBandDrag)

        super().mouseReleaseEvent(event)

        # After rubber-band selection, expand to full groups — but only
        # include group members whose scene bounding rect intersects the
        # rubber-band area so we don't pull in items far outside the box.
        from diagrammer.commands.group_command import get_top_group as _gtg2
        rb = self._rubber_band_rect
        for item in list(self._diagram_scene.selectedItems()):
            gid = _gtg2(item)
            if gid:
                for m in self._diagram_scene.get_group_members(gid):
                    if not m.isSelected():
                        if rb.isNull() or rb.intersects(m.sceneBoundingRect()):
                            m.setSelected(True)

        # After rubber-band selection, deselect any junction whose center
        # is outside the rubber-band rect (prevents connected junctions from
        # being pulled in when the wire intersects the box but the junction
        # itself doesn't).
        if not rb.isNull():
            from diagrammer.items.junction_item import JunctionItem
            for item in list(self._diagram_scene.selectedItems()):
                if isinstance(item, JunctionItem):
                    if not rb.contains(item.pos()):
                        item.setSelected(False)

        # After rubber-band selection, select waypoints within the rect
        # on ALL selected connections (and also on connections whose waypoints
        # fall inside the rect even if the wire itself wasn't selected).
        if not self._rubber_band_rect.isNull():
            rect = self._rubber_band_rect
            self._selected_waypoint_set.clear()
            self._selected_waypoint_conns.clear()
            # Check all connections in the scene for waypoints inside the rect
            for item in self._diagram_scene.items():
                if not isinstance(item, ConnectionItem):
                    continue
                item._selected_waypoints.clear()
                for idx, wp in enumerate(item.vertices):
                    if rect.contains(wp):
                        item._selected_waypoints.add(idx)
                if item._selected_waypoints:
                    # Ensure the connection is selected so it draws handles
                    if not item.isSelected():
                        item.setSelected(True)
                    self._selected_waypoint_set[item.instance_id] = set(item._selected_waypoints)
                    self._selected_waypoint_conns[item.instance_id] = item
                item.update()
            self._rubber_band_rect = QRectF()  # reset

        # Safety: always restore rubber-band drag mode after any mouse release,
        # in case an operation set NoDrag and didn't restore it.
        if (not self._panning
                and not self._zoom_window_mode
                and not self._diagram_scene.is_connecting
                and self.dragMode() != QGraphicsView.DragMode.RubberBandDrag):
            self.setDragMode(QGraphicsView.DragMode.RubberBandDrag)

    def _finish_trace(self, cursor_pos: QPointF) -> None:
        """Finish a trace route — either extending an existing wire or creating a new one."""
        if self._extending_wire is not None:
            # Extension mode: append new waypoints to the existing wire.
            # If no port is highlighted, resolve a T-junction on a nearby
            # wire; failing that, ignore the click (finishing with no
            # target would otherwise crash in extend_wire).
            target = self._diagram_scene._current_target_port
            if target is None:
                target = self._diagram_scene._try_junction_on_wire(cursor_pos)
            if target is None:
                return
            self._diagram_scene.extend_wire(
                self._extending_wire,
                self._extending_end,
                self._trace_vertices,
                new_target_port=target,
            )
            self._extending_wire = None
            self._extending_end = ""
        else:
            # Normal mode: create a new connection
            self._diagram_scene.finish_connection_with_vertices(
                self._trace_vertices, cursor_pos=cursor_pos,
            )
        self._trace_vertices.clear()

    def _enter_select_mode(self) -> None:
        """Return to Select mode from any other mode."""
        from diagrammer.canvas.scene import InteractionMode
        if self._zoom_window_mode:
            self.zoom_window_mode = False
        if self._direct_select:
            self.direct_select = False
        if self._trace_routing:
            self._trace_routing = False
            self._trace_vertices.clear()
            self._diagram_scene.mode = InteractionMode.SELECT
            self.setDragMode(QGraphicsView.DragMode.RubberBandDrag)
            self._diagram_scene.mode_changed.emit(InteractionMode.SELECT)
            # Uncheck trace mode action in main window
            main_win = self.window()
            if hasattr(main_win, '_trace_mode_act'):
                main_win._trace_mode_act.blockSignals(True)
                main_win._trace_mode_act.setChecked(False)
                main_win._trace_mode_act.blockSignals(False)
        self._extending_wire = None
        self._extending_end = ""
        if self._diagram_scene.is_connecting:
            self._trace_vertices.clear()
            self._diagram_scene._cancel_connection()
            self.setDragMode(QGraphicsView.DragMode.RubberBandDrag)
        self._diagram_scene.clear_rotation_pivot()
        self._diagram_scene.clear_alignment_ports()

    # =====================================================================
    # Direct Select tool — wire segments (canvas/segment_select.py)
    # =====================================================================

    def _direct_wires(self) -> list:
        """Wires the Direct Select tool can pick: visible, on unlocked layers.

        Curved wires are left out: their route is a sampled Bezier, so its
        "segments" are not runs a person drew and cannot be moved as such.
        """
        return [
            i for i in self._diagram_scene.items()
            if isinstance(i, ConnectionItem) and i.isVisible()
            and not i.is_curve
            and i.flags() & QGraphicsItem.GraphicsItemFlag.ItemIsSelectable
        ]

    def _direct_hit(self, scene_pos: QPointF):
        """``(wire, segment index)`` nearest *scene_pos*, or None."""
        from diagrammer.items.connection_item import HIT_TOLERANCE
        from diagrammer.utils.geometry import closest_point_on_segment
        best = None
        best_d = self.pick_tolerance(HIT_TOLERANCE * 2)
        for conn in self._direct_wires():
            for i in range(conn.segment_count()):
                a, b = conn.segment_endpoints(i)
                _, d = closest_point_on_segment(scene_pos, a, b)
                if d < best_d:
                    best_d = d
                    best = (conn, i)
        return best

    def _set_direct_hover(self, hit) -> None:
        from diagrammer.canvas.segment_select import run_span
        old = self._direct_hover_conn
        if old is not None:
            old._direct_hover_span = None
            old.update()
        self._direct_hover_conn = None
        if hit is not None:
            conn, i = hit
            conn._direct_hover_span = run_span(conn.all_points(), i, conn.closed)
            conn.update()
            self._direct_hover_conn = conn

    def _cancel_direct_gesture(self) -> None:
        if self._direct_drag is not None:
            self._direct_drag.move_to(QPointF(0, 0))
            self._direct_drag.finish()
        self._direct_drag = None
        self._direct_press = None
        if self._direct_box_item is not None:
            if self._direct_box_item.scene() is not None:
                self._direct_box_item.scene().removeItem(self._direct_box_item)
            self._direct_box_item = None
        self._direct_box_start = None

    def _direct_press_event(self, event) -> None:
        """Left press with the Direct Select tool."""
        from diagrammer.canvas.segment_select import (
            clear_segment_selection,
            run_span,
            selected_segment_indices,
        )
        scene_pos = self.mapToScene(event.position().toPoint())
        shift = bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier)
        hit = self._direct_hit(scene_pos)
        if hit is not None:
            conn, i = hit
            span = run_span(conn.all_points(), i, conn.closed)
            already = i in selected_segment_indices(conn)
            if shift and already:
                self._remove_direct_span(conn, span)
                return
            if not already:
                if not shift:
                    clear_segment_selection(self._diagram_scene)
                conn._selected_segment_spans.append(span)
                conn.update()
            # A drag from here moves every selected segment; the grabbed
            # run's start is what lands on the grid.
            self._direct_press = (QPointF(scene_pos), QPointF(span[0]))
            return
        if not shift:
            clear_segment_selection(self._diagram_scene)
        from PySide6.QtWidgets import QGraphicsRectItem
        self._direct_box_start = QPointF(scene_pos)
        box = QGraphicsRectItem(QRectF(scene_pos, scene_pos))
        box.setPen(QPen(QColor(0, 120, 215, 200), 0, Qt.PenStyle.DashLine))
        box.setBrush(QBrush(QColor(0, 120, 215, 25)))
        box.setZValue(200)
        self._diagram_scene.addItem(box)
        self._direct_box_item = box

    def _remove_direct_span(self, conn, span) -> None:
        """Deselect the selected run that *span* lies on."""
        from diagrammer.canvas.segment_select import _on_span
        mid = QPointF((span[0].x() + span[1].x()) / 2,
                      (span[0].y() + span[1].y()) / 2)
        conn._selected_segment_spans = [
            s for s in conn._selected_segment_spans
            if not (_on_span(mid, s)
                    or _on_span(QPointF((s[0].x() + s[1].x()) / 2,
                                        (s[0].y() + s[1].y()) / 2), span))
        ]
        conn.update()

    def _direct_move_event(self, event) -> None:
        scene_pos = self.mapToScene(event.position().toPoint())
        if self._direct_box_item is not None and self._direct_box_start is not None:
            self._direct_box_item.setRect(
                QRectF(self._direct_box_start, scene_pos).normalized())
            return
        if self._direct_press is not None:
            from diagrammer.canvas.drag import delta_landing_on_grid
            start, anchor = self._direct_press
            raw = scene_pos - start
            if self._direct_drag is None:
                if max(abs(raw.x()), abs(raw.y())) < self.pick_tolerance(3):
                    return
                from diagrammer.canvas.closure import Closure
                from diagrammer.canvas.drag import DragSession
                from diagrammer.canvas.segment_select import (
                    SegmentsReshape,
                    wires_with_selected_segments,
                )
                wires = wires_with_selected_segments(self._diagram_scene)
                if not wires:
                    self._direct_press = None
                    return
                self._set_direct_hover(None)
                self._direct_drag = DragSession(
                    self._diagram_scene, Closure(),
                    reshape=SegmentsReshape(wires))
            self._direct_drag.move_to(delta_landing_on_grid(
                anchor, raw, self._grid_spacing, enabled=self._snap_enabled))
            self.viewport().update()
            return
        if event.buttons() == Qt.MouseButton.NoButton:
            self._set_direct_hover(self._direct_hit(scene_pos))

    def _direct_release_event(self, event) -> None:
        from diagrammer.canvas.segment_select import (
            run_span,
            segment_hits_rect,
        )
        if self._direct_drag is not None:
            drag = self._direct_drag
            self._direct_drag = None
            self._direct_press = None
            drag.commit("Move segments")
            self.viewport().update()
            return
        self._direct_press = None
        if self._direct_box_item is not None:
            rect = self._direct_box_item.rect().normalized()
            self._cancel_direct_gesture()
            if rect.width() < 1e-6 and rect.height() < 1e-6:
                return
            for conn in self._direct_wires():
                pts = conn.all_points()
                taken = False
                for i in range(conn.segment_count()):
                    a, b = conn.segment_endpoints(i)
                    if segment_hits_rect(a, b, rect):
                        span = run_span(pts, i, conn.closed)
                        if not any(_same_span(span, s)
                                   for s in conn._selected_segment_spans):
                            conn._selected_segment_spans.append(span)
                        taken = True
                if taken:
                    conn.update()

    def _nudge_direct_segments(self, key, *, fine: bool = False) -> bool:
        """Arrow keys with the Direct Select tool. False if nothing selected."""
        from diagrammer.canvas.closure import Closure
        from diagrammer.canvas.drag import DragSession
        from diagrammer.canvas.segment_select import (
            SegmentsReshape,
            wires_with_selected_segments,
        )
        from diagrammer.panels.settings_dialog import app_settings
        wires = wires_with_selected_segments(self._diagram_scene)
        if not wires:
            return False
        frac = app_settings.nudge_fraction
        step = self._grid_spacing * (frac * 0.5 if fine else frac)
        delta = {
            Qt.Key.Key_Left: QPointF(-step, 0), Qt.Key.Key_Right: QPointF(step, 0),
            Qt.Key.Key_Up: QPointF(0, -step), Qt.Key.Key_Down: QPointF(0, step),
        }[key]
        session = DragSession(self._diagram_scene, Closure(),
                              reshape=SegmentsReshape(wires))
        session.move_to(delta)
        session.commit("Nudge segments")
        return True

    def keyPressEvent(self, event) -> None:
        # Escape and the user-configured "select mode" key both return
        # to Select mode. Compared against the live registry so user
        # overrides take effect.
        from diagrammer.shortcuts import get_shortcut as _gs
        from PySide6.QtGui import QKeySequence as _KS
        ev_seq = _KS(int(event.key()) | int(event.modifiers().value))
        ev_portable = ev_seq.toString(_KS.SequenceFormat.PortableText)

        escape_seq = _gs("canvas.escape").key_sequence.toString(
            _KS.SequenceFormat.PortableText)
        select_seq = _gs("canvas.select_mode").key_sequence.toString(
            _KS.SequenceFormat.PortableText)

        if ev_portable and ev_portable == escape_seq and self._placement:
            self.cancel_library_placement()
            event.accept()
            return
        # Mid-wire, Esc (and Backspace / Delete) step back one anchor at
        # a time, then drop the wire; only an Esc with no wire in
        # progress leaves trace mode.
        if self._diagram_scene.is_connecting and (
                (ev_portable and ev_portable == escape_seq)
                or (event.key() in (Qt.Key.Key_Backspace, Qt.Key.Key_Delete)
                    and not event.modifiers())):
            self.take_back_wire_anchor()
            event.accept()
            return
        if ev_portable and ev_portable == escape_seq:
            self._enter_select_mode()
            event.accept()
            return
        if ev_portable and ev_portable == select_seq:
            # Don't steal the key while editing an annotation
            editing = any(isinstance(i, AnnotationItem) and i.is_editing
                          for i in self._diagram_scene.selectedItems())
            if not editing:
                self._enter_select_mode()
                event.accept()
                return

        # Return/Enter: enter editing mode on a selected (non-editing) annotation
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            sel = self._diagram_scene.selectedItems()
            annots = [i for i in sel if isinstance(i, AnnotationItem) and not i.is_editing]
            if len(annots) == 1 and len(sel) == 1:
                annots[0].start_editing()
                event.accept()
                return

        # Arrow keys: nudge selected items (20% of grid), or pan if nothing selected
        # Skip nudge when an annotation is being edited (arrows navigate text)
        if event.key() in (Qt.Key.Key_Up, Qt.Key.Key_Down, Qt.Key.Key_Left, Qt.Key.Key_Right):
            editing_annot = any(
                isinstance(i, AnnotationItem) and i.is_editing
                for i in self._diagram_scene.selectedItems()
            )
            if not editing_annot and self._direct_select:
                fine = bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier)
                if self._nudge_direct_segments(event.key(), fine=fine):
                    event.accept()
                    return
            if not editing_annot:
                selected = [
                    i for i in self._diagram_scene.selectedItems()
                    if hasattr(i, 'setPos')
                ]
                if selected:
                    fine = bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier)
                    self._nudge_selected(selected, event.key(), fine=fine)
                    event.accept()
                    return

        # Update zoom cursor when Shift is pressed
        if self._zoom_window_mode and event.key() == Qt.Key.Key_Shift:
            self.setCursor(self._make_zoom_cursor(zoom_in=False))

        # A wire's snap modifiers change the free end without a mouse move.
        if event.key() in (Qt.Key.Key_Shift, Qt.Key.Key_Control, Qt.Key.Key_Meta):
            self._refresh_wire_preview()

        super().keyPressEvent(event)

    def keyReleaseEvent(self, event) -> None:
        # Update zoom cursor when Shift is released
        if self._zoom_window_mode and event.key() == Qt.Key.Key_Shift:
            self.setCursor(self._make_zoom_cursor(zoom_in=True))
        if event.key() in (Qt.Key.Key_Shift, Qt.Key.Key_Control, Qt.Key.Key_Meta):
            self._refresh_wire_preview()
        super().keyReleaseEvent(event)

    def _select_with_group(self, item) -> None:
        """Select an item and all its group members. If the item is in a group,
        select all members; otherwise just select the item."""
        from diagrammer.commands.group_command import get_top_group
        gid = get_top_group(item)
        if gid:
            for m in self._diagram_scene.get_group_members(gid):
                m.setSelected(True)
        else:
            item.setSelected(True)

    def _deselect_with_group(self, item) -> None:
        """Deselect an item and all its group members."""
        from diagrammer.commands.group_command import get_top_group
        gid = get_top_group(item)
        if gid:
            for m in self._diagram_scene.get_group_members(gid):
                m.setSelected(False)
        else:
            item.setSelected(False)

    def _free_wire_body_hit(self, conn, scene_pos: QPointF) -> bool:
        """True if a press at *scene_pos* on *conn* should move the whole
        wire: the wire touches no part (the movable closure of the wire
        alone carries both its ends) and the press is on its body, not
        on a waypoint handle, a direction arrow, a curve arm or a part's
        stretch handle."""
        from diagrammer.canvas.closure import movable_closure
        if getattr(conn, "_group_id", None) or conn.closed:
            return False
        ends = conn.endpoint_junctions()
        if len(ends) != 2:
            return False
        if conn._stretch_handle_under(scene_pos) is not None:
            return False
        if conn.isSelected() and conn._find_waypoint_at(scene_pos) is not None:
            return False
        if conn._arrows and conn._find_arrow_at(scene_pos) is not None:
            return False
        if conn.is_curve and conn._find_arm_at(scene_pos) is not None:
            return False
        closure = movable_closure(self._diagram_scene.items(), [conn])
        moving = {id(j) for j in closure.junctions}
        return all(id(e) in moving for e in ends)

    def _begin_item_drag(self, anchor, selected: list, scene_pos: QPointF,
                         *, group_wires=(), drive_selected_waypoints=True) -> None:
        """Start a DragSession for *selected* plus whatever the closure pulls along.

        One entry point for every item drag (plain, multi-select,
        grouped wire, Alt-clone). The closure decides which junctions
        travel and which wires are internal versus boundary; the session
        does the moving. *group_wires* are a group's own wires: not
        movers, but their endpoint junctions seed the closure so a
        grouped free wire moves with its group. Waypoints the user has
        selected ride along, driven directly.
        """
        from diagrammer.canvas.closure import movable_closure
        from diagrammer.canvas.drag import DragSession

        closure = movable_closure(
            self._diagram_scene.items(), list(selected) + list(group_wires),
        )
        self._drag = DragSession(
            self._diagram_scene, closure, anchor=anchor,
            waypoint_selection=(self._selected_waypoint_set
                                if drive_selected_waypoints else None),
            wires_by_id=self._selected_waypoint_conns,
        )
        self._drag_mouse_start = QPointF(scene_pos)
        self.setDragMode(QGraphicsView.DragMode.NoDrag)

    def _setup_unified_drag(self, scene_pos: QPointF) -> None:
        """A drag started on a selected waypoint: same session, no anchor.

        With no anchor item the delta snaps the mouse positions
        themselves (see ``_snapped_drag_delta``).
        """
        selected = [
            i for i in self._diagram_scene.selectedItems()
            if isinstance(i, (ComponentItem, JunctionItem, AnnotationItem))
        ]
        self._begin_item_drag(None, selected, scene_pos)

    def _snapped_drag_delta(self, mouse_scene: QPointF) -> QPointF:
        """The delta a drag should apply for the cursor at *mouse_scene*.

        Snapping is an input concern, decided here once: with an anchor
        item the delta is whatever lands the anchor's snap point (its
        nearest port, for a component) on the grid; without one, the
        snapped mouse displacement.
        """
        from diagrammer.canvas.grid import snap_to_grid

        raw = mouse_scene - self._drag_mouse_start
        session = self._drag
        anchor = session.anchor if session is not None else None
        if anchor is None:
            return self._snap_if_enabled(mouse_scene) - self._snap_if_enabled(self._drag_mouse_start)
        start = session.item_starts.get(id(anchor), QPointF(anchor.pos()))
        tentative = start + raw
        if not self._snap_enabled:
            return tentative - start
        offset = getattr(anchor, '_snap_anchor_offset', None)
        if offset is not None:
            snap_point = tentative + offset
            snapped = tentative + (snap_to_grid(snap_point, self._grid_spacing) - snap_point)
        else:
            snapped = snap_to_grid(tentative, self._grid_spacing)
        return snapped - start

    def _select_for_context_menu(self, viewport_pos) -> None:
        """Settle the selection a right-press will open the menu on.

        The press must not reach ``QGraphicsView``. No item is ever
        ``ItemIsMovable`` (the view drags them itself), and Qt's base
        ``QGraphicsItem::mousePressEvent`` ignores a non-left press on a
        non-movable item — so the scene sees an unhandled press and clears the
        selection. The context menu, built a moment later, then had nothing to
        act on and did not open at all.

        Conventional rules instead: right-clicking something already selected
        keeps the whole selection; right-clicking an unselected item selects
        it (with its group); right-clicking empty canvas leaves the selection
        alone.
        """
        item = self._item_at_pos(viewport_pos)
        if isinstance(item, (PortItem, ComponentLabelItem)):
            item = item.component
        if item is None or item.isSelected():
            return
        if not item.flags() & QGraphicsItem.GraphicsItemFlag.ItemIsSelectable:
            return
        self._diagram_scene.clearSelection()
        item.setSelected(True)
        self._expand_group_selection(item)

    def _expand_group_selection(self, clicked_item) -> list:
        """Expand selection to include all group members of the clicked item.

        If the clicked item belongs to a group, all group members are selected
        and returned. Otherwise, returns the current multi-selection or just
        the clicked item.
        """
        from diagrammer.commands.group_command import get_top_group
        from diagrammer.items.shape_item import LineItem, ShapeItem
        from diagrammer.items.svg_image_item import SvgImageItem

        gid = get_top_group(clicked_item)
        if gid:
            # Select all group members
            members = self._diagram_scene.get_group_members(gid)
            for m in members:
                m.setSelected(True)
            # Return movable members (not connections — they move via waypoints)
            return [m for m in members if not isinstance(m, ConnectionItem)]

        # No group — use current multi-selection or just the clicked item
        selected = [
            i for i in self._diagram_scene.selectedItems()
            if isinstance(
                i,
                (ComponentItem, JunctionItem, AnnotationItem,
                 ShapeItem, LineItem, SvgImageItem),
            )
        ]
        if clicked_item not in selected:
            selected = [clicked_item]
        return selected

    def _duplicate_selection(self, clicked_item, scene_pos, *, leave_macro_open=False) -> list:
        """Duplicate all selected items (or just the clicked item) for Alt+drag.

        Clones components, annotations, junctions, shapes (rectangle/
        ellipse/line/arrow), and recreates internal connections between
        the cloned items. All clones are flagged for manual drag
        positioning.
        """
        from diagrammer.commands.connect_command import CreateConnectionCommand

        # Determine what to clone: expand from clicked item's group first,
        # then merge with any other selected items
        from diagrammer.commands.group_command import get_top_group
        from diagrammer.items.shape_item import LineItem, ShapeItem

        # Start with the clicked item's group (or just the clicked item)
        gid = get_top_group(clicked_item)
        if gid:
            selected = [m for m in self._diagram_scene.get_group_members(gid)
                        if not isinstance(m, ConnectionItem)]
        else:
            from diagrammer.items.svg_image_item import SvgImageItem as _DupSvg
            selected = [
                i for i in self._diagram_scene.selectedItems()
                if isinstance(
                    i,
                    (ComponentItem, JunctionItem, AnnotationItem,
                     ShapeItem, LineItem, _DupSvg),
                )
            ]
            # If clicked item is a free ConnectionItem, include its endpoint junctions
            if isinstance(clicked_item, ConnectionItem):
                for port in (clicked_item.source_port, clicked_item.target_port):
                    comp = port.component
                    if isinstance(comp, JunctionItem) and comp not in selected:
                        selected.append(comp)
            if clicked_item not in selected and not isinstance(clicked_item, ConnectionItem):
                selected = [clicked_item]

        # Expand to include any other selected groups
        gids = set()
        for item in selected:
            g = get_top_group(item)
            if g:
                gids.add(g)
        for gid in gids:
            for m in self._diagram_scene.get_group_members(gid):
                if m not in selected and not isinstance(m, ConnectionItem):
                    selected.append(m)

        # Same rule as copy: junctions touching the selection travel
        # with the duplicate, plus any rail that ends on it.
        from diagrammer.canvas.closure import movable_closure
        closure = movable_closure(
            self._diagram_scene.items(), selected, include_touching=True,
        )
        for j in closure.junctions:
            if j not in selected:
                selected.append(j)

        if not selected:
            return [], []

        # Suppress route rebuilds during the macro — clones overlap originals
        # and update_connections would create visual artifacts
        self._diagram_scene._suppress_undo_updates = True
        self._diagram_scene.undo_stack.beginMacro("Duplicate")
        try:
            # Clone each item, mapping old instance_id → new item
            old_to_new = {}  # id(old_item) → new_item
            clones = []
            for item in selected:
                clone = self._duplicate_item(item)
                if clone:
                    old_to_new[id(item)] = clone
                    clones.append(clone)

            # Preserve group membership: remap entire group stack to new ids
            import uuid as _uuid
            from diagrammer.commands.group_command import set_group_ids
            old_gid_to_new = {}
            for item in selected:
                old_stack = getattr(item, '_group_ids', []) or []
                if old_stack and id(item) in old_to_new:
                    new_stack = []
                    for gid in old_stack:
                        if gid not in old_gid_to_new:
                            old_gid_to_new[gid] = _uuid.uuid4().hex[:12]
                        new_stack.append(old_gid_to_new[gid])
                    set_group_ids(old_to_new[id(item)], new_stack)

            # Recreate internal connections between cloned items
            cloned_conns = []
            selected_ids = set(id(i) for i in selected)
            # Snapshot scene items BEFORE adding cloned connections
            scene_items_snapshot = list(self._diagram_scene.items())
            for si in scene_items_snapshot:
                if not isinstance(si, ConnectionItem):
                    continue
                src_comp = si.source_port.component
                tgt_comp = si.target_port.component
                if id(src_comp) in selected_ids and id(tgt_comp) in selected_ids:
                    new_src = old_to_new.get(id(src_comp))
                    new_tgt = old_to_new.get(id(tgt_comp))
                    if new_src is None or new_tgt is None:
                        continue
                    # Find matching ports
                    src_port = None
                    tgt_port = None
                    if hasattr(new_src, 'port_by_name'):
                        src_port = new_src.port_by_name(si.source_port.port_name)
                    elif hasattr(new_src, 'port'):
                        src_port = new_src.port
                    if hasattr(new_tgt, 'port_by_name'):
                        tgt_port = new_tgt.port_by_name(si.target_port.port_name)
                    elif hasattr(new_tgt, 'port'):
                        tgt_port = new_tgt.port
                    if si.is_cable and src_port and tgt_port:
                        from diagrammer.commands.add_command import AddItemsCommand
                        from diagrammer.items.cable_item import CableItem
                        conn = CableItem(new_src, new_tgt, si.kind, si.spec_key)
                        conn.ends = si.ends
                        conn._layer_index = getattr(si, "_layer_index", 0)
                        self._diagram_scene.undo_stack.push(AddItemsCommand(
                            self._diagram_scene, [conn], "Duplicate cable"))
                    elif src_port and tgt_port:
                        cmd = CreateConnectionCommand(self._diagram_scene, src_port, tgt_port)
                        self._diagram_scene.undo_stack.push(cmd)
                        conn = cmd.connection
                    else:
                        conn = None
                    if conn:
                        conn.line_width = si.line_width
                        conn.line_color = si.line_color
                        conn.style_deliberate = si.style_deliberate
                        conn.dash = si.dash
                        conn.wire_style = si.wire_style
                        conn.corner_radius = si.corner_radius
                        conn.routing_mode = si.routing_mode
                        conn.closed = si.closed
                        conn.arrows = si.arrows
                        if si.vertices:
                            conn.vertices = [QPointF(w) for w in si.vertices]
                        # Preserve group membership on connection
                        old_stack = getattr(si, '_group_ids', []) or []
                        if old_stack:
                            new_stack = []
                            for gid in old_stack:
                                if gid not in old_gid_to_new:
                                    old_gid_to_new[gid] = _uuid.uuid4().hex[:12]
                                new_stack.append(old_gid_to_new[gid])
                            set_group_ids(conn, new_stack)
                        cloned_conns.append(conn)
        finally:
            if not leave_macro_open:
                self._diagram_scene.undo_stack.endMacro()
            self._diagram_scene._suppress_undo_updates = False

        return clones, cloned_conns

    def _duplicate_item(self, item):
        """Create an exact clone of an item at the same position (for Alt+drag).

        mouseMoveEvent manually positions it (Qt's built-in drag won't
        track an item that didn't receive the original press event).
        """
        from diagrammer.items.svg_image_item import SvgImageItem as _SvgImageItem
        clone = None
        if isinstance(item, ComponentItem):
            from diagrammer.commands.add_command import AddComponentCommand
            cmd = AddComponentCommand(self._diagram_scene, item.component_def, item.pos())
            self._diagram_scene.undo_stack.push(cmd)
            clone = cmd.item
            if clone:
                if item.rotation_angle:
                    clone.rotate_by(item.rotation_angle)
                if item.flip_h:
                    clone.set_flip_h(True)
                if item.flip_v:
                    clone.set_flip_v(True)
                if item.stretch_dx or item.stretch_dy:
                    clone.set_stretch(item.stretch_dx, item.stretch_dy)
                if not item.style_overrides.is_empty():
                    import copy
                    clone.set_style_overrides(copy.deepcopy(item.style_overrides))
                clone.labels_from_dict(item.labels_to_dict())
                clone.lead_end_markers = item.lead_end_markers
                clone.setPos(item.pos())
                clone.setZValue(item.zValue() + 0.01)
        elif getattr(item, "is_cable_end", False):
            from diagrammer.items.cable_item import CableEndItem
            clone = CableEndItem(item.kind)
            clone.setZValue(item.zValue() + 0.01)
        elif isinstance(item, JunctionItem):
            clone = JunctionItem()
            clone.setVisible(item.isVisible())
            clone.setZValue(item.zValue() + 0.01)
        elif isinstance(item, AnnotationItem):
            clone = AnnotationItem(item.source_text)
            clone.font_family = item.font_family
            clone.font_size = item.font_size
            clone.font_bold = item.font_bold
            clone.font_italic = item.font_italic
            clone.text_color = item.text_color
            # Phase C: persistent intrinsic transform fields.
            if item.flip_h:
                clone.set_flip_h(True)
            if item.flip_v:
                clone.set_flip_v(True)
            if item.rotation_angle:
                clone.rotate_by(item.rotation_angle)
            clone.setZValue(item.zValue() + 0.01)
        elif isinstance(item, _SvgImageItem):
            clone = _SvgImageItem(
                svg_data=item.svg_data,
                width=item.image_width,
                height=item.image_height,
            )
            if item.flip_h:
                clone.set_flip_h(True)
            if item.flip_v:
                clone.set_flip_v(True)
            if item.rotation_angle:
                clone.rotate_by(item.rotation_angle)
            clone.setZValue(item.zValue() + 0.01)
        else:
            from diagrammer.items.shape_item import (
                EllipseItem,
                LineItem,
                RectangleItem,
            )
            if isinstance(item, RectangleItem):
                clone = RectangleItem(
                    width=item.shape_width, height=item.shape_height
                )
                clone.stroke_color = QColor(item.stroke_color)
                clone.fill_color = QColor(item.fill_color)
                clone.stroke_width = item.stroke_width
                clone.dash_style = item.dash_style
                clone.corner_radius = item.corner_radius
                clone.setZValue(item.zValue() + 0.01)
            elif isinstance(item, EllipseItem):
                clone = EllipseItem(
                    width=item.shape_width, height=item.shape_height
                )
                clone.stroke_color = QColor(item.stroke_color)
                clone.fill_color = QColor(item.fill_color)
                clone.stroke_width = item.stroke_width
                clone.dash_style = item.dash_style
                clone.setZValue(item.zValue() + 0.01)
            elif isinstance(item, LineItem):
                clone = LineItem(
                    start=QPointF(item.line_start),
                    end=QPointF(item.line_end),
                )
                clone.stroke_color = QColor(item.stroke_color)
                clone.stroke_width = item.stroke_width
                clone.dash_style = item.dash_style
                clone.cap_style = item.cap_style
                clone.arrow_style = item.arrow_style
                clone.arrow_type = item.arrow_type
                clone.arrow_scale = item.arrow_scale
                clone.arrow_extend = item.arrow_extend
                clone.setZValue(item.zValue() + 0.01)
            # Phase C: copy persistent intrinsic transform fields onto
            # the shape/line clone so alt-drag duplicates a rotated /
            # flipped item correctly.
            if clone is not None and hasattr(clone, "rotate_by"):
                if item.flip_h:
                    clone.set_flip_h(True)
                if item.flip_v:
                    clone.set_flip_v(True)
                if item.rotation_angle:
                    clone.rotate_by(item.rotation_angle)

        # Add all non-ComponentItem clones via undo command so the
        # entire duplicate macro undoes atomically
        if clone is not None and not isinstance(item, ComponentItem):
            from diagrammer.commands.shape_command import AddShapeCommand
            cmd = AddShapeCommand(self._diagram_scene, clone, item.pos())
            self._diagram_scene.undo_stack.push(cmd)
        return clone

    def _nudge_selected(self, items, key, *, fine: bool = False) -> None:
        """Move selected items by 20% of grid (or 10% with Shift held)."""
        from diagrammer.panels.settings_dialog import app_settings
        frac = app_settings.nudge_fraction
        step = self._grid_spacing * (frac * 0.5 if fine else frac)
        dx, dy = 0.0, 0.0
        if key == Qt.Key.Key_Left:
            dx = -step
        elif key == Qt.Key.Key_Right:
            dx = step
        elif key == Qt.Key.Key_Up:
            dy = -step
        elif key == Qt.Key.Key_Down:
            dy = step

        from diagrammer.canvas.closure import movable_closure
        from diagrammer.canvas.drag import DragSession

        movable = [i for i in items if not isinstance(i, ConnectionItem)]
        selected_conns = [i for i in items if isinstance(i, ConnectionItem)]
        if not movable and not selected_conns:
            return
        # Selected wires seed the closure so a free wire's junctions
        # nudge with it; the rest is the same rule as a drag.
        closure = movable_closure(self._diagram_scene.items(), movable + selected_conns)
        session = DragSession(self._diagram_scene, closure)
        session.move_to(QPointF(dx, dy))
        session.commit("Nudge")

    def mouseDoubleClickEvent(self, event) -> None:
        """Double-click in trace routing mode terminates the wire at the cursor."""
        if self._direct_select and event.button() == Qt.MouseButton.LeftButton:
            # Just a second click: the tool has no double-click gesture.
            self._direct_press_event(event)
            event.accept()
            return
        if (event.button() == Qt.MouseButton.LeftButton
                and self._trace_routing
                and self._diagram_scene.is_connecting):
            scene_pos = self.mapToScene(event.position().toPoint())
            snapped = self.wire_landing_point(scene_pos, event.modifiers())
            # Place an invisible endpoint junction (just for connectivity, not shown)
            from diagrammer.items.junction_item import JunctionItem
            junction = JunctionItem()
            junction.setPos(snapped)
            self._diagram_scene.addItem(junction)
            self._diagram_scene.adopt_pending_junction(junction)
            if hasattr(self._diagram_scene, 'assign_active_layer'):
                self._diagram_scene.assign_active_layer(junction)
            self._diagram_scene._current_target_port = junction.port
            self._finish_trace(snapped)
            event.accept()
            return

        # Double-click on a wire direction arrow → flip its direction.
        # Checked before the hop-cycle branch so arrows placed near a
        # crossing stay flippable.
        if (event.button() == Qt.MouseButton.LeftButton
                and not self._trace_routing):
            scene_pos = self.mapToScene(event.position().toPoint())
            hit = self._diagram_scene.find_wire_arrow_at(
                scene_pos, self.pick_tolerance(12.0))
            if hit is not None:
                conn, ai = hit
                conn._flip_arrow(ai)
                event.accept()
                return

        # Double-click on a hop crossing → cycle its 4 orientations
        # (owner x bulge side). Takes precedence over ConnectionItem's
        # double-click select-all only within pick tolerance of an actual
        # crossing point.
        if (event.button() == Qt.MouseButton.LeftButton
                and not self._trace_routing):
            scene_pos = self.mapToScene(event.position().toPoint())
            crossing = self._diagram_scene.find_crossing_at(
                scene_pos, self.pick_tolerance(10.0))
            if crossing is not None:
                conn_a, conn_b, _pt = crossing
                style, _owner, _flip = self._diagram_scene.resolve_crossover(
                    conn_a, conn_b)
                if style == "hop":
                    self._cycle_crossing_hop(conn_a, conn_b)
                    event.accept()
                    return

        super().mouseDoubleClickEvent(event)

    # -- Drag-and-drop from library panel --

    def dragEnterEvent(self, event) -> None:
        if event.mimeData().hasFormat(COMPONENT_MIME_TYPE):
            event.acceptProposedAction()
        else:
            super().dragEnterEvent(event)

    def dragMoveEvent(self, event) -> None:
        if event.mimeData().hasFormat(COMPONENT_MIME_TYPE):
            event.acceptProposedAction()
        else:
            super().dragMoveEvent(event)

    def dropEvent(self, event) -> None:
        if event.mimeData().hasFormat(COMPONENT_MIME_TYPE):
            key = bytes(event.mimeData().data(COMPONENT_MIME_TYPE)).decode("utf-8")
            comp_def = self._diagram_scene.library.get(key)
            if comp_def is not None:
                scene_pos = self.mapToScene(event.position().toPoint())
                self.place_library_component(comp_def, self.snap(scene_pos),
                                             key=key)
            event.acceptProposedAction()
        else:
            super().dropEvent(event)

    # -- Placing a library part (drop, or click-to-place) --

    def place_library_component(self, comp_def, pos: QPointF,
                                key: str | None = None) -> None:
        """Add *comp_def* at *pos* (already grid-snapped), undoably, as a
        drop from the library panel does, and count it as recently used
        under *key* (its library key, ``category/name`` by default)."""
        # Compounds: instantiate from the structural manifest so
        # sub-components keep their stretchability and the placement
        # can be ungrouped/edited.
        if getattr(comp_def, "compound_manifest_path", None):
            from diagrammer.commands.add_compound_command import (
                AddCompoundCommand,
            )
            from diagrammer.io.compound_manifest import (
                load_compound_manifest,
            )
            manifest = load_compound_manifest(
                comp_def.compound_manifest_path)
            if manifest is not None:
                cmd = AddCompoundCommand(
                    self._diagram_scene, manifest, pos,
                    self._diagram_scene.library, name=comp_def.name,
                )
                self._diagram_scene.undo_stack.push(cmd)
            else:
                # Fall back to the static SVG placement if the
                # manifest can't be parsed.
                self._diagram_scene.place_component(comp_def, pos)
        else:
            self._diagram_scene.place_component(comp_def, pos)
        # Record as recently used
        main_win = self.window()
        if hasattr(main_win, '_library_panel'):
            main_win._library_panel.record_use(
                key or f"{comp_def.category}/{comp_def.name}")

    def begin_library_placement(self, comp_def) -> None:
        """Hold *comp_def* under the cursor until a click places it."""
        from diagrammer.canvas.placement import LibraryPlacement
        self.cancel_library_placement()
        self._placement = LibraryPlacement(self, comp_def)
        self._placement.follow_cursor()
        self.setFocus()

    def cancel_library_placement(self) -> None:
        """Drop the part waiting under the cursor, if any, placing nothing."""
        placement, self._placement = self._placement, None
        if placement is not None:
            placement.finish()

    @property
    def placing(self) -> bool:
        """Whether a library part is waiting under the cursor."""
        return self._placement is not None

    def leaveEvent(self, event) -> None:  # noqa: ANN001
        if self._placement is not None:
            self._placement.ghost.setVisible(False)
        super().leaveEvent(event)

    # -- Context menu --

    def _add_cable_menu(self, menu, cable, scene_pos: QPointF,
                        add_break: bool) -> None:
        """Right-click entries for a routable cable: swap its ends, set
        each coax end's style, add a break here."""
        from PySide6.QtGui import QActionGroup

        from diagrammer.items import cable_render as cr
        from diagrammer.items.cable_item import COAX, swap_cable_ends
        if cable.kind == COAX:
            swap_act = menu.addAction("Swap Cable Ends")
            swap_act.setEnabled(cable.ends[0] != cable.ends[1])
            swap_act.triggered.connect(
                lambda _c=False, cn=cable: swap_cable_ends(self._diagram_scene, [cn]))
            for idx, title in ((0, "Start End"), (1, "Finish End")):
                sub = menu.addMenu(title)
                grp = QActionGroup(sub)
                for label, style in (("Face (Dielectric)", cr.END_FACE),
                                     ("Back", cr.END_BACK),
                                     ("Cut", cr.END_CUT)):
                    act = sub.addAction(label)
                    act.setCheckable(True)
                    act.setChecked(cable.ends[idx] == style)
                    grp.addAction(act)
                    act.triggered.connect(
                        lambda _c=False, cn=cable, i=idx, st=style:
                        self._set_cable_end(cn, i, st))
        if add_break:
            here = QPointF(scene_pos)
            brk_act = menu.addAction("Add Break Here")
            brk_act.triggered.connect(
                lambda _c=False, cn=cable, p=here: cn.add_break_at(p))

    def _set_cable_end(self, cable, index: int, style: str) -> None:
        from diagrammer.commands.style_command import ChangeStyleCommand
        old = cable.ends
        new = list(old)
        new[index] = style
        new = tuple(new)
        if new != old:
            self._diagram_scene.undo_stack.push(
                ChangeStyleCommand(cable, "ends", old, new))

    def _add_swap_action(self, menu, item) -> None:
        """Convert to Library for one part (#47 stage 4): *Swap to
        <library> Twin*, or a disabled entry saying why not."""
        from diagrammer.wirecheck.scene import WEIGHT_LIBRARIES, twin_key
        lib = item.library_key.split("/", 1)[0]
        if lib not in WEIGHT_LIBRARIES:
            return
        library = getattr(self._diagram_scene, "library", None)
        twin = twin_key(library, item.library_key) if library else None
        from diagrammer.modes import twin_partners
        other = next((o for o in twin_partners(lib) if o != lib), None)
        if other is None:
            return
        if menu.actions():
            menu.addSeparator()
        if twin is None:
            act = menu.addAction(f"Swap to {other} Twin (none)")
            act.setEnabled(False)
            act.setToolTip(f"{item.component_def.name} has no twin in {other} "
                           "with the same port names")
            return
        act = menu.addAction(f"Swap to {other} Twin")
        act.setToolTip(f"Replace this part with {twin}, keeping its place "
                       "and its wires")

        def swap(_checked=False, it=item):
            from diagrammer.wirecheck.scene import swap_to_twin
            swap_to_twin(self._diagram_scene, it)

        act.triggered.connect(swap)

    def _add_wire_style_menu(self, menu, conn) -> None:
        """Right-click a wire ▸ Wire Style ▸ <style>: for the wire, or for
        every selected wire when it is one of them (modes phase 2)."""
        from PySide6.QtGui import QActionGroup

        from diagrammer.commands.wire_style_command import (
            style_state,
            styles_offered,
        )
        scene = self._diagram_scene
        targets = [conn]
        if conn.isSelected():
            targets = [i for i in scene.selectedItems()
                       if isinstance(i, ConnectionItem)] or [conn]
        try:
            offered = styles_offered(scene, conn)
            _st, modified = style_state(scene, conn)
        except Exception:
            import logging
            logging.getLogger(__name__).exception("wire styles unavailable")
            return
        if not offered:
            return
        sub = menu.addMenu("Wire Style")
        grp = QActionGroup(sub)
        modes = {k.split("/")[0] for k, _s in offered}
        for key, st in offered:
            label = st.name if len(modes) < 2 else f"{st.name} ({key.split('/')[0]})"
            if key == conn.wire_style and modified:
                label += "*"
            act = sub.addAction(label)
            act.setCheckable(True)
            act.setChecked(key == conn.wire_style)
            grp.addAction(act)
            act.triggered.connect(
                lambda _c=False, k=key, ts=list(targets):
                self._apply_wire_style_from_menu(ts, k))

    def _apply_wire_style_from_menu(self, conns, key) -> None:
        from PySide6.QtCore import QTimer

        from diagrammer.commands.wire_style_command import apply_wire_style
        if apply_wire_style(self._diagram_scene, conns, key):
            win = self.window()
            refresh = getattr(win, "_properties_panel_refresh", None)
            if refresh is not None:
                QTimer.singleShot(0, win, refresh)

    def contextMenuEvent(self, event) -> None:
        if self._suppress_placement_menu or self._placement is not None:
            # A right click while placing cancels; it opens no menu.
            self._suppress_placement_menu = False
            event.accept()
            return
        from PySide6.QtWidgets import QMenu
        from diagrammer.items.shape_item import LineItem, ShapeItem

        scene_pos = self.mapToScene(event.pos())
        item = self._item_at_pos(event.pos())
        clicked_label = item if isinstance(item, ComponentLabelItem) else None
        if clicked_label is not None:
            item = clicked_label.component
        menu = QMenu(self)
        main_win = self.window()

        # Check for waypoint at this position on any selected connection
        wp_conn, wp_idx = self._find_any_waypoint_at(scene_pos)
        if wp_conn is not None:
            _wc, _wi = wp_conn, wp_idx  # capture for lambda
            delete_wp_act = menu.addAction(f"Delete Waypoint {wp_idx + 1}")
            delete_wp_act.triggered.connect(lambda: _wc._delete_waypoint(_wi))

        # Wire direction arrow near the click → arrow submenu
        arrow_hit = self._diagram_scene.find_wire_arrow_at(
            scene_pos, self.pick_tolerance(12.0))
        if arrow_hit is not None and getattr(arrow_hit[0], "is_cable", False):
            # On a cable the "arrows" are its "..." breaks.
            if menu.actions():
                menu.addSeparator()
            del_break_act = menu.addAction("Delete Break")
            del_break_act.triggered.connect(
                lambda _c=False, cn=arrow_hit[0], i=arrow_hit[1]: cn.delete_break(i))
        elif arrow_hit is not None:
            from PySide6.QtGui import QActionGroup as _ArrowActionGroup
            arr_conn, arr_idx = arrow_hit
            arrow = arr_conn.arrows[arr_idx]
            if menu.actions():
                menu.addSeparator()
            arrow_menu = menu.addMenu("Direction Arrow")
            flip_act = arrow_menu.addAction("Flip Direction")
            flip_act.triggered.connect(
                lambda _c=False, cn=arr_conn, i=arr_idx: cn._flip_arrow(i))
            arrow_menu.addSeparator()
            style_grp = _ArrowActionGroup(arrow_menu)
            for label, style in (("Default Style", None),
                                 ("Filled", "filled"),
                                 ("Hollow", "open")):
                act = arrow_menu.addAction(label)
                act.setCheckable(True)
                act.setChecked(arrow.style == style)
                style_grp.addAction(act)
                act.triggered.connect(
                    lambda _c=False, cn=arr_conn, i=arr_idx, s=style:
                    cn._set_arrow_fields(i, style=s))
            arrow_menu.addSeparator()
            props_act = arrow_menu.addAction("Properties...")
            props_act.triggered.connect(
                lambda _c=False, cn=arr_conn, i=arr_idx:
                self._edit_wire_arrow(cn, i))
            arrow_menu.addSeparator()
            del_arrow_act = arrow_menu.addAction("Delete Arrow")
            del_arrow_act.triggered.connect(
                lambda _c=False, cn=arr_conn, i=arr_idx: cn._delete_arrow(i))

        # Wire crossing near the click → crossover style submenu
        crossing = self._diagram_scene.find_crossing_at(
            scene_pos, self.pick_tolerance(12.0))
        if crossing is not None:
            from PySide6.QtGui import QActionGroup
            owner_conn, other_conn, cross_pt = crossing
            ov = self._diagram_scene.get_crossover_override(
                owner_conn.instance_id, other_conn.instance_id)
            cur = (ov or {}).get("style")  # None = follow global default
            if menu.actions():
                menu.addSeparator()
            cross_menu = menu.addMenu("Wire Crossing")
            grp = QActionGroup(cross_menu)
            for label, style in (("Default", None),
                                 ("Plain Crossing", "plain"),
                                 ("Hop Over", "hop")):
                act = cross_menu.addAction(label)
                act.setCheckable(True)
                act.setChecked(cur == style)
                grp.addAction(act)
                act.triggered.connect(
                    lambda _c=False, s=style, a=owner_conn, b=other_conn:
                    self._set_crossing_style(a, b, s))
            cross_menu.addSeparator()
            resolved_style, _owner, _flip = self._diagram_scene.resolve_crossover(
                owner_conn, other_conn)
            swap_act = cross_menu.addAction("Swap Which Wire Hops")
            swap_act.setEnabled(resolved_style == "hop")
            swap_act.triggered.connect(
                lambda _c=False, a=owner_conn, b=other_conn:
                self._swap_crossing_owner(a, b))
            flip_act = cross_menu.addAction("Flip Hop Side")
            flip_act.setEnabled(resolved_style == "hop")
            flip_act.triggered.connect(
                lambda _c=False, a=owner_conn, b=other_conn:
                self._flip_crossing_side(a, b))
            junc_act = cross_menu.addAction("Convert Crossing to Junction")
            junc_act.triggered.connect(
                lambda _c=False, a=owner_conn, b=other_conn, pt=cross_pt:
                self._diagram_scene.convert_crossing_to_junction(a, b, pt))

        # Unconnected tee (a wire end or component lead touching the middle
        # of another wire) near the click → offer to make it a junction
        tee = self._diagram_scene.find_tee_at(scene_pos, self.pick_tolerance(12.0))
        if tee is not None:
            if menu.actions():
                menu.addSeparator()
            tee_act = menu.addAction("Convert Tee to Junction")
            tee_act.triggered.connect(
                lambda _c=False, h=tee[0], pt_port=tee[1], pt=tee[2]:
                self._diagram_scene.convert_tee_to_junction(h, pt_port, pt))

        # Free wire end near the click → end-marker submenu
        # (or, failing that, a part's lead end → the same submenu)
        _end_conn, _end_name, end_port = self._find_wire_endpoint_for_extend(scene_pos)
        end_target, end_title = None, ""
        if end_port is not None and self._is_free_end(end_port):
            end_target, end_title = end_port.component, "Wire End"
        else:
            lead_port = self._lead_end_at(scene_pos, END_MENU_PICK_PX)
            if lead_port is not None:
                end_target, end_title = lead_port, "Lead End"
        if end_target is not None:
            from PySide6.QtGui import QActionGroup as _EndActionGroup
            if menu.actions():
                menu.addSeparator()
            end_menu = menu.addMenu(end_title)
            end_grp = _EndActionGroup(end_menu)
            current = self._end_marker_of(end_target)
            for label, marker in (("No Dot", "none"),
                                  ("Filled Dot", "filled"),
                                  ("Open Dot", "open")):
                act = end_menu.addAction(label)
                act.setCheckable(True)
                act.setChecked(current == marker)
                end_grp.addAction(act)
                act.triggered.connect(
                    lambda _c=False, t=end_target, m=marker:
                    self._set_end_marker(t, m))
        else:
            tee = self._tee_junction_at(scene_pos)
            if tee is not None:
                if menu.actions():
                    menu.addSeparator()
                tee_menu = menu.addMenu("Junction")
                dot_act = tee_menu.addAction("Show Dot")
                dot_act.setCheckable(True)
                dot_act.setChecked(not tee.hide_dot)
                dot_act.triggered.connect(
                    lambda checked, j=tee:
                    self._set_junction_dot_hidden(j, not checked))

        if getattr(item, "is_cable_end", False):
            item = item.cable
        if getattr(item, "is_cable", False):
            if menu.actions():
                menu.addSeparator()
            self._add_cable_menu(menu, item, scene_pos, arrow_hit is None)
        elif isinstance(item, ConnectionItem):
            if menu.actions():
                menu.addSeparator()
            if arrow_hit is None:
                add_arrow_act = menu.addAction("Add Direction Arrow Here")
                add_arrow_act.triggered.connect(
                    lambda _c=False, cn=item, p=QPointF(scene_pos):
                    cn.add_arrow_at(p))
            self._add_wire_style_menu(menu, item)
            adopt_act = menu.addAction("Use as Default Style")
            adopt_act.triggered.connect(lambda: self._adopt_connection_style(item))
        elif isinstance(item, (ShapeItem, LineItem)):
            adopt_act = menu.addAction("Use as Default Style")
            adopt_act.triggered.connect(lambda: self._adopt_shape_style(item))
        elif isinstance(item, ComponentItem):
            edit_act = menu.addAction("Edit Part\u2026")
            edit_act.setToolTip("Restyle this placed part's elements")
            from diagrammer.panels.part_editor import open_part_editor
            edit_act.triggered.connect(
                lambda _c=False, it=item: open_part_editor(it, main_win))
            self._add_swap_action(menu, item)
            self._add_label_actions(menu, item, clicked_label)

        selected = self._diagram_scene.selectedItems()

        # Group / Ungroup
        if selected:
            from diagrammer.commands.group_command import get_top_group as _ctx_gtg
            has_group = any(_ctx_gtg(i) for i in selected)
            ungrouped_count = sum(1 for i in selected
                                  if hasattr(i, '_group_ids') and not _ctx_gtg(i))

            if menu.actions():
                menu.addSeparator()

            if has_group:
                ungroup_act = menu.addAction("Ungroup")
                ungroup_act.triggered.connect(main_win._ungroup_selected)
            if len(selected) >= 2:
                group_act = menu.addAction("Group")
                group_act.triggered.connect(main_win._group_selected)

        # Create Component from Selection
        if selected:
            if menu.actions():
                menu.addSeparator()
            create_comp_act = menu.addAction("Create Component from Selection...")
            create_comp_act.triggered.connect(main_win._create_component_from_selection)

        # Move to Layer
        if selected:
            layer_mgr = self._diagram_scene.layer_manager
            if len(layer_mgr.layers) > 1:
                if menu.actions():
                    menu.addSeparator()
                move_menu = menu.addMenu("Move to Layer")
                current_layers = {getattr(i, '_layer_index', 0) for i in selected}
                for idx, layer in enumerate(layer_mgr.layers):
                    label = layer.name
                    if idx in current_layers:
                        label = f"\u2022 {label}"  # bullet marks current
                    act = move_menu.addAction(label)
                    # Disable when every selected item is already on this layer
                    if len(current_layers) == 1 and idx in current_layers:
                        act.setEnabled(False)
                    act.triggered.connect(
                        lambda _checked=False, i=idx: self._move_selection_to_layer(i)
                    )

        # Delete
        if selected:
            if menu.actions():
                menu.addSeparator()
            del_act = menu.addAction("Delete")
            del_act.triggered.connect(main_win._delete_selected)

        if menu.actions():
            menu.exec(event.globalPos())
        event.accept()

    def _add_label_actions(self, menu, comp, clicked_label=None) -> None:
        """Labels submenu: show/hide each slot, edit, reset positions."""
        if not comp.labels:
            return
        from diagrammer.commands.label_command import change_label
        if clicked_label is not None:
            edit_act = menu.addAction("Edit Label Text")
            edit_act.triggered.connect(clicked_label.start_editing)
            ko_act = menu.addAction("Knockout Behind Label")
            ko_act.setCheckable(True)
            ko_act.setChecked(clicked_label.state.knockout)
            ko_act.toggled.connect(
                lambda on, c=comp, n=clicked_label.name:
                change_label(c, n, "Label Knockout", knockout=on))
            from PySide6.QtGui import QActionGroup

            from diagrammer.commands.label_command import JUSTIFY_ITEMS
            jmenu = menu.addMenu("Justify Label Lines")
            group = QActionGroup(jmenu)
            for text, value in JUSTIFY_ITEMS:
                act = jmenu.addAction(text)
                act.setCheckable(True)
                act.setChecked(clicked_label.state.justify == value)
                group.addAction(act)
                act.triggered.connect(
                    lambda _c=False, c=comp, n=clicked_label.name, v=value:
                    change_label(c, n, "Justify Label", justify=v))
            rot_act = menu.addAction("Rotate Label 90\u00b0")
            rot_act.triggered.connect(
                lambda _c=False, c=comp, lb=clicked_label: change_label(
                    c, lb.name, "Rotate Label",
                    rotation=(lb.state.rotation + 90.0) % 360.0))
        sub = menu.addMenu("Labels")
        for name, label in comp.labels.items():
            text = label.text or name
            act = sub.addAction(f"{name} ({text})" if text != name else name)
            act.setCheckable(True)
            act.setChecked(label.state.shown)
            act.toggled.connect(
                lambda on, c=comp, n=name: change_label(
                    c, n, "Show Label" if on else "Hide Label", shown=on))
        moved = [n for n, lb in comp.labels.items()
                 if lb.state.offset_x or lb.state.offset_y]
        if moved:
            sub.addSeparator()
            reset = sub.addAction("Reset Label Positions")

            def _reset(_c=False, c=comp, names=tuple(moved)):
                stack = self._diagram_scene.undo_stack
                stack.beginMacro("Reset Label Positions")
                for n in names:
                    change_label(c, n, "Reset Label Position",
                                 offset_x=0.0, offset_y=0.0)
                stack.endMacro()
            reset.triggered.connect(_reset)

    def _set_wire_end_marker(self, junction, marker: str) -> None:
        """Set a free wire end's terminal marker (undoable)."""
        from diagrammer.commands.style_command import ChangeStyleCommand
        old = junction.end_marker
        if marker != old:
            self._diagram_scene.undo_stack.push(
                ChangeStyleCommand(junction, 'end_marker', old, marker))

    def _set_lead_end_marker(self, port, marker: str) -> None:
        """Set the dot on a part's lead end at *port* (undoable)."""
        from diagrammer.commands.style_command import ChangeStyleCommand
        comp = port.component
        old = comp.lead_end_markers
        new = dict(old)
        if marker in ("filled", "open"):
            new[port.port_name] = marker
        else:
            new.pop(port.port_name, None)
        if new != old:
            cmd = ChangeStyleCommand(comp, 'lead_end_markers', old, new)
            cmd.setText("Change lead end dot")
            self._diagram_scene.undo_stack.push(cmd)

    @staticmethod
    def _end_marker_of(target) -> str:
        """The dot on *target*: a free-end junction, or a part's port."""
        if isinstance(target, JunctionItem):
            return target.end_marker
        return target.component.lead_end_marker(target.port_name)

    def _set_end_marker(self, target, marker: str) -> None:
        if isinstance(target, JunctionItem):
            self._set_wire_end_marker(target, marker)
        else:
            self._set_lead_end_marker(target, marker)

    def _lead_end_at(self, scene_pos: QPointF,
                     pick_px: float = FREE_END_PICK_PX):
        """The port of a visible part whose lead end is nearest
        *scene_pos*, within *pick_px* on screen, or None."""
        from diagrammer.utils.geometry import point_distance
        best, best_dist = None, self.pick_tolerance(pick_px)
        for item in self._diagram_scene.items():
            if not isinstance(item, ComponentItem) or not item.isVisible():
                continue
            if item.component_def.decorative:
                continue
            for port in item.ports:
                d = point_distance(scene_pos, port.scene_center())
                if d < best_dist:
                    best, best_dist = port, d
        return best

    def _is_free_end(self, port) -> bool:
        """True if *port* is a wire end in empty space: a junction
        carrying exactly one visible, open wire. Two or more wires make
        it a real junction; a closed outline's anchor is indexed once
        but is not an end; a wire on a hidden layer isn't targetable."""
        if not isinstance(port.component, JunctionItem):
            return False
        conns = self._diagram_scene.connections_on_port(port)
        return len(conns) == 1 and not conns[0].closed and conns[0].isVisible()

    def _tee_junction_at(self, scene_pos: QPointF):
        """The junction nearest *scene_pos* (within ``FREE_END_PICK_PX``)
        where enough wires meet for the automatic dot, or None."""
        from diagrammer.items.junction_item import JUNCTION_DOT_MIN_WIRES
        from diagrammer.utils.geometry import point_distance
        scene = self._diagram_scene
        best, best_dist = None, self.pick_tolerance(FREE_END_PICK_PX)
        for item in scene.items():
            if not isinstance(item, JunctionItem) or not item.isVisible():
                continue
            if len(scene.connections_on_port(item.port)) < JUNCTION_DOT_MIN_WIRES:
                continue
            d = point_distance(scene_pos, item.port.scene_center())
            if d < best_dist:
                best, best_dist = item, d
        return best

    def _set_junction_dot_hidden(self, junction, hidden: bool) -> None:
        """Turn one tee's automatic dot off or back on (undoable)."""
        from diagrammer.commands.style_command import ChangeStyleCommand
        if junction.hide_dot == hidden:
            return
        cmd = ChangeStyleCommand(junction, 'hide_dot', junction.hide_dot, hidden)
        cmd.setText("Hide junction dot" if hidden else "Show junction dot")
        self._diagram_scene.undo_stack.push(cmd)

    def _free_end_at(self, scene_pos: QPointF):
        """Return the free-end junction nearest *scene_pos* within
        ``FREE_END_PICK_PX`` on screen, or None."""
        from diagrammer.utils.geometry import point_distance
        best, best_dist = None, self.pick_tolerance(FREE_END_PICK_PX)
        for item in self._diagram_scene.items():
            if not isinstance(item, JunctionItem) or not self._is_free_end(item.port):
                continue
            d = point_distance(scene_pos, item.port.scene_center())
            if d < best_dist:
                best, best_dist = item, d
        return best

    def cycle_end_dots(self, step: int = 1) -> None:
        """End-dot key: cycle the dot on the free end (or part lead end)
        under the cursor, or failing that, on every free end of the
        selected wires.

        *step* is +1 (none → filled → open) or -1 (reverse).
        """
        cursor = self._cursor_scene_pos()
        target = self._free_end_at(cursor) if cursor is not None else None
        if target is None and cursor is not None:
            target = self._lead_end_at(cursor)
        if target is not None:
            self._cycle_end_dots([target], step)
            return
        tee = self._tee_junction_at(cursor) if cursor is not None else None
        if tee is not None:
            # A tee has no end dot; the key toggles its automatic one
            self._set_junction_dot_hidden(tee, not tee.hide_dot)
            return
        juncs = []
        for conn in self._diagram_scene.selectedItems():
            if not isinstance(conn, ConnectionItem):
                continue
            for port in (conn.source_port, conn.target_port):
                if self._is_free_end(port) and port.component not in juncs:
                    juncs.append(port.component)
        self._cycle_end_dots(juncs, step)

    def _cursor_scene_pos(self) -> QPointF | None:
        """The mouse cursor in scene coords, or None when it's off the canvas."""
        from PySide6.QtGui import QCursor
        cursor = self.viewport().mapFromGlobal(QCursor.pos())
        if not self.viewport().rect().contains(cursor):
            return None
        return self.mapToScene(cursor)

    def _cycle_end_dots(self, targets: list, step: int) -> None:
        """Advance every end in *targets* (free-end junctions or part
        ports) to the marker after the first one's, so mixed ends land on
        a common style (one undo step)."""
        if not targets:
            return
        current = self._end_marker_of(targets[0])
        idx = END_DOT_CYCLE.index(current) if current in END_DOT_CYCLE else 0
        marker = END_DOT_CYCLE[(idx + step) % len(END_DOT_CYCLE)]
        stack = self._diagram_scene.undo_stack
        stack.beginMacro("Change end dot")
        for target in targets:
            self._set_end_marker(target, marker)
        stack.endMacro()

    def _edit_wire_arrow(self, conn, index: int) -> None:
        """Open the per-arrow properties dialog (one undo step on accept).

        Edits show on the canvas while the dialog is open. The preview
        writes the wire's arrows directly, outside the undo stack; accept
        puts the committed arrows back first, so the one command pushed
        records the real pre-edit state, and cancel just puts them back.
        """
        import dataclasses
        committed = conn.arrows
        if not (0 <= index < len(committed)):
            return
        from diagrammer.panels.arrow_dialog import WireArrowPropertiesDialog

        def preview(fields: dict) -> None:
            arrs = [a.copy() for a in committed]
            arrs[index] = dataclasses.replace(arrs[index], **fields)
            conn.arrows = arrs

        dlg = WireArrowPropertiesDialog(committed[index], parent=self,
                                        on_change=preview)
        accepted = dlg.exec()
        conn.arrows = committed
        if accepted:
            conn._set_arrow_fields(index, **dlg.result_fields())

    def _set_crossing_style(self, conn_a, conn_b, style: str | None) -> None:
        """Set (or clear, when style is None) the pair's crossover override."""
        from diagrammer.commands.connect_command import SetCrossoverStyleCommand
        scene = self._diagram_scene
        old = scene.get_crossover_override(conn_a.instance_id, conn_b.instance_id)
        if style is None:
            # "Default": drop the style but keep an owner override if set
            new = dict(old) if old else None
            if new is not None:
                new.pop("style", None)
                if not new:
                    new = None
        else:
            new = dict(old or {})
            new["style"] = style
        if new != old:
            scene.undo_stack.push(
                SetCrossoverStyleCommand(scene, conn_a, conn_b, old, new))

    def _swap_crossing_owner(self, conn_a, conn_b) -> None:
        """Flip which wire of the pair arcs over the other."""
        from diagrammer.commands.connect_command import SetCrossoverStyleCommand
        scene = self._diagram_scene
        _style, owner_id, _flip = scene.resolve_crossover(conn_a, conn_b)
        old = scene.get_crossover_override(conn_a.instance_id, conn_b.instance_id)
        new = dict(old or {})
        new["owner"] = (conn_b.instance_id if owner_id == conn_a.instance_id
                        else conn_a.instance_id)
        scene.undo_stack.push(
            SetCrossoverStyleCommand(scene, conn_a, conn_b, old, new))

    def _flip_crossing_side(self, conn_a, conn_b) -> None:
        """Mirror which side the hop semicircle bulges (undoable)."""
        from diagrammer.commands.connect_command import SetCrossoverStyleCommand
        scene = self._diagram_scene
        old = scene.get_crossover_override(conn_a.instance_id, conn_b.instance_id)
        new = dict(old or {})
        if new.get("flip"):
            new.pop("flip", None)      # back to default side; tidy the dict
            if not new:
                new = None
        else:
            new["flip"] = True
        scene.undo_stack.push(
            SetCrossoverStyleCommand(scene, conn_a, conn_b, old, new))

    def _cycle_crossing_hop(self, conn_a, conn_b) -> None:
        """Step a hop through its 4 orientations: owner x bulge side.

        Order: (A, side0) -> (A, side1) -> (B, side0) -> (B, side1) -> ...
        so four double-clicks return to the starting orientation.
        """
        from diagrammer.commands.connect_command import SetCrossoverStyleCommand
        scene = self._diagram_scene
        _style, owner_id, flip = scene.resolve_crossover(conn_a, conn_b)
        owners = [conn_a.instance_id, conn_b.instance_id]
        state = owners.index(owner_id) * 2 + (1 if flip else 0)
        nxt = (state + 1) % 4
        old = scene.get_crossover_override(conn_a.instance_id, conn_b.instance_id)
        new = dict(old or {})
        new["owner"] = owners[nxt // 2]
        if nxt % 2:
            new["flip"] = True
        else:
            new.pop("flip", None)
        scene.undo_stack.push(
            SetCrossoverStyleCommand(scene, conn_a, conn_b, old, new))

    def _move_selection_to_layer(self, layer_index: int) -> None:
        """Move all currently-selected items to the given layer (undoable)."""
        from diagrammer.commands.layer_command import MoveToLayerCommand
        items = list(self._diagram_scene.selectedItems())
        if not items:
            return
        cmd = MoveToLayerCommand(self._diagram_scene, items, layer_index)
        self._diagram_scene.undo_stack.push(cmd)

    def _adopt_connection_style(self, item) -> None:
        """Set global defaults to match this connection's style."""
        from diagrammer.panels.settings_dialog import app_settings
        app_settings.default_line_width = item.line_width
        app_settings.default_line_color = item.line_color
        app_settings.default_corner_radius = item.corner_radius
        app_settings.save()

    def _adopt_shape_style(self, item) -> None:
        """Set global defaults to match this shape's style."""
        from diagrammer.panels.settings_dialog import app_settings
        from diagrammer.items.shape_item import ShapeItem
        app_settings.default_line_width = item.stroke_width
        app_settings.default_line_color = item.stroke_color
        if isinstance(item, ShapeItem):
            app_settings.default_component_fill = item.fill_color
        app_settings.save()

    # -- Fit view --

    def fit_all(self) -> None:
        items_rect = self.scene().itemsBoundingRect()
        if items_rect.isNull():
            from PySide6.QtCore import QRectF
            items_rect = QRectF(-500, -500, 1000, 1000)
        else:
            margin = max(items_rect.width(), items_rect.height()) * 0.1
            items_rect.adjust(-margin, -margin, margin, margin)
        self.fitInView(items_rect, Qt.AspectRatioMode.KeepAspectRatio)


def _same_span(a, b) -> bool:
    from diagrammer.utils.geometry import point_distance
    return ((point_distance(a[0], b[0]) < 0.5 and point_distance(a[1], b[1]) < 0.5)
            or (point_distance(a[0], b[1]) < 0.5 and point_distance(a[1], b[0]) < 0.5))


_DIRECT_CURSOR = None


def _direct_select_cursor():
    """A hollow arrow, after Illustrator's direct-selection pointer."""
    global _DIRECT_CURSOR
    if _DIRECT_CURSOR is None:
        from PySide6.QtGui import QCursor, QPixmap, QPolygonF
        pm = QPixmap(24, 24)
        pm.fill(Qt.GlobalColor.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        arrow = QPolygonF([
            QPointF(2, 2), QPointF(2, 17), QPointF(6, 13), QPointF(9, 20),
            QPointF(11.5, 19), QPointF(8.5, 12), QPointF(14, 12),
        ])
        p.setPen(QPen(QColor(0, 0, 0), 1.3))
        p.setBrush(QColor(255, 255, 255))
        p.drawPolygon(arrow)
        p.end()
        _DIRECT_CURSOR = QCursor(pm, 2, 2)
    return _DIRECT_CURSOR
