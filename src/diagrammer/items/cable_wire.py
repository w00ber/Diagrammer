"""Cable wires: a wire drawn as a coax or a twisted pair.

A cable is a wire style (Joe, 2026-12-16): a wire whose style names a
``cable`` body is routed, anchored, dragged and saved exactly as any wire,
and only *drawn* differently, by the renderer in ``items/cable_render.py``.
The ends point along the wire's last segments, so a cable leaves a port the
way its wire does.

What a wire carries for this:

* ``cable``: a :class:`CableLook` (kind, size, coax outline weight), or
  ``None`` for a plain wire. It comes from the wire style
  (``cable`` / ``cable_size`` / ``cable_outline`` in a mode manifest) and
  can be changed on the wire. The wire's own *width* is the conductor's:
  a coax's centre pin, a twisted pair's strands.
* ``cable_ends``: a coax's end styles at (source, target), each "face",
  "back" or "cut". The flip key swaps them.
* its direction-arrow list, drawn as "..." breaks.

The rest of the numbers a renderer needs (a coax's end-ellipse width, pin
length, a twist's period) follow from the size and the conductor width, so
THIN, MED and FAT match the shipped COAX1_THIN/MED/FAT drawings.
"""

from __future__ import annotations

import itertools
import math
from dataclasses import dataclass, replace

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen, QPolygonF

from diagrammer.items import cable_render as cr

COAX = "coax"
TWISTED_PAIR = "twisted_pair"
CABLE_KINDS = (COAX, TWISTED_PAIR)

#: Extra halo around a selected or hovered cable.
HALO = 6.0

#: A coax's defaults: COAX1_MED.
DEFAULT_SIZE = {COAX: 27.2, TWISTED_PAIR: 8.4}
DEFAULT_OUTLINE = 1.0
DEFAULT_ENDS = (cr.END_BACK, cr.END_FACE)


@dataclass(frozen=True)
class CableLook:
    """What body a cable wire draws: its kind, size and coax outline."""

    kind: str = COAX
    #: a coax's diameter (outline centre to centre); a twisted pair's full
    #: swing, twice the strand's amplitude.
    size: float = 27.2
    #: a coax's outline weight (unused by a twisted pair).
    outline: float = DEFAULT_OUTLINE
    #: a coax's body fill, ``#rrggbb``; None is COAX1's grey.
    fill: str | None = None
    #: a coax's outline colour, ``#rrggbb``; None is the wire's colour
    #: (which the centre pin always takes).
    outline_color: str | None = None

    def to_data(self) -> dict:
        out = {"kind": self.kind, "size": self.size, "outline": self.outline}
        if self.fill:
            out["fill"] = self.fill
        if self.outline_color:
            out["outline_color"] = self.outline_color
        return out

    @classmethod
    def from_data(cls, data) -> "CableLook | None":
        """A look from saved data; ``None`` for junk or "none"."""
        if not isinstance(data, dict):
            return None
        kind = data.get("kind")
        if kind not in CABLE_KINDS:
            return None
        size = data.get("size")
        outline = data.get("outline")
        return cls(
            fill=_color(data.get("fill")),
            outline_color=_color(data.get("outline_color")),
            kind=kind,
            size=float(size) if isinstance(size, (int, float)) and size > 0
            else DEFAULT_SIZE[kind],
            outline=float(outline) if isinstance(outline, (int, float))
            and outline > 0 else DEFAULT_OUTLINE)


def _color(value) -> str | None:
    """``#rrggbb`` (lower case) or None for anything else."""
    if isinstance(value, str) and len(value) == 7 and value.startswith("#"):
        try:
            int(value[1:], 16)
        except ValueError:
            return None
        return value.lower()
    return None


def look_from_style(style) -> CableLook | None:
    """The cable a wire style draws, or ``None`` for a plain-wire style."""
    kind = getattr(style, "cable", None)
    if kind not in CABLE_KINDS:
        return None
    return CableLook(
        kind=kind,
        size=style.cable_size or DEFAULT_SIZE[kind],
        outline=style.cable_outline or DEFAULT_OUTLINE,
        fill=_color(getattr(style, "cable_fill", None)),
        outline_color=_color(getattr(style, "cable_outline_color", None)))


