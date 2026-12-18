"""DiagramSerializer — save and load diagrams as .dgm JSON files."""

from __future__ import annotations

import base64
import json
import logging
from pathlib import Path

from PySide6.QtCore import QPointF, Qt

logger = logging.getLogger(__name__)


def _restore_stack_z(item, data: dict) -> None:
    """Re-apply the saved Z so stacking order survives a save/load trip.

    The absolute value is still derived data — ``reflow_z`` rewrites it from
    the layer index right after the load. What matters is the *relative*
    order within a layer, which reflow preserves by sorting on current Z, so
    a part brought to the front (or pasted on top) comes back on top rather
    than snapping to wherever its item type used to sit.
    """
    z = data.get("z")
    if isinstance(z, (int, float)):
        item.setZValue(float(z))


def _restore_group(item, data: dict) -> None:
    """Restore group stack from saved data (supports old and new format)."""
    raw = data.get("group")
    if isinstance(raw, list):
        item._group_ids = raw
        item._group_id = raw[-1] if raw else None
    elif isinstance(raw, str):
        # Legacy single group_id
        item._group_ids = [raw]
        item._group_id = raw
    else:
        item._group_ids = []
        item._group_id = None
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QGraphicsScene

# ---------------------------------------------------------------------------
# .dgm file format versioning
# ---------------------------------------------------------------------------
#
# Version string is "MAJOR.MINOR".
#
#   * Bump MINOR for additive, backward-compatible changes (new optional
#     fields). Old loaders ignore unknown keys; new loaders must fall back
#     to sensible defaults when an old file omits a new field.
#
#   * Bump MAJOR for breaking changes (renames, removals, semantic shifts,
#     restructured nesting). Each MAJOR bump must add a migration step in
#     ``_migrate`` that upgrades the previous MAJOR to the current one.
#
# Loader policy (see ``DiagramSerializer.load``):
#
#   * file MAJOR > code MAJOR  ->  refuse to load (file is from the future)
#   * file MAJOR < code MAJOR  ->  run migrations in sequence
#   * file MINOR > code MINOR  ->  load anyway (forward-compat best effort)
#   * file MINOR < code MINOR  ->  load anyway (defaults fill missing fields)
#
# When you bump the version, re-save the bundled examples by running
# ``python tools/resave_examples.py`` so they ship in the current format.
#
# Version history:
#   1.0 - initial format
#   1.1 - embed SVG data + metadata in each component for portability
#   2.0 - wire waypoints stored as port-relative offsets:
#         {"a": "src"|"tgt", "dx": float, "dy": float}.
#         The v1 absolute-coordinate form ([x, y]) is still accepted on
#         load and rebound to the closest endpoint port automatically.
#   2.1 - optional top-level "crossovers" list: per-pair wire crossover
#         style overrides [{"a": id, "b": id, "style": ..., "owner": ...}].
#   2.2 - optional junction "end_marker" field ("filled" | "open") for
#         explicit terminal dots on free wire ends.
#   2.3 - optional crossover "flip" field (bool) selecting the hop's
#         bulge side.
#   2.4 - optional connection "arrows" list — signal-flow direction
#         arrows riding on a wire: [{"t": float, "forward": bool,
#         "style"?: "filled"|"open", "size"?: float, "line_width"?: float}].
#   2.5 - wire waypoints are scene coordinates [x, y] again (the v1
#         form, which every 2.x reader already accepts). The 2.0 port-
#         relative form is still read and resolved through the port's
#         frame on load. See docs/wiring-interaction-redesign.md, I2.
#   2.6 - optional top-level "profile": the document's mode and
#         presentation, {"mode": str, "presentation"?: str,
#         "libraries"?: [str], "show_other"?: bool} (modes phase 1,
#         modes/profile.py). A file without one gets a profile inferred
#         from its parts on load.
#   2.7 - wire styles (modes phase 2, modes/wire_styles.py): optional
#         connection "dash" (visible dash/gap lengths in wire widths) and
#         "wire_style" ("<mode>/<style>"). A reader before 2.7 ignores
#         both and draws the wire solid. Also optional connection
#         "kinds_ok": true (modes phase 3, a port-kind mismatch kept on
#         purpose), like "style_deliberate" an additive check mark that a
#         reader without it simply ignores, so no version bump.
#         Also optional component "lead_end_markers": {port name:
#         "filled"|"open"}, an explicit dot on a part's lead end (the
#         junction "end_marker" of 2.2, for leads). Additive: a reader
#         without it draws the part with no dot, so no version bump.
#         Also optional junction "hide_dot": true, this tee's automatic
#         dot turned off. Additive: a reader without it draws the dot.
#   2.8 - curved wires: connection "routing_mode" may be "curve" (cubic
#         Beziers leaving each port along its lead), with optional
#         "curve_arms": [source, target] (arm length in scene units, null
#         = automatic). Optional connection "heads": "end" | "start" |
#         "both", arrowheads at the wire's ends. A reader before 2.8
#         routes a curve orthogonally and draws no heads.
#   2.9 - routable cables (a cable object, replaced in 2.10): a junction with
#         "cable_end": "coax" | "twisted_pair" is a cable end, whose
#         ports are "center" (the cable's own anchor) plus "pin", or "a"
#         and "b", for wires; a connection with "cable": {"kind", "spec",
#         "ends": [source, target]} is the cable itself (ends: "face" |
#         "back" | "cut"; its "arrows" are its "..." breaks). A reader
#         before 2.9 draws the cable as a plain wire and drops the wires
#         on its ends.
#   2.10 - cables are a wire style (items/cable_wire.py): any connection
#         may carry "cable": {"kind": "coax" | "twisted_pair", "size",
#         "outline", "ends": [source, target]}, drawn as that cable; its
#         "line_width" is the centre pin's (or the strands'). No more
#         cable-end junctions: a 2.9 "cable_end" junction loads as a plain
#         junction (wires on its "pin", "a" or "b" port join it there) and
#         a 2.9 cable as a cable wire of that presentation's medium size.
#         A reader before 2.10 draws a cable as a plain wire.
# ---------------------------------------------------------------------------

