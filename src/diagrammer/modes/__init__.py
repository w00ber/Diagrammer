"""Drawing modes: one YAML manifest per mode, naming its libraries.

A **mode** is a drawing domain (Circuits, Vacuum, ...). It has one or
more **presentations** (Paper, Slides, Lab), and each presentation lists the
component libraries drawn for it, with the house conventions of each: lead
weight, grid, body corner radius, line cap and join, and default label sizes.
A mode with two or more twin presentations is a **twin set**: their
libraries are hand-tuned redraws of one another, matched part by part
(Convert to Library swaps between them). A presentation marked ``twin:
false`` (Circuits' Lab, 6 pt fridge and lab wiring) has parts of its own and
stays out of the set. Nothing is ever rescaled at render time.

Shipped manifests live beside this file; a user's go in
``~/.diagrammer/modes/`` and win over a shipped one with the same ``id``, by
the same scan-order precedence as the component overlay
(:mod:`diagrammer.models.overrides`). The field reference is ``docs/modes.md``.

**Phase 0** of the modes design made the manifests replace constants that
were hardcoded in four places. **Phase 1** adds the document profile
(:mod:`diagrammer.modes.profile`): a ``.dgm`` records its mode and
presentation, and the library panel and wiring checks follow it.
**Phase 2** adds named wire styles (:class:`WireStyle`, a manifest's
``wire_styles``), resolved by :mod:`diagrammer.modes.wire_styles`.
**Phase 3** adds port kinds (:class:`PortKind`, a manifest's
``port_kinds``): what attaches at a port (``data-kind="kf25"`` on the port
circle), which wire style a wire started there takes, and which other kinds
it mates with. A mismatch is a wiring-check warning, never a refusal
(:mod:`diagrammer.modes.port_kinds`).

* ``svglint.profiles.BUILTIN_PROFILES`` — :func:`library_profiles`
* ``svglint.twins.TWIN_LIBRARIES`` and ``wirecheck.scene.WEIGHT_LIBRARIES``
  — :func:`twin_libraries`
* ``tools/gen_labels.py`` ``LABEL_SIZE`` / ``LABEL_FONT`` / ``PORT_SIZES`` —
  :func:`label_defaults`

Those all read the *shipped* manifests (:func:`builtin_modes`), so a file in
the user's folder cannot change how shipped libraries validate. The mode
picker and the library panel read :func:`available_modes`, which applies the
user's folder (:func:`load_modes`).

Like :mod:`diagrammer.svglint`, this module must never import PySide6, and
it works without PyYAML too: the pre-commit hook may run under a bare
``python3``. Without PyYAML it falls back to :func:`parse_simple_yaml`, which
reads the block-style subset the shipped manifests are written in (a test
keeps the two parsers in agreement on every shipped file).
"""

from __future__ import annotations

import logging
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field, replace
from functools import lru_cache
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

#: Where the shipped manifests live.
BUILTIN_DIR = Path(__file__).resolve().parent

#: Manifest files are ``*.yaml`` (``*.yml`` is accepted from a user).
_PATTERNS = ("*.yaml", "*.yml")


def user_modes_dir() -> Path:
    """``~/.diagrammer/modes/`` — the user's manifests, which override."""
    return Path.home() / ".diagrammer" / "modes"


class ManifestError(ValueError):
    """A manifest that cannot be used. The message names the file."""


@dataclass(frozen=True)
class LibrarySpec:
    """One library's house conventions, as a manifest declares them.

    ``lead_width`` / ``corner_radius`` of ``None`` mean "no convention", which
    turns the matching svglint check off rather than comparing against 0.
    """

    name: str
    display_name: str
    grid: float = 20.0
    lead_width: float | None = None
    corner_radius: float | None = None
    linecap: str = "butt"
    linejoin: str = "round"


@dataclass(frozen=True)
class LabelSpec:
    """Default label styling baked into a presentation's parts."""

    #: font-size of each label slot, in points.
    size: float
    #: font-family, or ``None`` to follow the app's annotation font.
    font: str | None = None
    #: (name, value) sizes on a port pentagon, or ``None``.
    port_sizes: tuple[float, float] | None = None
    #: mathtext font set for ``$...$`` in labels (``cm``, ``stix``,
    #: ``stixsans``, ``dejavusans``), or ``None`` to follow Settings.
    math_font: str | None = None


#: Routing values a wire style may name (ConnectionItem's ROUTE_* constants).
WIRE_ROUTINGS = ("ortho", "ortho_45", "direct", "curve")

#: Arrowhead values a wire style may name (ConnectionItem's HEADS_*).
WIRE_HEADS = ("none", "end", "start", "both")

#: Fields a wire style sets, which a presentation or a document may override.
#: Cable bodies a wire style may draw instead of a plain line ("none" =
#: a plain wire). items/cable_wire.py draws them.
WIRE_CABLES = ("none", "coax", "twisted_pair")

WIRE_STYLE_FIELDS = ("name", "width", "width_scale", "color",
                     "corner_radius", "routing", "dash", "heads",
                     "cable", "cable_size", "cable_outline", "cable_fill",
                     "cable_outline_color")


