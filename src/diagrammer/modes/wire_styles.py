"""Wire-style presets: which set a wire offers, and what a key resolves to.

Phase 2 of the modes design. A mode manifest names its wire styles
(``wire_styles:``; field reference in ``docs/modes.md``). A wire records the
style it was given as a **key**, ``"<mode>/<style>"`` (``circuits/dashed``),
next to its concrete width, colour, radius, routing and dash, so a file
draws the same on a machine without that mode, and a later edit of the
style can find the wires that carry it.

Resolving a key, most specific last:

1. the mode's own style (a mode with no ``wire_styles`` uses the Open
   mode's set under its own id: ``cryo_wiring/dashed``);
2. the presentation's override of it (a heavier Slides width, say), for the
   document's presentation, or the matching one for another mode's wire;
3. the user's saved styles (Properties ▸ Save Style…, kept in the app's
   settings and so shared by every document): a changed field, a style of
   their own, or a deleted one; Settings resets them to factory;
4. the document's own edit, saved in its profile (Routing ▸ Wire Styles…).

Which set a wire offers (:func:`context_mode`): the mode of the part it
starts on; a junction or a shared part (flair, flowchart) defers to the far
end, then to the document's mode. A wire keeps its key when it crosses into
another mode's part, and documents mix modes freely, so a Circuits document
may hold ``cryo_wiring/…`` wires and the reverse.

No Qt here, like the rest of :mod:`diagrammer.modes`.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any

from diagrammer.modes import (
    ManifestError,
    Mode,
    Presentation,
    WIRE_STYLE_FIELDS,
    WireStyle,
)
from diagrammer.modes.profile import (
    OPEN_MODE,
    DocumentProfile,
    _matching_presentation,
    _modes,
    find_mode,
    library_owner,
    resolve as resolve_profile,
)

#: Line patterns offered for a single wire (Properties ▸ Line), as visible
#: dash/gap lengths in wire widths. The same numbers the shipped manifests
#: use for their pattern styles.
DASH_PATTERNS: tuple[tuple[str, tuple[float, ...]], ...] = (
    ("Solid", ()),
    ("Dashed", (3.0, 2.0)),
    ("Long dash", (6.0, 3.0)),
    ("Dash-dot", (6.0, 2.0, 1.0, 2.0)),
    ("Dotted", (0.0, 2.5)),
)


# ---------------------------------------------------------------------------
# The user's saved styles (layer 3). The app's settings own them and hand
# them here (:func:`set_user_styles`); this module only reads them.
# ``{key: {field: value}}`` changes or adds a style, ``{key: None}`` deletes
# a shipped one. A user-added style stores all its fields, a changed shipped
# one only those that differ, so a later manifest fix still reaches the rest.
# ---------------------------------------------------------------------------

_USER_STYLES: dict[str, dict | None] = {}


def set_user_styles(data: Mapping[str, Any] | None) -> None:
    """Install the user's saved styles (from settings). Junk is dropped."""
    global _USER_STYLES
    out: dict[str, dict | None] = {}
    for key, fields in (data or {}).items():
        if split_key(key) is None:
            continue
        if fields is None:
            out[key] = None
        elif isinstance(fields, Mapping):
            out[key] = {k: v for k, v in fields.items()
                        if k in WIRE_STYLE_FIELDS}
    _USER_STYLES = out


def user_styles() -> dict[str, dict | None]:
    """A copy of the user's saved styles, to change and hand back."""
    return {k: (dict(v) if v is not None else None)
            for k, v in _USER_STYLES.items()}


def style_key(mode_id: str, style_id: str) -> str:
    return f"{mode_id}/{style_id}"


def split_key(key: str | None) -> tuple[str, str] | None:
    if not isinstance(key, str) or key.count("/") != 1:
        return None
    mode_id, style_id = key.split("/")
    return (mode_id, style_id) if mode_id and style_id else None


def pattern_name(dash: Iterable[float]) -> str | None:
    """The :data:`DASH_PATTERNS` name of *dash*, or None for a custom one."""
    dash = tuple(float(v) for v in dash)
    return next((n for n, d in DASH_PATTERNS if d == dash), None)


def base_styles(mode: Mode | None, modes: Iterable[Mode] | None = None
                ) -> tuple[WireStyle, ...]:
    """*mode*'s manifest styles, or the Open mode's when it declares none."""
    if mode is not None and mode.wire_styles:
        return mode.wire_styles
    open_mode = find_mode(OPEN_MODE, modes)
    return open_mode.wire_styles if open_mode is not None else ()


