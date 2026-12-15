"""The Direct Select tool (A): wire segments you can select, move and delete.

The geometry (``translate_segments``, ``surviving_runs``, ...) is tested on
plain point lists; the scene edits on junction-ended wires through a view;
the tool wiring (key, chip, Delete, Esc) on a MainWindow.
"""

from __future__ import annotations

import pytest
from PySide6.QtCore import QPointF, QRectF

from diagrammer.canvas.segment_select import (
    SegmentsReshape,
    delete_selected_segments,
    indices_on_spans,
    run_span,
    selected_segment_indices,
    straight_run,
    surviving_runs,
    tidy_route,
    translate_segments,
)
from diagrammer.commands.connect_command import CreateConnectionCommand
from diagrammer.items.connection_item import ConnectionItem
from diagrammer.items.junction_item import JunctionItem


def P(x, y):  # noqa: N802
    return QPointF(x, y)


def _xy(points):
    return [(round(p.x(), 3), round(p.y(), 3)) for p in points]


# A Z: (0,0) -> (200,0) -> (200,200) -> (400,200); segments 0 (h), 1 (v), 2 (h)
ZED = [P(0, 0), P(200, 0), P(200, 200), P(400, 200)]


# ---------------------------------------------------------------- geometry


class TestTranslateSegments:
    def test_middle_segment_slides_and_neighbours_stretch(self):
        out = translate_segments(ZED, {1}, P(40, 0))
        assert _xy(out) == [(0, 0), (240, 0), (240, 200), (400, 200)]

    def test_neighbours_gain_a_corner_to_stay_orthogonal(self):
        # Two parallel runs moved up together: the vertical between them
        # is unselected and both its ends move, so it just translates.
        out = translate_segments(ZED, {0, 2}, P(0, -40))
        for a, b in zip(out, out[1:]):
            assert a.x() == b.x() or a.y() == b.y()
        assert _xy(out) == [(0, 0), (0, -40), (200, -40), (200, 160),
                            (400, 160), (400, 200)]

    def test_a_segment_pinned_to_a_part_jogs_at_the_pinned_end(self):
        out = translate_segments(ZED, {0}, P(0, -40))
        assert _xy(out) == [(0, 0), (0, -40), (200, -40), (200, 200), (400, 200)]

    def test_a_free_end_moves_with_its_segment(self):
        out = translate_segments(ZED, {0}, P(0, -40), first_fixed=False)
        assert _xy(out) == [(0, -40), (200, -40), (200, 200), (400, 200)]

    def test_ends_on_parts_never_move(self):
        out = translate_segments(ZED, {0, 1, 2}, P(20, 20))
        assert _xy(out)[0] == (0, 0) and _xy(out)[-1] == (400, 200)

    def test_every_result_is_orthogonal(self):
        for sel in ({0}, {1}, {2}, {0, 1}, {1, 2}, {0, 2}):
            for d in (P(20, 0), P(0, 20), P(-40, 60)):
                out = translate_segments(ZED, sel, d)
                for a, b in zip(out, out[1:]):
                    assert abs(a.x() - b.x()) < 1e-9 or abs(a.y() - b.y()) < 1e-9, (sel, d)


def test_tidy_route_drops_straight_points_and_spurs():
    pts = [P(0, 0), P(100, 0), P(200, 0), P(200, 50), P(200, 20), P(300, 20)]
    assert _xy(tidy_route(pts)) == [(0, 0), (200, 0), (200, 20), (300, 20)]


def test_surviving_runs():
    assert surviving_runs(3, {1}) == [[0], [2]]
    assert surviving_runs(3, {0, 1, 2}) == []
    assert surviving_runs(3, set()) == [[0, 1, 2]]
    # A closed route wraps the run past the last segment.
    assert surviving_runs(4, {1}, closed=True) == [[2, 3, 0]]


def test_a_straight_run_is_one_selection():
    pts = [P(0, 0), P(100, 0), P(200, 0), P(200, 100)]
    assert straight_run(pts, 1) == (0, 1)
    assert _xy(run_span(pts, 0)) == [(0, 0), (200, 0)]
    assert indices_on_spans(pts, [run_span(pts, 0)]) == {0, 1}


# ---------------------------------------------------------------- scene


@pytest.fixture
def view(scene):
    from diagrammer.canvas.view import DiagramView
    v = DiagramView(scene)
    yield v
    import shiboken6
    v.setScene(None)
    shiboken6.delete(v)