@dataclass(frozen=True)
class WireStyle:
    """A named wire preset (phase 2): what "Dashed" or "Signal" looks like.

    Every field but ``id`` and ``name`` may be ``None``, which means "what
    a wire gets without a style": the leads' width, the app's default
    colour and corner radius, and the routing the wire already has. So a
    style with nothing set (Circuits' ``solid``) draws exactly as wires did
    before styles existed.

    ``dash`` is the *visible* dash and gap lengths in multiples of the wire
    width (``(3, 2)``: a dash three widths long, a gap two), so one pattern
    reads the same on a 2 pt and a 3 pt wire. Dashed wires are drawn with
    round caps and each dash shortened by one width, so the visible length
    is the one written here; ``0`` gives round dots. Empty is solid.
    """

    id: str
    name: str
    #: absolute width in pt; wins over ``width_scale``.
    width: float | None = None
    #: times the leads' width (1.5 for a heavier run).
    width_scale: float | None = None
    #: ``#rrggbb``.
    color: str | None = None
    corner_radius: float | None = None
    #: one of :data:`WIRE_ROUTINGS`, or ``None`` to keep the wire's own.
    routing: str | None = None
    dash: tuple[float, ...] = ()
    #: arrowheads at the ends, one of :data:`WIRE_HEADS`, or ``None`` to
    #: keep the wire's own.
    heads: str | None = None
    #: a cable body, one of :data:`WIRE_CABLES` ("none" = a plain wire),
    #: or ``None`` for a plain wire too. The wire's width is then the
    #: conductor's: a coax's centre pin, a twisted pair's strands.
    cable: str | None = None
    #: the cable's size: a coax's diameter (outline centre to centre), a
    #: twisted pair's full swing (twice the strand's amplitude).
    cable_size: float | None = None
    #: a coax's outline weight.
    cable_outline: float | None = None
    #: a coax's body fill and outline colour (``#rrggbb``); unset: COAX1's
    #: grey, and the wire's colour.
    cable_fill: str | None = None
    cable_outline_color: str | None = None
    #: the style a new wire in this mode starts with.
    default: bool = False

    def with_fields(self, fields: Mapping[str, Any], where: str = "style"
                    ) -> "WireStyle":
        """This style with *fields* (a manifest or document override)
        applied. Raises :class:`ManifestError` on a bad value."""
        if not fields:
            return self
        return _wire_style(self.id, {**self.to_data(), **dict(fields)},
                           where, default=self.default)

    def to_data(self) -> dict:
        """The fields that are set, as a manifest or .dgm writes them."""
        out: dict[str, Any] = {"name": self.name}
        for key in ("width", "width_scale", "color", "corner_radius",
                    "routing", "heads", "cable", "cable_size",
                    "cable_outline", "cable_fill", "cable_outline_color"):
            val = getattr(self, key)
            if val is not None:
                out[key] = val
        if self.dash:
            out["dash"] = list(self.dash)
        return out


@dataclass(frozen=True)
class PortKind:
    """What attaches at a port (phase 3): a flange, a fitting, a connector.

    A component SVG names it with ``data-kind="<id>"`` on the port circle.
    The part's mode says what the id means: ``wire_style`` is the style id
    (in the mode's own set) a wire drawn from such a port starts with, and
    ``mates`` the other kinds it joins without an adapter. A kind always
    mates with itself, and mating is symmetric: either side listing the
    other is enough.
    """

    id: str
    name: str
    #: style id in this mode's set; ``None``: the mode's default style.
    wire_style: str | None = None
    #: kinds (by id) that join this one without an adapter, besides itself.
    mates: tuple[str, ...] = ()


@dataclass(frozen=True)
class Presentation:
    id: str
    name: str
    libraries: tuple[LibrarySpec, ...]
    labels: LabelSpec | None = None
    #: what it is for, in a few words ("papers", "talks"). The MCP server's
    #: instructions list libraries with it.
    purpose: str = ""
    #: per-style field overrides for this presentation, by style id.
    wire_styles: tuple[tuple[str, tuple[tuple[str, Any], ...]], ...] = ()
    #: whether this presentation's library is a twin of the mode's others
    #: (``twin: false`` in the manifest: Circuits' Lab, a 6 pt library of
    #: its own parts that shares none with Paper and Slides). A presentation
    #: that is not a twin is never converted to or from, and the twin checks
    #: leave it out.
    twin: bool = True


@dataclass(frozen=True)
class Mode:
    id: str
    name: str
    presentations: tuple[Presentation, ...]
    version: int = 1
    #: sort key; ties break on ``id``.
    order: float = 50.0
    #: offered in every mode and never hidden (flair).
    shared: bool = False
    #: ``required`` (the lead is the ground truth for a wire's width),
    #: ``optional`` or ``none``. Recorded now, read from a later phase.
    leads: str = "required"
    #: the Open mode: offer every library. Read from a later phase.
    show_all_libraries: bool = False
    #: named wire presets (phase 2), in menu order. Empty: the mode uses
    #: the Open mode's (see :mod:`diagrammer.modes.wire_styles`).
    wire_styles: tuple[WireStyle, ...] = ()
    #: port kinds (phase 3) the mode's parts may declare, by id.
    port_kinds: tuple[PortKind, ...] = ()
    #: the manifest file, and whether it shipped or is the user's.
    path: Path | None = None
    origin: str = "builtin"
    #: the parsed manifest this mode was built from, which a user's
    #: ``extends:`` manifest merges into (:func:`extend_data`).
    raw: Mapping | None = field(default=None, compare=False, repr=False)
    #: user manifests that extended this mode (``extends: <id>``).
    extended_by: tuple[Path, ...] = ()

    @property
    def libraries(self) -> tuple[LibrarySpec, ...]:
        return tuple(lib for p in self.presentations for lib in p.libraries)

    def port_kind(self, kind_id: str | None) -> PortKind | None:
        """The :class:`PortKind` *kind_id* names in this mode, or None."""
        if not kind_id:
            return None
        return next((k for k in self.port_kinds if k.id == kind_id), None)

    @property
    def twin_presentations(self) -> tuple[Presentation, ...]:
        """The presentations whose libraries are twins of one another."""
        return tuple(p for p in self.presentations if p.twin)

    @property
    def is_twin_set(self) -> bool:
        """Two or more twin presentations, each a library of hand-tuned
        twins. A presentation with ``twin: false`` does not count."""
        return len(self.twin_presentations) >= 2