FORMAT_MAJOR = 2
FORMAT_MINOR = 10
FORMAT_VERSION = f"{FORMAT_MAJOR}.{FORMAT_MINOR}"


def _waypoints_from_data(wps, src_port, tgt_port) -> list:
    """Scene-coordinate waypoints from either on-disk form.

    ``[x, y]`` pairs are scene coordinates (format 1.x and 2.5+). The
    2.0-2.4 form ``{"a": "src"|"tgt", "dx", "dy"}`` is port-local; it is
    resolved through the named port's current frame, which is right
    because components are placed before their wires are built.
    """
    out = []
    for w in wps or []:
        if isinstance(w, dict):
            port = src_port if w.get("a", "src") == "src" else tgt_port
            out.append(port.mapToScene(QPointF(float(w.get("dx", 0.0)),
                                               float(w.get("dy", 0.0)))))
        else:
            out.append(QPointF(float(w[0]), float(w[1])))
    return out


def _parse_version(v: str) -> tuple[int, int]:
    """Parse a 'MAJOR.MINOR' version string into a (major, minor) tuple.

    Tolerates missing minor ('1' -> (1, 0)) and ignores trailing junk.
    Returns (1, 0) for unparseable input so legacy files load by default.
    """
    try:
        parts = str(v).split(".")
        major = int(parts[0])
        minor = int(parts[1]) if len(parts) > 1 else 0
        return major, minor
    except (ValueError, IndexError):
        return 1, 0


def _migrate(data: dict, from_major: int) -> dict:
    """Upgrade *data* from ``from_major`` to the current ``FORMAT_MAJOR``.

    Each step migrates one major version forward and is registered below.
    No-op when ``from_major == FORMAT_MAJOR``.
    """
    # No migrations registered yet — when adding the first MAJOR bump,
    # add an ``if from_major == 1: data = _migrate_1_to_2(data)`` line here.
    return data


# Tolerance for matching a saved port to a library port by position. Wider
# than the 0.3 pt grid-drift repairs, far narrower than any port spacing.
_PORT_MATCH_TOL = 1.0

# (def_key, embedded_svg, library ports) -> match. The library's ports are
# part of the key: a part renamed in the Inspector mid-session must not be
# answered from the cache built before the rename.
_PORT_MATCH_CACHE: dict[tuple, tuple[dict[str, str], tuple[float, float] | None]] = {}


def _match_saved_ports(def_key: str, comp_def, embedded_b64: str | None
                       ) -> tuple[dict[str, str], tuple[float, float] | None]:
    """Relate the ports a diagram was saved with to *comp_def*'s ports.

    Returns ``(aliases, shift)``.

    ``aliases`` maps a saved port name to the library port at the same
    position, where the two disagree. Wires reconnect by port name, but a
    library part's ports can be renamed after a diagram was saved --
    ``bot``/``top`` renamed to match where they sit, say -- and the old name
    may then still exist, meaning the other end. Matching by name alone would
    silently flip the wire. Every saved component embeds the SVG it was drawn
    with (format 1.1+), so a saved name is rebound by position instead. A
    port that genuinely moved, with nothing in its old place, keeps its name.

    ``shift`` is set when *every* saved port reappears offset by one and the
    same small vector: the whole symbol was translated (a grid-drift repair
    moving 59.7 to 60). The part snapped onto the grid by those ports when
    the diagram was drawn, so the loader moves the part back by the shift
    and the diagram's wires stay exactly where they were.
    """
    if not embedded_b64 or getattr(comp_def, "is_embedded", False):
        return {}, None
    key = (def_key, embedded_b64,
           tuple((p.name, p.x, p.y) for p in comp_def.ports))
    cached = _PORT_MATCH_CACHE.get(key)
    if cached is not None:
        return cached
    aliases: dict[str, str] = {}
    offsets: list[tuple[float, float]] = []
    try:
        from diagrammer.models.component_def import ComponentDef
        saved = ComponentDef.from_svg_text(
            base64.b64decode(embedded_b64).decode("utf-8"),
            path=Path(f"{Path(def_key).name}.svg"), infer_stretch=False)
    except Exception as exc:  # malformed embed: fall back to names
        logger.debug("Cannot read embedded ports of %s: %s", def_key, exc)
        saved = None
    if saved is not None:
        lib = {p.name: p for p in comp_def.ports}

        def near(a, b) -> bool:
            return (abs(a.x - b.x) <= _PORT_MATCH_TOL
                    and abs(a.y - b.y) <= _PORT_MATCH_TOL)

        for sp in saved.ports:
            same = lib.get(sp.name)
            if same is not None and near(same, sp):
                offsets.append((same.x - sp.x, same.y - sp.y))
                continue
            here = [p for p in comp_def.ports if near(p, sp)]
            if here:
                best = min(here, key=lambda p: abs(p.x - sp.x) + abs(p.y - sp.y))
                aliases[sp.name] = best.name
                offsets.append((best.x - sp.x, best.y - sp.y))
    shift = None
    if (saved is not None and offsets and len(offsets) == len(saved.ports)
            and len(saved.ports) == len(comp_def.ports)):
        dx, dy = offsets[0]
        if (abs(dx) > 1e-9 or abs(dy) > 1e-9) and all(
                abs(ox - dx) < 1e-6 and abs(oy - dy) < 1e-6 for ox, oy in offsets):
            shift = (dx, dy)
    result = (aliases, shift)
    _PORT_MATCH_CACHE[key] = result
    return result


