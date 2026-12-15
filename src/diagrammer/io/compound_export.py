"""Export a selection of diagram items as a reusable SVG component.

Builds an SVG manually from the component and connection data,
avoiding QSvgGenerator (which produces namespace-polluted SVG with
scene-space transforms that Diagrammer can't re-parse).
"""

from __future__ import annotations

import logging

from diagrammer.io.svg_parse import parse_svg
import xml.etree.ElementTree as ET
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF

logger = logging.getLogger(__name__)


def export_compound_component(
    scene,
    selected_items: list,
    output_path: Path,
    component_name: str,
    margin: float = 10.0,
) -> bool:
    """Export selected items as a reusable SVG component.

    Renders each sub-component's SVG artwork at its current position,
    rotation, flip, and stretch state. Connections are drawn as paths.
    Unterminated ports become the new component's port markers.

    Returns True if export succeeded.
    """
    from diagrammer.items.annotation_item import AnnotationItem
    from diagrammer.items.component_item import ComponentItem
    from diagrammer.items.connection_item import ConnectionItem
    from diagrammer.items.junction_item import JunctionItem
    from diagrammer.items.shape_item import LineItem, ShapeItem
    from diagrammer.items.svg_image_item import SvgImageItem

    components = [i for i in selected_items if isinstance(i, ComponentItem)]
    connections = [i for i in selected_items if isinstance(i, ConnectionItem)]
    junctions = [i for i in selected_items if isinstance(i, JunctionItem)]
    annotations = [i for i in selected_items if isinstance(i, AnnotationItem)]
    shapes = [i for i in selected_items if isinstance(i, (ShapeItem, LineItem))]
    svg_images = [i for i in selected_items if isinstance(i, SvgImageItem)]

    if not components and not annotations and not shapes and not svg_images:
        return False

    # Also find internal connections
    selected_ids = set(id(i) for i in selected_items)
    for item in scene.items():
        if isinstance(item, ConnectionItem) and item not in connections:
            if (id(item.source_port.component) in selected_ids and
                    id(item.target_port.component) in selected_ids):
                connections.append(item)

    # Compute bounding rect — and build the render list in true scene
    # stacking order so the exported compound matches the on-canvas Z order.
    # scene.items() returns items top-first; reverse to get bottom-up so the
    # topmost item is rendered last (and its CSS rules are appended last).
    all_items = components + connections + junctions + annotations + shapes + svg_images
    selected_ids_local = {id(i): i for i in all_items}
    scene_order_top_first = [it for it in scene.items() if id(it) in selected_ids_local]
    render_items = list(reversed(scene_order_top_first))
    # Defensive: if scene.items() omits anything, append it at the end so
    # it isn't silently dropped.
    rendered_ids = {id(it) for it in render_items}
    for it in all_items:
        if id(it) not in rendered_ids:
            render_items.append(it)
    union = QRectF()
    for item in all_items:
        union = union.united(item.sceneBoundingRect())
    if union.isNull():
        return False

    union.adjust(-margin, -margin, margin, margin)
    ox, oy = union.x(), union.y()
    vb_w, vb_h = union.width(), union.height()

    # Build SVG. Use the namespaced tag (rather than a plain "svg" tag
    # plus an explicit ``xmlns`` attribute) because ``_render_component``
    # below appends children parsed from the source SVG — those land in
    # the SVG namespace, and ElementTree auto-emits ``xmlns`` on the
    # root when serializing namespaced children. The combination of an
    # explicit ``xmlns`` set + an auto-emitted ``xmlns`` produced two
    # duplicate attributes that broke later parsing.
    from diagrammer.items.annotation_item import _ensure_svg_default_namespace_registered
    _ensure_svg_default_namespace_registered()
    svg = ET.Element("{http://www.w3.org/2000/svg}svg")
    svg.set("viewBox", f"0 0 {vb_w:.1f} {vb_h:.1f}")

    artwork = ET.SubElement(svg, "g")
    artwork.set("id", "artwork")

    # Render every selected item in true z-order so the exported compound
    # matches the on-canvas stacking (e.g. an elbow placed on top of a
    # straight coax stays on top after export+reuse).
    comp_idx = 0
    for item in render_items:
        if isinstance(item, ComponentItem):
            _render_component(artwork, item, ox, oy, instance_index=comp_idx)
            comp_idx += 1
        elif isinstance(item, ConnectionItem):
            _render_connection(artwork, item, ox, oy)
        elif isinstance(item, JunctionItem):
            # Same rule as the canvas: an explicit end marker, or the
            # automatic dot (>= 3 wires, junction-dot setting on).
            if item.isVisible() and (item.end_marker != "none"
                                     or item._should_draw_dot()):
                sc = item.mapToScene(QPointF(0, 0))
                circle = ET.SubElement(artwork, "circle")
                circle.set("cx", f"{sc.x() - ox:.1f}")
                circle.set("cy", f"{sc.y() - oy:.1f}")
                circle.set("r", "3")
                circle.set("fill", "#323232")
        elif isinstance(item, AnnotationItem):
            _render_annotation(artwork, item, ox, oy)
        elif isinstance(item, SvgImageItem):
            _render_svg_image(artwork, item, ox, oy)
        elif isinstance(item, (ShapeItem, LineItem)):
            _render_shape(artwork, item, ox, oy)

    # Collect ALL ports from all components in the selection
    all_ports = []
    for comp in components:
        for port in comp.ports:
            all_ports.append(port)

    # Add ports group
    if all_ports:
        ports_group = ET.SubElement(svg, "g")
        ports_group.set("id", "ports")
        seen_names: set[str] = set()
        for port in all_ports:
            sc = port.scene_center()
            x = sc.x() - ox
            y = sc.y() - oy
            name = port.port_name
            counter = 1
            base = name
            while name in seen_names:
                name = f"{base}_{counter}"
                counter += 1
            seen_names.add(name)
            c = ET.SubElement(ports_group, "circle")
            c.set("id", f"port:{name}")
            c.set("cx", f"{x:.1f}")
            c.set("cy", f"{y:.1f}")
            c.set("r", "3")
            c.set("fill", "#c66")

    # Write
    tree = ET.ElementTree(svg)
    ET.indent(tree, space="  ")
    tree.write(str(output_path), xml_declaration=True, encoding="unicode")
    return True


