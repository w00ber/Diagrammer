"""The house electrical mode (modes phase 6): the ELECTRICAL library, its
port kinds (line, line240, switched, low_voltage, data, coax, ground) and
wire styles, and a fourth twin set."""

from __future__ import annotations

import pytest

from diagrammer.headless import Diagram, load_library

E2, E3 = "ELECTRICAL_2pt/", "ELECTRICAL_3pt/"


@pytest.fixture(scope="module")
def lib():
    return load_library(include_overlay=False, include_custom=False)


@pytest.fixture
def d(lib):
    out = Diagram(lib)
    out.set_mode("electrical", "paper")
    return out


def test_a_circuit_takes_its_styles_from_the_kinds(d):
    d.add(E2 + "service/breaker_1p", at=(0, 0), anchor="line", id="B1")
    d.add(E2 + "service/breaker_2p", at=(0, 100), anchor="line", id="B2")
    d.add(E2 + "receptacles/receptacle", at=(100, 0), anchor="line", id="R")
    d.add(E2 + "switches/switch", at=(200, 0), anchor="line", id="S")
    d.add(E2 + "lights/ceiling_light", at=(300, 0), anchor="line", id="L1")
    d.add(E2 + "lights/recessed_light", at=(400, 0), anchor="line", id="L2")
    d.add(E2 + "equipment/range", at=(100, 100), anchor="line", id="RG")
    d.add(E2 + "low_voltage/transformer", at=(100, 200), anchor="line", id="T")
    d.add(E2 + "low_voltage/thermostat", at=(300, 200), anchor="line", id="TS")
    d.add(E2 + "service/ground_rod", at=(0, 300), anchor="ground", id="GR")
    n = d.node((-60, 300))
    feed = d.connect("B1", "load", "R", "line")
    on = d.connect("R", "load", "S", "line")
    leg = d.connect("S", "load", "L1", "line")      # kindless -> switched
    chain = d.connect("L1", "load", "L2", "line")
    big = d.connect("B2", "load", "RG", "line")
    lv = d.connect("T", "load", "TS", "line")
    gnd = d.connect(n, "center", "GR", "ground")
    w = d._items
    assert [w[x].wire_style for x in (feed, on, leg, chain, big, lv, gnd)] == [
        "electrical/circuit", "electrical/circuit", "electrical/switch_leg",
        "electrical/switch_leg", "electrical/c240", "electrical/low_voltage",
        "electrical/ground"]
    assert {w[x].line_width for x in (feed, leg, big, lv, gnd)} == {2.0}
    assert w[big].line_color.name() == "#c62828"
    assert w[leg].dash == (4.0, 2.0)     # a switch leg is dashed
    assert d.warnings() == []


def test_a_light_wired_always_on_is_fine(d):
    # switched mates line: a light fed straight from an outlet's load.
    d.add(E2 + "receptacles/receptacle", at=(0, 0), anchor="line", id="R")
    d.add(E2 + "lights/wall_light", at=(100, 0), anchor="line", id="L")
    w = d.connect("R", "load", "L", "line")
    assert d._items[w].wire_style == "electrical/circuit"
    assert d.warnings() == []


def test_120_into_a_240_outlet_warns(d):
    d.add(E2 + "service/breaker_1p", at=(0, 0), anchor="line", id="B")
    d.add(E2 + "receptacles/receptacle_240", at=(100, 0), anchor="line", id="R")
    d.connect("B", "load", "R", "line")
    (msg,) = d.warnings()
    assert msg.startswith("120 V (breaker_1p:load) meets 240 V "
                          "(receptacle_240:line)")


def test_mains_into_low_voltage_warns(d):
    d.add(E2 + "receptacles/receptacle", at=(0, 0), anchor="line", id="R")
    d.add(E2 + "low_voltage/doorbell", at=(100, 0), anchor="line", id="DB")
    d.connect("R", "load", "DB", "line")
    assert len(d.warnings()) == 1


def test_kindless_parts_take_the_default_circuit(d):
    d.add(E2 + "service/main_breaker", at=(0, 0), anchor="line", id="MB")
    d.add(E2 + "equipment/junction_box", at=(0, 100), anchor="top", id="J")
    w = d.connect("MB", "load", "J", "top")
    assert d._items[w].wire_style == "electrical/circuit"
    assert d._items[w].line_width == 2.0


def test_slides_widths(lib):
    d = Diagram(lib)
    d.set_mode("electrical", "slides")
    d.add(E3 + "service/breaker_2p", at=(0, 0), anchor="line", id="B")
    d.add(E3 + "equipment/dryer", at=(100, 0), anchor="line", id="D")
    w = d.connect("B", "load", "D", "line")
    assert d._items[w].wire_style == "electrical/c240"
    assert d._items[w].line_width == 3.0


def test_twins_swap_inside_their_own_set(lib):
    from diagrammer.wirecheck.scene import twin_key
    assert twin_key(lib, E2 + "lights/ceiling_fan") == E3 + "lights/ceiling_fan"
    # water_heater and dishwasher are in PLUMBING too: each pairs in its mode.
    assert twin_key(lib, E3 + "equipment/water_heater") == \
        E2 + "equipment/water_heater"
    assert twin_key(lib, "PLUMBING_2pt/fixtures/dishwasher") == \
        "PLUMBING_3pt/fixtures/dishwasher"


def test_shipped_twins_are_clean():
    from pathlib import Path

    from diagrammer.svglint.twins import check_twins
    root = Path(__file__).resolve().parent.parent / "src/diagrammer/components"
    assert check_twins(root, ("ELECTRICAL_2pt", "ELECTRICAL_3pt")) == []


def test_breakers_get_circuit_and_rating_slots():
    from pathlib import Path
    root = Path(__file__).resolve().parent.parent / "src/diagrammer/components"
    text = (root / E2 / "service/breaker_1p.svg").read_text()
    assert 'id="label:name"' in text and ">1<" in text and ">20 A<" in text
    # A stem shared with PLUMBING keeps the electrical default, not "50 gal".
    wh = (root / E2 / "equipment/water_heater.svg").read_text()
    assert "50 gal" not in wh and 'id="label:name"' in wh
