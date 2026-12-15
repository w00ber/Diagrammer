"""The HVAC mode: the HVAC library, its port kinds (supply_air, return_air,
outside_air, exhaust_air, liquid, vapor, condensate, gas, control) and wire
styles, two lead weights in one library, and the per-kind lead-width check
that allows them."""

from __future__ import annotations

from pathlib import Path

import pytest

from diagrammer.headless import Diagram, load_library

H2, H3 = "HVAC_2pt/", "HVAC_3pt/"
ROOT = Path(__file__).resolve().parent.parent / "src/diagrammer/components"


@pytest.fixture(scope="module")
def lib():
    return load_library(include_overlay=False, include_custom=False)


@pytest.fixture
def d(lib):
    out = Diagram(lib)
    out.set_mode("hvac", "paper")
    return out


def test_a_split_system_takes_its_styles_from_the_kinds(d):
    d.add(H2 + "equipment/air_handler", at=(0, 0), anchor="supply", id="AH")
    d.add(H2 + "equipment/heat_pump", at=(300, 40), anchor="vapor", id="HP")
    d.add(H2 + "air/supply_diffuser", at=(-100, 0), anchor="in", id="SD")
    d.add(H2 + "air/return_grille", at=(-100, 200), anchor="out", id="RG")
    d.add(H2 + "condensate/condensate_trap", at=(-80, 100), anchor="in", id="T")
    d.add(H2 + "controls/thermostat", at=(-200, 100), anchor="control", id="TS")
    w = d._items
    sup = d.connect("AH", "supply", "SD", "in")
    ret = d.connect("RG", "out", "AH", "return")
    vap = d.connect("AH", "vapor", "HP", "vapor")
    liq = d.connect("AH", "liquid", "HP", "liquid")
    con = d.connect("AH", "condensate", "T", "in")
    ctl = d.connect("TS", "control", "AH", "control")
    assert [w[x].wire_style for x in (sup, ret, vap, liq, con, ctl)] == [
        "hvac/supply_air", "hvac/return_air", "hvac/vapor", "hvac/liquid",
        "hvac/condensate", "hvac/control"]
    # Ducts heavier than pipes; the vapor line heavier than the liquid.
    assert [w[x].line_width for x in (sup, ret, vap, liq, con)] == [
        4.0, 4.0, 3.0, 2.0, 2.0]
    assert w[sup].line_color.name() == "#1565c0"
    assert w[ret].dash == (3.0, 1.5)
    assert d.warnings() == []


def test_an_inline_part_follows_the_duct(d):
    d.add(H2 + "equipment/air_handler", at=(0, 0), anchor="supply", id="AH")
    d.add(H2 + "air/filter", at=(0, 200), anchor="in", rotation=-90, id="F")
    first = d.connect("F", "in", "AH", "return")
    assert d._items[first].wire_style == "hvac/return_air"
    d.add(H2 + "air/return_grille", at=(0, 340), anchor="out", id="RG")
    on = d.connect("F", "out", "RG", "out")
    assert d._items[on].wire_style == "hvac/return_air"
    assert d._items[on].line_width == 4.0


def test_outside_air_into_the_return_is_fine(d):
    d.add(H2 + "air/outdoor_intake", at=(0, 0), anchor="out", id="OA")
    d.add(H2 + "equipment/air_handler", at=(100, 0), anchor="supply", id="AH")
    d.connect("OA", "out", "AH", "return")
    assert d.warnings() == []


def test_supply_into_a_return_grille_warns(d):
    d.add(H2 + "equipment/air_handler", at=(0, 0), anchor="supply", id="AH")
    d.add(H2 + "air/return_grille", at=(-100, 0), anchor="out", id="RG")
    d.connect("AH", "supply", "RG", "out")
    (msg,) = d.warnings()
    assert msg.startswith("Supply air (air_handler:supply) meets Return air")


