"""Compound manifest — save/load/instantiate a selection as a structural recipe.

A ``.dgmcomp`` file is a JSON manifest describing the sub-items that make up
a compound (components, connections, junctions, shapes, annotations) plus
their per-instance state (rotation, flip, stretch, style overrides, group
nesting).  Positions are stored relative to the compound's local origin
(top-left of the union bounding rect of the selection at save time).

When the user drops a compound from the library, every sub-item is
re-instantiated as a real, independent scene item — meaning stretchable
sub-components remain stretchable, individual styles round-trip exactly,
and the user can ungroup the compound and tweak the pieces directly.

A static ``.svg`` sibling is still written by ``compound_export.py`` so the
library panel has a thumbnail; the manifest is the authoritative source of
truth at placement time.
"""

from __future__ import annotations

import json
import logging
import uuid
from pathlib import Path

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor

logger = logging.getLogger(__name__)

MANIFEST_VERSION = "2.0"
MANIFEST_SUFFIX = ".dgmcomp"


# ---------------------------------------------------------------------------
# Save
# ---------------------------------------------------------------------------

def save_compound_manifest(
    scene,
    selected_items: list,
    output_path: Path,
    name: str,
) -> bool:
    """Serialize a selection as a compound manifest.

    Returns True on success.  ``output_path`` should end in ``.dgmcomp``.
    """
    from diagrammer.io.serializer import (
        _serialize_annotation,
        _serialize_component,
        _serialize_connection,
        _serialize_junction,
        _serialize_line,
        _serialize_shape,
        _serialize_svg_image,
    )
    from diagrammer.items.annotation_item import AnnotationItem
    from diagrammer.items.component_item import ComponentItem
    from diagrammer.items.connection_item import ConnectionItem
    from diagrammer.items.junction_item import JunctionItem
    from diagrammer.items.shape_item import EllipseItem, LineItem, RectangleItem, ShapeItem
    from diagrammer.items.svg_image_item import SvgImageItem

    components = [i for i in selected_items if isinstance(i, ComponentItem)]
    junctions = [i for i in selected_items if isinstance(i, JunctionItem)]
    connections = [i for i in selected_items if isinstance(i, ConnectionItem)]
    annotations = [i for i in selected_items if isinstance(i, AnnotationItem)]
    shapes = [i for i in selected_items
              if isinstance(i, (RectangleItem, EllipseItem, LineItem))]
    svg_images = [i for i in selected_items if isinstance(i, SvgImageItem)]

    if not (components or annotations or shapes or svg_images):
        return False

    # Pull in connections that live "inside" the selection — including
    # connections that touch JunctionItems the user did not explicitly
    # select. We do this with a fixed-point loop because newly-added
    # junctions can themselves qualify additional connections (e.g.
    # junction → bottom_inductor or junction → terminal chains). A single
    # pass over scene.items() would be order-dependent and silently drop
    # any connection visited before its junction endpoint was reachable.
    selected_ids = {id(i) for i in selected_items}
    # Seed: any connections the user explicitly selected contribute their
    # JunctionItem endpoints up front so the loop can chain through them.
    for conn in list(connections):
        for endpoint in (conn.source_port.component, conn.target_port.component):
            if isinstance(endpoint, JunctionItem):
                if endpoint not in junctions:
                    junctions.append(endpoint)
                selected_ids.add(id(endpoint))

    all_scene_connections = [
        it for it in scene.items() if isinstance(it, ConnectionItem)
    ]
    changed = True
    while changed:
        changed = False
        for item in all_scene_connections:
            if item in connections:
                continue
            src_comp = item.source_port.component
            tgt_comp = item.target_port.component
            src_in = id(src_comp) in selected_ids
            tgt_in = id(tgt_comp) in selected_ids
            # Pull in if both endpoints are already part of the compound.
            if src_in and tgt_in:
                connections.append(item)
                changed = True
                continue
            # Otherwise, if one endpoint is in the compound and the other
            # is a free JunctionItem, auto-include that junction and the
            # connection. The next pass may then chain further.
            if src_in and isinstance(tgt_comp, JunctionItem):
                connections.append(item)
                if tgt_comp not in junctions:
                    junctions.append(tgt_comp)
                selected_ids.add(id(tgt_comp))
                changed = True
            elif tgt_in and isinstance(src_comp, JunctionItem):
                connections.append(item)
                if src_comp not in junctions:
                    junctions.append(src_comp)
                selected_ids.add(id(src_comp))
                changed = True

    # Compute a local origin so saved positions are relative to (0, 0).
    all_items = components + junctions + connections + annotations + shapes + svg_images
    union = None
    for item in all_items:
        rect = item.sceneBoundingRect()
        union = rect if union is None else union.united(rect)
    if union is None or union.isNull():
        return False
    ox, oy = union.x(), union.y()

    # Serialize using the existing per-item helpers, then offset positions.
    # Reusing the helpers means style overrides, stretch state, group ids,
    # waypoints, etc. all round-trip identically to the main .dgm format.
    comp_blobs = [_serialize_component(c) for c in components]
    junc_blobs = [_serialize_junction(j) for j in junctions]
    conn_blobs = [_serialize_connection(c) for c in connections]
    annot_blobs = [_serialize_annotation(a) for a in annotations]
    shape_blobs: list[dict] = []
    for s in shapes:
        if isinstance(s, RectangleItem):
            shape_blobs.append(_serialize_shape(s, "rectangle"))
        elif isinstance(s, EllipseItem):
            shape_blobs.append(_serialize_shape(s, "ellipse"))
        elif isinstance(s, LineItem):
            shape_blobs.append(_serialize_line(s))
    svg_image_blobs = [_serialize_svg_image(si) for si in svg_images]

    for blob in comp_blobs + junc_blobs + annot_blobs + shape_blobs + svg_image_blobs:
        x, y = blob["pos"]
        blob["pos"] = [x - ox, y - oy]

    # Connection waypoints are now stored port-relative ({"a", "dx", "dy"}),
    # so they follow their endpoint ports through the manifest's positional
    # offset automatically — no per-waypoint shift needed.

    # Rewrite each blob's "z" as a dense rank across the whole selection
    # (ascending = bottom to top). The per-item helpers stamp raw zValues,
    # which can be sparse or layer-band-shifted; ranks make the loader's
    # restoration order independent of the source scene's z scale.
    z_pairs = (
        list(zip(components, comp_blobs))
        + list(zip(junctions, junc_blobs))
        + list(zip(connections, conn_blobs))
        + list(zip(annotations, annot_blobs))
        + list(zip(shapes, shape_blobs))
        + list(zip(svg_images, svg_image_blobs))
    )
    z_pairs.sort(key=lambda pair: pair[0].zValue())
    for i, (_, blob) in enumerate(z_pairs):
        blob["z"] = float(i)

    data = {
        "version": MANIFEST_VERSION,
        "name": name,
        "size": [union.width(), union.height()],
        "components": comp_blobs,
        "junctions": junc_blobs,
        "connections": conn_blobs,
        "shapes": shape_blobs,
        "annotations": annot_blobs,
        "svg_images": svg_image_blobs,
    }
    output_path = Path(output_path)
    if output_path.suffix != MANIFEST_SUFFIX:
        output_path = output_path.with_suffix(MANIFEST_SUFFIX)
    output_path.write_text(json.dumps(data, indent=2))
    return True