# ---------------------------------------------------------------------------
# Renderer specs from a look
# ---------------------------------------------------------------------------

def _interp(table: tuple[tuple[float, float], ...], x: float) -> float:
    """Piecewise-linear through *table*, held flat beyond its ends."""
    if x <= table[0][0]:
        return table[0][1]
    for (x0, y0), (x1, y1) in itertools.pairwise(table):
        if x <= x1:
            return y0 + (y1 - y0) * (x - x0) / (x1 - x0)
    return table[-1][1]


#: Face centre to port, and back edge to port, against the diameter, as
#: drawn in PAPER_2pt COAX1_THIN / MED / FAT (2 pt leads).
_PIN = ((15.0, 5.7), (27.2, 6.5), (37.4, 8.9))
_BACK = ((15.0, 1.6), (27.2, 2.5), (37.4, 1.7))
#: End-ellipse half width over diameter (7 / 27.2 on COAX1_MED; THIN and
#: FAT agree to 1 %).
_RX = 7.0 / 27.2


def _lead_shift(lead: float) -> tuple[float, float]:
    """How the pin and back-lead lengths move with a heavier lead: a round
    cap reaches further, so the drawings pull the body in. Fits Paper (2),
    Slides (3) and Lab (6) COAX1_MED: pin 6.5 / 6.5 / 9.5, back lead
    2.5 / 1.5 / 5.5."""
    pin = max(lead - 3.0, 0.0)
    back = lead - 3.0 if lead > 3.0 else 2.0 - lead
    return pin, back


def coax_spec(look: CableLook, lead_width: float) -> cr.CoaxSpec:
    d = look.size
    dpin, dback = _lead_shift(lead_width)
    return replace(
        cr.PAPER_COAX,
        diameter=d,
        outline_width=look.outline,
        cap_rx=_RX * d,
        pin=_interp(_PIN, d) + dpin,
        back_port=max(_interp(_BACK, d) + dback, 0.5),
        lead_width=lead_width)


def twisted_pair_spec(look: CableLook, strand_width: float) -> cr.TwistedPairSpec:
    """Paper's TWP1 twist scaled to *look*'s swing; the strands meet at
    each end's port (a wire has one port per end)."""
    base = cr.PAPER_TWISTED_PAIR
    k = look.size / (2 * base.amplitude)
    return replace(
        base,
        amplitude=look.size / 2,
        period=base.period * k,
        strand_width=strand_width,
        port_half_spacing=0.0,
        tail=base.tail * k,
        clearance=0.6 * strand_width,
        break_gap=base.break_gap * k,
        dot_pitch=base.dot_pitch * k,
        dot_radius=0.6 * strand_width)


def spec_for(look: CableLook, width: float):
    if look.kind == COAX:
        return coax_spec(look, width)
    return twisted_pair_spec(look, width)


# ---------------------------------------------------------------------------
# Polyline helpers
# ---------------------------------------------------------------------------

def _seg_len(a: QPointF, b: QPointF) -> float:
    return math.hypot(b.x() - a.x(), b.y() - a.y())


def trim_polyline(points: list[QPointF], start: float, end: float) -> list[QPointF]:
    """*points* with *start* of arclength cut from its start and *end* from
    its end. Never trims past the middle: a cable shorter than its two caps
    keeps a stub at its midpoint."""
    return split_polyline(points, start, end)[0]


