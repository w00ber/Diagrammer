"""Port kinds (modes phase 3). See src/diagrammer/modes/port_kinds.py and
docs/modes.md ("Port kinds")."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from diagrammer.modes import (
    ManifestError,
    builtin_modes,
    mode_from_data,
    parse_simple_yaml,
)
from diagrammer.modes.port_kinds import compatible, conflicts, style_key_for

VAC = {
    "id": "vactest", "name": "Vac test", "leads": "none",
    "wire_styles": {"line": {"name": "Line", "default": True},
                    "pumping": {"name": "Pumping", "width": 4}},
    "port_kinds": {
        "kf25": {"name": "KF25", "wire_style": "pumping",
                 "mates": ["kf25_clamp"]},
        "kf25_clamp": {"name": "KF25 clamp"},
        "cf275": {"name": "CF 2.75", "wire_style": "pumping"},
    },
    "presentations": {"paper": {"name": "Paper",
                                "libraries": {"VACTEST": {"lead_width": None}}}},
}


def _vac():
    return mode_from_data(VAC)


def _all():
    return (*builtin_modes(), _vac())


# --------------------------------------------------------------------------
# Manifests (no Qt)
# --------------------------------------------------------------------------

def test_kinds_are_parsed():
    m = _vac()
    assert [k.id for k in m.port_kinds] == ["kf25", "kf25_clamp", "cf275"]
    kf = m.port_kind("kf25")
    assert kf.name == "KF25" and kf.wire_style == "pumping"
    assert kf.mates == ("kf25_clamp",)
    assert m.port_kind(None) is None and m.port_kind("nope") is None


def test_which_modes_declare_kinds():
    # Phase 4: the vacuum mode is the first to declare kinds; phase 5
    # plumbing, phase 6 house electrical, then HVAC (ordered before it).
    assert [m.id for m in builtin_modes() if m.port_kinds] == [
        "vacuum", "plumbing", "hvac", "electrical"]


def test_vacuum_kinds_mate_generic_with_sized():
    from diagrammer.modes.port_kinds import compatible
    lib = "JOETEK_2pt"
    assert compatible((lib, "vac"), (lib, "kf25"))
    assert compatible((lib, "cf275"), (lib, "vac"))      # either side lists it
    assert not compatible((lib, "kf25"), (lib, "cf275"))  # adapter implied
    assert not compatible((lib, "vac"), (lib, "gas"))
    assert compatible((lib, "gas"), (lib, "vcr4"))


def test_vacuum_kinds_pick_wire_styles():
    from diagrammer.modes.port_kinds import style_key_for
    assert style_key_for("JOETEK_3pt", "vac") == "vacuum/pumping"
    assert style_key_for("JOETEK_3pt", "gas") == "vacuum/gas"


@pytest.mark.parametrize("bad", [
    {"x": {"wire_style": "nope"}},          # not one of the mode's styles
    {"has space": {}},
    {"x": {"mates": 3}},
])
def test_bad_kinds_are_refused(bad):
    with pytest.raises(ManifestError):
        mode_from_data({**VAC, "port_kinds": bad})


def test_a_mode_without_styles_is_not_checked_at_load():
    # It offers the Open mode's set, looked up later.
    m = mode_from_data({**VAC, "wire_styles": None,
                        "port_kinds": {"x": {"wire_style": "dashed"}}})
    assert m.port_kind("x").wire_style == "dashed"


def test_the_fallback_parser_reads_kinds():
    text = """
id: v
port_kinds:
  kf25:
    name: KF25
    wire_style: pumping
    mates: [kf25_clamp, kf25_hose]
presentations:
  p:
    libraries:
      V: {}