def _render_component(parent: ET.Element, comp, ox: float, oy: float,
                      instance_index: int = 0) -> None:
    """Render a ComponentItem as inline SVG artwork at its scene position.

    For stretched components, rebuilds the SVG with stretched coordinates
    so the exported compound retains the stretched appearance.
    """
    import xml.etree.ElementTree as ET2
    from diagrammer.items.component_item import ComponentItem

    cdef = comp.component_def

    is_stretched = (
        (cdef.stretch_v_pos is not None and comp.stretch_dx != 0.0) or
        (cdef.stretch_h_pos is not None and comp.stretch_dy != 0.0) or
        (cdef.stretch_v_repeat is not None and comp.stretch_dx != 0.0) or
        (cdef.stretch_h_repeat is not None and comp.stretch_dy != 0.0)
    )

    if is_stretched:
        # Get the stretched SVG bytes from the component's renderer pipeline
        # Force a rebuild to get fresh bytes
        comp._get_stretched_renderer()
        # Re-parse the SVG with the same stretch logic
        tree = parse_svg(cdef.svg_path)
        root = tree.getroot()
        # Before the strip, shift and tiling below move siblings (#49).
        if not comp.style_overrides.is_empty():
            ComponentItem._stamp_element_paths(root)
        # Apply the same viewBox update
        vb = root.get("viewBox", "")
        if vb:
            parts = vb.replace(",", " ").split()
            if len(parts) == 4:
                root.set("viewBox", f"{parts[0]} {parts[1]} {comp._width} {comp._height}")
        # Hide non-rendered layers
        for elem in root.iter():
            tag = elem.tag.split("}")[-1] if "}" in elem.tag else elem.tag
            if tag == "g" and elem.get("id") in ("ports", "labels", "stretch", "snap", "decorative"):
                elem.set("display", "none")
        # Apply coordinate shifting
        def _find(layer_id):
            for e in root.iter():
                t = e.tag.split("}")[-1] if "}" in e.tag else e.tag
                if t == "g" and e.get("id") == layer_id:
                    return e
            return None
        artwork_l = _find("artwork")
        leads_l = _find("leads")  # legacy: per-coord shifted
        # Direction-tagged leads (new convention): translated as a unit
        leads_right_l = _find("leads-right")
        leads_bottom_l = _find("leads-bottom")
        # Use the same stretch logic as _get_stretched_renderer
        import copy
        v_repeat = cdef.stretch_v_repeat
        h_repeat = cdef.stretch_h_repeat
        dx = comp.stretch_dx
        dy = comp.stretch_dy
        total_dx = 0.0
        total_dy = 0.0
        if v_repeat and dx != 0:
            tile_w = v_repeat[1] - v_repeat[0]
            if tile_w > 0:
                n_extra = max(0, int(round(dx / tile_w)))
                total_growth = n_extra * tile_w
                total_dx = total_growth
                orig_artwork = [copy.deepcopy(c) for c in artwork_l] if artwork_l is not None else None
                for layer in (artwork_l, leads_l):
                    if layer is not None:
                        ComponentItem._shift_svg_element(layer, v_repeat[1], None, total_growth, 0)
                if artwork_l is not None:
                    ComponentItem._tile_layer_elements(root, artwork_l, "x",
                                                       v_repeat[0], v_repeat[1],
                                                       n_extra, total_growth,
                                                       orig_artwork)
        elif cdef.stretch_v_pos is not None and dx != 0:
            total_dx = dx
            for layer in (artwork_l, leads_l):
                if layer is not None:
                    ComponentItem._shift_svg_element(layer, cdef.stretch_v_pos, None, dx, 0)
        if h_repeat and dy != 0:
            tile_h = h_repeat[1] - h_repeat[0]
            if tile_h > 0:
                n_extra = max(0, int(round(dy / tile_h)))
                total_growth = n_extra * tile_h
                total_dy = total_growth
                orig_artwork = [copy.deepcopy(c) for c in artwork_l] if artwork_l is not None else None
                for layer in (artwork_l, leads_l):
                    if layer is not None:
                        ComponentItem._shift_svg_element(layer, None, h_repeat[1], 0, total_growth)
                if artwork_l is not None:
                    ComponentItem._tile_layer_elements(root, artwork_l, "y",
                                                       h_repeat[0], h_repeat[1],
                                                       n_extra, total_growth,
                                                       orig_artwork)
        elif cdef.stretch_h_pos is not None and dy != 0:
            total_dy = dy
            for layer in (artwork_l, leads_l):
                if layer is not None:
                    ComponentItem._shift_svg_element(layer, None, cdef.stretch_h_pos, 0, dy)
        # Translate direction-tagged lead layers as a whole
        if leads_right_l is not None and total_dx != 0:
            ComponentItem._prepend_transform(leads_right_l, f"translate({total_dx},0)")
        if leads_bottom_l is not None and total_dy != 0:
            ComponentItem._prepend_transform(leads_bottom_l, f"translate(0,{total_dy})")
    else:
        tree = parse_svg(cdef.svg_path)
        root = tree.getroot()
        # Before the strip, shift and tiling below move siblings (#49).
        if not comp.style_overrides.is_empty():
            ComponentItem._stamp_element_paths(root)
        # Hide non-rendered layers for non-stretched too
        for elem in root.iter():
            tag = elem.tag.split("}")[-1] if "}" in elem.tag else elem.tag
            if tag == "g" and elem.get("id") in ("ports", "labels", "stretch", "snap", "decorative"):
                elem.set("display", "none")

    # Both branches re-parse the component file, so Illustrator's stray
    # single-moveto paths would otherwise be copied into the compound and
    # show up as anchor points wherever the compound is exported next.
    ComponentItem._strip_degenerate_paths(root)

    # Apply per-instance style overrides (bake into export)
    if hasattr(comp, '_style_overrides') and not comp.style_overrides.is_empty():
        ComponentItem._apply_style_overrides(root, comp.style_overrides)

    # Find artwork group. SVGs that follow the convention use
    # ``<g id="artwork">`` and we copy its direct children. Components
    # whose visible artwork lives in an unnamed ``<g>`` (e.g. QPS1) or
    # is mixed at the root level fall back to ``art_root`` below — we
    # treat the SVG root itself as the source and emit every top-level
    # child that isn't one of the known-hidden layer kinds (ports,
    # labels, stretch, snap, decorative, guides). That mirrors how
    # ``ComponentItem`` renders these on canvas, so the compound
    # export looks the same as the placed component.
    art_elem = None
    for elem in root.iter():
        tag = elem.tag.split("}")[-1] if "}" in elem.tag else elem.tag
        if tag == "g" and elem.get("id") == "artwork":
            art_elem = elem
            break
    art_root = root if art_elem is None else None
    _hidden_layer_ids = ("ports", "labels", "stretch", "snap",
                         "decorative", "guides", "leads",
                         "leads-left", "leads-right",
                         "leads-top", "leads-bottom",
                         "tile")

    # Find every lead group: legacy "leads" plus direction-tagged variants.
    # All are emitted into the compound; downstream code that previously
    # walked a single ``leads_elem`` is updated to iterate this list.
    _lead_ids = ("leads", "leads-left", "leads-right", "leads-top", "leads-bottom")
    leads_elems: list[ET.Element] = []
    for elem in root.iter():
        tag = elem.tag.split("}")[-1] if "}" in elem.tag else elem.tag
        if tag == "g" and elem.get("id") in _lead_ids:
            leads_elems.append(elem)
    leads_elem = leads_elems[0] if leads_elems else None  # legacy alias

    if art_elem is None and art_root is None and not leads_elems:
        return

    # Build transform: translate to scene pos, apply rotation/flip
    # The component's scene transform includes rotation and flip
    t = comp.sceneTransform()
    m11, m12, m21, m22 = t.m11(), t.m12(), t.m21(), t.m22()
    dx_t, dy_t = t.dx() - ox, t.dy() - oy

    g = ET2.SubElement(parent, "g")
    g.set("transform", f"matrix({m11:.4f},{m12:.4f},{m21:.4f},{m22:.4f},{dx_t:.1f},{dy_t:.1f})")

    # Find <defs> (if any) so we can copy *all* its children — clipPaths,
    # gradients, markers, etc. — not just <style>. Stretchable components
    # without an explicit <g id="tile"> rely on auto-generated clipPaths in
    # <defs> to clip the tiled clones; if we drop those, the tiled artwork
    # references missing clipPaths and renders as nothing.
    defs_elem = None
    for elem in root.iter():
        tag = elem.tag.split("}")[-1] if "}" in elem.tag else elem.tag
        if tag == "defs":
            defs_elem = elem
            break

    # Namespace any ids AND CSS class names found inside this component's
    # defs/artwork/leads so that multiple components inlined into the same
    # SVG can't collide. The bundled SVGs all use Adobe-generated class
    # names like ".st0", ".st1", ... so without prefixing, e.g. the elbow's
    # ".st1 { fill: gray }" is overridden by the coax's ".st1 { stroke: red;
    # fill: none }" (whichever <style> block appears later wins), making
    # the elbow body lose its fill and gain a red stroke.
    # When there is no explicit ``<g id="artwork">``, harvest each
    # top-level child of the root that isn't a known-hidden layer or
    # a non-graphical element (defs/style/metadata/etc.). These are
    # the elements we'll copy into the compound's artwork group below.
    rootless_artwork: list = []
    if art_root is not None:
        _non_graphical = {"defs", "style", "title", "desc", "metadata"}
        for child in list(art_root):
            tag = child.tag.split("}")[-1] if "}" in child.tag else child.tag
            if tag in _non_graphical:
                continue
            if tag == "g" and child.get("id") in _hidden_layer_ids:
                continue
            rootless_artwork.append(child)

    prefix = f"c{instance_index}_"
    rename_map: dict[str, str] = {}
    _id_subtrees = [defs_elem, art_elem] + leads_elems + rootless_artwork
    for subtree in _id_subtrees:
        if subtree is None:
            continue
        for el in subtree.iter():
            eid = el.get("id")
            if eid:
                new_id = prefix + eid
                el.set("id", new_id)
                rename_map[eid] = new_id

    if rename_map:
        import re
        url_re = re.compile(r"url\(#([^)]+)\)")

        def _rewrite_urls(value: str) -> str:
            return url_re.sub(
                lambda m: f"url(#{rename_map.get(m.group(1), m.group(1))})",
                value,
            )

        for subtree in _id_subtrees:
            if subtree is None:
                continue
            for el in subtree.iter():
                for attr, val in list(el.attrib.items()):
                    if "url(#" in val:
                        el.set(attr, _rewrite_urls(val))
                    elif attr == "href" or attr.endswith("}href"):
                        if val.startswith("#") and val[1:] in rename_map:
                            el.set(attr, "#" + rename_map[val[1:]])

    # Collect every CSS class name actually used in this component's
    # artwork/leads, then prefix all `class="…"` references and rewrite
    # the `<style>` block selectors to match. We restrict to classes that
    # are actually referenced so we don't mangle unrelated rules.
    import re
    used_classes: set[str] = set()
    _class_subtrees = [art_elem] + leads_elems
    for subtree in _class_subtrees:
        if subtree is None:
            continue
        for el in subtree.iter():
            cls = el.get("class")
            if cls:
                for token in cls.split():
                    used_classes.add(token)

    if used_classes:
        # Rewrite class attributes in artwork/leads.
        for subtree in _class_subtrees:
            if subtree is None:
                continue
            for el in subtree.iter():
                cls = el.get("class")
                if not cls:
                    continue
                new_tokens = [
                    (prefix + t) if t in used_classes else t
                    for t in cls.split()
                ]
                el.set("class", " ".join(new_tokens))

        # Rewrite class selectors in any <style> blocks inside <defs>.
        # Only rewrites in the *selector* portion (text before each '{')
        # so we don't accidentally touch property values.
        if defs_elem is not None:
            class_token_re = re.compile(
                r"\.(" + "|".join(re.escape(c) for c in used_classes) + r")\b"
            )

            def _prefix_selectors(css: str) -> str:
                out = []
                pos = 0
                while pos < len(css):
                    brace = css.find("{", pos)
                    if brace == -1:
                        out.append(css[pos:])
                        break
                    selectors = css[pos:brace]
                    out.append(class_token_re.sub(lambda m: "." + prefix + m.group(1), selectors))
                    end = css.find("}", brace)
                    if end == -1:
                        out.append(css[brace:])
                        break
                    out.append(css[brace:end + 1])
                    pos = end + 1
                return "".join(out)

            for el in defs_elem.iter():
                tag = el.tag.split("}")[-1] if "}" in el.tag else el.tag
                if tag == "style" and el.text:
                    el.text = _prefix_selectors(el.text)

    # Copy all defs children into the per-instance group so refs resolve.
    if defs_elem is not None and len(defs_elem) > 0:
        defs_copy = ET2.SubElement(g, "defs")
        for child in defs_elem:
            defs_copy.append(child)

    # Copy artwork elements. The named artwork group wins; otherwise
    # we use the rootless-artwork list harvested above (visible
    # top-level children of the root that aren't hidden layers).
    if art_elem is not None:
        for child in art_elem:
            g.append(child)
    else:
        for child in rootless_artwork:
            g.append(child)

    # Copy leads elements. Direction-tagged layers (leads-right etc.)
    # may carry a translate(dx,0) transform applied during the stretch
    # bake; we preserve that by copying the wrapping <g> when a transform
    # exists, and flatten otherwise (legacy behavior).
    for lead_layer in leads_elems:
        if lead_layer.get("transform"):
            g.append(lead_layer)
        else:
            for child in lead_layer:
                g.append(child)


