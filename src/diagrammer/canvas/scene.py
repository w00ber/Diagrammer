"""DiagramScene — the QGraphicsScene that manages all diagram items and interaction modes."""

from __future__ import annotations

import logging
from enum import Enum, auto

from PySide6.QtCore import QObject, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QPainterPath, QPen, QUndoStack
from PySide6.QtWidgets import QGraphicsEllipseItem, QGraphicsPathItem, QGraphicsScene

from diagrammer.models.component_def import ComponentDef
from diagrammer.models.library import ComponentLibrary

logger = logging.getLogger(__name__)


class InteractionMode(Enum):
    """The current mouse interaction mode for the scene."""
    SELECT = auto()
    PLACE = auto()
    CONNECT = auto()


# Rubber-band line style for in-progress connections
_RUBBERBAND_PEN = QPen(QColor(100, 100, 255, 180), 2.0, Qt.PenStyle.DashLine)

# Maximum distance (in screen pixels) to snap to a target port during
# connection. Converted to scene units at the current zoom via
# DiagramScene._pick_tolerance so snapping feels the same at any zoom.
PORT_SNAP_DISTANCE = 20.0

# Layer-aware Z stacking.
# Each layer occupies a Z band of width LAYER_STRIDE. Within a band, items sit
# in one of two type bases (artwork < annotations) and then at a small
# intra-base offset that grows with insertion order. Layer index 0 is the
# *top* layer (Illustrator convention), so it gets the highest band.
LAYER_STRIDE = 1000.0

# Type Z bases — must stay below LAYER_STRIDE so they never bleed into the
# next layer band.
#
# Shapes, SVG images, components, junctions and wires share ONE base: inside a
# layer they stack purely in the order they were added, so the thing you just
# dropped, pasted or brought to front covers what was already there, and a
# wire still covers the parts it connects (it is necessarily created after
# them). They used to have a base each (shapes 3 < images 4 < components 5 <
# wires 6), which pinned a wire above every component forever — pasting a part
# over an existing circuit left that circuit's wire stubs painted across it,
# and Bring to Front could not lift it clear.
#
# Annotations keep their own base above the artwork so a label is never buried
# by a wire or part drawn later.
ARTWORK_BASE_Z = 5.0
ANNOTATION_BASE_Z = 8.0


def _type_base_z(item) -> float:
    from diagrammer.items.annotation_item import AnnotationItem
    from diagrammer.items.component_item import ComponentItem
    from diagrammer.items.connection_item import ConnectionItem
    from diagrammer.items.junction_item import JunctionItem
    from diagrammer.items.shape_item import LineItem, ShapeItem
    from diagrammer.items.svg_image_item import SvgImageItem
    if isinstance(item, AnnotationItem):
        return ANNOTATION_BASE_Z
    if isinstance(item, (JunctionItem, ConnectionItem, ComponentItem,
                         SvgImageItem, ShapeItem, LineItem)):
        return ARTWORK_BASE_Z
    return 0.0