def presentation_for(mode: Mode, profile: DocumentProfile | None,
                     modes: Iterable[Mode] | None = None
                     ) -> Presentation | None:
    """The presentation of *mode* a document in *profile* draws in: its own,
    when *mode* is the document's; else the matching one (a Paper document
    takes another mode's Paper); else the mode's first."""
    doc_mode, doc_pres = resolve_profile(profile, modes)
    if doc_mode is not None and doc_mode.id == mode.id:
        return doc_pres
    if doc_pres is not None:
        return _matching_presentation(mode, doc_pres)[0]
    return mode.presentations[0] if mode.presentations else None


def factory_styles(mode_id: str, profile: DocumentProfile | None = None,
                   modes: Iterable[Mode] | None = None
                   ) -> list[tuple[str, WireStyle]]:
    """``[(key, style)]`` as shipped: the manifest and its presentation's
    overrides, without the user's or the document's changes."""
    all_modes = _modes(modes)
    mode = find_mode(mode_id, all_modes)
    pres = presentation_for(mode, profile, all_modes) if mode else None
    over = dict(pres.wire_styles) if pres is not None else {}
    out = []
    for st in base_styles(mode, all_modes):
        try:
            st = st.with_fields(dict(over.get(st.id, ())))
        except ManifestError:
            pass
        out.append((style_key(mode_id, st.id), st))
    return out


def saved_styles(mode_id: str, profile: DocumentProfile | None = None,
                 modes: Iterable[Mode] | None = None
                 ) -> list[tuple[str, WireStyle]]:
    """Factory styles with the user's saved changes, additions and
    deletions applied (layers 1-3), without the document's edits."""
    out = []
    for key, st in factory_styles(mode_id, profile, modes):
        if key in _USER_STYLES:
            fields = _USER_STYLES[key]
            if fields is None:
                continue                      # deleted by the user
            try:
                st = st.with_fields(fields)
            except ManifestError:
                pass
        out.append((key, st))
    have = {k for k, _s in factory_styles(mode_id, profile, modes)}
    prefix = f"{mode_id}/"
    for key, fields in _USER_STYLES.items():
        if not key.startswith(prefix) or key in have or fields is None:
            continue
        try:
            from diagrammer.modes import _wire_style
            out.append((key, _wire_style(split_key(key)[1], fields, key,
                                         default=False)))
        except ManifestError:
            continue
    return out


def styles_for(mode_id: str, profile: DocumentProfile | None = None,
               modes: Iterable[Mode] | None = None
               ) -> list[tuple[str, WireStyle]]:
    """``[(key, style)]`` of *mode_id*, resolved for *profile*: shipped,
    then the user's saved styles, then the document's edit. An unknown mode
    offers Open's."""
    doc = document_overrides(profile)
    out = []
    for key, st in saved_styles(mode_id, profile, modes):
        try:
            st = st.with_fields(doc.get(key, {}))
        except ManifestError:
            pass  # a bad document edit: keep what resolved so far
        out.append((key, st))
    return out


def is_factory(key: str, profile: DocumentProfile | None = None,
               modes: Iterable[Mode] | None = None) -> bool:
    """Whether *key* is a shipped style (else the user added it)."""
    parts = split_key(key)
    return parts is not None and any(
        k == key for k, _s in factory_styles(parts[0], profile, modes))


def save_user_style(key: str, style: WireStyle,
                    profile: DocumentProfile | None = None,
                    modes: Iterable[Mode] | None = None
                    ) -> dict[str, dict | None]:
    """The user's styles with *key* saved as *style*: only the fields that
    differ from the shipped style, or all of them for the user's own.
    Returns the new mapping; the caller stores it (settings) and installs
    it with :func:`set_user_styles`."""
    out = user_styles()
    parts = split_key(key)
    factory = dict(factory_styles(parts[0], profile, modes)) if parts else {}
    new = style.to_data()
    if key in factory:
        old = factory[key].to_data()
        diff = {k: v for k, v in new.items() if old.get(k) != v}
        for k in old:
            if k not in new:
                diff[k] = [] if k == "dash" else None
        if diff:
            out[key] = diff
        else:
            out.pop(key, None)
    else:
        out[key] = new
    return out


def delete_user_style(key: str, profile: DocumentProfile | None = None,
                      modes: Iterable[Mode] | None = None
                      ) -> dict[str, dict | None]:
    """The user's styles with *key* deleted: a shipped one is remembered as
    deleted (Settings brings it back), the user's own is dropped."""
    out = user_styles()
    if is_factory(key, profile, modes):
        out[key] = None
    else:
        out.pop(key, None)
    return out


