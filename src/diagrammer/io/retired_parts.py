"""Shipped parts that were retired in favour of another part.

A diagram saved before a part was removed still names it by its library key.
Loading such a diagram used to fall back to the SVG embedded in the file
(the old drawing, frozen) or, for a file without an embed, drop the part and
leave its wires dangling. :func:`migrate_component` instead rebinds the saved
entry to the replacement part, so the diagram opens on a live library part
that looks the same.

The rebinding is a pure rewrite of the saved component dict (no Qt), done
before the item is built, so every loader that reads saved components
(``.dgm`` files, compound-component manifests) can share it.

What a rewrite has to carry across, per retired part:

* **Orientation.** ``AMPGrot1a`` was ``AMPG1`` drawn pointing up. The new
  part is turned by ``turn`` degrees (clockwise, as ``rotation`` is) and
  moved so its centre lands on the old centre. A component rotates and
  flips about its own centre, so the scene centre is ``pos + local centre``
  whatever the saved rotation and flips are, and the turn composes by
  simple addition (the item transform rotates before it flips).
* **Lettering that became a label.** ``AMPG1a``/``AMPGrot1a`` drew their
  ``G`` as artwork; on ``AMPG1`` it is the ``name`` label, so it is
  switched on.
* **Label slots.** The old parts' optional labels read ``AMP`` and
  ``G = 20 dB``; ``AMPG1``'s read ``G`` and ``20 dB`` and sit elsewhere. A
  label the user had switched on keeps its old text and size and is moved
  (by its offset) back onto its old anchor, so it reads and sits where it
  did. A label that was off stays off.

The old part wins while the library still has it, e.g. a user's fork of it
in ``~/.diagrammer/components/``.
"""
from __future__ import annotations

import logging
import math
from dataclasses import dataclass, field

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class _Slot:
    """A label slot of a retired part: anchor, default text, font size."""
    x: float
    y: float
    text: str
    size: float


@dataclass(frozen=True)
class _Retired:
    #: Replacement part's file name, in the same folder.
    new: str
    #: Old part's viewBox size (width, height).
    size: tuple[float, float]
    #: Degrees clockwise to turn the replacement so it matches the old part.
    turn: float = 0.0
    #: The old part drew its name as artwork: show the new name label.
    show_name: bool = False
    #: Old label slots by library, then slot name.
    slots: dict[str, dict[str, _Slot]] = field(default_factory=dict)


_AMPS = "circuits/µwave/AMPS"


def _flat_slots(lib_size: float, pad: float) -> dict[str, _Slot]:
    return {
        "name": _Slot(60, -pad, "AMP", lib_size),
        "value": _Slot(60, 100 + pad, "G = 20 dB", lib_size),
    }


def _upright_slots(lib_size: float, pad: float) -> dict[str, _Slot]:
    return {
        "name": _Slot(100 + pad, 60, "AMP", lib_size),
        "value": _Slot(-pad, 60, "G = 20 dB", lib_size),
    }


_FLAT = {"PAPER_2pt": _flat_slots(10, 0.4), "SLIDES_3pt": _flat_slots(14, 0.8)}
_UPRIGHT = {"PAPER_2pt": _upright_slots(10, 0.4),
            "SLIDES_3pt": _upright_slots(14, 0.8)}

#: Retired part (path below the library folder) -> how to rebind it.
#: Removed 2026-12: AMPG1 (G as a label) replaced the baked-G pair, and with
#: its label off it is the plain amplifier AMP1a.
RETIRED: dict[str, _Retired] = {
    f"{_AMPS}/AMP1a": _Retired("AMPG1", (120, 100), slots=_FLAT),
    f"{_AMPS}/AMPG1a": _Retired("AMPG1", (120, 100), show_name=True,
                                slots=_FLAT),
    f"{_AMPS}/AMPGrot1a": _Retired("AMPG1", (100, 120), turn=270,
                                   show_name=True, slots=_UPRIGHT),
}
_RETIRED_FOLDED = {k.casefold(): (k, v) for k, v in RETIRED.items()}

#: Whole-key moves: the part lives on under another library key (same port
#: names, centre kept). The shared ``flowchart`` library became Flowchart
#: mode's FLOWCHART_2pt / FLOWCHART_3pt twins on 2026-12-15; an old
#: diagram's shapes rebind to the Paper twin, which draws at the old
#: weight. Old key (casefolded) -> (new key, old viewBox size).
MOVED: dict[str, tuple[str, tuple[float, float]]] = {
    "flowchart/process": ("FLOWCHART_2pt/shapes/process", (120, 60)),
    "flowchart/decision": ("FLOWCHART_2pt/shapes/decision", (120, 80)),
    "flowchart/terminal": ("FLOWCHART_2pt/shapes/terminal", (120, 50)),
}


def _migrate_moved(cd: dict, key: str, library) -> dict | None:
    """Rebind a moved part (:data:`MOVED`), or None if *key* is not one."""
    hit = MOVED.get(key.casefold())
    if hit is None or library.get(key) is not None:
        return None
    new_key, (ow, oh) = hit
    new_def = library.get(new_key)
    if new_def is None:
        return None
    out = dict(cd)
    out["def_key"] = new_key
    out.pop("embedded_svg", None)
    out.pop("embedded_meta", None)
    try:
        px, py = float(cd["pos"][0]), float(cd["pos"][1])
        out["pos"] = [px + ow / 2 - new_def.width / 2,
                      py + oh / 2 - new_def.height / 2]
    except (KeyError, IndexError, TypeError, ValueError):
        pass
    logger.info("Rebound moved part %s to %s", key, new_key)
    return out