# ---------------------------------------------------------------------------
# Reading YAML without PyYAML
# ---------------------------------------------------------------------------

_INT = re.compile(r"[-+]?\d+\Z")
_FLOAT = re.compile(r"[-+]?(\d+\.\d*|\.\d+|\d+)([eE][-+]?\d+)?\Z")


def _strip_comment(line: str) -> str:
    """Drop a ``#`` comment that is outside quotes."""
    quote = None
    for i, ch in enumerate(line):
        if quote:
            if ch == quote:
                quote = None
        elif ch in "'\"":
            quote = ch
        elif ch == "#" and (i == 0 or line[i - 1] in " \t"):
            return line[:i].rstrip()
    return line.rstrip()


def _scalar(text: str) -> Any:
    s = text.strip()
    if s in ("", "~", "null", "Null", "NULL"):
        return None
    if s in ("true", "True", "TRUE"):
        return True
    if s in ("false", "False", "FALSE"):
        return False
    if len(s) >= 2 and s[0] == s[-1] and s[0] in "'\"":
        body = s[1:-1]
        return body.replace("''", "'") if s[0] == "'" else body.replace('\\"', '"')
    if s == "[]":
        return []
    if s == "{}":
        return {}
    if s.startswith("[") and s.endswith("]"):
        return [_scalar(part) for part in s[1:-1].split(",") if part.strip()]
    if _INT.match(s):
        return int(s)
    if _FLOAT.match(s):
        return float(s)
    return s


def parse_simple_yaml(text: str, origin: str = "<manifest>") -> dict:
    """Parse the block-style YAML subset the manifests are written in.

    Supported: nested ``key: value`` mappings by indentation, scalars (null,
    booleans, numbers, plain or quoted strings), flow lists of scalars
    (``[24, 16]``), ``[]``, ``{}`` and ``#`` comments. Anything else raises
    :class:`ManifestError` rather than being guessed at.
    """
    root: dict = {}
    # (indent of the mapping's keys, the mapping)
    stack: list[tuple[int, dict]] = [(-1, root)]
    pending: tuple[int, dict, str] | None = None  # key awaiting a nested block
    for lineno, raw in enumerate(text.splitlines(), 1):
        line = _strip_comment(raw)
        if not line.strip():
            continue
        if "\t" in line[: len(line) - len(line.lstrip())]:
            raise ManifestError(f"{origin}:{lineno}: tab in indentation")
        indent = len(line) - len(line.lstrip(" "))
        body = line.strip()
        if body.startswith("- ") or body == "-":
            raise ManifestError(f"{origin}:{lineno}: block lists are not "
                                "supported here; write [a, b]")
        key, sep, rest = body.partition(":")
        if not sep or (rest and not rest.startswith(" ")):
            raise ManifestError(f"{origin}:{lineno}: expected 'key: value'")
        key = key.strip()
        if len(key) >= 2 and key[0] == key[-1] and key[0] in "'\"":
            key = key[1:-1]
        if pending is not None:
            p_indent, p_map, p_key = pending
            pending = None
            if indent > p_indent:
                child: dict = {}
                p_map[p_key] = child
                stack.append((indent, child))
            else:
                p_map[p_key] = None
        while stack and indent < stack[-1][0]:
            stack.pop()
        if not stack or indent != stack[-1][0]:
            if stack and stack[-1][0] == -1 and not stack[-1][1]:
                stack[-1] = (indent, root)
            else:
                raise ManifestError(f"{origin}:{lineno}: bad indentation")
        mapping = stack[-1][1]
        if key in mapping:
            raise ManifestError(f"{origin}:{lineno}: duplicate key {key!r}")
        if rest.strip():
            mapping[key] = _scalar(rest)
        else:
            mapping[key] = None
            pending = (indent, mapping, key)
    return root


def _load_yaml(text: str, origin: str) -> Any:
    try:
        import yaml
    except ImportError:
        return parse_simple_yaml(text, origin)
    try:
        return yaml.safe_load(text)
    except yaml.YAMLError as exc:
        raise ManifestError(f"{origin}: not valid YAML ({exc})") from exc


# ---------------------------------------------------------------------------
# Manifest -> Mode
# ---------------------------------------------------------------------------

