"""Routable cables on the canvas: placement, ends, swap, breaks, save/load.

The geometry itself is covered by ``test_cable_render.py``; these tests are
about the cable as a scene object built on the wire (``ConnectionItem``) and
junction (``JunctionItem``) items.
"""

from __future__ import annotations

import itertools
import math

import pytest
from PySide6.QtCore import QPointF

from diagrammer.canvas.scene import DiagramScene
from diagrammer.io.serializer import DiagramSerializer
from diagrammer.items import cable_render as cr
from diagrammer.items.cable_item import (
    COAX,
    TWISTED_PAIR,
    CableEndItem,
    CableItem,
    default_radius,
    swap_cable_ends,
    trim_polyline,
)
from diagrammer.items.connection_item import ConnectionItem
from diagrammer.items.junction_item import JunctionItem

COAX_KEY = "PAPER_2pt/circuits/µwave/coax and twp/CABLE_COAX"
TWP_KEY = "PAPER_2pt/circuits/µwave/coax and twp/CABLE_TWP"


def _close(p: QPointF, q: QPointF, tol: float = 1e-6) -> bool:
    return math.hypot(p.x() - q.x(), p.y() - q.y()) < tol


def _cables(scene):
    return [i for i in scene.items() if getattr(i, "is_cable", False)]


def _ends(scene):
    return [i for i in scene.items() if getattr(i, "is_cable_end", False)]


@pytest.fixture
def lib_scene(library):
    return DiagramScene(library=library)


def _drop(scene, key, pos=None):
    scene.place_component(scene.library.get(key), pos or QPointF(0, 0))
    (cable,) = _cables(scene)
    return cable


def _wire(scene, src, tgt):
    conn = ConnectionItem(src, tgt)
    scene.addItem(conn)
    scene.register_connection(conn)
    return conn


class TestLibraryEntry:
    def test_entries_parse_as_cables(self, library):
        for key, kind in ((COAX_KEY, COAX), (TWP_KEY, TWISTED_PAIR)):
            d = library.get(key)
            assert d is not None, key
            assert d.cable_kind == kind
            assert d.cable_spec == "paper"
            assert [p.name for p in d.ports] == ["start", "end"]

    @pytest.mark.parametrize("folder,spec_key", [
        ("PAPER_2pt/circuits/µwave/coax and twp/", "paper"),
        ("SLIDES_3pt/circuits/µwave/coax and twp/", "slides"),
        ("CRYO_WIRING_6pt/µwave/coax/", "lab"),
    ])
    def test_every_presentation_has_both_cables(self, library, folder, spec_key):
        from diagrammer.items.cable_item import SPECS
        for name, kind in (("CABLE_COAX", COAX), ("CABLE_TWP", TWISTED_PAIR)):
            d = library.get(folder + name)
            assert d is not None, folder + name
            assert (d.cable_kind, d.cable_spec) == (kind, spec_key)
            assert (kind, spec_key) in SPECS

    def test_slides_drop_uses_the_slides_spec(self, lib_scene):
        lib_scene.place_component(lib_scene.library.get(
            "SLIDES_3pt/circuits/µwave/coax and twp/CABLE_COAX"), QPointF(0, 0))
        (cable,) = _cables(lib_scene)
        assert cable.spec is cr.SLIDES_COAX

    def test_drop_builds_cable_in_one_undo_step(self, lib_scene):
        cable = _drop(lib_scene, COAX_KEY, QPointF(100, 100))
        assert isinstance(cable, CableItem)
        assert len(_ends(lib_scene)) == 2
        # The ends land on the symbol's ports: the first on the origin + port.
        assert _close(cable.source_end.pos(), QPointF(110, 120))
        assert _close(cable.target_end.pos(), QPointF(230, 120))
        assert lib_scene.undo_stack.count() == 1
        lib_scene.undo_stack.undo()
        assert not _cables(lib_scene) and not _ends(lib_scene)
        lib_scene.undo_stack.redo()
        assert len(_cables(lib_scene)) == 1 and len(_ends(lib_scene)) == 2

    def test_new_cable_takes_saved_default_radius(self, lib_scene):
        from diagrammer.panels.settings_dialog import app_settings
        assert default_radius(COAX, "paper") == cr.PAPER_COAX.default_radius
        app_settings.cable_bend_radius = {"coax/paper": 12.0}
        assert _drop(lib_scene, COAX_KEY).corner_radius == 12.0