def _port_aliases(def_key: str, comp_def, embedded_b64: str | None) -> dict[str, str]:
    """The name half of :func:`_match_saved_ports`."""
    return _match_saved_ports(def_key, comp_def, embedded_b64)[0]


#: Ports renamed in a shipped part, by library key: ``{old: new}``. The
#: position match above already rebinds these for any file that embeds its
#: SVG; this table covers files that don't (format 1.0, or an embed that
#: can't be read). Issue #47: the PAPER_2pt bias tees took their SLIDES_3pt
#: twins' names so Convert to Library can move wires across by name.
RENAMED_PORTS: dict[str, dict[str, str]] = {
    "PAPER_2pt/circuits/µwave/PASSIVE/BIAS_TEE0":
        {"top": "RF", "bottom": "COM", "dc": "DC"},
    "PAPER_2pt/circuits/µwave/PASSIVE/BIAS_TEE1":
        {"top": "RF", "bottom": "COM", "left": "DC"},
}
_RENAMED_PORTS_FOLDED = {k.casefold(): v for k, v in RENAMED_PORTS.items()}


def _renamed_ports(def_key: str, comp_def) -> dict[str, str]:
    """The :data:`RENAMED_PORTS` entries that apply to *comp_def*.

    Only where the part really has the new name and no longer the old one:
    a part loaded from its own embed (the library lacks it) or a user's
    fork that kept the old names keeps them, and its wires with them.
    """
    table = _RENAMED_PORTS_FOLDED.get(def_key.casefold())
    if not table or getattr(comp_def, "is_embedded", False):
        return {}
    names = {p.name for p in comp_def.ports}
    return {old: new for old, new in table.items()
            if new in names and old not in names}


def _bind_saved_ports(item, cd: dict) -> dict[str, str]:
    """Reconcile a just-placed component with the ports it was saved with.

    Call once *item* has its saved position, rotation, flip and stretch.
    Moves the item back by any whole-symbol repair (see
    :func:`_match_saved_ports`) and returns the port-name aliases its wires
    must be looked up through: the position match first, then
    :data:`RENAMED_PORTS` for names it left alone. Shared by ``.dgm`` and
    ``.dgmcomp`` loading.
    """
    aliases, shift = _match_saved_ports(
        cd["def_key"], item.component_def, cd.get("embedded_svg"))
    renamed = _renamed_ports(cd["def_key"], item.component_def)
    if renamed:
        aliases = {**renamed, **aliases}
    if shift is not None:
        # In the item's own frame, so rotation, flip and stretch all apply.
        d = item.mapToScene(QPointF(*shift)) - item.mapToScene(QPointF(0, 0))
        item.setPos(item.pos() - d)
    return aliases


class _IncompatibleFormatError(Exception):
    """Raised when a .dgm file was saved by a newer MAJOR version."""


