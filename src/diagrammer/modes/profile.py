"""A document's profile: which mode and presentation it is drawn in.

Phase 1 of the modes design (issue #48, "diagram contexts", generalized). A
``.dgm`` records a :class:`DocumentProfile`: the **mode** (Circuits, Cryo
wiring, ...) and the **presentation** (Paper, Slides). The profile decides

* which libraries the library panel offers, and in what order
  (:func:`panel_libraries`): the presentation's own first, then the shared
  ones (flair, flowchart), then anything no manifest declares (the user's
  own folders), then whatever the document borrows from other modes;
* which weight the wiring checks measure against (:func:`weight_library`),
  instead of the majority guess;
* what Convert Diagram to Library means: changing the presentation.

Documents may mix modes freely: a part from another mode is welcome on the
canvas, and the profile only says what the document is *mainly*. Other
modes' libraries are hidden from the panel by default. The document can
borrow them one by one (``libraries``) or all at once (``show_other``), and
either way only the presentation matching the document's is offered, so
borrowed parts come in at the right weight.

A file saved before profiles existed has none; :func:`infer_profile` reads
one off the parts it holds, so it opens showing what it uses.

Like the rest of :mod:`diagrammer.modes`, no Qt here.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field, replace
from typing import Any

from diagrammer.modes import Mode, Presentation

#: The mode that hides nothing: every library is offered, as before modes.
OPEN_MODE = "open"

#: Modes that were folded into another, as ``{old id: (mode, presentation)}``.
#: Cryo wiring was a mode of its own until it became Circuits' Lab (6 pt)
#: presentation; a file or setting that still names it opens as Lab.
RENAMED_MODES: dict[str, tuple[str, str]] = {
    "cryo_wiring": ("circuits", "lab"),
}


def canonical_mode(mode: str, presentation: str = "") -> tuple[str, str]:
    """*mode* and *presentation* with a :data:`RENAMED_MODES` id replaced
    by what it became; anything else unchanged."""
    if mode in RENAMED_MODES:
        return RENAMED_MODES[mode]
    return mode, presentation


@dataclass(frozen=True)
class DocumentProfile:
    """What a document records about its mode. Immutable; compare with ==."""

    mode: str = OPEN_MODE
    #: presentation id within *mode*; "" means the mode's first.
    presentation: str = ""
    #: other modes' libraries this document shows in the panel, by name.
    libraries: tuple[str, ...] = field(default_factory=tuple)
    #: show every other mode's library (the matching presentation's).
    show_other: bool = False

    # -- (de)serialization -------------------------------------------------

    def to_data(self) -> dict:
        data: dict[str, Any] = {"mode": self.mode}
        if self.presentation:
            data["presentation"] = self.presentation
        if self.libraries:
            data["libraries"] = list(self.libraries)
        if self.show_other:
            data["show_other"] = True
        return data

    @classmethod
    def from_data(cls, data: Any) -> DocumentProfile | None:
        """The profile saved in a .dgm, or None if *data* is not one.

        An unknown mode id is kept as written: the file may come from a
        machine with a user mode this one lacks, and saving it again must
        not lose that. It behaves as Open here (:func:`resolve`). A mode
        that was folded into another (:data:`RENAMED_MODES`) is read as
        what it became.
        """
        if not isinstance(data, Mapping):
            return None
        mode = data.get("mode")
        if not isinstance(mode, str) or not mode:
            return None
        pres = data.get("presentation", "")
        mode, pres = canonical_mode(mode, pres if isinstance(pres, str) else "")
        libs = data.get("libraries", ())
        if not isinstance(libs, (list, tuple)):
            libs = ()
        return cls(
            mode=mode,
            presentation=pres if isinstance(pres, str) else "",
            libraries=tuple(str(x) for x in libs if isinstance(x, str)),
            show_other=bool(data.get("show_other", False)),
        )

    def with_changes(self, **changes) -> DocumentProfile:
        return replace(self, **changes)


# ---------------------------------------------------------------------------
# Resolving against the installed modes
# ---------------------------------------------------------------------------

def _modes(modes: Iterable[Mode] | None) -> tuple[Mode, ...]:
    if modes is None:
        from diagrammer.modes import available_modes
        return available_modes()
    return tuple(modes)


def find_mode(mode_id: str, modes: Iterable[Mode] | None = None
              ) -> Mode | None:
    return next((m for m in _modes(modes) if m.id == mode_id), None)


def resolve(profile: DocumentProfile | None,
            modes: Iterable[Mode] | None = None
            ) -> tuple[Mode | None, Presentation | None]:
    """The installed mode and presentation *profile* names.

    ``(None, None)`` for Open, for no profile, and for a mode this machine
    does not have: all three offer every library. A presentation id the
    mode lacks falls back to the mode's first.
    """
    if profile is None:
        return None, None
    mode = find_mode(profile.mode, modes)
    if mode is None or mode.show_all_libraries or not mode.presentations:
        return None, None
    pres = next((p for p in mode.presentations
                 if p.id == profile.presentation), mode.presentations[0])
    return mode, pres


def is_open(profile: DocumentProfile | None,
            modes: Iterable[Mode] | None = None) -> bool:
    return resolve(profile, modes)[0] is None


def label(profile: DocumentProfile | None,
          modes: Iterable[Mode] | None = None) -> str:
    """"Circuits · Paper", or the mode alone when it has one presentation;
    "Open" for Open and unknown modes (an unknown id is named, so the user
    can tell why everything is showing)."""
    if profile is None:
        return "Open"
    mode, pres = resolve(profile, modes)
    if mode is None:
        known = find_mode(profile.mode, modes)
        if known is None and profile.mode != OPEN_MODE:
            return f"Open (unknown mode “{profile.mode}”)"
        return known.name if known is not None else "Open"
    if len(mode.presentations) == 1:
        return mode.name
    return f"{mode.name} · {pres.name}"


def selectable_modes(modes: Iterable[Mode] | None = None) -> tuple[Mode, ...]:
    """Modes a document can be drawn in: every mode that is not shared
    (flair and flowchart go with any of them), Open last by its order."""
    return tuple(m for m in _modes(modes) if not m.shared)


def default_presentation(mode: Mode) -> str:
    return mode.presentations[0].id if mode.presentations else ""


# ---------------------------------------------------------------------------
# Which libraries the panel offers
# ---------------------------------------------------------------------------

def _fold(names: Iterable[str]) -> set[str]:
    return {n.casefold() for n in names}


def shared_libraries(modes: Iterable[Mode] | None = None) -> list[str]:
    return [lib.name for m in _modes(modes) if m.shared
            for lib in m.libraries]


def own_libraries(profile: DocumentProfile | None,
                  modes: Iterable[Mode] | None = None) -> list[str]:
    _mode, pres = resolve(profile, modes)
    return [lib.name for lib in pres.libraries] if pres is not None else []


def _matching_presentation(mode: Mode, pres: Presentation
                           ) -> tuple[Presentation, ...]:
    """The presentations of another *mode* a *pres* document borrows from.

    The one with the same id (a Paper document sees Paper); a mode with a
    single presentation offers it; with no match, every presentation is
    offered rather than none, since no weight is "right" there.
    """
    same = tuple(p for p in mode.presentations if p.id == pres.id)
    if same:
        return same
    return mode.presentations


def other_libraries(profile: DocumentProfile | None,
                    modes: Iterable[Mode] | None = None) -> list[str]:
    """Libraries of other modes this document could borrow, in mode order:
    the matching presentation's only (see :func:`_matching_presentation`).
    Empty for Open, which hides nothing.

    The document's own mode offers its presentations that are not twins of
    the document's: a Circuits · Paper document may borrow Lab's 6 pt parts
    (``twin: false``), and a Lab document Paper's and Slides', but Paper
    never borrows its own twin, Slides."""
    all_modes = _modes(modes)
    own_mode, pres = resolve(profile, all_modes)
    if own_mode is None:
        return []
    out: list[str] = []
    for mode in all_modes:
        if mode.shared or mode.show_all_libraries:
            continue
        if mode.id == own_mode.id:
            for p in mode.presentations:
                if p.id != pres.id and not (p.twin and pres.twin):
                    out.extend(lib.name for lib in p.libraries)
            continue
        for p in _matching_presentation(mode, pres):
            out.extend(lib.name for lib in p.libraries)
    return out


def declared_libraries(modes: Iterable[Mode] | None = None) -> set[str]:
    """Every library any mode declares, case-folded."""
    return _fold(lib.name for m in _modes(modes) for lib in m.libraries)


def panel_libraries(profile: DocumentProfile | None,
                    tops: Iterable[str],
                    modes: Iterable[Mode] | None = None) -> list[str] | None:
    """The top-level library folders the panel shows, in display order.

    *tops* are the top-level names present (spelled as on disk). None means
    "show everything in the user's own order", which is what Open does.
    Otherwise: the presentation's own libraries, the shared ones, every
    folder no manifest declares (the user's own), then the borrowed ones
    (``libraries``, or all of :func:`other_libraries` with ``show_other``).
    A borrowed name not on disk is skipped. Matching is case-insensitive:
    git tracks ``flair/``, the manifest says ``FLAIR``.
    """
    all_modes = _modes(modes)
    if is_open(profile, all_modes):
        return None
    tops = list(dict.fromkeys(tops))
    by_fold = {t.casefold(): t for t in tops}
    declared = declared_libraries(all_modes)
    out: list[str] = []

    def take(names: Iterable[str]) -> None:
        for n in names:
            t = by_fold.get(n.casefold())
            if t is not None and t not in out:
                out.append(t)

    take(own_libraries(profile, all_modes))
    take(shared_libraries(all_modes))
    take(t for t in tops if t.casefold() not in declared)
    if profile.show_other:
        take(other_libraries(profile, all_modes))
    take(profile.libraries)
    return out


# ---------------------------------------------------------------------------
# Inference and weights
# ---------------------------------------------------------------------------

def infer_profile(library_counts: Mapping[str, int],
                  modes: Iterable[Mode] | None = None) -> DocumentProfile:
    """A profile for a document saved without one, from its parts.

    *library_counts* maps a top-level library name to how many parts on the
    canvas come from it. The library holding the most parts of any
    non-shared mode decides the mode and presentation (a tie goes to the
    earlier mode, then the earlier presentation, as the manifests order
    them); every other non-shared library in use is borrowed, so the file
    reopens showing everything it uses. A document with no such parts is
    Open, which is how it behaved before profiles.
    """
    all_modes = _modes(modes)
    counts = {k.casefold(): v for k, v in library_counts.items() if v > 0}
    best: tuple[int, int, Mode, Presentation] | None = None
    rank = 0
    for mode in all_modes:
        if mode.shared or mode.show_all_libraries:
            continue
        for pres in mode.presentations:
            n = sum(counts.get(lib.name.casefold(), 0)
                    for lib in pres.libraries)
            if n and (best is None or n > best[0]):
                best = (n, rank, mode, pres)
            rank += 1
    if best is None:
        return DocumentProfile(mode=OPEN_MODE)
    _n, _r, mode, pres = best
    own = _fold(lib.name for lib in pres.libraries)
    borrowed = tuple(
        lib.name for m in all_modes if not m.shared
        for p in m.presentations for lib in p.libraries
        if lib.name.casefold() in counts and lib.name.casefold() not in own)
    return DocumentProfile(mode=mode.id, presentation=pres.id,
                           libraries=borrowed)


def weight_library(profile: DocumentProfile | None,
                   weight_libraries: Iterable[str],
                   modes: Iterable[Mode] | None = None) -> str | None:
    """The library of *weight_libraries* (the twin libraries, which the
    wiring checks measure against) this document is drawn in, or None when
    the profile does not say (Open, or a presentation with no twins such as
    Circuits' Lab: the checks then fall back to the majority guess).

    The profile's own presentation, if it is one; else, for a document of a
    mode without twins, nothing.
    """
    names = {n.casefold(): n for n in weight_libraries}
    for lib in own_libraries(profile, modes):
        hit = names.get(lib.casefold())
        if hit is not None:
            return hit
    return None


def library_owner(name: str, modes: Iterable[Mode] | None = None
                  ) -> tuple[Mode, Presentation] | None:
    """The mode and presentation declaring library *name*, or None."""
    folded = name.casefold()
    for mode in _modes(modes):
        for pres in mode.presentations:
            if any(lib.name.casefold() == folded for lib in pres.libraries):
                return mode, pres
    return None


__all__ = [
    "OPEN_MODE", "RENAMED_MODES", "DocumentProfile", "canonical_mode",
    "declared_libraries",
    "default_presentation", "find_mode", "infer_profile", "is_open", "label",
    "library_owner", "other_libraries", "own_libraries", "panel_libraries",
    "resolve", "selectable_modes", "shared_libraries", "weight_library",
]
