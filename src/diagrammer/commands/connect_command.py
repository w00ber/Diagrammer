"""Connection commands — undoable creation and removal of connections."""

from __future__ import annotations

from PySide6.QtCore import QPointF
from PySide6.QtGui import QUndoCommand
from PySide6.QtWidgets import QGraphicsScene

from diagrammer.items.connection_item import ConnectionItem
from diagrammer.items.port_item import PortItem


def lead_style_of(cdef, pdef):
    """The ``LeadStyle`` a part definition draws at one of its ports, as
    the library file has it: the lead that ends at that port, else the
    part's first lead (``ComponentDef.default_lead``)."""
    from diagrammer.models.lead_style import LeadStyle
    if pdef is not None and (pdef.lead_width is not None
                             or pdef.lead_color is not None):
        fallback = cdef.default_lead
        return LeadStyle(
            pdef.lead_width if pdef.lead_width is not None
            else getattr(fallback, "width", None),
            pdef.lead_color if pdef.lead_color is not None
            else getattr(fallback, "color", None))
    return cdef.default_lead


def lead_style_at(port: PortItem):
    """The ``LeadStyle`` of the lead a wire on *port* continues, or None.

    The lead that ends at this very port when there is one; otherwise the
    part's first lead (``ComponentDef.default_lead``), which is what every
    port used to get. A junction has no lead of its own: None.

    A per-instance lead override on this part at this port (Properties, or
    the *match this part's lead* fix) wins over the library file; see
    :mod:`diagrammer.commands.lead_override`.
    """
    comp = getattr(port, "component", None)
    cdef = getattr(comp, "component_def", None)
    if cdef is None:
        return None
    pdef = getattr(port, "port_def", None)
    base = lead_style_of(cdef, pdef)
    from diagrammer.commands.lead_override import lead_override_at
    ovr = lead_override_at(comp, port.port_name)
    if not ovr:
        return base
    from diagrammer.models.lead_style import LeadStyle
    return LeadStyle(ovr.get("width", getattr(base, "width", None)),
                     ovr.get("color", getattr(base, "color", None)))


def _get_lead_stroke_width(port: PortItem) -> float | None:
    """Stroke width of the lead a wire on *port* continues (see
    :func:`lead_style_at`). Kept under its old name: svglint's messages and
    the headless API refer to it."""
    style = lead_style_at(port)
    return style.width if style is not None else None


def wire_width_for(source: PortItem, target: PortItem) -> float | None:
    """The lead width a new wire between *source* and *target* should take.

    The source end's lead when it has one, else the target's: a wire drawn
    *from* a junction or a lead-less terminal used to fall straight to the
    global default even when its other end was a part with a 3 px lead.
    """
    for port in (source, target):
        w = _get_lead_stroke_width(port)
        if w:
            return w
    return None


class AddJunctionCommand(QUndoCommand):
    """Add a JunctionItem to the scene (undoable).

    Junctions that anchor wire endpoints (trace started in empty space,
    double-click terminators, T-junctions on a wire) must ride the undo
    stack together with their connection — otherwise undoing the wire
    leaks an invisible junction into the scene and the saved file.

    Tolerates the junction already being in the scene on the first
    redo() (creation sites add it eagerly so the connection preview can
    reference its port).
    """

    def __init__(
        self,
        scene: QGraphicsScene,
        junction,
        parent: QUndoCommand | None = None,
    ) -> None:
        super().__init__(parent)
        self._scene = scene
        self._junction = junction
        self._pos = junction.pos()
        self.setText("Add junction")

    def redo(self) -> None:
        if self._junction.scene() is None:
            self._scene.addItem(self._junction)
        self._junction.setPos(self._pos)

    def undo(self) -> None:
        if self._junction.scene() is self._scene:
            self._scene.removeItem(self._junction)


class AttachFreeEndCommand(QUndoCommand):
    """Move a wire's free end onto a part's port (undoable).

    The wire is re-pointed from the free-end junction to *port* and the
    junction, which no longer anchors anything, leaves the scene. Undo
    puts the junction back and re-points the wire at it. This is what a
    part dropped onto a dangling stub's end does: the stub becomes a
    real connection, not a wire ending on an invisible point that
    happens to coincide with the port.
    """

    def __init__(self, scene, conn, junction, port,
                 parent: QUndoCommand | None = None) -> None:
        super().__init__(parent)
        self._scene = scene
        self._conn = conn
        self._junction = junction
        self._jport = junction.port
        self._port = port
        self._jpos = QPointF(junction.pos())
        self.setText("Connect wire end")

    def _rebind(self, old, new) -> None:
        self._scene.unregister_connection(self._conn)
        self._conn.rebind_port(old, new)
        self._scene.register_connection(self._conn)

    def redo(self) -> None:
        self._rebind(self._jport, self._port)
        if self._junction.scene() is self._scene:
            self._scene.removeItem(self._junction)
        self._conn.update_route()

    def undo(self) -> None:
        if self._junction.scene() is None:
            self._scene.addItem(self._junction)
        self._junction.setPos(self._jpos)
        self._rebind(self._port, self._jport)
        self._conn.update_route()