def _num(val: Any, where: str, *, nullable: bool = False,
         positive: bool = False) -> float | None:
    if val is None and nullable:
        return None
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        raise ManifestError(f"{where}: expected a number, got {val!r}")
    if positive and val <= 0:
        raise ManifestError(f"{where}: must be positive, got {val!r}")
    return float(val)


def _str(val: Any, where: str, *, nullable: bool = False) -> str | None:
    if val is None and nullable:
        return None
    if not isinstance(val, str):
        raise ManifestError(f"{where}: expected text, got {val!r}")
    return val


def _map(val: Any, where: str) -> Mapping:
    if val is None:
        return {}
    if not isinstance(val, Mapping):
        raise ManifestError(f"{where}: expected a mapping, got {val!r}")
    return val


def _library(name: str, raw: Any, where: str) -> LibrarySpec:
    raw = _map(raw, where)
    d = LibrarySpec(name=name, display_name=name)
    return LibrarySpec(
        name=name,
        display_name=_str(raw.get("display_name", name), f"{where}.display_name"),
        grid=_num(raw.get("grid", d.grid), f"{where}.grid", positive=True),
        lead_width=_num(raw.get("lead_width"), f"{where}.lead_width",
                        nullable=True, positive=True),
        corner_radius=_num(raw.get("corner_radius"), f"{where}.corner_radius",
                           nullable=True),
        linecap=_str(raw.get("linecap", d.linecap), f"{where}.linecap"),
        linejoin=_str(raw.get("linejoin", d.linejoin), f"{where}.linejoin"),
    )


#: Allowed ``labels.math_font`` values (matplotlib mathtext font sets); the
#: same list as ``models.component_def.MATH_FONT_SETS``, kept here because
#: this package must not import the app.
MATH_FONT_SETS = ("cm", "stix", "stixsans", "dejavusans")


def _labels(raw: Any, where: str) -> LabelSpec | None:
    if raw is None:
        return None
    raw = _map(raw, where)
    ports = raw.get("port_sizes")
    if ports is not None:
        if not isinstance(ports, (list, tuple)) or len(ports) != 2:
            raise ManifestError(f"{where}.port_sizes: expected [name, value]")
        ports = (_num(ports[0], f"{where}.port_sizes", positive=True),
                 _num(ports[1], f"{where}.port_sizes", positive=True))
    math_font = _str(raw.get("math_font"), f"{where}.math_font", nullable=True)
    if math_font is not None and math_font not in MATH_FONT_SETS:
        raise ManifestError(f"{where}.math_font: expected one of "
                            f"{', '.join(MATH_FONT_SETS)}, got {math_font!r}")
    return LabelSpec(
        size=_num(raw.get("size"), f"{where}.size", positive=True),
        font=_str(raw.get("font"), f"{where}.font", nullable=True),
        port_sizes=ports,
        math_font=math_font,
    )


def _dash(val: Any, where: str) -> tuple[float, ...]:
    if val is None or val == "" or val == []:
        return ()
    if isinstance(val, str):  # "3, 2" from a hand-written file
        try:
            val = [float(x) for x in val.replace(",", " ").split()]
        except ValueError as exc:
            raise ManifestError(f"{where}: expected numbers, got {val!r}") from exc
    if not isinstance(val, (list, tuple)):
        raise ManifestError(f"{where}: expected [dash, gap, ...], got {val!r}")
    nums = tuple(_num(v, where) for v in val)
    if any(v < 0 for v in nums) or not any(v > 0 for v in nums):
        raise ManifestError(f"{where}: lengths must be >= 0 and not all 0")
    return nums


def _wire_style(sid: str, raw: Any, where: str, *,
                default: bool | None = None) -> WireStyle:
    raw = _map(raw, where)
    routing = _str(raw.get("routing"), f"{where}.routing", nullable=True)
    if routing is not None and routing not in WIRE_ROUTINGS:
        raise ManifestError(f"{where}.routing: one of "
                            f"{', '.join(WIRE_ROUTINGS)}, got {routing!r}")
    heads = _str(raw.get("heads"), f"{where}.heads", nullable=True)
    if heads is not None and heads not in WIRE_HEADS:
        raise ManifestError(f"{where}.heads: one of "
                            f"{', '.join(WIRE_HEADS)}, got {heads!r}")
    cable = _str(raw.get("cable"), f"{where}.cable", nullable=True)
    if cable is not None and cable not in WIRE_CABLES:
        raise ManifestError(f"{where}.cable: one of "
                            f"{', '.join(WIRE_CABLES)}, got {cable!r}")
    cable_colors = {}
    for key in ("cable_fill", "cable_outline_color"):
        val = _str(raw.get(key), f"{where}.{key}", nullable=True)
        if val is not None and not re.fullmatch(r"#[0-9a-fA-F]{6}", val):
            raise ManifestError(f"{where}.{key}: expected #rrggbb, got {val!r}")
        cable_colors[key] = val.lower() if val else None
    color = _str(raw.get("color"), f"{where}.color", nullable=True)
    if color is not None and not re.fullmatch(r"#[0-9a-fA-F]{6}", color):
        raise ManifestError(f"{where}.color: expected #rrggbb, got {color!r}")
    return WireStyle(
        id=sid,
        name=_str(raw.get("name", sid), f"{where}.name"),
        width=_num(raw.get("width"), f"{where}.width", nullable=True,
                   positive=True),
        width_scale=_num(raw.get("width_scale"), f"{where}.width_scale",
                         nullable=True, positive=True),
        color=color.lower() if color else None,
        corner_radius=_num(raw.get("corner_radius"),
                           f"{where}.corner_radius", nullable=True),
        routing=routing,
        dash=_dash(raw.get("dash"), f"{where}.dash"),
        heads=heads,
        cable=cable,
        cable_size=_num(raw.get("cable_size"), f"{where}.cable_size",
                        nullable=True, positive=True),
        cable_outline=_num(raw.get("cable_outline"), f"{where}.cable_outline",
                           nullable=True, positive=True),
        **cable_colors,
        default=bool(raw.get("default", False)) if default is None else default,
    )