def _junction(scene, x, y) -> JunctionItem:
    j = JunctionItem()
    j.setPos(QPointF(x, y))
    scene.addItem(j)
    return j


def _zed_wire(scene) -> ConnectionItem:
    a = _junction(scene, 0, 0)
    b = _junction(scene, 400, 200)
    cmd = CreateConnectionCommand(scene, a.port, b.port)
    scene.undo_stack.push(cmd)
    w = cmd.connection
    w.vertices = [P(0, 0), P(200, 0), P(200, 200), P(400, 200)]
    w.update_route()
    assert _xy(w.all_points()) == _xy(ZED)
    return w


def _select(w, *segments):
    pts = w.all_points()
    w._selected_segment_spans = [run_span(pts, i) for i in segments]


def _wires(scene):
    return [i for i in scene.items() if isinstance(i, ConnectionItem)]


def _junctions(scene):
    return [i for i in scene.items() if isinstance(i, JunctionItem)]


class TestDelete:
    def test_deleting_the_middle_splits_the_wire_with_free_ends(self, scene, view):
        w = _zed_wire(scene)
        _select(w, 1)
        assert delete_selected_segments(scene)
        wires = _wires(scene)
        assert w.scene() is None and len(wires) == 2
        routes = sorted(_xy(c.all_points()) for c in wires)
        assert routes == [[(0, 0), (200, 0)], [(200, 200), (400, 200)]]
        # Two original ends plus a new free end at each side of the gap.
        assert sorted((j.pos().x(), j.pos().y()) for j in _junctions(scene)) == [
            (0, 0), (200, 0), (200, 200), (400, 200)]

    def test_one_undo_restores_the_wire(self, scene, view):
        w = _zed_wire(scene)
        depth = scene.undo_stack.count()
        _select(w, 1)
        delete_selected_segments(scene)
        assert scene.undo_stack.count() == depth + 1
        scene.undo_stack.undo()
        assert _wires(scene) == [w]
        assert _xy(w.all_points()) == _xy(ZED)
        assert len(_junctions(scene)) == 2
        scene.undo_stack.redo()
        assert len(_wires(scene)) == 2

    def test_deleting_every_segment_removes_wire_and_its_free_ends(self, scene, view):
        w = _zed_wire(scene)
        _select(w, 0, 1, 2)
        delete_selected_segments(scene)
        assert _wires(scene) == [] and _junctions(scene) == []

    def test_deleting_an_end_segment_drops_the_stranded_end(self, scene, view):
        w = _zed_wire(scene)
        _select(w, 0)
        delete_selected_segments(scene)
        (piece,) = _wires(scene)
        assert _xy(piece.all_points()) == [(200, 0), (200, 200), (400, 200)]
        assert sorted((j.pos().x(), j.pos().y()) for j in _junctions(scene)) == [
            (200, 0), (400, 200)]

    def test_pieces_keep_the_wire_style(self, scene, view):
        w = _zed_wire(scene)
        w.line_width = 5.0
        _select(w, 1)
        delete_selected_segments(scene)
        assert all(c.line_width == 5.0 for c in _wires(scene))

    def test_nothing_selected_is_a_no_op(self, scene, view):
        _zed_wire(scene)
        depth = scene.undo_stack.count()
        assert delete_selected_segments(scene) is False
        assert scene.undo_stack.count() == depth