class TestEnds:
    def test_coax_pin_sits_on_the_anchor(self, lib_scene):
        cable = _drop(lib_scene, COAX_KEY)
        for end in (cable.source_end, cable.target_end):
            (pin,) = end.attach_ports
            assert pin.port_name == "pin"
            assert _close(pin.scene_center(), end.port.scene_center())

    def test_pair_ports_straddle_the_end(self, lib_scene):
        cable = _drop(lib_scene, TWP_KEY)
        end = cable.target_end
        a, b = (p.scene_center() for p in end.attach_ports)
        c = end.port.scene_center()
        half = cr.PAPER_TWISTED_PAIR.port_half_spacing
        # Square to the (horizontal) cable, centred on the end.
        assert abs(a.x() - c.x()) < 1e-6 and abs(b.x() - c.x()) < 1e-6
        assert sorted([a.y() - c.y(), b.y() - c.y()]) == pytest.approx([-half, half])

    def test_moving_an_end_carries_its_wire(self, lib_scene):
        cable = _drop(lib_scene, COAX_KEY)
        j = JunctionItem()
        j.setPos(QPointF(300, 20))
        lib_scene.addItem(j)
        (pin,) = cable.target_end.attach_ports
        wire = _wire(lib_scene, pin, j.port)
        cable.target_end.setPos(QPointF(200, 100))
        cable.update_route()
        assert _close(wire._expanded[0], QPointF(200, 100))

    def test_end_is_not_a_free_wire_end(self, lib_scene):
        cable = _drop(lib_scene, COAX_KEY)
        assert not lib_scene.is_free_end(cable.source_end.port)

    def test_ends_are_never_merged(self, lib_scene):
        a = _drop(lib_scene, COAX_KEY)
        # A second cable whose source sits on the first one's target.
        lib_scene.place_component(lib_scene.library.get(COAX_KEY), QPointF(110, 0))
        assert len(_cables(lib_scene)) == 2
        lib_scene.merge_coincident_junctions()
        assert len(_ends(lib_scene)) == 4
        assert a.target_end.scene() is lib_scene

    def test_deleting_an_end_deletes_the_cable(self, lib_scene):
        cable = _drop(lib_scene, COAX_KEY)
        lib_scene.delete_items_with_dependents([cable.source_end])
        assert not _cables(lib_scene) and not _ends(lib_scene)
        lib_scene.undo_stack.undo()
        assert len(_cables(lib_scene)) == 1 and len(_ends(lib_scene)) == 2


class TestSwapAndStyles:
    def test_swap_ends_is_undoable(self, lib_scene):
        cable = _drop(lib_scene, COAX_KEY)
        assert cable.ends == (cr.END_BACK, cr.END_FACE)
        assert swap_cable_ends(lib_scene, [cable.source_end])
        assert cable.ends == (cr.END_FACE, cr.END_BACK)
        lib_scene.undo_stack.undo()
        assert cable.ends == (cr.END_BACK, cr.END_FACE)

    def test_swap_refuses_mixed_selection(self, lib_scene):
        cable = _drop(lib_scene, COAX_KEY)
        j = JunctionItem()
        lib_scene.addItem(j)
        assert not swap_cable_ends(lib_scene, [cable, j])
        assert cable.ends == (cr.END_BACK, cr.END_FACE)

    def test_bad_end_style_is_refused(self, lib_scene):
        cable = _drop(lib_scene, COAX_KEY)
        with pytest.raises(ValueError):
            cable.ends = ("face", "nope")

    def test_cut_end_starts_the_body_at_the_anchor(self, lib_scene):
        cable = _drop(lib_scene, COAX_KEY)
        before = cable.centre_path().length()
        cable.ends = (cr.END_CUT, cr.END_FACE)
        spec = cr.PAPER_COAX
        assert cable.centre_path().length() == pytest.approx(
            before + spec.cap_rx + spec.back_port, abs=1e-6)

    def test_sharp_and_round_bends(self, lib_scene):
        cable = _drop(lib_scene, COAX_KEY)
        cable.target_end.setPos(QPointF(130, 120))
        cable.update_route()
        cable.corner_radius = 0
        cable.update_route()
        sharp = cable.centre_path().length()
        cable.corner_radius = 30
        cable.update_route()
        pts = cable._expanded
        assert len(pts) >= 3  # the route bends
        route = sum(math.hypot(b.x() - a.x(), b.y() - a.y()) for a, b in itertools.pairwise(pts))
        spec = cr.PAPER_COAX
        # Sharp: the route itself, less the two end caps.
        assert sharp == pytest.approx(
            route - (spec.cap_rx + spec.back_port) - spec.pin, abs=1e-6)
        # Round: each fillet cuts its corner, (2 - pi/2) R shorter at most.
        cut = sharp - cable.centre_path().length()
        assert 0 < cut <= (len(pts) - 2) * (2 - math.pi / 2) * 30 + 1e-6