def _wire_styles(raw: Any, where: str) -> tuple[WireStyle, ...]:
    styles = tuple(_wire_style(str(sid), sraw, f"{where}.{sid}")
                   for sid, sraw in _map(raw, where).items())
    for st in styles:
        if "/" in st.id or not st.id:
            raise ManifestError(f"{where}.{st.id}: a style id may not be "
                                "empty or contain '/'")
    if sum(st.default for st in styles) > 1:
        raise ManifestError(f"{where}: more than one default style")
    return styles


def _style_overrides(raw: Any, where: str, known: tuple[WireStyle, ...]
                     ) -> tuple[tuple[str, tuple[tuple[str, Any], ...]], ...]:
    out = []
    ids = {st.id: st for st in known}
    for sid, fields in _map(raw, where).items():
        fields = _map(fields, f"{where}.{sid}")
        base = ids.get(str(sid))
        if base is None:
            raise ManifestError(f"{where}.{sid}: no such wire style in "
                                "this mode")
        base.with_fields(fields, f"{where}.{sid}")  # validate now
        out.append((str(sid), tuple((str(k), v) for k, v in fields.items()
                                    if k in WIRE_STYLE_FIELDS)))
    return tuple(out)


def _port_kinds(raw: Any, where: str,
                styles: tuple[WireStyle, ...]) -> tuple[PortKind, ...]:
    """Parse ``port_kinds``. A ``wire_style`` is checked against the mode's
    own styles when it declares some; a mode without (it offers the Open
    mode's set) is checked when the style is looked up, and an unknown one
    then falls back to the default style."""
    out = []
    style_ids = {st.id for st in styles}
    for kid, kraw in _map(raw, where).items():
        kid = str(kid)
        kw = f"{where}.{kid}"
        if not kid or any(c.isspace() for c in kid):
            raise ManifestError(f"{kw}: a port kind id may not be empty or "
                                "contain spaces")
        kraw = _map(kraw, kw)
        style = _str(kraw.get("wire_style"), f"{kw}.wire_style",
                     nullable=True)
        if style is not None and style_ids and style not in style_ids:
            raise ManifestError(f"{kw}.wire_style: no style {style!r} in "
                                "this mode")
        mates = kraw.get("mates") or ()
        if isinstance(mates, str):
            mates = [m for m in mates.replace(",", " ").split() if m]
        if not isinstance(mates, (list, tuple)):
            raise ManifestError(f"{kw}.mates: expected [kind, ...], got "
                                f"{mates!r}")
        out.append(PortKind(
            id=kid,
            name=_str(kraw.get("name", kid), f"{kw}.name"),
            wire_style=style,
            mates=tuple(str(m) for m in mates if str(m) != kid),
        ))
    return tuple(out)


def mode_from_data(data: Any, origin: str = "<manifest>", *,
                   path: Path | None = None,
                   source: str = "builtin") -> Mode:
    """Build a :class:`Mode` from parsed manifest data, or raise
    :class:`ManifestError`. Unknown keys are ignored, so a manifest written
    for a later phase still loads in this one."""
    data = _map(data, origin)
    mode_id = _str(data.get("id"), f"{origin}: id")
    if not mode_id:
        raise ManifestError(f"{origin}: id is empty")
    pres_raw = _map(data.get("presentations"), f"{origin}: presentations")
    if not pres_raw:
        raise ManifestError(f"{origin}: no presentations")
    wire_styles = _wire_styles(data.get("wire_styles"),
                               f"{origin}: wire_styles")
    presentations = []
    for pid, praw in pres_raw.items():
        where = f"{origin}: presentations.{pid}"
        praw = _map(praw, where)
        libs = tuple(_library(str(name), lraw, f"{where}.libraries.{name}")
                     for name, lraw in _map(praw.get("libraries"),
                                            f"{where}.libraries").items())
        presentations.append(Presentation(
            id=str(pid),
            name=_str(praw.get("name", str(pid)), f"{where}.name"),
            libraries=libs,
            labels=_labels(praw.get("labels"), f"{where}.labels"),
            purpose=_str(praw.get("purpose", ""), f"{where}.purpose"),
            wire_styles=_style_overrides(praw.get("wire_styles"),
                                         f"{where}.wire_styles", wire_styles),
            twin=bool(praw.get("twin", True)),
        ))
    leads = _str(data.get("leads", "required"), f"{origin}: leads")
    if leads not in ("required", "optional", "none"):
        raise ManifestError(f"{origin}: leads must be required, optional "
                            f"or none, got {leads!r}")
    return Mode(
        id=mode_id,
        name=_str(data.get("name", mode_id), f"{origin}: name"),
        presentations=tuple(presentations),
        version=int(_num(data.get("version", 1), f"{origin}: version")),
        order=_num(data.get("order", 50), f"{origin}: order"),
        shared=bool(data.get("shared", False)),
        leads=leads,
        show_all_libraries=bool(data.get("show_all_libraries", False)),
        wire_styles=wire_styles,
        port_kinds=_port_kinds(data.get("port_kinds"),
                               f"{origin}: port_kinds", wire_styles),
        path=path,
        origin=source,
        raw=data,
    )