def _render_connection(parent: ET.Element, conn, ox: float, oy: float) -> None:
    """Render a ConnectionItem as an SVG path."""
    points = conn.all_points()
    if len(points) < 2:
        return

    def xy(p) -> str:
        return f"{p.x() - ox:.1f},{p.y() - oy:.1f}"

    # Build path data: a curve as its exact Bezier pieces (stopping at
    # any arrowhead's base, as painted), else the polyline.
    if getattr(conn, "is_curve", False):
        pieces = conn._curve_pieces(trim=True)
        if not pieces:
            return
        parts = [f"M{xy(pieces[0][0])}"]
        for _p0, c0, c1, p1 in pieces:
            parts.append(f"C{xy(c0)} {xy(c1)} {xy(p1)}")
        if conn.closed:
            parts.append("Z")
    else:
        if hasattr(conn, "_trim_for_heads"):
            points = conn._trim_for_heads(points)
        parts = [f"M{xy(points[0])}"]
        for pt in points[1:]:
            parts.append(f"L{xy(pt)}")

    path = ET.SubElement(parent, "path")
    path.set("d", " ".join(parts))
    path.set("fill", "none")
    path.set("stroke", conn.line_color.name())
    path.set("stroke-width", str(conn.line_width))
    path.set("stroke-linecap", "round")
    path.set("stroke-linejoin", "round")
    from diagrammer.items.connection_item import dash_pen_pattern
    pattern = dash_pen_pattern(conn.dash)
    if pattern:
        w = conn.line_width
        path.set("stroke-dasharray",
                 ",".join(f"{v * w:g}" for v in pattern))
    for tri in getattr(conn, "head_polygons", lambda: [])():
        head = ET.SubElement(parent, "polygon")
        head.set("points", " ".join(xy(p) for p in tri))
        head.set("fill", conn.line_color.name())