"""
    data = parse_simple_yaml(text)
    kf = mode_from_data(data).port_kind("kf25")
    assert kf.mates == ("kf25_clamp", "kf25_hose")


def test_compatible():
    modes = _all()
    a = ("VACTEST", "kf25")
    assert compatible(a, ("VACTEST", "kf25"), modes)
    assert compatible(a, ("VACTEST", "kf25_clamp"), modes)
    # Either side listing the other is enough.
    assert compatible(("VACTEST", "kf25_clamp"), a, modes)
    assert not compatible(a, ("VACTEST", "cf275"), modes)
    # Each end is read in its own mode; an undeclared kind (a user's own
    # folder) mates with the same id only.
    assert compatible(a, ("My_Parts", "kf25"), modes)
    assert not compatible(("My_Parts", "x"), ("My_Parts", "y"), modes)
    assert conflicts([a, ("VACTEST", "kf25_clamp"), ("VACTEST", "cf275")],
                     modes) == [(0, 2), (1, 2)]


def test_style_key_for():
    modes = _all()
    assert style_key_for("VACTEST", "kf25", None, modes) == "vactest/pumping"
    assert style_key_for("VACTEST", "kf25_clamp", None, modes) is None
    assert style_key_for("My_Parts", "kf25", None, modes) is None
    assert style_key_for("VACTEST", None, None, modes) is None


# --------------------------------------------------------------------------
# svglint
# --------------------------------------------------------------------------

def _svg(ports: str, width: int = 60) -> str:
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} 40">
  <defs><style>.a {{ fill: none; stroke: #000; stroke-width: 2px;
    stroke-linecap: butt; stroke-linejoin: round; }}</style></defs>
  <g id="artwork"><rect class="a" x="20" y="10" width="{width - 40}" height="20"/></g>
  <g id="leads">
    <line class="a" x1="0" y1="20" x2="20" y2="20"/>
    <line class="a" x1="{width - 20}" y1="20" x2="{width}" y2="20"/>
  </g>
  <g id="ports">{ports}</g>
</svg>
"""


def _ports(left: str | None, right: str | None, width: int = 60) -> str:
    def attr(k):
        return f' data-kind="{k}"' if k else ""
    return (f'<circle id="port:left"{attr(left)} cx="0" cy="20" r="3"/>'
            f'<circle id="port:right"{attr(right)} cx="{width}" cy="20" r="3"/>')


def test_svglint_flags_an_undeclared_kind(tmp_path):
    from diagrammer.svglint.checks import check_port_kinds
    from diagrammer.svglint.model import LibraryProfile
    text = _svg(_ports("kf25", "kf52"))
    declared = LibraryProfile(name="VACTEST",
                              port_kinds=frozenset({"kf25", "cf275"}))
    found = check_port_kinds(text, tmp_path / "x.svg", declared)
    assert [f.element_id for f in found] == ["port:right"]
    assert found[0].severity == "warning"
    assert "kf52" in found[0].message
    # No manifest for the library: nothing to check against.
    assert check_port_kinds(text, tmp_path / "x.svg",
                            LibraryProfile(name="Mine")) == []


def test_the_parser_reads_the_kind():
    from diagrammer.models.component_def import ComponentDef
    cdef = ComponentDef.from_svg_text(_svg(_ports("kf25", None)),
                                      path=Path("P.svg"))
    assert {p.name: p.kind for p in cdef.ports} == {"left": "kf25",
                                                     "right": None}


def test_twins_must_agree_on_kinds(tmp_path):
    from diagrammer.svglint.twins import check_twins
    for lib, kind in (("A_2pt", "kf25"), ("B_3pt", "cf275")):
        (tmp_path / lib).mkdir()
        (tmp_path / lib / "P.svg").write_text(_svg(_ports(kind, None)))
    found = [t.finding for t in check_twins(tmp_path, ("A_2pt", "B_3pt"))]
    assert [f.check_id for f in found] == ["twin-port-kinds"]
    assert "left kf25 vs cf275" in found[0].message


# --------------------------------------------------------------------------
# On the canvas (headless)
# --------------------------------------------------------------------------

@pytest.fixture
def vac_root(tmp_path):
    root = tmp_path / "libs"
    lib = root / "VACTEST" / "parts"
    lib.mkdir(parents=True)
    (lib / "PUMP.svg").write_text(_svg(_ports("kf25", "kf25")))
    (lib / "CLAMP.svg").write_text(_svg(_ports("kf25_clamp", "kf25_clamp")))
    (lib / "CF_VALVE.svg").write_text(_svg(_ports("cf275", "cf275")))
    (lib / "PLAIN.svg").write_text(_svg(_ports(None, None)))
    return root


@pytest.fixture
def d(isolate_app_settings, vac_root, monkeypatch):
    import diagrammer.modes as modes
    monkeypatch.setattr(modes, "_AVAILABLE", _all())
    from diagrammer.headless import Diagram, load_library
    lib = load_library(include_overlay=False, include_custom=False,
                       extra_roots=[vac_root])
    dg = Diagram(library=lib)
    dg.set_mode("vactest", "paper")
    for i, name in enumerate(("PUMP", "CLAMP", "CF_VALVE", "PLAIN")):
        dg.add(f"VACTEST/parts/{name}", (i * 200, 0), id=name)
    return dg


