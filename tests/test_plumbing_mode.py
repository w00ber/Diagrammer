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


# --- the wiring check measures a styled wire against its style ------------

def _findings(d):
    from diagrammer import wirecheck
    from diagrammer.wirecheck.scene import snapshot
    snap = snapshot(d.scene)
    return snap, wirecheck.check(snap)


def test_styled_wires_are_clean_and_not_deliberate(d):
    """A Cold water wire is blue and its leads black: that is its style, not
    a fault. It used to be marked deliberate when drawn, which hid every
    Plumbing and Vacuum wire from Check Wiring."""
    d.add(P2 + "equipment/water_heater", at=(0, 0), anchor="cold", id="WH")
    d.add(P2 + "fixtures/lavatory", at=(200, 200), anchor="hot", id="LAV")
    hot = d.connect("WH", "hot", "LAV", "hot")
    cold = d.connect("WH", "cold", "LAV", "cold")
    assert not any(d._items[w].style_deliberate for w in (hot, cold))
    assert _findings(d)[1] == []


def test_a_resized_styled_wire_is_flagged_and_fixed(d):
    from diagrammer import wirecheck
    from diagrammer.wirecheck.scene import apply_fix
    d.add(P2 + "equipment/water_heater", at=(0, 0), anchor="cold", id="WH")
    d.add(P2 + "fixtures/toilet", at=(200, 200), anchor="cold", id="WC")
    w = d.connect("WH", "cold", "WC", "cold")
    d._items[w].line_width = 0.5
    snap, (f,) = _findings(d)
    assert f.check_id == "wire-width"
    assert f.message == "wire is 0.5 pt; its style (Cold water) is 2 pt"
    (fix,) = f.fixes
    assert wirecheck.verified(snap, f, fix)
    apply_fix(d.scene, fix)
    assert d._items[w].line_width == 2.0 and _findings(d)[1] == []


def test_a_recoloured_styled_wire_is_flagged(d):
    from PySide6.QtGui import QColor
    d.add(P2 + "valves/gate_valve", at=(0, 0), anchor="in", id="A")
    d.add(P2 + "fixtures/kitchen_sink", at=(100, 100), anchor="cold", id="KS")
    w = d.connect("A", "out", "KS", "cold")
    d._items[w].line_color = QColor("#000000")
    (f,) = _findings(d)[1]
    assert f.check_id == "wire-color" and "Cold water" in f.message


def test_old_preset_deliberate_mark_is_dropped_on_load(d, lib, tmp_path):
    d.add(P2 + "equipment/water_heater", at=(0, 0), anchor="cold", id="WH")
    d.add(P2 + "fixtures/lavatory", at=(200, 200), anchor="hot", id="LAV")
    as_styled = d.connect("WH", "hot", "LAV", "hot")
    resized = d.connect("WH", "cold", "LAV", "cold")
    for w in (as_styled, resized):          # as a file from before the fix
        d._items[w].style_deliberate = True
    d._items[resized].line_width = 1.0
    path = d.save(tmp_path / "old.dgm")
    again = Diagram(lib)
    again.load(path)
    from diagrammer.items.connection_item import ConnectionItem
    by_width = {c.line_width: c.style_deliberate
                for c in again.scene.items() if isinstance(c, ConnectionItem)}
    # Still exactly as its style draws it: the mark was the preset's.
    # Changed since: kept, as the user may have meant it.
    assert by_width == {2.0: False, 1.0: True}


# --- a pipe between parts with no kind follows the line ------------------

def test_a_pipe_between_valves_follows_the_line(d):
    """Joe, 2026-12-14: a pipe drawn between two valves takes the style
    already on the line rather than starting as plain Pipe."""
    d.add(P2 + "equipment/water_meter", at=(0, 0), anchor="out", id="M")
    d.add(P2 + "valves/ball_valve", at=(80, 0), anchor="in", id="SV")
    d.add(P2 + "valves/pressure_reducing_valve", at=(160, 0), anchor="in",
          id="PRV")
    d.add(P2 + "valves/check_valve", at=(240, 0), anchor="in", id="CV")
    w1 = d.connect("M", "out", "SV", "in")           # the meter is cold
    w2 = d.connect("SV", "out", "PRV", "in")          # through the valve
    w3 = d.connect("PRV", "out", "CV", "in")          # and the next
    assert [d._items[w].wire_style for w in (w1, w2, w3)] == \
        ["plumbing/cold"] * 3
    assert d._items[w3].line_color.name() == "#1f5fbf"


def test_a_pipe_from_a_tee_follows_the_line(d):
    d.add(P2 + "equipment/water_heater", at=(0, 0), anchor="cold", id="WH")
    d.add(P2 + "valves/gate_valve", at=(200, 100), anchor="in", id="V")
    n = d.node((100, -60))
    d.connect("WH", "hot", n, "center")
    w = d.connect(n, "center", "V", "in")
    assert d._items[w].wire_style == "plumbing/hot"


def test_with_nothing_on_the_line_it_is_still_pipe(d):
    d.add(P2 + "valves/ball_valve", at=(0, 0), anchor="in", id="A")
    d.add(P2 + "valves/check_valve", at=(80, 0), anchor="in", id="B")
    w = d.connect("A", "out", "B", "in")
    assert d._items[w].wire_style == "plumbing/pipe"


def test_a_port_kind_still_wins_over_the_line(d):
    # The water heater's cold inlet says cold, whatever the valve carries.
    d.add(P2 + "equipment/water_heater", at=(0, 0), anchor="cold", id="WH")
    d.add(P2 + "fixtures/lavatory", at=(200, 200), anchor="hot", id="LAV")
    d.add(P2 + "valves/gate_valve", at=(-120, -60), anchor="in", id="V")
    d.connect("WH", "hot", "LAV", "hot")
    d.connect("V", "in", "LAV", "cold")               # V now on a cold line
    w = d.connect("V", "out", "WH", "cold")
    assert d._items[w].wire_style == "plumbing/cold"


def test_circuits_does_not_follow_the_line(lib):
    d = Diagram(lib)
    d.set_mode("circuits", "paper")
    key = "PAPER_2pt/circuits/LCR/RES1"
    cdef = lib.get(key)
    a, b = [p.name for p in cdef.ports][:2]
    d.add(key, at=(0, 0), id="R1")
    d.add(key, at=(200, 0), id="R2")
    d.add(key, at=(400, 0), id="R3")
    d.connect("R1", b, "R2", a, style="dashed")
    w = d.connect("R2", b, "R3", a)
    assert d._items[w].wire_style == "circuits/solid"
