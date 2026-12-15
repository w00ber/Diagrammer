"""Port kinds (modes phase 3): what attaches at a port, and what it mates.

A component SVG may say what attaches at a port with ``data-kind`` on the
port circle (``<circle id="port:inlet" data-kind="kf25" .../>``), parsed
into :attr:`diagrammer.models.component_def.PortDef.kind`. The part's
**own** mode (the manifest declaring its library) says what that id means,
under ``port_kinds`` (field reference in ``docs/modes.md``):

* ``wire_style``: the style a wire drawn from such a port starts with,
  instead of the mode's default (:func:`style_key_for`);
* ``mates``: the other kinds it joins without an adapter. A kind always
  mates with itself, and either side listing the other is enough
  (:func:`compatible`).

Documents mix modes freely, so each end of a wire is read against its own
part's mode, never the document's. Two kinds that do not mate on one net
are a **warning** in the wiring checks (``port-kinds-differ``), never a
refusal: the wire is drawn, and the user may keep it.

A kind on a part whose library no manifest declares (a user's own folder),
or one its mode does not declare, still has an id: it mates with the same
id and nothing else, and starts no particular style. svglint warns about
an undeclared kind (``port-kind-unknown``) in a declared library.

No Qt here, like the rest of :mod:`diagrammer.modes`.
"""

from __future__ import annotations

from collections.abc import Iterable

from diagrammer.modes import Mode, PortKind
from diagrammer.modes.profile import DocumentProfile, _modes, library_owner


def owner_mode(library: str | None,
               modes: Iterable[Mode] | None = None) -> Mode | None:
    """The mode declaring *library* (a top-level folder), or None."""
    if not library:
        return None
    owner = library_owner(library, modes)
    return owner[0] if owner is not None else None


def lookup(library: str | None, kind: str | None,
           modes: Iterable[Mode] | None = None
           ) -> tuple[Mode | None, PortKind | None]:
    """``(mode, kind)``: the mode of *library* and its declaration of
    *kind*. Either may be None (no mode; a kind that mode does not
    declare)."""
    mode = owner_mode(library, modes)
    return mode, (mode.port_kind(kind) if mode is not None else None)


def kind_name(library: str | None, kind: str,
              modes: Iterable[Mode] | None = None) -> str:
    """How to show *kind* to a person: its declared name, else the id."""
    _mode, pk = lookup(library, kind, modes)
    return pk.name if pk is not None else kind


def compatible(a: tuple[str | None, str], b: tuple[str | None, str],
               modes: Iterable[Mode] | None = None) -> bool:
    """Whether two port kinds join without an adapter. Each side is
    ``(library, kind id)`` and is read in its own library's mode."""
    if a[1] == b[1]:
        return True
    all_modes = _modes(modes)
    _ma, ka = lookup(a[0], a[1], all_modes)
    _mb, kb = lookup(b[0], b[1], all_modes)
    return ((ka is not None and b[1] in ka.mates)
            or (kb is not None and a[1] in kb.mates))


def conflicts(ends: Iterable[tuple[str | None, str]],
              modes: Iterable[Mode] | None = None
              ) -> list[tuple[int, int]]:
    """Index pairs of *ends* (``(library, kind)``) that do not mate."""
    ends = list(ends)
    all_modes = _modes(modes)
    return [(i, j) for i in range(len(ends)) for j in range(i + 1, len(ends))
            if not compatible(ends[i], ends[j], all_modes)]


def style_key_for(library: str | None, kind: str | None,
                  profile: DocumentProfile | None = None,
                  modes: Iterable[Mode] | None = None) -> str | None:
    """The wire-style key a wire drawn from a *kind* port of a part in
    *library* starts with: ``"<mode>/<style>"`` from the kind's
    ``wire_style``, when it resolves (the user may have deleted it). None
    when the kind names no style; the caller then uses the default."""
    from diagrammer.modes.wire_styles import resolve, style_key
    all_modes = _modes(modes)
    mode, pk = lookup(library, kind, all_modes)
    if mode is None or pk is None or not pk.wire_style:
        return None
    key = style_key(mode.id, pk.wire_style)
    return key if resolve(key, profile, all_modes) is not None else None


def declared_kinds(library: str, modes: Iterable[Mode] | None = None
                   ) -> frozenset[str] | None:
    """The kind ids *library*'s mode declares; None when no manifest
    declares the library (nothing to check a kind against)."""
    mode = owner_mode(library, modes)
    return None if mode is None else frozenset(k.id for k in mode.port_kinds)


def kind_lead_widths(library: str, modes: Iterable[Mode] | None = None
                     ) -> dict[str, float] | None:
    """``{kind: width}``: the width a lead at a port of each kind must be
    drawn at in *library*, which is the width its kind's wire style draws in
    the library's presentation (a wire from that port takes the style, so a
    narrower lead would step at the join). A kind whose style names no
    width (or no style) is left out. None when no manifest declares the
    library or its mode declares no kinds.

    This is what lets one library carry two lead weights, as HVAC does
    (ducts heavier than pipes): svglint checks each lead against its port's
    kind instead of against the library's single ``lead_width``."""
    from diagrammer.modes import ManifestError
    owner = library_owner(library, modes)
    if owner is None or not owner[0].port_kinds:
        return None
    mode, pres = owner
    lead = next((lib.lead_width for lib in pres.libraries
                 if lib.name.casefold() == library.casefold()), None)
    over = dict(pres.wire_styles)
    widths: dict[str, float] = {}
    for st in mode.wire_styles:
        try:
            st = st.with_fields(dict(over.get(st.id, ())))
        except ManifestError:
            continue
        if st.width is not None:
            widths[st.id] = float(st.width)
        elif st.width_scale is not None and lead is not None:
            widths[st.id] = float(st.width_scale) * lead
    return {k.id: widths[k.wire_style] for k in mode.port_kinds
            if k.wire_style in widths}


__all__ = [
    "compatible", "conflicts", "declared_kinds", "kind_lead_widths",
    "kind_name", "lookup", "owner_mode", "style_key_for",
]