class SetCrossoverStyleCommand(QUndoCommand):
    """Set/replace/remove the crossover override for a pair of wires.

    The override lives in a scene-level dict keyed by the unordered pair
    of instance_ids (see DiagramScene._crossover_overrides), not as an
    item attribute — so the generic ChangeStyleCommand cannot be reused.
    Pasted wires get fresh instance_ids, so overrides do not follow
    copy/paste.
    """

    def __init__(
        self,
        scene,
        conn_a,
        conn_b,
        old_entry: dict | None,
        new_entry: dict | None,
        parent: QUndoCommand | None = None,
    ) -> None:
        super().__init__(parent)
        self._scene = scene
        self._conn_a = conn_a
        self._conn_b = conn_b
        self._old = dict(old_entry) if old_entry else None
        self._new = dict(new_entry) if new_entry else None
        self.setText("Change wire crossing style")

    def redo(self) -> None:
        self._apply(self._new)

    def undo(self) -> None:
        self._apply(self._old)

    def _apply(self, entry: dict | None) -> None:
        self._scene.set_crossover_override(
            self._conn_a.instance_id, self._conn_b.instance_id, entry,
        )
        # Both wires rebuild — ownership may flip which one paints the arc
        for conn in (self._conn_a, self._conn_b):
            if conn.scene() is self._scene:
                conn.update_route()


class CreateConnectionCommand(QUndoCommand):
    """Create a connection between two ports (undoable)."""

    def __init__(
        self,
        scene: QGraphicsScene,
        source_port: PortItem,
        target_port: PortItem,
        parent: QUndoCommand | None = None,
        *,
        style: tuple[float | None, str | None] | None = None,
        wire_style: str | None = None,
    ) -> None:
        super().__init__(parent)
        # Wire-style preset key ("circuits/dashed"); None: the default
        # style of the mode the wire starts in (modes phase 2).
        self._wire_style = wire_style
        self._scene = scene
        self._source_port = source_port
        self._target_port = target_port
        # (width, colour) chosen by the caller — Regularize Wiring passes the
        # leads' — applied on first redo so it is part of this undo step.
        # None per attribute keeps the default behaviour.
        self._style = style
        self._connection: ConnectionItem | None = None
        self._z: float | None = None
        src_comp = source_port.component
        tgt_comp = target_port.component
        src_label = getattr(src_comp, 'component_def', None)
        tgt_label = getattr(tgt_comp, 'component_def', None)
        src_name = f"{src_label.name}:{source_port.port_name}" if src_label else f"junction:{source_port.port_name}"
        tgt_name = f"{tgt_label.name}:{target_port.port_name}" if tgt_label else f"junction:{target_port.port_name}"
        self.setText(f"Connect {src_name} \u2192 {tgt_name}")

    @property
    def connection(self) -> ConnectionItem | None:
        return self._connection

    def redo(self) -> None:
        if self._connection is None:
            self._connection = ConnectionItem(self._source_port, self._target_port)
            # Apply style defaults — prefer scene's live routing mode
            # (always in sync with the preview) over app_settings which
            # can get out of sync during toggle/restore cycles.
            from diagrammer.panels.settings_dialog import app_settings
            if hasattr(self._scene, 'default_routing_mode'):
                self._connection.routing_mode = self._scene.default_routing_mode
            else:
                self._connection.routing_mode = app_settings.default_routing_mode
            # Match the lead the wire continues: the source end's, or the
            # target's when the source is a junction or has no lead.
            lead_width = wire_width_for(self._source_port, self._target_port)
            self._connection.line_width = lead_width if lead_width else app_settings.default_line_width
            self._connection.line_color = app_settings.default_line_color
            if self._style is not None:
                width, color = self._style
                if width is not None:
                    self._connection.line_width = width
                if color is not None:
                    from PySide6.QtGui import QColor
                    self._connection.line_color = QColor(color)
            self._connection.corner_radius = app_settings.default_corner_radius
            self._apply_preset()
            # Assign to active layer
            if hasattr(self._scene, 'assign_active_layer'):
                self._scene.assign_active_layer(self._connection)
        self._scene.addItem(self._connection)
        self._scene.register_connection(self._connection)
        if self._z is None:
            self._z = self._scene.assign_item_z(self._connection)
        else:
            self._connection.setZValue(self._z)

    def undo(self) -> None:
        if self._connection is not None:
            self._scene.unregister_connection(self._connection)
            self._scene.removeItem(self._connection)

    def _apply_preset(self) -> None:
        """Tag the new wire with its wire style and apply what the style
        sets: the one named, else a port kind's, else the mode's default. The shipped default styles set nothing, so a new wire looks
        exactly as before styles; a field a style does set wins over the
        defaults above (it is the user's or the manifest's choice)."""
        from diagrammer.commands.wire_style_command import new_wire_style_key
        from diagrammer.modes.wire_styles import resolve
        profile = getattr(self._scene, "profile", None)
        try:
            # A port kind's style (phase 3), else the mode's default.
            key = self._wire_style or new_wire_style_key(
                self._scene, self._source_port, self._target_port)
            style = resolve(key, profile)
        except Exception:  # a broken user manifest must not stop wiring
            import logging
            logging.getLogger(__name__).exception("wire style lookup failed")
            return
        if style is None:
            return
        conn = self._connection
        conn.wire_style = key
        conn.dash = style.dash
        if style.width is not None:
            conn.line_width = style.width
        elif style.width_scale is not None:
            conn.line_width = conn.line_width * style.width_scale
        if style.color is not None:
            from PySide6.QtGui import QColor
            conn.line_color = QColor(style.color)
        if style.corner_radius is not None:
            conn.corner_radius = style.corner_radius
        if style.routing is not None:
            conn.routing_mode = style.routing
        if style.heads is not None:
            conn.heads = style.heads
        from diagrammer.items.cable_wire import look_from_style
        conn.cable = look_from_style(style)
        # Not deliberate: the wiring check measures a styled wire against
        # its style (wirecheck: style_width / style_color), so a wire still
        # looking as its style says is clean, and one resized by hand later
        # is flagged. Marking it deliberate here hid every wire of a mode
        # whose styles set a width or colour (Vacuum, Plumbing).


