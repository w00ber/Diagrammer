"""Direct Select: wire segments as things you can select, move and delete.

The Select tool treats a wire as one object; its own segment drag moves one
run at a time. The Direct Select tool (A, after Illustrator's direct
selection tool) works on *segments* instead: click one, Shift-click more,
or drag a box to take every segment it touches, then drag them together or
delete them.

A selected segment is stored on its wire as a pair of end points
(``ConnectionItem._selected_segment_spans``), not as an index into the
expanded route. Indices go stale the moment the route is rebuilt (a drag,
an undo, an endpoint that moves), while a span either still lies on the
wire or quietly stops matching. ``selected_segment_indices`` turns the
spans back into indices of the route as it stands now.

The geometry here is pure (lists of ``QPointF``) so it can be tested
without a scene; the scene edits are at the bottom and go through undo
commands like every other mutation.
"""

from __future__ import annotations

from PySide6.QtCore import QLineF, QPointF, QRectF

from diagrammer.utils.geometry import (
    closest_point_on_segment,
    point_distance,
    segment_orientation,
)

#: Scene units within which a route point counts as lying on a span.
SPAN_TOL = 0.5

Span = tuple[QPointF, QPointF]


# ---------------------------------------------------------------- geometry


def _seg_count(pts: list[QPointF], closed: bool) -> int:
    n = len(pts)
    if n < 2:
        return 0
    return n if closed else n - 1


def _seg(pts: list[QPointF], i: int) -> Span:
    return pts[i], pts[(i + 1) % len(pts)]


def _collinear(a0: QPointF, a1: QPointF, b0: QPointF, b1: QPointF) -> bool:
    """Do segments a and b lie on one straight line, end to end?"""
    oa = segment_orientation(a0, a1)
    if oa != segment_orientation(b0, b1):
        return False
    if oa == "h":
        return abs(a0.y() - b0.y()) < SPAN_TOL
    if oa == "v":
        return abs(a0.x() - b0.x()) < SPAN_TOL
    # Diagonal: same direction and b0 on a's line.
    ax, ay = a1.x() - a0.x(), a1.y() - a0.y()
    bx, by = b1.x() - b0.x(), b1.y() - b0.y()
    la = (ax * ax + ay * ay) ** 0.5
    lb = (bx * bx + by * by) ** 0.5
    if la < 1e-9 or lb < 1e-9:
        return False
    if abs(ax * by - ay * bx) / (la * lb) > 1e-3:
        return False
    # Distance of b0 from the infinite line through a.
    return abs((b0.x() - a0.x()) * ay - (b0.y() - a0.y()) * ax) / la < SPAN_TOL


def straight_run(pts: list[QPointF], i: int, closed: bool = False) -> tuple[int, int]:
    """First and last segment index of the straight run through segment *i*.

    A route can carry a bend-less point mid-run (an old waypoint, a junction
    approach), which splits one visible line into two segments. Clicking
    the line should take all of it.
    """
    n = _seg_count(pts, closed)
    first = last = i
    for _ in range(n):
        prev = first - 1
        if prev < 0:
            if not closed:
                break
            prev = n - 1
        if prev == last:
            break
        if not _collinear(*_seg(pts, first), *_seg(pts, prev)):
            break
        first = prev
    for _ in range(n):
        nxt = last + 1
        if nxt >= n:
            if not closed:
                break
            nxt = 0
        if nxt == first:
            break
        if not _collinear(*_seg(pts, last), *_seg(pts, nxt)):
            break
        last = nxt
    return first, last


def run_span(pts: list[QPointF], i: int, closed: bool = False) -> Span:
    """The two outer ends of the straight run through segment *i*."""
    first, last = straight_run(pts, i, closed)
    return QPointF(pts[first]), QPointF(_seg(pts, last)[1])


def _on_span(p: QPointF, span: Span) -> bool:
    _, d = closest_point_on_segment(p, span[0], span[1])
    return d < SPAN_TOL


def _overlaps_span(a: QPointF, b: QPointF, span: Span) -> bool:
    """Is segment a-b on *span*'s line and sharing a stretch of it?

    Overlap rather than containment: a move can leave a selected run a
    little shorter or longer than the span it was selected as (an end on
    a part stays put), and it should stay selected.
    """
    s0, s1 = span
    ux, uy = s1.x() - s0.x(), s1.y() - s0.y()
    length = (ux * ux + uy * uy) ** 0.5
    if length < 1e-9:
        return False
    ux, uy = ux / length, uy / length

    def along(p):
        return (p.x() - s0.x()) * ux + (p.y() - s0.y()) * uy

    def off(p):
        return abs((p.x() - s0.x()) * uy - (p.y() - s0.y()) * ux)

    if off(a) > SPAN_TOL or off(b) > SPAN_TOL:
        return False
    ta, tb = sorted((along(a), along(b)))
    return min(tb, length) - max(ta, 0.0) > SPAN_TOL


