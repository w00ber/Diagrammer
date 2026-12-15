"""ComponentItem — a placed SVG component on the diagram canvas."""

from __future__ import annotations

import uuid

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen, QPolygonF, QTransform
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QGraphicsItem, QStyleOptionGraphicsItem, QWidget

from diagrammer.items.port_item import PortItem
from diagrammer.models.component_def import ComponentDef
from diagrammer.utils.polarity import is_inverted as polarity_inverted
from diagrammer.utils.polarity import svg_renderer


# Selection highlight — tweak these to change appearance:
SELECTION_PEN_COLOR = QColor(0, 120, 215)   # blue
SELECTION_PEN_WIDTH = 1.2                    # line thickness (pt)
SELECTION_DASH_PATTERN = [4, 3]              # [dash_length, gap_length] in multiples of width

# Stretch handle appearance
STRETCH_HANDLE_SIZE = 14.0
STRETCH_HANDLE_COLOR = QColor(255, 140, 0)         # orange
STRETCH_HANDLE_HOVER_COLOR = QColor(255, 180, 60)   # lighter orange
STRETCH_HANDLE_PEN = QPen(QColor(180, 100, 0), 2.0)
STRETCH_HANDLE_HIT_MARGIN = 8.0  # extra margin for hit-testing

# Lead layer IDs. Legacy authors use a single "leads" group with
# coordinate-based stretch classification. New authors should use
# direction-tagged groups (leads-left/right/top/bottom) so each layer
# rides as a unit with the port it serves — no coordinate sniffing.
LEAD_LAYER_IDS = ("leads", "leads-left", "leads-right", "leads-top", "leads-bottom")
DIRECTIONAL_LEAD_IDS = ("leads-left", "leads-right", "leads-top", "leads-bottom")

# Groups the canvas never paints: they carry positions, not artwork.
DEFAULT_HIDDEN_LAYERS = ("ports", "labels", "stretch", "snap", "decorative")

#: On a lead group, ``data-stack="over"`` keeps it painting above the
#: artwork, as written. For a lead that is meant to be seen crossing the
#: body (a coax centre pin in front of its white end face).
LEAD_STACK_ATTR = "data-stack"


def leads_beneath_artwork(root) -> None:
    """Move the top-level lead groups to just before ``artwork``, in place.

    SVG paints in document order and the house layout puts ``leads`` after
    ``artwork``, so a lead's butt end painted over the half of the outline
    stroke it ends on. That is invisible while both are black, and visible
    the moment the lead is another colour (an override, or the colour of the
    wire on it): the lead bit into the part's linework. Painting the leads
    first leaves the outline exactly as drawn. ``upright`` lettering stays
    after both. A lead group marked ``data-stack="over"`` keeps its place.
    """
    def _tag(elem) -> str:
        return elem.tag.split("}")[-1] if "}" in elem.tag else elem.tag

    kids = list(root)
    art = next((i for i, k in enumerate(kids)
                if _tag(k) == "g" and k.get("id") == "artwork"), None)
    if art is None:
        return
    leads = [k for k in kids[art + 1:]
             if _tag(k) == "g" and k.get("id") in LEAD_LAYER_IDS
             and k.get(LEAD_STACK_ATTR) != "over"]
    for i, lead in enumerate(leads):
        root.remove(lead)
        root.insert(art + i, lead)


def prepare_svg_bytes_from_root(
    root,
    *,
    hide_layers: tuple[str, ...] = DEFAULT_HIDDEN_LAYERS,
    lead_shortening: dict[str, float] | None = None,
    port_positions: list | None = None,
    style_overrides=None,
    flip_h: bool = False,
    flip_v: bool = False,
    rotation: float = 0.0,
) -> bytes:
    """Render-prepare an already-parsed ``<svg>`` root, in place.

    The body of ``ComponentItem._prepare_svg_bytes``, split out so a caller
    holding a document that is not on disk — a candidate in the component
    inspector — can render it without writing a temp file first.

    ``hide_layers`` is the one knob the inspector changes: it passes ``()``,
    because the whole job there is to *show* where the ports, labels and
    stretch axes sit. The canvas keeps the default.

    Note this mutates ``root``; hand it a tree you own.
    """
    import xml.etree.ElementTree as ET

    # Name the override targets while the tree still matches the file.
    # Everything below may remove or insert elements, which would shift a
    # positional lookup onto the wrong sibling (issue #49).
    has_overrides = style_overrides is not None and not style_overrides.is_empty()
    if has_overrides:
        ComponentItem._stamp_element_paths(root)

    if hide_layers:
        for elem in root.iter():
            tag = elem.tag.split("}")[-1] if "}" in elem.tag else elem.tag
            if tag == "g" and elem.get("id") in hide_layers:
                elem.set("display", "none")

    # Shorten specific leads based on actual connections
    if lead_shortening and port_positions:
        xy_map = [(x, y) for _, x, y in port_positions]
        name_map = {(round(x, 1), round(y, 1)): name for name, x, y in port_positions}
        ComponentItem._shorten_leads_in_svg(root, lead_shortening, xy_map, name_map)

    # Keep baked lettering readable when the item is flipped or rotated
    ComponentItem._apply_upright(root, flip_h, flip_v, rotation)

    # Drop Illustrator's stray anchor points before anything renders.
    ComponentItem._strip_degenerate_paths(root)

    # Inline CSS url() references (e.g. gradient fills) as direct SVG
    # attributes so that downstream SVG manipulations (style overrides,
    # compound export) can see them without parsing the <style> block.
    ComponentItem._inline_css_url_refs(root)

    # Apply per-instance style overrides
    if has_overrides:
        ComponentItem._apply_style_overrides(root, style_overrides)

    leads_beneath_artwork(root)

    return ET.tostring(root, encoding="unicode").encode("utf-8")