class DiagramSerializer:
    """Save and load diagram state to/from JSON files."""

    @staticmethod
    def save(scene: QGraphicsScene, path: str | Path) -> None:
        """Serialize all scene items to a .dgm JSON file."""
        from diagrammer.items.annotation_item import AnnotationItem
        from diagrammer.items.component_item import ComponentItem
        from diagrammer.items.connection_item import ConnectionItem
        from diagrammer.items.junction_item import JunctionItem
        from diagrammer.items.shape_item import EllipseItem, LineItem, RectangleItem, ShapeItem
        from diagrammer.items.svg_image_item import SvgImageItem

        # Normalize z-values before saving to capture actual stacking order.
        # scene.items() returns descending stacking order (topmost first).
        # Items with equal z-values are ordered by insertion order in Qt,
        # which is lost on reload — so we assign unique z-values now.
        all_items = scene.items(Qt.SortOrder.AscendingOrder)  # bottom to top
        for i, item in enumerate(all_items):
            if isinstance(item, (ComponentItem, ConnectionItem, JunctionItem,
                                 RectangleItem, EllipseItem, LineItem, AnnotationItem,
                                 SvgImageItem)):
                item.setZValue(float(i))

        # Save layers
        from diagrammer.canvas.scene import DiagramScene
        layers_data = []
        if isinstance(scene, DiagramScene):
            layers_data = scene.layer_manager.to_list()

        data: dict = {
            "version": FORMAT_VERSION,
            "layers": layers_data,
            "components": [],
            "connections": [],
            "junctions": [],
            "shapes": [],
            "annotations": [],
            "svg_images": [],
        }
        if getattr(scene, "labels_hidden", False):
            data["labels_hidden"] = True
        profile = getattr(scene, "profile", None)
        if profile is not None:
            data["profile"] = profile.to_data()

        # Serialize components
        for item in scene.items():
            if isinstance(item, ComponentItem):
                data["components"].append(_serialize_component(item))

        # Serialize junctions
        for item in scene.items():
            if isinstance(item, JunctionItem):
                data["junctions"].append(_serialize_junction(item))

        # Serialize connections (after components/junctions so IDs are known)
        for item in scene.items():
            if isinstance(item, ConnectionItem):
                data["connections"].append(_serialize_connection(item))

        # Serialize crossover overrides (2.1+), pruning entries whose
        # wires no longer exist
        if isinstance(scene, DiagramScene) and getattr(scene, "_crossover_overrides", None):
            conn_ids = {c["id"] for c in data["connections"]}
            crossovers = []
            for key, entry in scene._crossover_overrides.items():
                ids = sorted(key)
                if len(ids) == 2 and ids[0] in conn_ids and ids[1] in conn_ids:
                    xd = {
                        "a": ids[0],
                        "b": ids[1],
                        "style": entry.get("style"),
                        "owner": entry.get("owner"),
                    }
                    if entry.get("flip"):
                        xd["flip"] = True
                    crossovers.append(xd)
            if crossovers:
                data["crossovers"] = crossovers

        # Serialize shapes
        for item in scene.items():
            if isinstance(item, RectangleItem):
                data["shapes"].append(_serialize_shape(item, "rectangle"))
            elif isinstance(item, EllipseItem):
                data["shapes"].append(_serialize_shape(item, "ellipse"))
            elif isinstance(item, LineItem):
                data["shapes"].append(_serialize_line(item))

        # Serialize SVG images
        for item in scene.items():
            if isinstance(item, SvgImageItem):
                data["svg_images"].append(_serialize_svg_image(item))

        # Serialize annotations
        for item in scene.items():
            if isinstance(item, AnnotationItem):
                data["annotations"].append(_serialize_annotation(item))

        Path(path).write_text(json.dumps(data, indent=2))

    @staticmethod
    def load(scene: QGraphicsScene, path: str | Path, library=None) -> list[str]:
        """Load a .dgm JSON file and populate the scene.

        Returns a list of ``def_key`` strings for components that were
        reconstructed from embedded SVG data because they were not found
        in the current library.
        """
        from diagrammer.items.annotation_item import AnnotationItem
        from diagrammer.items.component_item import ComponentItem
        from diagrammer.items.connection_item import ConnectionItem
        from diagrammer.items.junction_item import JunctionItem
        from diagrammer.items.shape_item import EllipseItem, LineItem, RectangleItem
        from diagrammer.items.svg_image_item import SvgImageItem
        from diagrammer.panels.settings_dialog import app_settings

        data = json.loads(Path(path).read_text())
        file_major, file_minor = _parse_version(data.get("version", "1.0"))

        if file_major > FORMAT_MAJOR:
            raise _IncompatibleFormatError(
                f"Cannot open '{Path(path).name}': file format version "
                f"{file_major}.{file_minor} is newer than this build supports "
                f"(max {FORMAT_VERSION}). Please update Diagrammer."
            )
        if file_major < FORMAT_MAJOR:
            data = _migrate(data, file_major)

        # Clear the scene
        scene.clear()

        # Restore layers
        from diagrammer.canvas.scene import DiagramScene
        if isinstance(scene, DiagramScene) and "layers" in data:
            scene.layer_manager.from_list(data["layers"])
        if isinstance(scene, DiagramScene):
            scene.set_labels_hidden(bool(data.get("labels_hidden", False)))

        # ID → item mapping for resolving connection references
        id_map: dict[str, object] = {}

        # Load components
        embedded_fallback_keys: list[str] = []
        # instance id -> {saved port name: current port name}
        port_aliases: dict[str, dict[str, str]] = {}
        from diagrammer.io.retired_parts import migrate_component
        for cd in data.get("components", []):
            cd = migrate_component(cd, library)
            comp_def = library.get(cd["def_key"]) if library else None
            if comp_def is None and "embedded_svg" in cd:
                try:
                    from diagrammer.models.component_def import ComponentDef
                    svg_bytes = base64.b64decode(cd["embedded_svg"])
                    meta = cd.get("embedded_meta", {})
                    comp_def = ComponentDef.from_embedded(meta, svg_bytes)
                    embedded_fallback_keys.append(cd["def_key"])
                except (ValueError, KeyError, OSError) as exc:
                    logger.debug("Failed to reconstruct embedded component %s: %s",
                                 cd.get("def_key", "?"), exc)
                    comp_def = None
            if comp_def is None:
                continue
            item = ComponentItem(comp_def, instance_id=cd.get("id"))
            item.setPos(QPointF(cd["pos"][0], cd["pos"][1]))
            if cd.get("rotation", 0):
                item.rotate_by(cd["rotation"])
            if cd.get("flip_h"):
                item.set_flip_h(True)
            if cd.get("flip_v"):
                item.set_flip_v(True)
            if cd.get("stretch_dx", 0) or cd.get("stretch_dy", 0):
                item.set_stretch(cd.get("stretch_dx", 0), cd.get("stretch_dy", 0))
            # Restore per-instance style overrides
            if "style_overrides" in cd:
                from diagrammer.models.svg_style_override import ComponentStyleOverrides
                item.set_style_overrides(ComponentStyleOverrides.from_dict(cd["style_overrides"]))
            if "labels" in cd:
                item.labels_from_dict(cd["labels"])
            if isinstance(cd.get("lead_end_markers"), dict):
                item.lead_end_markers = cd["lead_end_markers"]
            item._layer_index = cd.get("layer", 0)
            scene.addItem(item)
            _restore_group(item, cd)
            _restore_stack_z(item, cd)
            id_map[item.instance_id] = item
            aliases = _bind_saved_ports(item, cd)
            if aliases:
                port_aliases[item.instance_id] = aliases

        _restore_profile(scene, data)

        # Load junctions (a 2.9 cable end is a plain junction now)
        for jd in data.get("junctions", []):
            item = JunctionItem(instance_id=jd.get("id"))
            item.setPos(QPointF(jd["pos"][0], jd["pos"][1]))
            item._layer_index = jd.get("layer", 0)
            scene.addItem(item)
            if jd.get("end_marker") in ("filled", "open"):
                item.end_marker = jd["end_marker"]
            if jd.get("hide_dot"):
                item.hide_dot = True
            _restore_group(item, jd)
            _restore_stack_z(item, jd)
            id_map[item.instance_id] = item

        # Load connections
        for cd in data.get("connections", []):
            src_comp = id_map.get(cd["source"]["component_id"])
            tgt_comp = id_map.get(cd["target"]["component_id"])
            if src_comp is None or tgt_comp is None:
                continue

            # Find ports
            src_port = None
            tgt_port = None
            if hasattr(src_comp, 'port_by_name'):
                name = cd["source"]["port_name"]
                name = port_aliases.get(src_comp.instance_id, {}).get(name, name)
                src_port = src_comp.port_by_name(name)
            elif hasattr(src_comp, 'port'):
                src_port = src_comp.port  # JunctionItem
            if hasattr(tgt_comp, 'port_by_name'):
                name = cd["target"]["port_name"]
                name = port_aliases.get(tgt_comp.instance_id, {}).get(name, name)
                tgt_port = tgt_comp.port_by_name(name)
            elif hasattr(tgt_comp, 'port'):
                tgt_port = tgt_comp.port

            if src_port is None or tgt_port is None:
                continue

            conn = ConnectionItem(src_port, tgt_port, instance_id=cd.get("id"))
            # Apply style
            if "line_width" in cd:
                conn.line_width = cd["line_width"]
            if "line_color" in cd:
                conn.line_color = QColor(cd["line_color"])
            conn.style_deliberate = bool(cd.get("style_deliberate", False))
            conn.kinds_ok = bool(cd.get("kinds_ok", False))
            if "corner_radius" in cd:
                conn.corner_radius = cd["corner_radius"]
            if "routing_mode" in cd:
                conn.routing_mode = cd["routing_mode"]
            restore_wire_pattern(conn, cd)
            if conn.style_deliberate and _deliberate_by_preset(scene, conn):
                conn.style_deliberate = False
            if cd.get("closed"):
                conn.closed = True
            # Direction arrows (2.4+) — tolerant of malformed entries
            if "arrows" in cd:
                from diagrammer.items.connection_item import (
                    WIRE_ARROW_STYLES,
                    WireArrow,
                )
                arrows = []
                for ad in cd.get("arrows") or []:
                    if not isinstance(ad, dict):
                        continue
                    try:
                        t = max(0.0, min(1.0, float(ad.get("t", 0.5))))
                    except (TypeError, ValueError):
                        continue
                    style = ad.get("style")
                    if style not in WIRE_ARROW_STYLES:
                        style = None
                    size = ad.get("size")
                    lw = ad.get("line_width")
                    arrows.append(WireArrow(
                        t=t,
                        forward=bool(ad.get("forward", True)),
                        style=style,
                        size=float(size) if isinstance(size, (int, float)) else None,
                        line_width=float(lw) if isinstance(lw, (int, float)) else None,
                    ))
                if arrows:
                    conn.arrows = arrows
            # Apply waypoints. The v2 form is {"a", "dx", "dy"} and binds
            # directly to the resolved port. The legacy v1 form is [x, y]
            # in scene coordinates and rebinds via the closest-port helper
            # for backward compat (see version history above).
            wps = _waypoints_from_data(cd.get("waypoints"), src_port, tgt_port)
            if wps:
                conn.vertices = wps
            # Older files carry a waypoint on every junction endpoint — the
            # free end's grab handle before junctions were items of their
            # own — and whatever bends a segment drag straightened out.
            # Both are redundant by construction; drop them on the way in.
            if conn.simplify_waypoints():
                conn.update_route()
            conn._layer_index = cd.get("layer", 0)
            scene.addItem(conn)
            scene.register_connection(conn)
            _restore_group(conn, cd)
            _restore_stack_z(conn, cd)
            id_map[conn.instance_id] = conn

        # Load crossover overrides (2.1+) — tolerant of malformed entries
        if isinstance(scene, DiagramScene):
            for xd in data.get("crossovers", []):
                if not isinstance(xd, dict):
                    continue
                a, b = xd.get("a"), xd.get("b")
                if (a == b
                        or not isinstance(id_map.get(a), ConnectionItem)
                        or not isinstance(id_map.get(b), ConnectionItem)):
                    continue
                entry = {}
                if xd.get("style") in ("plain", "hop"):
                    entry["style"] = xd["style"]
                if xd.get("owner") in (a, b):
                    entry["owner"] = xd["owner"]
                if xd.get("flip") is True:
                    entry["flip"] = True
                if entry:
                    scene._crossover_overrides[frozenset((a, b))] = entry

        # Load shapes
        for sd in data.get("shapes", []):
            shape_type = sd.get("type")
            if shape_type == "rectangle":
                item = RectangleItem(
                    width=sd.get("width", 100),
                    height=sd.get("height", 60),
                    instance_id=sd.get("id"),
                )
            elif shape_type == "ellipse":
                item = EllipseItem(
                    width=sd.get("width", 80),
                    height=sd.get("height", 80),
                    instance_id=sd.get("id"),
                )
            elif shape_type == "line":
                item = LineItem(
                    start=QPointF(sd["start"][0], sd["start"][1]),
                    end=QPointF(sd["end"][0], sd["end"][1]),
                    instance_id=sd.get("id"),
                )
            else:
                continue

            item.setPos(QPointF(sd["pos"][0], sd["pos"][1]))
            item._layer_index = sd.get("layer", 0)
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
            # Phase C: prefer the persistent intrinsic transform fields
            # when present (v2.x); fall back to the v1 ``rotation`` key
            # via ``rotate_by`` so old files apply rotation through the
            # new mechanism with the same visual result.
            if sd.get("flip_h"):
                item.set_flip_h(True)
            if sd.get("flip_v"):
                item.set_flip_v(True)
            angle = sd.get("rotation_angle", sd.get("rotation", 0)) or 0
            if angle:
                item.rotate_by(angle)
            # Line-specific properties
            if hasattr(item, 'cap_style') and "cap_style" in sd:
                item.cap_style = sd["cap_style"]
            if hasattr(item, 'arrow_style') and "arrow_style" in sd:
                item.arrow_style = sd["arrow_style"]
            if hasattr(item, 'arrow_type') and "arrow_type" in sd:
                item.arrow_type = sd["arrow_type"]
            if hasattr(item, 'arrow_scale') and "arrow_scale" in sd:
                item.arrow_scale = sd["arrow_scale"]
            if hasattr(item, 'arrow_extend') and "arrow_extend" in sd:
                item.arrow_extend = sd["arrow_extend"]
            scene.addItem(item)
            _restore_group(item, sd)
            _restore_stack_z(item, sd)

        # Load SVG images
        for sid in data.get("svg_images", []):
            svg_data = base64.b64decode(sid["svg_data"])
            item = SvgImageItem(
                svg_data,
                width=sid.get("width"),
                height=sid.get("height"),
                instance_id=sid.get("id"),
            )
            item.setPos(QPointF(sid["pos"][0], sid["pos"][1]))
            if sid.get("flip_h"):
                item.set_flip_h(True)
            if sid.get("flip_v"):
                item.set_flip_v(True)
            angle = sid.get("rotation_angle", 0) or 0
            if angle:
                item.rotate_by(angle)
            item._layer_index = sid.get("layer", 0)
            scene.addItem(item)
            _restore_group(item, sid)
            _restore_stack_z(item, sid)

        # Load annotations
        for ad in data.get("annotations", []):
            item = AnnotationItem(instance_id=ad.get("id"))
            # Restore font properties BEFORE setting text (affects math rendering)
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
            # Use source_text if available (preserves $..$ math for re-editing)
            if "source_text" in ad:
                item.text_content = ad["source_text"]
            elif "html" in ad:
                item.setHtml(ad["html"])
            elif "text" in ad:
                item.setPlainText(ad["text"])
            # Phase C: persistent intrinsic transform fields. Set pos
            # FIRST, then apply flip/rotation so the recompute logic in
            # _try_render_math (triggered by text_content above) sees the
            # final position. Otherwise it would correct against an old
            # default position and shift the annotation.
            item.setPos(QPointF(ad["pos"][0], ad["pos"][1]))
            if ad.get("flip_h"):
                item.set_flip_h(True)
            if ad.get("flip_v"):
                item.set_flip_v(True)
            angle = ad.get("rotation_angle", ad.get("rotation", 0)) or 0
            if angle:
                item.rotate_by(angle)
            item._layer_index = ad.get("layer", 0)
            scene.addItem(item)
            _restore_group(item, ad)
            _restore_stack_z(item, ad)

        # Recompute Z values from layer index (Illustrator semantics).
        # The saved per-item z values restored above only seed the relative
        # order within each layer; reflow_z turns them back into the current
        # band geometry.
        from diagrammer.canvas.scene import DiagramScene
        if isinstance(scene, DiagramScene):
            merged = scene.merge_coincident_junctions()
            if merged:
                logger.info("Merged %d coincident junction(s) on load", merged)
            scene.reflow_z()
            scene.update_connections()

        return embedded_fallback_keys


