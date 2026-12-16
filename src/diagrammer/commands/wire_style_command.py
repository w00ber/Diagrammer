"""Applying wire-style presets (modes phase 2) as undo steps.

A preset (:class:`diagrammer.modes.WireStyle`) is turned into concrete
values on the wire, and the wire remembers the preset's key
(``wire_style``) so that a later edit of the document's version of the
style re-applies to every wire carrying it. A field the style leaves unset
means what the wire would get without one: the width and colour its leads
agree on (the app defaults when they don't), the app's default corner
radius, and the wire's own routing. See ``docs/modes.md``.
"""

from __future__ import annotations

from PySide6.QtGui import QColor, QUndoCommand

from diagrammer.items.cable_wire import look_from_style

#: What a style sets on a wire, and so what one undo step snapshots.
STYLE_ATTRS = ("line_width", "line_color", "corner_radius", "routing_mode",
               "dash", "heads", "cable", "wire_style", "style_deliberate")


def _snapshot(conn) -> dict:
    snap = {a: getattr(conn, a) for a in STYLE_ATTRS}
    snap["line_color"] = QColor(snap["line_color"])
    return snap


def _restore(conn, snap: dict) -> None:
    for attr, val in snap.items():
        setattr(conn, attr, QColor(val) if attr == "line_color" else val)
    conn.update_route()
    conn.update()


def part_library(port) -> str | None:
    """Top-level library folder of the part *port* belongs to; None for a
    junction or a part with no library key."""
    key = getattr(getattr(port, "component", None), "library_key", None)
    if not isinstance(key, str) or not key:
        return None
    return key.split("/", 1)[0]


def port_kind(port) -> str | None:
    """The kind declared at *port* (``data-kind``), or None."""
    pdef = getattr(port, "port_def", None)
    return getattr(pdef, "kind", None) if pdef is not None else None


def kind_style_key(scene, source_port, target_port=None) -> str | None:
    """The style a new wire between these ports starts with because of a
    port kind (modes phase 3): the source port's kind's ``wire_style``,
    else the target's; None when neither names one that resolves."""
    from diagrammer.modes.port_kinds import style_key_for
    profile = getattr(scene, "profile", None)
    for port in (source_port, target_port):
        if port is None:
            continue
        key = style_key_for(part_library(port), port_kind(port), profile)
        if key is not None:
            return key
    return None


def new_wire_style_key(scene, source_port, target_port=None) -> str | None:
    """The style a new wire is given when nobody named one: a port kind's
    (:func:`kind_style_key`), else the style already on the line
    (:func:`line_style_key`), else the context mode's default."""
    from diagrammer.modes.wire_styles import default_key
    mode_id = context_mode_for(scene, source_port, target_port)
    return (kind_style_key(scene, source_port, target_port)
            or line_style_key(scene, source_port, target_port, mode_id)
            or default_key(mode_id, getattr(scene, "profile", None)))


def line_style_key(scene, source_port, target_port, mode_id: str
                   ) -> str | None:
    """The style of the line a new wire continues, when neither end has a
    port kind: a pipe drawn from a valve on a Cold water line is Cold water
    too (Joe, 2026-12-14). Only in a mode that declares port kinds
    (Vacuum, Plumbing), where a style names what runs through the pipe; a
    Circuits wire is not continued as dashed past a resistor.

    The line is any wire already on either end's port (a junction's
    included), then on the other ports of an end's part when that part
    declares no kinds at all (a valve, a union: the line passes through
    it). Only a style of *mode_id*'s set counts. None when nothing says."""
    from diagrammer.modes.profile import find_mode
    mode = find_mode(mode_id)
    if mode is None or not mode.port_kinds or scene is None \
            or not hasattr(scene, "connections_on_port"):
        return None
    ends = [p for p in (source_port, target_port) if p is not None]
    ports = list(ends)
    for port in ends:
        comp = getattr(port, "component", None)
        others = [p for p in getattr(comp, "ports", ()) or () if p is not port]
        if getattr(comp, "component_def", None) is not None and \
                not any(port_kind(p) for p in (port, *others)):
            ports.extend(others)
    prefix = mode_id + "/"
    for port in ports:
        for conn in scene.connections_on_port(port):
            key = getattr(conn, "wire_style", None)
            if isinstance(key, str) and key.startswith(prefix):
                return key
    return None


def context_mode_for(scene, source_port, target_port=None) -> str:
    """Whose wire styles a wire between these ports offers (the start
    part's mode; see :func:`diagrammer.modes.wire_styles.context_mode`)."""
    from diagrammer.modes.wire_styles import context_mode
    libs = [part_library(source_port)]
    if target_port is not None:
        libs.append(part_library(target_port))
    return context_mode(libs, getattr(scene, "profile", None))