def indices_on_spans(
    pts: list[QPointF], spans: list[Span], closed: bool = False,
) -> set[int]:
    """Segments of the route *pts* that lie along one of *spans*."""
    out: set[int] = set()
    if not spans:
        return out
    for i in range(_seg_count(pts, closed)):
        a, b = _seg(pts, i)
        if point_distance(a, b) < 1e-6:
            continue
        for span in spans:
            if _overlaps_span(a, b, span):
                out.add(i)
                break
    return out


def segment_hits_rect(a: QPointF, b: QPointF, rect: QRectF) -> bool:
    """Does segment a-b touch *rect* (either end inside, or crossing an edge)?"""
    if rect.contains(a) or rect.contains(b):
        return True
    line = QLineF(a, b)
    corners = [rect.topLeft(), rect.topRight(), rect.bottomRight(), rect.bottomLeft()]
    for k in range(4):
        edge = QLineF(corners[k], corners[(k + 1) % 4])
        kind, _ = line.intersects(edge)
        if kind == QLineF.IntersectionType.BoundedIntersection:
            return True
    return False


def translate_segments(
    pts: list[QPointF],
    selected: set[int],
    delta: QPointF,
    *,
    closed: bool = False,
    first_fixed: bool = True,
    last_fixed: bool = True,
) -> list[QPointF]:
    """The route *pts* after moving segments *selected* by *delta*.

    Every end point of a selected segment moves by *delta*, except a wire
    end pinned to a part (*first_fixed* / *last_fixed*). An unselected
    segment caught between a moved and a still point gets one new corner
    so it stays horizontal or vertical: it keeps its own direction leaving
    the still point, then turns to meet the moved one. A *selected* segment
    pinned at one end turns at the pinned end instead, so the segment
    itself lands where it was dragged. A diagonal segment just stretches.
    """
    n = len(pts)
    if n < 2 or not selected:
        return [QPointF(p) for p in pts]
    moved = [False] * n
    for i in selected:
        if 0 <= i < _seg_count(pts, closed):
            moved[i] = True
            moved[(i + 1) % n] = True
    if not closed:
        if first_fixed:
            moved[0] = False
        if last_fixed:
            moved[-1] = False
    dx, dy = delta.x(), delta.y()
    new = [QPointF(p.x() + dx, p.y() + dy) if moved[k] else QPointF(p)
           for k, p in enumerate(pts)]

    out = [new[0]]
    for i in range(_seg_count(pts, closed)):
        a, b = i, (i + 1) % n
        if moved[a] != moved[b]:
            orient = segment_orientation(pts[a], pts[b])
            still, mover = (new[a], new[b]) if moved[b] else (new[b], new[a])
            corner = None
            if i in selected:
                # A selected segment pinned at one end (to a part) still
                # moves as asked: the jog goes at the pinned end.
                if orient == "h":
                    corner = QPointF(still.x(), mover.y())
                elif orient == "v":
                    corner = QPointF(mover.x(), still.y())
            elif orient == "h":
                corner = QPointF(mover.x(), still.y())
            elif orient == "v":
                corner = QPointF(still.x(), mover.y())
            if corner is not None:
                out.append(corner)
        if b != 0:
            out.append(new[b])
    return tidy_route(out, closed=closed)


def tidy_route(pts: list[QPointF], *, closed: bool = False) -> list[QPointF]:
    """Drop repeated points, straight-through points and the tips of
    fold-backs (a run that overshoots and doubles back is a spur no wire
    wants). The two ends of an open route always stay."""

    def dedup(seq):
        out = []
        for p in seq:
            if not out or point_distance(out[-1], p) > 1e-6:
                out.append(QPointF(p))
        if closed and len(out) > 1 and point_distance(out[0], out[-1]) < 1e-6:
            out.pop()
        return out

    out = dedup(pts)
    changed = True
    while changed and len(out) > 2:
        changed = False
        lo, hi = (0, len(out)) if closed else (1, len(out) - 1)
        for k in range(lo, hi):
            if _on_line(out[k - 1], out[k], out[(k + 1) % len(out)]):
                out.pop(k)
                out = dedup(out)
                changed = True
                break
    return out


def _on_line(p: QPointF, q: QPointF, r: QPointF) -> bool:
    """Do p, q and r lie on one line (in any order)?"""
    ux, uy = r.x() - p.x(), r.y() - p.y()
    length = (ux * ux + uy * uy) ** 0.5
    if length < 1e-9:
        # p and r coincide: q is the tip of a spike out and back.
        return True
    return abs((q.x() - p.x()) * uy - (q.y() - p.y()) * ux) / length < SPAN_TOL


