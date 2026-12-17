"""Cross-library twin check: PAPER_2pt and SLIDES_3pt, side by side.

Every other check here reads one file. A twin pair can drift apart while each
file stays valid on its own — the bias tees did, ``top``/``bottom``/``dc`` in
one library and ``RF``/``COM``/``DC`` in the other — so this reads both
libraries together. Convert to Library (issue #47) swaps a placed part for its
twin and moves each wire to the port *of the same name*, so:

* ``twin-port-names`` (error): the twins' port names differ. The swap is
  refused for that part; a wire on a missing name would have nowhere to go.
* ``twin-port-positions`` (error): a port of the same name sits elsewhere.
  The swap would go through and drag every wire on that port.
* ``twin-port-kinds`` (error): a port of the same name declares another
  port kind (``data-kind``, modes phase 3).
* ``twin-label-slots`` (error): the twins declare different label slots.
  The swap carries a label to the slot of the same name, so a slot missing
  on one side drops that label (tools/gen_labels.py keeps them in step).
* ``no-twin`` (info): nothing in the other library. Some parts are
  deliberately one-library (the coax cut variants), so this never fails.

Twins are matched the way the app matches them (:func:`find_twin`, which
``wirecheck.scene.twin_key`` also uses): the same path under the library root,
else a file name that is unique in the other library, because the libraries'
folders have drifted (``circuits/µwave/splitters`` vs ``circuits/splitters``).
Keys compare case-insensitively, like ``ComponentLibrary.get``.

No PySide6, like the rest of :mod:`diagrammer.svglint`.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from diagrammer.modes import LiveTwinLibraries, twin_partners
from diagrammer.svglint.model import Finding, Marker

#: The libraries that come in twins, and their lead weight: the presentations
#: of every mode that has more than one (``diagrammer.modes.twin_libraries``).
#: Today: Circuits (PAPER_2pt, SLIDES_3pt), Vacuum (JOETEK_2pt,
#: JOETEK_3pt), Plumbing (PLUMBING_2pt, PLUMBING_3pt), HVAC (HVAC_2pt,
#: HVAC_3pt) and House electrical
#: (ELECTRICAL_2pt, ELECTRICAL_3pt). Parts are paired only inside one mode's set
#: (``diagrammer.modes.twin_partners``).
#: CRYO_WIRING_6pt is Circuits' Lab presentation, marked ``twin: false``: its
#: parts are its own, so it has no twins and is not checked. Read live: a
#: user's twin set (``~/.diagrammer/modes/``) counts too, while every
#: shipped library keeps its shipped weight (``modes.checked_modes``).
TWIN_LIBRARIES: Mapping[str, float] = LiveTwinLibraries()

#: Port positions closer than this are the same position (viewBox units).
POSITION_TOL = 0.05


def find_twin(rel: str, others: Iterable[str]) -> str | None:
    """The key in *others* that is *rel*'s twin, or None.

    *rel* and *others* are keys relative to their library roots, without
    ``.svg`` (``circuits/LCR/CAP1``). The same path first; else the one key
    with the same file name, when exactly one has it. Case-insensitive.
    """
    others = list(others)
    folded = rel.casefold()
    for o in others:
        if o.casefold() == folded:
            return o
    stem = folded.rsplit("/", 1)[-1]
    same = [o for o in others if o.casefold().rsplit("/", 1)[-1] == stem]
    return same[0] if len(same) == 1 else None


@dataclass(frozen=True)
class TwinFinding:
    """A :class:`Finding` about one part, with the files it compares."""

    path: Path
    finding: Finding
    twin: Path | None = None


def _ports(path: Path) -> dict[str, tuple[float, float]] | None:
    from diagrammer.models.component_def import ComponentDef
    try:
        cdef = ComponentDef.from_svg_text(path.read_text(encoding="utf-8"),
                                          path=path, infer_stretch=False)
    except Exception:
        return None             # the per-file checks report a broken file
    return {p.name: (p.x, p.y) for p in cdef.ports}


def _label_slots(path: Path) -> set[str] | None:
    from diagrammer.models.component_def import ComponentDef
    try:
        cdef = ComponentDef.from_svg_text(path.read_text(encoding="utf-8"),
                                          path=path, infer_stretch=False)
    except Exception:
        return None
    return {lb.name for lb in cdef.labels}


def _port_kinds(path: Path) -> dict[str, str | None] | None:
    from diagrammer.models.component_def import ComponentDef
    try:
        cdef = ComponentDef.from_svg_text(path.read_text(encoding="utf-8"),
                                          path=path, infer_stretch=False)
    except Exception:
        return None
    return {p.name: p.kind for p in cdef.ports}


def _compare_kinds(a: Path, b: Path, other_lib: str) -> list[Finding]:
    """Twins must declare the same port kind on each port (modes phase 3):
    Convert to Library keeps the wires, so a kind that changed in the swap
    would change what the wire is attached to."""
    ka, kb = _port_kinds(a), _port_kinds(b)
    if ka is None or kb is None:
        return []
    differ = [n for n in sorted(set(ka) & set(kb)) if ka[n] != kb[n]]
    if not differ:
        return []
    return [Finding(
        check_id="twin-port-kinds",
        severity="error",
        message=(f"port kinds differ from its {other_lib} twin: "
                 + "; ".join(f"{n} {ka[n] or '-'} vs {kb[n] or '-'}"
                             for n in differ)),
        detail=("A twin is the same part at another weight, so each port "
                "attaches the same thing. Convert to Library keeps the "
                "wires, which were styled and checked for the old kind."),
        data={"twin": b.as_posix()},
    )]


def _compare_labels(a: Path, b: Path, other_lib: str) -> list[Finding]:
    la, lb = _label_slots(a), _label_slots(b)
    if la is None or lb is None or la == lb:
        return []
    return [Finding(
        check_id="twin-label-slots",
        severity="error",
        message=(f"label slots differ from its {other_lib} twin: "
                 f"only here {', '.join(sorted(la - lb)) or '-'}; "
                 f"only there {', '.join(sorted(lb - la)) or '-'}"),
        detail=("Convert to Library carries each label to the twin's slot of "
                "the same name, so a label on a slot the twin lacks is lost "
                "in the switch. Re-run tools/gen_labels.py."),
        data={"twin": b.as_posix()},
    )]


def _keys(root: Path) -> dict[str, Path]:
    """``{relative key: file}`` for a library, skipping dot-folders as the
    library scan does."""
    out: dict[str, Path] = {}
    for p in sorted(root.rglob("*.svg")):
        rel = p.relative_to(root)
        if any(part.startswith(".") for part in rel.parts):
            continue
        out[rel.with_suffix("").as_posix()] = p
    return out


def _compare(a: Path, b: Path, other_lib: str) -> list[Finding]:
    pa, pb = _ports(a), _ports(b)
    if pa is None or pb is None:
        return []
    if set(pa) != set(pb):
        only_a = sorted(set(pa) - set(pb))
        only_b = sorted(set(pb) - set(pa))
        return [Finding(
            check_id="twin-port-names",
            severity="error",
            message=(f"port names differ from its {other_lib} twin: "
                     f"only here {', '.join(only_a) or '-'}; "
                     f"only there {', '.join(only_b) or '-'}"),
            detail=("Convert to Library moves each wire to the twin's port of "
                    "the same name, so it refuses to swap this part. Rename "
                    "the ports to match (by position), in the same change, "
                    "and add the old names to RENAMED_PORTS in "
                    "io/serializer.py so saved diagrams keep their wires."),
            markers=tuple(Marker("point", pa[n], label=f"port:{n}")
                          for n in only_a),
            data={"twin": b.as_posix()},
        )]
    moved = [n for n in sorted(pa)
             if abs(pa[n][0] - pb[n][0]) > POSITION_TOL
             or abs(pa[n][1] - pb[n][1]) > POSITION_TOL]
    if not moved:
        return []
    return [Finding(
        check_id="twin-port-positions",
        severity="error",
        message=(f"ports sit elsewhere in its {other_lib} twin: "
                 + "; ".join(f"{n} ({pa[n][0]:g}, {pa[n][1]:g}) vs "
                             f"({pb[n][0]:g}, {pb[n][1]:g})" for n in moved)),
        detail=("Convert to Library keeps the part where it is and moves "
                "each wire to the twin's port of the same name, so every "
                "wire on these ports would be dragged. Twins differ only in "
                "line weight."),
        markers=tuple(Marker("point", pa[n], label=f"port:{n}") for n in moved),
        data={"twin": b.as_posix()},
    )]


def check_twins(components: Path,
                libraries: Sequence[str] | None = None
                ) -> list[TwinFinding]:
    """Check every part of each library in *libraries* against its twin.

    *components* holds the library folders (``src/diagrammer/components``).
    A drifting pair is reported once, against the first library's file; a
    part with no twin is reported from its own side.
    """
    if libraries is None:
        libraries = tuple(TWIN_LIBRARIES)
    roots = {lib: components / lib for lib in libraries
             if (components / lib).is_dir()}
    keys = {lib: _keys(root) for lib, root in roots.items()}
    out: list[TwinFinding] = []
    order = list(roots)

    def partners(lib: str) -> list[str]:
        # Pair only inside one mode's twin set; a library no set declares
        # (a test's ad-hoc pair) pairs with every other library given.
        mine = {n.casefold() for n in twin_partners(lib)}
        return [o for o in order if o != lib
                and (not mine or o.casefold() in mine)]

    for i, lib in enumerate(order):
        for rel, path in keys[lib].items():
            twinned = False
            for other in partners(lib):
                match = find_twin(rel, keys[other])
                if match is None:
                    continue
                twinned = True
                if order.index(other) > i:        # each pair once
                    tpath = keys[other][match]
                    out.extend(TwinFinding(path, f, tpath)
                               for f in (_compare(path, tpath, other)
                                         + _compare_kinds(path, tpath, other)
                                         + _compare_labels(path, tpath, other)))
            if not twinned:
                out.append(TwinFinding(path, Finding(
                    check_id="no-twin",
                    severity="info",
                    message=("no twin in " + ", ".join(partners(lib))),
                    detail=("Convert to Library leaves this part as it is. "
                            "Some parts exist in one library on purpose."),
                )))
    return out