def styles_offered(scene, conn) -> list:
    """``[(key, WireStyle)]`` a wire offers: its context mode's set, plus
    the style it carries if that comes from another mode (a cross-mode wire
    keeps its style)."""
    from diagrammer.modes.wire_styles import resolve, styles_for
    profile = getattr(scene, "profile", None)
    out = styles_for(context_mode_for(scene, conn.source_port,
                                      conn.target_port), profile)
    key = conn.wire_style
    if key and all(k != key for k, _s in out):
        st = resolve(key, profile)
        if st is not None:
            out.append((key, st))
    return out


def styled_values(scene, conn, key: str | None, style) -> dict:
    """The attribute values *style* gives *conn* (see the module doc)."""
    from diagrammer.commands.connect_command import wire_width_for
    from diagrammer.panels.settings_dialog import app_settings
    from diagrammer.wirecheck import WIDTH_TOL, colors_match
    from diagrammer.wirecheck.scene import expected_style

    from diagrammer.wirecheck.scene import norm_width

    lead_w, lead_c = expected_style(scene, conn)
    # No lead to follow (a run between junctions): the presentation's
    # width, so a Slides cable is 3 pt wherever it is drawn.
    base_w = lead_w or wire_width_for(conn.source_port, conn.target_port) \
        or norm_width(getattr(scene, "profile", None)) \
        or app_settings.default_line_width
    if style.width is not None:
        width = style.width
    else:
        width = base_w * (style.width_scale or 1.0)
    color = QColor(style.color or lead_c
                   or QColor(app_settings.default_line_color).name())
    # What the style sets is what the wiring check expects of this wire
    # (wirecheck: style_width / style_color); only what it leaves to the
    # leads can make it differ from them.
    deliberate = ((style.width is None and style.width_scale in (None, 1.0)
                   and lead_w is not None and abs(width - lead_w) > WIDTH_TOL)
                  or (style.color is None and lead_c is not None
                      and not colors_match(color.name(), lead_c)))
    return {
        "line_width": float(width),
        "line_color": color,
        "corner_radius": (style.corner_radius
                          if style.corner_radius is not None
                          else app_settings.default_corner_radius),
        "routing_mode": style.routing or conn.routing_mode,
        "dash": tuple(style.dash),
        "heads": style.heads or conn.heads,
        "cable": look_from_style(style),
        "wire_style": key,
        "style_deliberate": deliberate,
    }


#: Tolerance for comparing a wire's look with its style's.
_TOL = 1e-3


def matches_style(scene, conn, style) -> bool:
    """Whether *conn* looks exactly as *style* would make it."""
    want = styled_values(scene, conn, conn.wire_style, style)
    return (abs(conn.line_width - want["line_width"]) <= _TOL
            and QColor(conn.line_color).name() == want["line_color"].name()
            and abs(conn.corner_radius - want["corner_radius"]) <= _TOL
            and conn.routing_mode == want["routing_mode"]
            and tuple(conn.dash) == want["dash"]
            and conn.heads == want["heads"]
            and conn.cable == want["cable"])


def style_state(scene, conn) -> tuple[object | None, bool]:
    """``(style, modified)``: the style *conn* carries (None when it has
    none, or one this machine does not know), and whether the wire has
    been changed since (the panel shows "Dashed*")."""
    from diagrammer.modes.wire_styles import resolve
    style = resolve(conn.wire_style, getattr(scene, "profile", None))
    if style is None:
        return None, False
    return style, not matches_style(scene, conn, style)


