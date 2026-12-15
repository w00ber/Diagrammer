"""Flowchart mode: the FLOWCHART_2pt / FLOWCHART_3pt twins made by
tools/gen_flowchart.py, their wire styles (curved, with an arrowhead), the
``data-approach`` port attribute, and old diagrams' ``flowchart/`` keys."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

from diagrammer.headless import Diagram, load_library
from diagrammer.models.component_def import ComponentDef

REPO = Path(__file__).resolve().parent.parent
ROOT = REPO / "src/diagrammer/components"
F2, F3 = "FLOWCHART_2pt/", "FLOWCHART_3pt/"


@pytest.fixture(scope="module")
def lib():
    return load_library(include_overlay=False, include_custom=False)


@pytest.fixture
def d(lib):
    out = Diagram(lib)
    out.set_mode("flowchart", "paper")
    return out


def _gen():
    spec = importlib.util.spec_from_file_location(
        "gen_flowchart_test", REPO / "tools/gen_flowchart.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_shipped_files_are_the_generators():
    gen = _gen()
    for library in gen.WEIGHTS:
        for rel, text in gen.build(library).items():
            path = ROOT / library / rel
            assert path.read_text(encoding="utf-8") == text, (
                f"{path} is stale: run python3 tools/gen_flowchart.py")


def test_twins_share_every_port():
    gen = _gen()
    for rel in gen.build("FLOWCHART_2pt"):
        a = ComponentDef.from_svg(ROOT / "FLOWCHART_2pt" / rel)
        b = ComponentDef.from_svg(ROOT / "FLOWCHART_3pt" / rel)
        assert (a.width, a.height) == (b.width, b.height), rel
        pa = [(p.name, p.x, p.y, p.approach_dx, p.approach_dy) for p in a.ports]
        pb = [(p.name, p.x, p.y, p.approach_dx, p.approach_dy) for p in b.ports]
        assert pa == pb, rel
        assert [lb.name for lb in a.labels] == [lb.name for lb in b.labels]


def test_every_port_has_a_direction():
    """A curved wire leaves a port square to its side, so every port must
    say which way that is (on the viewBox edge, or by data-approach)."""
    for path in sorted((ROOT / "FLOWCHART_2pt").rglob("*.svg")):
        for p in ComponentDef.from_svg(path).ports:
            assert abs(p.approach_dx) + abs(p.approach_dy) > 0, (path.name, p.name)


def test_slanted_side_port_points_out_of_the_side():
    data = ComponentDef.from_svg(ROOT / F2 / "shapes/data.svg")
    left = next(p for p in data.ports if p.name == "left")
    assert left.x > 0                              # on the slanted side
    assert (left.approach_dx, left.approach_dy) == (-1.0, 0.0)


def test_node_has_eight_compass_ports():
    node = ComponentDef.from_svg(ROOT / F2 / "graph CMT/node.svg")
    dirs = {p.name: (round(p.approach_dx, 3), round(p.approach_dy, 3))
            for p in node.ports}
    assert set(dirs) == {"n", "ne", "e", "se", "s", "sw", "w", "nw"}
    assert dirs["ne"] == (0.707, -0.707)
    assert dirs["s"] == (0.0, 1.0)


def test_a_new_wire_is_a_curved_flow_with_an_arrowhead(d):
    a = d.add(F2 + "shapes/process", at=(0, 0), id="A")
    b = d.add(F2 + "shapes/decision", at=(200, 160), id="B")
    w = d._items[d.connect(a, "right", b, "top")]
    assert w.wire_style == "flowchart/flow"
    assert (w.routing_mode, w.heads) == ("curve", "end")
    assert w.line_width == 2.0
    dashed = d._items[d.connect(a, "bottom", b, "left", style="data")]
    assert dashed.dash == (3.0, 2.0) and dashed.heads == "end"


def test_slides_wires_are_three_wide(lib):
    d = Diagram(lib)
    d.set_mode("flowchart", "slides")
    a = d.add(F3 + "shapes/process", at=(0, 0))
    b = d.add(F3 + "shapes/process", at=(0, 200))
    assert d._items[d.connect(a, "bottom", b, "top")].line_width == 3.0


def test_set_label_shows_the_title(d):
    a = d.add(F2 + "shapes/process", at=(0, 0), id="A")
    assert d.label(a, None, "Read sample") == "title"
    item = d._items[a]
    assert item.label_state("title").shown
    assert item.label_state("title").text == "Read sample"
    d.undo()
    assert not item.label_state("title").shown


def test_describe_lists_label_slots(d):
    out = d.describe(F2 + "shapes/decision")
    assert out["labels"] == [{"slot": "title", "default": "Decision?"}]


def test_old_flowchart_keys_rebind(lib):
    from diagrammer.io.retired_parts import migrate_component
    cd = {"def_key": "flowchart/terminal", "pos": [100.0, 200.0],
          "embedded_svg": "<svg/>"}
    out = migrate_component(cd, lib)
    assert out["def_key"] == "FLOWCHART_2pt/shapes/terminal"
    assert "embedded_svg" not in out
    # The old stadium was 120 x 50, the new one 120 x 40: centre kept.
    assert out["pos"] == [100.0, 205.0]
    same = {"def_key": "flowchart/process", "pos": [0.0, 0.0]}
    assert migrate_component(same, lib)["pos"] == [0.0, 0.0]


def test_svglint_rejects_an_unknown_approach(tmp_path):
    from diagrammer.svglint.checks import check_port_approach, check_port_on_edge
    from diagrammer.svglint.model import LibraryProfile
    text = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 40 40">'
            '<g id="artwork"><circle cx="20" cy="20" r="10"/></g>'
            '<g id="ports"><circle id="port:a" cx="27" cy="13" r="3" '
            'data-approach="ne"/><circle id="port:b" cx="13" cy="27" r="3" '
            'data-approach="northeast"/></g></svg>')
    prof = LibraryProfile(name="X", display_name="X", grid=20.0)
    found = check_port_approach(text, tmp_path / "x.svg", prof)
    assert [f.element_id for f in found] == ["port:b"]
    # A port with a valid direction is not "off the edge" by mistake.
    off = check_port_on_edge(text, tmp_path / "x.svg", prof)
    assert [f.element_id for f in off] == ["port:b"]