# -- Serialization helpers --

def restore_wire_pattern(conn, cd: dict) -> None:
    """Apply a saved wire's ``dash`` and ``wire_style`` (2.7) and its
    ``heads`` and ``curve_arms`` (2.8), tolerating junk: a bad value
    draws the plain wire rather than failing the load."""
    heads = cd.get("heads")
    if isinstance(heads, str):
        conn.heads = heads  # the setter drops an unknown value
    arms = cd.get("curve_arms")
    if isinstance(arms, (list, tuple)) and len(arms) == 2 and all(
            v is None or (isinstance(v, (int, float))
                          and not isinstance(v, bool) and v >= 0)
            for v in arms):
        conn.curve_arms = tuple(arms)
    dash = cd.get("dash")
    if isinstance(dash, (list, tuple)) and all(
            isinstance(v, (int, float)) and not isinstance(v, bool) and v >= 0
            for v in dash):
        conn.dash = dash
    key = cd.get("wire_style")
    if isinstance(key, str) and key:
        from diagrammer.modes.wire_styles import canonical_key
        conn.wire_style = canonical_key(key)
    restore_cable(conn, cd.get("cable"))


#: A 2.9 cable object's look per presentation ("spec"): its medium coax
#: outline, its twisted pair's swing, and the conductor width its library
#: drew (the 2.9 cable saved a meaningless line_width of 1).
_V29_CABLES = {
    "paper": (1.0, 8.4, 2.0),
    "slides": (1.6, 12.6, 3.0),
    "lab": (1.6, 20.0, 6.0),
}


