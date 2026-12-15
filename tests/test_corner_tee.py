"""A wire started or finished at a corner join must make a true tee.

Two wires meeting at a junction draw as one rounded corner. Starting a
third wire there used to *extend* one of the two through the junction
(or merge the new wire into it), which left the other wire ending on a
junction nothing else touched: no dot, no connectivity, and the old
corner's radius still drawn where the tee should be.
"""

from __future__ import annotations

import pytest
from PySide6.QtCore import QPointF

from diagrammer.commands.connect_command import CreateConnectionCommand
from diagrammer.items.junction_item import JunctionItem


def _junction(scene, x, y):
    j = JunctionItem()
    j.setPos(QPointF(x, y))
    j.setVisible(False)
    scene.addItem(j)
    return j


def _connect(scene, port_a, port_b, vertices=()):
    cmd = CreateConnectionCommand(scene, port_a, port_b)
    scene.undo_stack.push(cmd)
    cmd.connection.vertices = [QPointF(*v) for v in vertices]
    return cmd.connection


@pytest.fixture
def view(scene):
    from diagrammer.canvas.view import DiagramView

    v = DiagramView(scene)
    yield v
    import shiboken6
    v.setScene(None)
    shiboken6.delete(v)


@pytest.fixture
def corner(scene):
    """Free end (0,0) -> corner junction (100,0) -> free end (100,100),
    as two wires, each carrying the grab-handle waypoint on the corner
    that a split at a junction leaves behind."""
    j = _junction(scene, 100, 0)
    w1 = _connect(scene, _junction(scene, 0, 0).port, j.port, [(0, 0), (100, 0)])
    w2 = _connect(scene, j.port, _junction(scene, 100, 100).port,
                  [(100, 0), (100, 100)])
    scene.update_connections()
    return j, w1, w2


def _is_rounded(conn):
    """True if the wire is painted with an approach stub, i.e. it rounds
    into the other wire at a junction instead of stopping square."""
    painted, route = conn._painted_points(), conn.all_points()
    return painted[0] != route[0] or painted[-1] != route[-1]


def _drawn_route(conn):
    return [(round(p.x(), 3), round(p.y(), 3)) for p in conn._painted_points()]


class TestCornerJoin:
    def test_two_wire_corner_is_rounded(self, scene, corner):
        # The grab-handle waypoint on the junction used to make the other
        # wire's direction zero-length, so the corner drew sharp.
        _j, w1, w2 = corner
        assert _is_rounded(w1) and _is_rounded(w2)

    def test_corner_end_is_not_a_free_end(self, scene, view, corner):
        j, _w1, _w2 = corner
        assert not scene.is_free_end(j.port)
        conn, _end, port = view._find_wire_endpoint_for_extend(QPointF(100, 0))
        assert port is None and conn is None
        assert view._shared_junction_port_at(QPointF(101, 1)) is j.port

    def test_free_end_still_extends(self, scene, view, corner):
        conn, end, port = view._find_wire_endpoint_for_extend(QPointF(0, 0))
        assert conn is corner[1] and end == "source"
        assert scene.is_free_end(port)


class TestBranchFromCorner:
    def _branch(self, scene, j, vertices=()):
        """Draw a wire from the corner junction to a new free end, the way
        a trace started on the corner does."""
        end = _junction(scene, 300, 0)
        scene.adopt_pending_junction(end)
        scene.begin_connection(j.port)
        scene._current_target_port = end.port
        scene.finish_connection_with_vertices(
            [QPointF(*v) for v in vertices], cursor_pos=QPointF(300, 0))
        scene.update_connections()
        return end

    @pytest.mark.parametrize("vertices", [(), [(200, 0)]])
    def test_makes_true_tee(self, scene, corner, vertices):
        j, w1, w2 = corner
        self._branch(scene, j, vertices)
        on_j = scene.connections_on_port(j.port)
        # All three wires end on the junction: real topology, dot shown.
        assert len(on_j) == 3
        assert w1 in on_j and w2 in on_j
        assert j.isVisible()
        # And no wire rounds into another: each stops square at the tee.
        for conn in on_j:
            assert not _is_rounded(conn)
            pts = _drawn_route(conn)
            assert (100.0, 0.0) in (pts[0], pts[-1])

    def test_undo_restores_rounded_corner(self, scene, corner):
        j, w1, w2 = corner
        self._branch(scene, j, [(200, 0)])
        scene.undo_stack.undo()
        scene.update_connections()
        assert scene.connections_on_port(j.port) == [w1, w2]
        assert _is_rounded(w1) and _is_rounded(w2)

    def test_deleting_branch_rounds_corner_again(self, scene, corner):
        from diagrammer.commands.delete_command import DeleteCommand

        j, w1, w2 = corner
        self._branch(scene, j)
        branch = next(c for c in scene.connections_on_port(j.port)
                      if c not in (w1, w2))
        scene.undo_stack.push(DeleteCommand(scene, [branch]))
        scene.update_connections()
        assert len(scene.connections_on_port(j.port)) == 2
        assert _is_rounded(w1) and _is_rounded(w2)


