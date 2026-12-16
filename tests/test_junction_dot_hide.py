"""Turning off the automatic dot on one tee, leaving the rest alone."""

from __future__ import annotations

import os

import pytest
from PySide6.QtCore import QPointF

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from tests.test_wire_end_dots import (  # noqa: E402
    _add_junction,
    _connect,
    _ctrl_alt_press,
    _put_cursor,
)


@pytest.fixture
def tee(scene):
    """A view, a tee junction at (100, 0) with three wires, and a second
    tee at (100, 200) that must keep its dot."""
    from diagrammer.canvas.view import DiagramView

    view = DiagramView(scene)
    view.resize(400, 500)
    view.setSceneRect(-100, -100, 400, 400)
    tees = []
    for y in (0, 200):
        j = _add_junction(scene, 100, y)
        for x, yy in ((0, y), (200, y), (100, y + 80)):
            _connect(scene, j.port, _add_junction(scene, x, yy).port)
        tees.append(j)
    scene.update_connections()
    yield view, tees[0], tees[1]
    import shiboken6
    view.setScene(None)
    shiboken6.delete(view)


def _has_dot(j) -> bool:
    return j._should_draw_dot()


def test_tees_start_with_dots(tee):
    _view, j, other = tee
    assert _has_dot(j) and _has_dot(other)
    assert not j.hide_dot


def test_key_over_tee_toggles_only_that_dot(tee, monkeypatch):
    view, j, other = tee
    _put_cursor(monkeypatch, view, QPointF(102, 1))
    view.cycle_end_dots(1)
    assert j.hide_dot and not _has_dot(j)
    assert _has_dot(other)
    # No end marker is put on a tee
    assert j.end_marker == "none"
    view.cycle_end_dots(1)
    assert _has_dot(j)


def test_ctrl_alt_click_toggles_and_undoes(tee, scene):
    view, j, _other = tee
    _ctrl_alt_press(view, QPointF(100, 0))
    assert not _has_dot(j)
    scene.undo_stack.undo()
    assert _has_dot(j)
    scene.undo_stack.redo()
    assert not _has_dot(j)


def test_explicit_end_marker_still_draws(tee):
    _view, j, _other = tee
    j.hide_dot = True
    j.end_marker = "open"
    # The marker still has extent; only the automatic dot is off
    assert j._dot_connections() == []
    assert j._marker_extent() > 0


def test_saved_and_loaded(tee, scene, tmp_path, library):
    from diagrammer.canvas.scene import DiagramScene
    from diagrammer.io.serializer import DiagramSerializer
    from diagrammer.items.junction_item import JunctionItem

    _view, j, _other = tee
    j.hide_dot = True
    path = tmp_path / "tee.dgm"
    DiagramSerializer.save(scene, path)
    fresh = DiagramScene(library=library)
    DiagramSerializer.load(fresh, path, library=library)
    fresh.update_connections()
    by_id = {i.instance_id: i for i in fresh.items() if isinstance(i, JunctionItem)}
    assert by_id[j.instance_id].hide_dot
    assert not _has_dot(by_id[j.instance_id])
    assert sum(1 for i in by_id.values() if i.hide_dot) == 1