def restore_cable(conn, data) -> None:
    """Apply a saved ``cable`` (2.10, or a 2.9 cable object's), tolerating
    junk: a bad value draws the plain wire."""
    from diagrammer.items.cable_wire import COAX, CableLook
    if not isinstance(data, dict):
        conn.cable = None
        return
    if "spec" in data and "size" not in data:          # 2.9 cable object
        outline, swing, width = _V29_CABLES.get(str(data.get("spec")),
                                                _V29_CABLES["paper"])
        kind = data.get("kind")
        data = {**data, "size": 27.2 if kind == COAX else swing,
                "outline": outline}
        conn.line_width = width
    look = CableLook.from_data(data)
    ends = data.get("ends")
    if look is not None and isinstance(ends, (list, tuple)) and len(ends) == 2:
        try:
            conn.cable_ends = tuple(ends)
        except ValueError:
            pass
    conn.cable = look


def _deliberate_by_preset(scene, conn) -> bool:
    """Whether *conn*'s deliberate mark is only the one a styled wire used
    to be given when drawn (before the wiring check learned to measure a
    wire against its style): its style sets a width or colour and the wire
    still has exactly those. Such a mark hid the wire from every check, so
    it is dropped on load; a wire changed since keeps it."""
    from diagrammer.modes.wire_styles import resolve
    from diagrammer.wirecheck import WIDTH_TOL, colors_match
    try:
        st = resolve(getattr(conn, "wire_style", None),
                     getattr(scene, "profile", None))
    except Exception:
        return False
    if st is None or (st.width is None and st.color is None):
        return False
    if st.width is not None and abs(conn.line_width - st.width) > WIDTH_TOL:
        return False
    return st.color is None or colors_match(conn.line_color.name(), st.color)