class EditWaypointsCommand(QUndoCommand):
    """Record a waypoint edit on a connection for undo/redo.

    Waypoints are scene coordinates and nothing re-binds them, so this
    restores the same shape whichever order a macro replays its
    children in — a port move before or after makes no difference.
    """

    def __init__(
        self,
        connection: ConnectionItem,
        old_waypoints: list[QPointF],
        new_waypoints: list[QPointF],
        parent: QUndoCommand | None = None,
    ) -> None:
        super().__init__(parent)
        self._connection = connection
        self._old = [QPointF(w) for w in old_waypoints]
        self._new = [QPointF(w) for w in new_waypoints]
        self.setText("Edit connection route")

    def redo(self) -> None:
        self._connection._set_waypoints_from_scene(self._new)
        self._connection.update_route()

    def undo(self) -> None:
        self._connection._set_waypoints_from_scene(self._old)
        self._connection.update_route()


class MoveVertexCommand(QUndoCommand):
    """Record a vertex drag on a connection for undo/redo."""

    def __init__(
        self,
        connection: ConnectionItem,
        vertex_index: int,
        old_pos: QPointF,
        new_pos: QPointF,
        parent: QUndoCommand | None = None,
    ) -> None:
        super().__init__(parent)
        self._connection = connection
        self._vertex_index = vertex_index
        self._old_pos = QPointF(old_pos)
        self._new_pos = QPointF(new_pos)
        self.setText("Move connection vertex")

    def redo(self) -> None:
        self._connection._set_waypoint_at(self._vertex_index, self._new_pos)
        self._connection.update_route()

    def undo(self) -> None:
        self._connection._set_waypoint_at(self._vertex_index, self._old_pos)
        self._connection.update_route()


class SetRoutingModeCommand(QUndoCommand):
    """Switch a connection's routing_mode (undoable).

    Used by transform_ops when fine-rotating a wire by a non-90° angle:
    the orthogonal router can't represent the rotated shape, so the
    rotation code switches the wire to ROUTE_DIRECT. This wraps that
    one-line mutation so undo restores the previous routing mode.
    """

    def __init__(
        self,
        connection: ConnectionItem,
        new_mode: str,
        parent: QUndoCommand | None = None,
    ) -> None:
        super().__init__(parent)
        self._connection = connection
        self._old_mode = connection.routing_mode
        self._new_mode = new_mode
        self.setText("Switch wire routing mode")

    def redo(self) -> None:
        self._connection.routing_mode = self._new_mode

    def undo(self) -> None:
        self._connection.routing_mode = self._old_mode
