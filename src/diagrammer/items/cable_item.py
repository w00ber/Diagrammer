"""Routable cables: a coax or a twisted pair that routes like a wire.

A cable is a wire with a body. ``CableItem`` subclasses ``ConnectionItem``,
so it keeps the router, waypoints, segment drags, curved routing and the one
``DragSession``; only what it *paints* and how it is hit change, both from
the renderer in ``items/cable_render.py``.

Its two ends are ``CableEndItem`` anchors. They subclass ``JunctionItem``,
so selection, dragging, rubber bands, deletion and the movable closure treat
them as they treat a wire's free end. Unlike a junction, an end is never
merged with another wire, never extended, and never gets a tee: the scene
asks :func:`is_cable_end` / ``ConnectionItem.is_cable`` before doing any of
that. Each end holds

* ``port`` ("center"): what the cable itself is routed to. Hidden, and never
  offered as a wiring target.
* its *attach* ports, where wires and parts connect: "pin" on a coax end,
  "a" and "b" on a twisted-pair end. The cable places them from its own
  geometry every time it reroutes (``_frame_ends``), so a twisted pair's
  two ports stay square to its end and a wire on them follows.

A coax end's anchor sits on its port, the tip of the centre pin (face) or of
the short lead (back), as on COAX1_MED; the body starts that far in. Breaks
("..." marks) reuse the wire's direction-arrow list: placed, dragged,
deleted and saved exactly as arrows are, drawn as breaks.

Design: the doc "Routable coax and twisted pair: design".
"""

from __future__ import annotations

import itertools
import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QGraphicsItem

from diagrammer.items import cable_render as cr
from diagrammer.items.connection_item import (
    ROUTE_CURVE,
    SEGMENT_HOVER_COLOR,
    SELECTION_HALO_COLOR,
    ConnectionItem,
)
from diagrammer.items.junction_item import JunctionItem
from diagrammer.items.port_item import PortItem
from diagrammer.models.component_def import PortDef

COAX = "coax"
TWISTED_PAIR = "twisted_pair"
CABLE_KINDS = (COAX, TWISTED_PAIR)

#: Renderer spec per (kind, spec key). The spec key comes from the library
#: entry's ``data-cable-spec``: one per presentation of Circuits.
SPECS: dict[tuple[str, str], object] = {
    (COAX, "paper"): cr.PAPER_COAX,
    (TWISTED_PAIR, "paper"): cr.PAPER_TWISTED_PAIR,
    (COAX, "slides"): cr.SLIDES_COAX,
    (TWISTED_PAIR, "slides"): cr.SLIDES_TWISTED_PAIR,
    (COAX, "lab"): cr.LAB_COAX,
    (TWISTED_PAIR, "lab"): cr.LAB_TWISTED_PAIR,
}

#: Length of a freshly placed cable, scene units (on the 20 pt grid).
DEFAULT_LENGTH = 120.0

#: Attach-port names per kind.
ATTACH_PORTS = {COAX: ("pin",), TWISTED_PAIR: ("a", "b")}

#: Extra halo around a selected or hovered cable.
HALO = 6.0


def is_cable_end(item) -> bool:
    return bool(getattr(item, "is_cable_end", False))


def is_cable(item) -> bool:
    return bool(getattr(item, "is_cable", False))


def spec_for(kind: str, spec_key: str):
    return SPECS.get((kind, spec_key)) or SPECS[(kind, "paper")]


def default_radius(kind: str, spec_key: str) -> float:
    """The bend radius a new cable gets: the user's default for this cable
    type if they set one (Properties > Use as default), else the spec's."""
    from diagrammer.panels.settings_dialog import app_settings
    saved = getattr(app_settings, "cable_bend_radius", {}) or {}
    value = saved.get(f"{kind}/{spec_key}")
    if isinstance(value, (int, float)) and value >= 0:
        return float(value)
    return spec_for(kind, spec_key).default_radius


# ---------------------------------------------------------------------------
# Polyline helpers
# ---------------------------------------------------------------------------

def _seg_len(a: QPointF, b: QPointF) -> float:
    return math.hypot(b.x() - a.x(), b.y() - a.y())