def _restore_profile(scene, data: dict) -> None:
    """Set the scene's document profile from the file, or infer one from
    the parts it names (a file saved before 2.6). Every part counts, even
    one that failed to load: it still says what the document was drawn in.
    """
    if not hasattr(scene, "set_profile"):
        return
    from collections import Counter

    from diagrammer.modes.profile import DocumentProfile, infer_profile
    profile = DocumentProfile.from_data(data.get("profile"))
    if profile is None:
        counts = Counter(str(cd.get("def_key", "")).split("/", 1)[0]
                         for cd in data.get("components", [])
                         if isinstance(cd, dict))
        profile = infer_profile(counts)
    scene.set_profile(profile)


def _serialize_component(item) -> dict:
    d = {
        "id": item.instance_id,
        "def_key": item.library_key,
        "pos": [item.pos().x(), item.pos().y()],
        "rotation": item.rotation_angle,
        "flip_h": item.flip_h,
        "flip_v": item.flip_v,
        "stretch_dx": item.stretch_dx,
        "stretch_dy": item.stretch_dy,
        "layer": getattr(item, '_layer_index', 0),
        "z": item.zValue(),
        "group": getattr(item, '_group_ids', []) or [],
    }
    # Only serialize style overrides if non-empty
    if hasattr(item, '_style_overrides') and not item.style_overrides.is_empty():
        d["style_overrides"] = item.style_overrides.to_dict()
    labels = item.labels_to_dict() if hasattr(item, "labels_to_dict") else {}
    if labels:
        d["labels"] = labels
    if getattr(item, "lead_end_markers", None):
        d["lead_end_markers"] = item.lead_end_markers
    # Embed SVG data for portability (best-effort)
    comp_def = item.component_def
    try:
        svg_data = comp_def.svg_bytes or comp_def.svg_path.read_bytes()
        d["embedded_svg"] = base64.b64encode(svg_data).decode("ascii")
        d["embedded_meta"] = {"name": comp_def.name, "category": comp_def.category}
    except (OSError, AttributeError) as exc:
        logger.debug("Failed to embed SVG data for component: %s", exc)
    return d


def _serialize_junction(item) -> dict:
    data = {
        "id": item.instance_id,
        "pos": [item.pos().x(), item.pos().y()],
        "layer": getattr(item, '_layer_index', 0),
        "z": item.zValue(),
        "group": getattr(item, '_group_ids', []) or [],
    }
    if getattr(item, 'end_marker', "none") != "none":
        data["end_marker"] = item.end_marker
    if getattr(item, 'hide_dot', False):
        data["hide_dot"] = True
    return data


def _serialize_arrow(a) -> dict:
    """Serialize a WireArrow, omitting unset (use-default) style fields."""
    d = {"t": a.t, "forward": a.forward}
    if a.style is not None:
        d["style"] = a.style
    if a.size is not None:
        d["size"] = a.size
    if a.line_width is not None:
        d["line_width"] = a.line_width
    return d