def surviving_runs(
    n_segments: int, deleted: set[int], closed: bool = False,
) -> list[list[int]]:
    """Maximal runs of consecutive segment indices not in *deleted*.

    On a closed route a run may wrap past the last segment back to 0.
    """
    keep = [i not in deleted for i in range(n_segments)]
    if not any(keep):
        return []
    if all(keep):
        return [list(range(n_segments))]
    runs: list[list[int]] = []
    if closed:
        start = next(i for i in range(n_segments) if not keep[i])
        order = [(start + 1 + k) % n_segments for k in range(n_segments)]
    else:
        order = list(range(n_segments))
    cur: list[int] = []
    for i in order:
        if keep[i]:
            cur.append(i)
        elif cur:
            runs.append(cur)
            cur = []
    if cur:
        runs.append(cur)
    return runs


# ---------------------------------------------------------------- the wire


def selected_segment_indices(conn) -> set[int]:
    """Indices of *conn*'s current route that are direct-selected."""
    spans = getattr(conn, "_selected_segment_spans", None)
    if not spans:
        return set()
    return indices_on_spans(conn.all_points(), spans, conn.closed)


def wires_with_selected_segments(scene) -> list:
    from diagrammer.items.connection_item import ConnectionItem
    return [i for i in scene.items()
            if isinstance(i, ConnectionItem) and selected_segment_indices(i)]


def clear_segment_selection(scene) -> None:
    from diagrammer.items.connection_item import ConnectionItem
    for item in scene.items():
        if isinstance(item, ConnectionItem) and item._selected_segment_spans:
            item._selected_segment_spans = []
            item.update()


def _end_is_free(port) -> bool:
    from diagrammer.items.junction_item import JunctionItem
    comp = port.component if port is not None else None
    return isinstance(comp, JunctionItem)


class SegmentsReshape:
    """Several wires' routes, driven by their direct-selected segments.

    The reshaper for ``DragSession`` (see ``drag.SegmentReshape`` for the
    one-segment KiCad drag): each wire's route is recomputed from its
    snapshot with ``translate_segments``. A free end (a junction) on a
    selected segment moves with it; an end on a part stays put.
    """

    def __init__(self, conns: list) -> None:
        self.wires = list(conns)
        self._base: dict[int, list[QPointF]] = {}
        self._sel: dict[int, set[int]] = {}
        self._spans: dict[int, list[Span]] = {}
        self._junction_moves: dict[int, list] = {}
        movers: dict[int, object] = {}
        for c in self.wires:
            pts = [QPointF(p) for p in c.all_points()]
            sel = indices_on_spans(pts, c._selected_segment_spans, c.closed)
            self._base[id(c)] = pts
            self._sel[id(c)] = sel
            self._spans[id(c)] = [(QPointF(a), QPointF(b))
                                  for a, b in c._selected_segment_spans]
            moves = []
            if not c.closed and sel:
                n_seg = _seg_count(pts, False)
                if 0 in sel and _end_is_free(c.source_port):
                    moves.append((c.source_port.component, QPointF(pts[0])))
                if n_seg - 1 in sel and _end_is_free(c.target_port):
                    moves.append((c.target_port.component, QPointF(pts[-1])))
            self._junction_moves[id(c)] = moves
            for j, _ in moves:
                movers[id(j)] = j
        self.items = list(movers.values())

    def apply(self, delta: QPointF) -> None:
        dx, dy = delta.x(), delta.y()
        for c in self.wires:
            base = self._base[id(c)]
            sel = self._sel[id(c)]
            if not sel:
                continue
            for j, start in self._junction_moves[id(c)]:
                j.setPos(QPointF(start.x() + dx, start.y() + dy))
            route = translate_segments(
                base, sel, delta, closed=c.closed,
                first_fixed=not _end_is_free(c.source_port),
                last_fixed=not _end_is_free(c.target_port),
            )
            c._adopt_route(route)
            moved = [
                (QPointF(a.x() + dx, a.y() + dy), QPointF(b.x() + dx, b.y() + dy))
                for a, b in self._spans[id(c)]
            ]
            # Re-take the selection from the route as drawn, so the spans
            # stay whole straight runs after neighbours merged into them.
            now = c.all_points()
            spans: list[Span] = []
            for i in sorted(indices_on_spans(now, moved, c.closed)):
                span = run_span(now, i, c.closed)
                if not any(_on_span(span[0], s) and _on_span(span[1], s)
                           for s in spans):
                    spans.append(span)
            c._selected_segment_spans = spans or moved


# ---------------------------------------------------------------- delete


