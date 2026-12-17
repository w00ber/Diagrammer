"""ConnectionItem -- a routed connection line between two ports.

Implements KiCad/Altium-style interactive routing:
  - User-placed **waypoints** define the coarse shape of a connection.
  - Between consecutive waypoints (and from/to the source/target ports)
    an automatic orthogonal router fills in H/V segments.
  - The user can **drag individual segments** of the expanded route;
    dragging a horizontal segment moves it vertically (and stretches
    its neighbours), and vice-versa for vertical segments.
  - Double-click on a segment to insert a new waypoint.
"""

from __future__ import annotations

import dataclasses
import uuid
from dataclasses import dataclass
from typing import TYPE_CHECKING

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPainterPathStroker, QPen, QPolygonF
from PySide6.QtWidgets import (
    QGraphicsItem,
    QGraphicsPathItem,
    QStyleOptionGraphicsItem,
    QWidget,
)

from diagrammer.utils.polarity import display_color
from diagrammer.utils.geometry import (
    build_rounded_path,
    closest_point_on_segment,
    curve_path,
    curve_pieces,
    curve_tangents,
    sample_curve,
    fraction_at_point,
    is_redundant_bend,
    ortho_route,
    ortho_route_45,
    point_at_fraction,
    point_distance,
    segment_orientation,
)

# Routing mode constants
ROUTE_ORTHO = "ortho"        # H/V segments only
ROUTE_ORTHO_45 = "ortho_45"  # H/V + 45-degree diagonals
ROUTE_DIRECT = "direct"      # Straight lines between waypoints (for rotated groups)
ROUTE_CURVE = "curve"        # Smooth cubic Beziers, tangent to the leads at the ports
#: Every routing mode a wire may have, in the order menus offer them.
ROUTINGS = (ROUTE_ORTHO, ROUTE_ORTHO_45, ROUTE_DIRECT, ROUTE_CURVE)

#: Arrowheads at a wire's ends: none, at the target, at the source, both.
HEADS_NONE = "none"
HEADS_END = "end"
HEADS_START = "start"
HEADS_BOTH = "both"
WIRE_HEADS = (HEADS_NONE, HEADS_END, HEADS_START, HEADS_BOTH)


def dash_pen_pattern(dash) -> list[float]:
    """A QPen dash pattern (pen widths, round caps) drawing the *visible*
    dash/gap lengths *dash* (wire widths). Empty for a solid line. An odd
    count repeats, as in SVG's stroke-dasharray."""
    vals = [float(v) for v in (dash or ())]
    if not vals or not any(v > 0 for v in vals):
        return []
    if len(vals) % 2:
        vals = vals * 2
    # Qt needs every entry > 0; a 1e-3 dash with round caps is a dot.
    return [max(v - 1.0, 1e-3) if i % 2 == 0 else v + 1.0
            for i, v in enumerate(vals)]

if TYPE_CHECKING:
    from diagrammer.items.port_item import PortItem


@dataclass
class WireArrow:
    """A signal-flow direction arrow riding on a connection.

    Positioned by normalized arclength fraction ``t`` along the wire's
    expanded route, so it follows reroutes and component moves. Style
    fields left as ``None`` resolve against the app-wide defaults at
    paint time (junction end-marker pattern), so changing the global
    default restyles all default-styled arrows live.
    """

    t: float                          # arclength fraction, 0 = source, 1 = target
    forward: bool = True              # True = points source -> target
    style: str | None = None          # "filled" | "open"
    size: float | None = None         # arrow length, scene units
    line_width: float | None = None   # outline width for "open" style

    def copy(self) -> "WireArrow":
        return dataclasses.replace(self)


ARROW_STYLE_FILLED = "filled"
ARROW_STYLE_OPEN = "open"
WIRE_ARROW_STYLES = (ARROW_STYLE_FILLED, ARROW_STYLE_OPEN)


# ---------------------------------------------------------------------------
# Visual defaults
# ---------------------------------------------------------------------------

DEFAULT_LINE_COLOR = QColor(50, 50, 50)
DEFAULT_LINE_WIDTH = 3.0  # match SVG component wiring stroke width
DEFAULT_CORNER_RADIUS = 8.0
SELECTION_COLOR = QColor(0, 120, 215)
# Selection is shown as a soft halo drawn BENEATH the wire (so the wire
# keeps its own color and stays fully visible) rather than by recoloring
# the wire itself. Light alpha so it reads as a glow, not a slab.
SELECTION_HALO_COLOR = QColor(0, 120, 215, 90)
# Extra width of the halo beyond the wire, in scene units — enough to
# show a ring of colour on each side even for thin wires.
SELECTION_HALO_EXTRA = 8.0
VERTEX_HANDLE_SIZE = 8.0
VERTEX_HANDLE_COLOR = QColor(0, 120, 215)
SEGMENT_HOVER_COLOR = QColor(0, 120, 215, 80)
HIT_TOLERANCE = 8.0

# Tolerance (px) for deciding whether a segment is H or V.
_ORIENT_TOL = 2.0

# Tolerance (px) for pruning waypoints that no longer bend the route.
# Half a pixel: tight enough that a deliberate jog survives, loose
# enough to absorb the float drift of repeated port-relative rebinding.
_SIMPLIFY_TOL = 0.5


def _dedup_points(points: list[QPointF]) -> list[QPointF]:
    """Drop consecutive coincident points from an expanded route.

    A junction endpoint is stored both as the port position and as the
    grab-handle waypoint, so the raw expansion carries zero-length
    segments at the ends. Those shift every segment index that hit
    testing and segment dragging work with, so they are stripped before
    the route is published.
    """
    if len(points) < 2:
        return points
    out = [points[0]]
    for pt in points[1:]:
        if point_distance(out[-1], pt) > 1e-6:
            out.append(pt)
    return out if len(out) >= 2 else [points[0], points[-1]]


def _shared_port(port) -> bool:
    """True if two or more wires end on *port* (a tee at that point)."""
    if port is None:
        return False
    scene = port.scene()
    if scene is None or not hasattr(scene, 'connections_on_port'):
        return False
    return len(scene.connections_on_port(port)) > 1


def _near(a: QPointF, b: QPointF) -> bool:
    return abs(a.x() - b.x()) <= 0.5 and abs(a.y() - b.y()) <= 0.5


def _direction_away(points: list[QPointF]) -> tuple[float, float] | None:
    """Unit direction from ``points[0]`` toward the first later point that
    is not on top of it, or None if every point coincides with it."""
    if not points:
        return None
    x0, y0 = points[0].x(), points[0].y()
    for p in points[1:]:
        dx, dy = p.x() - x0, p.y() - y0
        length = (dx * dx + dy * dy) ** 0.5
        if length > 0.5:
            return dx / length, dy / length
    return None


def _corners_only(points: list[QPointF]) -> list[QPointF]:
    """*points* with every interior point that adds no bend removed."""
    pts = _dedup_points(list(points))
    changed = True
    while changed and len(pts) > 2:
        changed = False
        for i in range(1, len(pts) - 1):
            if is_redundant_bend(pts[i - 1], pts[i], pts[i + 1], _SIMPLIFY_TOL):
                del pts[i]
                changed = True
                break
    return pts