def trim_polyline(points: list[QPointF], start: float, end: float) -> list[QPointF]:
    """*points* with *start* of arclength cut from its start and *end* from
    its end. Never trims past the middle: a cable shorter than its two caps
    keeps a stub at its midpoint."""
    pts = [QPointF(p) for p in points]
    if len(pts) < 2:
        return pts
    total = sum(_seg_len(a, b) for a, b in itertools.pairwise(pts))
    if total <= 1e-9:
        return pts
    if start + end > total - 1e-3:
        scale = max(total - 1e-3, 0.0) / max(start + end, 1e-9)
        start, end = start * scale, end * scale

    def cut_front(ps: list[QPointF], d: float) -> list[QPointF]:
        while d > 0 and len(ps) >= 2:
            seg = _seg_len(ps[0], ps[1])
            if seg <= d:
                d -= seg
                ps = ps[1:]
                continue
            f = d / seg
            ps = [QPointF(ps[0].x() + (ps[1].x() - ps[0].x()) * f,
                          ps[0].y() + (ps[1].y() - ps[0].y()) * f)] + ps[1:]
            break
        return ps

    pts = cut_front(pts, start)
    pts = list(reversed(cut_front(list(reversed(pts)), end)))
    return pts


# ---------------------------------------------------------------------------
# Cable ends
# ---------------------------------------------------------------------------

class CableEndItem(JunctionItem):
    """One end of a routable cable: the anchor it routes to, and the ports
    wires connect to."""

    is_cable_end = True

    def __init__(self, kind: str = COAX, instance_id: str | None = None,
                 parent: QGraphicsItem | None = None) -> None:
        super().__init__(instance_id=instance_id, parent=parent)
        if kind not in CABLE_KINDS:
            kind = COAX
        self._kind = kind
        # The cable's own anchor: never a click or wiring target.
        self._port.setVisible(False)
        self._port.setAcceptedMouseButtons(Qt.MouseButton.NoButton)
        self._attach: dict[str, PortItem] = {}
        for name in ATTACH_PORTS[kind]:
            port = PortItem(PortDef(name=name, x=0.0, y=0.0), parent=self)
            self._attach[name] = port
        self._cable_hovered = False

    @property
    def kind(self) -> str:
        return self._kind

    @property
    def cable(self):
        scene = self.scene()
        if scene is None or not hasattr(scene, "connections_on_port"):
            return None
        for conn in scene.connections_on_port(self._port):
            if is_cable(conn):
                return conn
        return None

    @property
    def attach_ports(self) -> list[PortItem]:
        return list(self._attach.values())

    @property
    def ports(self) -> list[PortItem]:
        return [self._port, *self._attach.values()]

    def port_by_name(self, name: str) -> PortItem | None:
        if name == self._port.port_name:
            return self._port
        return self._attach.get(name)

    def set_frame(self, outward: tuple[float, float],
                  positions: dict[str, QPointF]) -> list[PortItem]:
        """Place the attach ports (scene positions) and point their lead
        direction *outward*. Returns the ports that moved."""
        moved = []
        for name, port in self._attach.items():
            scene_pos = positions.get(name)
            if scene_pos is None:
                continue
            local = self.mapFromScene(scene_pos)
            if (abs(local.x() - port.pos().x()) > 1e-6
                    or abs(local.y() - port.pos().y()) > 1e-6):
                port.setPos(local)
                moved.append(port)
            port.port_def.approach_dx = outward[0]
            port.port_def.approach_dy = outward[1]
        self.prepareGeometryChange()
        return moved

    # -- Ports show while the end, or its cable, is hovered or selected --

    def refresh_port_visibility(self) -> None:
        cable = self.cable
        show = (self._hovered or self.isSelected() or self._cable_hovered
                or (cable is not None and cable.isSelected()))
        for port in self._attach.values():
            port.setVisible(show)

    def set_cable_hovered(self, hovered: bool) -> None:
        self._cable_hovered = hovered
        self.refresh_port_visibility()

    def hoverEnterEvent(self, event) -> None:
        super().hoverEnterEvent(event)
        self.refresh_port_visibility()

    def hoverLeaveEvent(self, event) -> None:
        super().hoverLeaveEvent(event)
        self.refresh_port_visibility()

    def itemChange(self, change, value):
        if change == QGraphicsItem.GraphicsItemChange.ItemSelectedHasChanged:
            self.refresh_port_visibility()
        return super().itemChange(change, value)

    # -- Geometry and paint --

    def boundingRect(self) -> QRectF:
        rect = super().boundingRect()
        for port in self._attach.values():
            p = port.pos()
            rect = rect.united(QRectF(p.x() - 8, p.y() - 8, 16, 16))
        return rect

    def shape(self) -> QPainterPath:
        path = super().shape()
        for port in self._attach.values():
            p = port.pos()
            path.addEllipse(p, 6.0, 6.0)
        return path

    @property
    def end_marker(self) -> str:
        return "none"

    @end_marker.setter
    def end_marker(self, value: str) -> None:
        # A cable end draws its own cap; it takes no end dot.
        self._end_marker = "none"

    def _dot_connections(self) -> list:
        return []

    def paint(self, painter, option, widget=None) -> None:
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        if self.isSelected() or self._hovered:
            self._paint_handle(painter, 0.0)