def _render_annotation(parent: ET.Element, annot, ox: float, oy: float) -> None:
    """Render an AnnotationItem as SVG.

    For plain-text annotations we emit a regular ``<text>`` element.
    For annotations whose source contains LaTeX math (``$...$`` or
    ``$$...$$``), we re-run the math renderer to get the rendered SVG
    bytes and inline the resulting paths into the compound — otherwise
    a flat-SVG compound would just show the raw markdown source after
    placement.
    """
    from diagrammer.items.annotation_item import _has_any_math, _render_latex_svg

    sc = annot.mapToScene(QPointF(0, 0))
    x = sc.x() - ox
    y = sc.y() - oy
    # Phase C: read the persistent intrinsic rotation field. Qt's
    # ``rotation()`` is left at 0 by the new transform model, so the
    # legacy ``annot.rotation()`` would always export as 0.
    rotation = annot.rotation_angle

    if _has_any_math(annot.source_text):
        if _inline_math_annotation(parent, annot, x, y, rotation,
                                   _render_latex_svg):
            return
        # Fall through to plain-text export if math rendering failed.

    text = ET.SubElement(parent, "text")
    text.set("x", f"{x:.1f}")
    text.set("y", f"{y + annot.font_size:.1f}")  # SVG text y is baseline
    if rotation:
        # Rotate around the annotation's scene origin
        text.set("transform", f"rotate({rotation:.1f},{x:.1f},{y:.1f})")
    text.set("font-family", annot.font_family)
    text.set("font-size", f"{annot.font_size}")
    text.set("fill", annot.text_color.name())
    if annot.font_bold:
        text.set("font-weight", "bold")
    if annot.font_italic:
        text.set("font-style", "italic")
    text.text = annot.source_text