# ---------------------------------------------------------------------------
# Load + instantiate
# ---------------------------------------------------------------------------

def load_compound_manifest(path: Path) -> dict | None:
    """Read a manifest from disk; returns the parsed dict or None on failure."""
    try:
        return json.loads(Path(path).read_text())
    except Exception:
        logger.warning("Failed to load compound manifest %s", path, exc_info=True)
        return None


def instantiate_compound(
    scene,
    manifest: dict,
    drop_pos: QPointF,
    library,
) -> list:
    """Materialize a manifest into the scene at ``drop_pos``.

    Returns the list of newly-created items so the caller can wrap them in
    a single GroupCommand or selection.  Each item is given a fresh
    instance id; connection source/target references are remapped to the
    new ids.  All previously-saved group ids inside the manifest are
    rewritten to fresh uuids so two placements of the same compound don't
    end up sharing groups.
    """
    from diagrammer.items.annotation_item import AnnotationItem
    from diagrammer.items.component_item import ComponentItem
    from diagrammer.items.connection_item import ConnectionItem
    from diagrammer.items.junction_item import JunctionItem
    from diagrammer.items.shape_item import EllipseItem, LineItem, RectangleItem
    from diagrammer.items.svg_image_item import SvgImageItem
    from diagrammer.models.svg_style_override import ComponentStyleOverrides

    created: list = []
    id_map: dict[str, object] = {}
    group_id_map: dict[str, str] = {}
    saved_z: dict[int, float] = {}

    def _remap_groups(blob: dict) -> list[str]:
        out: list[str] = []
        for gid in blob.get("group", []) or []:
            new = group_id_map.get(gid)
            if new is None:
                new = uuid.uuid4().hex[:12]
                group_id_map[gid] = new
            out.append(new)
        return out

    def _apply_layer_and_pos(item, blob, *, set_pos=True):
        if set_pos:
            x, y = blob["pos"]
            item.setPos(QPointF(drop_pos.x() + x, drop_pos.y() + y))
        if hasattr(scene, 'assign_active_layer'):
            scene.assign_active_layer(item)
        # Group stack: existing items inside the manifest may be nested
        # already; preserve that nesting (with remapped ids) and push a
        # fresh outer group below.  The outer group is added by the caller.
        groups = _remap_groups(blob)
        item._group_ids = groups
        item._group_id = groups[-1] if groups else None

    # -- Components --
    from diagrammer.io.serializer import _bind_saved_ports
    port_aliases: dict[str, dict[str, str]] = {}  # manifest id -> aliases
    from diagrammer.io.retired_parts import migrate_component
    for cd in manifest.get("components", []):
        cd = migrate_component(cd, library)
        comp_def = library.get(cd["def_key"]) if library else None
        if comp_def is None:
            continue
        item = ComponentItem(comp_def)
        if cd.get("rotation", 0):
            item.rotate_by(cd["rotation"])
        if cd.get("flip_h"):
            item.set_flip_h(True)
        if cd.get("flip_v"):
            item.set_flip_v(True)
        if cd.get("stretch_dx", 0) or cd.get("stretch_dy", 0):
            item.set_stretch(cd.get("stretch_dx", 0), cd.get("stretch_dy", 0))
        if "style_overrides" in cd:
            item.set_style_overrides(
                ComponentStyleOverrides.from_dict(cd["style_overrides"]))
        if "labels" in cd:
            item.labels_from_dict(cd["labels"])
        if isinstance(cd.get("lead_end_markers"), dict):
            item.lead_end_markers = cd["lead_end_markers"]
        _apply_layer_and_pos(item, cd)
        aliases = _bind_saved_ports(item, cd)
        if aliases:
            port_aliases[cd["id"]] = aliases
        scene.addItem(item)
        id_map[cd["id"]] = item
        created.append(item)
        saved_z[id(item)] = float(cd.get("z", 0.0))

    # -- Junctions --
    for jd in manifest.get("junctions", []):
        item = JunctionItem()
        _apply_layer_and_pos(item, jd)
        scene.addItem(item)
        id_map[jd["id"]] = item
        created.append(item)
        saved_z[id(item)] = float(jd.get("z", 0.0))

    # -- Connections --
    for cd in manifest.get("connections", []):
        src = id_map.get(cd["source"]["component_id"])
        tgt = id_map.get(cd["target"]["component_id"])
        if src is None or tgt is None:
            continue
        src_name = cd["source"]["port_name"]
        src_name = port_aliases.get(cd["source"]["component_id"], {}).get(src_name, src_name)
        src_port = (src.port_by_name(src_name)
                    if hasattr(src, "port_by_name") else getattr(src, "port", None))
        tgt_name = cd["target"]["port_name"]
        tgt_name = port_aliases.get(cd["target"]["component_id"], {}).get(tgt_name, tgt_name)
        tgt_port = (tgt.port_by_name(tgt_name)
                    if hasattr(tgt, "port_by_name") else getattr(tgt, "port", None))
        if src_port is None or tgt_port is None:
            continue
        conn = ConnectionItem(src_port, tgt_port)
        if "line_width" in cd:
            conn.line_width = cd["line_width"]
        if "line_color" in cd:
            conn.line_color = QColor(cd["line_color"])
        if "corner_radius" in cd:
            conn.corner_radius = cd["corner_radius"]
        if "routing_mode" in cd:
            conn.routing_mode = cd["routing_mode"]
        from diagrammer.io.serializer import restore_wire_pattern
        restore_wire_pattern(conn, cd)
        if cd.get("closed"):
            conn.closed = True
        # A manifest's wires are stored relative to the compound: port-
        # local offsets (2.0-2.4 manifests) resolve through the already-
        # placed ports; scene pairs are offsets from the drop position.
        wps = cd.get("waypoints") or []
        if wps and isinstance(wps[0], dict):
            from diagrammer.io.serializer import _waypoints_from_data
            conn.vertices = _waypoints_from_data(wps, src_port, tgt_port)
        elif wps:
            conn.vertices = [
                QPointF(drop_pos.x() + wx, drop_pos.y() + wy)
                for wx, wy in wps
            ]
        # Connections don't have a "pos" — skip the positional offset.
        _apply_layer_and_pos(conn, cd, set_pos=False)
        scene.addItem(conn)
        created.append(conn)
        saved_z[id(conn)] = float(cd.get("z", 0.0))

    # -- Shapes --
    for sd in manifest.get("shapes", []):
        stype = sd.get("type")
        if stype == "rectangle":
            item = RectangleItem(width=sd.get("width", 100),
                                 height=sd.get("height", 60))
        elif stype == "ellipse":
            item = EllipseItem(width=sd.get("width", 80),
                               height=sd.get("height", 80))
        elif stype == "line":
            item = LineItem(start=QPointF(sd["start"][0], sd["start"][1]),
                            end=QPointF(sd["end"][0], sd["end"][1]))
        else:
            continue
        if "stroke_color" in sd:
            item.stroke_color = QColor(sd["stroke_color"])
        if "stroke_width" in sd:
            item.stroke_width = sd["stroke_width"]
        if "dash_style" in sd:
            item.dash_style = sd["dash_style"]
        if hasattr(item, 'fill_color') and "fill_color" in sd:
            item.fill_color = QColor(sd["fill_color"])
        if hasattr(item, 'corner_radius') and "corner_radius" in sd:
            item.corner_radius = sd["corner_radius"]
        if hasattr(item, 'cap_style') and "cap_style" in sd:
            item.cap_style = sd["cap_style"]
        if hasattr(item, 'arrow_style') and "arrow_style" in sd:
            item.arrow_style = sd["arrow_style"]
        # Phase C: persistent intrinsic transform fields. Layer/pos
        # first, then flip/rotate so the recompute sees the final pos.
        _apply_layer_and_pos(item, sd)
        if sd.get("flip_h"):
            item.set_flip_h(True)
        if sd.get("flip_v"):
            item.set_flip_v(True)
        angle = sd.get("rotation_angle", sd.get("rotation", 0)) or 0
        if angle:
            item.rotate_by(angle)
        scene.addItem(item)
        created.append(item)
        saved_z[id(item)] = float(sd.get("z", 0.0))

    # -- Annotations --
    for ad in manifest.get("annotations", []):
        item = AnnotationItem()
        if "font_family" in ad:
            item.font_family = ad["font_family"]
        if "font_size" in ad:
            item.font_size = ad["font_size"]
        if "font_bold" in ad:
            item.font_bold = ad["font_bold"]
        if "font_italic" in ad:
            item.font_italic = ad["font_italic"]
        if "text_color" in ad:
            item.text_color = QColor(ad["text_color"])
        if "source_text" in ad:
            item.text_content = ad["source_text"]
        elif "html" in ad:
            item.setHtml(ad["html"])
        # Phase C: persistent intrinsic transform fields. Layer/pos
        # first, then flip/rotate so the recompute sees the final pos.
        _apply_layer_and_pos(item, ad)
        if ad.get("flip_h"):
            item.set_flip_h(True)
        if ad.get("flip_v"):
            item.set_flip_v(True)
        angle = ad.get("rotation_angle", ad.get("rotation", 0)) or 0
        if angle:
            item.rotate_by(angle)
        scene.addItem(item)
        created.append(item)
        saved_z[id(item)] = float(ad.get("z", 0.0))

    # -- SVG Images --
    for sid in manifest.get("svg_images", []):
        import base64
        svg_data = base64.b64decode(sid["svg_data"])
        item = SvgImageItem(
            svg_data,
            width=sid.get("width"),
            height=sid.get("height"),
        )
        _apply_layer_and_pos(item, sid)
        if sid.get("flip_h"):
            item.set_flip_h(True)
        if sid.get("flip_v"):
            item.set_flip_v(True)
        angle = sid.get("rotation_angle", 0) or 0
        if angle:
            item.rotate_by(angle)
        scene.addItem(item)
        created.append(item)
        saved_z[id(item)] = float(sid.get("z", 0.0))

    # Restore the compound's internal top-to-bottom stacking from the
    # manifest's dense z-ranks. Stamping unique zValues above the current
    # scene maximum places the compound above existing content while
    # preserving the relative order the user composed. A later reflow_z()
    # will keep this order because items in each (layer, type) band are
    # re-sorted by current zValue.
    if created:
        new_ids = {id(it) for it in created}
        existing_max = max(
            (it.zValue() for it in scene.items() if id(it) not in new_ids),
            default=0.0,
        )
        base = existing_max + 1.0
        for i, item in enumerate(sorted(created, key=lambda it: saved_z.get(id(it), 0.0))):
            item.setZValue(base + i * 0.001)

    return created