class TestMergeOnlyAtFreeEnd:
    def test_wire_from_free_end_still_merges(self, scene):
        # Continuing a dangling wire from its free end stays one wire.
        a, b = _junction(scene, 0, 0), _junction(scene, 100, 0)
        _connect(scene, a.port, b.port, [(0, 0), (100, 0)])
        end = _junction(scene, 100, 100)
        scene.adopt_pending_junction(end)
        scene.begin_connection(b.port)
        scene._current_target_port = end.port
        scene.finish_connection_with_vertices([QPointF(100, 50)],
                                              cursor_pos=QPointF(100, 100))
        assert scene.connections_on_port(b.port) == []
        assert len(scene.connections_on_port(end.port)) == 1

    def test_finish_near_corner_does_not_join_one_of_its_wires(self, scene, corner):
        # Ending a trace by the corner without a highlighted port used to
        # join it to whichever wire's end was nearest.
        j, w1, w2 = corner
        start = _junction(scene, 100, -100)
        scene.adopt_pending_junction(start)
        scene.begin_connection(start.port)
        joined = scene._try_join_wire_endpoint(QPointF(100, 0), start.port, [])
        assert not joined
        assert w1.scene() is scene and w2.scene() is scene
        scene._cancel_connection()


class TestTeeAtLeadEnd:
    """Two wires on one part's lead end: each used to round into the lead
    as if it were alone, drawing two fillets where a tee should be."""

    @pytest.fixture
    def parts(self, scene, library):
        from diagrammer.items.component_item import ComponentItem

        cdef = library.get("PAPER_2pt/circuits/LCR/RES1")
        if cdef is None:
            pytest.skip("RES1 not in bundled library")

        def place(x, y):
            part = ComponentItem(cdef)
            scene.addItem(part)
            offset = part.port_by_name("top").scene_center() - part.pos()
            part.setPos(QPointF(x, y) - offset)
            return part

        left, middle = place(0, 0), place(100, 0)
        right = place(200, -120)
        corner = _connect(scene, right.port_by_name("bottom"),
                          middle.port_by_name("top"), [(200, 0)])
        scene.update_connections()
        return left, middle, corner

    def test_single_wire_rounds_into_lead(self, scene, parts):
        _left, middle, corner = parts
        assert _is_rounded(corner)
        assert middle._cached_lead_shortening.get("top", 0) > 0

    def test_second_wire_makes_square_tee(self, scene, parts):
        left, middle, corner = parts
        branch = _connect(scene, left.port_by_name("top"),
                          middle.port_by_name("top"))
        scene.update_connections()
        assert _drawn_route(corner)[-1] == (100.0, 0.0)
        assert _drawn_route(branch)[-1] == (100.0, 0.0)
        # The lead reaches the tee instead of stopping short for a fillet.
        assert "top" not in middle._cached_lead_shortening

    def test_undo_brings_the_corner_back(self, scene, parts):
        left, middle, corner = parts
        _connect(scene, left.port_by_name("top"), middle.port_by_name("top"))
        scene.update_connections()
        scene.undo_stack.undo()
        scene.update_connections()
        assert _is_rounded(corner)
        assert middle._cached_lead_shortening.get("top", 0) > 0