class TestBreaks:
    def test_add_and_undo_a_break(self, lib_scene):
        cable = _drop(lib_scene, COAX_KEY)
        assert not cable._geo.dots
        cable.add_break_at(QPointF(70, 20))
        assert len(cable.arrows) == 1
        assert len(cable._geo.dots) == 3
        lib_scene.undo_stack.undo()
        assert not cable.arrows and not cable._geo.dots

    def test_breaks_do_not_flip(self, lib_scene):
        cable = _drop(lib_scene, COAX_KEY)
        cable.add_break_at(QPointF(70, 20))
        n = lib_scene.undo_stack.count()
        cable._flip_arrow(0)
        assert lib_scene.undo_stack.count() == n


class TestSaveLoad:
    def test_round_trip(self, lib_scene, library, tmp_path):
        cable = _drop(lib_scene, COAX_KEY)
        cable.ends = (cr.END_FACE, cr.END_CUT)
        cable.corner_radius = 15
        cable.add_break_at(QPointF(70, 20))
        j = JunctionItem()
        j.setPos(QPointF(-60, 20))
        lib_scene.addItem(j)
        (pin,) = cable.source_end.attach_ports
        _wire(lib_scene, j.port, pin)

        pair = None
        lib_scene.place_component(library.get(TWP_KEY), QPointF(0, 100))
        pair = next(c for c in _cables(lib_scene) if c.kind == TWISTED_PAIR)

        out = tmp_path / "cables.dgm"
        DiagramSerializer.save(lib_scene, out)
        other = DiagramScene(library=library)
        DiagramSerializer.load(other, out, library)

        cables = {c.instance_id: c for c in _cables(other)}
        c2 = cables[cable.instance_id]
        assert c2.kind == COAX and c2.ends == (cr.END_FACE, cr.END_CUT)
        assert c2.corner_radius == 15
        assert len(c2.arrows) == 1
        assert isinstance(c2.source_end, CableEndItem)
        assert _close(c2.source_end.pos(), cable.source_end.pos())
        assert cables[pair.instance_id].kind == TWISTED_PAIR
        # The plain wire came back on the coax's pin.
        (pin2,) = c2.source_end.attach_ports
        wires = [w for w in other.connections_on_port(pin2) if not w.is_cable]
        assert len(wires) == 1


def test_trim_polyline_keeps_a_stub():
    pts = [QPointF(0, 0), QPointF(10, 0)]
    out = trim_polyline(pts, 8, 8)
    assert len(out) == 2
    assert out[0].x() < out[1].x()
    assert 0 < out[0].x() < 10


# ---------------------------------------------------------------------------
# In the window: F, copy/paste, the Properties panel
# ---------------------------------------------------------------------------

@pytest.fixture
def win(isolate_component_overlay, _ensure_qapp):
    from PySide6.QtWidgets import QApplication

    from diagrammer.main_window import MainWindow

    w = MainWindow()
    w.resize(1000, 700)
    w.show()
    QApplication.processEvents()
    yield w
    w._scene.undo_stack.clear()
    w.hide()
    w.deleteLater()


def _win_drop(win, key):
    win._view.place_library_component(win._library.get(key), QPointF(0, 0))
    return next(c for c in _cables(win._scene) if c.kind == (
        COAX if key == COAX_KEY else TWISTED_PAIR))


class TestInWindow:
    def test_f_swaps_ends_of_a_selected_cable(self, win):
        cable = _win_drop(win, COAX_KEY)
        win._scene.clearSelection()
        cable.setSelected(True)
        start = cable.source_end.pos()
        win._flip_selected(True)
        assert cable.ends == (cr.END_FACE, cr.END_BACK)
        assert _close(cable.source_end.pos(), start)  # swapped, not mirrored

    def test_copy_paste_keeps_a_cable(self, win):
        cable = _win_drop(win, COAX_KEY)
        cable.ends = (cr.END_FACE, cr.END_CUT)
        cable.add_break_at(QPointF(60, 20))
        win._scene.clearSelection()
        cable.setSelected(True)
        win._copy()
        win._paste()
        cables = _cables(win._scene)
        assert len(cables) == 2 and len(_ends(win._scene)) == 4
        pasted = next(c for c in cables if c is not cable)
        assert pasted.ends == (cr.END_FACE, cr.END_CUT)
        assert len(pasted.arrows) == 1
        assert not [i for i in win._scene.items() if type(i) is ConnectionItem]

    def test_properties_show_the_cable_form(self, win):
        cable = _win_drop(win, TWP_KEY)
        win._scene.clearSelection()
        cable.source_end.setSelected(True)
        cable.setSelected(True)
        panel = win._props_panel
        panel.update_for_selection(win._scene)
        assert panel._current_item is cable
        panel._adopt_cable_radius(cable)
        from diagrammer.panels.settings_dialog import app_settings
        assert app_settings.cable_bend_radius == {
            "twisted_pair/paper": cable.corner_radius}