class ComponentItem(QGraphicsItem):
    """A diagram component rendered from an SVG definition.

    The item renders the SVG artwork and manages child PortItems
    for connection points. Supports rotation in 90-degree increments
    and horizontal/vertical flipping.

    Grid snapping is port-based: the component is positioned so that
    the "snap anchor" port falls on a grid point. The anchor is set
    externally (by the view) when the user starts dragging.

    Stretchable components have a break line defined in the SVG.
    When stretched, the SVG is rendered in two halves with a gap
    between them.  Ports on the "far" side of the break shift by
    the stretch amount.
    """

    def __init__(
        self,
        component_def: ComponentDef,
        instance_id: str | None = None,
        parent: QGraphicsItem | None = None,
    ) -> None:
        super().__init__(parent)
        self._def = component_def
        self._id = instance_id or uuid.uuid4().hex[:12]
        self._group_id: str | None = None
        self._group_ids: list[str] = []

        # Render at native viewBox size — 1 viewBox unit = 1 scene unit.
        # This preserves stroke weights exactly as the SVG designer intended.
        self._width = component_def.width
        self._height = component_def.height

        # Rotation and flip state
        self._rotation_angle = 0.0
        self._flip_h = False
        self._flip_v = False

        # Port-based snap
        self._snap_anchor_offset: QPointF | None = None

        # Stretch state
        self._stretch_dx: float = 0.0
        self._stretch_dy: float = 0.0

        # Stretch interaction state
        self._dragging_stretch_h: bool = False
        self._dragging_stretch_v: bool = False
        self._stretch_drag_start_pos: QPointF | None = None
        self._stretch_drag_start_dx: float = 0.0
        self._stretch_drag_start_dy: float = 0.0
        self._stretch_h_handle_hovered: bool = False
        self._stretch_v_handle_hovered: bool = False

        # Set transform origin to center
        self.setTransformOriginPoint(self._width / 2, self._height / 2)

        # Per-instance SVG style overrides
        from diagrammer.models.svg_style_override import ComponentStyleOverrides
        self._style_overrides = ComponentStyleOverrides()

        # True while an Edit Part window (panels/part_editor.py) is open on
        # this part; it keeps the selection halo so the copy is identifiable.
        self._part_editor_open = False
        self._element_infos_cache: list | None = None  # cached SvgElementInfo list

        # SVG renderer — hide non-rendered groups (NO lead shortening at init;
        # leads are shortened dynamically based on actual connections)
        # Lettering must stay readable when the item is flipped or rotated; see
        # _apply_upright. Only re-render for that when the component carries an
        # upright layer (it is a top-level group, not part of artwork, so that
        # it paints after the leads).
        _svg_bytes = self._prepare_svg_bytes(component_def.svg_path)
        self._has_upright = b'id="upright"' in _svg_bytes
        self._renderer = svg_renderer(_svg_bytes)
        from diagrammer.items.selection_halo import SvgHalo
        self._halo = SvgHalo()
        # Artwork hit mask (items/hit_mask.py), rebuilt when the drawing or
        # its size changes.
        self._hit_mask = None
        self._hit_mask_source: bytes | None = None
        self._hit_mask_key: tuple | None = None
        # Cache for dynamic lead shortening: maps port_name -> shorten_amount
        self._cached_lead_shortening: dict[str, float] = {}
        self._lead_renderer: QSvgRenderer | None = None  # rebuilt when shortening changes
        # Lead element path -> "#rrggbb" of the wire on that lead's port:
        # a lead draws in its wire's colour (see _compute_lead_colors).
        # Derived from the scene, never saved; style_overrides stays the
        # user's own.
        self._auto_lead_colors: dict[str, str] = {}
        # Port name -> "filled" | "open": an explicit dot on that lead's
        # end, the same marker a free wire end can carry. Saved in the .dgm.
        self._lead_end_markers: dict[str, str] = {}

        # Create port child items at native viewBox positions
        self._ports: list[PortItem] = []
        for port_def in component_def.ports:
            port = PortItem(port_def, parent=self)
            self._ports.append(port)

        # Optional label slots (hidden until the user switches one on)
        from diagrammer.items.label_item import ComponentLabelItem
        self._labels: dict[str, ComponentLabelItem] = {}
        for label_def in component_def.labels:
            if label_def.name not in self._labels:
                self._labels[label_def.name] = ComponentLabelItem(label_def, self)
        self.refresh_labels()

        # Interaction flags
        # Never ItemIsMovable: the view moves items through DragSession,
        # which is also where grid snapping is decided.
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsSelectable, True)
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemSendsGeometryChanges, True)
        self.setAcceptHoverEvents(True)
        self.setZValue(5)

    # -- Public API --

    @property
    def instance_id(self) -> str:
        return self._id

    @property
    def component_def(self) -> ComponentDef:
        return self._def

    @property
    def ports(self) -> list[PortItem]:
        return self._ports

    def port_by_name(self, name: str) -> PortItem | None:
        for p in self._ports:
            if p.port_name == name:
                return p
        return None

    @property
    def library_key(self) -> str:
        """The component definition key, e.g. 'flowchart/process'."""
        return f"{self._def.category}/{self._def.name}"

    # -- Style override API --

    @property
    def style_overrides(self):
        """The per-instance SVG style overrides."""
        return self._style_overrides

    def set_style_overrides(self, overrides) -> None:
        """Set all style overrides at once (e.g. from serializer load)."""
        self._style_overrides = overrides
        self._invalidate_renderers()

    def set_element_style(self, element_path: str, prop_name: str, value) -> None:
        """Set a single style property on an SVG sub-element."""
        from diagrammer.models.svg_style_override import SvgElementStyleOverride
        ovr = self._style_overrides.get(element_path)
        if ovr is None:
            ovr = SvgElementStyleOverride()
        setattr(ovr, prop_name, value)
        self._style_overrides.set(element_path, ovr)
        self._invalidate_renderers()

    def get_element_style(self, element_path: str, prop_name: str):
        """Get a style property value for an SVG sub-element (None = default)."""
        ovr = self._style_overrides.get(element_path)
        if ovr is None:
            return None
        return getattr(ovr, prop_name, None)

    def clear_element_style(self, element_path: str) -> None:
        """Remove all style overrides from a sub-element."""
        self._style_overrides.clear(element_path)
        self._invalidate_renderers()

    def _render_overrides(self):
        """The style overrides the renderers apply: the user's own, plus
        each connected lead in its wire's colour. A colour the user set on
        a lead themselves (Properties, or a wiring fix) wins."""
        if not self._auto_lead_colors:
            return self._style_overrides
        from diagrammer.models.svg_style_override import (
            ComponentStyleOverrides,
            SvgElementStyleOverride,
        )
        merged = ComponentStyleOverrides.from_dict(self._style_overrides.to_dict())
        for path, color in self._auto_lead_colors.items():
            ovr = merged.get(path) or SvgElementStyleOverride()
            if ovr.stroke_color is None:
                ovr.stroke_color = color
                merged.set(path, ovr)
        return merged

    def _invalidate_renderers(self) -> None:
        """Force all cached renderers to be rebuilt with current style overrides."""
        self._renderer = svg_renderer(
            self._prepare_svg_bytes(self._def.svg_path,
                                    style_overrides=self._render_overrides(),
                                    flip_h=self._flip_h, flip_v=self._flip_v,
                                    rotation=self._rotation_angle)
        )
        self._lead_renderer = None
        self._cached_lead_shortening = {}
        if hasattr(self, '_stretched_cache_key'):
            del self._stretched_cache_key
        if hasattr(self, '_stretched_renderer_cache'):
            del self._stretched_renderer_cache
        self.update()

    def get_element_infos(self) -> list:
        """Return cached list of SvgElementInfo for this component's SVG."""
        if self._element_infos_cache is None:
            from diagrammer.models.svg_element_info import enumerate_svg_elements
            self._element_infos_cache = enumerate_svg_elements(self._def.svg_path)
        return self._element_infos_cache

    # -- Stretch API --

    @property
    def stretch_dx(self) -> float:
        return self._stretch_dx

    @property
    def stretch_dy(self) -> float:
        return self._stretch_dy

    def set_stretch(self, dx: float, dy: float) -> None:
        """Set the stretch amounts and update geometry accordingly.

        dx: horizontal stretch amount (applied when a vertical break line exists,
            or free resize for decorative components)
        dy: vertical stretch amount (applied when a horizontal break line exists,
            or free resize for decorative components)
        """
        cdef = self._def

        if cdef.decorative:
            # Decorative: free resize, just clamp to minimum 10pt
            dx = max(dx, 10.0 - cdef.width)
            dy = max(dy, 10.0 - cdef.height)
        else:
            # Repeating stretch: snap to tile multiples
            if cdef.stretch_v_repeat is not None:
                tile_w = cdef.stretch_v_repeat[1] - cdef.stretch_v_repeat[0]
                if tile_w > 0:
                    n = max(0, round(dx / tile_w))
                    dx = n * tile_w
            elif cdef.stretch_v_pos is not None:
                if cdef.stretch_v_step > 0:
                    dx = round(dx / cdef.stretch_v_step) * cdef.stretch_v_step
                if cdef.min_width > 0:
                    min_dx = cdef.min_width - cdef.width
                    dx = max(dx, min_dx)
                dx = max(dx, -(cdef.width - cdef.stretch_v_pos) + 1.0)

            if cdef.stretch_h_repeat is not None:
                tile_h = cdef.stretch_h_repeat[1] - cdef.stretch_h_repeat[0]
                if tile_h > 0:
                    n = max(0, round(dy / tile_h))
                    dy = n * tile_h
            elif cdef.stretch_h_pos is not None:
                if cdef.stretch_h_step > 0:
                    dy = round(dy / cdef.stretch_h_step) * cdef.stretch_h_step
                if cdef.min_height > 0:
                    min_dy = cdef.min_height - cdef.height
                    dy = max(dy, min_dy)
                dy = max(dy, -(cdef.height - cdef.stretch_h_pos) + 1.0)

        if dx == self._stretch_dx and dy == self._stretch_dy:
            return

        self.prepareGeometryChange()
        self._stretch_dx = dx
        self._stretch_dy = dy

        # Update overall dimensions
        self._width = cdef.width + self._stretch_dx
        self._height = cdef.height + self._stretch_dy

        # NOTE: Do NOT change the transform origin here.
        # Keep it at the original (unstretched) center so that rotation/flip
        # stay stable during stretching. The stretch only affects the
        # bounding rect, rendering, and port positions.

        # Reposition ports that are on the "far side" of the break
        if not cdef.decorative:
            self._update_port_positions_for_stretch()
        self.refresh_labels()

        self.update()

    def _update_port_positions_for_stretch(self) -> None:
        """Reposition port items to account for the current stretch amounts.

        Ports on the far side of a break line are shifted by the stretch delta.
        For repeat mode, the far side is past the second break line. A
        ``center`` port lying on a gap break line moves by half the delta
        along that axis, so it stays in the middle of the stretched body.
        """
        cdef = self._def
        for port, port_def in zip(self._ports, cdef.ports):
            px = port_def.x
            py = port_def.y
            center = port_def.stretch == "center"

            # Horizontal stretch
            if (center and cdef.stretch_v_pos is not None
                    and abs(px - cdef.stretch_v_pos) < 0.5):
                px += self._stretch_dx / 2
            elif cdef.stretch_v_pos is not None and px > cdef.stretch_v_pos:
                px += self._stretch_dx
            elif cdef.stretch_v_repeat is not None and px > cdef.stretch_v_repeat[1]:
                px += self._stretch_dx

            # Vertical stretch
            if (center and cdef.stretch_h_pos is not None
                    and abs(py - cdef.stretch_h_pos) < 0.5):
                py += self._stretch_dy / 2
            elif cdef.stretch_h_pos is not None and py > cdef.stretch_h_pos:
                py += self._stretch_dy
            elif cdef.stretch_h_repeat is not None and py > cdef.stretch_h_repeat[1]:
                py += self._stretch_dy

            port.setPos(px, py)

    # -- Optional labels --

    @property
    def labels(self) -> dict:
        """``{slot name: ComponentLabelItem}`` in declaration order."""
        return getattr(self, "_labels", {})

    def label_state(self, name: str):
        from diagrammer.items.label_item import LabelState
        item = self.labels.get(name)
        return item.state if item is not None else LabelState()

    def set_label_state(self, name: str, state) -> None:
        item = self.labels.get(name)
        if item is not None:
            item.set_state(state)

    def refresh_labels(self) -> None:
        """Re-place every label (after rotate, flip, stretch, settings)."""
        for item in self.labels.values():
            item.refresh()

    def labels_to_dict(self) -> dict:
        """Per-instance label state for the .dgm; only touched slots."""
        return {name: item.state.to_dict()
                for name, item in self.labels.items()
                if not item.state.is_default()}

    def labels_from_dict(self, data: dict | None) -> None:
        """Restore :meth:`labels_to_dict`. Slots the SVG no longer declares
        are ignored."""
        from diagrammer.items.label_item import LabelState
        for name, d in (data or {}).items():
            if name in self.labels and isinstance(d, dict):
                try:
                    self.labels[name].set_state(LabelState.from_dict(d))
                except (TypeError, ValueError, IndexError):
                    continue

    # -- Lead end dots --

    @property
    def lead_end_markers(self) -> dict[str, str]:
        """``{port name: "filled" | "open"}`` for every lead end that
        carries an explicit dot; ports without one are absent. A copy, so
        assign the whole dict to change it (that is what undo records)."""
        return dict(self._lead_end_markers)

    @lead_end_markers.setter
    def lead_end_markers(self, value: dict | None) -> None:
        names = {p.port_name for p in self._ports}
        clean = {str(n): m for n, m in (value or {}).items()
                 if n in names and m in ("filled", "open")}
        if clean == self._lead_end_markers:
            return
        self.prepareGeometryChange()  # a dot can reach past the margin
        self._lead_end_markers = clean
        self.update()

    def lead_end_marker(self, port_name: str) -> str:
        """The dot on the lead end at *port_name*: "none", "filled" or "open"."""
        return self._lead_end_markers.get(port_name, "none")

    def _lead_end_style(self, port: PortItem) -> tuple[QColor, float]:
        """(colour, width) of the lead at *port*, as drawn: a per-instance
        override first, then its wire's colour (a lead continues its wire),
        then the library file. Polarity is applied."""
        from diagrammer.commands.connect_command import lead_style_at
        from diagrammer.commands.lead_override import lead_override_at
        from diagrammer.utils.polarity import display_color
        style = lead_style_at(port)
        width = getattr(style, "width", None) or 2.0
        color = lead_override_at(self, port.port_name).get("color")
        if color is None:
            for path in getattr(port.port_def, "lead_paths", ()) or ():
                color = self._auto_lead_colors.get(path)
                if color is not None:
                    break
        if color is None:
            color = getattr(style, "color", None) or "#323232"
        return display_color(QColor(color)), float(width)

    def _lead_end_extent(self) -> float:
        """Largest outer radius of this part's lead end dots, 0 for none."""
        if not self._lead_end_markers:
            return 0.0
        from diagrammer.items.junction_item import end_marker_radii
        out = 0.0
        for port in self._ports:
            marker = self._lead_end_markers.get(port.port_name)
            if marker:
                _c, width = self._lead_end_style(port)
                r, stroke = end_marker_radii(marker, width)
                out = max(out, r + stroke / 2)
        return out

    def _paint_lead_end_markers(self, painter: QPainter) -> None:
        if not self._lead_end_markers:
            return
        from diagrammer.items.junction_item import paint_end_marker
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        for port in self._ports:
            marker = self._lead_end_markers.get(port.port_name)
            if marker:
                color, width = self._lead_end_style(port)
                paint_end_marker(painter, port.pos(), marker, color, width)
        painter.restore()

    # -- Snap anchor --

    def set_snap_anchor_from_port(self, port: PortItem) -> None:
        """Set the snap anchor to a specific port's scene position offset."""
        # The offset is the vector from the component's pos() to the port's scene center
        port_scene = port.scene_center()
        self._snap_anchor_offset = port_scene - self.pos()

    def set_snap_anchor_closest_to(self, scene_pos: QPointF) -> None:
        """Set the snap anchor to the port closest to the given scene position.

        For decorative components with a snap point, uses that point.
        If no ports, uses the component center.
        """
        if not self._ports:
            # For decorative components with a defined snap point, use it
            if self._def.snap_point is not None:
                sp = self.mapToScene(QPointF(self._def.snap_point[0], self._def.snap_point[1]))
                self._snap_anchor_offset = sp - self.pos()
            else:
                center = self.mapToScene(QPointF(self._width / 2, self._height / 2))
                self._snap_anchor_offset = center - self.pos()
            return

        best_port = None
        best_dist = float("inf")
        for port in self._ports:
            port_scene = port.scene_center()
            dx = port_scene.x() - scene_pos.x()
            dy = port_scene.y() - scene_pos.y()
            dist = dx * dx + dy * dy
            if dist < best_dist:
                best_dist = dist
                best_port = port

        if best_port is not None:
            self.set_snap_anchor_from_port(best_port)

    def clear_snap_anchor(self) -> None:
        """Clear the snap anchor (reverts to default center snap)."""
        self._snap_anchor_offset = None

    # -- Rotation / Flip --

    @property
    def rotation_angle(self) -> float:
        return self._rotation_angle

    @property
    def flip_h(self) -> bool:
        return self._flip_h

    @property
    def flip_v(self) -> bool:
        return self._flip_v

    def intrinsic_anchor(self) -> QPointF:
        """Local-coords pivot used for rotation and flip.

        Matches the unstretched-center anchor used by ``_apply_transform``,
        so the unified group-transform code in ``transform_ops`` can compute
        a consistent scene center across every item type via
        ``item.mapToScene(item.intrinsic_anchor())``.
        """
        return QPointF(self._def.width / 2, self._def.height / 2)

    def rotate_by(self, degrees: float) -> None:
        """Rotate the component by the given degrees (about component center).

        ``degrees`` is the *visible* rotation (CW positive). The persistent
        transform composes as ``scale(flip) * rotate(angle)``, so when an
        odd number of single-axis flips are set, adding ``degrees`` to
        ``_rotation_angle`` would visibly rotate the component the
        opposite way (the reflection inverts the rotation direction).
        Negate when exactly one axis is flipped so the visible result
        matches the caller's intent regardless of flip state.
        """
        if self._flip_h != self._flip_v:
            degrees = -degrees
        self._rotation_angle = (self._rotation_angle + degrees) % 360
        self._apply_transform()

    def rotate_around_port(self, port: PortItem, degrees: float) -> None:
        """Rotate the component about a specific port's scene position.

        The port stays fixed in scene space; the component pivots around it.
        """
        # Record the port's scene position before rotation
        pivot = port.scene_center()

        # Apply the rotation to the item's angle. See rotate_by for the
        # flip-XOR adjustment — same composition issue.
        delta = -degrees if self._flip_h != self._flip_v else degrees
        self._rotation_angle = (self._rotation_angle + delta) % 360
        self._apply_transform()

        # After rotating the transform, the port has moved in scene space.
        # Translate the component so the port returns to its original scene position.
        new_pivot = port.scene_center()
        delta_pos = pivot - new_pivot
        self.setPos(self.pos() + delta_pos)

    def set_flip_h(self, flipped: bool) -> None:
        """Set horizontal flip state."""
        self._flip_h = flipped
        self._apply_transform()

    def set_flip_v(self, flipped: bool) -> None:
        """Set vertical flip state."""
        self._flip_v = flipped
        self._apply_transform()

    def _apply_transform(self) -> None:
        """Rebuild the item transform from rotation + flip state.

        Uses the ORIGINAL (unstretched) center so that rotation/flip
        behavior doesn't change when the component is stretched.
        """
        cx = self._def.width / 2
        cy = self._def.height / 2
        t = QTransform()
        t.translate(cx, cy)
        sx = -1.0 if self._flip_h else 1.0
        sy = -1.0 if self._flip_v else 1.0
        t.scale(sx, sy)
        t.rotate(self._rotation_angle)
        t.translate(-cx, -cy)
        self.setTransform(t)
        self.refresh_labels()
        # Baked lettering is compensated at render time, so a change of flip or
        # rotation means the SVG has to be rebuilt.
        if getattr(self, "_has_upright", False):
            self._invalidate_renderers()

    # -- SVG preparation --

    @staticmethod
    def _apply_upright(root, flip_h: bool, flip_v: bool, rotation: float) -> None:
        """Keep text inside ``<g id="upright">`` readable under flip/rotation.

        The item transform is ``translate(c) * scale(flip) * rotate(angle) *
        translate(-c)``, and it mirrors and rotates everything the item draws —
        lettering included, which comes out backwards on a flipped part.

        Each child of the upright group carries ``data-anchor="x,y"``: the point
        that should stay put. Prepending ``translate(p) * M^-1 * translate(-p)``,
        where ``M`` is the item transform's linear part, cancels the rotation and
        the mirroring for that child while leaving the anchor where the item
        transform puts it. The compensation is per child, not per group, so a
        label still travels with the port it names.
        """
        if not flip_h and not flip_v and not rotation % 360:
            return
        group = None
        for elem in root.iter():
            tag = elem.tag.split("}")[-1] if "}" in elem.tag else elem.tag
            if tag == "g" and elem.get("id") == "upright":
                group = elem
                break
        if group is None:
            return

        sx = -1.0 if flip_h else 1.0
        sy = -1.0 if flip_v else 1.0
        # M = scale(sx,sy) * rotate(angle)  ->  M^-1 = rotate(-angle) * scale(sx,sy)
        # (1/sx == sx for sx in {+1,-1}), written outermost-first for SVG.
        for child in group:
            anchor = child.get("data-anchor")
            if not anchor:
                continue
            try:
                ax, ay = (float(v) for v in anchor.replace(",", " ").split())
            except ValueError:
                continue
            ComponentItem._prepend_transform(
                child,
                f"translate({ax},{ay}) rotate({-rotation}) scale({sx},{sy}) "
                f"translate({-ax},{-ay})")

    @staticmethod
    def _prepare_svg_bytes(svg_path, lead_shortening: dict[str, float] | None = None,
                           port_positions: list | None = None,
                           style_overrides=None,
                           flip_h: bool = False, flip_v: bool = False,
                           rotation: float = 0.0) -> bytes:
        """Load SVG, hide non-rendered groups, optionally shorten leads, and apply style overrides.

        Args:
            svg_path: Path to the SVG file.
            lead_shortening: Dict mapping port names to shortening amounts.
            port_positions: List of (name, x, y) tuples for port positions.
            style_overrides: ComponentStyleOverrides instance (or None).
        """
        from diagrammer.io.svg_parse import parse_svg
        tree = parse_svg(svg_path)
        return prepare_svg_bytes_from_root(
            tree.getroot(),
            lead_shortening=lead_shortening,
            port_positions=port_positions,
            style_overrides=style_overrides,
            flip_h=flip_h, flip_v=flip_v, rotation=rotation,
        )

    # Path commands that actually draw something. A ``d`` with none of
    # these is a bare anchor point: no geometry, no area, nothing to see.
    _DRAWING_COMMANDS = set("LlHhVvCcSsQqTtAa")

    @staticmethod
    def _strip_degenerate_paths(root) -> None:
        """Remove ``<path>`` elements whose ``d`` draws nothing.

        Illustrator leaves single-moveto paths behind — ``<path d="M40.1,24.1"/>``
        — wherever an anchor point survived the shape it belonged to. They
        are invisible under the default butt linecap and a sub-pixel speck
        under a round one, so they go unnoticed inside Diagrammer. They do
        not survive the trip out: the exported SVG carries the same empty
        subpath, and a vector editor turns it into a stray anchor point
        (VectorCraft and Illustrator render it as a 1x1 rect or a tiny
        circle), which is visible when the pasted object is selected.

        Dropping them here cleans the canvas, the thumbnails, the clipboard
        flavors and every export at once, including components from a user's
        own library folder that this repo's files cannot cover.
        """
        def _strip_ns(tag: str) -> str:
            return tag.split("}", 1)[1] if "}" in tag else tag

        for parent in list(root.iter()):
            for elem in list(parent):
                if _strip_ns(elem.tag) != "path":
                    continue
                d = elem.get("d") or ""
                if not any(c in ComponentItem._DRAWING_COMMANDS for c in d):
                    parent.remove(elem)

    @staticmethod
    def _inline_css_url_refs(root) -> None:
        """Inline CSS class rules that contain ``url()`` refs as SVG attributes.

        Illustrator-exported SVGs typically reference gradients via a CSS
        class::

            .st0 { fill: url(#linear-gradient); }
            <path class="st0" .../>

        Qt's ``QSvgRenderer`` resolves these correctly for screen / QImage
        targets, but ``QPrinter``'s PDF backend silently drops CSS-resolved
        gradient fills.  By converting to an inline attribute::

            <path fill="url(#linear-gradient)" .../>

        the gradient travels as a first-class SVG attribute that Qt's PDF
        paint engine can translate to a native PDF gradient object.

        Only CSS properties whose values contain ``url(`` are inlined; plain
        colour / stroke rules are left in the stylesheet so that
        ``_apply_style_overrides`` (which already knows how to merge CSS +
        inline) keeps working.
        """
        import re

        def _strip_ns(tag: str) -> str:
            return tag.split("}", 1)[1] if "}" in tag else tag

        # 1) Parse <style> blocks and extract class → {prop: value} where
        #    value contains a url() reference.
        url_rules: dict[str, dict[str, str]] = {}  # className → {prop: value}
        for elem in root.iter():
            if _strip_ns(elem.tag) == "style" and elem.text:
                for m in re.finditer(r'([^{}]+)\{([^}]+)\}', elem.text):
                    selectors_str = m.group(1)
                    props_str = m.group(2)
                    for cls_match in re.finditer(r'\.([\w-]+)', selectors_str):
                        cls_name = cls_match.group(1)
                        for prop_match in re.finditer(
                                r'([\w-]+)\s*:\s*([^;]*url\s*\([^)]+\)[^;]*)', props_str):
                            url_rules.setdefault(cls_name, {})[
                                prop_match.group(1).strip()] = prop_match.group(2).strip()

        if not url_rules:
            return

        # 2) Walk every element; if it carries a class that maps to a url()
        #    rule, set the property as a direct attribute.
        for elem in root.iter():
            cls_attr = elem.get("class", "")
            if not cls_attr:
                continue
            for cls in cls_attr.split():
                props = url_rules.get(cls)
                if not props:
                    continue
                for prop, value in props.items():
                    # Only set if the element doesn't already carry an
                    # explicit attribute (explicit wins).
                    if elem.get(prop) is None:
                        elem.set(prop, value)

    #: Attribute naming an element's override path, set on the pristine tree
    #: by ``_stamp_element_paths`` and consumed by ``_apply_style_overrides``.
    _PATH_ATTR = "data-dgm-element-path"

    @staticmethod
    def _iter_layer_leaves(root):
        """Yield ``(element, path)`` for every leaf of the override layers.

        The one definition of the element-path scheme on the render side; it
        matches ``svg_element_info.enumerate_svg_elements`` and
        ``lead_style.lead_element_paths``: the layer id, then the index among
        *all* children at each level.
        """
        from diagrammer.models.svg_element_info import _LEAF_TAGS

        def _strip_ns(tag: str) -> str:
            return tag.split("}", 1)[1] if "}" in tag else tag

        def _walk(elem, prefix):
            for i, child in enumerate(elem):
                tag = _strip_ns(child.tag)
                path = f"{prefix}/{i}"
                if tag == "g":
                    yield from _walk(child, path)
                elif tag in _LEAF_TAGS:
                    yield child, path

        for layer_id in ("artwork",) + LEAD_LAYER_IDS:
            for elem in root.iter():
                if _strip_ns(elem.tag) == "g" and elem.get("id") == layer_id:
                    yield from _walk(elem, layer_id)
                    break

    @staticmethod
    def _stamp_element_paths(root) -> None:
        """Record each override target's path on the element itself.

        Call on the tree exactly as parsed from the file, before
        ``_strip_degenerate_paths`` or stretch tiling: both change the child
        indices that a path is made of, and a positional lookup afterwards
        lands an override on the next sibling (issue #49). A tiled clone
        inherits the stamp, so an override follows the element into every tile.

        An element reached through two layers (a lead group nested inside
        ``artwork``) has two paths; the stamp keeps both, space-separated, as
        the positional walk applied overrides under either.
        """
        attr = ComponentItem._PATH_ATTR
        for elem, path in ComponentItem._iter_layer_leaves(root):
            prev = elem.get(attr)
            elem.set(attr, path if prev is None else f"{prev} {path}")

    @staticmethod
    def _apply_style_overrides(root, style_overrides) -> None:
        """Apply per-element inline style overrides to the SVG tree.

        Parses CSS classes from ``<defs><style>`` to extract original
        property values, then merges overrides on top — producing a
        complete inline ``style=`` attribute that doesn't rely on CSS
        class fallback (which Qt's SVG renderer may not handle correctly).
        """
        import re

        def _strip_ns(tag: str) -> str:
            return tag.split("}", 1)[1] if "}" in tag else tag

        # Parse CSS classes from <defs><style>
        # Handles comma-separated selectors like ".st1, .st2 { ... }"
        css_classes: dict[str, dict[str, str]] = {}
        for elem in root.iter():
            tag = _strip_ns(elem.tag)
            if tag == "style" and elem.text:
                # Match selector block { properties }
                for m in re.finditer(r'([^{}]+)\{([^}]+)\}', elem.text):
                    selectors_str = m.group(1)
                    props_str = m.group(2)
                    props = {}
                    for prop_match in re.finditer(r'([\w-]+)\s*:\s*([^;]+)', props_str):
                        props[prop_match.group(1).strip()] = prop_match.group(2).strip()
                    # Apply to each .className in the selector list
                    for cls_match in re.finditer(r'\.([\w-]+)', selectors_str):
                        cls_name = cls_match.group(1)
                        if cls_name not in css_classes:
                            css_classes[cls_name] = {}
                        css_classes[cls_name].update(props)

        def _get_original_styles(child) -> dict[str, str]:
            """Extract original CSS properties from class, attributes, and inline style."""
            result: dict[str, str] = {}
            # 1) Class-based styles (lowest priority)
            cls_attr = child.get("class", "")
            for cls in cls_attr.split():
                if cls in css_classes:
                    result.update(css_classes[cls])
            # 2) Direct SVG attributes (override class)
            for attr in ("stroke", "fill", "stroke-width", "stroke-linecap",
                         "stroke-linejoin", "stroke-dasharray", "stroke-miterlimit",
                         "opacity", "fill-opacity", "stroke-opacity"):
                val = child.get(attr)
                if val is not None:
                    result[attr] = val
            # 3) Inline style (highest priority)
            existing = child.get("style", "")
            if existing:
                for prop_match in re.finditer(r'([\w-]+)\s*:\s*([^;]+)', existing):
                    result[prop_match.group(1).strip()] = prop_match.group(2).strip()
            return result

        # Map override property names to CSS property names
        _PROP_TO_CSS = {
            'stroke_color': 'stroke',
            'fill_color': 'fill',
            'stroke_width': 'stroke-width',
            'stroke_dasharray': 'stroke-dasharray',
            'stroke_linecap': 'stroke-linecap',
            'opacity': 'opacity',
        }

        def _apply(child, ovr) -> None:
            # Start with original class-based styles
            merged = _get_original_styles(child)
            # Apply overrides on top
            if ovr.stroke_color is not None:
                merged['stroke'] = ovr.stroke_color
            if ovr.fill_color is not None:
                merged['fill'] = ovr.fill_color
            if ovr.stroke_width is not None:
                merged['stroke-width'] = f"{ovr.stroke_width}px"
            if ovr.stroke_dasharray is not None:
                merged['stroke-dasharray'] = ovr.stroke_dasharray
            if ovr.stroke_linecap is not None:
                merged['stroke-linecap'] = ovr.stroke_linecap
            if ovr.opacity is not None:
                merged['opacity'] = str(ovr.opacity)
            # Build complete inline style
            inline = ";".join(f"{k}:{v}" for k, v in merged.items())
            child.set("style", inline)

        attr = ComponentItem._PATH_ATTR
        stamped = [e for e in root.iter() if e.get(attr) is not None]
        ovr_dict = style_overrides.overrides
        if stamped:
            # Paths recorded before the tree was edited (see
            # _stamp_element_paths). Consume the stamps either way so they
            # never reach an export.
            for child in stamped:
                for path in child.attrib.pop(attr).split():
                    ovr = ovr_dict.get(path)
                    if ovr is not None and not ovr.is_empty():
                        _apply(child, ovr)
            return
        if not ovr_dict:
            return
        # Unstamped tree: the caller vouches it still matches the file.
        for child, path in ComponentItem._iter_layer_leaves(root):
            ovr = ovr_dict.get(path)
            if ovr is not None and not ovr.is_empty():
                _apply(child, ovr)

    @staticmethod
    def _shorten_leads_in_svg(root, lead_shortening: dict[str, float],
                               port_positions: list, name_map: dict) -> None:
        """Shorten lead elements per-port based on actual connection angles.

        Searches every recognized lead-layer ID so both the legacy ``leads``
        layer and direction-tagged ``leads-left``/``leads-right``/
        ``leads-top``/``leads-bottom`` layers receive shortening.
        """
        seen: set[int] = set()
        for elem in root.iter():
            tag = elem.tag.split("}")[-1] if "}" in elem.tag else elem.tag
            if tag != "g" or elem.get("id") not in LEAD_LAYER_IDS:
                continue
            # Descendants, not just direct children. Illustrator nests its own
            # sub-groups inside a layer, and 14 shipped components keep their
            # leads two groups deep — ``<g id="leads"><g id="leads1"><g
            # id="leads2"><path/>``. Looking only one level down found a <g>,
            # skipped it, and silently shortened nothing on those parts.
            for child in elem.iter():
                if id(child) in seen:
                    continue  # a tagged lead layer nested inside another
                ctag = child.tag.split("}")[-1] if "}" in child.tag else child.tag
                if ctag == "line":
                    seen.add(id(child))
                    ComponentItem._shorten_line_elem(child, lead_shortening, port_positions, name_map)
                elif ctag == "path":
                    seen.add(id(child))
                    ComponentItem._shorten_path_elem(child, lead_shortening, port_positions, name_map)

    @staticmethod
    def _find_port_at(x: float, y: float, port_positions: list, name_map: dict) -> tuple[str | None, float]:
        """Find which port is at (x, y). Returns (port_name, distance) or (None, inf)."""
        for px, py in port_positions:
            d = (x - px) ** 2 + (y - py) ** 2
            if d < 4.0:
                key = (round(px, 1), round(py, 1))
                return name_map.get(key), d
        return None, float("inf")

    @staticmethod
    def _shorten_line_elem(elem, shortening: dict, positions: list, name_map: dict) -> None:
        x1 = float(elem.get("x1", "0"))
        y1 = float(elem.get("y1", "0"))
        x2 = float(elem.get("x2", "0"))
        y2 = float(elem.get("y2", "0"))

        name1, _ = ComponentItem._find_port_at(x1, y1, positions, name_map)
        if name1 and shortening.get(name1, 0) > 0:
            amt = shortening[name1]
            dx, dy = x2 - x1, y2 - y1
            length = max((dx * dx + dy * dy) ** 0.5, 1e-9)
            elem.set("x1", str(x1 + dx / length * amt))
            elem.set("y1", str(y1 + dy / length * amt))

        name2, _ = ComponentItem._find_port_at(x2, y2, positions, name_map)
        if name2 and shortening.get(name2, 0) > 0:
            amt = shortening[name2]
            dx, dy = x1 - x2, y1 - y2
            length = max((dx * dx + dy * dy) ** 0.5, 1e-9)
            elem.set("x2", str(x2 + dx / length * amt))
            elem.set("y2", str(y2 + dy / length * amt))

    @staticmethod
    def _shorten_path_elem(elem, shortening: dict, positions: list, name_map: dict) -> None:
        import re
        d = elem.get("d", "")
        if not d:
            return
        tokens = re.findall(r'[A-Za-z]|[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?', d)
        if len(tokens) < 4 or tokens[0].upper() != 'M':
            return

        mx, my = float(tokens[1]), float(tokens[2])

        # Check start point (port at the M position)
        name_start, _ = ComponentItem._find_port_at(mx, my, positions, name_map)
        if name_start and shortening.get(name_start, 0) > 0:
            amt = shortening[name_start]
            cmd = tokens[3] if len(tokens) > 3 else ""
            if cmd.upper() == 'H':
                is_relative = cmd == 'h'
                hval = float(tokens[4])
                if is_relative:
                    # M moves inward, shrink relative distance to keep far end fixed
                    sign = 1.0 if hval > 0 else -1.0
                    tokens[1] = str(mx + sign * amt)
                    tokens[4] = str(hval - sign * amt)
                else:
                    sign = 1.0 if hval > mx else -1.0
                    tokens[1] = str(mx + sign * amt)
            elif cmd.upper() == 'V':
                is_relative = cmd == 'v'
                vval = float(tokens[4])
                if is_relative:
                    sign = 1.0 if vval > 0 else -1.0
                    tokens[2] = str(my + sign * amt)
                    tokens[4] = str(vval - sign * amt)
                else:
                    sign = 1.0 if vval > my else -1.0
                    tokens[2] = str(my + sign * amt)
            elem.set("d", " ".join(tokens))
            return

        # Check end point (port at the H/V destination)
        if len(tokens) > 3:
            cmd = tokens[3]
            is_relative = cmd.islower()
            if cmd.upper() == 'H':
                hval = float(tokens[4])
                end_x = mx + hval if is_relative else hval
                name_end, _ = ComponentItem._find_port_at(end_x, my, positions, name_map)
                if name_end and shortening.get(name_end, 0) > 0:
                    amt = shortening[name_end]
                    if is_relative:
                        sign = 1.0 if hval < 0 else -1.0
                        tokens[4] = str(hval + sign * amt)
                    else:
                        sign = 1.0 if mx > hval else -1.0
                        tokens[4] = str(hval + sign * amt)
                    elem.set("d", " ".join(tokens))
            elif cmd.upper() == 'V':
                vval = float(tokens[4])
                end_y = my + vval if is_relative else vval
                name_end, _ = ComponentItem._find_port_at(mx, end_y, positions, name_map)
                if name_end and shortening.get(name_end, 0) > 0:
                    amt = shortening[name_end]
                    if is_relative:
                        sign = 1.0 if vval < 0 else -1.0
                        tokens[4] = str(vval + sign * amt)
                    else:
                        sign = 1.0 if my > vval else -1.0
                        tokens[4] = str(vval + sign * amt)
                    elem.set("d", " ".join(tokens))

    # -- Stretch handle geometry --

    def _h_stretch_handle_rect(self, side: str = "right") -> QRectF | None:
        """Return the bounding rect of a horizontal stretch handle.

        side: 'right' or 'left'
        """
        if (self._def.stretch_v_pos is None and self._def.stretch_v_repeat is None
                and not self._def.decorative):
            return None
        s = STRETCH_HANDLE_SIZE
        y = self._height / 2 - s / 2
        if side == "right":
            x = self._width - s / 2
        else:
            x = -s / 2
        return QRectF(x, y, s, s)

    def _v_stretch_handle_rect(self, side: str = "bottom") -> QRectF | None:
        """Return the bounding rect of a vertical stretch handle.

        side: 'bottom' or 'top'
        """
        if (self._def.stretch_h_pos is None and self._def.stretch_h_repeat is None
                and not self._def.decorative):
            return None
        s = STRETCH_HANDLE_SIZE
        x = self._width / 2 - s / 2
        if side == "bottom":
            y = self._height - s / 2
        else:
            y = -s / 2
        return QRectF(x, y, s, s)

    def _h_stretch_handle_polygon(self, side: str = "right") -> QPolygonF | None:
        """Diamond polygon for a horizontal stretch handle."""
        rect = self._h_stretch_handle_rect(side)
        if rect is None:
            return None
        cx = rect.center().x()
        cy = rect.center().y()
        s = STRETCH_HANDLE_SIZE / 2
        return QPolygonF([
            QPointF(cx, cy - s),
            QPointF(cx + s, cy),
            QPointF(cx, cy + s),
            QPointF(cx - s, cy),
        ])

    def _v_stretch_handle_polygon(self, side: str = "bottom") -> QPolygonF | None:
        """Diamond polygon for a vertical stretch handle."""
        rect = self._v_stretch_handle_rect(side)
        if rect is None:
            return None
        cx = rect.center().x()
        cy = rect.center().y()
        s = STRETCH_HANDLE_SIZE / 2
        return QPolygonF([
            QPointF(cx, cy - s),
            QPointF(cx + s, cy),
            QPointF(cx, cy + s),
            QPointF(cx - s, cy),
        ])

    def _point_in_h_handle(self, local_pos: QPointF) -> str | None:
        """Test if a point is in an H-stretch handle. Returns 'left', 'right', or None."""
        for side in ("right", "left"):
            rect = self._h_stretch_handle_rect(side)
            if rect is None:
                continue
            expanded = rect.adjusted(
                -STRETCH_HANDLE_HIT_MARGIN, -STRETCH_HANDLE_HIT_MARGIN,
                STRETCH_HANDLE_HIT_MARGIN, STRETCH_HANDLE_HIT_MARGIN,
            )
            if expanded.contains(local_pos):
                return side
        return None

    def _point_in_v_handle(self, local_pos: QPointF) -> str | None:
        """Test if a point is in a V-stretch handle. Returns 'top', 'bottom', or None."""
        for side in ("bottom", "top"):
            rect = self._v_stretch_handle_rect(side)
            if rect is None:
                continue
            expanded = rect.adjusted(
                -STRETCH_HANDLE_HIT_MARGIN, -STRETCH_HANDLE_HIT_MARGIN,
                STRETCH_HANDLE_HIT_MARGIN, STRETCH_HANDLE_HIT_MARGIN,
            )
            if expanded.contains(local_pos):
                return side
        return None

    def stretch_handle_cursor(self, scene_pos: QPointF) -> Qt.CursorShape | None:
        """Resize cursor for the stretch handle at *scene_pos*, else None.

        Handles only exist while the component is selected. On an inline
        part the handle sits exactly on a port, which is also where the
        attached wire ends — so items stacked above the component (wires)
        use this to step aside and let the press reach the handle.
        """
        if not self.isSelected():
            return None
        local = self.mapFromScene(scene_pos)
        rotated_90 = (self._rotation_angle % 180) != 0
        if self._point_in_h_handle(local) is not None:
            return Qt.CursorShape.SizeVerCursor if rotated_90 else Qt.CursorShape.SizeHorCursor
        if self._point_in_v_handle(local) is not None:
            return Qt.CursorShape.SizeHorCursor if rotated_90 else Qt.CursorShape.SizeVerCursor
        return None

    # -- QGraphicsItem interface --

    def boundingRect(self) -> QRectF:
        from diagrammer.items.selection_halo import HALO_EXTRA
        margin = max(SELECTION_PEN_WIDTH, STRETCH_HANDLE_SIZE + STRETCH_HANDLE_HIT_MARGIN,
                     2 * HALO_EXTRA) / 2 + 1
        margin = max(margin, self._lead_end_extent() + 1)
        return QRectF(-margin, -margin, self._width + 2 * margin, self._height + 2 * margin)

    # -- Hit-testing: the artwork, not the box (see items/hit_mask.py) --

    def shape(self) -> QPainterPath:
        """The artwork's box, for rectangle queries such as the rubber band.

        Point queries (clicks, hover) go through :meth:`contains` instead.
        """
        path = QPainterPath()
        path.addRect(QRectF(0, 0, self._width, self._height))
        return path

    def _current_hit_mask(self):
        """The ink/body mask for the drawing as currently painted, cached."""
        from diagrammer.items.hit_mask import HitMask
        renderer = self._active_renderer()
        source = getattr(renderer, "_dgm_source", None)
        if source is None or self._width <= 0 or self._height <= 0:
            return None
        key = (self._width, self._height)
        if source is not self._hit_mask_source or key != self._hit_mask_key:
            self._hit_mask = HitMask(source, self._width, self._height)
            self._hit_mask_source = source
            self._hit_mask_key = key
        return self._hit_mask

    def hit_rank(self, local: QPointF, tolerance: float) -> tuple | None:
        """How strongly a click at *local* means this part; lower wins.

        ``None`` when it does not mean this part at all. *tolerance* is
        the ink pick distance in points. See ``hit_mask.best_component_at``.
        """
        from diagrammer.items import hit_mask as hm
        if self.isSelected() and (self._point_in_h_handle(local) is not None
                                  or self._point_in_v_handle(local) is not None):
            return (hm.TIER_HANDLE, 0.0, 0.0)
        area = self._width * self._height
        mask = self._current_hit_mask()
        if mask is None:
            inside = QRectF(0, 0, self._width, self._height).contains(local)
            return (hm.TIER_BODY, 0.0, area) if inside else None
        d = mask.ink_distance(local.x(), local.y(), tolerance)
        if d is not None:
            return (hm.TIER_INK, d, area)
        if mask.in_body(local.x(), local.y()):
            return (hm.TIER_BODY, 0.0, area)
        return None

    def contains(self, point: QPointF) -> bool:
        """True where a click means this part, and no neighbour more.

        Qt answers clicks, hover and ``scene.items(point)`` through this,
        so ranking here keeps all three in agreement.
        """
        from diagrammer.items.hit_mask import best_component_at, pick_tolerance
        scene = self.scene()
        if self.hit_rank(point, pick_tolerance(scene)) is None:
            return False
        if scene is None:
            return True
        return best_component_at(scene, self.mapToScene(point)) is self

    def _wires_by_port(self) -> list[tuple]:
        """``(wire, port)`` for every wire end on one of this part's ports."""
        scene = self.scene()
        if scene is None:
            return []
        from diagrammer.items.connection_item import ConnectionItem
        out = []
        for item in scene.items():
            if not isinstance(item, ConnectionItem):
                continue
            for port in self._ports:
                if item.source_port is port or item.target_port is port:
                    out.append((item, port))
        return out

    def _compute_lead_colors(self, ends=None) -> dict[str, str]:
        """Lead element path -> colour of the wire on that lead's port.

        A lead continues its wire, so it is drawn in the wire's colour; the
        width is left alone on purpose, so a 2 px part on a 3 px wire still
        shows that it came from the other library. With two wires on one
        port the uppermost one decides; a lead shared by two ports (a
        through line) takes the first port's.
        """
        if ends is None:
            ends = self._wires_by_port()
        best: dict[str, tuple] = {}
        for wire, port in ends:
            cur = best.get(port.port_name)
            if cur is None or wire.zValue() > cur[0]:
                best[port.port_name] = (wire.zValue(), wire.line_color.name())
        colors: dict[str, str] = {}
        for pdef in self._def.ports:
            hit = best.get(pdef.name)
            if hit is None:
                continue
            for path in getattr(pdef, "lead_paths", ()) or ():
                colors.setdefault(path, hit[1])
        return colors

    def _compute_lead_shortening(self, ends=None) -> dict[str, float]:
        """Compute per-port lead shortening based on actual connected wires.

        Only shortens a lead when a wire connects perpendicular to it.
        Inline (collinear) connections leave the lead at full length.
        """
        if ends is None:
            ends = self._wires_by_port()

        shortening: dict[str, float] = {}
        from diagrammer.items.connection_item import ConnectionItem

        # Two or more wires on one lead end make a tee there: the lead
        # stays whole and every wire stops square on its end, instead of
        # each rounding into the lead as if it were the only one.
        per_port: dict[int, int] = {}
        for _item, port in ends:
            per_port[id(port)] = per_port.get(id(port), 0) + 1

        for item, port in ends:
            if per_port[id(port)] > 1:
                continue
            is_source = item.source_port is port
            is_target = item.target_port is port
            # A curve leaves along the lead (no corner to round), and an
            # arrowhead ends the wire short of the port: neither fills a
            # gap the lead would leave.
            if getattr(item, "is_curve", False) or item._head_at(0 if is_source else 1):
                continue

            # Get the wire's ROUTE direction at this port (before approach
            # segments are added, to avoid circular dependency).
            # Use key_points: [source_port, *waypoints, target_port]
            kps = item._key_points()
            if len(kps) < 2:
                continue

            if is_source:
                seg_dx = kps[1].x() - kps[0].x()
                seg_dy = kps[1].y() - kps[0].y()
            else:
                seg_dx = kps[-1].x() - kps[-2].x()
                seg_dy = kps[-1].y() - kps[-2].y()

            seg_len = (seg_dx ** 2 + seg_dy ** 2) ** 0.5
            if seg_len < 1e-6:
                # Zero-length wire end has no direction: leave the
                # lead whole (ConnectionItem._add_lead_approach adds
                # no stub to fill a gap either).
                continue
            seg_nx = seg_dx / seg_len
            seg_ny = seg_dy / seg_len

            # Get the lead's approach direction (in scene coords)
            adx, ady = ConnectionItem._get_scene_approach(port)
            if abs(adx) + abs(ady) == 0:
                continue

            # Dot product: if aligned (collinear), don't shorten
            dot = abs(adx * seg_nx + ady * seg_ny)
            if dot > 0.5:
                continue  # wire is inline with lead — no shortening

            # Wire is perpendicular — shorten by 2*radius so
            # build_rounded_path can apply the full corner radius.
            # The wire's own radius, not the app default: a wire
            # styled with square corners (the vacuum pipes) draws no
            # arc, and a lead cut back for one leaves a gap.
            radius = item.corner_radius
            if radius > 0:
                shortening[port.port_name] = radius * 2.0

        return shortening

    def refresh_lead_shortening(self) -> None:
        """Recompute lead shortening and lead colours from the current
        connections.

        Call this from update_connections(), NOT from paint().
        """
        ends = self._wires_by_port()
        colors = self._compute_lead_colors(ends)
        if colors != self._auto_lead_colors:
            self._auto_lead_colors = colors
            self._invalidate_renderers()  # also forgets the shortened one
        shortening = self._compute_lead_shortening(ends)
        if shortening != self._cached_lead_shortening:
            self._cached_lead_shortening = shortening
            if shortening:
                port_positions = [(p.name, p.x, p.y) for p in self._def.ports]
                self._lead_renderer = svg_renderer(self._prepare_svg_bytes(
                    self._def.svg_path,
                    lead_shortening=shortening,
                    port_positions=port_positions,
                    style_overrides=self._render_overrides(),
                    flip_h=self._flip_h, flip_v=self._flip_v,
                    rotation=self._rotation_angle,
                ))
            else:
                self._lead_renderer = None
            self.update()  # schedule repaint with new renderer

    def _get_lead_renderer(self) -> QSvgRenderer:
        """Return the cached lead renderer (computed by refresh_lead_shortening)."""
        return self._lead_renderer if self._lead_renderer else self._renderer

    def _active_renderer(self) -> QSvgRenderer:
        """The renderer ``paint`` draws with: stretched, lead-shortened or plain."""
        cdef = self._def
        if cdef.decorative:
            # Decorative: just scale the SVG to fit the current size
            return self._renderer
        if ((cdef.stretch_v_pos is not None or cdef.stretch_v_repeat is not None) and self._stretch_dx != 0.0) or \
           ((cdef.stretch_h_pos is not None or cdef.stretch_h_repeat is not None) and self._stretch_dy != 0.0):
            return self._get_stretched_renderer()
        # Use dynamically shortened leads based on actual connections
        return self._get_lead_renderer()

    def paint(self, painter: QPainter, option: QStyleOptionGraphicsItem, widget: QWidget | None = None) -> None:
        target_rect = QRectF(0, 0, self._width, self._height)
        renderer = self._active_renderer()

        # Selection is a halo that follows the artwork, drawn beneath it like
        # a wire's (suppressed for grouped items — the view draws the group box).
        selected = self.isSelected() and not self._group_id
        if selected or getattr(self, "_part_editor_open", False):
            self._halo.paint(painter, renderer, target_rect)
        elif self._hovered and widget is not None and not self._group_id:
            # Hover preview: a faint halo on the part a click here would
            # pick. Only on screen (``widget`` is None when the scene is
            # rendered for an export).
            from diagrammer.items.selection_halo import HOVER_ALPHA
            self._halo.paint(painter, renderer, target_rect, alpha=HOVER_ALPHA)

        renderer.render(painter, target_rect)
        self._paint_lead_end_markers(painter)

        if selected:
            self._paint_stretch_handles(painter)

    def _get_stretched_renderer(self) -> QSvgRenderer:
        """Create a QSvgRenderer from SVG with coordinates shifted past the break.

        This modifies the actual SVG geometry — shifting all X/Y coordinates
        beyond the break line by the stretch amount — producing pure vector output.
        The result is cached and only rebuilt when the stretch amount changes.
        """
        overrides = self._render_overrides()
        cache_key = (self._stretch_dx, self._stretch_dy, hash(overrides),
                     self._flip_h, self._flip_v, self._rotation_angle,
                     polarity_inverted())
        if (hasattr(self, '_stretched_cache_key')
                and self._stretched_cache_key == cache_key
                and hasattr(self, '_stretched_renderer_cache')):
            return self._stretched_renderer_cache

        import re
        import xml.etree.ElementTree as ET

        from diagrammer.io.svg_parse import parse_svg

        cdef = self._def
        tree = parse_svg(cdef.svg_path)
        root = tree.getroot()
        # Before the strip, shift and tiling below move siblings (#49).
        if not overrides.is_empty():
            self._stamp_element_paths(root)

        # Update the viewBox to the stretched size
        vb = root.get("viewBox", "")
        if vb:
            parts = vb.replace(",", " ").split()
            if len(parts) == 4:
                root.set("viewBox", f"{parts[0]} {parts[1]} {self._width} {self._height}")

        # Hide ports/labels/stretch layers
        for elem in root.iter():
            tag = elem.tag.split("}")[-1] if "}" in elem.tag else elem.tag
            if tag == "g" and elem.get("id") in ("ports", "labels", "stretch", "snap", "decorative"):
                elem.set("display", "none")

        # This path re-parses the file instead of going through
        # _prepare_svg_bytes, so it needs the same cleanup — otherwise a
        # stretched component is the one kind that still exports Illustrator's
        # stray anchor points.
        ComponentItem._strip_degenerate_paths(root)

        # Determine stretch mode: gap (single break) or repeat (two breaks)
        v_repeat = cdef.stretch_v_repeat  # (x1, x2) or None
        h_repeat = cdef.stretch_h_repeat  # (y1, y2) or None
        bx = cdef.stretch_v_pos
        by = cdef.stretch_h_pos
        dx = self._stretch_dx
        dy = self._stretch_dy

        def _find_layer(layer_id):
            for e in root.iter():
                t = e.tag.split("}")[-1] if "}" in e.tag else e.tag
                if t == "g" and e.get("id") == layer_id:
                    return e
            return None

        artwork = _find_layer("artwork")
        leads = _find_layer("leads")  # legacy: per-coord shifted
        # Direction-tagged leads (new convention): translated as a whole.
        # leads-left / leads-top stay anchored; leads-right / leads-bottom
        # ride with the moving port via a group transform — no coord sniffing.
        leads_right = _find_layer("leads-right")
        leads_bottom = _find_layer("leads-bottom")

        # Track total per-axis stretch deltas so we can translate
        # direction-tagged lead layers after the per-coord shift logic runs.
        total_dx = 0.0
        total_dy = 0.0

        if v_repeat and dx != 0:
            import copy
            tile_w = v_repeat[1] - v_repeat[0]
            if tile_w > 0:
                n_extra = max(0, int(round(dx / tile_w)))
                total_growth = n_extra * tile_w
                total_dx = total_growth
                # Snapshot ORIGINAL artwork children BEFORE shift (for clean tile cloning)
                orig_artwork = [copy.deepcopy(c) for c in artwork] if artwork is not None else None
                # Shift elements past break2 to make room for tiles (both
                # layers).  Repeat stretch must not deform artwork, so translate
                # far-side subpaths as rigid units (rigid=True).
                for layer in (artwork, leads):
                    if layer is not None:
                        self._shift_svg_element(layer, v_repeat[1], None, total_growth, 0, rigid=True)
                # Tile only the artwork layer; leads are connection paths and
                # should translate as a whole, not be cloned per slot.
                if artwork is not None:
                    self._tile_layer_elements(root, artwork, "x",
                                              v_repeat[0], v_repeat[1],
                                              n_extra, total_growth,
                                              orig_artwork)
        elif bx is not None and dx != 0:
            total_dx = dx
            for layer in (artwork, leads):
                if layer is not None:
                    self._shift_svg_element(layer, bx, None, dx, 0)

        if h_repeat and dy != 0:
            import copy
            tile_h = h_repeat[1] - h_repeat[0]
            if tile_h > 0:
                n_extra = max(0, int(round(dy / tile_h)))
                total_growth = n_extra * tile_h
                total_dy = total_growth
                orig_artwork = [copy.deepcopy(c) for c in artwork] if artwork is not None else None
                for layer in (artwork, leads):
                    if layer is not None:
                        self._shift_svg_element(layer, None, h_repeat[1], 0, total_growth, rigid=True)
                if artwork is not None:
                    self._tile_layer_elements(root, artwork, "y",
                                              h_repeat[0], h_repeat[1],
                                              n_extra, total_growth,
                                              orig_artwork)
        elif by is not None and dy != 0:
            total_dy = dy
            for layer in (artwork, leads):
                if layer is not None:
                    self._shift_svg_element(layer, None, by, 0, dy)

        # Apply group translation to direction-tagged lead layers.
        # The whole layer rides with its port — no per-coordinate shifting,
        # so authors don't have to worry about path commands straddling a
        # break line. leads-left / leads-top stay anchored.
        if leads_right is not None and total_dx != 0:
            self._prepend_transform(leads_right, f"translate({total_dx},0)")
        if leads_bottom is not None and total_dy != 0:
            self._prepend_transform(leads_bottom, f"translate(0,{total_dy})")

        # Keep baked lettering readable (see _apply_upright)
        self._apply_upright(root, self._flip_h, self._flip_v, self._rotation_angle)

        # Inline CSS url() references (see _prepare_svg_bytes)
        self._inline_css_url_refs(root)

        # Apply per-instance style overrides
        if not overrides.is_empty():
            self._apply_style_overrides(root, overrides)

        leads_beneath_artwork(root)

        svg_bytes = ET.tostring(root, encoding="unicode").encode("utf-8")
        renderer = svg_renderer(svg_bytes)
        self._stretched_cache_key = cache_key
        self._stretched_renderer_cache = renderer
        return renderer

    @classmethod
    def _tile_layer_elements(cls, root, layer_elem, axis: str,
                              break1: float, break2: float,
                              n_extra: int, total_growth: float,
                              original_children: list | None = None) -> None:
        """Tile the repeat region by cloning ``<g id="tile">`` groups.

        Looks for child groups with ``id="tile"`` within the layer.
        These contain the geometry that should be repeated. Each clone
        is translated by one tile width into the gap.

        If no ``<g id="tile">`` is found, falls back to cloning all
        layer children with clipPath clipping.

        Args:
            root: The SVG root element.
            layer_elem: The <g> element (artwork or leads layer).
            axis: 'x' for horizontal tiling, 'y' for vertical tiling.
            break1, break2: The repeat region boundaries.
            n_extra: Number of additional copies to insert.
            total_growth: Total stretch amount.
            original_children: Pre-shift deep copies of layer children.
        """
        import copy
        import xml.etree.ElementTree as ET

        if n_extra <= 0:
            return

        tile_size = break2 - break1

        def _strip_ns(tag):
            return tag.split("}", 1)[1] if "}" in tag else tag

        ns = ""
        if "}" in root.tag:
            ns = root.tag.split("}")[0] + "}"

        # Find <g id="tile"> groups in the pre-shift snapshot
        source = original_children if original_children else list(layer_elem)
        tile_groups = []
        for child in source:
            if _strip_ns(child.tag) == "g" and child.get("id") == "tile":
                tile_groups.append(child)
            # Also search one level deeper
            for sub in child:
                if _strip_ns(sub.tag) == "g" and sub.get("id") == "tile":
                    tile_groups.append(sub)

        if tile_groups:
            # Clone only the tile groups, translated into each slot
            for i in range(1, n_extra + 1):
                offset = tile_size * i
                for tg in tile_groups:
                    clone = copy.deepcopy(tg)
                    # Wrap in a translated group
                    wrapper = ET.SubElement(layer_elem, f"{ns}g")
                    if axis == "x":
                        wrapper.set("transform", f"translate({offset},0)")
                    else:
                        wrapper.set("transform", f"translate(0,{offset})")
                    wrapper.append(clone)
        else:
            # Fallback: clone all children with clipPath
            defs = None
            for child in root:
                if _strip_ns(child.tag) == "defs":
                    defs = child
                    break
            if defs is None:
                defs = ET.SubElement(root, f"{ns}defs")

            layer_id = layer_elem.get("id", "layer")
            for i in range(1, n_extra + 1):
                offset = break2 - break1 + (i - 1) * tile_size
                clip_id = f"_tile_{layer_id}_{i}"
                clip_elem = ET.SubElement(defs, f"{ns}clipPath")
                clip_elem.set("id", clip_id)
                clip_rect = ET.SubElement(clip_elem, f"{ns}rect")
                slot_pos = break2 + (i - 1) * tile_size
                big = 5000.0
                if axis == "x":
                    clip_rect.set("x", f"{slot_pos}")
                    clip_rect.set("y", f"-{big}")
                    clip_rect.set("width", f"{tile_size}")
                    clip_rect.set("height", f"{2 * big}")
                else:
                    clip_rect.set("x", f"-{big}")
                    clip_rect.set("y", f"{slot_pos}")
                    clip_rect.set("width", f"{2 * big}")
                    clip_rect.set("height", f"{tile_size}")

                wrapper = ET.SubElement(layer_elem, f"{ns}g")
                if axis == "x":
                    wrapper.set("transform", f"translate({offset},0)")
                else:
                    wrapper.set("transform", f"translate(0,{offset})")
                wrapper.set("clip-path", f"url(#{clip_id})")
                for orig in source:
                    clone = copy.deepcopy(orig)
                    wrapper.append(clone)

    @classmethod
    def _shift_svg_element(cls, elem, bx, by, dx, dy, rigid: bool = False) -> None:
        """Recursively shift SVG element coordinates past the break lines.

        ``rigid`` selects the path-shift mode: ``False`` deforms geometry that
        straddles the break (gap stretch); ``True`` translates each subpath as a
        whole when it starts past the break (repeat/tile stretch — see
        :meth:`_shift_path_coords`).  Only ``path``/``polyline``/``polygon``
        honour ``rigid``; simple primitives shift per coordinate either way.
        """
        import re

        tag = elem.tag.split("}")[-1] if "}" in elem.tag else elem.tag

        # Process coordinate attributes based on element type
        if tag == "line":
            cls._shift_attr(elem, "x1", bx, dx)
            cls._shift_attr(elem, "x2", bx, dx)
            cls._shift_attr(elem, "y1", by, dy)
            cls._shift_attr(elem, "y2", by, dy)
        elif tag == "rect":
            x = float(elem.get("x", "0"))
            w = float(elem.get("width", "0"))
            if bx is not None and dx != 0:
                if x > bx:
                    # Entire rect beyond break — shift
                    elem.set("x", str(x + dx))
                elif x + w > bx:
                    # Rect spans break — extend width
                    elem.set("width", str(w + dx))
            y = float(elem.get("y", "0"))
            h = float(elem.get("height", "0"))
            if by is not None and dy != 0:
                if y > by:
                    elem.set("y", str(y + dy))
                elif y + h > by:
                    elem.set("height", str(h + dy))
        elif tag == "circle":
            cls._shift_attr(elem, "cx", bx, dx)
            cls._shift_attr(elem, "cy", by, dy)
        elif tag == "ellipse":
            cls._shift_attr(elem, "cx", bx, dx)
            cls._shift_attr(elem, "cy", by, dy)
        elif tag in ("path", "polyline", "polygon"):
            d = elem.get("d") or elem.get("points")
            if d and bx is not None and dx != 0:
                elem.set("d" if tag == "path" else "points",
                         cls._shift_path_coords(d, bx, dx, axis="x", rigid=rigid))
            d2 = elem.get("d") or elem.get("points")
            if d2 and by is not None and dy != 0:
                elem.set("d" if tag == "path" else "points",
                         cls._shift_path_coords(d2, by, dy, axis="y", rigid=rigid))

        # Recurse into child elements (g, etc.)
        for child in elem:
            cls._shift_svg_element(child, bx, by, dx, dy, rigid)

    @staticmethod
    def _prepend_transform(elem, transform_str: str) -> None:
        """Prepend ``transform_str`` to the element's transform attribute.

        SVG composes transforms left-to-right, so prepending makes the new
        translate apply *after* any existing transform — i.e., it shifts
        the already-transformed layer in the parent's coord system.
        """
        existing = (elem.get("transform") or "").strip()
        elem.set("transform", f"{transform_str} {existing}".strip())

    @staticmethod
    def _shift_attr(elem, attr: str, break_pos: float | None, delta: float) -> None:
        """Shift a numeric attribute if its value exceeds break_pos."""
        if break_pos is None or delta == 0:
            return
        val_str = elem.get(attr)
        if val_str is None:
            return
        try:
            val = float(val_str)
            if val > break_pos:
                elem.set(attr, str(val + delta))
        except ValueError:
            pass

    @staticmethod
    def _shift_path_coords(d: str, break_pos: float, delta: float,
                           axis: str = "x", rigid: bool = False) -> str:
        """Shift path coordinates relative to ``break_pos`` along ``axis``.

        The path is first **normalized to absolute coordinates** (Illustrator
        exports one absolute ``moveto`` + *relative* commands, so raw shifting
        would only move the lone moveto).  The shift then depends on ``rigid``:

        * ``rigid=False`` — **gap stretch**.  Every absolute coordinate past
          ``break_pos`` moves; coordinates before it stay.  A subpath that
          straddles the break therefore *deforms* to fill the opening gap, which
          is exactly what a single-break stretch wants.
        * ``rigid=True`` — **repeat (tile) stretch**.  A repeat stretch never
          deforms artwork: the tile region is cloned and everything beyond the
          far break must ride out *intact*.  So each subpath is treated as a
          unit — translated whole iff it *starts* (its ``moveto``) past the
          break, otherwise left alone.  This mirrors the original working
          behaviour (which relied on the moveto being the only absolute coord)
          without being fooled by control points that overshoot the break.

        The decision is made **per subpath**, so a single ``d`` with several
        ``M`` segments handles each independently.  Handles M, L, H, V, C, S, Q,
        T, A and Z (both cases).  Output is always absolute, so re-running is
        idempotent for coordinates no longer crossing the break.
        """
        import re

        tokens = re.findall(r'[A-Za-z]|[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?', d)

        def fmt(v: float) -> str:
            v = round(v, 4)
            return str(int(v)) if v == int(v) else str(v)

        # No command letters => polyline/polygon "points": bare "x y x y ..."
        # pairs, already absolute.  (Points lists have no subpaths/movetos, so
        # rigid mode falls back to per-coordinate — a polyline that needs to
        # ride a tile boundary would be authored as a path.)
        has_commands = any(t.isalpha() for t in tokens)
        if not has_commands:
            want_x = (axis == "x")
            out = []
            for i, token in enumerate(tokens):
                val = float(token)
                if (i % 2 == 0) == want_x and val > break_pos:
                    val += delta
                out.append(fmt(val))
            return " ".join(out)

        cmd_args = {'M': 2, 'L': 2, 'H': 1, 'V': 1, 'C': 6, 'S': 4,
                    'Q': 4, 'T': 2, 'A': 7, 'Z': 0}
        # Argument indices holding X / Y coords for each (absolute) command.
        # For A (elliptical arc) only the final endpoint (indices 5, 6) is a
        # coordinate; rx/ry/rotation/flags must never be shifted.
        x_indices = {'M': {0}, 'L': {0}, 'H': {0}, 'V': set(), 'C': {0, 2, 4},
                     'S': {0, 2}, 'Q': {0, 2}, 'T': {0}, 'A': {5}}
        y_indices = {'M': {1}, 'L': {1}, 'H': set(), 'V': {0}, 'C': {1, 3, 5},
                     'S': {1, 3}, 'Q': {1, 3}, 'T': {1}, 'A': {6}}
        idx_map = x_indices if axis == "x" else y_indices

        # Pass 1: normalize to absolute, building a flat command list of
        # (letter, args).  Track, per subpath, the (command, arg) references to
        # its target-axis coords and the subpath's starting moveto coord.
        commands: list[tuple[str, list[float]]] = []
        subpaths: list[tuple[float, list[tuple[int, int]]]] = []
        cur_refs: list[tuple[int, int]] = []
        cur_start = 0.0

        cx = cy = sx = sy = 0.0   # current point; subpath start (for Z)
        i = 0
        n = len(tokens)
        cmd = ""

        def close_subpath() -> None:
            nonlocal cur_refs
            if cur_refs:
                subpaths.append((cur_start, cur_refs))
                cur_refs = []

        while i < n:
            tok = tokens[i]
            if tok.isalpha():
                cmd = tok
                i += 1
                if cmd in ("Z", "z"):
                    commands.append(("Z", []))
                    cx, cy = sx, sy
                continue
            if not cmd:
                i += 1
                continue

            U = cmd.upper()
            rel = cmd.islower()
            k = cmd_args.get(U, 0)
            if k == 0 or i + k > n:
                i += 1
                continue
            args = [float(tokens[i + j]) for j in range(k)]
            i += k

            # Convert this command's args to absolute; record the endpoint
            # (used to keep relative conversion of later commands anchored to
            # the original geometry).
            if U in ("M", "L", "T"):
                if rel:
                    args[0] += cx
                    args[1] += cy
                nx, ny = args[0], args[1]
            elif U == "H":
                if rel:
                    args[0] += cx
                nx, ny = args[0], cy
            elif U == "V":
                if rel:
                    args[0] += cy
                nx, ny = cx, args[0]
            elif U in ("C", "S", "Q"):
                if rel:
                    for j in range(0, k, 2):
                        args[j] += cx
                        args[j + 1] += cy
                nx, ny = args[k - 2], args[k - 1]
            elif U == "A":
                if rel:
                    args[5] += cx
                    args[6] += cy
                nx, ny = args[5], args[6]
            else:
                nx, ny = cx, cy

            if U == "M":
                close_subpath()
                sx, sy = nx, ny
                cur_start = nx if axis == "x" else ny

            ci = len(commands)
            commands.append((U, args))
            for j in idx_map.get(U, set()):
                cur_refs.append((ci, j))

            cx, cy = nx, ny
            if U == "M":
                # Implicit coordinate pairs after a moveto are lineto's.
                cmd = "l" if rel else "L"
        close_subpath()

        # Pass 2: apply the shift per subpath.
        if delta != 0:
            for start, refs in subpaths:
                if rigid:
                    # Whole-unit translate iff the subpath starts past the break.
                    if start > break_pos:
                        for (ci, j) in refs:
                            commands[ci][1][j] += delta
                else:
                    # Gap stretch: move only coordinates past the break.
                    for (ci, j) in refs:
                        if commands[ci][1][j] > break_pos:
                            commands[ci][1][j] += delta

        out: list[str] = []
        for letter, args in commands:
            out.append(letter)
            out.extend(fmt(a) for a in args)
        return " ".join(out)

    def _paint_stretch_handles(self, painter: QPainter) -> None:
        """Draw stretch handles on both ends when selected and stretchable."""
        arrow_pen = QPen(QColor(100, 60, 0), 1.5)
        a = STRETCH_HANDLE_SIZE * 0.25

        # Horizontal stretch handles (left and right edges)
        for side in ("left", "right"):
            poly = self._h_stretch_handle_polygon(side)
            if poly is None:
                continue
            painter.setPen(STRETCH_HANDLE_PEN)
            hovered = (side == "right" and self._stretch_h_handle_hovered) or \
                      (side == "left" and getattr(self, '_stretch_h_left_hovered', False))
            painter.setBrush(STRETCH_HANDLE_HOVER_COLOR if hovered else STRETCH_HANDLE_COLOR)
            painter.drawPolygon(poly)
            cx = poly.boundingRect().center().x()
            cy = poly.boundingRect().center().y()
            painter.setPen(arrow_pen)
            painter.drawLine(QPointF(cx - a, cy), QPointF(cx + a, cy))

        # Vertical stretch handles (top and bottom edges)
        for side in ("top", "bottom"):
            poly = self._v_stretch_handle_polygon(side)
            if poly is None:
                continue
            painter.setPen(STRETCH_HANDLE_PEN)
            hovered = (side == "bottom" and self._stretch_v_handle_hovered) or \
                      (side == "top" and getattr(self, '_stretch_v_top_hovered', False))
            painter.setBrush(STRETCH_HANDLE_HOVER_COLOR if hovered else STRETCH_HANDLE_COLOR)
            painter.drawPolygon(poly)
            cx = poly.boundingRect().center().x()
            cy = poly.boundingRect().center().y()
            painter.setPen(arrow_pen)
            painter.drawLine(QPointF(cx, cy - a), QPointF(cx, cy + a))

    # -- Stretch handle interaction --

    def _snap_stretch_to_grid(self, value: float) -> float:
        """Snap a stretch delta to grid increments."""
        scene = self.scene()
        if scene is None:
            return value
        views = scene.views()
        if not views:
            return value
        view = views[0]
        if not getattr(view, '_snap_enabled', True):
            return value
        spacing = view.grid_spacing
        return round(value / spacing) * spacing

    def mouseDoubleClickEvent(self, event) -> None:
        """Double-click opens the Edit Part window on this placed part.

        Not here, though: on the button's release. A window that opens while
        the button is still down takes focus, the release goes to it, and the
        scene is left believing this part is mid-press, so the next click on
        empty canvas is swallowed and the part cannot be deselected.
        """
        if event.button() == Qt.MouseButton.LeftButton:
            self._edit_part_on_release = True
            event.accept()
            return
        super().mouseDoubleClickEvent(event)

    def _open_part_editor(self) -> None:
        from diagrammer.panels.part_editor import open_part_editor
        try:
            scene = self.scene()
        except RuntimeError:        # deleted before the timer fired
            return
        if scene is None:
            return
        views = scene.views()
        open_part_editor(self, views[0].window() if views else None)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self.isSelected():
            local_pos = event.pos()

            # Check horizontal stretch handles (left or right)
            h_side = self._point_in_h_handle(local_pos)
            if h_side is not None:
                self._dragging_stretch_h = True
                self._stretch_drag_side = h_side  # 'left' or 'right'
                self._stretch_drag_start_pos = event.scenePos()
                self._stretch_drag_start_dx = self._stretch_dx
                self._stretch_drag_start_dy = self._stretch_dy
                self._stretch_drag_start_comp_pos = QPointF(self.pos())
                event.accept()
                return

            # Check vertical stretch handles (top or bottom)
            v_side = self._point_in_v_handle(local_pos)
            if v_side is not None:
                self._dragging_stretch_v = True
                self._stretch_drag_side = v_side  # 'top' or 'bottom'
                self._stretch_drag_start_pos = event.scenePos()
                self._stretch_drag_start_dx = self._stretch_dx
                self._stretch_drag_start_dy = self._stretch_dy
                self._stretch_drag_start_comp_pos = QPointF(self.pos())
                event.accept()
                return

        super().mousePressEvent(event)

    def _stretch_scene_axis(self, axis: str) -> QPointF:
        """Get the scene-space direction of a local stretch axis.

        Returns a unit vector in scene space that corresponds to the
        local x-axis (for 'h') or y-axis (for 'v'), accounting for
        the component's rotation and flip.
        """
        origin = self.mapToScene(QPointF(0, 0))
        if axis == "h":
            tip = self.mapToScene(QPointF(1, 0))
        else:
            tip = self.mapToScene(QPointF(0, 1))
        dx = tip.x() - origin.x()
        dy = tip.y() - origin.y()
        length = max((dx * dx + dy * dy) ** 0.5, 1e-9)
        return QPointF(dx / length, dy / length)

    def mouseMoveEvent(self, event) -> None:
        if self._dragging_stretch_h and self._stretch_drag_start_pos is not None:
            # Project scene-space drag delta onto the stretch axis direction
            scene_delta = event.scenePos() - self._stretch_drag_start_pos
            axis_dir = self._stretch_scene_axis("h")
            projected = scene_delta.x() * axis_dir.x() + scene_delta.y() * axis_dir.y()

            side = getattr(self, '_stretch_drag_side', 'right')
            if side == "left":
                raw_dx = self._stretch_drag_start_dx - projected
            else:
                raw_dx = self._stretch_drag_start_dx + projected
            snapped_dx = self._snap_stretch_to_grid(raw_dx)
            self.set_stretch(snapped_dx, self._stretch_dy)

            if side == "left":
                # Use the post-clamp stretch value so position tracks the
                # actual width change (set_stretch may snap to tile multiples
                # and clamp at zero for repeat mode).
                growth = self._stretch_dx - self._stretch_drag_start_dx
                scene_offset = QPointF(axis_dir.x() * growth, axis_dir.y() * growth)
                start_pos = getattr(self, '_stretch_drag_start_comp_pos', self.pos())
                self.setPos(start_pos - scene_offset)

            if self.scene():
                from diagrammer.canvas.scene import DiagramScene
                scene = self.scene()
                if isinstance(scene, DiagramScene):
                    scene.update_connections()
            event.accept()
            return

        if self._dragging_stretch_v and self._stretch_drag_start_pos is not None:
            scene_delta = event.scenePos() - self._stretch_drag_start_pos
            axis_dir = self._stretch_scene_axis("v")
            projected = scene_delta.x() * axis_dir.x() + scene_delta.y() * axis_dir.y()

            side = getattr(self, '_stretch_drag_side', 'bottom')
            if side == "top":
                raw_dy = self._stretch_drag_start_dy - projected
            else:
                raw_dy = self._stretch_drag_start_dy + projected
            snapped_dy = self._snap_stretch_to_grid(raw_dy)
            self.set_stretch(self._stretch_dx, snapped_dy)

            if side == "top":
                growth = self._stretch_dy - self._stretch_drag_start_dy
                scene_offset = QPointF(axis_dir.x() * growth, axis_dir.y() * growth)
                start_pos = getattr(self, '_stretch_drag_start_comp_pos', self.pos())
                self.setPos(start_pos - scene_offset)

            if self.scene():
                from diagrammer.canvas.scene import DiagramScene
                scene = self.scene()
                if isinstance(scene, DiagramScene):
                    scene.update_connections()
            event.accept()
            return

        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        if getattr(self, "_edit_part_on_release", False):
            self._edit_part_on_release = False
            super().mouseReleaseEvent(event)
            # After the view has finished with this release too.
            views = self.scene().views() if self.scene() else []
            if views:
                QTimer.singleShot(0, views[0], self._open_part_editor)
            return
        if self._dragging_stretch_h or self._dragging_stretch_v:
            # Push undo command for the stretch change
            old_dx = self._stretch_drag_start_dx
            old_dy = self._stretch_drag_start_dy
            new_dx = self._stretch_dx
            new_dy = self._stretch_dy

            self._dragging_stretch_h = False
            self._dragging_stretch_v = False
            self._stretch_drag_start_pos = None

            if old_dx != new_dx or old_dy != new_dy:
                from diagrammer.commands.stretch_command import StretchComponentCommand
                scene = self.scene()
                if scene and hasattr(scene, 'undo_stack'):
                    cmd = StretchComponentCommand(self, old_dx, old_dy, new_dx, new_dy)
                    scene.undo_stack.push(cmd)

            event.accept()
            return

        super().mouseReleaseEvent(event)

    def snap_point_offset(self) -> QPointF:
        """Scene-space offset from ``pos()`` to the point that should sit on
        the grid: the chosen snap anchor port if one is set, else the first
        port, else the component's centre."""
        if self._snap_anchor_offset is not None:
            return QPointF(self._snap_anchor_offset)
        if self._ports:
            return self.transform().map(QPointF(self._ports[0].pos()))
        return self.transform().map(QPointF(self._width / 2, self._height / 2))

    def grid_aligned_pos(self, pos: QPointF, spacing: float) -> QPointF:
        """The position nearest *pos* that puts the snap point on the grid.

        Snapping is an input concern: the drag pipeline and the library
        drop call this; a programmatic ``setPos`` never snaps.
        """
        from diagrammer.canvas.grid import snap_to_grid
        offset = self.snap_point_offset()
        point = pos + offset
        return pos + (snap_to_grid(point, spacing) - point)

    def itemChange(self, change, value):
        if change == QGraphicsItem.GraphicsItemChange.ItemSelectedHasChanged:
            self._update_port_visibility()
        elif change == QGraphicsItem.GraphicsItemChange.ItemSceneHasChanged:
            # The document's "hide labels" flag lives on the scene.
            self.refresh_labels()
        return super().itemChange(change, value)

    # -- Port visibility --

    def show_all_ports(self) -> None:
        """Force all ports visible (used during connection mode)."""
        for port in self._ports:
            port.setVisible(True)

    def restore_port_visibility(self) -> None:
        """Restore normal port visibility rules."""
        self._update_port_visibility()

    def _update_port_visibility(self) -> None:
        visible = self.isSelected() or self._hovered
        for port in self._ports:
            # Alignment-selected ports stay visible regardless
            if port.is_alignment_selected:
                port.setVisible(True)
            else:
                port.setVisible(visible)

    _hovered: bool = False

    def hoverEnterEvent(self, event) -> None:
        self._hovered = True
        self._update_port_visibility()
        self.update()
        super().hoverEnterEvent(event)

    def hoverLeaveEvent(self, event) -> None:
        self._hovered = False
        self._update_port_visibility()
        self.update()
        self._stretch_h_handle_hovered = False
        self._stretch_v_handle_hovered = False
        super().hoverLeaveEvent(event)

    def hoverMoveEvent(self, event) -> None:
        """Track hover state over stretch handles and update cursor."""
        local_pos = event.pos()
        old_h = self._stretch_h_handle_hovered
        old_v = self._stretch_v_handle_hovered

        h_side = self._point_in_h_handle(local_pos) if self.isSelected() else None
        v_side = self._point_in_v_handle(local_pos) if self.isSelected() else None

        self._stretch_h_handle_hovered = h_side == "right"
        self._stretch_h_left_hovered = h_side == "left"
        self._stretch_v_handle_hovered = v_side == "bottom"
        self._stretch_v_top_hovered = v_side == "top"

        # Swap cursor direction when rotated 90/270 degrees
        rotated_90 = (self._rotation_angle % 180) != 0
        if h_side is not None:
            self.setCursor(Qt.CursorShape.SizeVerCursor if rotated_90 else Qt.CursorShape.SizeHorCursor)
        elif v_side is not None:
            self.setCursor(Qt.CursorShape.SizeHorCursor if rotated_90 else Qt.CursorShape.SizeVerCursor)
        else:
            self.unsetCursor()

        # Repaint if hover state changed (to show hover color on handle)
        if old_h != self._stretch_h_handle_hovered or old_v != self._stretch_v_handle_hovered:
            self.update()

        super().hoverMoveEvent(event)