class DiagramScene(QGraphicsScene):
    """Central scene that holds all diagram items.

    Manages interaction modes, owns the undo stack, and handles
    connection creation via port-to-port dragging.
    """

    mode_changed = Signal(InteractionMode)
    cursor_scene_pos_changed = Signal(float, float)  # x, y in scene coords
    # Regularize Wiring (#47): a wire just drawn joins leads that disagree.
    # (list of wirecheck Findings with verified fixes, QPointF near the wire)
    wiring_disagreement = Signal(object, object)
    labels_hidden_changed = Signal(bool)
    # The document's mode and presentation changed (a DocumentProfile, or
    # None for a document that has not chosen one; see modes/profile.py).
    profile_changed = Signal(object)

    def __del__(self) -> None:
        """Empty the undo stack before a garbage-collected scene is torn down.

        A scene with no Qt parent belongs to Python, and when it is freed as
        part of a reference cycle (items and commands all point back at their
        scene, so it nearly always is) the collector clears the wrappers in
        no particular order. If it clears the undo stack's wrapper before the
        scene's, shiboken hands each pushed command back to Python, which
        deletes it; the scene's C++ destructor then deletes the undo stack,
        which deletes those commands a second time. That is a double free:
        heap corruption (0xc0000374) on Windows, a segfault on Linux. Found
        crashing test processes at exit; the MCP server's headless diagrams
        are Python-owned scenes too.

        Finalizers run before the collector clears anything (PEP 442), so
        here every command is still intact and Qt can delete them properly.
        Scenes with a Qt parent (every document tab in the app) are deleted
        by Qt, not here; ``ownedByPython`` leaves them alone.
        """
        try:
            import shiboken6
            if not (shiboken6.isValid(self) and shiboken6.ownedByPython(self)):
                return
            stack = self.__dict__.get("_undo_stack")
            if stack is None or not shiboken6.isValid(stack):
                return
            stack.blockSignals(True)
            stack.clear()
        except Exception:
            # Never raise from a finalizer (and at interpreter exit modules
            # may already be half gone).
            pass

    def __init__(self, library: ComponentLibrary | None = None, parent: QObject | None = None):
        super().__init__(parent)
        self._mode = InteractionMode.SELECT
        self._undo_stack = QUndoStack(self)
        # Rebuild routes after any undo/redo so waypoints and positions stay in sync
        self._undo_stack.indexChanged.connect(self._on_undo_redo)
        self._suppress_undo_updates = False  # set True during macros to skip route rebuilds
        self._band_tops: dict[tuple[int, float], float] = {}  # (layer, type base) -> top offset
        self._library = library or ComponentLibrary()
        # Document-wide "hide labels" (View menu). Saved in the .dgm; the
        # per-part label state is kept so showing them again restores it.
        self._labels_hidden = False
        # The document profile (modes phase 1): mode + presentation, saved in
        # the .dgm. None until the window or a load sets one; the serializer
        # then infers it from the parts.
        self._profile = None

        # Drag-tracking for move undo support

        # Connection-in-progress state
        self._connecting_from_port = None  # PortItem or None
        self._rubberband_path: QGraphicsPathItem | None = None
        self._rubberband_dots: list[QGraphicsEllipseItem] = []  # waypoint markers
        self._current_target_port = None   # PortItem currently highlighted as target
        # Components whose ports are force-shown for the in-progress wire
        # (see ``_update_wiring_port_reveal``).
        self._wiring_revealed: set = set()
        # Junctions created for the in-progress connection. They are added
        # to the scene eagerly (the preview needs their port), then either
        # pushed onto the undo stack with the finished connection or
        # removed again when the connection is cancelled.
        self._pending_new_junctions: list = []
        # (host ConnectionItem, JunctionItem) recorded when a T-junction
        # is dropped onto a wire; consumed by _split_pending_host_wire.
        self._pending_wire_split: tuple | None = None

        # Rotation pivot port — set via Shift+click on a port
        self._rotation_pivot_port = None  # PortItem or None
        self._hovered_port = None  # PortItem under the pointer (orange), or None

        # Ports selected for alignment — set via Ctrl+click on ports
        self._alignment_ports: list = []  # list of PortItem

        # Default routing mode for new connections
        from diagrammer.items.connection_item import ROUTE_ORTHO
        self._default_routing_mode: str = ROUTE_ORTHO

        # Layer management
        from diagrammer.panels.layers_panel import LayerManager
        self._layer_manager = LayerManager()

        # Port-to-connections index for efficient junction lookups
        # Maps id(port) → list[ConnectionItem]
        self._port_connections: dict[int, list] = {}

        # Pair-level crossover overrides. Key: frozenset({id_a, id_b}) of
        # two wires' instance_ids; value: {"style": "plain"|"hop",
        # "owner": instance_id|None} (either key optional). Pair-level
        # means ALL crossings between the same two wires share one
        # style/owner — a deliberate simplification. Entries referencing
        # missing wires are ignored at render time and pruned on save.
        self._crossover_overrides: dict[frozenset, dict] = {}

        # Scene bounds — large default workspace
        self.setSceneRect(-5000, -5000, 10000, 10000)

    # -- Port-connection index --

    def register_connection(self, conn) -> None:
        """Add *conn* to the port-connections index."""
        from diagrammer.items.junction_item import JunctionItem
        for port in (conn.source_port, conn.target_port):
            if port is not None:
                key = id(port)
                bucket = self._port_connections.setdefault(key, [])
                if conn not in bucket:
                    bucket.append(conn)
                comp = port.component
                if isinstance(comp, JunctionItem):
                    # Once wires meet here the junction may paint its dot
                    # (three or more) — make hidden endpoint anchors visible.
                    if len(bucket) >= 2 and not comp.isVisible():
                        comp.setVisible(True)
                    comp.update()

    def unregister_connection(self, conn) -> None:
        """Remove *conn* from the port-connections index."""
        from diagrammer.items.junction_item import JunctionItem
        for port in (conn.source_port, conn.target_port):
            if port is not None:
                key = id(port)
                bucket = self._port_connections.get(key)
                if bucket is not None:
                    try:
                        bucket.remove(conn)
                    except ValueError:
                        pass
                    if not bucket:
                        del self._port_connections[key]
                comp = port.component
                if isinstance(comp, JunctionItem):
                    comp.update()

    def connections_on_port(self, port) -> list:
        """Return all connections attached to *port* (O(1) lookup)."""
        return list(self._port_connections.get(id(port), []))

    def is_free_end(self, port) -> bool:
        """True if *port* is a junction that exactly one wire ends on.

        Only such an end may be extended or merged into another wire.
        A junction two wires already share is a corner join or a tee:
        rewiring one of them through it would leave the others ending
        on a junction that no longer connects to anything, so a wire
        started or finished there must branch instead, making a real
        three-way tee.
        """
        from diagrammer.items.cable_item import is_cable_end
        from diagrammer.items.junction_item import JunctionItem
        if port is None or not isinstance(port.component, JunctionItem):
            return False
        # A cable's end is its own part: never extended or merged.
        if is_cable_end(port.component):
            return False
        return len(self._port_connections.get(id(port), [])) == 1

    def clear(self) -> None:
        """Clear scene and reset port-connections index."""
        self._band_tops = {}
        self._port_connections.clear()
        self._crossover_overrides.clear()
        super().clear()

    # -- Crossover overrides --

    @staticmethod
    def crossover_key(id_a: str, id_b: str) -> frozenset:
        return frozenset((id_a, id_b))

    def get_crossover_override(self, id_a: str, id_b: str) -> dict | None:
        return self._crossover_overrides.get(self.crossover_key(id_a, id_b))

    def set_crossover_override(self, id_a: str, id_b: str, entry: dict | None) -> None:
        """Raw dict mutation, no undo — used by SetCrossoverStyleCommand.

        ``entry=None`` deletes the override (style/owner fall back to the
        global default and the z-order rule).
        """
        key = self.crossover_key(id_a, id_b)
        if entry:
            self._crossover_overrides[key] = dict(entry)
        else:
            self._crossover_overrides.pop(key, None)

    def default_crossover_style(self) -> str:
        from diagrammer.panels.settings_dialog import app_settings
        return getattr(app_settings, "default_crossover_style", "plain")

    def crossover_scan_needed(self) -> bool:
        """False when no wire could possibly need hop geometry.

        Keeps the O(wires x segments^2) crossing scan entirely off for
        documents that use plain crossings only.
        """
        return bool(self._crossover_overrides) or self.default_crossover_style() == "hop"

    def find_wire_at(self, scene_pos: QPointF, tolerance: float,
                     exclude_port=None):
        """Find the wire nearest *scene_pos* within *tolerance*.

        Returns ``(connection, projected_point)`` for the closest point
        on the wire's expanded route, or None. Wires with an endpoint on
        *exclude_port* are skipped (used while routing so a new wire
        can't terminate on itself), as are wires on hidden layers.
        """
        from diagrammer.items.connection_item import ConnectionItem
        from diagrammer.utils.geometry import closest_point_on_segment

        best_conn = None
        best_proj = None
        best_dist = tolerance
        for item in self.items():
            if not isinstance(item, ConnectionItem) or not item.isVisible():
                continue
            if exclude_port is not None and (
                    item.source_port is exclude_port
                    or item.target_port is exclude_port):
                continue
            pts = item.all_points()
            n = len(pts)
            num_segs = n if item.closed else n - 1
            for i in range(num_segs):
                proj, dist = closest_point_on_segment(
                    scene_pos, pts[i], pts[(i + 1) % n])
                if dist < best_dist:
                    best_dist = dist
                    best_proj = proj
                    best_conn = item
        if best_conn is None:
            return None
        return best_conn, best_proj

    def find_wire_arrow_at(self, scene_pos: QPointF, tolerance: float):
        """Find the wire direction arrow nearest *scene_pos*.

        Returns ``(connection, arrow_index)`` or None. *tolerance* is a
        minimum pick radius in scene units; larger arrows are clickable
        over their full extent. Delegates the per-wire hit test to
        ``ConnectionItem._nearest_arrow`` so scene- and item-level picks
        share one tolerance model. Wires on hidden layers are skipped.
        """
        from diagrammer.items.connection_item import ConnectionItem

        best = None
        best_dist = float("inf")
        for item in self.items():
            if (not isinstance(item, ConnectionItem) or not item._arrows
                    or not item.isVisible()):
                continue
            hit = item._nearest_arrow(scene_pos, tolerance)
            if hit is not None and hit[1] < best_dist:
                best_dist = hit[1]
                best = (item, hit[0])
        return best

    def find_crossing_at(self, scene_pos: QPointF, tolerance: float):
        """Find a wire-crossing near *scene_pos*.

        Returns ``(owner_conn, other_conn, point)`` for the geometric
        crossing nearest the position within *tolerance*, or None. Works
        regardless of the crossing's resolved style, so a plain crossing
        can be right-clicked to restyle or convert it. Wires on hidden
        layers are skipped.
        """
        from diagrammer.items.connection_item import ConnectionItem
        from diagrammer.utils.geometry import (
            closest_point_on_segment,
            point_distance,
            segment_intersection,
        )

        candidates = []
        for item in self.items():
            if not isinstance(item, ConnectionItem) or not item.isVisible():
                continue
            if item.is_cable:      # a cable never hops or crosses over
                continue
            rect = getattr(item, '_expanded_rect', None)
            if rect is None:
                continue
            if rect.adjusted(-tolerance, -tolerance, tolerance, tolerance).contains(scene_pos):
                candidates.append(item)

        best = None
        best_dist = tolerance
        for ai in range(len(candidates)):
            for bi in range(ai + 1, len(candidates)):
                conn_a, conn_b = candidates[ai], candidates[bi]
                a_pts, b_pts = conn_a._expanded, conn_b._expanded
                na, nb = len(a_pts), len(b_pts)
                a_segs = na if conn_a._closed else na - 1
                b_segs = nb if conn_b._closed else nb - 1
                for i in range(a_segs):
                    p1, p2 = a_pts[i], a_pts[(i + 1) % na]
                    _, d_a = closest_point_on_segment(scene_pos, p1, p2)
                    if d_a > tolerance:
                        continue
                    for j in range(b_segs):
                        q1, q2 = b_pts[j], b_pts[(j + 1) % nb]
                        _, d_b = closest_point_on_segment(scene_pos, q1, q2)
                        if d_b > tolerance:
                            continue
                        hit = segment_intersection(
                            p1, p2, q1, q2, endpoint_exclusion=1.0,
                        )
                        if hit is None:
                            continue
                        d = point_distance(hit, scene_pos)
                        if d <= best_dist:
                            best_dist = d
                            best = (conn_a, conn_b, hit)

        if best is None:
            return None
        conn_a, conn_b, hit = best
        _style, owner_id, _flip = self.resolve_crossover(conn_a, conn_b)
        if owner_id == conn_b.instance_id:
            conn_a, conn_b = conn_b, conn_a
        return conn_a, conn_b, hit

    def resolve_crossover(self, conn_a, conn_b) -> tuple[str, str, bool]:
        """Return ``(style, owner_instance_id, flip)`` for a pair of wires.

        Style: the pair's override, else the global default. Owner (the
        wire that arcs over the other): the override's owner if it still
        names one of the pair, else the wire with the higher zValue
        (tie → larger instance_id). Flip: True mirrors the hop's bulge to
        the opposite side (default False).
        """
        ov = self._crossover_overrides.get(
            self.crossover_key(conn_a.instance_id, conn_b.instance_id))
        style = (ov or {}).get("style") or self.default_crossover_style()
        owner = (ov or {}).get("owner")
        if owner not in (conn_a.instance_id, conn_b.instance_id):
            if conn_a.zValue() != conn_b.zValue():
                owner = (conn_a.instance_id
                         if conn_a.zValue() > conn_b.zValue()
                         else conn_b.instance_id)
            else:
                owner = max(conn_a.instance_id, conn_b.instance_id)
        flip = bool((ov or {}).get("flip", False))
        return style, owner, flip

    # -- Mode management --

    @property
    def mode(self) -> InteractionMode:
        return self._mode

    @mode.setter
    def mode(self, value: InteractionMode) -> None:
        if self._mode != value:
            self._cancel_connection()
            self._mode = value
            self.mode_changed.emit(value)

    @property
    def profile(self):
        """The document's :class:`~diagrammer.modes.profile.DocumentProfile`,
        or None when none has been chosen (behaves as Open)."""
        return self._profile

    def set_profile(self, profile) -> None:
        """Set the document profile. Not an undo step by itself: a user's
        change goes through ``SetProfileCommand``."""
        if profile == self._profile:
            return
        self._profile = profile
        self.profile_changed.emit(profile)

    @property
    def labels_hidden(self) -> bool:
        return self._labels_hidden

    def set_labels_hidden(self, hidden: bool) -> None:
        """Hide or show every component label in this document."""
        from diagrammer.items.component_item import ComponentItem
        self._labels_hidden = bool(hidden)
        for item in self.items():
            if isinstance(item, ComponentItem):
                item.refresh_labels()
        self.labels_hidden_changed.emit(self._labels_hidden)

    @property
    def undo_stack(self) -> QUndoStack:
        return self._undo_stack

    @property
    def library(self) -> ComponentLibrary:
        return self._library

    @property
    def layer_manager(self):
        return self._layer_manager

    def apply_layer_state(self) -> None:
        """Update item visibility and selectability based on layer settings."""
        from diagrammer.items.annotation_item import AnnotationItem
        from diagrammer.items.component_item import ComponentItem
        from diagrammer.items.connection_item import ConnectionItem
        from diagrammer.items.junction_item import JunctionItem
        from diagrammer.items.shape_item import LineItem, ShapeItem
        from diagrammer.items.svg_image_item import SvgImageItem

        # Recompute Z values so layer order drives stacking (Illustrator semantics).
        self.reflow_z()

        for item in self.items():
            layer_idx = getattr(item, '_layer_index', 0)
            if layer_idx < 0 or layer_idx >= len(self._layer_manager.layers):
                layer_idx = 0

            layer = self._layer_manager.layers[layer_idx]

            # Visibility and lock. Nothing is ever ItemIsMovable — the
            # view moves items through DragSession — so a lock is just
            # "not selectable", which keeps it out of every drag.
            # (Junctions must be in this loop: leaving them out once left
            # a wire end dot painted on an otherwise blank canvas when a
            # layer was hidden.)
            if isinstance(item, (ComponentItem, ConnectionItem, ShapeItem, LineItem,
                                 SvgImageItem, AnnotationItem, JunctionItem)):
                item.setVisible(layer.visible)
                item.setFlag(item.GraphicsItemFlag.ItemIsSelectable, not layer.locked)

    def assign_active_layer(self, item) -> None:
        """Assign the active layer index to a newly created item."""
        item._layer_index = self._layer_manager.active_index

    def remap_layer_swap(self, old_idx: int, new_idx: int) -> None:
        """Items pointing at `old_idx` should follow that layer to `new_idx`."""
        for it in self.items():
            li = getattr(it, '_layer_index', None)
            if li is None:
                continue
            if li == old_idx:
                it._layer_index = new_idx
            elif li == new_idx:
                it._layer_index = old_idx

    def remap_layer_removed(self, removed_idx: int) -> None:
        """Items on `removed_idx` collapse onto the previous layer; everything
        above shifts down by one slot."""
        target = max(0, removed_idx - 1)
        for it in self.items():
            li = getattr(it, '_layer_index', None)
            if li is None:
                continue
            if li == removed_idx:
                it._layer_index = target
            elif li > removed_idx:
                it._layer_index = li - 1

    # -- Layer-aware Z computation --

    def _layer_band_base(self, layer_idx: int) -> float:
        """Z value at the bottom of the given layer's band. Index 0 = top."""
        n = max(1, len(self._layer_manager.layers))
        if layer_idx < 0 or layer_idx >= n:
            layer_idx = 0
        return (n - 1 - layer_idx) * LAYER_STRIDE

    def assign_item_z(self, item) -> float:
        """Assign a Z value to `item` placing it on top of its (layer, type) band.

        Returns the Z value assigned so callers (e.g. undo commands) can cache it.
        """
        layer_idx = getattr(item, '_layer_index', 0)
        band = self._layer_band_base(layer_idx)
        type_base = _type_base_z(item)
        key = (layer_idx, type_base)
        # The top of each (layer, type) band is cached: scanning every
        # scene item per added item made a paste O(items x scene), which
        # on a large diagram was tens of seconds. reflow_z rebuilds the
        # cache; anything else that writes Z directly invalidates it.
        max_offset = self._band_tops.get(key)
        if max_offset is None:
            max_offset = 0.0
            for other in self.items():
                if other is item:
                    continue
                if getattr(other, '_layer_index', 0) != layer_idx:
                    continue
                if _type_base_z(other) != type_base:
                    continue
                offset = other.zValue() - band - type_base
                if offset > max_offset:
                    max_offset = offset
        new_offset = max_offset + 0.001
        self._band_tops[key] = new_offset
        z = band + type_base + new_offset
        item.setZValue(z)
        return z

    def invalidate_z_bands(self) -> None:
        """Forget cached band tops; the next assign_item_z rescans."""
        self._band_tops = {}

    def reflow_z(self) -> None:
        """Recompute Z for every known item from its layer index.

        Preserves relative order within each (layer, type) band by sorting on
        the items' current Z. Call this after layer reorder, layer add/remove,
        or after loading a file.
        """
        from diagrammer.items.annotation_item import AnnotationItem
        from diagrammer.items.component_item import ComponentItem
        from diagrammer.items.connection_item import ConnectionItem
        from diagrammer.items.junction_item import JunctionItem
        from diagrammer.items.shape_item import LineItem, ShapeItem
        from diagrammer.items.svg_image_item import SvgImageItem
        KNOWN = (
            ComponentItem, ConnectionItem, JunctionItem,
            ShapeItem, LineItem, AnnotationItem, SvgImageItem,
        )
        buckets: dict[tuple[int, float], list] = {}
        for it in self.items():
            if not isinstance(it, KNOWN):
                continue
            layer_idx = getattr(it, '_layer_index', 0)
            if layer_idx < 0 or layer_idx >= len(self._layer_manager.layers):
                layer_idx = 0
                it._layer_index = 0
            key = (layer_idx, _type_base_z(it))
            buckets.setdefault(key, []).append(it)
        self._band_tops = {}
        for (layer_idx, type_base), items in buckets.items():
            items.sort(key=lambda x: x.zValue())
            band = self._layer_band_base(layer_idx)
            for i, it in enumerate(items):
                it.setZValue(band + type_base + 0.001 * (i + 1))
            self._band_tops[(layer_idx, type_base)] = 0.001 * len(items)

    def flash_layer(self, layer_index: int) -> None:
        """Briefly highlight all items on the given layer with a selection flash."""
        from diagrammer.items.component_item import ComponentItem
        from diagrammer.items.connection_item import ConnectionItem
        from diagrammer.items.junction_item import JunctionItem
        from diagrammer.items.shape_item import LineItem, ShapeItem
        from diagrammer.items.svg_image_item import SvgImageItem
        from PySide6.QtCore import QTimer

        # Collect items on this layer
        targets = []
        from diagrammer.items.annotation_item import AnnotationItem
        for item in self.items():
            if not isinstance(item, (ComponentItem, ConnectionItem, JunctionItem, ShapeItem, LineItem, SvgImageItem, AnnotationItem)):
                continue
            if getattr(item, '_layer_index', 0) == layer_index:
                targets.append(item)

        if not targets:
            return

        # Flash: temporarily select them, then restore after 400ms
        old_selection = [i for i in self.selectedItems()]
        self.clearSelection()
        for item in targets:
            if item.isVisible():
                item.setSelected(True)

        def restore():
            self.clearSelection()
            for item in old_selection:
                if item.scene() is self:
                    item.setSelected(True)

        QTimer.singleShot(400, self, restore)

    @property
    def default_routing_mode(self) -> str:
        return self._default_routing_mode

    @default_routing_mode.setter
    def default_routing_mode(self, mode: str) -> None:
        self._default_routing_mode = mode
        # Update all existing connections to the new mode. A curved wire
        # is a deliberate choice (a style's or the user's), not the
        # app-wide ortho / 45-degree preference: it stays a curve.
        from diagrammer.items.connection_item import ConnectionItem, ROUTE_CURVE
        for item in self.items():
            if isinstance(item, ConnectionItem) and item.routing_mode != ROUTE_CURVE:
                item.routing_mode = mode

    # -- Component placement via drop --

    def is_active_layer_locked(self) -> bool:
        """Check if the active layer is locked."""
        return self._layer_manager.active_layer.locked

    def place_component(self, component_def: ComponentDef, pos: QPointF) -> None:
        """Place a component on the scene at the given position (undoable)."""
        if self.is_active_layer_locked():
            from PySide6.QtWidgets import QMessageBox
            QMessageBox.warning(None, "Layer Locked",
                                f"Cannot add to locked layer \"{self._layer_manager.active_layer.name}\".\n"
                                "Unlock the layer or switch to a different one.")
            return
        if getattr(component_def, "cable_kind", None):
            self.place_cable(component_def, pos)
            return
        from diagrammer.commands.add_command import AddComponentCommand
        cmd = AddComponentCommand(self, component_def, pos, snap_port_to_grid=True)
        self._undo_stack.push(cmd)

    def place_cable(self, component_def: ComponentDef, pos: QPointF):
        """Drop a routable cable (a ``data-cable`` library entry): two ends
        and the cable between them, in one undo step. Returns the cable."""
        from diagrammer.commands.add_command import AddItemsCommand
        from diagrammer.items.cable_item import cable_from_def
        views = self.views()
        spacing = None
        if views and getattr(views[0], '_snap_enabled', True):
            spacing = getattr(views[0], 'grid_spacing', None)
        a, b, cable = cable_from_def(component_def, pos, spacing)
        cable.routing_mode = self.default_routing_mode
        for item in (a, b, cable):
            self.assign_active_layer(item)
        self._undo_stack.push(AddItemsCommand(
            self, [a, b, cable], text=f"Add {component_def.name}"))
        return cable

    # -- Connection creation --

    def _all_component_items(self):
        """Yield all ComponentItem instances in the scene."""
        from diagrammer.items.component_item import ComponentItem
        for item in self.items():
            if isinstance(item, ComponentItem):
                yield item

    def _all_port_items(self):
        """Yield all PortItem instances in the scene."""
        for comp in self._all_component_items():
            yield from comp.ports

    def _pick_tolerance(self, pixels: float) -> float:
        """Convert a screen-pixel tolerance to scene units at the current zoom."""
        views = self.views()
        if views and hasattr(views[0], 'pick_tolerance'):
            return views[0].pick_tolerance(pixels)
        return pixels

    def adopt_pending_junction(self, junction) -> None:
        """Track a junction created for the in-progress connection.

        Adopted junctions are pushed onto the undo stack with the finished
        connection, or removed from the scene if the connection is
        cancelled — they must never outlive a wire that was never made.
        """
        if junction not in self._pending_new_junctions:
            self._pending_new_junctions.append(junction)

    def begin_connection(self, port) -> None:
        """Start drawing a connection from the given port."""
        from diagrammer.items.port_item import PortItem
        if not isinstance(port, PortItem):
            return
        self._connecting_from_port = port
        self._preview_routing = self._routing_for_new_wire(port)

        # Reveal candidate target ports per the "Show ports while wiring"
        # setting. Hover can't do this job: the view consumes mouse moves
        # while a wire is in progress, so components never see hover events.
        self._wiring_revealed = set()
        self._update_wiring_port_reveal(port.scene_center())

        # Create rubber-band path (polyline that shows waypoints)
        self._rubberband_path = QGraphicsPathItem()
        self._rubberband_path.setPen(_RUBBERBAND_PEN)
        self._rubberband_path.setZValue(100)
        self.addItem(self._rubberband_path)

    def _routing_for_new_wire(self, port) -> str:
        """The routing a wire started at *port* will get: its wire
        style's, else the document default. For the rubber band only."""
        try:
            from diagrammer.commands.wire_style_command import new_wire_style_key
            from diagrammer.modes.wire_styles import resolve
            style = resolve(new_wire_style_key(self, port, None),
                            getattr(self, "profile", None))
            if style is not None and style.routing:
                return style.routing
        except Exception:  # a broken user manifest must not stop wiring
            pass
        return self._default_routing_mode

    def update_connection_rubberband(
        self, scene_pos: QPointF, trace_vertices: list[QPointF] | None = None,
        free_end: QPointF | None = None,
    ) -> None:
        """Update the rubber-band polyline and highlight the nearest valid target port.

        Args:
            scene_pos: Current cursor position in scene coords; ports and
                wires are searched from here.
            trace_vertices: Accumulated waypoints from trace routing mode.
            free_end: Where the wire's end lands when no port or wire is
                in reach (the view's snapped landing point). Without it
                the end follows the cursor.
        """
        if not self._rubberband_path or not self._connecting_from_port:
            return

        start = self._connecting_from_port.scene_center()

        self._update_wiring_port_reveal(scene_pos)

        # Find nearest valid target port
        nearest_port = self._find_nearest_target_port(scene_pos)

        # Update target highlight
        if nearest_port is not self._current_target_port:
            if self._current_target_port is not None:
                self._current_target_port.set_target_highlight(False)
                self._restore_unrevealed_port(self._current_target_port)
            if nearest_port is not None:
                nearest_port.set_target_highlight(True)
                # The snap target is always shown, whatever the reveal mode.
                nearest_port.setVisible(True)
            self._current_target_port = nearest_port

        # Determine end point — port, wire snap, or cursor
        wire_snap_pos = None
        if nearest_port is not None:
            end = nearest_port.scene_center()
        else:
            # Check for nearby wire to show junction snap preview
            wire_snap_pos = self._find_nearest_wire_snap(scene_pos)
            if wire_snap_pos is not None:
                end = wire_snap_pos
            else:
                end = free_end if free_end is not None else scene_pos

        # Build the routed preview
        from diagrammer.utils.geometry import ortho_route, ortho_route_45, build_rounded_path
        waypoints = trace_vertices or []
        key_pts = [start] + list(waypoints) + [end]

        mode = getattr(self, "_preview_routing", None) or self._default_routing_mode
        if mode == "curve":
            from diagrammer.items.connection_item import ConnectionItem
            from diagrammer.utils.geometry import curve_path, curve_pieces

            def outward(port):
                if port is None:
                    return None
                d = ConnectionItem._get_scene_approach(port)
                return d if abs(d[0]) + abs(d[1]) > 0 else None
            sdir = outward(self._connecting_from_port)
            t = outward(nearest_port)
            edir = (-t[0], -t[1]) if t else None
            path = curve_path(curve_pieces(key_pts, sdir, edir))
            expanded = []
        elif mode == "direct":
            expanded = list(key_pts)
        else:
            use_45 = mode == "ortho_45"
            router = ortho_route_45 if use_45 else ortho_route
            expanded = []
            for i in range(len(key_pts) - 1):
                seg = router(key_pts[i], key_pts[i + 1])
                if expanded:
                    expanded.extend(seg[1:])
                else:
                    expanded.extend(seg)

        if mode == "curve":
            pass
        elif len(expanded) >= 3:
            # Render with rounded corners for realistic preview
            from diagrammer.panels.settings_dialog import app_settings
            is_closing = (nearest_port is not None
                          and nearest_port is self._connecting_from_port)
            path = build_rounded_path(
                expanded, app_settings.default_corner_radius,
                closed=is_closing,
            )
        else:
            path = QPainterPath()
            if expanded:
                path.moveTo(expanded[0])
                for pt in expanded[1:]:
                    path.lineTo(pt)
        self._rubberband_path.setPath(path)

        # Draw waypoint dot markers
        self._clear_rubberband_dots()
        dot_pen = QPen(QColor(100, 100, 255), 1.0)
        dot_brush = QBrush(QColor(100, 100, 255, 200))
        for wp in waypoints:
            r = 4.0
            dot = QGraphicsEllipseItem(QRectF(-r, -r, r * 2, r * 2))
            dot.setPos(wp)
            dot.setPen(dot_pen)
            dot.setBrush(dot_brush)
            dot.setZValue(101)
            self.addItem(dot)
            self._rubberband_dots.append(dot)

        # Grid snap crosshair indicator — shows where the next waypoint would land
        if nearest_port is None and wire_snap_pos is None:
            from diagrammer.canvas.grid import snap_to_grid
            views = self.views()
            if views and getattr(views[0], '_snap_enabled', True):
                snapped = (end if free_end is not None
                           else snap_to_grid(end, views[0].grid_spacing))
                cross_size = 6.0
                cross_pen = QPen(QColor(150, 150, 150, 180), 1.0)
                from PySide6.QtWidgets import QGraphicsLineItem
                h_line = QGraphicsLineItem(
                    snapped.x() - cross_size, snapped.y(),
                    snapped.x() + cross_size, snapped.y(),
                )
                h_line.setPen(cross_pen)
                h_line.setZValue(101)
                self.addItem(h_line)
                self._rubberband_dots.append(h_line)
                v_line = QGraphicsLineItem(
                    snapped.x(), snapped.y() - cross_size,
                    snapped.x(), snapped.y() + cross_size,
                )
                v_line.setPen(cross_pen)
                v_line.setZValue(101)
                self.addItem(v_line)
                self._rubberband_dots.append(v_line)

        # Wire-snap junction preview (orange dot)
        if wire_snap_pos is not None:
            r = 6.0
            jdot = QGraphicsEllipseItem(QRectF(-r, -r, r * 2, r * 2))
            jdot.setPos(wire_snap_pos)
            jdot.setPen(QPen(QColor(255, 140, 0), 2.0))
            jdot.setBrush(QBrush(QColor(255, 140, 0, 120)))
            jdot.setZValue(101)
            self.addItem(jdot)
            self._rubberband_dots.append(jdot)

    # Screen-pixel margin around a component's bounds inside which its
    # ports are revealed in "nearby" mode.
    _WIRING_REVEAL_MARGIN_PX = 40.0

    def _update_wiring_port_reveal(self, scene_pos: QPointF) -> None:
        """Show ports on the components the in-progress wire could target.

        ``wiring_port_reveal`` is ``"all"`` (every component), ``"nearby"``
        (the source component plus any whose bounds lie within a screen
        margin of the cursor) or ``"target"`` (none beyond the source;
        only the snap target lights up). Snapping is geometric and ignores
        visibility, so this is purely a visual aid.
        """
        from diagrammer.items.component_item import ComponentItem
        from diagrammer.panels.settings_dialog import app_settings

        mode = getattr(app_settings, "wiring_port_reveal", "nearby")
        source = self._connecting_from_port
        wanted: set = set()
        src_comp = getattr(source, "component", None)
        if isinstance(src_comp, ComponentItem):
            wanted.add(src_comp)
        if mode == "all":
            wanted.update(self._all_component_items())
        elif mode == "nearby":
            m = self._pick_tolerance(self._WIRING_REVEAL_MARGIN_PX)
            for comp in self._all_component_items():
                if comp.sceneBoundingRect().adjusted(-m, -m, m, m).contains(scene_pos):
                    wanted.add(comp)

        for comp in self._wiring_revealed - wanted:
            if comp.scene() is self:
                comp.restore_port_visibility()
        for comp in wanted - self._wiring_revealed:
            comp.show_all_ports()
        self._wiring_revealed = wanted
        # A restore above may have re-hidden the current snap target.
        if self._current_target_port is not None:
            self._current_target_port.setVisible(True)

    def _restore_unrevealed_port(self, port) -> None:
        """Re-hide a former snap target unless its component is revealed."""
        from diagrammer.items.component_item import ComponentItem
        comp = getattr(port, "component", None)
        if (isinstance(comp, ComponentItem) and comp not in self._wiring_revealed
                and comp.scene() is self):
            comp.restore_port_visibility()

    def _clear_rubberband_dots(self) -> None:
        for dot in self._rubberband_dots:
            self.removeItem(dot)
        self._rubberband_dots.clear()

    def _find_nearest_wire_snap(self, scene_pos: QPointF) -> QPointF | None:
        """Find the nearest point on an existing wire within snap distance."""
        from diagrammer.items.connection_item import ConnectionItem
        from diagrammer.utils.geometry import closest_point_on_segment

        WIRE_SNAP_DIST = 15.0  # screen px
        source = self._connecting_from_port

        best_proj = None
        best_dist = self._pick_tolerance(WIRE_SNAP_DIST)

        for item in self.items():
            if not isinstance(item, ConnectionItem) or item.is_cable:
                continue
            if source and (item.source_port is source or item.target_port is source):
                continue
            pts = item.all_points()
            for i in range(len(pts) - 1):
                proj, dist = closest_point_on_segment(scene_pos, pts[i], pts[i + 1])
                if dist < best_dist:
                    best_dist = dist
                    best_proj = proj

        return best_proj

    def _find_nearest_target_port(self, scene_pos: QPointF):
        """Find the nearest valid target port within PORT_SNAP_DISTANCE of scene_pos."""
        from diagrammer.items.port_item import PortItem

        source = self._connecting_from_port
        if source is None:
            return None

        best_port = None
        best_dist = self._pick_tolerance(PORT_SNAP_DISTANCE)

        # Check source port for polygon closure (source is on a JunctionItem
        # which isn't yielded by _all_port_items).  Require at least 2 trace
        # vertices so the polygon has 3+ sides.
        views = self.views()
        trace_verts = 0
        if views and hasattr(views[0], '_trace_vertices'):
            trace_verts = len(views[0]._trace_vertices)
        if trace_verts >= 2:
            sc = source.scene_center()
            d = ((sc.x() - scene_pos.x()) ** 2
                 + (sc.y() - scene_pos.y()) ** 2) ** 0.5
            if d < best_dist:
                best_dist = d
                best_port = source

        from diagrammer.items.junction_item import JunctionItem

        def _junction_ports():
            # Existing junction ports are valid targets too, so a third
            # branch reuses the junction instead of stacking a second,
            # invisible one on top of it.
            for item in self.items():
                if getattr(item, "is_cable_end", False):
                    yield from item.attach_ports   # never the cable's anchor
                elif isinstance(item, JunctionItem):
                    yield item.port

        for port in (*self._all_port_items(), *_junction_ports()):
            # Skip only the source port itself — ports on the same component
            # are valid targets (e.g. wiring a loop between an inductor's ends).
            if port is source:
                continue
            # Skip ports that already have a connection to the source
            if self._connection_exists(source, port):
                continue

            port_center = port.scene_center()
            dx = port_center.x() - scene_pos.x()
            dy = port_center.y() - scene_pos.y()
            dist = (dx * dx + dy * dy) ** 0.5

            if dist < best_dist:
                best_dist = dist
                best_port = port

        return best_port

    def finish_connection(self, cursor_pos: QPointF | None = None) -> bool:
        """Complete the connection to the currently highlighted target port.

        Returns True if a connection was created.
        """
        return self.finish_connection_with_vertices([], cursor_pos=cursor_pos)

    def finish_connection_with_vertices(
        self, vertices: list[QPointF], cursor_pos: QPointF | None = None,
    ) -> bool:
        """Complete the connection with pre-placed intermediate vertices (trace routing).

        If no target port is highlighted, checks if the cursor is near an
        existing wire and creates a junction to terminate on it.

        Returns True if a connection was created.
        """
        target = self._current_target_port
        source = self._connecting_from_port

        if source is None:
            self._cancel_connection()
            return False

        # If no target port, try to join with another wire's endpoint first,
        # then fall back to T-junction on wire body
        if target is None and cursor_pos is not None:
            join_result = self._try_join_wire_endpoint(cursor_pos, source, vertices)
            if join_result:
                self._cleanup_connection_state()
                return True
            target = self._try_junction_on_wire(cursor_pos)

        if target is None:
            self._cancel_connection()
            return False

        # Junctions created for this trace (free start, double-click end,
        # T-junction) must undo together with the connection.
        from diagrammer.commands.connect_command import (
            AddJunctionCommand,
            CreateConnectionCommand,
        )
        pending = [
            j for j in self._pending_new_junctions
            if j in (source.component, target.component)
        ]
        if pending:
            self._undo_stack.beginMacro("Create connection")
        for junction in pending:
            self._undo_stack.push(AddJunctionCommand(self, junction))
        # T-junction: split the host wire at the junction (real topology)
        self._split_pending_host_wire()

        # Create the connection. In Regularize Wiring mode it takes the
        # leads' width and colour (or, from a junction, its net's).
        from diagrammer.panels.settings_dialog import app_settings
        style = None
        if app_settings.regularize_wiring:
            from diagrammer.wirecheck.scene import regularized_style
            style = regularized_style(self, source, target)
        cmd = CreateConnectionCommand(self, source, target, style=style)
        self._undo_stack.push(cmd)

        # Closed polygon: source and target are the same port
        is_closed = source is target

        # Apply vertices if provided.  Add endpoint waypoints at junction ends
        # so the user can grab and move them.
        if vertices and cmd.connection:
            from diagrammer.items.junction_item import JunctionItem
            from diagrammer.utils.geometry import point_distance
            all_verts = list(vertices)
            NEAR = 1.0  # threshold for "already has a vertex here"
            if is_closed:
                # Closed polygon: waypoints ARE the polygon vertices.
                # Prepend the junction position so the corner at the
                # start/end is included in the vertex list.
                src_pos = source.scene_center()
                if not all_verts or point_distance(all_verts[0], src_pos) > NEAR:
                    all_verts.insert(0, src_pos)
                cmd.connection.closed = True
            else:
                # Prepend source position as waypoint if it's a free end (junction)
                if isinstance(source.component, JunctionItem):
                    src_pos = source.scene_center()
                    if not all_verts or point_distance(all_verts[0], src_pos) > NEAR:
                        all_verts.insert(0, src_pos)
                # Append target position as waypoint if it's a free end (junction)
                if isinstance(target.component, JunctionItem):
                    tgt_pos = target.scene_center()
                    if not all_verts or point_distance(all_verts[-1], tgt_pos) > NEAR:
                        all_verts.append(tgt_pos)
            # Routing mode comes from app_settings default (set in CreateConnectionCommand)
            cmd.connection.vertices = all_verts

        # If the new wire's source shares a port with an existing wire's
        # endpoint, merge them so they become one continuous path with
        # corner rounding at the join point.
        if cmd.connection and vertices:
            self._try_merge_at_source(cmd.connection)

        if pending:
            self._undo_stack.endMacro()

        if app_settings.regularize_wiring and source is not target:
            self._report_wiring_disagreement(source, target)

        self._cleanup_connection_state()
        return True

    def _report_wiring_disagreement(self, source, target) -> None:
        """Tell the view when the wire just drawn joins disagreeing leads.

        Checked on the nets at the two ports rather than on the new wire
        object, which a merge at the source may already have replaced.
        """
        try:
            from diagrammer.wirecheck.scene import disagreements_at
            findings = disagreements_at(self, (source, target))
        except Exception:
            logger.debug("Wiring check after connect failed", exc_info=True)
            return
        if findings:
            # The notice is about a wire, so place it by the wire's middle.
            anchor = target.scene_center()
            ids = set(findings[0].wire_ids)
            for conn in self.connections_on_port(target):
                if conn.instance_id in ids:
                    anchor = conn.mapToScene(conn.path().pointAtPercent(0.5))
                    break
            self.wiring_disagreement.emit(findings, anchor)

    def _try_join_wire_endpoint(
        self, cursor_pos: QPointF, source_port, trace_vertices: list[QPointF],
    ) -> bool:
        """Try to join the new wire with another wire's endpoint.

        If the cursor is near the START or END point of an existing wire
        (not a mid-segment point), merge the two paths into one wire
        with a smooth corner. The corner radius is the minimum of both wires.

        Returns True if a join was performed.
        """
        from diagrammer.items.connection_item import ConnectionItem
        from diagrammer.utils.geometry import point_distance

        ENDPOINT_SNAP = 15.0  # screen px

        source = source_port
        best_conn = None
        best_end = None  # "source" or "target"
        best_dist = self._pick_tolerance(ENDPOINT_SNAP)

        for item in self.items():
            if not isinstance(item, ConnectionItem):
                continue
            # Don't join to a wire that starts from the same port
            if item.source_port is source or item.target_port is source:
                continue

            # Only a free end joins; a shared junction gets a branch.
            # Check distance to source endpoint
            src_pos = item.source_port.scene_center()
            d = point_distance(cursor_pos, src_pos)
            if d < best_dist and self.is_free_end(item.source_port):
                best_dist = d
                best_conn = item
                best_end = "source"

            # Check distance to target endpoint
            tgt_pos = item.target_port.scene_center()
            d = point_distance(cursor_pos, tgt_pos)
            if d < best_dist and self.is_free_end(item.target_port):
                best_dist = d
                best_conn = item
                best_end = "target"

        if best_conn is None:
            return False

        # Merge: create a new connection from our source to the other
        # wire's far endpoint, with combined waypoints
        other_wps = [QPointF(w) for w in best_conn.vertices]
        new_radius = min(
            self._get_default_corner_radius(),
            best_conn.corner_radius,
        )

        if best_end == "source":
            # We're joining at the other wire's start → our target is its target
            # Other wire goes: [source → wps... → target]
            # We want: [our source → trace → join(source) → wps... → target]
            new_target = best_conn.target_port
            join_pt = best_conn.source_port.scene_center()
            raw = list(trace_vertices) + [join_pt] + other_wps
        else:
            # We're joining at the other wire's end → our target is its source
            # Other wire goes: [source → wps... → target]
            # We want: [our source → trace → join(target) → reversed wps... → source]
            new_target = best_conn.source_port
            join_pt = best_conn.target_port.scene_center()
            raw = list(trace_vertices) + [join_pt] + list(reversed(other_wps))

        # Prepend source junction position as a waypoint (draggable endpoint)
        from diagrammer.items.junction_item import JunctionItem
        if isinstance(source.component, JunctionItem):
            src_pos = source.scene_center()
            if not raw or point_distance(raw[0], src_pos) > 1.0:
                raw.insert(0, src_pos)

        # Deduplicate consecutive identical points
        merged_wps = [raw[0]] if raw else []
        for pt in raw[1:]:
            prev = merged_wps[-1]
            if abs(pt.x() - prev.x()) > 0.5 or abs(pt.y() - prev.y()) > 0.5:
                merged_wps.append(pt)

        # Delete the other wire
        from diagrammer.commands.delete_command import DeleteCommand
        from diagrammer.commands.connect_command import (
            AddJunctionCommand,
            CreateConnectionCommand,
        )
        self._undo_stack.beginMacro("Join wires")
        # A junction created for this trace (free start) undoes with the wire
        for junction in self._pending_new_junctions:
            if junction is source.component:
                self._undo_stack.push(AddJunctionCommand(self, junction))
        del_cmd = DeleteCommand(self, [best_conn])
        self._undo_stack.push(del_cmd)

        # Create merged connection
        cmd = CreateConnectionCommand(self, source, new_target)
        self._undo_stack.push(cmd)
        if cmd.connection:
            cmd.connection.routing_mode = best_conn.routing_mode
            cmd.connection.corner_radius = new_radius
            cmd.connection.dash = best_conn.dash
            cmd.connection.wire_style = best_conn.wire_style
            cmd.connection.vertices = merged_wps

        self._undo_stack.endMacro()
        return True

    def _try_merge_at_source(self, new_conn) -> None:
        """Merge *new_conn* with an existing wire that shares its source port.

        If another wire has its source or target port == new_conn.source_port,
        the two wires are merged into one continuous path.  The shared port
        position becomes a waypoint so build_rounded_path rounds the corner.
        """
        source_port = new_conn.source_port
        other = None
        other_end = None  # "source" or "target"

        # Merge only onto a free end. If the source junction already joins
        # two wires (a corner or a tee), the new wire is a branch: merging
        # it into one of them would carry that wire away through the
        # junction and leave the other dangling — a fake tee drawn with
        # the old corner's radius.
        from diagrammer.items.cable_item import is_cable_end
        from diagrammer.items.junction_item import JunctionItem
        if not isinstance(source_port.component, JunctionItem):
            return
        if new_conn.is_cable or is_cable_end(source_port.component):
            return
        others = [c for c in self.connections_on_port(source_port)
                  if c is not new_conn and not c.is_cable]
        if len(others) != 1:
            return

        for item in others:
            if item.source_port is source_port:
                other = item
                other_end = "source"
                break
            if item.target_port is source_port:
                other = item
                other_end = "target"
                break

        if other is None:
            return

        # Build merged waypoints: other's path + join point + new's path
        other_wps = [QPointF(w) for w in other.vertices]
        new_wps = [QPointF(w) for w in new_conn.vertices]
        join_pt = source_port.scene_center()
        new_radius = min(new_conn.corner_radius, other.corner_radius)

        if other_end == "source":
            # other: [other.source → ... → other.target]
            # Reverse it so we go other.target → ... → join → new's waypoints → new.target
            merged_source = other.target_port
            raw = list(reversed(other_wps)) + [join_pt] + new_wps
        else:
            # other: [other.source → ... → other.target]
            merged_source = other.source_port
            raw = other_wps + [join_pt] + new_wps

        # Deduplicate consecutive identical points
        merged_wps = [raw[0]] if raw else []
        for pt in raw[1:]:
            prev = merged_wps[-1]
            if abs(pt.x() - prev.x()) > 0.5 or abs(pt.y() - prev.y()) > 0.5:
                merged_wps.append(pt)

        merged_target = new_conn.target_port

        # Delete both old wires, create merged one
        from diagrammer.commands.delete_command import DeleteCommand
        from diagrammer.commands.connect_command import CreateConnectionCommand
        self._undo_stack.beginMacro("Extend wire")
        del_cmd = DeleteCommand(self, [other, new_conn])
        self._undo_stack.push(del_cmd)

        cmd = CreateConnectionCommand(self, merged_source, merged_target)
        self._undo_stack.push(cmd)
        if cmd.connection:
            cmd.connection.routing_mode = new_conn.routing_mode
            cmd.connection.corner_radius = new_radius
            cmd.connection.dash = new_conn.dash
            cmd.connection.wire_style = new_conn.wire_style
            cmd.connection.vertices = merged_wps
        self._undo_stack.endMacro()

    def extend_wire(
        self, conn, extending_end: str,
        new_vertices: list[QPointF], new_target_port=None,
    ) -> None:
        """Extend an existing wire by appending/prepending waypoints and changing an endpoint.

        Args:
            conn: The ConnectionItem to extend.
            extending_end: 'source' or 'target' — the end being extended.
            new_vertices: New trace waypoints (not including the shared endpoint).
            new_target_port: The new endpoint port (junction or component port).
        """
        from diagrammer.items.connection_item import ConnectionItem
        from diagrammer.items.junction_item import JunctionItem
        from diagrammer.utils.geometry import point_distance

        old_wps = [QPointF(w) for w in conn.vertices]
        old_source = conn.source_port
        old_target = conn.target_port
        old_radius = conn.corner_radius

        if extending_end == "target":
            # Extending from the target end: old path + new vertices
            merged_source = old_source
            merged_target = new_target_port
            raw = list(old_wps) + list(new_vertices)
            # Append target position if it's a junction
            if isinstance(merged_target.component, JunctionItem):
                tgt_pos = merged_target.scene_center()
                if not raw or point_distance(raw[-1], tgt_pos) > 1.0:
                    raw.append(tgt_pos)
        else:
            # Extending from the source end: reversed new vertices + old path
            merged_source = new_target_port
            merged_target = old_target
            raw = list(reversed(new_vertices)) + list(old_wps)
            # Prepend source position if it's a junction
            if isinstance(merged_source.component, JunctionItem):
                src_pos = merged_source.scene_center()
                if not raw or point_distance(raw[0], src_pos) > 1.0:
                    raw.insert(0, src_pos)

        # Deduplicate consecutive identical points
        merged_wps = [raw[0]] if raw else []
        for pt in raw[1:]:
            prev = merged_wps[-1]
            if abs(pt.x() - prev.x()) > 0.5 or abs(pt.y() - prev.y()) > 0.5:
                merged_wps.append(pt)

        # Delete old wire and create extended one
        from diagrammer.commands.delete_command import DeleteCommand
        from diagrammer.commands.connect_command import (
            AddJunctionCommand,
            CreateConnectionCommand,
        )

        self._undo_stack.beginMacro("Extend wire")
        # A junction created for this trace (double-click end, T-junction)
        # undoes with the extension
        for junction in self._pending_new_junctions:
            if new_target_port is not None and junction is new_target_port.component:
                self._undo_stack.push(AddJunctionCommand(self, junction))
        # T-junction: split the host wire at the junction (real topology)
        self._split_pending_host_wire()
        del_cmd = DeleteCommand(self, [conn])
        self._undo_stack.push(del_cmd)

        cmd = CreateConnectionCommand(self, merged_source, merged_target)
        self._undo_stack.push(cmd)
        if cmd.connection:
            cmd.connection.routing_mode = conn.routing_mode
            cmd.connection.corner_radius = old_radius
            cmd.connection.vertices = merged_wps
            cmd.connection.line_width = conn.line_width
            cmd.connection.line_color = conn.line_color
            cmd.connection.style_deliberate = conn.style_deliberate
            cmd.connection.dash = conn.dash
            cmd.connection.wire_style = conn.wire_style
        self._undo_stack.endMacro()
        self._cleanup_connection_state()

    def _get_default_corner_radius(self) -> float:
        from diagrammer.panels.settings_dialog import app_settings
        return app_settings.default_corner_radius

    def _try_junction_on_wire(self, cursor_pos: QPointF):
        """If cursor_pos is near an existing wire, place a junction on it.

        Returns the junction's port, or None.
        """
        WIRE_SNAP_DIST = 15.0  # screen px
        # Don't terminate on a wire that starts from the same port
        hit = self.find_wire_at(cursor_pos,
                                self._pick_tolerance(WIRE_SNAP_DIST),
                                exclude_port=self._connecting_from_port)
        if hit is None or hit[0].is_cable:   # a wire never tees into a cable
            return None
        best_conn, best_proj = hit

        # Snap the junction position to the nearest grid point if possible.
        # Grid snap takes priority — if a grid point is close to the wire
        # projection, use that instead.
        from diagrammer.canvas.grid import snap_to_grid
        views = self.views()
        if views and getattr(views[0], '_snap_enabled', True):
            grid_pos = snap_to_grid(best_proj, views[0].grid_spacing)
            # Use grid position if it's close to the wire
            from diagrammer.utils.geometry import point_distance
            grid_wire_dist = point_distance(grid_pos, best_proj)
            if grid_wire_dist < views[0].grid_spacing * 0.6:
                best_proj = grid_pos

        # Place a connectivity anchor at the snap point on the existing wire.
        from diagrammer.items.junction_item import JunctionItem
        junction = JunctionItem()
        junction.setPos(best_proj)
        self.addItem(junction)
        self.adopt_pending_junction(junction)
        # The host wire will be split in two at this junction so the
        # T-connection is real topology, not a geometric coincidence.
        self._pending_wire_split = (best_conn, junction)

        return junction.port

    def _split_pending_host_wire(self) -> None:
        """Split the host wire recorded by _try_junction_on_wire in two.

        Must be called inside the caller's undo macro: the delete + two
        creates undo together with the branch.
        """
        split = self._pending_wire_split
        self._pending_wire_split = None
        if not split:
            return
        host, junction = split
        if host.scene() is not self:
            return
        self.split_connection_at_junction(host, junction)

    def split_connection_at_junction(self, host, junction) -> None:
        """Replace *host* with two connections meeting at junction's port.

        Editing or deleting either half can then never strand wires that
        terminate on the junction — the T (or X) point is real topology.
        Preserves style, z-order, layer, and group; distributes host
        waypoints to the halves by arclength along the old route, and
        remaps crossover overrides that referenced the host onto the
        halves. Pushes DeleteCommand + 2 CreateConnectionCommands — the
        caller must wrap in a macro.
        """
        from diagrammer.commands.connect_command import (
            CreateConnectionCommand,
            SetCrossoverStyleCommand,
        )
        from diagrammer.commands.delete_command import DeleteCommand
        from diagrammer.commands.group_command import set_group_ids
        from diagrammer.utils.geometry import closest_point_on_segment, point_distance

        jpos = junction.port.scene_center()
        pts = host.all_points()

        def arc_of(p: QPointF) -> float:
            """Arclength along the host route of p's closest point."""
            best_dist = float("inf")
            best_arc = 0.0
            acc = 0.0
            for i in range(len(pts) - 1):
                proj, dist = closest_point_on_segment(p, pts[i], pts[i + 1])
                if dist < best_dist:
                    best_dist = dist
                    best_arc = acc + point_distance(pts[i], proj)
                acc += point_distance(pts[i], pts[i + 1])
            return best_arc

        j_arc = arc_of(jpos)
        before: list[QPointF] = []
        after: list[QPointF] = []
        for w in host.vertices:
            (before if arc_of(w) <= j_arc else after).append(QPointF(w))
        # Junction grab-handle waypoints at the split point (same convention
        # as free-end junction endpoints elsewhere)
        if not before or point_distance(before[-1], jpos) > 1.0:
            before.append(QPointF(jpos))
        if not after or point_distance(after[0], jpos) > 1.0:
            after.insert(0, QPointF(jpos))

        # Crossover overrides that name the host must follow the halves,
        # otherwise splitting one crossing silently resets the styles of
        # the host's other crossings.
        host_id = host.instance_id
        host_z = host.zValue()
        moved_overrides: list[tuple[str, dict]] = []
        for key, entry in self._crossover_overrides.items():
            if host_id in key:
                other_ids = key - {host_id}
                if len(other_ids) == 1:
                    moved_overrides.append((next(iter(other_ids)), dict(entry)))

        self._undo_stack.push(DeleteCommand(self, [host]))
        group_stack = list(getattr(host, '_group_ids', []) or [])
        halves = []
        for src_port, tgt_port, wps in (
            (host.source_port, junction.port, before),
            (junction.port, host.target_port, after),
        ):
            cmd = CreateConnectionCommand(self, src_port, tgt_port)
            # Halves take the host's exact z so stacking (and therefore
            # hop ownership at other crossings) is unchanged by the split.
            cmd._z = host_z
            self._undo_stack.push(cmd)
            half = cmd.connection
            if half is None:
                continue
            half.routing_mode = host.routing_mode
            half.corner_radius = host.corner_radius
            half.line_width = host.line_width
            half.line_color = host.line_color
            half.style_deliberate = host.style_deliberate
            half.dash = host.dash
            half.wire_style = host.wire_style
            # Each half keeps the end it inherits: the host's source arm
            # and head go to the first, its target's to the second.
            first = src_port is host.source_port
            arms = host.curve_arms
            half.curve_arms = (arms[0], None) if first else (None, arms[1])
            h_src = host.heads in ("start", "both")
            h_tgt = host.heads in ("end", "both")
            keep = h_src if first else h_tgt
            half.heads = ("start" if first else "end") if keep else "none"
            half._layer_index = getattr(host, '_layer_index', 0)
            if group_stack:
                set_group_ids(half, list(group_stack))
            half.vertices = wps
            halves.append(half)

        # Direction arrows ride to whichever half now carries their spot,
        # keeping their scene position, direction and style. The halves
        # are re-added (not rebuilt) on redo, so they keep these too.
        host_arrows = host.arrows
        if host_arrows and halves:
            from diagrammer.utils.geometry import fraction_at_point, point_at_fraction
            # The first half was routed while the junction held one wire
            # fewer (and may carry a junction-approach stub); measure
            # against the routes as they stand with both halves attached.
            for half in halves:
                half.update_route()
            per_half: dict[int, list] = {id(h): [] for h in halves}
            for arrow in host_arrows:
                spot, _tangent = point_at_fraction(pts, arrow.t)
                fits = [(fraction_at_point(h.all_points(), spot), h) for h in halves]
                (t, _proj, _dist), half = min(fits, key=lambda f: f[0][2])
                arrow.t = t
                per_half[id(half)].append(arrow)
            for half in halves:
                if per_half[id(half)]:
                    half.arrows = per_half[id(half)]

        if moved_overrides and halves:
            from diagrammer.items.connection_item import ConnectionItem
            conn_by_id = {
                c.instance_id: c
                for c in self.items()
                if isinstance(c, ConnectionItem)
            }
            for other_id, entry in moved_overrides:
                other = conn_by_id.get(other_id)
                if other is None:
                    continue
                self._undo_stack.push(
                    SetCrossoverStyleCommand(self, host, other, entry, None))
                for half in halves:
                    new_entry = dict(entry)
                    if new_entry.get("owner") == host_id:
                        new_entry["owner"] = half.instance_id
                    self._undo_stack.push(
                        SetCrossoverStyleCommand(self, half, other, None, new_entry))

    def _cancel_connection(self) -> None:
        """Clean up connection-in-progress state without creating a connection."""
        # Remove junctions that were created for this trace and never got
        # a wire — leaving them would leak invisible items into the scene
        # (and into the saved file).
        for junction in self._pending_new_junctions:
            if junction.scene() is self and not self.connections_on_port(junction.port):
                self.removeItem(junction)
        self._cleanup_connection_state()

    def _cleanup_connection_state(self) -> None:
        """Shared cleanup for both finish and cancel."""
        # Remove rubber-band path and waypoint dots
        if self._rubberband_path:
            self.removeItem(self._rubberband_path)
            self._rubberband_path = None
        self._clear_rubberband_dots()

        # Un-highlight target
        if self._current_target_port is not None:
            self._current_target_port.set_target_highlight(False)
            self._current_target_port = None

        self._connecting_from_port = None
        self._pending_new_junctions = []
        self._pending_wire_split = None

        # Restore normal port visibility
        self._wiring_revealed = set()
        for comp in self._all_component_items():
            comp.restore_port_visibility()

    def _connection_exists(self, port_a, port_b) -> bool:
        """Check if a connection already exists between two ports (in either direction)."""
        from diagrammer.items.connection_item import ConnectionItem
        for item in self.items():
            if isinstance(item, ConnectionItem):
                if (item.source_port is port_a and item.target_port is port_b) or \
                   (item.source_port is port_b and item.target_port is port_a):
                    return True
        return False

    @property
    def is_connecting(self) -> bool:
        """True if a connection drag is in progress."""
        return self._connecting_from_port is not None

    # -- Update connections when components move --

    def _on_undo_redo(self, index: int) -> None:
        """Called after undo/redo to rebuild routes with final state."""
        if not self._suppress_undo_updates:
            self.update_connections()

    def update_connections(self) -> None:
        """Rebuild routes for all connections and refresh component lead rendering.

        Two passes: first every wire recomputes its expanded route, then
        every wire rebuilds its painted path. Hop (crossover) geometry
        reads the OTHER wire's expanded route, so paths must only be
        built once all routes are current.
        """
        from diagrammer.items.component_item import ComponentItem
        from diagrammer.items.connection_item import ConnectionItem
        conns = [i for i in self.items() if isinstance(i, ConnectionItem)]
        for item in conns:
            item.rebuild_expanded()
        for item in conns:
            item.rebuild_path()
        # Recompute lead shortening (outside paint path to avoid perf issues)
        for item in self.items():
            if isinstance(item, ComponentItem):
                item.refresh_lead_shortening()
        self.tuck_wires_under_parts(conns)

    def tuck_wires_under_parts(self, conns=None) -> int:
        """Stack each wire just beneath the parts it ends on.

        A wire that ends on a part with no lead (or on a lead's tip at the
        outline) used to paint over the part's outline whenever it was drawn
        after the part, which is nearly always; in any colour but the
        outline's it bit into the linework. Within a layer a wire is now
        never above a part it is attached to. Everything else keeps its
        order: the wire moves to the slot just under its lowest such part.
        A part on another layer is left to the layer order. Returns how many
        wires moved.
        """
        from diagrammer.items.component_item import ComponentItem
        from diagrammer.items.connection_item import ConnectionItem
        if conns is None:
            conns = [i for i in self.items() if isinstance(i, ConnectionItem)]
        moved = 0
        for conn in conns:
            layer = getattr(conn, "_layer_index", 0)
            parts = [p.component for p in (conn.source_port, conn.target_port)
                     if isinstance(getattr(p, "component", None), ComponentItem)
                     and getattr(p.component, "_layer_index", 0) == layer
                     and p.component.scene() is self]
            if not parts:
                continue
            floor = min(p.zValue() for p in parts)
            if conn.zValue() < floor:
                continue
            type_base = _type_base_z(conn)
            bottom = self._layer_band_base(layer) + type_base
            below = bottom
            for other in self.items():
                if other is conn or getattr(other, "_layer_index", 0) != layer:
                    continue
                if _type_base_z(other) != type_base:
                    continue
                z = other.zValue()
                if below < z < floor:
                    below = z
            conn.setZValue((below + floor) / 2.0)
            moved += 1
        return moved

    def refresh_polarity(self) -> None:
        """Rebuild what has colour baked in after a polarity change.

        Painter-drawn items (wires, junctions, shapes, text) read polarity at
        paint time and only need a repaint. SVG renderers and rendered math
        hold colour in their bytes, so they are rebuilt.
        """
        from diagrammer.items.annotation_item import AnnotationItem
        from diagrammer.items.component_item import ComponentItem
        from diagrammer.items.svg_image_item import SvgImageItem
        for item in self.items():
            if isinstance(item, ComponentItem):
                item._invalidate_renderers()
            elif isinstance(item, SvgImageItem):
                item.rebuild_renderer()
            elif isinstance(item, AnnotationItem):
                item._try_render_math()
        # _invalidate_renderers drops the lead-shortened renderers; this
        # rebuilds them along with the routes.
        self.update_connections()
        self.update()

    # -- Rotation pivot port --

    @property
    def rotation_pivot_port(self):
        """The port selected as the rotation pivot (via Shift+click), or None."""
        return self._rotation_pivot_port

    def set_rotation_pivot(self, port) -> None:
        """Set a port as the rotation pivot. Highlights it visually."""
        from diagrammer.items.port_item import PortItem
        # Clear previous pivot
        if self._rotation_pivot_port is not None:
            self._rotation_pivot_port.set_target_highlight(False)
        if isinstance(port, PortItem):
            self._rotation_pivot_port = port
            port.set_target_highlight(True)
        else:
            self._rotation_pivot_port = None

    def clear_rotation_pivot(self) -> None:
        if self._rotation_pivot_port is not None:
            self._rotation_pivot_port.set_target_highlight(False)
            self._rotation_pivot_port = None

    # -- Hovered port (the orange dot) --

    @property
    def hovered_port(self):
        """The port the pointer is over (drawn orange), or None.

        Rotation turns about this port when its part is being rotated.
        A port that has since left the scene or been hidden (its part
        lost hover and selection) no longer counts.
        """
        port = self._hovered_port
        if port is None:
            return None
        try:
            if port.scene() is not self or not port.isVisible():
                return None
        except RuntimeError:  # the C++ object is gone
            self._hovered_port = None
            return None
        return port

    def note_port_hover(self, port, entered: bool) -> None:
        """Record that the pointer entered or left *port*."""
        if entered:
            self._hovered_port = port
        elif self._hovered_port is port:
            self._hovered_port = None

    # -- Alignment port selection (Ctrl+click) --

    @property
    def alignment_ports(self) -> list:
        """Ports currently selected for alignment."""
        return self._alignment_ports

    def toggle_alignment_port(self, port) -> None:
        """Toggle a port's alignment-selection state (Ctrl+click)."""
        from diagrammer.items.port_item import PortItem
        if not isinstance(port, PortItem):
            return
        if port in self._alignment_ports:
            port.set_alignment_selected(False)
            self._alignment_ports.remove(port)
        else:
            port.set_alignment_selected(True)
            self._alignment_ports.append(port)

    def clear_alignment_ports(self) -> None:
        """Deselect all alignment-selected ports."""
        for port in self._alignment_ports:
            port.set_alignment_selected(False)
        self._alignment_ports.clear()

    def convert_crossing_to_junction(self, conn_a, conn_b, point: QPointF) -> None:
        """Turn a geometric wire crossing into a real electrical junction.

        Splits BOTH wires at *point* so four legs meet at one JunctionItem
        port (which then paints the schematic dot). One undo restores the
        two original wires. Any crossover-style override for the pair is
        removed inside the same macro — it is meaningless after the split.
        """
        from diagrammer.commands.connect_command import (
            AddJunctionCommand,
            SetCrossoverStyleCommand,
        )
        from diagrammer.items.junction_item import JunctionItem
        from diagrammer.utils.geometry import point_distance

        if conn_a.scene() is not self or conn_b.scene() is not self:
            return
        # Degenerate guard: refuse to split at a wire endpoint
        for conn in (conn_a, conn_b):
            for port in (conn.source_port, conn.target_port):
                if port is not None and point_distance(point, port.scene_center()) < 1.0:
                    return

        self._undo_stack.beginMacro("Convert crossing to junction")
        try:
            junction = JunctionItem()
            # Exact intersection — no grid snap, so the wires' geometry
            # is unchanged by the conversion.
            junction.setPos(point)
            self.assign_active_layer(junction)
            self._undo_stack.push(AddJunctionCommand(self, junction))
            old = self.get_crossover_override(conn_a.instance_id, conn_b.instance_id)
            if old is not None:
                self._undo_stack.push(
                    SetCrossoverStyleCommand(self, conn_a, conn_b, old, None))
            self.split_connection_at_junction(conn_a, junction)
            self.split_connection_at_junction(conn_b, junction)
        finally:
            self._undo_stack.endMacro()

    def _tee_directions(self, port) -> list[tuple[float, float]] | None:
        """Unit directions in which the element at *port* leaves it.

        A component port gives its lead direction; a junction port gives
        each attached visible wire's direction away from it. ``[]`` means
        unknown (a port with no lead direction); None means nothing
        visible is attached.
        """
        from diagrammer.items.connection_item import ConnectionItem
        from diagrammer.items.junction_item import JunctionItem

        if not isinstance(port.component, JunctionItem):
            adx, ady = ConnectionItem._get_scene_approach(port)
            return [(adx, ady)] if abs(adx) + abs(ady) > 0 else []
        dirs = []
        for conn in self.connections_on_port(port):
            if not conn.isVisible():
                continue
            pts = conn.routed_points()
            if conn.target_port is port and conn.source_port is not port:
                pts = pts[::-1]
            # Traced wires keep a waypoint on their junction end, so step
            # past points coincident with the port to find the direction.
            a = pts[0] if pts else None
            b = next((q for q in pts[1:]
                      if abs(q.x() - a.x()) + abs(q.y() - a.y()) > 1e-6), None)
            if b is None:
                continue
            length = ((b.x() - a.x()) ** 2 + (b.y() - a.y()) ** 2) ** 0.5
            dirs.append(((b.x() - a.x()) / length, (b.y() - a.y()) / length))
        return dirs or None

    def find_tee_at(self, scene_pos: QPointF, tolerance: float):
        """Find an unconnected tee near *scene_pos*.

        A tee is a port — a wire end or a component lead — lying on the
        interior of another wire's route without being connected to it,
        and not running parallel to it (that is an overlap, not a tee).
        Ports up to 1 scene unit off the route count, which absorbs the
        small port offsets in hand-made SVGs. Items on hidden layers are
        ignored.

        Returns ``(host_conn, port, point)`` for the tee nearest
        *scene_pos* within *tolerance*, where *point* is the port's
        projection onto the host route, or None.
        """
        from diagrammer.items.component_item import ComponentItem
        from diagrammer.items.connection_item import ConnectionItem
        from diagrammer.items.junction_item import JunctionItem
        from diagrammer.utils.geometry import closest_point_on_segment, point_distance

        ON_WIRE = 1.0
        wires, ports = [], []
        for item in self.items():
            if isinstance(item, ConnectionItem):
                if not item.closed and item.isVisible() and not item.is_cable:
                    wires.append(item)
            elif getattr(item, "is_cable_end", False):
                continue
            elif isinstance(item, (ComponentItem, JunctionItem)):
                # Free-end junctions are always hidden; their wires'
                # visibility is checked in _tee_directions instead.
                if isinstance(item, ComponentItem) and not item.isVisible():
                    continue
                for port in item.ports:
                    pos = port.scene_center()
                    if point_distance(pos, scene_pos) <= tolerance + ON_WIRE:
                        ports.append((port, pos))

        best, best_dist = None, tolerance
        for port, pos in ports:
            dirs = self._tee_directions(port)
            if dirs is None:
                continue
            for wire in wires:
                if port is wire.source_port or port is wire.target_port:
                    continue
                pts = wire.routed_points()
                for i in range(len(pts) - 1):
                    a, b = pts[i], pts[i + 1]
                    seg_len = point_distance(a, b)
                    if seg_len < 1e-6:
                        continue
                    proj, dist = closest_point_on_segment(pos, a, b)
                    if dist > ON_WIRE:
                        continue
                    # Touching the host's own end is a join, not a tee.
                    if (point_distance(proj, pts[0]) < 1.0
                            or point_distance(proj, pts[-1]) < 1.0):
                        continue
                    ux, uy = (b.x() - a.x()) / seg_len, (b.y() - a.y()) / seg_len
                    if dirs and all(abs(dx * ux + dy * uy) > 0.999 for dx, dy in dirs):
                        continue  # runs along the wire (a 45° branch is fine)
                    d = point_distance(proj, scene_pos)
                    if d <= best_dist:
                        best_dist = d
                        best = (wire, port, proj)
        return best

    def convert_tee_to_junction(self, host, port, point: QPointF) -> None:
        """Turn an unconnected tee (see ``find_tee_at``) into a real junction.

        Splits *host* at a JunctionItem on *point*, so the wires meeting
        there are real topology and the junction paints its dot. A wire
        end's own junction is split into directly (nudged onto *point* if
        it sits slightly off the route). A component port gets a new
        junction plus a zero-length connector wire from the port; the
        connector draws nothing until the part is moved, when it becomes
        an ordinary wire that keeps the part connected. One undo restores
        everything.
        """
        from diagrammer.commands.add_command import MoveComponentCommand
        from diagrammer.commands.connect_command import (
            AddJunctionCommand,
            CreateConnectionCommand,
        )
        from diagrammer.items.junction_item import JunctionItem
        from diagrammer.utils.geometry import point_distance

        if host.scene() is not self or port.scene() is not self:
            return
        self._undo_stack.beginMacro("Convert tee to junction")
        try:
            if isinstance(port.component, JunctionItem):
                junction = port.component
                if junction.end_marker != "none":
                    # An explicit marker would paint over the junction dot,
                    # and with three wires it can no longer be changed.
                    from diagrammer.commands.style_command import ChangeStyleCommand
                    self._undo_stack.push(ChangeStyleCommand(
                        junction, 'end_marker', junction.end_marker, "none"))
                if point_distance(junction.pos(), point) > 1e-6:
                    self._undo_stack.push(MoveComponentCommand(
                        junction, QPointF(junction.pos()), QPointF(point)))
                self.split_connection_at_junction(host, junction)
            else:
                junction = JunctionItem()
                junction.setPos(point)
                self.assign_active_layer(junction)
                self._undo_stack.push(AddJunctionCommand(self, junction))
                self.split_connection_at_junction(host, junction)
                cmd = CreateConnectionCommand(self, port, junction.port)
                self._undo_stack.push(cmd)
                connector = cmd.connection
                if connector is not None:
                    connector.routing_mode = host.routing_mode
                    connector.corner_radius = host.corner_radius
                    connector.line_width = host.line_width
                    connector.line_color = host.line_color
                    connector.style_deliberate = host.style_deliberate
                    connector.dash = host.dash
                    connector.wire_style = host.wire_style
                    connector._layer_index = getattr(host, '_layer_index', 0)
        finally:
            self._undo_stack.endMacro()

    # -- Deletion with dependents --

    def merge_coincident_junctions(self, tol: float = 0.5) -> int:
        """Collapse junctions sitting on the same point into one.

        Returns the number of junctions removed. Every wire on a dropped
        junction is re-pointed at the kept one; a wire that then joins a
        port to itself (two former copies' wires between them), or that
        duplicates another wire between the same two ports, is removed.

        Stacks like these were left behind by an earlier paste-undo bug
        and by undone duplicates; they are invisible, confuse hit-testing
        and multiply wires on the next drag. Run on load.
        """
        from diagrammer.items.connection_item import ConnectionItem
        from diagrammer.items.junction_item import JunctionItem

        groups: dict[tuple[float, float], list] = {}
        for it in self.items():
            if isinstance(it, JunctionItem) and not getattr(it, "is_cable_end", False):
                key = (round(it.pos().x() / tol) * tol, round(it.pos().y() / tol) * tol)
                groups.setdefault(key, []).append(it)

        removed = 0
        for group in groups.values():
            if len(group) < 2:
                continue
            # Prefer a junction that carries an explicit end marker.
            group.sort(key=lambda j: (getattr(j, "end_marker", "none") == "none", j.zValue()))
            keep = group[0]
            for dup in group[1:]:
                for conn in list(self.connections_on_port(dup.port)):
                    self.unregister_connection(conn)
                    conn.rebind_port(dup.port, keep.port)
                    self.register_connection(conn)
                self.removeItem(dup)
                removed += 1

        if removed:
            seen: set[frozenset] = set()
            for conn in [i for i in self.items() if isinstance(i, ConnectionItem)]:
                a, b = conn.source_port, conn.target_port
                if a is b and not conn.closed:
                    self.unregister_connection(conn)
                    self.removeItem(conn)
                    continue
                key = frozenset((id(a), id(b)))
                if key in seen:
                    self.unregister_connection(conn)
                    self.removeItem(conn)
                    continue
                seen.add(key)
        return removed

    def delete_items_with_dependents(self, items: list) -> None:
        """Delete *items* plus everything that cannot survive without them.

        Expands the deletion set with:

        * connections attached to any port of a deleted component/junction
          (otherwise they linger as dangling ghosts frozen at the old
          position, and silently vanish on the next save/load);
        * junctions stranded by those deletions — a junction whose every
          remaining wire is also being deleted has no reason to exist.

        Everything goes into a single DeleteCommand so one undo restores
        the full set.
        """
        from diagrammer.commands.delete_command import DeleteCommand
        from diagrammer.items.connection_item import ConnectionItem
        from diagrammer.items.junction_item import JunctionItem

        if not items:
            return
        doomed_ids = set(id(i) for i in items)
        doomed = list(items)

        # A cable goes with both of its ends, and an end with its cable
        # (and so with the other end): neither is any use alone.
        from diagrammer.items.cable_item import is_cable, is_cable_end
        changed = True
        while changed:
            changed = False
            for it in list(doomed):
                linked = []
                if is_cable(it):
                    linked = [it.source_port.component, it.target_port.component]
                elif is_cable_end(it) and it.cable is not None:
                    linked = [it.cable]
                for other in linked:
                    if other is not None and id(other) not in doomed_ids:
                        doomed.append(other)
                        doomed_ids.add(id(other))
                        changed = True

        # Wires attached to a deleted component/junction. Scan the scene
        # rather than the port index so this also works for connections
        # that were never registered (older files, direct addItem).
        for si in self.items():
            if not isinstance(si, ConnectionItem) or id(si) in doomed_ids:
                continue
            src_comp = si.source_port.component if si.source_port else None
            tgt_comp = si.target_port.component if si.target_port else None
            if id(src_comp) in doomed_ids or id(tgt_comp) in doomed_ids:
                doomed.append(si)
                doomed_ids.add(id(si))

        # Junctions stranded once those wires are gone.
        conns_by_junction: dict[int, list] = {}
        junctions: dict[int, JunctionItem] = {}
        for si in self.items():
            if not isinstance(si, ConnectionItem):
                continue
            for port in (si.source_port, si.target_port):
                comp = port.component if port else None
                if isinstance(comp, JunctionItem):
                    junctions[id(comp)] = comp
                    conns_by_junction.setdefault(id(comp), []).append(si)
        for jid, conns in conns_by_junction.items():
            if jid in doomed_ids:
                continue
            if all(id(c) in doomed_ids for c in conns):
                doomed.append(junctions[jid])
                doomed_ids.add(jid)

        cmd = DeleteCommand(self, doomed)
        self._undo_stack.push(cmd)

    # -- Auto-join overlapping ports --

    def get_group_members(self, group_id: str) -> list:
        """Return all scene items whose top-level group matches group_id."""
        if not group_id:
            return []
        from diagrammer.commands.group_command import get_top_group
        return [item for item in self.items()
                if get_top_group(item) == group_id]

    def auto_join_overlapping_ports(self, moved_item, *, exclude_ids=frozenset(),
                                    moved_by: QPointF | None = None) -> None:
        """After a component is moved, wire up ports it was dropped onto.

        Only a port the move *newly* brought into contact counts: pairs
        that already overlapped before the move (``moved_by`` is the
        move's delta) and pairs with another item in the same drag
        (``exclude_ids``) are left alone. Without that, a stack of
        coincident copies — which a paste or an undone duplicate can
        leave behind — got wired together pairwise on every drag, and
        the count of wires went as the square of the stack.
        """
        from diagrammer.items.component_item import ComponentItem
        if not isinstance(moved_item, ComponentItem):
            return

        # Use half the grid spacing as overlap tolerance so ports snapping
        # to adjacent grid lines still join
        views = self.views()
        grid_spacing = views[0].grid_spacing if views else 20.0
        PORT_OVERLAP_DISTANCE = max(5.0, grid_spacing * 0.6)
        delta = moved_by if moved_by is not None else QPointF(0, 0)

        for my_port in moved_item.ports:
            my_center = my_port.scene_center()
            was_at = QPointF(my_center.x() - delta.x(), my_center.y() - delta.y())
            for other_comp in self._all_component_items():
                if other_comp is moved_item or id(other_comp) in exclude_ids:
                    continue
                for other_port in other_comp.ports:
                    other_center = other_port.scene_center()
                    dx = my_center.x() - other_center.x()
                    dy = my_center.y() - other_center.y()
                    dist = (dx * dx + dy * dy) ** 0.5
                    pdx = was_at.x() - other_center.x()
                    pdy = was_at.y() - other_center.y()
                    already = (pdx * pdx + pdy * pdy) ** 0.5 < PORT_OVERLAP_DISTANCE
                    if dist < PORT_OVERLAP_DISTANCE and not already:
                        if not self._connection_exists(my_port, other_port):
                            from diagrammer.commands.connect_command import CreateConnectionCommand
                            cmd = CreateConnectionCommand(self, my_port, other_port)
                            self._undo_stack.push(cmd)

        # A dangling wire's free end the part was dropped onto: the wire
        # end moves onto the port and the free-end junction goes. Ends in
        # the same drag (``exclude_ids``) and ends that already touched
        # the port before the move are left alone, as for part ports.
        from diagrammer.commands.connect_command import AttachFreeEndCommand
        from diagrammer.items.junction_item import JunctionItem
        taken: set[int] = set()
        for my_port in moved_item.ports:
            my_center = my_port.scene_center()
            was_at = QPointF(my_center.x() - delta.x(), my_center.y() - delta.y())
            best, best_dist = None, PORT_OVERLAP_DISTANCE
            for jct in [i for i in self.items() if isinstance(i, JunctionItem)]:
                if id(jct) in exclude_ids or id(jct) in taken:
                    continue
                if not self.is_free_end(jct.port):
                    continue
                conn = self.connections_on_port(jct.port)[0]
                if conn.closed or not conn.isVisible() or conn.is_cable:
                    continue
                # A stub from this very port would become a loop.
                if my_port in (conn.source_port, conn.target_port):
                    continue
                c = jct.port.scene_center()
                dist = ((my_center.x() - c.x()) ** 2 + (my_center.y() - c.y()) ** 2) ** 0.5
                pdist = ((was_at.x() - c.x()) ** 2 + (was_at.y() - c.y()) ** 2) ** 0.5
                if dist < best_dist and pdist >= PORT_OVERLAP_DISTANCE:
                    best, best_dist = (conn, jct), dist
            if best is not None:
                conn, jct = best
                taken.add(id(jct))
                self._undo_stack.push(AttachFreeEndCommand(self, conn, jct, my_port))