def split_polyline(points: list[QPointF], start: float, end: float
                   ) -> tuple[list[QPointF], list[QPointF], list[QPointF]]:
    """:func:`trim_polyline`, plus what it cut off: ``(middle, head,
    tail)``, where *head* runs from the start cut back to ``points[0]`` and
    *tail* from the end cut on to ``points[-1]``. Each cut-off part starts
    where the middle ends, so a cable's end lead can follow the route from
    its cap to the port, round any corner the cap trimmed away."""
    pts = [QPointF(p) for p in points]
    if len(pts) < 2:
        return pts, [], []
    total = sum(_seg_len(a, b) for a, b in itertools.pairwise(pts))
    if total <= 1e-9:
        return pts, [], []
    if start + end > total - 1e-3:
        scale = max(total - 1e-3, 0.0) / max(start + end, 1e-9)
        start, end = start * scale, end * scale

    def cut_front(ps: list[QPointF], d: float):
        """(rest, removed): removed runs from ps[0] to rest[0]."""
        removed = [QPointF(ps[0])]
        while d > 0 and len(ps) >= 2:
            seg = _seg_len(ps[0], ps[1])
            if seg <= d:
                d -= seg
                ps = ps[1:]
                removed.append(QPointF(ps[0]))
                continue
            f = d / seg
            cut = QPointF(ps[0].x() + (ps[1].x() - ps[0].x()) * f,
                          ps[0].y() + (ps[1].y() - ps[0].y()) * f)
            ps = [cut] + ps[1:]
            removed.append(QPointF(cut))
            break
        return ps, removed

    pts, head = cut_front(pts, start)
    rev, tail = cut_front(list(reversed(pts)), end)
    head = list(reversed(head)) if start > 0 else []
    tail = list(reversed(tail)) if end > 0 else []
    return list(reversed(rev)), head, tail


# ---------------------------------------------------------------------------
# The body a cable wire draws
# ---------------------------------------------------------------------------

def _clear_stub(route: list[QPointF], inset: float, width: float) -> float:
    """How far in from ``route[0]`` the cable should start, at least
    *inset*. A coax cannot bend in a stub shorter than itself: where the
    cap would land less than one *width* before a corner (a port's short
    stub up to the run), start it past that corner instead, on the next
    segment (*inset* plus a quarter width, so the lead runs straight out of
    the cap before it turns), and let the lead go round to the port."""
    if inset <= 0 or len(route) < 3:
        return inset
    s = inset
    vertex = 0.0
    for k in range(len(route) - 2):        # never past the last corner
        vertex += _seg_len(route[k], route[k + 1])
        if s >= vertex:
            continue                       # the cut is beyond this corner
        if vertex - s >= width:
            break                          # room to run straight: stays
        s = vertex + inset + width / 4
    return s


def _tail_points(points: list[QPointF], radius: float) -> list[QPointF] | None:
    """A trimmed-off end of the route as the points a lead is drawn
    through, with its corners rounded like the cable's own."""
    if len(points) < 2:
        return None
    if len(points) == 2:
        return points
    polys = cr.filleted_path(points, radius).toSubpathPolygons()
    return list(polys[0]) if polys else points


