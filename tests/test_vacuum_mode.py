"""The vacuum mode (modes phase 4): the JOETEK library, its port kinds and
wire styles, and a second twin set beside Circuits'."""

from __future__ import annotations

import pytest

from diagrammer.headless import Diagram, load_library

J2, J3 = "JOETEK_2pt/", "JOETEK_3pt/"


@pytest.fixture(scope="module")
def lib():
    return load_library(include_overlay=False, include_custom=False)


@pytest.fixture
def d(lib):
    out = Diagram(lib)
    out.set_mode("vacuum", "paper")
    return out


def test_kinds_pick_the_wire_style_and_width(d):
    d.add(J2 + "vessels/chamber", at=(0, 0), anchor="bottom", id="MC")
    d.add(J2 + "valves/gate_valve", at=(0, 40), anchor="left", rotation=90,
          id="G")
    d.add(J2 + "pumps/cryo_pump", at=(0, 140), anchor="inlet", id="CP")
    d.add(J2 + "gas/cylinder_N2", at=(200, 200), anchor="outlet", id="N2")
    d.add(J2 + "gas/MFC", at=(200, 100), anchor="in", rotation=-90, id="M")
    w1 = d.connect("MC", "bottom", "G", "left")     # vessel: no leads
    w2 = d.connect("G", "right", "CP", "inlet")     # valve has no kind
    w3 = d.connect("N2", "outlet", "M", "in")
    wires = d._items
    assert wires[w1].wire_style == "vacuum/pumping"
    assert wires[w2].wire_style == "vacuum/pumping"
    assert wires[w3].wire_style == "vacuum/gas"
    # The presentation's width, also between lead-less vessel ports.
    assert {wires[w].line_width for w in (w1, w2, w3)} == {2.0}
    assert all(wires[w].corner_radius == 0 for w in (w1, w2, w3))
    assert d.warnings() == []


def test_gas_into_a_pumping_port_warns(d):
    d.add(J2 + "gas/cylinder_O2", at=(0, 200), anchor="outlet", id="O2")
    d.add(J2 + "pumps/ion_pump", at=(0, 100), anchor="inlet", rotation=180,
          id="IP")
    d.connect("O2", "outlet", "IP", "inlet")
    (msg,) = d.warnings()
    assert msg.startswith("Gas fitting (cylinder_O2:outlet) meets Vacuum "
                          "flange (ion_pump:inlet)")


def test_square_corner_wire_leaves_the_lead_whole(d):
    """A lead is cut back by twice the wire's corner radius so the arc can
    replace it; a wire with square corners draws no arc, so nothing is cut
    (it used to be cut by the app default, leaving a gap at the corner)."""
    d.add(J2 + "valves/valve", at=(0, 0), anchor="right", id="V")
    d.add(J2 + "pumps/turbo_pump", at=(80, 0), anchor="inlet", id="TP")
    w = d.connect("V", "right", "TP", "inlet")
    tp = d._items["TP"]
    assert d._items[w].corner_radius == 0
    tp.refresh_lead_shortening()
    assert tp._compute_lead_shortening() == {}
    d._items[w].corner_radius = 8
    assert tp._compute_lead_shortening() == {"inlet": 16}


def test_twins_swap_inside_their_own_set(lib):
    from diagrammer.wirecheck.scene import twin_key
    assert twin_key(lib, J2 + "pumps/turbo_pump") == J3 + "pumps/turbo_pump"
    assert twin_key(lib, J3 + "valves/gate_valve") == J2 + "valves/gate_valve"
    cap = "PAPER_2pt/circuits/LCR/CAP1"
    assert twin_key(lib, cap).startswith("SLIDES_3pt/")


def test_shipped_twins_are_clean():
    from pathlib import Path

    from diagrammer.svglint.twins import check_twins
    root = Path(__file__).resolve().parent.parent / "src/diagrammer/components"
    found = [f for f in check_twins(root, ("JOETEK_2pt", "JOETEK_3pt"))]
    assert found == []
    # Circuits and Vacuum are never paired with each other.
    mixed = check_twins(root, ("PAPER_2pt", "JOETEK_3pt"))
    assert all(f.finding.check_id == "no-twin" for f in mixed)