def style_from_wire(scene, conn, base, name: str):
    """A :class:`WireStyle` capturing *conn*'s look, for Save Style….

    Fields stay unset where the wire is what a style would give it anyway
    (its leads' width, the default colour and radius), so the saved style
    still follows the leads on other wires. A width off the leads is kept
    as a multiple of them, so it carries across presentations."""
    import dataclasses

    from diagrammer.commands.connect_command import wire_width_for
    from diagrammer.panels.settings_dialog import app_settings
    from diagrammer.wirecheck.scene import expected_style

    lead_w, lead_c = expected_style(scene, conn)
    lead_w = lead_w or wire_width_for(conn.source_port, conn.target_port)
    width = width_scale = None
    if lead_w:
        if abs(conn.line_width - lead_w) > _TOL:
            width_scale = round(conn.line_width / lead_w, 4)
    elif abs(conn.line_width - app_settings.default_line_width) > _TOL:
        width = conn.line_width
    color = QColor(conn.line_color).name()
    default_c = (lead_c or QColor(app_settings.default_line_color).name()).lower()
    radius = conn.corner_radius
    routing = conn.routing_mode
    scene_routing = getattr(scene, "default_routing_mode", None)
    return dataclasses.replace(
        base, id=base.id, name=name, width=width, width_scale=width_scale,
        color=None if color.lower() == default_c else color.lower(),
        corner_radius=(None if abs(radius - app_settings.default_corner_radius)
                       <= _TOL else radius),
        routing=routing if (base.routing or routing != scene_routing) else None,
        heads=(conn.heads if (base.heads or conn.heads != "none") else None),
        dash=tuple(conn.dash),
        cable=conn.cable.kind if conn.cable is not None else
        ("none" if base.cable not in (None, "none") else None),
        cable_size=conn.cable.size if conn.cable is not None else None,
        cable_outline=conn.cable.outline if conn.cable is not None else None,
        cable_fill=conn.cable.fill if conn.cable is not None else None,
        cable_outline_color=(conn.cable.outline_color
                             if conn.cable is not None else None))


class ApplyWireStyleCommand(QUndoCommand):
    """Give wires a style preset (or several presets: one per wire)."""

    def __init__(self, scene, assignments, text: str = "Set Wire Style",
                 parent: QUndoCommand | None = None) -> None:
        """*assignments*: ``[(conn, key, WireStyle)]``."""
        super().__init__(text, parent)
        self._items = []
        for conn, key, style in assignments:
            self._items.append((conn, _snapshot(conn),
                                styled_values(scene, conn, key, style)))

    def is_noop(self) -> bool:
        return all(old == new for _c, old, new in self._items)

    def redo(self) -> None:
        for conn, _old, new in self._items:
            _restore(conn, new)

    def undo(self) -> None:
        for conn, old, _new in self._items:
            _restore(conn, old)


def apply_wire_style(scene, conns, key: str) -> bool:
    """Give *conns* the style *key* as one undo step. False if the key
    does not resolve or nothing would change."""
    from diagrammer.modes.wire_styles import resolve
    style = resolve(key, getattr(scene, "profile", None))
    if style is None or not conns:
        return False
    cmd = ApplyWireStyleCommand(scene, [(c, key, style) for c in conns])
    if cmd.is_noop():
        return False
    scene.undo_stack.push(cmd)
    return True


def restyle_wires(scene, key: str, before, after, extra=(),
                  text: str = "Save Wire Style") -> bool:
    """After the style *key* changed from *before* to *after* (the user's
    saved styles), re-style the wires of *scene* that still matched
    *before*, and the wires in *extra*, as one undo step."""
    if after is None:
        return False
    conns = [c for c in tagged_wires(scene, key)
             if before is not None and matches_style(scene, c, before)]
    conns += [c for c in extra if c not in conns]
    if not conns:
        return False
    cmd = ApplyWireStyleCommand(scene, [(c, key, after) for c in conns], text)
    if cmd.is_noop():
        return False
    scene.undo_stack.push(cmd)
    return True


def unmodified_styled_wires(scene) -> list:
    """``[(conn, key)]``: wires that look exactly as their style says.
    Taken before a presentation change, so :func:`reapply_styles` can move
    them to the new presentation's version of their style (a Slides coax is
    heavier than a Paper one); a wire edited by hand keeps its look."""
    from diagrammer.items.connection_item import ConnectionItem
    out = []
    for item in scene.items():
        if not isinstance(item, ConnectionItem) or not item.wire_style:
            continue
        try:
            style, modified = style_state(scene, item)
        except Exception:       # a broken user manifest must not stop this
            continue
        if style is not None and not modified:
            out.append((item, item.wire_style))
    return out


def reapply_styles(scene, pending, text: str = "Restyle Wires") -> bool:
    """Give each of *pending* (from :func:`unmodified_styled_wires`) its
    style as the scene's profile now resolves it, as one undo step."""
    from diagrammer.modes.wire_styles import resolve
    profile = getattr(scene, "profile", None)
    assignments = []
    for conn, key in pending:
        if conn.scene() is not scene:
            continue
        style = resolve(key, profile)
        if style is not None:
            assignments.append((conn, key, style))
    if not assignments:
        return False
    cmd = ApplyWireStyleCommand(scene, assignments, text)
    if cmd.is_noop():
        return False
    scene.undo_stack.push(cmd)
    return True


def tagged_wires(scene, key: str) -> list:
    from diagrammer.items.connection_item import ConnectionItem
    return [i for i in scene.items()
            if isinstance(i, ConnectionItem) and i.wire_style == key]
