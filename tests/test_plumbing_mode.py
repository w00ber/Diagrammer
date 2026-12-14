"""The plumbing mode (modes phase 5): the PLUMBING library, its port kinds
(cold, hot, drain, vent, gas) and wire styles, and a third twin set."""

from __future__ import annotations

import pytest

from diagrammer.headless import Diagram, load_library

P2, P3 = "PLUMBING_2pt/", "PLUMBING_3pt/"


@pytest.fixture(scope="module")
def lib():
    return load_library(include_overlay=False, include_custom=False)


@pytest.fixture
def d(lib):
    out = Diagram(lib)
    out.set_mode("plumbing", "paper")
    return out


def test_kinds_pick_the_wire_style(d):
    d.add(P2 + "equipment/water_heater", at=(0, 0), anchor="cold", id="WH")
    d.add(P2 + "fixtures/lavatory", at=(200, 200), anchor="hot", id="LAV")
    d.add(P2 + "fittings/cleanout", at=(100, 400), anchor="drain", id="CO")
    d.add(P2 + "fittings/vent_terminal", at=(300, 400), anchor="vent", id="VTR")
    d.add(P2 + "equipment/gas_meter", at=(-200, 60), anchor="out", id="GM")
    n = d.node((220, 300))
    hot = d.connect("WH", "hot", "LAV", "hot")
    cold = d.connect("WH", "cold", "LAV", "cold")
    waste = d.connect("LAV", "drain", "CO", "drain")
    vent = d.connect("VTR", "vent", "CO", "drain")    # a vent mates a drain
    gas = d.connect("GM", "out", "WH", "gas")
    relief = d.connect("WH", "relief", n, "center")
    w = d._items
    assert [w[x].wire_style for x in (hot, cold, waste, vent, gas, relief)] == [
        "plumbing/hot", "plumbing/cold", "plumbing/waste", "plumbing/vent",
        "plumbing/gas", "plumbing/waste"]
    assert {w[x].line_width for x in (hot, cold, waste, vent, gas)} == {2.0}
    assert all(w[x].corner_radius == 0 for x in (hot, cold, gas))
    assert w[hot].line_color.name() == "#c62828"
    assert w[cold].line_color.name() == "#1f5fbf"
    assert d.warnings() == []


def test_hot_into_a_cold_port_warns(d):
    d.add(P2 + "equipment/water_heater", at=(0, 0), anchor="cold", id="WH")
    d.add(P2 + "fixtures/toilet", at=(200, 200), anchor="cold", id="WC")
    d.connect("WH", "hot", "WC", "cold")
    (msg,) = d.warnings()
    assert msg.startswith("Hot water (water_heater:hot) meets Cold water "
                          "(toilet:cold)")


def test_parts_without_a_kind_take_the_default_pipe(d):
    d.add(P2 + "valves/ball_valve", at=(0, 0), anchor="in", id="A")
    d.add(P2 + "valves/check_valve", at=(80, 0), anchor="in", id="B")
    w = d.connect("A", "out", "B", "in")
    assert d._items[w].wire_style == "plumbing/pipe"
    assert d._items[w].line_width == 2.0


def test_slides_widths(lib):
    d = Diagram(lib)
    d.set_mode("plumbing", "slides")
    d.add(P3 + "valves/gate_valve", at=(0, 0), anchor="in", id="A")
    d.add(P3 + "fixtures/kitchen_sink", at=(100, 100), anchor="cold", id="KS")
    w = d.connect("A", "out", "KS", "cold")
    assert d._items[w].wire_style == "plumbing/cold"
    assert d._items[w].line_width == 3.0


def test_twins_swap_inside_their_own_set(lib):
    from diagrammer.wirecheck.scene import twin_key
    assert twin_key(lib, P2 + "fixtures/toilet") == P3 + "fixtures/toilet"
    # gate_valve exists in JOETEK too: it still pairs within Plumbing.
    assert twin_key(lib, P3 + "valves/gate_valve") == P2 + "valves/gate_valve"
    assert twin_key(lib, "JOETEK_2pt/valves/gate_valve") == \
        "JOETEK_3pt/valves/gate_valve"


def test_shipped_twins_are_clean():
    from pathlib import Path

    from diagrammer.svglint.twins import check_twins
    root = Path(__file__).resolve().parent.parent / "src/diagrammer/components"
    assert check_twins(root, ("PLUMBING_2pt", "PLUMBING_3pt")) == []
