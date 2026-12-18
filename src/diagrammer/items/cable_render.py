"""Geometry and painting for routable cables: coax and twisted pair.

A routable cable is drawn around a *centre path* -- the same routed polyline
or curve a wire has -- by a renderer for its type. This module is that
renderer. It has no scene access: it takes a ``QPainterPath`` and a spec and
returns plain geometry, so it can be tested on its own and reused by the
canvas item, the exporters and preview tools alike.

The design, with figures, is the doc "Routable coax and twisted pair: design".
The geometry in one paragraph: every edge we draw is an *offset curve*, the
centre ``c(s)`` pushed sideways by ``d`` along the unit normal ``n(s)``. With
arclength ``s`` and curvature ``k = 1/R``, the Frenet relations give

    d/ds [c + d n] = (1 - k d) t

so the offset stays parallel to the centre at any corner angle, runs slower on
the inside of a bend, and folds back on itself once ``R < d``.

Coax
    Two strokes of the centre path (black outline, grey body on top) and an
    end cap at each end, taken from COAX1_MED: the white dielectric *face*,
    the rounded *back*, or the wavy *cut* of the _LCUT/_RCUT parts. A stroke
    is a filled region, so a fold on the inside of a bend vanishes into the
    fill: any bend radius works, including a sharp corner.

Twisted pair
    Two strands at ``+-a sin(2 pi s / lambda)`` from the centre, fanned out to
    a port pair at each end (TWP1). The period is fitted so a whole number of
    half twists lies between the tails, so both ends match. The strand behind
    is broken at each crossing; the one in front is the one moving toward the
    left of travel, so the twist keeps one handedness through any bend. A
    strand is a line, not a region, so a fold would show: the amplitude is
    tapered to ``TAPER * R`` wherever the bend is tighter than that.

Breaks ("..." marks)
    A break at arclength ``s`` cuts the cable over ``s +- gap/2`` and puts
    three dots on the centre path in the gap; coax pieces end in the wavy cut.
    Breaks are stored by arclength fraction, like a wire's direction arrows.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QBrush,
    QColor,
    QPainter,
    QPainterPath,
    QPainterPathStroker,
    QPen,
    QPolygonF,
    QTransform,
)

#: End styles of a coax end.
END_FACE = "face"   # the white dielectric face, with the centre pin and port
END_BACK = "back"   # the rounded back of the cylinder, with a short lead and port
END_CUT = "cut"     # broken off along the _LCUT/_RCUT wave; no port
COAX_END_STYLES = (END_FACE, END_BACK, END_CUT)

#: Default sample spacing along the centre path, scene units.
SAMPLE_STEP = 0.5

#: Twisted-pair amplitude limit as a fraction of the local bend radius.
TAPER = 0.7
#: How fast a tapered amplitude may recover, per unit of arclength.
TAPER_SLOPE = 0.25


# ---------------------------------------------------------------------------
# Specs (numbers per library; the Paper values are measured from the
# shipped COAX1_MED / COAX1_MED_EXT / TWP1 drawings and tools/gen_coax_*.py)
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class CoaxSpec:
    diameter: float = 27.2        # body height, outline centre to centre
    outline_width: float = 1.0
    fill: str = "#cccbcb"
    outline: str = "#000000"
    #: the centre pin's and back lead's colour; None is the outline's.
    pin_color: str | None = None
    face_fill: str = "#ffffff"
    cap_rx: float = 7.0           # end-ellipse semi-axis along the cable
    pin: float = 6.5              # face centre -> face port
    back_port: float = 2.5        # back edge -> back port
    lead_width: float = 2.0
    cut_amplitude: float = 0.065  # wave half swing, x diameter (gen_coax_cuts)
    break_gap: float = 1.6        # wave centre to wave centre, x diameter (gen_coax_ext)
    dot_pitch: float = 0.35       # x diameter
    dot_radius: float = 0.06      # x diameter
    default_radius: float = 30.0


@dataclass(frozen=True)
class TwistedPairSpec:
    amplitude: float = 4.2        # strand centre to cable centre, at the widest
    period: float = 40.0          # one full twist (two crossings)
    strand_width: float = 2.0
    port_half_spacing: float = 10.0   # ports 20 apart, as TWP1
    tail: float = 20.0            # fan-out length at each end
    clearance: float = 1.2        # clear space either side of the strand in front
    break_gap: float = 24.0
    dot_pitch: float = 6.0
    dot_radius: float = 1.2
    color: str = "#000000"
    default_radius: float = 20.0


PAPER_COAX = CoaxSpec()
PAPER_TWISTED_PAIR = TwistedPairSpec()

#: Slides (3 pt): SLIDES_3pt COAX1_MED has the same body, a 1.6 outline, a
#: 3 pt lead, and its back cap 1.5 from the port.
SLIDES_COAX = CoaxSpec(outline_width=1.6, back_port=1.5, lead_width=3.0)
#: Slides twisted pair: Paper's twist scaled with the strand, 2 -> 3.
SLIDES_TWISTED_PAIR = TwistedPairSpec(
    amplitude=6.3, period=60.0, strand_width=3.0, clearance=1.8,
    break_gap=30.0, dot_pitch=8.0, dot_radius=1.8, default_radius=30.0)

#: Lab (6 pt, CRYO_WIRING_6pt): COAX1_MED's 6 pt leads, a 9.5 pin and its
#: back cap 5.5 from the port.
LAB_COAX = CoaxSpec(outline_width=1.6, pin=9.5, back_port=5.5, lead_width=6.0)
#: Lab twisted pair: 6 pt strands need a wider twist; the ends are 40 apart
#: (both on the 20 grid) so the fanned strands stay clear of each other.
LAB_TWISTED_PAIR = TwistedPairSpec(
    amplitude=10.0, period=100.0, strand_width=6.0, port_half_spacing=20.0,
    tail=40.0, clearance=3.0, break_gap=50.0, dot_pitch=14.0, dot_radius=3.0,
    default_radius=50.0)


# ---------------------------------------------------------------------------
# Centre path
# ---------------------------------------------------------------------------

def filleted_path(points: list[QPointF], radius: float) -> QPainterPath:
    """A polyline with each interior corner rounded by a true circular arc.

    Unlike the wires' quadratic corners (whose tightest radius is ~0.71 of
    their tangent length at 90 degrees), an arc has one radius throughout, so
    a cable's bend radius means one number. A corner whose arc would need more
    than half of either neighbouring segment gets the largest arc that fits.
    ``radius <= 0`` gives sharp corners.
    """
    pts = [QPointF(p) for p in points]
    path = QPainterPath()
    if not pts:
        return path
    path.moveTo(pts[0])
    if radius <= 0 or len(pts) < 3:
        for p in pts[1:]:
            path.lineTo(p)
        return path
    for i in range(1, len(pts) - 1):
        a, b, c = pts[i - 1], pts[i], pts[i + 1]
        ux, uy = a.x() - b.x(), a.y() - b.y()
        vx, vy = c.x() - b.x(), c.y() - b.y()
        lu, lv = math.hypot(ux, uy), math.hypot(vx, vy)
        if lu < 1e-9 or lv < 1e-9:
            continue
        ux, uy, vx, vy = ux / lu, uy / lu, vx / lv, vy / lv
        cos_th = max(-1.0, min(1.0, ux * vx + uy * vy))
        th = math.acos(cos_th)                  # interior angle at b
        if th > math.pi - 1e-6:                 # straight through
            path.lineTo(b)
            continue
        if th < 1e-6:                           # full reversal: no arc fits
            path.lineTo(b)
            continue
        half = th / 2
        tlen = min(radius / math.tan(half), lu / 2, lv / 2)
        r = tlen * math.tan(half)
        p0 = QPointF(b.x() + ux * tlen, b.y() + uy * tlen)
        p1 = QPointF(b.x() + vx * tlen, b.y() + vy * tlen)
        bx, by = ux + vx, uy + vy
        bl = math.hypot(bx, by)
        dist = r / math.sin(half)
        cx, cy = b.x() + bx / bl * dist, b.y() + by / bl * dist
        # Qt angles: degrees, counter-clockwise, y up.
        a0 = math.degrees(math.atan2(-(p0.y() - cy), p0.x() - cx))
        a1 = math.degrees(math.atan2(-(p1.y() - cy), p1.x() - cx))
        sweep = (a1 - a0 + 540.0) % 360.0 - 180.0
        path.lineTo(p0)
        path.arcTo(QRectF(cx - r, cy - r, 2 * r, 2 * r), a0, sweep)
    path.lineTo(pts[-1])
    return path


@dataclass
class PathSamples:
    """The centre path sampled by arclength.

    ``n`` is the unit normal to the *left* of travel on screen (y down), so
    for travel along +x it points up, toward -y.
    """
    s: list[float]
    x: list[float]
    y: list[float]
    tx: list[float]
    ty: list[float]

    @property
    def length(self) -> float:
        return self.s[-1] if self.s else 0.0

    def __len__(self) -> int:
        return len(self.s)

    def point(self, i: int) -> QPointF:
        return QPointF(self.x[i], self.y[i])

    def normal(self, i: int) -> tuple[float, float]:
        return self.ty[i], -self.tx[i]

    def index_at(self, s: float) -> int:
        """The sample nearest arclength *s*."""
        if not self.s:
            return 0
        lo, hi = 0, len(self.s) - 1
        s = min(max(s, 0.0), self.s[-1])
        while hi - lo > 1:
            mid = (lo + hi) // 2
            if self.s[mid] <= s:
                lo = mid
            else:
                hi = mid
        return lo if s - self.s[lo] <= self.s[hi] - s else hi

    def offset_point(self, i: int, d: float) -> QPointF:
        nx, ny = self.normal(i)
        return QPointF(self.x[i] + nx * d, self.y[i] + ny * d)

    def curvature(self) -> list[float]:
        """Unsigned curvature at each sample (1 / bend radius)."""
        n = len(self.s)
        if n < 3:
            return [0.0] * n
        ang = [math.atan2(self.ty[i], self.tx[i]) for i in range(n)]
        out = [0.0] * n
        for i in range(n - 1):
            da = (ang[i + 1] - ang[i] + math.pi) % (2 * math.pi) - math.pi
            ds = max(self.s[i + 1] - self.s[i], 1e-9)
            k = abs(da) / ds
            out[i] = max(out[i], k)
            out[i + 1] = max(out[i + 1], k)
        return out


def _flatten(path: QPainterPath, tol: float) -> tuple[list[float], list[float]]:
    """The points of *path* (its first subpath and any that continue it),
    with each cubic cut into pieces no longer than about *tol*."""
    xs: list[float] = []
    ys: list[float] = []
    n = path.elementCount()
    i = 0
    while i < n:
        e = path.elementAt(i)
        if e.isMoveTo() or e.isLineTo():
            if not xs or abs(e.x - xs[-1]) > 1e-12 or abs(e.y - ys[-1]) > 1e-12:
                xs.append(e.x)
                ys.append(e.y)
            i += 1
            continue
        # CurveTo, then two CurveToData: control 2 and the end point.
        c1, c2, p3 = e, path.elementAt(i + 1), path.elementAt(i + 2)
        x0, y0 = xs[-1], ys[-1]
        hull = (math.hypot(c1.x - x0, c1.y - y0) + math.hypot(c2.x - c1.x, c2.y - c1.y)
                + math.hypot(p3.x - c2.x, p3.y - c2.y))
        m = max(2, math.ceil(hull / tol))
        for k in range(1, m + 1):
            t = k / m
            u = 1 - t
            a, b, c, d = u * u * u, 3 * u * u * t, 3 * u * t * t, t * t * t
            xs.append(a * x0 + b * c1.x + c * c2.x + d * p3.x)
            ys.append(a * y0 + b * c1.y + c * c2.y + d * p3.y)
        i += 3
    if not xs:
        xs, ys = [0.0], [0.0]
    if len(xs) == 1:
        xs.append(xs[0])
        ys.append(ys[0])
    return xs, ys


def sample_path(path: QPainterPath, step: float = SAMPLE_STEP) -> PathSamples:
    """Sample *path* every *step* of arclength, with unit tangents.

    Tangents are central differences of the samples, so a sharp corner gets
    the average of its two directions at the corner sample.
    """
    # Flatten the path finely ourselves, then walk it once: Qt's
    # pointAtPercent(percentAtLength()) is O(path) per call, which made a
    # long cable's rebuild (every mouse move of a drag) quadratic.
    fx, fy = _flatten(path, step / 4)
    cum = [0.0]
    for i in range(1, len(fx)):
        cum.append(cum[-1] + math.hypot(fx[i] - fx[i - 1], fy[i] - fy[i - 1]))
    length = cum[-1]
    n = max(2, math.ceil(length / step) + 1)
    ss = [length * i / (n - 1) for i in range(n)]
    xs, ys = [], []
    j = 0
    for s in ss:
        while j < len(cum) - 2 and cum[j + 1] < s:
            j += 1
        seg = cum[j + 1] - cum[j] if j + 1 < len(cum) else 0.0
        f = (s - cum[j]) / seg if seg > 1e-12 else 0.0
        f = min(max(f, 0.0), 1.0)
        k = min(j + 1, len(fx) - 1)
        xs.append(fx[j] + (fx[k] - fx[j]) * f)
        ys.append(fy[j] + (fy[k] - fy[j]) * f)
    txs, tys = [], []
    for i in range(n):
        j0, j1 = max(i - 1, 0), min(i + 1, n - 1)
        dx, dy = xs[j1] - xs[j0], ys[j1] - ys[j0]
        dl = math.hypot(dx, dy)
        if dl < 1e-12:
            # Degenerate (zero length): fall back on Qt's own angle.
            a = math.radians(path.angleAtPercent(path.percentAtLength(ss[i])))
            dx, dy, dl = math.cos(a), -math.sin(a), 1.0
        txs.append(dx / dl)
        tys.append(dy / dl)
    return PathSamples(ss, xs, ys, txs, tys)


def _polyline(points: list[QPointF]) -> QPainterPath:
    path = QPainterPath()
    if points:
        path.moveTo(points[0])
        for p in points[1:]:
            path.lineTo(p)
    return path


def _stroke(path: QPainterPath, width: float, simplify: bool = True) -> QPainterPath:
    st = QPainterPathStroker()
    st.setWidth(width)
    st.setCapStyle(Qt.PenCapStyle.FlatCap)
    st.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    stroke = st.createStroke(path)
    return stroke.simplified() if simplify else stroke


def _decimated(smp, every: int = 4) -> QPainterPath:
    """The sampled path as a polyline through every *every*-th sample (and
    the last): 2 units apart at the default step, plenty for a stroke."""
    idx = list(range(0, len(smp), every))
    if idx[-1] != len(smp) - 1:
        idx.append(len(smp) - 1)
    return _polyline([smp.point(i) for i in idx])


def _union(path: QPainterPath) -> QPainterPath:
    """A hit-test shape covering every subpath of *path*: each flattened to a
    polygon, all wound the same way, filled with the winding rule. No path
    boolean: QPainterPath.simplified()/united() on a long cable could take
    minutes or lose the shape, and a hit test needs only the union."""
    out = QPainterPath()
    out.setFillRule(Qt.FillRule.WindingFill)
    for poly in path.toSubpathPolygons():
        pts = list(poly)
        if len(pts) < 3:
            continue
        area = sum(a.x() * b.y() - b.x() * a.y() for a, b in zip(pts, pts[1:] + pts[:1]))
        if area < 0:
            pts.reverse()
        out.addPolygon(QPolygonF(pts))
        out.closeSubpath()
    return out

#: How far past a cut the boolean window reaches into a piece, in diameters.
_CUT_WINDOW = 1.0
#: Overlap between a cut window and the rest of its piece. None: they abut
#: on the same sample, and in one winding fill the shared cap edges cancel
#: (an overlap would darken the rim, where antialiased edges add up).
_SEAM = 0.0


def _sub_polyline(smp, a: float, b: float, every: int = 4) -> QPainterPath:
    """The samples between arclengths *a* and *b*, decimated like
    :func:`_decimated`."""
    i0, i1 = smp.index_at(a), smp.index_at(b)
    idx = list(range(i0, i1 + 1, every))
    if not idx or idx[-1] != i1:
        idx.append(i1)
    return _polyline([smp.point(i) for i in idx])


def _signed_area(pts) -> float:
    return sum(a.x() * b.y() - b.x() * a.y() for a, b in zip(pts, pts[1:] + pts[:1]))


_STROKE_SIGN: float | None = None


def _stroke_sign() -> float:
    """Which way QPainterPathStroker winds a stroke (it is the same for
    every polyline, being one pass down each side)."""
    global _STROKE_SIGN
    if _STROKE_SIGN is None:
        probe = _polyline([QPointF(0, 0), QPointF(10, 0)])
        polys = _stroke(probe, 2.0, simplify=False).toSubpathPolygons()
        area = sum(_signed_area(list(q)) for q in polys)
        _STROKE_SIGN = 1.0 if area >= 0 else -1.0
    return _STROKE_SIGN


def _join_oriented(main: QPainterPath, extra: list[QPainterPath]) -> QPainterPath:
    """*main* (a raw stroke) plus the simple *extra* paths, wound the way
    *main* is, in one winding-filled path: they fill as their union, in one
    fill, so a shared edge cancels instead of being antialiased twice."""
    sign = _stroke_sign()
    out = QPainterPath(main)
    out.setFillRule(Qt.FillRule.WindingFill)
    for path in extra:
        for poly in path.toSubpathPolygons():
            pts = list(poly)
            if len(pts) < 3:
                continue
            if _signed_area(pts) * sign < 0:
                pts.reverse()
            out.addPolygon(QPolygonF(pts))
            out.closeSubpath()
    return out


def _add_piece(geo, smp, a: float, b: float, start_cut, end_cut,
               w: float, ow: float, spec) -> None:
    """Stroke the stretch [a, b] of the cable into *geo*'s parts. A cut
    (arclength, region) at either end is applied to a short window there
    only, which then joins the rest of the piece with matching winding."""
    win = _CUT_WINDOW * w + spec.cut_amplitude * w + ow
    lo, hi = a, b
    windows = []
    if start_cut is not None:
        lo = start_cut[0] + win
        windows.append((a, lo + _SEAM, start_cut[1]))
    if end_cut is not None:
        hi = end_cut[0] - win
        windows.append((hi - _SEAM, b, end_cut[1]))
    if hi - lo <= 4.0:
        # Too short to split: cut the whole piece (it is small).
        line = _sub_polyline(smp, a, b)
        outline, body = _stroke(line, w + ow), _stroke(line, w - ow)
        for _s0, _s1, region in windows:
            outline, body = outline.subtracted(region), body.subtracted(region)
        geo.outline_parts.append(outline)
        geo.body_parts.append(body)
        return
    line = _sub_polyline(smp, lo, hi)
    cut_lines = [(_sub_polyline(smp, s0, s1, every=1), region)
                 for s0, s1, region in windows]
    for width, parts in ((w + ow, geo.outline_parts), (w - ow, geo.body_parts)):
        extra = [_stroke(cl, width).subtracted(region) for cl, region in cut_lines]
        parts.append(_join_oriented(_stroke(line, width, simplify=False), extra))


def _union_parts(parts: list[QPainterPath]) -> QPainterPath:
    """All *parts* in one winding-filled path, for hit tests and bounds.
    Pieces never overlap, so no reorienting is needed."""
    joined = QPainterPath()
    joined.setFillRule(Qt.FillRule.WindingFill)
    for part in parts:
        joined.addPath(part)
    return joined



def _frame_transform(p: QPointF, tx: float, ty: float) -> QTransform:
    """Local frame at *p*: +x along the tangent, +y to the right of travel."""
    tr = QTransform()
    tr.translate(p.x(), p.y())
    tr.rotate(math.degrees(math.atan2(ty, tx)))
    return tr


# ---------------------------------------------------------------------------
# Breaks
# ---------------------------------------------------------------------------

def clamp_break(s: float, length: float, gap: float, margin: float) -> float:
    """Keep a break of width *gap* at least *margin* clear of both ends."""
    lo = gap / 2 + margin
    hi = length - gap / 2 - margin
    if hi < lo:
        return length / 2
    return min(max(s, lo), hi)


def _break_spans(breaks, length: float, gap: float, margin: float
                 ) -> list[tuple[float, float, float]]:
    """(start, centre, end) arclengths of each break, clamped and in order.
    Breaks that would overlap an earlier one are dropped."""
    spans = []
    for t in sorted(breaks):
        sc = clamp_break(t * length, length, gap, margin)
        a, b = sc - gap / 2, sc + gap / 2
        if spans and a < spans[-1][2] + 1e-6:
            continue
        spans.append((a, sc, b))
    return spans


def _dots(samples: PathSamples, sc: float, pitch: float) -> list[QPointF]:
    return [samples.point(samples.index_at(sc + k * pitch)) for k in (-1, 0, 1)]


# ---------------------------------------------------------------------------
# Coax
# ---------------------------------------------------------------------------

@dataclass
class CoaxGeometry:
    outline: QPainterPath = field(default_factory=QPainterPath)   # fill: outline colour
    body: QPainterPath = field(default_factory=QPainterPath)      # fill: body colour
    #: What is painted: the outline and body as separate fills, one per
    #: piece. Neighbouring pieces overlap a little, which separate opaque
    #: fills hide; one path with them all would need booleans to merge.
    outline_parts: list[QPainterPath] = field(default_factory=list)
    body_parts: list[QPainterPath] = field(default_factory=list)
    faces: list[QPainterPath] = field(default_factory=list)       # fill white, stroke outline
    backs: list[QPainterPath] = field(default_factory=list)       # open arcs: fill body, stroke outline
    #: (points from the inner end to the port, round inner end): the
    #: points follow the route round any corner near the port. The face pin starts round on
    #: the dielectric; the back lead starts square at the outline's outer
    #: edge, so no nub of it shows inside the jacket.
    leads: list[tuple[list[QPointF], bool]] = field(default_factory=list)
    dots: list[QPointF] = field(default_factory=list)
    #: Port position per end, ``None`` for a cut end.
    ports: tuple[QPointF | None, QPointF | None] = (None, None)
    shape: QPainterPath = field(default_factory=QPainterPath)


def _wave_region(spec: CoaxSpec, at: QPointF, tx: float, ty: float,
                 forward: bool) -> QPainterPath:
    """The area to remove beyond a wavy cut at *at*: ahead of the wave if
    *forward*, else behind it. Same wave and phase as gen_coax_cuts.py, so the
    two sides of a break would fit back together."""
    h = spec.diameter
    amp = spec.cut_amplitude * h
    reach = h / 2 + spec.outline_width + 1.0
    far = (1 if forward else -1) * (h + spec.cap_rx)
    pts = []
    n = 48
    for i in range(n + 1):
        v = -reach + 2 * reach * i / n             # across, + = right of travel
        u = amp * math.sin(2 * math.pi * v / h) if abs(v) <= h / 2 else 0.0
        pts.append(QPointF(u, v))
    pts += [QPointF(far, reach), QPointF(far, -reach)]
    local = _polyline(pts)
    local.closeSubpath()
    return _frame_transform(at, tx, ty).map(local)


def _ellipse(spec: CoaxSpec, at: QPointF, tx: float, ty: float,
             a0: float = 0.0, sweep: float = 360.0) -> QPainterPath:
    rect = QRectF(-spec.cap_rx, -spec.diameter / 2, 2 * spec.cap_rx, spec.diameter)
    local = QPainterPath()
    if sweep >= 360.0:
        local.addEllipse(rect)
    else:
        local.arcMoveTo(rect, a0)
        local.arcTo(rect, a0, sweep)
    return _frame_transform(at, tx, ty).map(local)


def _lead(c: QPointF, ox: float, oy: float, start: float, length: float,
          tail) -> list[QPointF]:
    """An end lead's points: from *start* out of the cap centre *c*, along
    *tail* when given, else straight out to *length*."""
    if tail is not None and len(tail) >= 2:
        pts = [QPointF(p) for p in tail]
        d = start
        while len(pts) > 2:            # keep the last segment, however short
            seg = math.hypot(pts[1].x() - pts[0].x(), pts[1].y() - pts[0].y())
            if seg > d:
                break
            d -= seg
            pts = pts[1:]
        a, b = pts[0], pts[1]
        seg = math.hypot(b.x() - a.x(), b.y() - a.y())
        f = min(d / seg, 1.0) if seg > 1e-9 else 0.0
        pts[0] = QPointF(a.x() + (b.x() - a.x()) * f, a.y() + (b.y() - a.y()) * f)
        return pts
    return [QPointF(c.x() + ox * start, c.y() + oy * start),
            QPointF(c.x() + ox * length, c.y() + oy * length)]


def coax_geometry(centre: QPainterPath, spec: CoaxSpec = PAPER_COAX, *,
                  ends: tuple[str, str] = (END_BACK, END_FACE),
                  breaks: tuple[float, ...] = (),
                  tails: tuple = (None, None),
                  step: float = SAMPLE_STEP) -> CoaxGeometry:
    """Geometry of a coax drawn along *centre*.

    *ends* is the style at the path's start and end. Swapping the ends (the
    flip key) is just reversing this tuple; the route does not change.
    *breaks* are arclength fractions of "..." breaks. *tails*, per end, is
    the route the cable was trimmed from, from the cap out to the port (or
    None): the end's lead follows it, so it meets the port even where the
    route turned a corner inside the cap's length. Without one the lead
    runs straight out of the cap.
    """
    geo = CoaxGeometry()
    smp = sample_path(centre, step)
    length = smp.length
    if length <= 1e-6:
        return geo
    # The outline is centred on the body's edge, as a stroke is in the SVG
    # drawings, so the body is exactly as tall as the end ellipses (which
    # are stroked on the same w/2): w + ow outside, w - ow of grey inside.
    w, ow = spec.diameter, spec.outline_width
    gap = spec.break_gap * w
    spans = _break_spans(breaks, length, gap, spec.cap_rx + w / 2)

    # Where the body is cut, as (arclength, region to remove): each break's
    # two wavy edges, and a cut end's wave. Worked out first, so every
    # piece knows its cuts before it is stroked.
    end_cuts: list[tuple[float, QPainterPath] | None] = [None, None]
    for end, style in enumerate(ends):
        if style != END_CUT:
            continue
        i = 0 if end == 0 else len(smp) - 1
        ox, oy = (-smp.tx[i], -smp.ty[i]) if end == 0 else (smp.tx[i], smp.ty[i])
        # Centre the wave one swing in from the end, so its crests reach
        # the end and never run past the body's flat stroke cap there.
        back = spec.cut_amplitude * spec.diameter + spec.outline_width
        sc = back if end == 0 else length - back
        j = smp.index_at(sc)
        end_cuts[end] = (sc, _wave_region(spec, smp.point(j), ox, oy, forward=True))

    # Pieces between breaks; the whole path when there are none. Each runs
    # on past a cut (the wave region trims it back) and is stroked from the
    # sampled polyline, never the arcs: Qt's simplified() could lose
    # nearly all of a stroke built from curves. No path boolean ever sees
    # a whole piece either: on a long or curved cable one took seconds and
    # could drop most of the outline. Only a short window at each cut is
    # cut with a boolean; the rest is stroked as is.
    edges = [0.0] + [v for a, _c, b in spans for v in (a, b)] + [length]
    extra = w
    for k in range(0, len(edges), 2):
        s0, s1 = edges[k], edges[k + 1]
        start_cut = end_cuts[0] if k == 0 else None
        end_cut = end_cuts[1] if k + 2 == len(edges) else None
        if k:
            j = smp.index_at(s0)
            start_cut = (s0, _wave_region(spec, smp.point(j), smp.tx[j], smp.ty[j],
                                          forward=False))
        if k + 2 < len(edges):
            j = smp.index_at(s1)
            end_cut = (s1, _wave_region(spec, smp.point(j), smp.tx[j], smp.ty[j],
                                        forward=True))
        a = max(s0 - (extra if k else 0.0), 0.0)
        b = min(s1 + (extra if k + 2 < len(edges) else 0.0), length)
        _add_piece(geo, smp, a, b, start_cut, end_cut, w, ow, spec)
    for _a, sc, _b in spans:
        geo.dots += _dots(smp, sc, spec.dot_pitch * w)
    geo.outline = _union_parts(geo.outline_parts)
    geo.body = _union_parts(geo.body_parts)

    ports: list[QPointF | None] = [None, None]
    for end, style in enumerate(ends):
        i = 0 if end == 0 else len(smp) - 1
        c = smp.point(i)
        # Outward direction at this end: back along the path at the start.
        ox, oy = (-smp.tx[i], -smp.ty[i]) if end == 0 else (smp.tx[i], smp.ty[i])
        tail = tails[end] if end < len(tails) else None
        if style == END_FACE:
            geo.faces.append(_ellipse(spec, c, ox, oy))
            lead = _lead(c, ox, oy, 0.8, spec.pin, tail)
            geo.leads.append((lead, True))
            ports[end] = lead[-1]
        elif style == END_BACK:
            # The half of the ellipse that bulges outward.
            geo.backs.append(_ellipse(spec, c, ox, oy, -90.0, 180.0))
            edge = spec.cap_rx
            start = min(edge + spec.outline_width / 2, edge + spec.back_port)
            lead = _lead(c, ox, oy, start, edge + spec.back_port, tail)
            geo.leads.append((lead, False))
            ports[end] = lead[-1]
        elif style == END_CUT:
            pass                        # cut with the pieces above
        else:
            raise ValueError(f"unknown coax end style {style!r}")
    geo.ports = (ports[0], ports[1])

    shape = QPainterPath(geo.outline)
    for f in geo.faces:
        shape.addPath(f)
    for b in geo.backs:
        closed = QPainterPath(b)
        closed.closeSubpath()
        shape.addPath(closed)
    geo.shape = _union(shape)
    return geo


def paint_coax(painter: QPainter, geo: CoaxGeometry, spec: CoaxSpec = PAPER_COAX) -> None:
    outline = QColor(spec.outline)
    body = QColor(spec.fill)
    painter.save()
    painter.setPen(Qt.PenStyle.NoPen)
    for part in geo.outline_parts or [geo.outline]:
        painter.fillPath(part, outline)
    for part in geo.body_parts or [geo.body]:
        painter.fillPath(part, body)
    edge_pen = QPen(outline, spec.outline_width, Qt.PenStyle.SolidLine,
                    Qt.PenCapStyle.FlatCap, Qt.PenJoinStyle.RoundJoin)
    for b in geo.backs:
        filled = QPainterPath(b)
        filled.closeSubpath()
        painter.fillPath(filled, body)
        painter.strokePath(b, edge_pen)
    for f in geo.faces:
        painter.fillPath(f, QColor(spec.face_fill))
        painter.strokePath(f, edge_pen)
    pin = QColor(spec.pin_color) if spec.pin_color else outline
    r = spec.lead_width / 2
    for pts, round_start in geo.leads:
        # Square at both ends, then a round cap only where one belongs: the
        # port, and the pin's start on the face.
        a, b = pts[0], pts[-1]
        painter.setPen(QPen(pin, spec.lead_width, Qt.PenStyle.SolidLine,
                            Qt.PenCapStyle.FlatCap, Qt.PenJoinStyle.RoundJoin))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPolyline(QPolygonF(pts))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(pin))
        painter.drawEllipse(b, r, r)
        if round_start:
            painter.drawEllipse(a, r, r)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QBrush(outline))
    r = spec.dot_radius * spec.diameter
    for d in geo.dots:
        painter.drawEllipse(d, r, r)
    painter.restore()


# ---------------------------------------------------------------------------
# Twisted pair
# ---------------------------------------------------------------------------

def _smoothstep(t: float) -> float:
    t = min(max(t, 0.0), 1.0)
    return t * t * (3 - 2 * t)


@dataclass
class TwistLayout:
    """Where the twist goes along a run of *length*.

    ``offset(s)`` is strand A's offset (left of travel); strand B is its
    mirror image. Crossings sit at ``tail + j * pitch``, ``j = 0..n``.
    """
    length: float
    tail: float
    n: int                       # half twists between the tails
    amplitude: float
    half_spacing: float

    @property
    def pitch(self) -> float:
        """Arclength between crossings (half the fitted period)."""
        return (self.length - 2 * self.tail) / self.n

    @property
    def k(self) -> float:
        return math.pi / self.pitch

    @property
    def end_sign(self) -> int:
        """Which side strand A arrives on at the far end (+1 left, -1 right):
        the way it is heading through the last crossing."""
        return 1 if self.n % 2 else -1

    def core(self, s: float, amp: float | None = None) -> float:
        a = self.amplitude if amp is None else amp
        return -a * math.sin(self.k * (s - self.tail))

    def crossings(self) -> list[float]:
        return [self.tail + j * self.pitch for j in range(self.n + 1)]

    def a_in_front(self, j: int) -> bool:
        """At crossing *j*, is strand A the one in front? The front strand is
        the one moving toward the left of travel (offset increasing): A's
        slope there is -a k cos(j pi), positive for odd j."""
        return j % 2 == 1

    def offset(self, s: float, amp: float | None = None) -> float:
        h = self.half_spacing
        core = self.core(s, amp)
        if s < self.length / 2:
            b = _smoothstep(s / self.tail) if self.tail > 0 else 1.0
            return h * (1 - b) + b * core
        b = _smoothstep((self.length - s) / self.tail) if self.tail > 0 else 1.0
        return self.end_sign * h * (1 - b) + b * core


def twist_layout(length: float, spec: TwistedPairSpec = PAPER_TWISTED_PAIR) -> TwistLayout:
    """Fit a whole number of half twists between the two fan-out tails.

    With a run of ``L`` between the tails, ``n = round(L / (lambda/2))`` and the
    period used is ``2L/n``, within ``1/(2n)`` of the nominal one. Short cables
    shorten their tails so at least one crossing always fits.
    """
    tail = min(spec.tail, length / 3)
    run = max(length - 2 * tail, 1e-6)
    n = max(1, round(run / (spec.period / 2)))
    return TwistLayout(length, tail, n, spec.amplitude, spec.port_half_spacing)


def tapered_amplitude(samples: PathSamples, amplitude: float) -> list[float]:
    """Per-sample amplitude, limited to ``TAPER * R`` where the bend radius R
    is small and recovering at ``TAPER_SLOPE`` per unit length either side, so
    the twist flattens through a tight bend instead of looping."""
    kap = samples.curvature()
    lim = [min(amplitude, TAPER / k) if k > 1e-9 else amplitude for k in kap]
    n = len(lim)
    for i in range(1, n):
        ds = samples.s[i] - samples.s[i - 1]
        lim[i] = min(lim[i], lim[i - 1] + TAPER_SLOPE * ds)
    for i in range(n - 2, -1, -1):
        ds = samples.s[i + 1] - samples.s[i]
        lim[i] = min(lim[i], lim[i + 1] + TAPER_SLOPE * ds)
    return lim


@dataclass
class TwistedPairGeometry:
    #: Each strand as a list of runs (polylines), broken where it passes behind.
    strands: tuple[list[list[QPointF]], list[list[QPointF]]] = ((), ())
    #: ((start A, start B), (end A, end B)); A starts on the left of travel.
    ports: tuple[tuple[QPointF, QPointF], tuple[QPointF, QPointF]] | None = None
    dots: list[QPointF] = field(default_factory=list)
    layout: TwistLayout | None = None
    shape: QPainterPath = field(default_factory=QPainterPath)


def crossing_half_gap(spec: TwistedPairSpec, amplitude: float, pitch: float) -> float:
    """Arclength cut from the strand behind, either side of a crossing:
    (strand/2 + clearance) / sin(theta), theta the angle between the strands."""
    k = math.pi / pitch
    theta = 2 * math.atan(amplitude * k)
    need = spec.strand_width / 2 + spec.clearance
    if theta < 1e-6:
        return pitch / 4
    return min(need / math.sin(theta), pitch / 4)


def twisted_pair_geometry(centre: QPainterPath,
                          spec: TwistedPairSpec = PAPER_TWISTED_PAIR, *,
                          breaks: tuple[float, ...] = (),
                          step: float = SAMPLE_STEP) -> TwistedPairGeometry:
    geo = TwistedPairGeometry(strands=([], []))
    smp = sample_path(centre, step)
    length = smp.length
    if length <= 1e-6:
        return geo
    lay = twist_layout(length, spec)
    geo.layout = lay
    amp = tapered_amplitude(smp, spec.amplitude)
    spans = _break_spans(breaks, length, spec.break_gap, lay.tail)

    # Arclength windows where each strand is hidden: behind at a crossing, or in a break.
    hidden: tuple[list[tuple[float, float]], list[tuple[float, float]]] = ([], [])
    for j, sc in enumerate(lay.crossings()):
        a_here = amp[smp.index_at(sc)]
        hg = crossing_half_gap(spec, a_here, lay.pitch)
        behind = 1 if lay.a_in_front(j) else 0
        hidden[behind].append((sc - hg, sc + hg))
    for a, _c, b in spans:
        hidden[0].append((a, b))
        hidden[1].append((a, b))

    for strand, sign in ((0, 1.0), (1, -1.0)):
        runs: list[list[QPointF]] = []
        cur: list[QPointF] = []
        for i, s in enumerate(smp.s):
            if any(a <= s <= b for a, b in hidden[strand]):
                if len(cur) > 1:
                    runs.append(cur)
                cur = []
                continue
            cur.append(smp.offset_point(i, sign * lay.offset(s, amp[i])))
        if len(cur) > 1:
            runs.append(cur)
        geo.strands[strand].extend(runs)

    h = spec.port_half_spacing
    last = len(smp) - 1
    geo.ports = (
        (smp.offset_point(0, h), smp.offset_point(0, -h)),
        (smp.offset_point(last, lay.end_sign * h), smp.offset_point(last, -lay.end_sign * h)),
    )
    for _a, sc, _b in spans:
        geo.dots += _dots(smp, sc, spec.dot_pitch)
    geo.shape = _union(_stroke(_decimated(smp), 2 * (max(spec.amplitude, h) + spec.strand_width),
                               simplify=False))
    return geo


def paint_twisted_pair(painter: QPainter, geo: TwistedPairGeometry,
                       spec: TwistedPairSpec = PAPER_TWISTED_PAIR) -> None:
    color = QColor(spec.color)
    painter.save()
    painter.setPen(QPen(color, spec.strand_width, Qt.PenStyle.SolidLine,
                        Qt.PenCapStyle.FlatCap, Qt.PenJoinStyle.RoundJoin))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    for runs in geo.strands:
        for run in runs:
            painter.drawPath(_polyline(run))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QBrush(color))
    for d in geo.dots:
        painter.drawEllipse(d, spec.dot_radius, spec.dot_radius)
    painter.restore()