#: The mappings an ``extends:`` manifest merges into its base by key; a
#: key it repeats replaces the base's entry whole.
_MERGED_SECTIONS = ("presentations", "wire_styles", "port_kinds")


def extend_data(base: Mapping, ext: Mapping) -> dict:
    """The manifest data of *base* with the extension *ext* applied.

    A user who wants a fourth presentation of Circuits (a poster weight,
    say) writes only that presentation, under ``extends: circuits``, rather
    than copying the shipped manifest: a copy would stop following the
    shipped one when it changes. ``presentations``, ``wire_styles`` and
    ``port_kinds`` merge by key (a new key is appended, a repeated one
    replaces the base's entry whole); any other key the extension sets
    (``name``, ``order``) replaces the base's. ``id`` stays the base's.
    """
    out = dict(base)
    for key, val in ext.items():
        if key in ("id", "extends"):
            continue
        if key in _MERGED_SECTIONS:
            merged = dict(_map(base.get(key), key))
            merged.update(_map(val, key))
            out[key] = merged
        else:
            out[key] = val
    return out


def load_manifest(path: Path, *, source: str = "builtin") -> Mode:
    """Read one manifest file. Raises :class:`ManifestError`."""
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise ManifestError(f"{path}: cannot read ({exc})") from exc
    return mode_from_data(_load_yaml(text, str(path)), str(path),
                          path=path, source=source)


def _manifest_files(folder: Path) -> list[Path]:
    if not folder.is_dir():
        return []
    files = {p for pat in _PATTERNS for p in folder.glob(pat) if p.is_file()}
    return sorted(files, key=lambda p: p.name.casefold())


def _ordered(modes: Iterable[Mode]) -> tuple[Mode, ...]:
    return tuple(sorted(modes, key=lambda m: (m.order, m.id)))


@lru_cache(maxsize=1)
def builtin_modes() -> tuple[Mode, ...]:
    """The shipped modes, in ``order``. A broken shipped manifest raises:
    it is a bug in the package, and the tests should see it."""
    modes: dict[str, Mode] = {}
    for path in _manifest_files(BUILTIN_DIR):
        mode = load_manifest(path)
        if mode.id in modes:
            raise ManifestError(f"{path}: id {mode.id!r} is already used "
                                f"by {modes[mode.id].path}")
        modes[mode.id] = mode
    return _ordered(modes.values())


def _read_user_manifest(path: Path) -> Mapping:
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise ManifestError(f"{path}: cannot read ({exc})") from exc
    return _map(_load_yaml(text, str(path)), str(path))


def apply_extension(base: Mode, data: Mapping, path: Path) -> Mode:
    """*base* with the ``extends:`` manifest *data* (read from *path*)
    merged in, or raise :class:`ManifestError`."""
    if base.raw is None:
        raise ManifestError(f"{path}: cannot extend {base.id!r} (no "
                            "manifest data)")
    merged = extend_data(base.raw, data)
    mode = mode_from_data(merged, str(path), path=base.path,
                          source=base.origin)
    return replace(mode, extended_by=base.extended_by + (path,))