class TestMove:
    def _drag(self, scene, wires, delta):
        from diagrammer.canvas.closure import Closure
        from diagrammer.canvas.drag import DragSession
        s = DragSession(scene, Closure(), reshape=SegmentsReshape(wires))
        s.move_to(delta)
        return s

    def test_moving_a_segment_is_one_undo_entry(self, scene, view):
        w = _zed_wire(scene)
        _select(w, 1)
        depth = scene.undo_stack.count()
        assert self._drag(scene, [w], P(40, 0)).commit("Move segments")
        assert scene.undo_stack.count() == depth + 1
        assert _xy(w.all_points()) == [(0, 0), (240, 0), (240, 200), (400, 200)]
        scene.undo_stack.undo()
        assert _xy(w.all_points()) == _xy(ZED)

    def test_the_moved_segment_stays_selected(self, scene, view):
        w = _zed_wire(scene)
        _select(w, 1)
        self._drag(scene, [w], P(40, 0)).commit("Move segments")
        pts = w.all_points()
        assert [_xy(w.segment_endpoints(i)) for i in selected_segment_indices(w)] == [
            [(240, 0), (240, 200)]]
        assert len(pts) == 4

    def test_a_free_end_on_a_selected_segment_moves(self, scene, view):
        w = _zed_wire(scene)
        _select(w, 0)
        src = w.source_port.component
        self._drag(scene, [w], P(0, -40)).commit("Move segments")
        assert (src.pos().x(), src.pos().y()) == (0, -40)
        scene.undo_stack.undo()
        assert (src.pos().x(), src.pos().y()) == (0, 0)

    def test_segments_on_two_wires_move_together(self, scene, view):
        w1 = _zed_wire(scene)
        a = _junction(scene, 0, 400)
        b = _junction(scene, 400, 400)
        cmd = CreateConnectionCommand(scene, a.port, b.port)
        scene.undo_stack.push(cmd)
        w2 = cmd.connection
        _select(w1, 1)
        _select(w2, 0)
        depth = scene.undo_stack.count()
        self._drag(scene, [w1, w2], P(0, 40)).commit("Move segments")
        assert scene.undo_stack.count() == depth + 1
        assert _xy(w2.all_points()) == [(0, 440), (400, 440)]


class TestViewGestures:
    def test_box_select_takes_touched_segments(self, scene, view):
        w = _zed_wire(scene)
        view.direct_select = True
        from PySide6.QtWidgets import QGraphicsRectItem
        view._direct_box_start = P(150, 50)
        view._direct_box_item = QGraphicsRectItem(QRectF(P(150, 50), P(250, 150)))
        scene.addItem(view._direct_box_item)
        view._direct_release_event(None)
        assert selected_segment_indices(w) == {1}
        assert view._direct_box_item is None

    def test_leaving_the_tool_clears_the_segment_selection(self, scene, view):
        w = _zed_wire(scene)
        view.direct_select = True
        _select(w, 1)
        view._enter_select_mode()
        assert not view.direct_select
        assert selected_segment_indices(w) == set()

    def test_hit_finds_the_nearest_segment(self, scene, view):
        w = _zed_wire(scene)
        assert view._direct_hit(P(203, 100)) == (w, 1)
        assert view._direct_hit(P(100, 100)) is None

    def test_arrow_keys_nudge_selected_segments(self, scene, view):
        from PySide6.QtCore import Qt
        w = _zed_wire(scene)
        view.direct_select = True
        _select(w, 1)
        assert view._nudge_direct_segments(Qt.Key.Key_Right)
        assert _xy(w.all_points())[1][0] > 200


# ---------------------------------------------------------------- the tool


@pytest.fixture
def win(isolate_app_settings):
    from diagrammer.main_window import MainWindow
    w = MainWindow()
    yield w
    w.hide()
    w.deleteLater()


def test_a_is_direct_select_and_zoom_all_keeps_ctrl_0():
    from PySide6.QtGui import QKeySequence
    from diagrammer.shortcuts import get_shortcut
    assert get_shortcut("routing.direct_select").key_sequence == QKeySequence("A")
    assert get_shortcut("view.fit_all").key_sequence.isEmpty()
    assert get_shortcut("view.fit_all2").key_sequence == QKeySequence("Ctrl+0")


def test_tool_chip_and_menu_follow_direct_select(win):
    from diagrammer.canvas.tool_indicator import DIRECT, SELECT
    win._direct_select_act.setChecked(True)
    assert win._view.direct_select
    assert win._tool_indicator.tool == DIRECT
    assert win._tool_indicator.text() == "Direct Select"
    win._view._enter_select_mode()
    assert win._tool_indicator.tool == SELECT
    assert not win._direct_select_act.isChecked()


def test_wiring_tool_turns_direct_select_off(win):
    from diagrammer.canvas.tool_indicator import WIRING
    win._direct_select_act.setChecked(True)
    win._trace_mode_act.setChecked(True)
    assert not win._view.direct_select
    assert not win._direct_select_act.isChecked()
    assert win._tool_indicator.tool == WIRING


def test_delete_with_direct_select_deletes_segments_not_wires(win):
    scene = win._scene
    w = _zed_wire(scene)
    win._direct_select_act.setChecked(True)
    _select(w, 1)
    win._delete_selected()
    assert len(_wires(scene)) == 2