def _inline_math_annotation(parent: ET.Element, annot, x: float, y: float,
                            rotation: float, render_latex_svg) -> bool:
    """Embed a rendered math annotation into the compound SVG.

    Re-runs the math renderer (ziamath / matplotlib usetex / mathtext —
    same pipeline as on-canvas display) to obtain SVG bytes, parses
    them, lifts the inner content into a wrapping ``<g>`` placed at the
    annotation's scene-relative position, and appends it to ``parent``.

    Returns True on success, False if math rendering failed (in which
    case the caller falls back to plain-text export).
    """
    import xml.etree.ElementTree as ET2

    try:
        svg_bytes = render_latex_svg(
            annot.source_text, annot.font_size, annot.text_color,
            font_family=annot.font_family,
        )
    except Exception:
        logger.debug("LaTeX rendering failed for annotation in compound export", exc_info=True)
        return False
    if not svg_bytes:
        return False

    try:
        root = ET2.fromstring(svg_bytes)
    except ET2.ParseError:
        return False

    # Matplotlib's SVG output declares the SVG namespace, which causes
    # ElementTree to tag every element as ``{http://www.w3.org/2000/svg}foo``.
    # When appended into the parent compound SVG (which uses the SVG
    # namespace as the *default* xmlns), ElementTree serializes them with a
    # ``ns0:`` prefix. Most browsers' SVG renderers only draw unprefixed
    # elements via the default xmlns and silently skip prefixed ones, so the
    # math becomes invisible. Strip the namespace from every tag here so
    # they serialize unprefixed and inherit the parent's default xmlns.
    _SVG_NS = "{http://www.w3.org/2000/svg}"
    _XLINK_NS = "{http://www.w3.org/1999/xlink}"
    for el in root.iter():
        if isinstance(el.tag, str) and el.tag.startswith(_SVG_NS):
            el.tag = el.tag[len(_SVG_NS):]
        # Rewrite xlink:href -> plain href (SVG2). ElementTree serializes
        # the xlink namespace under an auto-generated prefix like ns4:,
        # which some renderers don't honor for <use> resolution.
        for attr_name in list(el.attrib.keys()):
            if attr_name.startswith(_XLINK_NS):
                local = attr_name[len(_XLINK_NS):]
                if local == "href":
                    el.set("href", el.attrib.pop(attr_name))

    # Avoid id collisions across multiple math annotations in the same
    # compound. Each matplotlib render defines paths like ``id="Cmsy10-a1"``
    # inside its own <defs>. Three annotations -> three duplicate ids,
    # which the SVG spec forbids and many renderers refuse to draw. Prefix
    # every id in this annotation's tree with a per-annotation token, and
    # rewrite local ``href="#..."`` references to match.
    import uuid as _uuid
    prefix = f"a{_uuid.uuid4().hex[:8]}_"
    id_map: dict[str, str] = {}
    for el in root.iter():
        eid = el.get("id")
        if eid:
            new_id = prefix + eid
            el.set("id", new_id)
            id_map[eid] = new_id
    if id_map:
        for el in root.iter():
            href = el.get("href")
            if href and href.startswith("#"):
                target = href[1:]
                if target in id_map:
                    el.set("href", "#" + id_map[target])

    # Parse the rendered SVG's viewBox so we can position correctly.
    # ziamath emits viewBoxes with non-zero (often negative-y) origins;
    # we shift the inlined content so its top-left lands at (x, y).
    vb = root.get("viewBox", "")
    vx = vy = 0.0
    vw = vh = 0.0
    if vb:
        parts = vb.replace(",", " ").split()
        if len(parts) == 4:
            try:
                vx, vy, vw, vh = (float(p) for p in parts)
            except ValueError:
                vx = vy = vw = vh = 0.0

    # Build the transform: rotate around (x, y) if needed, then
    # translate so the viewBox top-left lands at (x, y).
    transform_parts: list[str] = []
    if rotation:
        transform_parts.append(f"rotate({rotation:.1f},{x:.1f},{y:.1f})")
    transform_parts.append(f"translate({x - vx:.3f},{y - vy:.3f})")
    transform = " ".join(transform_parts)

    g = ET2.SubElement(parent, "g")
    g.set("transform", transform)
    g.set("data-source", "annotation-math")

    # Copy every child of the rendered SVG root into our group. We
    # include <defs> too — clipPaths/symbols/styles referenced by the
    # paths must travel with them.
    for child in list(root):
        g.append(child)

    return True