def test_slides_widths(lib):
    d = Diagram(lib)
    d.set_mode("hvac", "slides")
    d.add(H3 + "equipment/air_handler", at=(0, 0), anchor="supply", id="AH")
    d.add(H3 + "equipment/heat_pump", at=(300, 40), anchor="vapor", id="HP")
    d.add(H3 + "air/supply_diffuser", at=(-100, 0), anchor="in", id="SD")
    sup = d.connect("AH", "supply", "SD", "in")
    vap = d.connect("AH", "vapor", "HP", "vapor")
    liq = d.connect("AH", "liquid", "HP", "liquid")
    assert [d._items[x].line_width for x in (sup, vap, liq)] == [6.0, 4.5, 3.0]


def test_twins_and_labels():
    from diagrammer.svglint.twins import check_twins
    assert check_twins(ROOT, ("HVAC_2pt", "HVAC_3pt")) == []
    text = (ROOT / H2 / "air/supply_diffuser.svg").read_text()
    assert 'id="label:value"' in text and '>6"<' in text
    # furnace is in ELECTRICAL too: HVAC's keeps its own rating.
    assert "60 kBTU/h" in (ROOT / H2 / "equipment/furnace.svg").read_text()


# --- per-kind lead widths ---------------------------------------------------

def test_kind_lead_widths_come_from_the_presentation():
    from diagrammer.modes.port_kinds import kind_lead_widths
    paper = kind_lead_widths("HVAC_2pt")
    assert paper["supply_air"] == 4.0 and paper["vapor"] == 3.0
    assert paper["liquid"] == 2.0
    assert kind_lead_widths("HVAC_3pt")["return_air"] == 6.0
    assert kind_lead_widths("PLUMBING_2pt")["cold"] == 2.0
    assert kind_lead_widths("PAPER_2pt") is None      # Circuits: no kinds
    assert kind_lead_widths("NOT_A_LIBRARY") is None


def _lint(text, name="HVAC_2pt"):
    from diagrammer.svglint.checks import check_lead_width
    from diagrammer.svglint.profiles import BUILTIN_PROFILES
    return check_lead_width(text, Path("x.svg"), BUILTIN_PROFILES[name])


def test_shipped_hvac_leads_pass():
    for path in sorted((ROOT / "HVAC_2pt").rglob("*.svg")):
        assert _lint(path.read_text()) == [], path.name
    for path in sorted((ROOT / "HVAC_3pt").rglob("*.svg")):
        assert _lint(path.read_text(), "HVAC_3pt") == [], path.name


def test_a_lead_narrower_than_its_kind_is_an_error():
    text = (ROOT / H2 / "equipment/air_handler.svg").read_text()
    bad = text.replace('<path class="vapor" d="M80,40', '<path class="pipe" d="M80,40')
    assert bad != text
    (f,) = _lint(bad)
    assert f.check_id == "lead-width-mismatch" and "port:vapor" in f.message
    assert f.data == {"found": 2.0, "expected": 3.0}


def test_a_kindless_lead_must_be_at_one_of_the_weights():
    text = (ROOT / H2 / "air/filter.svg").read_text()
    assert _lint(text) == []                       # duct weight: allowed
    bad = text.replace("stroke-width: 4px", "stroke-width: 5px")
    (f, _g) = _lint(bad)
    assert "2, 3, 4px" in f.message


def test_other_twin_sets_check_every_lead_at_one_weight():
    # Plumbing's kinds all draw at the pipe weight: a heavier *second* lead,
    # which the first-lead-only check missed, is now caught.
    text = (ROOT / "PLUMBING_2pt/valves/gate_valve.svg").read_text()
    assert _lint(text, "PLUMBING_2pt") == []
    heavy = text.replace("  </style>", "    .heavy { stroke-width: 3px; }\n  </style>")
    i = heavy.index('<path class="pipe"', heavy.index('<g id="leads">'))
    i = heavy.index('<path class="pipe"', i + 1)
    heavy = heavy[:i] + '<path class="heavy"' + heavy[i + len('<path class="pipe"'):]
    (f,) = _lint(heavy, "PLUMBING_2pt")
    assert f.check_id == "lead-width-mismatch" and f.data["found"] == 3.0