def delete_selected_segments(scene, conns: list | None = None) -> bool:
    """Delete every direct-selected segment, as one undo step.

    Each wire is replaced by the pieces that survive, in order. A piece
    keeps the wire's ends where it still reaches them; where it ends at a
    gap it gets a new free end (a junction), so it can be wired on later.
    A wire with nothing left goes, and so does any junction left holding
    no wire. Returns False when nothing was selected.
    """
    from diagrammer.commands.connect_command import (
        AddJunctionCommand,
        CreateConnectionCommand,
        SetCrossoverStyleCommand,
    )
    from diagrammer.commands.delete_command import DeleteCommand
    from diagrammer.commands.group_command import set_group_ids
    from diagrammer.items.junction_item import JunctionItem

    if conns is None:
        conns = wires_with_selected_segments(scene)
    work = []
    for c in conns:
        sel = selected_segment_indices(c)
        if sel:
            work.append((c, sel))
    if not work:
        return False

    undo = scene.undo_stack
    undo.beginMacro("Delete segments")
    try:
        old_junctions = set()
        for host, sel in work:
            pts = [QPointF(p) for p in host.all_points()]
            closed = host.closed
            n = len(pts)
            runs = surviving_runs(_seg_count(pts, closed), sel, closed)
            host_id = host.instance_id
            overrides = [
                (next(iter(key - {host_id})), dict(entry))
                for key, entry in scene._crossover_overrides.items()
                if host_id in key and len(key - {host_id}) == 1
            ]
            for port in (host.source_port, host.target_port):
                if _end_is_free(port):
                    old_junctions.add(port.component)
            arrows = host.arrows
            host._selected_segment_spans = []
            undo.push(DeleteCommand(scene, [host]))

            pieces = []
            for run in runs:
                a = run[0]
                b = (run[-1] + 1) % n
                route = [QPointF(pts[a])]
                for i in run:
                    route.append(QPointF(pts[(i + 1) % n]))
                ends = []
                for idx, p in ((a, route[0]), (b, route[-1])):
                    if not closed and idx == 0:
                        ends.append((host.source_port, False))
                    elif not closed and idx == n - 1:
                        ends.append((host.target_port, False))
                    elif closed and idx == 0:
                        ends.append((host.source_port, False))
                    else:
                        j = JunctionItem()
                        j.setPos(p)
                        layer = getattr(host, "_layer_index", None)
                        if layer is not None:
                            j._layer_index = layer
                        else:
                            scene.assign_active_layer(j)
                        undo.push(AddJunctionCommand(scene, j))
                        ends.append((j.port, True))
                (src, src_new), (tgt, tgt_new) = ends
                cmd = CreateConnectionCommand(scene, src, tgt)
                cmd._z = host.zValue()
                undo.push(cmd)
                piece = cmd.connection
                if piece is None:
                    continue
                piece.copy_style_from(host)
                piece._layer_index = getattr(host, "_layer_index", 0)
                groups = list(getattr(host, "_group_ids", []) or [])
                if groups:
                    set_group_ids(piece, groups)
                # Free ends carry a grab-handle waypoint on the junction,
                # the convention everywhere else a wire ends in space.
                wps = [QPointF(p) for p in route[1:-1]]
                if _end_is_free(src):
                    wps.insert(0, QPointF(route[0]))
                if _end_is_free(tgt):
                    wps.append(QPointF(route[-1]))
                piece.vertices = wps
                pieces.append((piece, route))

            if arrows and pieces:
                from diagrammer.utils.geometry import (
                    fraction_at_point,
                    point_at_fraction,
                )
                per: dict[int, list] = {id(p): [] for p, _ in pieces}
                for arrow in arrows:
                    spot, _ = point_at_fraction(pts, arrow.t)
                    fits = [(fraction_at_point(p.all_points(), spot), p)
                            for p, _ in pieces]
                    (t, _proj, dist), piece = min(fits, key=lambda f: f[0][2])
                    if dist < SPAN_TOL * 4:
                        arrow.t = t
                        per[id(piece)].append(arrow)
                for piece, _ in pieces:
                    if per[id(piece)]:
                        piece.arrows = per[id(piece)]

            if overrides:
                from diagrammer.items.connection_item import ConnectionItem
                by_id = {i.instance_id: i for i in scene.items()
                         if isinstance(i, ConnectionItem)}
                for other_id, entry in overrides:
                    other = by_id.get(other_id)
                    if other is None:
                        continue
                    undo.push(SetCrossoverStyleCommand(scene, host, other, entry, None))
                    for piece, _ in pieces:
                        e = dict(entry)
                        if e.get("owner") == host_id:
                            e["owner"] = piece.instance_id
                        undo.push(SetCrossoverStyleCommand(scene, piece, other, None, e))

        stranded = [j for j in old_junctions
                    if j.scene() is scene and not scene.connections_on_port(j.port)]
        if stranded:
            undo.push(DeleteCommand(scene, stranded))
    finally:
        undo.endMacro()
    scene.update_connections()
    return True