# ---------------------------------------------------------------------------
# The cable
# ---------------------------------------------------------------------------

class CableItem(ConnectionItem):
    """A coax or twisted pair routed between two ``CableEndItem``s."""

    is_cable = True

    def __init__(self, source_end: CableEndItem, target_end: CableEndItem,
                 kind: str = COAX, spec_key: str = "paper",
                 instance_id: str | None = None) -> None:
        self._kind = kind if kind in CABLE_KINDS else COAX
        self._spec_key = spec_key
        self._ends: tuple[str, str] = (cr.END_BACK, cr.END_FACE)
        self._geo = None
        self._halo = QPainterPath()
        self._centre = QPainterPath()
        super().__init__(source_end.port, target_end.port, instance_id=instance_id)
        self._corner_radius = default_radius(self._kind, self._spec_key)
        self._line_width = 1.0
        self.setAcceptHoverEvents(True)

    # -- Identity --

    @property
    def kind(self) -> str:
        return self._kind

    @property
    def spec_key(self) -> str:
        return self._spec_key

    @property
    def spec(self):
        return spec_for(self._kind, self._spec_key)

    @property
    def source_end(self) -> CableEndItem:
        return self._source_port.component

    @property
    def target_end(self) -> CableEndItem:
        return self._target_port.component

    @property
    def ends(self) -> tuple[str, str]:
        """Coax end styles at (source, target): face, back or cut."""
        return self._ends

    @ends.setter
    def ends(self, value) -> None:
        a, b = tuple(value)
        if a not in cr.COAX_END_STYLES or b not in cr.COAX_END_STYLES:
            raise ValueError(f"bad coax ends {value!r}")
        self._ends = (a, b)
        self.update_route()

    def swapped_ends(self) -> tuple[str, str]:
        return (self._ends[1], self._ends[0])

    # -- Routing: a cable has no lead stubs and never hops --

    def _painted_points(self) -> list[QPointF]:
        return list(self._expanded)

    def _compute_hops(self) -> list:
        return []

    def _insets(self) -> tuple[float, float]:
        """How far in from each anchor the body starts (coax caps)."""
        if self._kind != COAX:
            return (0.0, 0.0)
        spec = self.spec

        def inset(style: str) -> float:
            if style == cr.END_FACE:
                return spec.pin
            if style == cr.END_BACK:
                return spec.cap_rx + spec.back_port
            return 0.0
        return inset(self._ends[0]), inset(self._ends[1])

    def centre_path(self) -> QPainterPath:
        """The path the renderer draws around: the route, trimmed by the
        end caps and filleted with true arcs (or the curve, when curved)."""
        start, end = self._insets()
        if self._routing_mode == ROUTE_CURVE and not self._closed:
            from diagrammer.utils.geometry import curve_path
            curve = curve_path(self._curve_pieces())
            smp = cr.sample_path(curve, 1.0)
            pts = [smp.point(i) for i in range(len(smp))]
            return cr.filleted_path(trim_polyline(pts, start, end), 0)
        pts = trim_polyline(self._expanded, start, end)
        return cr.filleted_path(pts, self._corner_radius)

    def _break_fractions(self, centre: QPainterPath) -> tuple[float, ...]:
        """Breaks are stored like arrows, as fractions of the routed
        polyline; the renderer wants fractions of the centre path. Map each
        through the nearest point of the centre path."""
        if not self._arrows or len(self._expanded) < 2:
            return ()
        from diagrammer.utils.geometry import point_at_fraction
        smp = cr.sample_path(centre, 2.0)
        if smp.length <= 0:
            return ()
        out = []
        for a in self._arrows:
            p, _t = point_at_fraction(self._expanded, a.t)
            best = min(range(len(smp)),
                       key=lambda i: (smp.x[i] - p.x()) ** 2 + (smp.y[i] - p.y()) ** 2)
            out.append(smp.s[best] / smp.length)
        return tuple(out)

    def rebuild_path(self) -> None:
        centre = self.centre_path()
        self._centre = centre
        breaks = self._break_fractions(centre)
        self.prepareGeometryChange()
        if self._kind == COAX:
            self._geo = cr.coax_geometry(centre, self.spec, ends=self._ends, breaks=breaks)
        else:
            self._geo = cr.twisted_pair_geometry(centre, self.spec, breaks=breaks)
        # The halo is painted as a wide stroke of the shape, never built with
        # a path boolean: united() on a long cable's shape could take
        # minutes, freezing (or on macOS crashing) a drag.
        self._halo = self._geo.shape
        self.setPath(centre)
        self._frame_ends()

    def _frame_ends(self) -> None:
        """Put each end's attach ports where the cable draws them, and
        reroute the wires on any port that moved."""
        geo = self._geo
        if geo is None or self._centre.length() <= 1e-6:
            return
        smp = cr.sample_path(self._centre, 1.0)
        last = len(smp) - 1
        outward = (
            (-smp.tx[0], -smp.ty[0]),
            (smp.tx[last], smp.ty[last]),
        )
        ports: list[PortItem] = []
        for idx, end in ((0, self.source_end), (1, self.target_end)):
            if not is_cable_end(end):
                continue
            if self._kind == COAX:
                positions = {"pin": end.port.scene_center()}
            else:
                pa, pb = geo.ports[idx]
                positions = {"a": pa, "b": pb}
            end.set_frame(outward[idx], positions)
            ports += end.attach_ports
        # Every attach port, not only those set_frame moved: a coax pin
        # rides on its end item, so a dragged end moves it without a frame
        # change, and its wire must follow all the same.
        scene = self.scene()
        if scene is not None and hasattr(scene, "connections_on_port"):
            for port in ports:
                for conn in scene.connections_on_port(port):
                    if conn is not self:
                        conn.update_route()

    # -- Breaks: the arrow list, drawn as breaks --

    def _draw_direction_arrows(self, painter: QPainter) -> None:
        return

    def _arrow_pick_radius(self, arrow) -> float:
        return 8.0

    def _max_arrow_extent(self) -> float:
        return 10.0

    @property
    def arrows(self):
        return ConnectionItem.arrows.fget(self)

    @arrows.setter
    def arrows(self, arrs) -> None:
        # Undo and load set the whole list: the breaks are part of the
        # drawing, so rebuild it (a wire only repaints its arrows).
        ConnectionItem.arrows.fset(self, arrs)
        self.rebuild_path()
        self.update()

    def add_break_at(self, scene_pos: QPointF) -> None:
        """Add a "..." break at *scene_pos* on the cable (undoable)."""
        self.add_arrow_at(scene_pos)

    def delete_break(self, index: int) -> None:
        self._delete_arrow(index)

    def _flip_arrow(self, index: int) -> None:
        return  # a break has no direction

    def _end_under(self, scene_pos: QPointF) -> bool:
        """Whether *scene_pos* is on one of this cable's ends (its anchor
        or an attach port), which sit on top of the cable's own body."""
        from diagrammer.items.junction_item import JUNCTION_PICK_RADIUS
        r = max(JUNCTION_PICK_RADIUS, self._pick_tolerance(6.0))
        for end in (self.source_end, self.target_end):
            if not is_cable_end(end):
                continue
            for port in end.ports:
                c = port.scene_center()
                if math.hypot(c.x() - scene_pos.x(), c.y() - scene_pos.y()) <= r:
                    return True
        return False

    def mousePressEvent(self, event) -> None:
        # An end outranks the body under it: let the press through to the
        # end (or its port), whatever the stacking order, so grabbing an
        # end drags the end instead of the cable's last segment.
        if (event.button() == Qt.MouseButton.LeftButton
                and self._end_under(event.scenePos())):
            event.ignore()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        dragging_break = self._dragging_arrow is not None
        super().mouseMoveEvent(event)
        if dragging_break:
            self.rebuild_path()

    # -- Paint and hit --

    def boundingRect(self) -> QRectF:
        rect = self._halo.boundingRect() if not self._halo.isEmpty() else self.path().boundingRect()
        return rect.adjusted(-HALO - 12, -HALO - 12, HALO + 12, HALO + 12)

    def shape(self) -> QPainterPath:
        if self._geo is None or self._geo.shape.isEmpty():
            return super().shape()
        return self._geo.shape

    def hoverEnterEvent(self, event) -> None:
        super().hoverEnterEvent(event)
        for end in (self.source_end, self.target_end):
            if is_cable_end(end):
                end.set_cable_hovered(True)

    def hoverLeaveEvent(self, event) -> None:
        super().hoverLeaveEvent(event)
        for end in (self.source_end, self.target_end):
            if is_cable_end(end):
                end.set_cable_hovered(False)

    def itemChange(self, change, value):
        if change == QGraphicsItem.GraphicsItemChange.ItemSelectedHasChanged:
            for end in (self.source_end, self.target_end):
                if is_cable_end(end):
                    end.refresh_port_visibility()
        return super().itemChange(change, value)

    def paint(self, painter, option, widget=None) -> None:
        if self._geo is None:
            return
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        selected = self.isSelected() and not self._group_id
        hovered = self._hovered and not self._group_id
        if selected or hovered:
            color = QColor(SELECTION_HALO_COLOR if selected else SEGMENT_HOVER_COLOR)
            painter.setPen(QPen(color, HALO * 2, Qt.PenStyle.SolidLine,
                                Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
            painter.setBrush(color)
            painter.drawPath(self._halo)
        if self._kind == COAX:
            cr.paint_coax(painter, self._geo, self.spec)
        else:
            cr.paint_twisted_pair(painter, self._geo, self.spec)
        if selected:
            self._paint_waypoint_handles(painter)
            self._paint_break_handles(painter)

    def _paint_break_handles(self, painter: QPainter) -> None:
        from diagrammer.utils.geometry import point_at_fraction
        painter.setPen(QPen(QColor(200, 80, 0), 1.2))
        painter.setBrush(QColor(255, 160, 0, 160))
        r = 4.0
        for a in self._arrows:
            p, _t = point_at_fraction(self._expanded, a.t)
            painter.drawPolygon([QPointF(p.x(), p.y() - r), QPointF(p.x() + r, p.y()),
                                 QPointF(p.x(), p.y() + r), QPointF(p.x() - r, p.y())])


def swap_cable_ends(scene, items) -> bool:
    """Swap the end styles of every coax among *items* (a cable, or either
    of its ends), as one undo step. Does nothing, and returns False, unless
    *items* holds only cables and cable ends: anything else selected means
    F is a mirror, not a swap."""
    items = list(items)
    if not items or not all(is_cable(i) or is_cable_end(i) for i in items):
        return False
    cables = []
    for it in items:
        cable = it if is_cable(it) else it.cable
        if cable is not None and cable not in cables:
            cables.append(cable)
    cables = [c for c in cables if c.kind == COAX and c.ends[0] != c.ends[1]]
    if not cables:
        return True
    from diagrammer.commands.style_command import ChangeStyleCommand
    stack = getattr(scene, "undo_stack", None)
    if stack is None:
        for c in cables:
            c.ends = c.swapped_ends()
        return True
    stack.beginMacro("Swap cable ends")
    for c in cables:
        stack.push(ChangeStyleCommand(c, "ends", c.ends, c.swapped_ends()))
    stack.endMacro()
    return True


def cable_from_def(comp_def, pos: QPointF, spacing: float | None = None):
    """The cable a library drop of *comp_def* (a ``data-cable`` entry) at
    *pos* makes: ``(source_end, target_end, cable)``, not yet on a scene.

    *pos* is where the symbol's origin would go, as for a part. The ends
    land on the symbol's first two ports; with a grid *spacing* the first
    one is snapped to the grid and the second keeps its offset, so the
    cable lands where the placement ghost showed it."""
    ports = list(getattr(comp_def, "ports", []) or [])
    if len(ports) >= 2:
        p0 = QPointF(ports[0].x, ports[0].y)
        p1 = QPointF(ports[1].x, ports[1].y)
    else:
        p0, p1 = QPointF(0.0, 0.0), QPointF(DEFAULT_LENGTH, 0.0)
    start = QPointF(pos.x() + p0.x(), pos.y() + p0.y())
    if spacing:
        from diagrammer.canvas.grid import snap_to_grid
        start = snap_to_grid(start, spacing)
    end = QPointF(start.x() + p1.x() - p0.x(), start.y() + p1.y() - p0.y())
    kind = comp_def.cable_kind if comp_def.cable_kind in CABLE_KINDS else COAX
    spec_key = getattr(comp_def, "cable_spec", "paper") or "paper"
    a = CableEndItem(kind)
    b = CableEndItem(kind)
    a.setPos(start)
    b.setPos(end)
    cable = CableItem(a, b, kind, spec_key)
    return a, b, cable