class CableBody:
    """A cable wire's drawn geometry, rebuilt with its path."""

    def __init__(self) -> None:
        self.geo = None
        self.spec = None
        self.centre = QPainterPath()
        self.tails: tuple = (None, None)

    def insets(self, wire) -> tuple[float, float]:
        """How far in from each port the body starts (coax caps)."""
        if wire.cable.kind != COAX:
            return (0.0, 0.0)
        spec = self.spec

        def inset(style: str) -> float:
            if style == cr.END_FACE:
                return spec.pin
            if style == cr.END_BACK:
                return spec.cap_rx + spec.back_port
            return 0.0
        a, b = wire.cable_ends
        return inset(a), inset(b)

    def centre_path(self, wire) -> QPainterPath:
        """The path the renderer draws around: the route, trimmed by the
        end caps and filleted with true arcs (or the curve, when curved).
        Also sets ``tails``: the trimmed-off route at each end, from the cap
        out to the port, which the end leads follow."""
        from diagrammer.items.connection_item import ROUTE_CURVE
        start, end = self.insets(wire)
        curved = wire.routing_mode == ROUTE_CURVE and not wire.closed
        if curved:
            from diagrammer.utils.geometry import curve_path
            curve = curve_path(wire._curve_pieces())
            smp = cr.sample_path(curve, 1.0)
            route = [smp.point(i) for i in range(len(smp))]
            radius = 0.0
        else:
            route = wire.all_points()
            radius = wire.corner_radius
        if not curved and wire.cable.kind == COAX:
            w = self.spec.diameter
            start = _clear_stub(route, start, w)
            end = _clear_stub(list(reversed(route)), end, w)
        middle, head, tail = split_polyline(route, start, end)
        self.tails = (_tail_points(head, radius), _tail_points(tail, radius))
        return cr.filleted_path(middle, radius)

    def break_fractions(self, wire, centre: QPainterPath) -> tuple[float, ...]:
        """Breaks are stored like arrows, as fractions of the routed
        polyline; the renderer wants fractions of the centre path. Map each
        through the nearest point of the centre path."""
        arrows = wire.arrows
        expanded = wire.all_points()
        if not arrows or len(expanded) < 2:
            return ()
        from diagrammer.utils.geometry import point_at_fraction
        smp = cr.sample_path(centre, 2.0)
        if smp.length <= 0:
            return ()
        out = []
        for a in arrows:
            p, _t = point_at_fraction(expanded, a.t)
            best = min(range(len(smp)),
                       key=lambda i: (smp.x[i] - p.x()) ** 2 + (smp.y[i] - p.y()) ** 2)
            out.append(smp.s[best] / smp.length)
        return tuple(out)

    def rebuild(self, wire) -> QPainterPath:
        """Recompute the geometry; returns the centre path (the wire's
        painted path, which drags and hit tests use)."""
        look = wire.cable
        self.spec = spec_for(look, wire.line_width)
        centre = self.centre_path(wire)
        self.centre = centre
        breaks = self.break_fractions(wire, centre)
        if look.kind == COAX:
            self.geo = cr.coax_geometry(centre, self.spec, ends=wire.cable_ends,
                                        breaks=breaks, tails=self.tails)
        else:
            self.geo = cr.twisted_pair_geometry(centre, self.spec, breaks=breaks)
        return centre

    @property
    def shape(self) -> QPainterPath:
        return self.geo.shape if self.geo is not None else QPainterPath()

    def bounding_rect(self) -> QRectF:
        rect = self.shape.boundingRect() if not self.shape.isEmpty() \
            else self.centre.boundingRect()
        if self.geo is not None and getattr(self.geo, "leads", None):
            for pts, _round in self.geo.leads:
                rect = rect.united(QPolygonF(pts).boundingRect())
        pad = HALO + 12
        return rect.adjusted(-pad, -pad, pad, pad)

    def paint(self, painter: QPainter, look: CableLook, color: QColor,
              halo: QColor | None) -> None:
        if self.geo is None:
            return
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        if halo is not None:
            painter.setPen(QPen(halo, HALO * 2, Qt.PenStyle.SolidLine,
                                Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
            painter.setBrush(halo)
            painter.drawPath(self.shape)
        if look.kind == COAX:
            cr.paint_coax(painter, self.geo, replace(
                self.spec, outline=look.outline_color or color.name(),
                fill=look.fill or self.spec.fill, pin_color=color.name()))
        else:
            cr.paint_twisted_pair(painter, self.geo,
                                  replace(self.spec, color=color.name()))


def swap_cable_ends(scene, items) -> bool:
    """Swap the end styles of every coax wire among *items*, as one undo
    step. Does nothing, and returns False, unless *items* holds only cable
    wires: anything else selected means F is a mirror, not a swap."""
    items = list(items)
    if not items or not all(getattr(i, "is_cable", False) for i in items):
        return False
    coax = [c for c in items
            if c.cable.kind == COAX and c.cable_ends[0] != c.cable_ends[1]]
    if not coax:
        return True
    from diagrammer.commands.style_command import ChangeStyleCommand
    stack = getattr(scene, "undo_stack", None)
    if stack is None:
        for c in coax:
            c.cable_ends = (c.cable_ends[1], c.cable_ends[0])
        return True
    stack.beginMacro("Swap cable ends")
    for c in coax:
        stack.push(ChangeStyleCommand(c, "cable_ends", c.cable_ends,
                                      (c.cable_ends[1], c.cable_ends[0])))
    stack.endMacro()
    return True