def _render_shape(parent: ET.Element, shape, ox: float, oy: float) -> None:
    """Render a ShapeItem or LineItem as SVG."""
    from diagrammer.items.shape_item import (
        ARROW_BACKWARD, ARROW_BOTH, ARROW_FORWARD, DASH_PATTERNS,
        EllipseItem, LineItem, RectangleItem, ShapeItem,
    )
    import math

    sc = shape.mapToScene(QPointF(0, 0))
    x = sc.x() - ox
    y = sc.y() - oy

    # Build style string.
    #
    # IMPORTANT: use 6-digit hex (#RRGGBB) + a separate *-opacity
    # property for partial alpha. Qt's SVG renderer — which is what
    # re-imports these flattened compound SVGs at placement time — does
    # NOT understand the 8-digit #AARRGGBB form that ``QColor.name(
    # NameFormat.HexArgb)`` produces. When it fails to parse the color,
    # it falls back to the SVG default (``fill`` → black, ``stroke`` →
    # none), so a rectangle/ellipse with the default transparent fill
    # (``QColor(255,255,255,0)``) would come back as solid black. The
    # native .dgmcomp manifest path avoids this bug because it
    # round-trips through QColor(string), which DOES accept the 8-digit
    # form.
    def _append_rgba(prop: str, color) -> None:
        a = color.alpha()
        if prop == "fill" and a == 0:
            style_parts.append("fill:none")
            return
        style_parts.append(f"{prop}:{color.name()}")
        if a < 255:
            style_parts.append(f"{prop}-opacity:{a / 255:.3f}")

    style_parts: list[str] = []
    _append_rgba("stroke", shape.stroke_color)
    style_parts.append(f"stroke-width:{shape.stroke_width}")

    if isinstance(shape, LineItem):
        cap = "square" if shape.cap_style == "square" else "round"
        style_parts.append(f"stroke-linecap:{cap}")

    dash = getattr(shape, 'dash_style', 'solid')
    if dash != 'solid':
        pattern = DASH_PATTERNS.get(dash, [])
        if pattern:
            style_parts.append(f"stroke-dasharray:{','.join(str(v * shape.stroke_width) for v in pattern)}")

    if isinstance(shape, ShapeItem):
        _append_rgba("fill", shape.fill_color)
    else:
        style_parts.append("fill:none")

    style = ";".join(style_parts)

    # Phase C: read the persistent intrinsic rotation field. Qt's
    # ``rotation()`` is left at 0 by the new transform model.
    rotation = shape.rotation_angle

    if isinstance(shape, RectangleItem):
        rect = ET.SubElement(parent, "rect")
        rect.set("x", f"{x:.1f}")
        rect.set("y", f"{y:.1f}")
        rect.set("width", f"{shape.shape_width:.1f}")
        rect.set("height", f"{shape.shape_height:.1f}")
        if shape.corner_radius > 0:
            rect.set("rx", f"{shape.corner_radius:.1f}")
            rect.set("ry", f"{shape.corner_radius:.1f}")
        rect.set("style", style)
        if rotation:
            cx = x + shape.shape_width / 2
            cy = y + shape.shape_height / 2
            rect.set("transform", f"rotate({rotation:.1f},{cx:.1f},{cy:.1f})")

    elif isinstance(shape, EllipseItem):
        rx = shape.shape_width / 2
        ry = shape.shape_height / 2
        ellipse = ET.SubElement(parent, "ellipse")
        ellipse.set("cx", f"{x + rx:.1f}")
        ellipse.set("cy", f"{y + ry:.1f}")
        ellipse.set("rx", f"{rx:.1f}")
        ellipse.set("ry", f"{ry:.1f}")
        ellipse.set("style", style)
        if rotation:
            cx = x + rx
            cy = y + ry
            ellipse.set("transform", f"rotate({rotation:.1f},{cx:.1f},{cy:.1f})")

    elif isinstance(shape, LineItem):
        start = shape.line_start
        end = shape.line_end
        line = ET.SubElement(parent, "line")
        line.set("x1", f"{x + start.x():.1f}")
        line.set("y1", f"{y + start.y():.1f}")
        line.set("x2", f"{x + end.x():.1f}")
        line.set("y2", f"{y + end.y():.1f}")
        line.set("style", style)

        # Arrowheads
        arrow = shape.arrow_style
        if arrow in (ARROW_FORWARD, ARROW_BOTH):
            _render_arrowhead(parent, x + start.x(), y + start.y(),
                              x + end.x(), y + end.y(),
                              shape.stroke_width, shape.stroke_color.name())
        if arrow in (ARROW_BACKWARD, ARROW_BOTH):
            _render_arrowhead(parent, x + end.x(), y + end.y(),
                              x + start.x(), y + start.y(),
                              shape.stroke_width, shape.stroke_color.name())