def _conn(d, wid):
    return d._items[wid]


def test_a_wire_from_a_kind_port_takes_the_kinds_style(d):
    w = _conn(d, d.connect("PUMP", "right", "CLAMP", "left"))
    assert w.wire_style == "vactest/pumping"
    assert w.line_width == 4
    # No kind at either end: the mode's default.
    w2 = _conn(d, d.connect("PLAIN", "right", "PLAIN", "left"))
    assert w2.wire_style == "vactest/line"


def test_the_target_kind_counts_when_the_source_has_none(d):
    w = _conn(d, d.connect("PLAIN", "right", "PUMP", "left"))
    assert w.wire_style == "vactest/pumping"


def test_a_named_style_wins_over_the_kind(d):
    w = _conn(d, d.connect("PUMP", "right", "CLAMP", "left", style="line"))
    assert w.wire_style == "vactest/line"


def test_mates_raise_no_warning(d):
    d.connect("PUMP", "right", "CLAMP", "left")
    assert d.warnings() == []


def test_a_mismatch_is_a_warning_not_a_refusal(d):
    wid = d.connect("PUMP", "right", "CF_VALVE", "left")
    assert wid in d._items                     # the wire is drawn
    msgs = d.warnings(wid)
    assert len(msgs) == 1
    assert "KF25 (PUMP:right) meets CF 2.75 (CF_VALVE:left)" in msgs[0]
    assert d.summary()["warnings"] == msgs


def test_a_mismatch_through_a_junction(d):
    n = d.node((500, 200))
    d.connect("PUMP", "right", n, "center")
    d.connect(n, "center", "CF_VALVE", "left")
    assert len(d.warnings()) == 1


def test_a_deliberate_wire_does_not_hide_it(d):
    wid = d.connect("PUMP", "right", "CF_VALVE", "left")
    # A style with its own width no longer marks the wire deliberate (the
    # check measures it against its style); a kept wire still warns.
    assert not _conn(d, wid).style_deliberate
    _conn(d, wid).style_deliberate = True
    assert d.warnings(wid)


def test_keep_clears_it_and_is_saved(d, tmp_path):
    from diagrammer import wirecheck
    from diagrammer.wirecheck.scene import apply_fix, snapshot
    wid = d.connect("PUMP", "right", "CF_VALVE", "left")
    snap = snapshot(d.scene)
    f = next(f for f in wirecheck.check(snap)
             if f.check_id == "port-kinds-differ")
    (keep,) = f.fixes
    assert wirecheck.verified(snap, f, keep)
    apply_fix(d.scene, keep)
    assert _conn(d, wid).kinds_ok and d.warnings() == []
    # Show rejected brings it back.
    assert "port-kinds-differ" in [
        r.check_id for r in wirecheck.rejected(snapshot(d.scene))]
    path = d.save(tmp_path / "k.dgm")
    saved = json.loads(path.read_text())
    assert any(c.get("kinds_ok") for c in saved["connections"])
    d.load(path)
    assert d.warnings() == []


def test_an_old_file_has_no_kinds_ok(d, tmp_path):
    d.connect("PUMP", "right", "CLAMP", "left")
    saved = json.loads(d.save(tmp_path / "k.dgm").read_text())
    assert not any("kinds_ok" in c for c in saved["connections"])


def test_the_canvas_notice_sees_it(d):
    from diagrammer.wirecheck.scene import disagreements_at
    d.connect("PUMP", "right", "CF_VALVE", "left")
    ports = (d._port("PUMP", "right"), d._port("CF_VALVE", "left"))
    found = disagreements_at(d.scene, ports)
    assert [f.check_id for f in found] == ["port-kinds-differ"]


def test_describe_and_modes_report_kinds(d):
    ports = {p["name"]: p for p in d.describe("VACTEST/parts/PUMP")["ports"]}
    assert ports["left"]["kind"] == "kf25"
    assert ports["left"]["kind_name"] == "KF25"
    assert ports["left"]["wire_style"] == "pumping"
    assert "kind" not in d.describe("VACTEST/parts/PLAIN")["ports"][0]
    vac = next(m for m in d.modes() if m["id"] == "vactest")
    assert vac["port_kinds"][0] == {"id": "kf25", "name": "KF25",
                                    "wire_style": "pumping",
                                    "mates": ["kf25_clamp"]}
    comp = next(c for c in d.summary()["components"] if c["id"] == "PUMP")
    assert comp["ports"]["left"]["kind"] == "kf25"
