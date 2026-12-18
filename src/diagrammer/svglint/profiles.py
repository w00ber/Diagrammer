"""Per-library convention profiles, and how one is resolved for a file.

The spec's House Conventions are explicitly *not* app-enforced, and they vary
per library: the same symbol ships into PAPER_2pt at a 2 px lead and into
CRYO_WIRING_6pt at 6 px. So a check cannot compare against a constant. It
compares against the profile of whichever library the file sits in.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Mapping
from pathlib import Path

from diagrammer.svglint.model import LibraryProfile

logger = logging.getLogger(__name__)

#: The sidecar a library folder may carry to declare its own conventions.
SIDECAR_NAME = "library.json"

#: Profiles for the shipped libraries, read from the mode manifests
#: (``src/diagrammer/modes/*.yaml``), which own them: each presentation lists
#: its libraries with their conventions. The lead weights are the ones
#: ``ConnectCommand._get_lead_stroke_width`` hands to an attached wire, so they
#: have to be exact — a mismatch makes the wire step in thickness at the join.
#:
#: FLAIR and FLOWCHART_* declare ``lead_width: null``, which *disables* the
#: lead-width check: FLAIR is illustrative artwork with no fixed weight, and
#: flowchart shapes have no leads at all.
#:
#: The ``corner_radius`` values are measured from the shipped artwork, not
#: chosen: PAPER_2pt and SLIDES_3pt use ``rx="4"`` on 25 of 28 rounded bodies
#: each, CRYO_WIRING_6pt uses ``rx="1.9"`` on 23 of 27. FLAIR's three rounded
#: shapes use 4, 6 and 10 and the flowchart shapes round only their stadium
#: and process box, so neither has a convention and both declare ``null``.
#:
#: Only the *shipped* manifests feed this, not ``~/.diagrammer/modes/``: a
#: user adjusts a profile through Settings or a ``library.json`` sidecar.
def _builtin_profiles() -> dict[str, LibraryProfile]:
    from diagrammer.modes import builtin_modes, library_profiles
    from diagrammer.modes.port_kinds import declared_kinds, kind_lead_widths
    modes = builtin_modes()
    return {
        name: LibraryProfile(
            name=spec.name, display_name=spec.display_name, grid=spec.grid,
            lead_width=spec.lead_width, corner_radius=spec.corner_radius,
            linecap=spec.linecap, linejoin=spec.linejoin, source="builtin",
            port_kinds=declared_kinds(name, modes),
            kind_widths=tuple(sorted(
                (kind_lead_widths(name, modes) or {}).items())),
        )
        for name, spec in library_profiles().items()
    }


BUILTIN_PROFILES: dict[str, LibraryProfile] = _builtin_profiles()

#: What an unrecognised library gets: the app-wide defaults, and no lead-width
#: expectation, because guessing one would invent errors in a user's own folder.
GENERIC_PROFILE = LibraryProfile(name="GENERIC", display_name="Unknown library",
                                 lead_width=None, source="default")

_FLOAT_FIELDS = ("grid", "lead_width", "corner_radius")
_STR_FIELDS = ("display_name", "linecap", "linejoin")


def _coerce(name: str, raw: Mapping, base: LibraryProfile,
            source: str, origin: str) -> LibraryProfile:
    """Build a profile from ``raw``, keeping ``base`` for anything absent.

    Only declared fields are read, and a malformed one is logged and skipped
    rather than raising: a typo in a hand-edited ``library.json`` should cost
    the user that one setting, not the ability to validate the folder at all.
    """
    kw: dict[str, object] = {}
    for key in _FLOAT_FIELDS:
        if key not in raw:
            continue
        val = raw[key]
        if val is None and key in ("lead_width", "corner_radius"):
            kw[key] = None  # an explicit "this library has no convention"
            continue
        try:
            kw[key] = float(val)
        except (TypeError, ValueError):
            logger.warning("%s: ignoring %s=%r (not a number)", origin, key, val)
    for key in _STR_FIELDS:
        if key in raw and isinstance(raw[key], str):
            kw[key] = raw[key]
    ignored = raw.get("ignored_checks")
    if isinstance(ignored, (list, tuple)):
        kw["ignored_checks"] = frozenset(str(c) for c in ignored)

    if kw.get("grid", base.grid) is not None and float(kw.get("grid", base.grid)) <= 0:
        logger.warning("%s: ignoring grid=%r (must be positive)", origin, kw.get("grid"))
        kw.pop("grid", None)

    merged = {
        "name": name,
        "display_name": base.display_name,
        "grid": base.grid,
        "lead_width": base.lead_width,
        "corner_radius": base.corner_radius,
        "linecap": base.linecap,
        "linejoin": base.linejoin,
        "ignored_checks": base.ignored_checks,
        "port_kinds": base.port_kinds,
        "kind_widths": base.kind_widths,
        "source": source,
    }
    merged.update(kw)
    return LibraryProfile(**merged)  # type: ignore[arg-type]


def _find_sidecar(path: Path) -> tuple[Path, Mapping] | None:
    """Nearest ancestor ``library.json``, walking up from the file."""
    for parent in path.resolve().parents:
        candidate = parent / SIDECAR_NAME
        if not candidate.is_file():
            continue
        try:
            data = json.loads(candidate.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            logger.warning("%s is not readable JSON (%s) — ignoring it",
                           candidate, exc)
            continue
        if not isinstance(data, dict):
            logger.warning("%s does not hold a JSON object — ignoring it",
                           candidate)
            continue
        return candidate, data
    return None


def builtin_profile_name(path: Path) -> str | None:
    """Name of the shipped library ``path`` sits in, by path component.

    The same heuristic the skill validator already uses. It works on a user's
    overlay too, because the overlay mirrors the built-in tree by relative
    path — so ``~/.diagrammer/components/PAPER_2pt/foo.svg`` is correctly read
    as a PAPER_2pt part.

    Case-insensitive: git tracks ``flair/`` while the profile is ``FLAIR``,
    and a case-insensitive disk can hold either spelling. An exact match
    used to send every flair part on a fresh clone to the generic profile.
    """
    by_fold = {name.casefold(): name for name in BUILTIN_PROFILES}
    for part in path.parts:
        name = by_fold.get(part.casefold())
        if name is not None:
            return name
    return None


def manifest_profiles() -> dict[str, LibraryProfile]:
    """Profiles for the libraries only a *user's* mode manifest declares.

    A user who adds a mode or a presentation in ``~/.diagrammer/modes/``
    has said what their library's lead width, grid and port kinds are, so
    their parts are checked against that rather than the generic profile.
    A shipped library is never in here: :data:`BUILTIN_PROFILES` covers it,
    and :func:`diagrammer.modes.checked_modes` keeps a user's manifest from
    changing it.
    """
    from diagrammer import modes as _modes
    from diagrammer.modes.port_kinds import declared_kinds, kind_lead_widths
    modes = _modes.checked_modes()
    stamp = _modes._AVAILABLE
    if _MANIFEST_CACHE and _MANIFEST_CACHE[0] is stamp:
        return _MANIFEST_CACHE[1]
    out = {
        name: LibraryProfile(
            name=spec.name, display_name=spec.display_name, grid=spec.grid,
            lead_width=spec.lead_width, corner_radius=spec.corner_radius,
            linecap=spec.linecap, linejoin=spec.linejoin, source="manifest",
            port_kinds=declared_kinds(name, modes),
            kind_widths=tuple(sorted(
                (kind_lead_widths(name, modes) or {}).items())),
        )
        for name, spec in _modes.library_profiles(modes).items()
        if name not in BUILTIN_PROFILES
    }
    _MANIFEST_CACHE[:] = [stamp, out]
    return out


#: [the available-modes tuple it was built from, the profiles].
_MANIFEST_CACHE: list = []


def manifest_profile_name(path: Path,
                          profiles: Mapping[str, LibraryProfile]) -> str | None:
    """Like :func:`builtin_profile_name`, for :func:`manifest_profiles`."""
    by_fold = {name.casefold(): name for name in profiles}
    for part in path.parts:
        name = by_fold.get(part.casefold())
        if name is not None:
            return name
    return None


def profile_for(path: Path, *,
                overrides: Mapping[str, Mapping] | None = None
                ) -> LibraryProfile:
    """Resolve the conventions that apply to ``path``. Most specific wins.

    1. the nearest ancestor ``library.json``
    2. a Settings override, keyed by profile name
    3. the built-in profile for a shipped library
    4. a user's mode manifest declaring the library (:func:`manifest_profiles`)
    5. ``GENERIC_PROFILE``

    The sidecar beats Settings on purpose: it travels with the folder, so a
    library shared between machines carries its own rules, while a per-machine
    Settings entry cannot know about a library it has never seen.
    """
    name = builtin_profile_name(path)
    base = BUILTIN_PROFILES.get(name) if name else None
    if base is None:
        user = manifest_profiles()
        name = manifest_profile_name(path, user)
        base = user.get(name) if name else None
    if base is None:
        base = GENERIC_PROFILE
        name = name or GENERIC_PROFILE.name

    if overrides and name in overrides:
        base = _coerce(name, overrides[name], base, "settings",
                       f"settings override for {name}")

    found = _find_sidecar(path)
    if found is not None:
        sidecar, data = found
        # A sidecar names its own library when the folder is not a shipped one.
        sidecar_name = data.get("name") if isinstance(data.get("name"), str) else None
        return _coerce(sidecar_name or name or sidecar.parent.name,
                       data, base, "library.json", str(sidecar))

    return base