def _render_svg_image(parent: ET.Element, item, ox: float, oy: float) -> None:
    """Render an SvgImageItem by inlining its SVG content at its scene position/size."""
    import xml.etree.ElementTree as ET2

    # item.pos(), not mapToScene(0,0): the rotation/flip is re-emitted
    # below, so folding its translation in here would apply it twice.
    x = item.pos().x() - ox
    y = item.pos().y() - oy

    try:
        root = ET2.fromstring(item.svg_data)
    except ET2.ParseError:
        return

    # Strip SVG namespace prefixes so elements serialize unprefixed
    _SVG_NS = "{http://www.w3.org/2000/svg}"
    for el in root.iter():
        if isinstance(el.tag, str) and el.tag.startswith(_SVG_NS):
            el.tag = el.tag[len(_SVG_NS):]

    # Source rect: the item's own mapping from SVG user units onto its
    # rect, which is the viewBox widened around content drawn outside it
    # (see SvgImageItem). Reading it off the item keeps export and canvas
    # in step instead of re-deriving the viewBox here.
    src = item.source_rect
    vx, vy = src.x(), src.y()
    vw, vh = src.width(), src.height()

    # Build a transform that positions, orients and scales the SVG content
    # to match the item's current appearance on the canvas
    g = ET2.SubElement(parent, "g")
    transform_parts = [f"translate({x:.1f},{y:.1f})"]
    angle = getattr(item, "rotation_angle", 0.0) or 0.0
    flip_h = bool(getattr(item, "flip_h", False))
    flip_v = bool(getattr(item, "flip_v", False))
    if angle or flip_h or flip_v:
        # Same pivot order as SvgImageItem._apply_transform: translate to
        # the intrinsic anchor, flip, rotate, translate back.
        cx = item.image_width / 2
        cy = item.image_height / 2
        transform_parts.append(f"translate({cx:.1f},{cy:.1f})")
        if flip_h or flip_v:
            transform_parts.append(
                f"scale({-1 if flip_h else 1},{-1 if flip_v else 1})")
        if angle:
            transform_parts.append(f"rotate({angle:.4f})")
        transform_parts.append(f"translate({-cx:.1f},{-cy:.1f})")
    if vw > 0 and vh > 0:
        sx = item.image_width / vw
        sy = item.image_height / vh
        transform_parts.append(f"scale({sx:.4f},{sy:.4f})")
        if vx != 0 or vy != 0:
            transform_parts.append(f"translate({-vx:.1f},{-vy:.1f})")
    g.set("transform", " ".join(transform_parts))

    # Copy all children (defs, groups, paths, etc.) into our group
    for child in list(root):
        g.append(child)


def _render_arrowhead(parent: ET.Element, tail_x, tail_y, tip_x, tip_y,
                       stroke_width, color) -> None:
    """Render an arrowhead as an SVG polygon."""
    import math
    dx = tip_x - tail_x
    dy = tip_y - tail_y
    length = max(math.hypot(dx, dy), 1e-9)
    ux, uy = dx / length, dy / length
    arrow_size = max(stroke_width * 3, 8.0)
    px, py = -uy, ux
    bx = tip_x - ux * arrow_size
    by = tip_y - uy * arrow_size
    pts = (f"{tip_x:.1f},{tip_y:.1f} "
           f"{bx + px * arrow_size * 0.4:.1f},{by + py * arrow_size * 0.4:.1f} "
           f"{bx - px * arrow_size * 0.4:.1f},{by - py * arrow_size * 0.4:.1f}")
    poly = ET.SubElement(parent, "polygon")
    poly.set("points", pts)
    poly.set("fill", color)
    poly.set("stroke", "none")