def _serialize_connection(item) -> dict:
    src_port = item.source_port
    tgt_port = item.target_port

    data = {
        "id": item.instance_id,
        "source": {
            "component_id": src_port.component.instance_id,
            "port_name": src_port.port_name,
        },
        "target": {
            "component_id": tgt_port.component.instance_id,
            "port_name": tgt_port.port_name,
        },
        "waypoints": [[w.x(), w.y()] for w in item.vertices],
        "line_width": item.line_width,
        "line_color": item.line_color.name(),
        "corner_radius": item.corner_radius,
        "routing_mode": item.routing_mode,
        "closed": item.closed,
        "layer": getattr(item, '_layer_index', 0),
        "z": item.zValue(),
        "group": getattr(item, '_group_ids', []) or [],
    }
    # Wiring checks (#47): additive optional field, only when set
    if item.style_deliberate:
        data["style_deliberate"] = True
    # Port kinds (modes phase 3): a kept kind mismatch, only when set
    if getattr(item, "kinds_ok", False):
        data["kinds_ok"] = True
    # Wire styles (2.7+) — additive optional fields, only when set
    if item.dash:
        data["dash"] = list(item.dash)
    if item.wire_style:
        data["wire_style"] = item.wire_style
    # Curved wires and end arrowheads (2.8+) — only when set
    if getattr(item, "heads", "none") != "none":
        data["heads"] = item.heads
    if any(v is not None for v in getattr(item, "curve_arms", (None, None))):
        data["curve_arms"] = list(item.curve_arms)
    # Direction arrows (2.4+) — additive optional field, only when present
    if item._arrows:
        data["arrows"] = [_serialize_arrow(a) for a in item._arrows]
    # Cable wires (2.10+)
    if getattr(item, "is_cable", False):
        data["cable"] = {**item.cable.to_data(), "ends": list(item.cable_ends)}
    return data


def _serialize_shape(item, shape_type: str) -> dict:
    d = {
        "id": item.instance_id,
        "type": shape_type,
        "pos": [item.pos().x(), item.pos().y()],
        "width": item.shape_width,
        "height": item.shape_height,
        "stroke_color": item.stroke_color.name(QColor.NameFormat.HexArgb),
        "stroke_width": item.stroke_width,
        "dash_style": item.dash_style,
    }
    if hasattr(item, 'fill_color'):
        d["fill_color"] = item.fill_color.name(QColor.NameFormat.HexArgb)
    if hasattr(item, 'corner_radius'):
        d["corner_radius"] = item.corner_radius
    # Phase C: persistent intrinsic transform fields. ``rotation`` stays
    # in sync with ``rotation_angle`` so v2 files load on older builds
    # via the legacy setRotation() path with the same visual result.
    d["rotation"] = item.rotation_angle
    d["rotation_angle"] = item.rotation_angle
    d["flip_h"] = item.flip_h
    d["flip_v"] = item.flip_v
    d["layer"] = getattr(item, '_layer_index', 0)
    d["z"] = item.zValue()
    d["group"] = getattr(item, '_group_ids', []) or []
    return d


def _serialize_line(item) -> dict:
    return {
        "id": item.instance_id,
        "type": "line",
        "pos": [item.pos().x(), item.pos().y()],
        "start": [item.line_start.x(), item.line_start.y()],
        "end": [item.line_end.x(), item.line_end.y()],
        "stroke_color": item.stroke_color.name(QColor.NameFormat.HexArgb),
        "stroke_width": item.stroke_width,
        "dash_style": item.dash_style,
        "cap_style": item.cap_style,
        "arrow_style": item.arrow_style,
        "arrow_type": item.arrow_type,
        "arrow_scale": item.arrow_scale,
        "arrow_extend": item.arrow_extend,
        # Phase C: persistent intrinsic transform fields. Lines pivot
        # around their midpoint via these — kept in sync with Qt's
        # ``rotation`` for one-direction backward compat with older
        # builds reading new files.
        "rotation": item.rotation_angle,
        "rotation_angle": item.rotation_angle,
        "flip_h": item.flip_h,
        "flip_v": item.flip_v,
        "layer": getattr(item, '_layer_index', 0),
        "z": item.zValue(),
        "group": getattr(item, '_group_ids', []) or [],
    }


def _serialize_svg_image(item) -> dict:
    return {
        "id": item.instance_id,
        "pos": [item.pos().x(), item.pos().y()],
        "width": item.image_width,
        "height": item.image_height,
        "svg_data": base64.b64encode(item.svg_data).decode("ascii"),
        "rotation_angle": getattr(item, 'rotation_angle', 0.0),
        "flip_h": getattr(item, 'flip_h', False),
        "flip_v": getattr(item, 'flip_v', False),
        "layer": getattr(item, '_layer_index', 0),
        "z": item.zValue(),
        "group": getattr(item, '_group_ids', []) or [],
    }


def _serialize_annotation(item) -> dict:
    return {
        "id": item.instance_id,
        "pos": [item.pos().x(), item.pos().y()],
        "source_text": item.source_text,
        "html": item.html_content,
        "font_family": item.font_family,
        "font_size": item.font_size,
        "font_bold": item.font_bold,
        "font_italic": item.font_italic,
        "text_color": item.text_color.name(),
        # Phase C: persistent intrinsic transform fields. Annotations
        # pivot around the cached intrinsic anchor; ``rotation`` is
        # mirrored from ``rotation_angle`` so old builds reading new
        # files still apply the rotation visually (with a slightly
        # different anchor — the visible position will jump on first
        # save in the old build, but undo recovers).
        "rotation": item.rotation_angle,
        "rotation_angle": item.rotation_angle,
        "flip_h": item.flip_h,
        "flip_v": item.flip_v,
        "layer": getattr(item, '_layer_index', 0),
        "z": item.zValue(),
        "group": getattr(item, '_group_ids', []) or [],
    }