def _lookup(def_key: str) -> tuple[str, str, _Retired] | None:
    """``(library, folder, entry)`` for a retired key, else None."""
    lib, sep, rest = def_key.partition("/")
    if not sep:
        return None
    hit = _RETIRED_FOLDED.get(rest.casefold())
    if hit is None:
        return None
    folder = rest.rsplit("/", 1)[0]  # keep the file's own spelling
    return lib, folder, hit[1]


def _rotate(x: float, y: float, degrees: float) -> tuple[float, float]:
    """Rotate (x, y) clockwise on screen (y down) by *degrees*."""
    a = math.radians(degrees)
    c, s = math.cos(a), math.sin(a)
    return (round(x * c - y * s, 6), round(x * s + y * c, 6))


def migrate_component(cd: dict, library) -> dict:
    """Rebind a saved component entry from a retired part to its successor.

    Returns *cd* unchanged when its part is not retired, when the library
    still has the old part, or when it lacks the replacement. Otherwise
    returns a new dict; *cd* itself is not modified.
    """
    key = cd.get("def_key")
    if not isinstance(key, str) or library is None:
        return cd
    moved = _migrate_moved(cd, key, library)
    if moved is not None:
        return moved
    found = _lookup(key)
    if found is None or library.get(key) is not None:
        return cd
    lib, folder, entry = found
    new_key = f"{lib}/{folder}/{entry.new}"
    new_def = library.get(new_key)
    if new_def is None:
        return cd

    out = dict(cd)
    out["def_key"] = new_key
    # The embed is the old drawing: it would answer the port match with the
    # old part's port positions, which a turned part no longer shares.
    out.pop("embedded_svg", None)
    out.pop("embedded_meta", None)

    old_cx, old_cy = entry.size[0] / 2, entry.size[1] / 2
    new_cx, new_cy = new_def.width / 2, new_def.height / 2
    try:
        px, py = float(cd["pos"][0]), float(cd["pos"][1])
        out["pos"] = [px + old_cx - new_cx, py + old_cy - new_cy]
    except (KeyError, IndexError, TypeError, ValueError):
        pass
    if entry.turn:
        out["rotation"] = (float(cd.get("rotation", 0) or 0) + entry.turn) % 360

    # Per-element style overrides address elements by layer index; the old
    # parts list the triangle first and their leads in port order, as AMPG1
    # does. AMPGrot1a's artwork/1 was the baked G, which is gone.
    if isinstance(cd.get("style_overrides"), dict):
        out["style_overrides"] = {
            k: v for k, v in cd["style_overrides"].items()
            if k == "artwork/0" or not k.startswith("artwork/")}

    out_labels = _migrate_labels(cd.get("labels"), entry, lib, new_def)
    if out_labels:
        out["labels"] = out_labels
    else:
        out.pop("labels", None)
    logger.info("Rebound retired part %s to %s", key, new_key)
    return out


def _migrate_labels(saved, entry: _Retired, lib: str, new_def) -> dict:
    saved = saved if isinstance(saved, dict) else {}
    old_slots = entry.slots.get(lib, {})
    new_slots = {s.name: s for s in getattr(new_def, "labels", [])}
    old_c = (entry.size[0] / 2, entry.size[1] / 2)
    new_c = (new_def.width / 2, new_def.height / 2)

    def to_new_frame(x: float, y: float) -> tuple[float, float]:
        # new-local q maps to old-local p by p = R(turn)(q - c_new) + c_old,
        # so q = R(-turn)(p - c_old) + c_new.
        dx, dy = _rotate(x - old_c[0], y - old_c[1], -entry.turn)
        return dx + new_c[0], dy + new_c[1]

    out: dict = {}
    for name, state in saved.items():
        if not isinstance(state, dict):
            continue
        old = old_slots.get(name)
        new = new_slots.get(name)
        if old is None or new is None:
            continue
        if entry.show_name and name == "name":
            # The slot now holds the G the old part drew; the old "AMP" label
            # has no second slot to go to.
            if state.get("shown"):
                logger.info("Dropped the shown name label of a retired "
                            "amplifier: its slot now holds the G")
            continue
        state = dict(state)
        if state.get("shown"):
            if state.get("text") is None:
                state["text"] = old.text
            if state.get("size") is None:
                state["size"] = old.size
        try:
            ox, oy = (float(v) for v in state.get("offset", (0, 0)))
        except (TypeError, ValueError):
            ox, oy = 0.0, 0.0
        ax, ay = to_new_frame(old.x + ox, old.y + oy)
        nx, ny = round(ax - new.x, 6), round(ay - new.y, 6)
        if nx or ny:
            state["offset"] = [nx, ny]
        else:
            state.pop("offset", None)
        out[name] = state
    if entry.show_name and "name" in new_slots:
        out["name"] = {"shown": True}
    return out