def _settings_library_dirs() -> list[Path]:
    """The enabled Additional Library Folders, from the app's settings file.

    A library folder may carry its mode files at its top level, beside the
    library folders they declare, so one synced folder holds a whole mode
    (:func:`manifest_dirs`). The app's live settings when its settings
    module is loaded (the app, the MCP server), else the settings file read
    as JSON, so this module needs no Qt.
    """
    import json
    import sys
    sd = sys.modules.get("diagrammer.panels.settings_dialog")
    live = getattr(sd, "app_settings", None)
    if live is not None:
        entries = list(getattr(live, "custom_library_paths", None) or [])
    else:
        settings = Path.home() / ".diagrammer" / "settings.json"
        try:
            data = json.loads(settings.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []
        entries = (data.get("custom_library_paths") or []
                   if isinstance(data, dict) else [])
    out: list[Path] = []
    for entry in entries:
        if isinstance(entry, dict) and entry.get("enabled", True):
            path = entry.get("path")
            if isinstance(path, str) and path:
                folder = Path(path).expanduser()
                if folder.is_dir() and folder not in out:
                    out.append(folder)
    return out


#: Replaceable, as ``user_modes_dir`` is: the test suite points it away
#: from the developer's own folders.
library_folder_dirs = _settings_library_dirs


def manifest_dirs() -> list[Path]:
    """Where mode files are read from, first wins on a clash of ``id``:
    ``~/.diagrammer/modes/``, then the top level of each enabled Additional
    Library Folder (:func:`library_folder_dirs`)."""
    out = [user_modes_dir()]
    out += [d for d in library_folder_dirs() if d not in out]
    return out


def load_modes_report(user_dir: Path | None = None, *,
                      extra_dirs: Iterable[Path] | None = None
                      ) -> tuple[tuple[Mode, ...], list[str]]:
    """:func:`load_modes` and the problems it skipped, one line each.

    Mode files are read from *user_dir*, then *extra_dirs*. With no
    *user_dir*, from every place the app reads them (:func:`manifest_dirs`:
    ``~/.diagrammer/modes/``, then the top level of each enabled Additional
    Library Folder), then *extra_dirs*. A mode whose ``id`` an earlier file
    already took is skipped and reported.

    ``python -m diagrammer.modes check`` and the MCP server's
    ``check_library`` show these; the app only logs them.
    """
    folders = manifest_dirs() if user_dir is None else [user_dir]
    folders += [d for d in (extra_dirs or ()) if d not in folders]
    problems: list[str] = []
    modes: dict[str, Mode] = {}
    extensions: list[tuple[Path, Mapping]] = []
    first = folders[0] if folders else None
    for folder in folders:
        for path in _manifest_files(folder):
            _read_one(path, folder is first, modes, extensions, problems)
    for mode in builtin_modes():
        modes.setdefault(mode.id, mode)
    return _apply_extensions(modes, extensions, problems)


def _read_one(path: Path, in_modes_dir: bool, modes: dict[str, Mode],
              extensions: list, problems: list[str]) -> None:
    """Read one mode file into *modes* or *extensions*. In a library
    folder, a YAML file with neither ``id`` nor ``extends`` is not a mode
    file and is passed over without a word."""
    try:
        data = _read_user_manifest(path)
        if not in_modes_dir and data.get("id") is None \
                and data.get("extends") is None:
            return
        if data.get("extends") is not None:
            extensions.append((path, data))
            return
        mode = mode_from_data(data, str(path), path=path, source="user")
    except ManifestError as exc:
        if in_modes_dir or "not valid YAML" not in str(exc):
            problems.append(str(exc))
        return
    if mode.id in modes:
        problems.append(f"{path}: id {mode.id!r} is already used by "
                        f"{modes[mode.id].path}; ignored")
        return
    modes[mode.id] = mode


def _apply_extensions(modes: dict[str, Mode], extensions: list,
                      problems: list[str]
                      ) -> tuple[tuple[Mode, ...], list[str]]:
    # Extensions last, so one can extend a shipped mode or a user's own,
    # in folder then file-name order, so two extending one mode both apply.
    for path, data in extensions:
        target = data.get("extends")
        base = modes.get(str(target))
        if base is None:
            problems.append(f"{path}: extends {target!r}, but no mode has "
                            "that id; ignored")
            continue
        try:
            modes[base.id] = apply_extension(base, data, path)
        except ManifestError as exc:
            problems.append(str(exc))
    return _ordered(modes.values()), problems


def load_modes(user_dir: Path | None = None) -> tuple[Mode, ...]:
    """The user's modes over the shipped ones, in ``order``.

    A user manifest with a shipped manifest's ``id`` replaces it whole; one
    with ``extends: <id>`` adds presentations, wire styles or port kinds to
    that mode instead (:func:`extend_data`). A broken user manifest is
    logged and skipped, never fatal: a typo should cost that one mode, not
    start-up. *user_dir* defaults to :func:`user_modes_dir`.
    """
    modes, problems = load_modes_report(user_dir)
    for problem in problems:
        logger.warning("Ignoring mode manifest: %s", problem)
    return modes


_AVAILABLE: tuple[Mode, ...] | None = None


def available_modes() -> tuple[Mode, ...]:
    """The modes the app offers a document: :func:`load_modes`, the user's
    folder included, read once and kept until :func:`reload_modes`.

    From phase 1 the UI shows modes, so this is what the mode picker, the
    library panel and the document profile (:mod:`diagrammer.modes.profile`)
    read. Validation, twins and label defaults still read the *shipped*
    manifests (:func:`builtin_modes`): a user's manifest must not change how
    the shipped libraries are checked.
    """
    global _AVAILABLE
    if _AVAILABLE is None:
        _AVAILABLE = load_modes()
    return _AVAILABLE


def reload_modes() -> tuple[Mode, ...]:
    """Forget :func:`available_modes`' copy (Library ▸ Refresh Libraries)."""
    global _AVAILABLE
    _AVAILABLE = None
    return available_modes()


def checked_modes(modes: Iterable[Mode] | None = None) -> tuple[Mode, ...]:
    """The modes that validation and twin pairing follow.

    Every available mode (:func:`available_modes`, the user's included),
    with one rule: a library a *shipped* manifest declares keeps the
    shipped conventions, whatever a user's manifest says about it. So a
    user's own library (a new mode, or a new presentation of a shipped
    one) is checked against the lead width, grid and twins its manifest
    gives, and the shipped libraries are checked exactly as they are on
    every other machine.
    """
    shipped = {lib.name.casefold(): lib
               for m in builtin_modes() for lib in m.libraries}
    out = []
    for mode in available_modes() if modes is None else modes:
        if mode.origin == "builtin" and not mode.extended_by:
            out.append(mode)
            continue
        pres = tuple(replace(p, libraries=tuple(
            shipped.get(lib.name.casefold(), lib) for lib in p.libraries))
            for p in mode.presentations)
        out.append(replace(mode, presentations=pres))
    return tuple(out)


class LiveTwinLibraries(Mapping):
    """:func:`twin_libraries` of :func:`checked_modes`, read when used.

    ``svglint.twins.TWIN_LIBRARIES`` and ``wirecheck.scene.WEIGHT_LIBRARIES``
    are this, so a user's twin set (their own mode, or a new presentation of
    a shipped one) is converted and weight-checked like a shipped one, and
    Library ▸ Refresh Libraries picks up a manifest edit.
    """

    _cache: tuple[object, dict[str, float]] | None = None

    def _data(self) -> dict[str, float]:
        if self._cache is None or self._cache[0] is not _AVAILABLE:
            data = twin_libraries(checked_modes())
            self._cache = (_AVAILABLE, data)  # set by checked_modes()
        return self._cache[1]

    def __getitem__(self, key: str) -> float:
        return self._data()[key]

    def __iter__(self):
        return iter(self._data())

    def __len__(self) -> int:
        return len(self._data())

    def __repr__(self) -> str:
        return f"LiveTwinLibraries({self._data()!r})"


# ---------------------------------------------------------------------------
# What the rest of the app reads
# ---------------------------------------------------------------------------

def library_profiles(modes: Iterable[Mode] | None = None
                     ) -> dict[str, LibrarySpec]:
    """Every library any mode declares, by name, in mode order.

    A library belongs to one mode; if two declare it, the first wins and the
    second is logged.
    """
    out: dict[str, LibrarySpec] = {}
    owner: dict[str, str] = {}
    for mode in builtin_modes() if modes is None else modes:
        for lib in mode.libraries:
            if lib.name in out:
                logger.warning("Library %s is declared by modes %r and %r; "
                               "using %r's", lib.name, owner[lib.name],
                               mode.id, owner[lib.name])
                continue
            out[lib.name] = lib
            owner[lib.name] = mode.id
    return out


def twin_sets(modes: Iterable[Mode] | None = None
              ) -> list[dict[str, float | None]]:
    """One ``{library: lead width}`` per twin-set mode, presentations in
    manifest order. Only a presentation's first library joins its set, and
    only a twin presentation's (``twin: false`` keeps one out)."""
    return [{p.libraries[0].name: p.libraries[0].lead_width
             for p in mode.twin_presentations if p.libraries}
            for mode in (builtin_modes() if modes is None else modes)
            if mode.is_twin_set]


def twin_libraries(modes: Iterable[Mode] | None = None) -> dict[str, float]:
    """Every library that has twins, with its lead weight: the twin sets of
    all modes merged (Circuits' Paper and Slides, Vacuum's JOETEK Paper and
    Slides). A part swaps only within its own set: see
    :func:`twin_partners`."""
    out: dict[str, float] = {}
    for group in twin_sets(modes):
        for name, weight in group.items():
            if weight is not None:
                out.setdefault(name, weight)
    return out


def twin_partners(name: str, modes: Iterable[Mode] | None = None
                  ) -> dict[str, float]:
    """The twin set holding library *name* (case-insensitive), itself
    included, as ``{library: lead width}``; empty when it has no twins.

    Twins are matched only inside one set: a PAPER_2pt part has its twin in
    SLIDES_3pt, never in JOETEK_3pt, though all of them are in
    :func:`twin_libraries`. Without *modes*, the user's manifests count
    too (:func:`checked_modes`)."""
    folded = name.casefold()
    for group in twin_sets(checked_modes() if modes is None else modes):
        if any(lib.casefold() == folded for lib in group):
            return {lib: w for lib, w in group.items() if w is not None}
    return {}


def label_defaults(modes: Iterable[Mode] | None = None
                   ) -> dict[str, LabelSpec]:
    """``{library: LabelSpec}`` for every presentation that declares labels."""
    out: dict[str, LabelSpec] = {}
    for mode in builtin_modes() if modes is None else modes:
        for p in mode.presentations:
            if p.labels is None:
                continue
            for lib in p.libraries:
                out.setdefault(lib.name, p.labels)
    return out


def mode_of_library(name: str, modes: Iterable[Mode] | None = None
                    ) -> Mode | None:
    """The mode declaring library *name* (case-insensitive), or None."""
    folded = name.casefold()
    for mode in builtin_modes() if modes is None else modes:
        if any(lib.name.casefold() == folded for lib in mode.libraries):
            return mode
    return None


__all__ = [
    "BUILTIN_DIR", "LabelSpec", "LibrarySpec", "LiveTwinLibraries",
    "ManifestError", "Mode", "apply_extension", "checked_modes",
    "extend_data", "library_folder_dirs", "load_modes_report",
    "manifest_dirs",
    "PortKind", "Presentation", "WIRE_CABLES", "WIRE_HEADS", "WIRE_ROUTINGS", "WIRE_STYLE_FIELDS", "WireStyle", "available_modes", "builtin_modes", "label_defaults",
    "library_profiles", "load_manifest", "load_modes", "mode_from_data",
    "mode_of_library", "parse_simple_yaml", "reload_modes", "twin_libraries",
    "twin_partners",
    "twin_sets", "user_modes_dir",
]