def new_style_id(mode_id: str, name: str,
                 profile: DocumentProfile | None = None,
                 modes: Iterable[Mode] | None = None) -> str:
    """A style id for a new style called *name*, unused in *mode_id*
    (a deleted shipped style's id may be reused)."""
    import re
    base = re.sub(r"[^a-z0-9]+", "_", name.casefold()).strip("_") or "style"
    taken = {split_key(k)[1] for k, _s in saved_styles(mode_id, profile, modes)}
    sid, n = base, 2
    while sid in taken:
        sid, n = f"{base}_{n}", n + 1
    return sid


def resolve(key: str | None, profile: DocumentProfile | None = None,
            modes: Iterable[Mode] | None = None) -> WireStyle | None:
    """The style *key* names, resolved for *profile*; None if unknown."""
    parts = split_key(key)
    if parts is None:
        return None
    return dict(styles_for(parts[0], profile, modes)).get(key)


def default_key(mode_id: str, profile: DocumentProfile | None = None,
                modes: Iterable[Mode] | None = None) -> str | None:
    """The style a new wire in *mode_id* starts with: the one marked
    ``default``, else the first; None when the mode has none."""
    styles = styles_for(mode_id, profile, modes)
    for key, st in styles:
        if st.default:
            return key
    return styles[0][0] if styles else None


def document_mode(profile: DocumentProfile | None,
                  modes: Iterable[Mode] | None = None) -> str:
    """The document's mode id for wire styles: Open for Open, no profile,
    or a mode this machine lacks."""
    mode, _pres = resolve_profile(profile, modes)
    return mode.id if mode is not None else OPEN_MODE


def context_mode(libraries: Iterable[str | None],
                 profile: DocumentProfile | None = None,
                 modes: Iterable[Mode] | None = None) -> str:
    """Whose wire styles a wire offers. *libraries* are the top-level
    library names of its ends, the start first (None for a junction). The
    first that belongs to a non-shared mode decides; else the document's
    mode."""
    all_modes = _modes(modes)
    for lib in libraries:
        if not lib:
            continue
        owner = library_owner(lib, all_modes)
        if owner is not None and not owner[0].shared \
                and not owner[0].show_all_libraries:
            return owner[0].id
    return document_mode(profile, all_modes)


# ---------------------------------------------------------------------------
# The document's own edits (saved in its profile)
# ---------------------------------------------------------------------------

def _freeze(val: Any) -> Any:
    return tuple(_freeze(v) for v in val) if isinstance(val, (list, tuple)) else val


def document_overrides(profile: DocumentProfile | None
                       ) -> dict[str, dict[str, Any]]:
    """``{key: {field: value}}`` the document changed, as plain dicts."""
    if profile is None:
        return {}
    return {key: {k: (list(v) if isinstance(v, tuple) else v)
                  for k, v in fields}
            for key, fields in profile.wire_styles}


def freeze_overrides(data: Mapping[str, Mapping[str, Any]]
                     ) -> tuple[tuple[str, tuple[tuple[str, Any], ...]], ...]:
    """The immutable form :class:`DocumentProfile` keeps. Unknown fields
    and empty entries are dropped; keys are sorted so equal edits compare
    equal."""
    out = []
    for key in sorted(data):
        fields = data[key]
        if split_key(key) is None or not isinstance(fields, Mapping):
            continue
        items = tuple(sorted((str(k), _freeze(v)) for k, v in fields.items()
                             if k in WIRE_STYLE_FIELDS))
        if items:
            out.append((key, items))
    return tuple(out)


def with_style_edit(profile: DocumentProfile, key: str,
                    style: WireStyle | None,
                    modes: Iterable[Mode] | None = None) -> DocumentProfile:
    """*profile* with the document's version of *key* set to *style*
    (None: back to the mode's). Only fields that differ from the mode's
    style are stored, so a later manifest change still reaches the rest."""
    edits = document_overrides(profile)
    edits.pop(key, None)
    if style is not None:
        base = resolve(key, profile.with_changes(wire_styles=freeze_overrides(edits)),
                       modes)
        new, old = style.to_data(), base.to_data() if base else {}
        diff = {k: v for k, v in new.items() if old.get(k) != v}
        for k in old:
            if k not in new:  # cleared: write the null explicitly
                diff[k] = [] if k == "dash" else None
        if diff:
            edits[key] = diff
    return profile.with_changes(wire_styles=freeze_overrides(edits))


__all__ = [
    "DASH_PATTERNS", "base_styles", "context_mode", "default_key",
    "delete_user_style", "document_mode", "document_overrides",
    "factory_styles", "freeze_overrides", "is_factory", "new_style_id",
    "pattern_name", "presentation_for", "resolve", "save_user_style",
    "saved_styles", "set_user_styles", "split_key", "style_key",
    "styles_for", "user_styles", "with_style_edit",
]