class ConnectionItem(QGraphicsPathItem):
    """A connection line between two ports with orthogonal routing.

    **Data model**

    ``_waypoints``
        User-placed intermediate points (does *not* include the port
        endpoints).  This is the persistent representation saved/restored
        by the undo system and clipboard.

    The *expanded* route (``all_points()``) inserts auto-routed orthogonal
    segments between each pair of consecutive key-points (source port,
    waypoints, target port).

    **Interaction**

    - Drag a waypoint handle to move it freely.
    - Drag a segment of the expanded route to shift it perpendicular to its
      orientation (KiCad-style); adjacent segments stretch to stay connected.
    - Double-click a segment to insert a new waypoint.
    """

    # Session-sticky direction for newly placed arrows (not persisted to
    # disk; resets to source->target each launch). Updated whenever the
    # user switches an arrow's direction, so the next arrow placed on any
    # wire inherits that orientation. Shared across all instances — always
    # read/write it through the class name (``ConnectionItem._new_arrow_
    # forward``), never ``self._new_arrow_forward = ...`` which would
    # silently create a per-instance shadow.
    _new_arrow_forward: bool = True

    def __init__(
        self,
        source_port: PortItem,
        target_port: PortItem,
        instance_id: str | None = None,
        parent: QGraphicsItem | None = None,
    ) -> None:
        super().__init__(parent)
        self._id = instance_id or uuid.uuid4().hex[:12]
        self._group_id: str | None = None
        self._group_ids: list[str] = []
        self._source_port = source_port
        self._target_port = target_port

        # Style ----------------------------------------------------------
        self._line_color = QColor(DEFAULT_LINE_COLOR)
        self._line_width = DEFAULT_LINE_WIDTH
        # The user chose this wire's width/colour on purpose (kept a hand-set
        # width, or settled a lead disagreement): the wiring checks neither
        # flag nor change it. Saved in the .dgm only when True. Issue #47.
        self.style_deliberate = False
        # The user kept a port-kind mismatch on this wire's net on purpose
        # (modes phase 3: a KF25 piped to a CF flange, adapter implied).
        # Saved in the .dgm only when True.
        self.kinds_ok = False
        self._corner_radius = DEFAULT_CORNER_RADIUS
        # Line pattern: visible dash/gap lengths in wire widths, () = solid.
        # Dashes are drawn round-capped, shortened by one width (modes
        # phase 2, docs/modes.md).
        self._dash: tuple[float, ...] = ()
        # The wire-style preset this wire was given, "<mode>/<style>", or
        # None (hand-styled, or saved before styles). The concrete values
        # above stay the truth; the key lets a document edit of the style
        # find the wires that carry it. modes/wire_styles.py.
        self.wire_style: str | None = None
        self._routing_mode: str = ROUTE_ORTHO  # default; scene can override
        # Curved routing: the arm (reach) at the source and target end,
        # scene units along the port's direction; None = automatic
        # (geometry.curve_reach). Kept when the routing changes, so
        # switching back to curve restores the user's shape.
        self._curve_arms: tuple[float | None, float | None] = (None, None)
        # Arrowheads at the ends (HEADS_*). The painted wire stops at each
        # head's base, so no line shows under the tip.
        self._heads: str = HEADS_NONE
        # Cable body (items/cable_wire.py): a CableLook, or None for a
        # plain wire; a coax's end styles at (source, target); and the
        # drawn geometry, rebuilt with the path.
        self._cable = None
        self._cable_ends: tuple[str, str] = ("back", "face")
        self._cable_body = None
        self._dragging_arm: int | None = None        # 0 = source, 1 = target
        self._drag_start_arms: tuple | None = None
        self._closed: bool = False  # True for closed polygon (source == target)

        # Waypoints: the user's bends, in scene coordinates. The source
        # of truth for the wire's shape (docs/wiring-interaction-
        # redesign.md, I2). Nothing re-binds them to a port: moving an
        # endpoint rubber-bands the last leg, and a group transform maps
        # internal wires' waypoints explicitly with the same rigid map
        # the items follow.
        self._waypoints: list[QPointF] = []

        # Cached expanded route (rebuilt by update_route) -----------------
        self._expanded: list[QPointF] = []

        # Direction arrows (signal-flow indicators) ------------------------
        self._arrows: list[WireArrow] = []

        # Multi-waypoint selection (Shift+click to toggle) ----------------
        self._selected_waypoints: set[int] = set()
        # Direct Select (canvas/segment_select.py): selected segments as
        # (start, end) spans, and the segment under the cursor.
        self._selected_segment_spans: list[tuple[QPointF, QPointF]] = []
        self._direct_hover_span: tuple[QPointF, QPointF] | None = None

        # Hover state ------------------------------------------------------
        self._hovered: bool = False
        self._hover_segment: int | None = None  # index into _expanded

        # Dragging state --------------------------------------------------
        # The wire's own reshape gesture — waypoint or segment drag — is
        # one ``DragSession`` like every other drag on the canvas, so the
        # only state here is which session is running, where the mouse
        # started, and which point the grid snap anchors on. See
        # ``docs/wiring-interaction-redesign.md``, invariant I5.
        self._drag = None                            # DragSession | None
        self._drag_anchor: QPointF | None = None     # grabbed point, for the snap
        self._drag_label: str = "Move waypoints"
        self._dragging_arrow: int | None = None      # index into _arrows
        self._drag_start_pos: QPointF | None = None
        self._drag_start_arrows: list[WireArrow] | None = None   # for undo

        # Flags -----------------------------------------------------------
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsSelectable, True)
        self.setAcceptHoverEvents(True)
        # Seed Z only: the scene re-stacks everything into its layer band.
        # A wire is created after the parts it joins, so creation order
        # already keeps it on top of them and the approach segments fill
        # the lead gaps cleanly.
        self.setZValue(6)

        # Initial route
        self.update_route()

    # =====================================================================
    # Public API
    # =====================================================================

    @property
    def instance_id(self) -> str:
        return self._id

    def rebind_port(self, old: "PortItem", new: "PortItem") -> None:
        """Swap one endpoint port for another (same scene position).

        Used when coincident junctions are merged: every wire on the
        dropped junction moves to the kept one. The scene re-registers
        the wire; the route is unchanged since the ports coincide.
        """
        if self._source_port is old:
            self._source_port = new
        if self._target_port is old:
            self._target_port = new

    @property
    def source_port(self) -> PortItem:
        return self._source_port

    @property
    def target_port(self) -> PortItem:
        return self._target_port

    # -- Style properties -------------------------------------------------

    @property
    def line_color(self) -> QColor:
        return self._line_color

    @line_color.setter
    def line_color(self, color: QColor) -> None:
        self._line_color = color
        self.update()
        self._refresh_end_leads()

    def _refresh_end_leads(self) -> None:
        """Re-colour the leads at this wire's ends: a part's lead draws in
        the colour of the wire on it (ComponentItem._compute_lead_colors)."""
        if self.scene() is None:
            return
        for port in (self.source_port, self.target_port):
            comp = getattr(port, "component", None)
            refresh = getattr(comp, "refresh_lead_shortening", None)
            if refresh is not None and comp.scene() is not None:
                refresh()

    @property
    def line_width(self) -> float:
        return self._line_width

    @line_width.setter
    def line_width(self, width: float) -> None:
        self._line_width = width
        if self._cable is not None:
            self.rebuild_path()   # the conductor's width sizes the pin
        self.update()

    # -- Cable body (items/cable_wire.py) ---------------------------------

    @property
    def is_cable(self) -> bool:
        """True when this wire draws a cable: the scene never joins,
        extends, tees or hops a cable as it does a wire."""
        return self._cable is not None

    @property
    def cable(self):
        """The cable this wire draws (a ``CableLook``), or None."""
        return self._cable

    @cable.setter
    def cable(self, look) -> None:
        if look == self._cable:
            return
        self.prepareGeometryChange()
        self._cable = look
        if look is None:
            self._cable_body = None
        elif self._cable_body is None:
            from diagrammer.items.cable_wire import CableBody
            self._cable_body = CableBody()
        if self.scene() is not None or self._expanded:
            self.update_route()
        self.update()

    @property
    def cable_ends(self) -> tuple[str, str]:
        """A coax's end styles at (source, target): face, back or cut."""
        return self._cable_ends

    @cable_ends.setter
    def cable_ends(self, value) -> None:
        from diagrammer.items.cable_render import COAX_END_STYLES
        a, b = tuple(value)
        if a not in COAX_END_STYLES or b not in COAX_END_STYLES:
            raise ValueError(f"bad coax ends {value!r}")
        self._cable_ends = (a, b)
        if self._cable is not None:
            self.prepareGeometryChange()
            self.rebuild_path()
            self.update()

    @property
    def corner_radius(self) -> float:
        return self._corner_radius

    @corner_radius.setter
    def corner_radius(self, radius: float) -> None:
        self._corner_radius = radius
        self.update_route()

    @property
    def dash(self) -> tuple[float, ...]:
        """Visible dash/gap lengths in multiples of the width; () is solid."""
        return self._dash

    @dash.setter
    def dash(self, pattern) -> None:
        self._dash = tuple(float(v) for v in (pattern or ()))
        self.update()

    def copy_style_from(self, other: "ConnectionItem") -> None:
        """Take *other*'s look: width, colour, radius, routing, pattern and
        style key (splitting or re-creating a wire keeps how it looked)."""
        self._routing_mode = other.routing_mode
        self._corner_radius = other.corner_radius
        self._line_width = other.line_width
        self._line_color = QColor(other.line_color)
        self.style_deliberate = other.style_deliberate
        self.kinds_ok = getattr(other, "kinds_ok", False)
        self._dash = other.dash
        self.wire_style = other.wire_style
        self._cable_ends = other.cable_ends
        self.cable = other.cable
        self.update_route()
        self._refresh_end_leads()

    def wire_pen(self, color: QColor | None = None) -> QPen:
        """The pen the wire itself is stroked with.

        Solid: round caps and joins, as always. Dashed: Qt measures a dash
        pattern in pen widths and a round cap adds half a width at each
        end, so each dash is drawn one width shorter and each gap one width
        longer, which keeps the visible lengths the ones the style names
        (a 0 dash is a round dot).
        """
        pen = QPen(display_color(self._line_color) if color is None else color,
                   self._line_width)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        pattern = dash_pen_pattern(self._dash)
        if pattern:
            pen.setDashPattern(pattern)
        return pen

    @property
    def routing_mode(self) -> str:
        """Routing mode: ROUTE_ORTHO (H/V only) or ROUTE_ORTHO_45 (H/V + 45-degree)."""
        return self._routing_mode

    @routing_mode.setter
    def routing_mode(self, mode: str) -> None:
        if mode != self._routing_mode:
            self._routing_mode = mode
            self.update_route()

    @property
    def closed(self) -> bool:
        """True when this connection forms a closed polygon (source == target)."""
        return self._closed

    @closed.setter
    def closed(self, value: bool) -> None:
        if value != self._closed:
            self._closed = value
            self.update_route()

    @property
    def is_curve(self) -> bool:
        return self._routing_mode == ROUTE_CURVE

    @property
    def curve_arms(self) -> tuple[float | None, float | None]:
        """``(source, target)`` arm lengths of a curved wire; None = automatic."""
        return self._curve_arms

    @curve_arms.setter
    def curve_arms(self, arms) -> None:
        a = tuple(None if v is None else float(v) for v in (arms or (None, None)))
        if len(a) != 2:
            a = (None, None)
        if a != self._curve_arms:
            self._curve_arms = a
            self.update_route()

    @property
    def heads(self) -> str:
        """Arrowheads at the wire's ends: one of :data:`WIRE_HEADS`."""
        return self._heads

    @heads.setter
    def heads(self, value) -> None:
        value = value if value in WIRE_HEADS else HEADS_NONE
        if value != self._heads:
            self._heads = value
            self.update_route()
            self._refresh_end_leads()

    def _head_at(self, end: int) -> bool:
        """Whether end *end* (0 = source, 1 = target) carries an arrowhead."""
        if self._closed:
            return False
        return self._heads in ((HEADS_START, HEADS_BOTH) if end == 0
                               else (HEADS_END, HEADS_BOTH))

    def head_size(self) -> tuple[float, float]:
        """``(length, width)`` of an end arrowhead: the app's arrow size,
        grown with heavy wires so the head never reads thinner than the line."""
        from diagrammer.panels.settings_dialog import app_settings
        size = float(getattr(app_settings, "default_wire_arrow_size", 14.0))
        length = max(size, 4.5 * self._line_width)
        return length, length * 0.75

    # -- Direction arrows --------------------------------------------------

    @property
    def arrows(self) -> list[WireArrow]:
        """Copies of this wire's direction arrows (safe to mutate)."""
        return [a.copy() for a in self._arrows]

    @arrows.setter
    def arrows(self, arrs: list[WireArrow]) -> None:
        # Entry point for ChangeStyleCommand: whole-list snapshots.
        self.prepareGeometryChange()
        self._arrows = [a.copy() for a in arrs]
        if self._cable is not None:
            # A cable's "arrows" are its breaks: part of the drawing.
            self.rebuild_path()
        self.update()

    def _resolved_arrow(self, arrow: WireArrow) -> tuple[str, float, float]:
        """Fill an arrow's ``None`` fields from the app-wide defaults."""
        style, size, lw = arrow.style, arrow.size, arrow.line_width
        if style is None or size is None or lw is None:
            from diagrammer.panels.settings_dialog import app_settings
            if style is None:
                style = getattr(app_settings, "default_wire_arrow_style", ARROW_STYLE_FILLED)
            if size is None:
                size = getattr(app_settings, "default_wire_arrow_size", 14.0)
            if lw is None:
                lw = getattr(app_settings, "default_wire_arrow_line_width", 2.0)
        if style not in WIRE_ARROW_STYLES:
            style = ARROW_STYLE_FILLED
        return style, size, lw

    def _arrow_pick_radius(self, arrow: WireArrow) -> float:
        """Grab/click radius of an arrow, from its resolved size.

        The single source of truth shared by ``shape()``, the item hit
        test, and the scene-level lookup, so the visual hit region and
        the interaction hit tests can't drift apart.
        """
        if self._cable is not None:
            return 8.0      # a break's handle
        _style, size, _lw = self._resolved_arrow(arrow)
        return size * 0.6

    def _max_arrow_extent(self) -> float:
        """Largest half-extent any arrow adds beyond the wire centerline."""
        if self._cable is not None:
            return 10.0
        extent = 0.0
        for a in self._arrows:
            _style, _size, lw = self._resolved_arrow(a)
            extent = max(extent, self._arrow_pick_radius(a) + lw)
        return extent

    def _nearest_arrow(
        self, scene_pos: QPointF, base_tolerance: float
    ) -> tuple[int, float] | None:
        """Nearest arrow within pick range of *scene_pos*.

        Returns ``(index, distance)`` or None. Each arrow's pick radius
        is at least *base_tolerance* (scene units) and grows with the
        arrow size.
        """
        best: tuple[int, float] | None = None
        for i, a in enumerate(self._arrows):
            pt, _tang = point_at_fraction(self._expanded, a.t)
            tol = max(base_tolerance, self._arrow_pick_radius(a))
            dist = point_distance(scene_pos, pt)
            if dist < tol and (best is None or dist < best[1]):
                best = (i, dist)
        return best

    def _find_arrow_at(self, scene_pos: QPointF) -> int | None:
        """Return the index of the direction arrow near *scene_pos*.

        The base tolerance stays below the waypoint pick tolerance; on a
        selected wire ``mousePressEvent`` additionally gives waypoint
        handles priority, since a large arrow's radius can exceed it.
        """
        hit = self._nearest_arrow(scene_pos, self._pick_tolerance(10.0))
        return hit[0] if hit is not None else None

    def _push_arrows_change(self, old: list[WireArrow], new: list[WireArrow]) -> None:
        """Apply + record an arrows-list change (undoable when on a scene)."""
        scene = self.scene()
        undo_stack = getattr(scene, 'undo_stack', None) if scene else None
        if undo_stack is None:
            self.arrows = new
            return
        from diagrammer.commands.style_command import ChangeStyleCommand
        undo_stack.push(ChangeStyleCommand(self, 'arrows', old, new))

    def add_arrow_at(self, scene_pos: QPointF) -> None:
        """Add a direction arrow at *scene_pos* projected onto the route.

        The new arrow inherits the session-sticky direction, so once the
        user flips an arrow, subsequently placed arrows point the same way.
        """
        if len(self._expanded) < 2:
            return
        t, _proj, _dist = fraction_at_point(self._expanded, scene_pos)
        old = self.arrows
        new_arrow = WireArrow(t=t, forward=ConnectionItem._new_arrow_forward)
        self._push_arrows_change(old, old + [new_arrow])

    def _flip_arrow(self, index: int) -> None:
        """Reverse the direction of arrow *index* (undoable).

        Remembers the new direction as the session default for future
        placements. The sticky value is UI state, not document state, so
        it is set outside the undo command — undoing the flip restores the
        arrow's direction but does not rewind the sticky default.
        """
        if not (0 <= index < len(self._arrows)) or self._cable is not None:
            return      # a cable's break has no direction
        old = self.arrows
        new = self.arrows
        nf = not new[index].forward
        new[index].forward = nf
        ConnectionItem._new_arrow_forward = nf
        self._push_arrows_change(old, new)

    def _delete_arrow(self, index: int) -> None:
        """Remove arrow *index* (undoable)."""
        if not (0 <= index < len(self._arrows)):
            return
        old = self.arrows
        new = [a for i, a in enumerate(old) if i != index]
        self._push_arrows_change(old, new)

    def _set_arrow_fields(self, index: int, **fields) -> None:
        """Update style fields of arrow *index* (undoable).

        Accepts any WireArrow field; ``None`` values reset a field to
        "use the global default".
        """
        if not (0 <= index < len(self._arrows)):
            return
        # A dialog Forward/Backward change also updates the session-sticky
        # direction (same intent as the flip gesture); style-only edits
        # leave it untouched.
        if 'forward' in fields and fields['forward'] != self._arrows[index].forward:
            ConnectionItem._new_arrow_forward = fields['forward']
        old = self.arrows
        new = self.arrows
        new[index] = dataclasses.replace(new[index], **fields)
        if new == old:
            return  # e.g. a dialog accepted unchanged: no empty undo step
        self._push_arrows_change(old, new)

    # -- Waypoint / vertex access ----------------------------------------
    # The public property is called ``vertices`` for backward compatibility
    # with the undo commands and copy/paste logic.  Internally these are
    # *waypoints*.

    @property
    def vertices(self) -> list[QPointF]:
        """Return the user-placed waypoints (backward-compat name)."""
        return self._waypoints

    @vertices.setter
    def vertices(self, verts: list[QPointF]) -> None:
        self._set_waypoints_from_scene(verts)
        self.update_route()

    # ----- waypoint storage helpers --------------------------------------

    def _set_waypoints_from_scene(self, scene_pts) -> None:
        """Replace all waypoints (scene coordinates)."""
        self._waypoints = [QPointF(p) for p in scene_pts]

    def _set_waypoint_at(self, idx: int, scene_pt: QPointF) -> None:
        self._waypoints[idx] = QPointF(scene_pt)

    def _pop_waypoint_at(self, idx: int) -> QPointF:
        return self._waypoints.pop(idx)

    def simplify_waypoints(self) -> bool:
        """Drop waypoints that no longer bend the route. Returns True if any went.

        Every segment drag stores the whole expanded route back as
        explicit waypoints (see :meth:`_adopt_route`),
        so a bend the user later straightens out leaves a waypoint
        stranded in the middle of a straight run. Those strays are
        invisible but far from harmless:

        * they split one draggable run into two, so the next segment
          drag moves half of it and leaves a stub behind;
        * they pin a point the grid snap then cannot move, which reads
          as "snapping stopped working" on that wire;
        * they are bound to whichever endpoint port is nearer, so moving
          one end of the wire teleports half of them and shears the
          shape.

        Pruning after every edit keeps a wire's waypoint list
        proportional to the bends actually in it. A waypoint sitting on
        an endpoint — port or junction — is redundant like any other:
        the junction is its own item and its own grab handle now, so
        older files' handle waypoints heal away on first touch.

        Open wires and closed polygons differ only in which three points
        decide a bend and in how few may be left; both go through this
        one loop, so a closed polygon also keeps the handle the user is
        holding — the separate ``_simplify_closed`` used to prune it out
        from under them.

        The caller is responsible for :meth:`update_route`.
        """
        if self._routing_mode == ROUTE_CURVE:
            # A curve bends at a waypoint even when it is collinear with
            # its neighbours (the tangents come from the ports), so none
            # is redundant.
            return False
        removed_any = False
        floor = self._min_waypoints()
        while len(self._waypoints) > floor:
            # Once per pass, not once per candidate: for an open wire
            # this reads both ports out of the scene.
            seq = self._bend_sequence()
            victim = None
            for wi in range(len(self._waypoints)):
                if wi in self._selected_waypoints:
                    # The user is holding this handle (or just placed it
                    # with Ctrl+click, which lands it right on the line).
                    # Pruning it out from under them is never helpful.
                    continue
                a, b, c = self._bend_neighbours(seq, wi)
                if is_redundant_bend(a, b, c, _SIMPLIFY_TOL):
                    victim = wi
                    break
            if victim is None:
                break
            self._pop_waypoint_at(victim)
            self._reindex_selected_waypoints(victim)
            removed_any = True
        return removed_any

    def _bend_sequence(self) -> list[QPointF]:
        """The point sequence pruning reads its neighbours from.

        An open wire's end waypoints are judged against the ports, so
        the sequence is ``[src, *waypoints, tgt]``. A closed polygon has
        no ports in its shape: every point is a vertex and the sequence
        wraps.
        """
        if self._closed:
            return [QPointF(w) for w in self._waypoints]
        return self._key_points()

    def _bend_neighbours(
        self, seq: list[QPointF], i: int,
    ) -> tuple[QPointF, QPointF, QPointF]:
        """The three points of *seq* that decide whether waypoint *i* bends."""
        if self._closed:
            n = len(seq)
            return seq[(i - 1) % n], seq[i], seq[(i + 1) % n]
        return seq[i], seq[i + 1], seq[i + 2]

    def _min_waypoints(self) -> int:
        """How few waypoints pruning may leave.

        A closed polygon needs three vertices or there is no shape left
        to draw and it would vanish under the user; an open wire with
        none at all is simply a straight line.
        """
        return 3 if self._closed else 0

    def _reindex_selected_waypoints(self, removed: int) -> None:
        """Shift the multi-select set down after waypoint *removed* went.

        ``_selected_waypoints`` holds indices into ``_waypoints``; leaving
        them alone after a prune would move the wrong handles on the next
        group drag.
        """
        if not self._selected_waypoints:
            return
        self._selected_waypoints = {
            (i - 1 if i > removed else i)
            for i in self._selected_waypoints
            if i != removed
        }

    # =====================================================================
    # Route expansion
    # =====================================================================

    def _key_points(self) -> list[QPointF]:
        """Return the ordered key-points: [source_port, *waypoints, target_port]."""
        start = self._source_port.scene_center()
        end = self._target_port.scene_center()
        return [start] + [QPointF(w) for w in self._waypoints] + [end]

    def _expand_route(self, p1: QPointF, p2: QPointF) -> list[QPointF]:
        """Generate routed segment points between two key-points.

        Uses ortho_route (H/V only) or ortho_route_45 (H/V + diagonals)
        depending on the connection's routing_mode.

        Returns at least ``[p1, ..., p2]``.  The first point is always *p1*
        and the last is always *p2* so that consecutive expansions can be
        concatenated by dropping the duplicate junction point.
        """
        if self._routing_mode in (ROUTE_DIRECT, ROUTE_CURVE):
            # Straight (a curve is built whole by _curve_pieces; a key-point
            # pair on its own has no tangents to bend by).
            return [QPointF(p1), QPointF(p2)]
        if self._routing_mode == ROUTE_ORTHO_45:
            return ortho_route_45(p1, p2)
        return ortho_route(p1, p2)

    def _build_expanded(self) -> list[QPointF]:
        """Expand the route from the key-points through the router.

        This is the wire from source port to target port and nothing
        else: hit-testing, segment dragging, arrows and crossovers all
        work on it. The render-only approach stubs at the ports are
        added by :meth:`rebuild_path`.
        """
        if self._routing_mode == ROUTE_CURVE:
            return _dedup_points(sample_curve(self._curve_pieces()))

        kps = self._key_points()
        if len(kps) < 2:
            return list(kps)

        # For closed polygons, the waypoints ARE the vertices.
        # Skip the duplicate endpoint and approach segments, but still
        # respect the routing mode between consecutive vertices.
        if self._closed:
            pts = [QPointF(w) for w in self._waypoints]
            if not pts:
                return []
            if self._routing_mode == ROUTE_DIRECT:
                return pts
            # Apply routing between consecutive vertices (wrapping around)
            result: list[QPointF] = []
            for i in range(len(pts)):
                seg = self._expand_route(pts[i], pts[(i + 1) % len(pts)])
                if result:
                    result.extend(seg[1:])
                else:
                    result.extend(seg)
            return _dedup_points(result)

        result: list[QPointF] = []
        for i in range(len(kps) - 1):
            seg = self._expand_route(kps[i], kps[i + 1])
            if result:
                result.extend(seg[1:])
            else:
                result.extend(seg)
        return _dedup_points(result)

    # -- Curved routing --------------------------------------------------

    def _end_dirs(self) -> tuple[tuple[float, float] | None,
                                 tuple[float, float] | None]:
        """Directions of travel at the two ends: out along the source
        port's lead, and in against the target port's. None where a port
        has no direction (a junction, an interior port)."""
        def outward(port):
            if port is None or getattr(port, "component", None) is None:
                return None
            d = self._get_scene_approach(port)
            return d if abs(d[0]) + abs(d[1]) > 0 else None
        s = outward(self._source_port)
        t = outward(self._target_port)
        return s, ((-t[0], -t[1]) if t else None)

    def _curve_pieces(self, *, trim: bool = False):
        """The Bezier pieces of a curved wire (geometry.curve_pieces).

        With *trim*, each end carrying an arrowhead is moved back to the
        head's base along the end tangent, keeping both control points
        where they were: the painted curve is the same curve, stopping
        where the head begins, so the head sits exactly on its tangent.
        """
        if self._closed:
            pts = [QPointF(w) for w in self._waypoints]
            return curve_pieces(pts, closed=True) if len(pts) >= 2 else []
        kps = self._curve_key_points()
        if len(kps) < 2:
            return []
        sdir, edir = self._end_dirs()
        full = curve_pieces(kps, sdir, edir, arms=self._curve_arms)
        if not (trim and full and (self._head_at(0) or self._head_at(1))):
            return full
        tans = curve_tangents(kps, sdir, edir)
        length, _w = self.head_size()
        kps = list(kps)
        a0 = point_distance(full[0][0], full[0][1])
        a1 = point_distance(full[-1][3], full[-1][2])
        if self._head_at(0):
            t = tans[0]
            kps[0] = QPointF(kps[0].x() + length * t[0], kps[0].y() + length * t[1])
            sdir, a0 = t, max(0.0, a0 - length)
        if self._head_at(1):
            t = tans[-1]
            kps[-1] = QPointF(kps[-1].x() - length * t[0], kps[-1].y() - length * t[1])
            edir, a1 = t, max(0.0, a1 - length)
        return curve_pieces(kps, sdir, edir, arms=(a0, a1))

    def _curve_key_points(self) -> list[QPointF]:
        """Key points with any waypoint sitting on its neighbour dropped
        (a traced wire keeps one on its junction end): a zero-length
        piece has no direction to bend by."""
        kps = self._key_points()
        out = [kps[0]]
        for p in kps[1:-1]:
            if point_distance(p, out[-1]) > 0.5:
                out.append(p)
        if len(kps) > 1:
            if len(out) > 1 and point_distance(out[-1], kps[-1]) <= 0.5:
                out.pop()
            out.append(kps[-1])
        return out

    def arm_handles(self) -> list[tuple[int, QPointF, QPointF]]:
        """``[(end, port point, control point)]`` of a curved wire's two
        arm handles (end 0 = source, 1 = target); empty otherwise."""
        if not self.is_curve or self._closed:
            return []
        pieces = self._curve_pieces()
        if not pieces:
            return []
        return [(0, QPointF(pieces[0][0]), QPointF(pieces[0][1])),
                (1, QPointF(pieces[-1][3]), QPointF(pieces[-1][2]))]

    def _find_arm_at(self, scene_pos: QPointF) -> int | None:
        """Which arm handle (0 / 1) is under *scene_pos*, if any."""
        if not self.isSelected():
            return None
        tolerance = self._pick_tolerance(VERTEX_HANDLE_SIZE * 1.5)
        best = None
        for end, _p, c in self.arm_handles():
            d = point_distance(scene_pos, c)
            if d < tolerance and (best is None or d < best[1]):
                best = (end, d)
        return None if best is None else best[0]

    def _arm_for(self, end: int, scene_pos: QPointF) -> float:
        """The arm length that puts handle *end* nearest *scene_pos*: its
        projection on the end's tangent, never negative, snapped to half a
        grid pitch when snapping is on."""
        kps = self._curve_key_points()
        sdir, edir = self._end_dirs()
        tans = curve_tangents(kps, sdir, edir)
        if end == 0:
            p, t = kps[0], tans[0]
            arm = (scene_pos.x() - p.x()) * t[0] + (scene_pos.y() - p.y()) * t[1]
        else:
            p, t = kps[-1], tans[-1]
            arm = (p.x() - scene_pos.x()) * t[0] + (p.y() - scene_pos.y()) * t[1]
        arm = max(0.0, arm)
        spacing, enabled = self._grid_snap()
        if enabled and spacing > 0:
            step = spacing / 2.0
            arm = round(arm / step) * step
        return arm

    def _set_arm(self, end: int, value: float | None) -> None:
        arms = list(self._curve_arms)
        arms[end] = value
        self.curve_arms = tuple(arms)

    def _push_arms_change(self, old, new) -> None:
        """Apply + record a curve-arms change (undoable when on a scene)."""
        scene = self.scene()
        undo_stack = getattr(scene, 'undo_stack', None) if scene else None
        if undo_stack is None:
            self.curve_arms = new
            return
        from diagrammer.commands.style_command import ChangeStyleCommand
        cmd = ChangeStyleCommand(self, 'curve_arms', tuple(old), tuple(new))
        cmd.setText("Bend curve")
        undo_stack.push(cmd)

    # -- Arrowheads at the ends -------------------------------------------

    def head_polygons(self) -> list[QPolygonF]:
        """The end arrowheads as triangles, tip on the port."""
        if self._heads == HEADS_NONE or self._closed:
            return []
        exp = self._expanded
        if len(exp) < 2:
            return []
        length, width = self.head_size()
        tans = None
        if self.is_curve:
            sdir, edir = self._end_dirs()
            tans = curve_tangents(self._curve_key_points(), sdir, edir)
        out = []
        for end in (0, 1):
            if not self._head_at(end):
                continue
            if end == 0:
                tip = exp[0]
                if tans is not None:
                    ux, uy = -tans[0][0], -tans[0][1]
                else:
                    ux, uy = exp[0].x() - exp[1].x(), exp[0].y() - exp[1].y()
            else:
                tip = exp[-1]
                if tans is not None:
                    ux, uy = tans[-1]
                else:
                    ux, uy = exp[-1].x() - exp[-2].x(), exp[-1].y() - exp[-2].y()
            n = (ux * ux + uy * uy) ** 0.5
            if n < 1e-9:
                continue
            ux, uy = ux / n, uy / n
            px, py = -uy, ux
            base = QPointF(tip.x() - ux * length, tip.y() - uy * length)
            hw = width / 2.0
            out.append(QPolygonF([
                QPointF(tip),
                QPointF(base.x() + px * hw, base.y() + py * hw),
                QPointF(base.x() - px * hw, base.y() - py * hw),
            ]))
        return out

    def _trim_for_heads(self, pts: list[QPointF]) -> list[QPointF]:
        """Pull a polyline's ends back to the base of their arrowheads."""
        if len(pts) < 2:
            return pts
        length, _w = self.head_size()
        pts = [QPointF(p) for p in pts]
        for end in (0, 1):
            if not self._head_at(end):
                continue
            i, j = (0, 1) if end == 0 else (-1, -2)
            a, b = pts[j], pts[i]
            seg = point_distance(a, b)
            if seg < 1e-6:
                continue
            cut = min(length, seg - 0.01)
            ux, uy = (b.x() - a.x()) / seg, (b.y() - a.y()) / seg
            pts[i] = QPointF(b.x() - ux * cut, b.y() - uy * cut)
        return pts

    @staticmethod
    def _get_scene_approach(port) -> tuple[float, float]:
        """Get the port's lead direction in scene coords (accounts for rotation/flip)."""
        adx = port.approach_dx
        ady = port.approach_dy
        if abs(adx) + abs(ady) == 0:
            return (0.0, 0.0)
        comp = port.component
        p0 = port.scene_center()
        local_offset = QPointF(port.pos().x() + adx, port.pos().y() + ady)
        p1 = comp.mapToScene(local_offset)
        dx = p1.x() - p0.x()
        dy = p1.y() - p0.y()
        length = max((dx * dx + dy * dy) ** 0.5, 1e-9)
        return (dx / length, dy / length)

    @staticmethod
    def _add_lead_approach(
        points: list[QPointF], port, *, at_start: bool, ext: float
    ) -> None:
        """Add a short segment along the lead direction at a port.

        This fills the gap created by lead shortening.  The segment goes
        INWARD from the port (opposite of approach), overlapping where
        the lead used to be.  The port becomes an intermediate bend point
        that build_rounded_path can round.

        Only added when the wire arrives perpendicular to the lead, and
        only when it is the one wire on that port: two or more wires on a
        lead end make a tee there, which must stay square (the lead is
        left whole for it; see ComponentItem._compute_lead_shortening).
        """
        if _shared_port(port):
            return
        adx, ady = ConnectionItem._get_scene_approach(port)
        if abs(adx) + abs(ady) == 0:
            return

        # Check terminal segment direction
        if at_start and len(points) >= 2:
            seg_dx = points[1].x() - points[0].x()
            seg_dy = points[1].y() - points[0].y()
        elif not at_start and len(points) >= 2:
            seg_dx = points[-1].x() - points[-2].x()
            seg_dy = points[-1].y() - points[-2].y()
        else:
            return

        seg_len = (seg_dx ** 2 + seg_dy ** 2) ** 0.5
        if seg_len < 1e-6:
            # Zero-length terminal segment (e.g. a tee connector from a
            # port to a junction at the same spot): no direction, so no
            # bend. Must match ComponentItem._compute_lead_shortening.
            return
        dot = abs(adx * (seg_dx / seg_len) + ady * (seg_dy / seg_len))
        if dot > 0.5:
            return  # already aligned with lead — no bend needed

        # Inward point: fills the gap left by the shortened lead.
        # 2x radius so build_rounded_path applies the full corner radius
        # (it clamps to half the shortest segment).
        reach = ext * 2.0
        if at_start:
            inner = QPointF(
                points[0].x() - adx * reach,
                points[0].y() - ady * reach,
            )
            points.insert(0, inner)
        else:
            inner = QPointF(
                points[-1].x() - adx * reach,
                points[-1].y() - ady * reach,
            )
            points.append(inner)

    def _add_wire_junction_approach(
        self, points: list[QPointF], port, *, at_start: bool,
        ext: float, scene,
    ) -> None:
        """Extend a wire endpoint along the other wire's direction at a junction.

        When two wires meet at a JunctionItem, this adds a short segment
        along the OTHER wire's terminal direction so that build_rounded_path
        creates a smooth corner where the wires join.

        Only applies when the port belongs to a JunctionItem and exactly
        one other connection shares that port.
        """
        from diagrammer.items.junction_item import JunctionItem
        comp = port.component
        if not isinstance(comp, JunctionItem):
            return

        # Find the other connection on this junction via port-connection index
        other_conn = None
        count = 0
        if hasattr(scene, 'connections_on_port'):
            for item in scene.connections_on_port(port):
                if item is not self:
                    other_conn = item
                    count += 1
                    if count > 1:
                        return  # More than one other wire — T-junction, don't join
        else:
            for item in scene.items():
                if not isinstance(item, ConnectionItem) or item is self:
                    continue
                if item.source_port is port or item.target_port is port:
                    other_conn = item
                    count += 1
                    if count > 1:
                        return

        if other_conn is None:
            return

        # Get the other wire's direction at this shared port, from its
        # routed points. A wire split at a junction carries a grab-handle
        # waypoint on the junction itself, so the first step can be zero
        # length: walk out to the first point that is somewhere else.
        other_pts = other_conn.all_points() or other_conn._key_points()
        if other_conn.source_port is not port:
            other_pts = list(reversed(other_pts))
        away = _direction_away(other_pts)
        if away is None:
            return
        ux, uy = away

        # Check if this wire's terminal segment is perpendicular to the other wire
        if len(points) < 2:
            return
        if at_start:
            mine = _direction_away(points)
        else:
            mine = _direction_away(list(reversed(points)))
        if mine is None:
            return
        dot = abs(ux * mine[0] + uy * mine[1])
        if dot > 0.5:
            return  # Already aligned — no corner needed

        # Drop any zero-length step at this end (the grab-handle waypoint
        # on the junction): the bend is rounded between the stub and the
        # first real segment, and a duplicate point there leaves it sharp.
        if at_start:
            while len(points) > 2 and _near(points[1], points[0]):
                del points[1]
        else:
            while len(points) > 2 and _near(points[-2], points[-1]):
                del points[-2]

        # Add a point along the other wire's direction to create a bend
        reach = ext * 2.0
        if at_start:
            inner = QPointF(
                points[0].x() + ux * reach,
                points[0].y() + uy * reach,
            )
            points.insert(0, inner)
        else:
            inner = QPointF(
                points[-1].x() + ux * reach,
                points[-1].y() + uy * reach,
            )
            points.append(inner)

    def all_points(self) -> list[QPointF]:
        """The expanded route from source port to target port (cached;
        rebuilt by :meth:`update_route`)."""
        return list(self._expanded)

    def routed_points(self) -> list[QPointF]:
        """Alias of :meth:`all_points`.

        The two used to differ: the painted path once carried render-only
        stubs past each port inside ``_expanded`` and this stripped them
        back out. Stubs are paint geometry now (``_painted_points``).
        """
        return list(self._expanded)

    def rebuild_expanded(self) -> None:
        """Recompute the expanded route (without touching the painted path)."""
        self._expanded = self._build_expanded()
        if self._expanded:
            xs = [p.x() for p in self._expanded]
            ys = [p.y() for p in self._expanded]
            rect = QRectF(min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys))
        else:
            rect = QRectF()
        pad = self._hop_radius() + 1.0
        self._expanded_rect = rect.adjusted(-pad, -pad, pad, pad)

    def rebuild_path(self) -> None:
        """Rebuild the painted QPainterPath from the current expanded route.

        Hop (crossover) geometry lives ONLY in the painted path — never in
        ``_expanded`` or the waypoints — so segment dragging and waypoint
        storage can never pick up hop artifacts.
        """
        if self._cable is not None:
            # A cable draws its own body around its centre path; the path
            # (what drags and hit tests read) is that centre line.
            self.prepareGeometryChange()
            self.setPath(self._cable_body.rebuild(self))
            return
        if self._routing_mode == ROUTE_CURVE:
            # The exact curve; no crossover hops on a curve.
            self.setPath(curve_path(self._curve_pieces(trim=True),
                                    closed=self._closed))
            return
        hops = self._compute_hops()
        path = build_rounded_path(
            self._painted_points(), self._corner_radius, closed=self._closed,
            hops=hops, hop_radius=self._hop_radius(),
        )
        self.setPath(path)

    def _painted_points(self) -> list[QPointF]:
        """The route plus the render-only approach stubs at each end.

        A stub runs a little way back along a shortened component lead,
        or along the other wire at a two-wire junction, so the corner
        there rounds like any other. It is paint geometry only — never
        part of ``_expanded`` — and is left off while this wire's own
        endpoints are mid-drag, when the lead it would overlap is moving.
        """
        pts = list(self._expanded)
        ext = self._corner_radius
        if self._closed or len(pts) < 2:
            return pts
        if ext <= 0:
            return self._trim_for_heads(pts)
        scene = self.scene()
        if scene:
            views = scene.views()
            dragging = getattr(views[0], '_dragging_components', []) if views else []
            if dragging:
                drag_ids = set(id(c) for c in dragging)
                for port in (self._source_port, self._target_port):
                    comp = port.component if port else None
                    if comp is not None and id(comp) in drag_ids:
                        return self._trim_for_heads(pts)
        if not self._head_at(0):
            self._add_lead_approach(pts, self._source_port, at_start=True, ext=ext)
        if not self._head_at(1):
            self._add_lead_approach(pts, self._target_port, at_start=False, ext=ext)
        if scene:
            if not self._head_at(0):
                self._add_wire_junction_approach(pts, self._source_port,
                                                 at_start=True, ext=ext, scene=scene)
            if not self._head_at(1):
                self._add_wire_junction_approach(pts, self._target_port,
                                                 at_start=False, ext=ext, scene=scene)
        return self._trim_for_heads(pts)

    def update_route(self) -> None:
        """Rebuild the expanded route and QPainterPath."""
        self.rebuild_expanded()
        self.rebuild_path()

    def _hop_radius(self) -> float:
        """Radius of crossover hop semicircles for this wire."""
        return max(5.0, self._line_width * 2.5)

    def _compute_hops(self) -> list[tuple[QPointF, int]]:
        """Crossing points where THIS wire arcs over another wire.

        Returns ``(point, sign)`` pairs; ``sign=-1`` mirrors the hop's
        bulge (per the pair's ``flip`` override), else ``+1``. Only the
        crossing's resolved hop owner returns points; the other wire
        renders straight through. Closed polygons never own hops (but
        their outline can be hopped over, including the closing segment).
        """
        scene = self.scene()
        if scene is None or not hasattr(scene, 'resolve_crossover'):
            return []
        if self._closed or len(self._expanded) < 2:
            return []
        if not scene.crossover_scan_needed():
            return []

        from diagrammer.utils.geometry import segment_intersection
        hops: list[tuple[QPointF, int]] = []
        my_pts = self._expanded
        my_rect = self._expanded_rect
        for other in scene.items():
            if not isinstance(other, ConnectionItem) or other is self:
                continue
            if other.is_cable:
                continue
            style, owner_id, flip = scene.resolve_crossover(self, other)
            if style != "hop" or owner_id != self._id:
                continue
            other_rect = getattr(other, '_expanded_rect', None)
            if other_rect is None or not my_rect.intersects(other_rect):
                continue
            opts = other._expanded
            m = len(opts)
            if m < 2:
                continue
            sign = -1 if flip else 1
            for i in range(len(my_pts) - 1):
                for j in range(other.segment_count()):
                    oa, ob = other.segment_endpoints(j)
                    hit = segment_intersection(
                        my_pts[i], my_pts[i + 1], oa, ob,
                        endpoint_exclusion=1.0,
                    )
                    if hit is not None:
                        hops.append((hit, sign))
        return hops

    # =====================================================================
    # Mapping expanded-route edits back to waypoints
    # =====================================================================

    def _expanded_index_to_key_index(self, exp_idx: int) -> int | None:
        """Map an index in ``_expanded`` to the index in ``_key_points()``
        that the point originated from, or ``None`` if it is an
        auto-generated bend (not a key-point).
        """
        kps = self._key_points()
        if not kps:
            return None
        if exp_idx < 0 or exp_idx >= len(self._expanded):
            return None
        pt = self._expanded[exp_idx]
        for ki, kp in enumerate(kps):
            if point_distance(pt, kp) < 0.5:
                return ki
        return None

    def _adopt_route(self, polyline: list[QPointF]) -> None:
        """Make *polyline* the wire's route, storing only the bends that
        need storing.

        After a segment drag the expanded route has been reshaped. The
        router can re-derive most of it from the endpoints alone; only
        the corners it would place differently are the user's intent.
        Starting from every interior corner, each is dropped in turn if
        routing without it still draws the same polyline (I3: only intent
        is stored). Keeping every corner instead pinned the whole wire so
        it never relaxed when an endpoint later moved.
        """
        target = _dedup_points([QPointF(p) for p in polyline])
        if self._closed:
            self._set_waypoints_from_scene(target)
            self.simplify_waypoints()
            self.update_route()
            return

        src = self._source_port.scene_center() if self._source_port else QPointF()
        tgt = self._target_port.scene_center() if self._target_port else QPointF()
        wps = [QPointF(p) for p in target[1:-1]] if len(target) > 2 else []
        while wps and point_distance(wps[0], src) < 1.0:
            wps.pop(0)
        while wps and point_distance(wps[-1], tgt) < 1.0:
            wps.pop()

        if self._route_reproduces([], target):
            # The router's own shape (e.g. a Z split at the midpoint):
            # its two bends only go together, which dropping one at a
            # time below would never find.
            wps = []
        i = 0
        while i < len(wps):
            trial = wps[:i] + wps[i + 1:]
            if self._route_reproduces(trial, target):
                wps = trial
            else:
                i += 1
        self._set_waypoints_from_scene(wps)
        self.update_route()

    def _route_reproduces(self, waypoints: list[QPointF], target: list[QPointF]) -> bool:
        """Would routing through *waypoints* draw exactly *target*?"""
        kps = [self._source_port.scene_center(), *waypoints,
               self._target_port.scene_center()]
        route: list[QPointF] = []
        for a, b in zip(kps, kps[1:]):
            seg = self._expand_route(a, b)
            route.extend(seg[1:] if route else seg)
        # Compare shapes, not point lists: a dragged polyline can carry
        # points that sit mid-run (the drag straightened a corner), and
        # the router never emits those.
        route, target = _corners_only(route), _corners_only(target)
        if len(route) != len(target):
            return False
        return all(point_distance(p, q) <= _SIMPLIFY_TOL for p, q in zip(route, target))

    # =====================================================================
    # Painting
    # =====================================================================

    def paint(
        self,
        painter: QPainter,
        option: QStyleOptionGraphicsItem,
        widget: QWidget | None = None,
    ) -> None:
        # Selection / hover are shown as a halo drawn BENEATH the wire, so
        # the wire keeps its own colour and stays clearly visible on top.
        selected = self.isSelected() and not self._group_id
        hovered = self._hovered and not self._group_id
        if self._cable is not None:
            self._paint_cable(painter, selected, hovered)
            return
        if selected or hovered:
            halo_col = QColor(SELECTION_HALO_COLOR) if selected else QColor(SEGMENT_HOVER_COLOR)
            halo = QPen(halo_col, self._line_width + SELECTION_HALO_EXTRA)
            halo.setCapStyle(Qt.PenCapStyle.RoundCap)
            halo.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
            painter.setPen(halo)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawPath(self.path())
        # When a selected wire is hovered, emphasise the segment a drag
        # would move — also beneath the wire, a touch stronger than the halo.
        if (selected and self._hover_segment is not None
                and 0 <= self._hover_segment < self.segment_count()):
            seg_color = QColor(SELECTION_COLOR)
            seg_color.setAlpha(150)
            seg_pen = QPen(seg_color, self._line_width + SELECTION_HALO_EXTRA)
            seg_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            painter.setPen(seg_pen)
            painter.drawLine(*self.segment_endpoints(self._hover_segment))

        # Direct Select: hovered and selected segments, beneath the wire.
        # Only on screen: an export renders with no widget, and the
        # direct selection is not part of the scene's selection that
        # exports clear.
        on_screen = widget is not None
        if on_screen and self._direct_hover_span is not None:
            hover_pen = QPen(QColor(SEGMENT_HOVER_COLOR),
                             self._line_width + SELECTION_HALO_EXTRA)
            hover_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            painter.setPen(hover_pen)
            painter.drawLine(*self._direct_hover_span)
        direct = self._direct_selected_lines() if on_screen else []
        if direct:
            seg_pen = QPen(QColor(SELECTION_COLOR),
                           self._line_width + SELECTION_HALO_EXTRA)
            seg_pen.setCapStyle(Qt.PenCapStyle.FlatCap)
            painter.setPen(seg_pen)
            for a, b in direct:
                painter.drawLine(a, b)

        # The wire itself, always in its own colour — selection never
        # hides it.
        painter.setPen(self.wire_pen())
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(self.path())

        # Direction arrows — never gated on selection: exports render
        # through paint() with selection chrome hidden, arrows must stay.
        if self._arrows:
            self._draw_direction_arrows(painter)
        heads = self.head_polygons()
        if heads:
            col = display_color(self._line_color)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(col)
            for tri in heads:
                painter.drawPolygon(tri)

        # Arm handles of a selected curve: a thin line from the port to a
        # hollow dot at the control point, as in a vector editor.
        if self.isSelected() and not self._group_id and self.is_curve:
            r = VERTEX_HANDLE_SIZE / 2 + 0.5
            guide = QPen(VERTEX_HANDLE_COLOR, 1.0, Qt.PenStyle.DashLine)
            guide.setCosmetic(True)
            for _end, p, c in self.arm_handles():
                painter.setPen(guide)
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawLine(p, c)
                painter.setPen(QPen(VERTEX_HANDLE_COLOR, 1.5))
                painter.setBrush(QColor(255, 255, 255))
                painter.drawEllipse(c, r, r)

        # Direct Select: hollow anchors at each selected segment's ends.
        if direct:
            r = VERTEX_HANDLE_SIZE / 2
            painter.setPen(QPen(QColor(SELECTION_COLOR), 1.5))
            painter.setBrush(QColor(255, 255, 255))
            for a, b in direct:
                for p in (a, b):
                    painter.drawRect(QRectF(p.x() - r, p.y() - r,
                                            VERTEX_HANDLE_SIZE, VERTEX_HANDLE_SIZE))

        # Draw waypoint handles when selected
        if self.isSelected():
            self._paint_waypoint_handles(painter)

    def _paint_cable(self, painter: QPainter, selected: bool, hovered: bool) -> None:
        halo = None
        if selected or hovered:
            halo = QColor(SELECTION_HALO_COLOR if selected else SEGMENT_HOVER_COLOR)
        self._cable_body.paint(painter, self._cable,
                               display_color(self._line_color), halo)
        if self.isSelected() and not self._group_id and self.is_curve:
            r = VERTEX_HANDLE_SIZE / 2 + 0.5
            guide = QPen(VERTEX_HANDLE_COLOR, 1.0, Qt.PenStyle.DashLine)
            guide.setCosmetic(True)
            for _end, p, c in self.arm_handles():
                painter.setPen(guide)
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawLine(p, c)
                painter.setPen(QPen(VERTEX_HANDLE_COLOR, 1.5))
                painter.setBrush(QColor(255, 255, 255))
                painter.drawEllipse(c, r, r)
        if self.isSelected():
            self._paint_waypoint_handles(painter)
            # A diamond on each break, where it can be grabbed.
            painter.setPen(QPen(QColor(200, 80, 0), 1.2))
            painter.setBrush(QColor(255, 160, 0, 160))
            r = 4.0
            for a in self._arrows:
                p, _t = point_at_fraction(self._expanded, a.t)
                painter.drawPolygon(QPolygonF([
                    QPointF(p.x(), p.y() - r), QPointF(p.x() + r, p.y()),
                    QPointF(p.x(), p.y() + r), QPointF(p.x() - r, p.y())]))

    def _paint_waypoint_handles(self, painter: QPainter) -> None:
        """Waypoint handles of a selected wire: squares, and orange
        diamonds for the selected ones."""
        for i, w in enumerate(self._waypoints):
            r = VERTEX_HANDLE_SIZE / 2
            if i in self._selected_waypoints:
                # Selected waypoints: bright orange filled diamond with border
                sr = r * 1.6
                painter.setPen(QPen(QColor(200, 80, 0), 2.0))
                painter.setBrush(QColor(255, 160, 0))
                diamond = QPolygonF([
                    QPointF(w.x(), w.y() - sr),
                    QPointF(w.x() + sr, w.y()),
                    QPointF(w.x(), w.y() + sr),
                    QPointF(w.x() - sr, w.y()),
                ])
                painter.drawPolygon(diamond)
            else:
                # Unselected: small filled square
                painter.setPen(QPen(VERTEX_HANDLE_COLOR, 1.0))
                painter.setBrush(VERTEX_HANDLE_COLOR)
                painter.drawRect(
                    QRectF(w.x() - r, w.y() - r, VERTEX_HANDLE_SIZE, VERTEX_HANDLE_SIZE)
                )

    def _draw_direction_arrows(self, painter: QPainter) -> None:
        """Paint the signal-flow arrows riding on this wire.

        Arrows sit on the raw expanded polyline (not the rounded/hopped
        painted path) — deviation at corners is a couple of px at the
        default corner radius.
        """
        pts = self._expanded
        if len(pts) < 2:
            return
        for a in self._arrows:
            style, size, lw = self._resolved_arrow(a)
            pt, tang = point_at_fraction(pts, a.t)
            ux, uy = tang.x(), tang.y()
            if not a.forward:
                ux, uy = -ux, -uy
            px, py = -uy, ux  # perpendicular
            half = size / 2.0
            half_w = size * 0.4
            tip = QPointF(pt.x() + ux * half, pt.y() + uy * half)
            base = QPointF(pt.x() - ux * half, pt.y() - uy * half)
            left = QPointF(base.x() + px * half_w, base.y() + py * half_w)
            right = QPointF(base.x() - px * half_w, base.y() - py * half_w)
            tri = QPolygonF([tip, left, right])

            if style == ARROW_STYLE_OPEN:
                # Hollow triangle: background fill masks the wire so the
                # outline reads cleanly (junction "open" marker pattern).
                from diagrammer.panels.settings_dialog import app_settings
                pen = QPen(display_color(self._line_color), lw)
                pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
                painter.setPen(pen)
                painter.setBrush(
                    display_color(app_settings.current_background_color()))
            else:
                painter.setPen(QPen(display_color(self._line_color), 1.0))
                painter.setBrush(display_color(self._line_color))
            painter.drawPolygon(tri)

    def boundingRect(self) -> QRectF:
        # Must cover the hover halo (line_width + HIT_TOLERANCE wide)
        # and the largest direction arrow.
        if self._cable is not None:
            rect = self._cable_body.bounding_rect()
            for _end, p, c in self.arm_handles():
                rect = rect.united(QRectF(c, c).normalized().adjusted(-8, -8, 8, 8))
            return rect
        extra = max(self._line_width + HIT_TOLERANCE, VERTEX_HANDLE_SIZE) / 2 + 2
        extra = max(extra, self._max_arrow_extent())
        rect = self.path().boundingRect()
        for tri in self.head_polygons():
            rect = rect.united(tri.boundingRect())
        for _end, p, c in self.arm_handles():
            rect = rect.united(QRectF(c, c).normalized())
        return rect.adjusted(-extra, -extra, extra, extra)

    def shape(self) -> QPainterPath:
        if self._cable is not None and not self._cable_body.shape.isEmpty():
            shape = QPainterPath(self._cable_body.shape)
            for a in self._arrows:
                pt, _tang = point_at_fraction(self._expanded, a.t)
                shape.addEllipse(pt, 8.0, 8.0)
            if self.isSelected():
                r = VERTEX_HANDLE_SIZE
                for _end, _p, c in self.arm_handles():
                    shape.addEllipse(c, r, r)
            return shape
        stroker = QPainterPathStroker()
        stroker.setWidth(max(self._line_width + HIT_TOLERANCE, 12.0))
        stroke = stroker.createStroke(self.path())
        # Arrows may extend beyond the stroke — add a clickable disc per
        # arrow so they can be grabbed on unselected wires too.
        if self._arrows and len(self._expanded) >= 2:
            for a in self._arrows:
                pt, _tang = point_at_fraction(self._expanded, a.t)
                r = self._arrow_pick_radius(a)
                stroke.addEllipse(pt, r, r)
        for tri in self.head_polygons():
            stroke.addPolygon(tri)
        if self.isSelected():
            r = VERTEX_HANDLE_SIZE
            for _end, _p, c in self.arm_handles():
                stroke.addEllipse(c, r, r)
        return stroke

    # =====================================================================
    # Grid snapping for waypoints
    # =====================================================================

    def _snap_to_grid(self, pos: QPointF) -> QPointF:
        """Snap a position to the grid if snapping is enabled."""
        from diagrammer.canvas.grid import snap_to_grid
        scene = self.scene()
        if scene is None:
            return pos
        views = scene.views()
        if not views:
            return pos
        view = views[0]
        if not getattr(view, '_snap_enabled', True):
            return pos
        return snap_to_grid(pos, view.grid_spacing)

    # =====================================================================
    # Hit-testing helpers
    # =====================================================================

    def _pick_tolerance(self, pixels: float) -> float:
        """Convert a screen-pixel hit tolerance to scene units at the current zoom."""
        scene = self.scene()
        if scene is not None:
            views = scene.views()
            if views and hasattr(views[0], 'pick_tolerance'):
                return views[0].pick_tolerance(pixels)
        return pixels

    def _find_waypoint_at(self, scene_pos: QPointF) -> int | None:
        """Return the index into ``_waypoints`` of the handle near *scene_pos*."""
        tolerance = self._pick_tolerance(VERTEX_HANDLE_SIZE * 2)
        for i, w in enumerate(self._waypoints):
            if point_distance(scene_pos, w) < tolerance:
                return i
        return None

    def _direct_selected_lines(self) -> list[tuple[QPointF, QPointF]]:
        """Segments of the current route that are direct-selected."""
        if not self._selected_segment_spans:
            return []
        from diagrammer.canvas.segment_select import indices_on_spans
        idxs = indices_on_spans(self._expanded, self._selected_segment_spans,
                                self._closed)
        return [self.segment_endpoints(i) for i in sorted(idxs)]

    def segment_count(self, points: list[QPointF] | None = None) -> int:
        """How many drawn segments the route has.

        A closed polygon has one more than an open wire — the segment
        from the last point back to the first. Hit-testing, painting,
        crossover hops and the segment-drag clamp each used to
        re-derive ``n if self._closed else n - 1`` for themselves, and a
        closed wire's last segment was dropped wherever one of them
        forgot. *points* overrides the live route, for code working from
        a drag snapshot.
        """
        pts = self._expanded if points is None else points
        n = len(pts)
        if n < 2:
            return 0
        return n if self._closed else n - 1

    def segment_endpoints(
        self, i: int, points: list[QPointF] | None = None,
    ) -> tuple[QPointF, QPointF]:
        """The two ends of segment *i*, wrapping for a closed polygon."""
        pts = self._expanded if points is None else points
        n = len(pts)
        return pts[i], pts[(i + 1) % n]

    def _find_segment_at(self, scene_pos: QPointF) -> int | None:
        """Return the segment index in the expanded route nearest to *scene_pos*.

        A segment ``i`` connects ``_expanded[i]`` to ``_expanded[i+1]``
        (wrapping for closed polygons).
        Returns ``None`` if nothing is within ``HIT_TOLERANCE * 2`` screen px.
        """
        best_dist = self._pick_tolerance(HIT_TOLERANCE * 2)
        best_idx: int | None = None
        for i in range(self.segment_count()):
            a, b = self.segment_endpoints(i)
            _, dist = closest_point_on_segment(scene_pos, a, b)
            if dist < best_dist:
                best_dist = dist
                best_idx = i
        return best_idx

    # =====================================================================
    # Segment dragging (KiCad mechanic)
    # =====================================================================

    @staticmethod
    def _seg_is_horizontal(p1: QPointF, p2: QPointF) -> bool | None:
        """Return ``True`` if the segment is horizontal, ``False`` if vertical,
        ``None`` if diagonal (ambiguous)."""
        orient = segment_orientation(p1, p2)
        if orient == "h":
            return True
        if orient == "v":
            return False
        return None

    def _apply_segment_drag(
        self,
        seg_idx: int,
        delta: QPointF,
        base_expanded: list[QPointF],
    ) -> list[QPointF]:
        """Compute a new expanded-point list after dragging segment *seg_idx*.

        *base_expanded* is the snapshot taken at drag start.

        The rule (KiCad-style):
        - A **horizontal** segment is shifted **vertically** by ``delta.y()``.
        - A **vertical** segment is shifted **horizontally** by ``delta.x()``.
        - Adjacent segments stretch/contract to stay connected.
        - Diagonal segments are shifted freely (both axes).
        """
        pts = [QPointF(p) for p in base_expanded]
        n = len(pts)
        if seg_idx < 0 or seg_idx >= self.segment_count(base_expanded):
            return pts

        p1, p2 = self.segment_endpoints(seg_idx, base_expanded)
        is_h = self._seg_is_horizontal(p1, p2)

        # Indices of the two endpoints of the dragged segment
        ia = seg_idx
        ib = (seg_idx + 1) % n

        if is_h is True:
            # Horizontal segment -- move it vertically
            dy = delta.y()
            pts[ia] = QPointF(pts[ia].x(), base_expanded[ia].y() + dy)
            pts[ib] = QPointF(pts[ib].x(), base_expanded[ib].y() + dy)
            # Stretch adjacent vertical segments: the point before ia and
            # the point after ib keep their positions, but ia/ib have new Y.
            # The segments (ia-1 -> ia) and (ib -> ib+1) naturally adjust
            # because we only moved ia and ib.  However, if the adjacent
            # segment is ALSO horizontal (e.g. at the port endpoints), we
            # need to adjust the connecting point's Y to maintain an
            # orthogonal connection.
            # -- previous neighbour --
            if self._closed or ia > 0:
                pi = (ia - 1) % n
                prev = base_expanded[pi]
                prev_orient = segment_orientation(prev, base_expanded[ia])
                if prev_orient == "h":
                    pts[pi] = QPointF(prev.x(), base_expanded[ia].y() + dy)
            # -- next neighbour --
            if self._closed or ib < n - 1:
                ni = (ib + 1) % n
                nxt = base_expanded[ni]
                nxt_orient = segment_orientation(base_expanded[ib], nxt)
                if nxt_orient == "h":
                    pts[ni] = QPointF(nxt.x(), base_expanded[ib].y() + dy)

        elif is_h is False:
            # Vertical segment -- move it horizontally
            dx = delta.x()
            pts[ia] = QPointF(base_expanded[ia].x() + dx, pts[ia].y())
            pts[ib] = QPointF(base_expanded[ib].x() + dx, pts[ib].y())
            if self._closed or ia > 0:
                pi = (ia - 1) % n
                prev = base_expanded[pi]
                prev_orient = segment_orientation(prev, base_expanded[ia])
                if prev_orient == "v":
                    pts[pi] = QPointF(base_expanded[ia].x() + dx, prev.y())
            if self._closed or ib < n - 1:
                ni = (ib + 1) % n
                nxt = base_expanded[ni]
                nxt_orient = segment_orientation(base_expanded[ib], nxt)
                if nxt_orient == "v":
                    pts[ni] = QPointF(base_expanded[ib].x() + dx, nxt.y())

        else:
            # Diagonal -- free drag (both components)
            pts[ia] = QPointF(
                base_expanded[ia].x() + delta.x(),
                base_expanded[ia].y() + delta.y(),
            )
            pts[ib] = QPointF(
                base_expanded[ib].x() + delta.x(),
                base_expanded[ib].y() + delta.y(),
            )

        # Closed polygons: all points are waypoints, no port clamping needed.
        if self._closed:
            return pts

        # Clamp: never move the port endpoints (first / last point) —
        # unless the endpoint is a JunctionItem (free anchor), which should
        # follow the segment drag.
        from diagrammer.items.junction_item import JunctionItem
        src_comp = self._source_port.component if self._source_port else None
        tgt_comp = self._target_port.component if self._target_port else None
        if not isinstance(src_comp, JunctionItem):
            pts[0] = QPointF(base_expanded[0])
        if not isinstance(tgt_comp, JunctionItem):
            pts[-1] = QPointF(base_expanded[-1])
        return pts

    def endpoint_junctions(self) -> list:
        """This wire's ``JunctionItem`` endpoints, source before target.

        A junction endpoint is a free anchor: a segment drag carries it
        along with the route instead of clamping it. The drag session
        needs them so it can snapshot their positions for undo.
        """
        from diagrammer.items.junction_item import JunctionItem

        out = []
        for port in (self._source_port, self._target_port):
            comp = port.component if port else None
            if isinstance(comp, JunctionItem):
                out.append(comp)
        return out

    def reshape_from_segment(
        self, seg_idx: int, delta: QPointF, base_expanded: list[QPointF],
    ) -> None:
        """Drag segment *seg_idx* by *delta*, from the *base_expanded* snapshot.

        One idempotent step of a segment drag: always computed from the
        snapshot, never from the wire's current shape, so the same delta
        twice is the same result. ``DragSession`` drives this through
        ``SegmentReshape``.

        Junction endpoints are placed before ``_adopt_route``, which
        re-derives the route from the ports' *current* positions — move
        them after and the adopted shape is one frame stale.
        """
        from diagrammer.items.junction_item import JunctionItem

        route = self._apply_segment_drag(seg_idx, delta, base_expanded)
        if route:
            src_comp = self._source_port.component if self._source_port else None
            if isinstance(src_comp, JunctionItem):
                src_comp.setPos(route[0])
            tgt_comp = self._target_port.component if self._target_port else None
            if isinstance(tgt_comp, JunctionItem):
                tgt_comp.setPos(route[-1])
        self._adopt_route(route)

    # =====================================================================
    # The wire's own drag — one DragSession, like every other
    # =====================================================================

    def _grid_snap(self) -> tuple[float, bool]:
        """``(spacing, enabled)`` for the view showing this wire."""
        scene = self.scene()
        views = scene.views() if scene is not None else []
        if not views:
            return 20.0, False
        view = views[0]
        return (getattr(view, "grid_spacing", 20.0),
                bool(getattr(view, "_snap_enabled", True)))

    def _begin_wire_drag(
        self, *, anchor: QPointF, scene_pos: QPointF, label: str,
        waypoints=None, segment: int | None = None,
    ) -> None:
        """Start a ``DragSession`` for this wire's own reshape gesture.

        *waypoints* drives those waypoint indices by the delta; *segment*
        reshapes the whole route from one dragged segment. *anchor* is
        the point the grid snap lands — the grabbed handle, or the
        dragged segment's corner — so an off-grid wire is pulled *onto*
        the grid by the drag instead of sliding in rigid grid-sized steps
        forever. That used to be three different rules in three
        branches, which is why a run could refuse to straighten.
        """
        from diagrammer.canvas.closure import Closure
        from diagrammer.canvas.drag import DragSession, SegmentReshape

        scene = self.scene()
        if scene is None or not hasattr(scene, "undo_stack"):
            return
        self._drag = DragSession(
            scene, Closure(),
            waypoint_selection=({self.instance_id: set(waypoints)}
                                if waypoints else None),
            wires_by_id={self.instance_id: self},
            reshape=(SegmentReshape(self, segment)
                     if segment is not None else None),
        )
        self._drag_start_pos = QPointF(scene_pos)
        self._drag_anchor = QPointF(anchor)
        self._drag_label = label

    def begin_waypoint_drag(self, index: int, scene_pos: QPointF | None = None) -> None:
        """Start dragging waypoint *index*, with any others the user selected."""
        if not (0 <= index < len(self._waypoints)):
            return
        idxs = (set(self._selected_waypoints)
                if index in self._selected_waypoints else set())
        idxs.add(index)
        anchor = QPointF(self._waypoints[index])
        self._begin_wire_drag(
            anchor=anchor, scene_pos=anchor if scene_pos is None else scene_pos,
            label="Move waypoints", waypoints=idxs,
        )

    def begin_segment_drag(self, seg_idx: int, scene_pos: QPointF | None = None) -> None:
        """Start dragging segment *seg_idx* of the expanded route."""
        pts = self._expanded
        if seg_idx < 0 or seg_idx >= self.segment_count():
            return
        anchor = QPointF(pts[seg_idx])
        self._begin_wire_drag(
            anchor=anchor, scene_pos=anchor if scene_pos is None else scene_pos,
            label="Drag segment", segment=seg_idx,
        )

    def _advance_wire_drag(self, mouse: QPointF) -> None:
        """Apply the gesture for the cursor at *mouse*. Idempotent."""
        from diagrammer.canvas.drag import delta_landing_on_grid

        if self._drag is None or self._drag_start_pos is None:
            return
        raw = mouse - self._drag_start_pos
        spacing, enabled = self._grid_snap()
        self._drag.move_to(delta_landing_on_grid(
            self._drag_anchor, raw, spacing, enabled=enabled))

    def _end_wire_drag(self) -> bool:
        """Commit the gesture as one undo macro. False if nothing moved."""
        drag, label = self._drag, self._drag_label
        self._drag = None
        self._drag_start_pos = None
        self._drag_anchor = None
        if drag is None:
            return False
        return drag.commit(label)

    def _cancel_wire_drag(self) -> None:
        """Abandon the gesture without touching the undo stack."""
        if self._drag is not None:
            self._drag.finish()
        self._drag = None
        self._drag_start_pos = None
        self._drag_anchor = None

    # =====================================================================
    # Mouse interaction
    # =====================================================================

    def _stretch_handle_under(self, scene_pos: QPointF):  # noqa: ANN202
        """Resize cursor of a selected component's stretch handle at
        *scene_pos*, or None when there is no handle there."""
        scene = self.scene()
        if scene is None:
            return None
        from diagrammer.items.component_item import ComponentItem
        for it in scene.items(scene_pos):
            if isinstance(it, ComponentItem):
                cursor = it.stretch_handle_cursor(scene_pos)
                if cursor is not None:
                    return cursor
        return None

    def mousePressEvent(self, event) -> None:  # noqa: ANN001
        # A selected component's stretch handle outranks the wire. Wires
        # stack above components and end on ports, and an inline part's
        # handles sit on its ports, so without this a wired part (a port,
        # a resistor wired at both ends) could never be stretched: the
        # press landed here and the view dragged the part instead.
        # Ignoring the press lets Qt hand it to the component below.
        if (event.button() == Qt.MouseButton.LeftButton
                and self._stretch_handle_under(event.scenePos()) is not None):
            event.ignore()
            return
        # Don't allow individual wire manipulation when in a group
        if self._group_id:
            super().mousePressEvent(event)
            return
        # Arm handles of a selected curve: drag one along its tangent.
        if (event.button() == Qt.MouseButton.LeftButton and self.is_curve
                and not (event.modifiers() & (Qt.KeyboardModifier.ShiftModifier
                                              | Qt.KeyboardModifier.ControlModifier))):
            ai = self._find_arm_at(event.scenePos())
            if ai is not None:
                self._dragging_arm = ai
                self._drag_start_arms = self._curve_arms
                self._drag_start_pos = QPointF(event.scenePos())
                event.accept()
                return
        # Direction arrows respond regardless of selection state (they are
        # always visible, unlike waypoint handles). Waypoint handles win
        # ties on a selected wire — a large arrow's pick radius can
        # otherwise cover a handle and make it ungrabbable.
        if event.button() == Qt.MouseButton.LeftButton and self._arrows:
            mods = event.modifiers()
            shift = bool(mods & Qt.KeyboardModifier.ShiftModifier)
            ctrl = bool(mods & Qt.KeyboardModifier.ControlModifier)
            alt = bool(mods & Qt.KeyboardModifier.AltModifier)
            pos = event.scenePos()
            waypoint_wins = (self.isSelected()
                             and self._find_waypoint_at(pos) is not None)
            ai = None if waypoint_wins else self._find_arrow_at(pos)
            if ai is not None:
                if ctrl and shift:
                    # Deletion parity with Ctrl+Shift+click on waypoints
                    self._delete_arrow(ai)
                    event.accept()
                    return
                if not (ctrl or shift or alt):
                    # Plain press → begin dragging the arrow along the wire.
                    # Keep the click-selects-the-wire invariant intact.
                    if not self.isSelected():
                        scene = self.scene()
                        if scene is not None:
                            scene.clearSelection()
                        self.setSelected(True)
                    self._dragging_arrow = ai
                    self._drag_start_arrows = self.arrows
                    self._drag_start_pos = QPointF(pos)
                    event.accept()
                    return
        if event.button() == Qt.MouseButton.LeftButton and self.isSelected():
            pos = event.scenePos()
            shift = bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier)
            ctrl = bool(event.modifiers() & Qt.KeyboardModifier.ControlModifier)

            wi = self._find_waypoint_at(pos)

            # Heal before a gesture that works on segments rather than
            # handles. A wire loaded from an older file (or shaped before
            # pruning existed) can carry waypoints that sit mid-run and
            # split one draggable segment into several, which is what
            # makes a run refuse to straighten onto the grid. Skipped
            # when a handle is under the cursor: the user is reaching for
            # a specific waypoint, and the prune would renumber the rest.
            if wi is None and not self.is_curve and self.simplify_waypoints():
                self.update_route()

            # Ctrl+Shift+click on waypoint → delete it
            if wi is not None and ctrl and shift:
                self._delete_waypoint(wi)
                event.accept()
                return

            # Ctrl+click on segment → insert a new waypoint
            if wi is None and ctrl and not shift:
                self._insert_waypoint_at(pos)
                event.accept()
                return

            # Shift+click on waypoint → toggle its selection
            if wi is not None and shift:
                if wi in self._selected_waypoints:
                    self._selected_waypoints.discard(wi)
                else:
                    self._selected_waypoints.add(wi)
                self.update()
                event.accept()
                return

            # Click on a waypoint → drag it, with any others selected
            if wi is not None:
                if wi not in self._selected_waypoints:
                    if not shift:
                        self._selected_waypoints.clear()
                    self._selected_waypoints.add(wi)
                    self.update()
                self.begin_waypoint_drag(wi, pos)
                event.accept()
                return

            # Click on empty space within the connection → clear waypoint selection
            if not shift:
                self._selected_waypoints.clear()
                self.update()

            # Segment drag (not on a curve: its "segments" are samples)
            si = None if self.is_curve else self._find_segment_at(pos)
            if si is not None:
                self.begin_segment_drag(si, pos)
                event.accept()
                return

        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:  # noqa: ANN001
        pos = event.scenePos()

        # --- Arm-handle drag (curved wires) ---
        if self._dragging_arm is not None:
            self._set_arm(self._dragging_arm,
                          self._arm_for(self._dragging_arm, pos))
            self.update()
            event.accept()
            return

        # --- Direction-arrow drag (constrained to the wire path) ---
        if self._dragging_arrow is not None:
            # Ignore sub-threshold jitter so a sloppy click (or the first
            # click of a double-click) doesn't commit a spurious move.
            if (self._drag_start_pos is not None
                    and point_distance(pos, self._drag_start_pos)
                    < self._pick_tolerance(4.0)
                    and self.arrows == self._drag_start_arrows):
                event.accept()
                return
            if 0 <= self._dragging_arrow < len(self._arrows) and len(self._expanded) >= 2:
                t, _proj, _dist = fraction_at_point(self._expanded, pos)
                self._arrows[self._dragging_arrow].t = t
                if self._cable is not None:
                    self.rebuild_path()   # a break cuts the body
                self.update()
            event.accept()
            return

        # --- Waypoint or segment drag (one session, snapped to grid) ---
        if self._drag is not None:
            self._advance_wire_drag(pos)
            self.update()
            event.accept()
            return

        super().mouseMoveEvent(event)

    def hoverEnterEvent(self, event) -> None:  # noqa: ANN001
        if not self._group_id:
            self._hovered = True
            self.update()
        super().hoverEnterEvent(event)

    def hoverMoveEvent(self, event) -> None:  # noqa: ANN001
        """Highlight the segment under the cursor and show what a drag would do."""
        if self._group_id:
            super().hoverMoveEvent(event)
            return
        pos = event.scenePos()
        seg: int | None = None
        # Same precedence as mousePressEvent: a selected component's
        # stretch handle under the wire's end outranks the wire, and on
        # a selected wire a waypoint handle outranks an arrow.
        cursor = self._stretch_handle_under(pos)
        waypoint_wins = (self.isSelected()
                         and self._find_waypoint_at(pos) is not None)
        if cursor is not None:
            pass
        elif self._arrows and not waypoint_wins and self._find_arrow_at(pos) is not None:
            cursor = Qt.CursorShape.PointingHandCursor
        elif self.isSelected():
            # Segment drag / waypoint drag only work on a selected wire —
            # advertise them with directional cursors.
            if (self._find_waypoint_at(pos) is not None
                    or self._find_arm_at(pos) is not None):
                cursor = Qt.CursorShape.SizeAllCursor
            elif self.is_curve:
                pass
            else:
                seg = self._find_segment_at(pos)
                if seg is not None:
                    pts = self._expanded
                    is_h = self._seg_is_horizontal(
                        pts[seg], pts[(seg + 1) % len(pts)]
                    )
                    if is_h is True:
                        cursor = Qt.CursorShape.SizeVerCursor
                    elif is_h is False:
                        cursor = Qt.CursorShape.SizeHorCursor
                    else:
                        cursor = Qt.CursorShape.SizeAllCursor
        if cursor is not None:
            self.setCursor(cursor)
        else:
            self.unsetCursor()
        if seg != self._hover_segment:
            self._hover_segment = seg
            self.update()
        super().hoverMoveEvent(event)

    def hoverLeaveEvent(self, event) -> None:  # noqa: ANN001
        if self._hovered or self._hover_segment is not None:
            self._hovered = False
            self._hover_segment = None
            self.update()
        self.unsetCursor()
        super().hoverLeaveEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # noqa: ANN001
        if self._dragging_arm is not None:
            old = self._drag_start_arms
            self._dragging_arm = None
            self._drag_start_arms = None
            self._drag_start_pos = None
            if old is not None and old != self._curve_arms:
                self._push_arms_change(old, self._curve_arms)
            event.accept()
            return
        if self._dragging_arrow is not None:
            old = self._drag_start_arrows
            self._dragging_arrow = None
            self._drag_start_arrows = None
            self._drag_start_pos = None
            new = self.arrows
            if old is not None and new != old:
                # State is already live; record the change for undo/redo.
                self._push_arrows_change(old, new)
            event.accept()
            return
        if self._drag is not None:
            # The session heals the route, diffs the scene and pushes one
            # macro — waypoint edits and any junction the drag carried.
            self._end_wire_drag()
            self.update()
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def contextMenuEvent(self, event) -> None:  # noqa: ANN001
        """Right-click on a waypoint handle → context menu with Delete Waypoint."""
        if not self.isSelected():
            super().contextMenuEvent(event)
            return

        pos = event.scenePos()
        wi = self._find_waypoint_at(pos)
        if wi is not None:
            from PySide6.QtWidgets import QMenu
            menu = QMenu()
            delete_act = menu.addAction(f"Delete Waypoint {wi + 1}")
            action = menu.exec(event.screenPos())
            if action is delete_act:
                self._delete_waypoint(wi)
            event.accept()
            return
        super().contextMenuEvent(event)

    def _delete_waypoint(self, index: int) -> None:
        """Remove the waypoint at the given index and rebuild the route (undoable)."""
        if not (0 <= index < len(self._waypoints)):
            return

        old_wps = [QPointF(w) for w in self._waypoints]
        new_wps = [QPointF(w) for i, w in enumerate(old_wps) if i != index]

        # The endpoints stay where they are; the router closes the gap.
        # (A junction endpoint used to be towed to the next bend because
        # its handle *was* the deleted waypoint; it is its own item now.)
        junction = None
        junction_new_pos = None

        scene = self.scene()
        undo_stack = getattr(scene, 'undo_stack', None) if scene else None

        def _apply_junction_move():
            if junction is not None:
                junction.setPos(junction_new_pos)

        if undo_stack is None:
            # No undo stack (e.g. detached item) — mutate directly.
            _apply_junction_move()
            self._set_waypoints_from_scene(new_wps)
            self.update_route()
            return

        from diagrammer.commands.add_command import MoveComponentCommand
        from diagrammer.commands.connect_command import EditWaypointsCommand

        junction_old_pos = QPointF(junction.pos()) if junction is not None else None
        has_junction_move = (junction is not None
                             and junction_new_pos != junction_old_pos)

        # Apply the changes live, then record them. Same push order as the
        # waypoint-drag release (EditWaypoints first, then the junction
        # move) so undo/redo restore in the correct sequence.
        _apply_junction_move()
        self._set_waypoints_from_scene(new_wps)
        self.update_route()

        if has_junction_move:
            undo_stack.beginMacro("Delete waypoint")
        undo_stack.push(EditWaypointsCommand(self, old_wps, new_wps))
        if has_junction_move:
            undo_stack.push(
                MoveComponentCommand(junction, junction_old_pos,
                                     QPointF(junction_new_pos)))
            undo_stack.endMacro()

    def _insert_waypoint_at(self, pos: QPointF) -> None:
        """Insert a new waypoint at the closest point on the route to pos (Ctrl+Click)."""
        pts = self._expanded
        best_dist = float("inf")
        best_idx = 0
        best_proj = pos

        for i in range(len(pts) - 1):
            proj, dist = closest_point_on_segment(pos, pts[i], pts[i + 1])
            if dist < best_dist:
                best_dist = dist
                best_idx = i
                best_proj = proj

        if best_dist < self._pick_tolerance(HIT_TOLERANCE * 3):
            kps = self._key_points()
            kp_exp_indices = self._key_point_expanded_indices(kps)
            insert_wp_idx = self._wp_insert_index_for_expanded_segment(
                best_idx, kp_exp_indices
            )
            self._waypoints.insert(insert_wp_idx, self._snap_to_grid(best_proj))
            # A waypoint dropped onto a segment is collinear by
            # construction. Select it so the pruning pass leaves it be
            # until the user has actually moved it somewhere.
            self._selected_waypoints = {
                (i + 1 if i >= insert_wp_idx else i)
                for i in self._selected_waypoints
            }
            self._selected_waypoints.add(insert_wp_idx)
            self.update_route()

    def mouseDoubleClickEvent(self, event) -> None:  # noqa: ANN001
        """Double-click on a connection segment → select all waypoints for group drag."""
        if self._group_id:
            super().mouseDoubleClickEvent(event)
            return
        # (Double-click on a direction arrow is handled at the view level —
        # DiagramView.mouseDoubleClickEvent flips it before items see the
        # event, alongside the hop-cycle and trace-mode double-clicks.)
        if event.button() == Qt.MouseButton.LeftButton and self.is_curve:
            ai = self._find_arm_at(event.scenePos())
            if ai is not None:
                # Back to the automatic reach.
                self._dragging_arm = None
                if self._curve_arms[ai] is not None:
                    new = list(self._curve_arms)
                    new[ai] = None
                    self._push_arms_change(self._curve_arms, tuple(new))
                event.accept()
                return
        if event.button() == Qt.MouseButton.LeftButton and self.isSelected():
            pos = event.scenePos()
            # Only select-all when double-clicking a segment, not a waypoint
            wi = self._find_waypoint_at(pos)
            if wi is None and self._waypoints:
                # Cancel any drag that the first click may have started
                self._cancel_wire_drag()
                # Select all waypoints
                self._selected_waypoints = set(range(len(self._waypoints)))
                self.update()
                event.accept()
                return
        super().mouseDoubleClickEvent(event)

    # -- Helpers for double-click insertion --------------------------------

    def _key_point_expanded_indices(
        self, kps: list[QPointF] | None = None
    ) -> list[int]:
        """Return for each key-point the index in ``_expanded`` where it appears.

        Found by scanning the live expanded route rather than by
        re-adding up segment lengths. The route the user clicked on is
        not simply the concatenation of ``_expand_route`` calls: it also
        carries lead-approach stubs outside the ports and has coincident
        points collapsed. Predicting the offsets instead of looking them
        up put the index off by one wherever either applied, which sent
        a Ctrl+click insertion into the wrong slot in ``_waypoints``.
        """
        if kps is None:
            kps = self._key_points()
        exp = self._expanded
        if not exp:
            return list(range(len(kps)))

        indices: list[int] = []
        cursor = 0
        for kp in kps:
            found = next(
                (i for i in range(cursor, len(exp))
                 if point_distance(exp[i], kp) < 0.5),
                None,
            )
            if found is None:
                found = min(cursor, len(exp) - 1)
            indices.append(found)
            cursor = found
        return indices

    def _wp_insert_index_for_expanded_segment(
        self, exp_seg_idx: int, kp_exp_indices: list[int]
    ) -> int:
        """Determine the waypoint-list insertion index for a click on
        expanded segment *exp_seg_idx*.

        ``kp_exp_indices[k]`` gives the expanded index of key-point *k*.
        Key-point 0 is the source port; key-points 1..N-2 are the waypoints;
        key-point N-1 is the target port.

        The new waypoint should be inserted into ``_waypoints`` at the
        position corresponding to the key-point span that contains the
        clicked segment.
        """
        # Find which key-point span the segment falls in.
        # Span *k* covers expanded indices [kp_exp_indices[k] .. kp_exp_indices[k+1]).
        for k in range(len(kp_exp_indices) - 1):
            if exp_seg_idx < kp_exp_indices[k + 1]:
                # The segment is in span k (between key-point k and k+1).
                # In _waypoints, key-point 0 = source port (not a waypoint),
                # key-point 1 = _waypoints[0], etc.  So inserting after
                # key-point k means inserting at waypoint index k.
                return k
        # Fallback: append
        return len(self._waypoints)
