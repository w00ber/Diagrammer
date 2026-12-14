"""Tests for dots on a part's lead ends: the same No / Filled / Open marker a
free wire end carries, set from the right-click Lead End submenu, the D key
or Ctrl+Alt+click, drawn in the lead's colour, undoable, and saved."""

from __future__ import annotations

import os

import pytest
from PySide6.QtCore import QEvent, QPointF, Qt
from PySide6.QtGui import QColor, QImage, QPainter

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

PAPER_RES = "PAPER_2pt/circuits/LCR/RES1"
SLIDES_RES = "SLIDES_3pt/circuits/LCR/RES1"


@pytest.fixture
def placed(library):
    """A view and a scene with one resistor at (0, 0)."""
    from diagrammer.canvas.scene import DiagramScene
    from diagrammer.canvas.view import DiagramView
    from diagrammer.items.component_item import ComponentItem

    scene = DiagramScene(library=library)
    view = DiagramView(scene)
    view.resize(600, 400)
    view.setSceneRect(-200, -200, 600, 400)
    cdef = library.get(PAPER_RES)
    assert cdef is not None and len(cdef.ports) >= 2
    res = ComponentItem(cdef)
    scene.addItem(res)
    yield scene, view, res
    import shiboken6
    view.setScene(None)
    shiboken6.delete(view)


def _first_port(res):
    return res.ports[0]


class TestState:
    def test_default_is_none(self, placed):
        _scene, _view, res = placed
        assert res.lead_end_markers == {}
        assert res.lead_end_marker(_first_port(res).port_name) == "none"

    def test_unknown_ports_and_markers_are_dropped(self, placed):
        _scene, _view, res = placed
        name = _first_port(res).port_name
        res.lead_end_markers = {name: "filled", "nope": "open",
                                res.ports[1].port_name: "bogus"}
        assert res.lead_end_markers == {name: "filled"}

    def test_getter_returns_a_copy(self, placed):
        _scene, _view, res = placed
        res.lead_end_markers["x"] = "filled"
        assert res.lead_end_markers == {}

    def test_dot_widens_bounding_rect_when_needed(self, placed):
        _scene, _view, res = placed
        port = _first_port(res)
        res.lead_end_markers = {port.port_name: "open"}
        assert res.boundingRect().contains(port.pos() + QPointF(4.5, 4.5))


class TestMenuAndKeys:
    def test_set_is_one_undo_step(self, placed):
        scene, view, res = placed
        port = _first_port(res)
        view._set_end_marker(port, "filled")
        assert res.lead_end_marker(port.port_name) == "filled"
        view._set_end_marker(port, "open")
        scene.undo_stack.undo()
        assert res.lead_end_marker(port.port_name) == "filled"
        scene.undo_stack.undo()
        assert res.lead_end_markers == {}

    def test_lead_end_found_near_port_only(self, placed):
        _scene, view, res = placed
        port = _first_port(res)
        tip = port.scene_center()
        assert view._lead_end_at(tip + QPointF(2, 1)) is port
        assert view._lead_end_at(tip + QPointF(200, 200)) is None

    def test_cycle_order(self, placed):
        _scene, view, res = placed
        port = _first_port(res)
        seen = []
        for _ in range(3):
            view._cycle_end_dots([port], 1)
            seen.append(res.lead_end_marker(port.port_name))
        assert seen == ["filled", "open", "none"]

    def test_d_key_targets_hovered_lead_end(self, placed, monkeypatch):
        _scene, view, res = placed
        port = _first_port(res)
        monkeypatch.setattr(view, "_cursor_scene_pos",
                            lambda: port.scene_center())
        view.cycle_end_dots(-1)
        assert res.lead_end_marker(port.port_name) == "open"

    def test_ctrl_alt_click_cycles_lead_end(self, placed):
        from PySide6.QtGui import QMouseEvent

        _scene, view, res = placed
        port = _first_port(res)
        vp = QPointF(view.mapFromScene(port.scene_center()))
        view.mousePressEvent(QMouseEvent(
            QEvent.Type.MouseButtonPress, vp, view.viewport().mapToGlobal(vp),
            Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.AltModifier,
        ))
        assert res.lead_end_marker(port.port_name) == "filled"


class TestAppearance:
    def _pixel_at_port(self, res, port) -> QColor:
        rect = res.boundingRect()
        img = QImage(int(rect.width()) + 2, int(rect.height()) + 2,
                     QImage.Format.Format_ARGB32)
        img.fill(Qt.GlobalColor.transparent)
        p = QPainter(img)
        p.translate(-rect.left(), -rect.top())
        res._paint_lead_end_markers(p)
        p.end()
        pt = port.pos() - rect.topLeft()
        return img.pixelColor(int(pt.x()), int(pt.y()))

    def test_filled_dot_paints_lead_colour(self, placed):
        _scene, _view, res = placed
        port = _first_port(res)
        res.lead_end_markers = {port.port_name: "filled"}
        color, _w = res._lead_end_style(port)
        assert self._pixel_at_port(res, port).rgb() == color.rgb()

    def test_dot_follows_wire_colour(self, placed):
        from diagrammer.commands.connect_command import CreateConnectionCommand
        from diagrammer.items.junction_item import JunctionItem

        scene, _view, res = placed
        port = _first_port(res)
        if not getattr(port.port_def, "lead_paths", ()):
            pytest.skip("part has no lead ending at its first port")
        j = JunctionItem()
        j.setPos(port.scene_center() + QPointF(-100, 0))
        scene.addItem(j)
        cmd = CreateConnectionCommand(scene, j.port, port)
        scene.undo_stack.push(cmd)
        cmd.connection.line_color = QColor("#cc2200")
        scene.update_connections()
        res.refresh_lead_shortening()
        res.lead_end_markers = {port.port_name: "filled"}
        color, _w = res._lead_end_style(port)
        assert color.name() == "#cc2200"


class TestPersistence:
    def test_save_load_roundtrip(self, placed, library, tmp_path):
        import json

        from diagrammer.canvas.scene import DiagramScene
        from diagrammer.io.serializer import DiagramSerializer
        from diagrammer.items.component_item import ComponentItem

        scene, _view, res = placed
        name = _first_port(res).port_name
        res.lead_end_markers = {name: "open"}
        path = tmp_path / "dots.dgm"
        DiagramSerializer.save(scene, path)
        saved = json.loads(path.read_text())
        assert saved["components"][0]["lead_end_markers"] == {name: "open"}

        other = DiagramScene(library=library)
        DiagramSerializer.load(other, path, library=library)
        comps = [i for i in other.items() if isinstance(i, ComponentItem)]
        assert len(comps) == 1
        assert comps[0].lead_end_markers == {name: "open"}

    def test_no_field_without_dots(self, placed, tmp_path):
        import json

        from diagrammer.io.serializer import DiagramSerializer

        scene, _view, _res = placed
        path = tmp_path / "plain.dgm"
        DiagramSerializer.save(scene, path)
        assert "lead_end_markers" not in json.loads(
            path.read_text())["components"][0]

    def test_swap_to_twin_keeps_dots(self, placed, library):
        from diagrammer.commands.swap_command import SwapComponentCommand

        scene, _view, res = placed
        twin = library.get(SLIDES_RES)
        assert twin is not None
        name = _first_port(res).port_name
        res.lead_end_markers = {name: "filled"}
        cmd = SwapComponentCommand(scene, res, twin)
        assert cmd.ok
        scene.undo_stack.push(cmd)
        assert cmd._new.lead_end_markers == {name: "filled"}
