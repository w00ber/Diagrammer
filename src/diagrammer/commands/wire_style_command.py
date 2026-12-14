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

#: What a style sets on a wire, and so what one undo step snapshots.
STYLE_ATTRS = ("line_width", "line_color", "corner_radius", "routing_mode",
               "dash", "wire_style", "style_deliberate")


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

    lead_w, lead_c = expected_style(scene, conn)
    base_w = lead_w or wire_width_for(conn.source_port, conn.target_port) \
        or app_settings.default_line_width
    if style.width is not None:
        width = style.width
    else:
        width = base_w * (style.width_scale or 1.0)
    color = QColor(style.color or lead_c
                   or QColor(app_settings.default_line_color).name())
    deliberate = ((lead_w is not None and abs(width - lead_w) > WIDTH_TOL)
                  or (lead_c is not None
                      and not colors_match(color.name(), lead_c)))
    return {
        "line_width": float(width),
        "line_color": color,
        "corner_radius": (style.corner_radius
                          if style.corner_radius is not None
                          else app_settings.default_corner_radius),
        "routing_mode": style.routing or conn.routing_mode,
        "dash": tuple(style.dash),
        "wire_style": key,
        "style_deliberate": deliberate,
    }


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


def tagged_wires(scene, key: str) -> list:
    from diagrammer.items.connection_item import ConnectionItem
    return [i for i in scene.items()
            if isinstance(i, ConnectionItem) and i.wire_style == key]


def edit_document_styles(scene, profile, text: str = "Edit Wire Styles"
                         ) -> bool:
    """Make *profile* (the document's, with its wire-style edits changed)
    current, and re-style every wire whose style it changed, as one undo
    step. False if nothing changed."""
    from diagrammer.commands.profile_command import SetProfileCommand
    from diagrammer.modes.wire_styles import resolve
    old = getattr(scene, "profile", None)
    if profile == old:
        return False
    keys = {k for k, _f in (old.wire_styles if old else ())} \
        | {k for k, _f in profile.wire_styles}
    assignments = []
    for key in sorted(keys):
        if resolve(key, old) == resolve(key, profile):
            continue
        style = resolve(key, profile)
        if style is None:
            continue
        assignments += [(c, key, style) for c in tagged_wires(scene, key)]
    stack = scene.undo_stack
    stack.beginMacro(text)
    try:
        stack.push(SetProfileCommand(scene, profile, text))
        if assignments:
            # Resolve against the new profile: it is current by now.
            stack.push(ApplyWireStyleCommand(scene, assignments, text))
    finally:
        stack.endMacro()
    return True
