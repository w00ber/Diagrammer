"""Mode manifests (phase 0 of the modes design): the loader, and that the
constants it replaced read exactly what they used to.

GUI-free. The literals below are the values that were hardcoded in
svglint/profiles.py, svglint/twins.py and tools/gen_labels.py before the
manifests took them over; a change to a manifest that moves any of them
should be a deliberate edit here too.
"""

from __future__ import annotations

import importlib.util
import os
import subprocess
import sys
from pathlib import Path

import pytest

from diagrammer import modes
from diagrammer.svglint import profiles
from diagrammer.svglint.model import LibraryProfile

REPO = Path(__file__).resolve().parent.parent


def _profile(name, display, lead, radius, linejoin="round", kinds=(),
             widths=None):
    # A mode with kinds gives each the width of its style (HVAC: ducts at
    # one weight, pipes at another); else every kind draws at the lead.
    if widths is None:
        widths = dict.fromkeys(kinds, lead) if lead is not None else {}
    return LibraryProfile(name=name, display_name=display, grid=20.0,
                          lead_width=lead, corner_radius=radius,
                          linecap="butt", linejoin=linejoin, source="builtin",
                          # phase 3: a declared library checks port kinds
                          # against its mode's (phase 4: Vacuum's).
                          port_kinds=frozenset(kinds),
                          kind_widths=tuple(sorted(widths.items())))


VACUUM_KINDS = ("vac", "gas", "kf16", "kf25", "kf40", "cf133", "cf275",
                "cf450", "iso100", "vcr4", "swg4")
PLUMBING_KINDS = ("cold", "hot", "drain", "vent", "gas", "heat_supply",
                  "heat_return", "solar")
ELECTRICAL_KINDS = ("line", "line240", "switched", "low_voltage", "data",
                    "coax", "ground")
HVAC_KINDS = ("supply_air", "return_air", "outside_air", "exhaust_air",
              "liquid", "vapor", "condensate", "gas", "control")


def _hvac_widths(pipe, duct):
    return {**dict.fromkeys(HVAC_KINDS, pipe),
            **dict.fromkeys(HVAC_KINDS[:4], duct), "vapor": 1.5 * pipe}


#: BUILTIN_PROFILES as it was hardcoded, in its order (plus port_kinds).
LEGACY_PROFILES = {
    "PAPER_2pt": _profile("PAPER_2pt", "Paper (2 pt)", 2.0, 4.0),
    "SLIDES_3pt": _profile("SLIDES_3pt", "Slides (3 pt)", 3.0, 4.0),
    "CRYO_WIRING_6pt": _profile("CRYO_WIRING_6pt", "Lab (6 pt)", 6.0, 1.9),
    # phase 4: the vacuum mode
    "JOETEK_2pt": _profile("JOETEK_2pt", "JOETEK Paper (2 pt)", 2.0, None,
                           "miter", VACUUM_KINDS),
    "JOETEK_3pt": _profile("JOETEK_3pt", "JOETEK Slides (3 pt)", 3.0, None,
                           "miter", VACUUM_KINDS),
    # phase 5: the plumbing mode
    "PLUMBING_2pt": _profile("PLUMBING_2pt", "Plumbing Paper (2 pt)", 2.0,
                             None, "miter", PLUMBING_KINDS),
    "PLUMBING_3pt": _profile("PLUMBING_3pt", "Plumbing Slides (3 pt)", 3.0,
                             None, "miter", PLUMBING_KINDS),
    # the HVAC mode: ducts and the vapor line heavier than pipes
    "HVAC_2pt": _profile("HVAC_2pt", "HVAC Paper (2 pt)", 2.0, None, "miter",
                         HVAC_KINDS, _hvac_widths(2.0, 4.0)),
    "HVAC_3pt": _profile("HVAC_3pt", "HVAC Slides (3 pt)", 3.0, None, "miter",
                         HVAC_KINDS, _hvac_widths(3.0, 6.0)),
    # phase 6: the house electrical mode
    "ELECTRICAL_2pt": _profile("ELECTRICAL_2pt", "Electrical Paper (2 pt)",
                               2.0, None, "miter", ELECTRICAL_KINDS),
    "ELECTRICAL_3pt": _profile("ELECTRICAL_3pt", "Electrical Slides (3 pt)",
                               3.0, None, "miter", ELECTRICAL_KINDS),
    # Flowchart: its own mode since 2026-12-15, leadless twins
    "FLOWCHART_2pt": _profile("FLOWCHART_2pt", "Flowchart Paper (2 pt)",
                              None, None),
    "FLOWCHART_3pt": _profile("FLOWCHART_3pt", "Flowchart Slides (3 pt)",
                              None, None),
    "FLAIR": _profile("FLAIR", "Flair", None, None),
}


def test_shipped_modes():
    got = {m.id: m for m in modes.builtin_modes()}
    assert list(got) == ["circuits", "vacuum", "plumbing",
                         "hvac", "electrical", "flowchart", "flair", "open"]
    assert got["electrical"].is_twin_set
    assert got["hvac"].is_twin_set
    assert got["vacuum"].is_twin_set
    assert got["plumbing"].is_twin_set
    assert [p.id for p in got["circuits"].presentations] == [
        "paper", "slides", "lab"]
    assert got["circuits"].is_twin_set
    # Lab (6 pt) is a presentation of Circuits, but not a twin of the others.
    lab = got["circuits"].presentations[2]
    assert lab.name == "Lab" and not lab.twin
    assert [lib.name for lib in lab.libraries] == ["CRYO_WIRING_6pt"]
    assert lab.libraries[0].display_name == "Lab (6 pt)"
    assert [p.id for p in got["circuits"].twin_presentations] == [
        "paper", "slides"]
    assert got["flair"].shared and not got["flowchart"].shared
    assert got["flowchart"].is_twin_set
    assert not got["circuits"].shared
    assert got["open"].show_all_libraries and not got["open"].libraries


def test_builtin_profiles_unchanged():
    assert profiles.BUILTIN_PROFILES == LEGACY_PROFILES
    assert list(profiles.BUILTIN_PROFILES) == list(LEGACY_PROFILES)


def test_twin_and_weight_libraries_unchanged():
    from diagrammer.svglint.twins import TWIN_LIBRARIES
    from diagrammer.wirecheck.scene import WEIGHT_LIBRARIES
    assert TWIN_LIBRARIES == {"PAPER_2pt": 2.0, "SLIDES_3pt": 3.0,
                              "JOETEK_2pt": 2.0, "JOETEK_3pt": 3.0,
                              "PLUMBING_2pt": 2.0, "PLUMBING_3pt": 3.0,
                              "HVAC_2pt": 2.0, "HVAC_3pt": 3.0,
                              "ELECTRICAL_2pt": 2.0, "ELECTRICAL_3pt": 3.0}
    assert list(TWIN_LIBRARIES) == ["PAPER_2pt", "SLIDES_3pt",
                                    "JOETEK_2pt", "JOETEK_3pt",
                                    "PLUMBING_2pt", "PLUMBING_3pt",
                                    "HVAC_2pt", "HVAC_3pt",
                                    "ELECTRICAL_2pt", "ELECTRICAL_3pt"]  # menu order
    assert WEIGHT_LIBRARIES == TWIN_LIBRARIES


def test_gen_labels_constants_unchanged():
    spec = importlib.util.spec_from_file_location(
        "gen_labels_modes_test", REPO / "tools/gen_labels.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert mod.LIBRARIES == ("PAPER_2pt", "SLIDES_3pt", "JOETEK_2pt",
                             "JOETEK_3pt", "PLUMBING_2pt", "PLUMBING_3pt",
                             "HVAC_2pt", "HVAC_3pt", "ELECTRICAL_2pt", "ELECTRICAL_3pt")
    assert mod.LABEL_SIZE == {"PAPER_2pt": 10.0, "SLIDES_3pt": 14.0,
                              "JOETEK_2pt": 10.0, "JOETEK_3pt": 14.0,
                              "PLUMBING_2pt": 10.0, "PLUMBING_3pt": 14.0,
                              "HVAC_2pt": 10.0, "HVAC_3pt": 14.0,
                              "ELECTRICAL_2pt": 10.0, "ELECTRICAL_3pt": 14.0}
    assert mod.LABEL_FONT == dict.fromkeys(mod.LIBRARIES)
    assert mod.PORT_SIZES == {"PAPER_2pt": (24.0, 16.0),
                              "SLIDES_3pt": (26.0, 18.0)}


@pytest.mark.parametrize("path", sorted(modes.BUILTIN_DIR.glob("*.yaml")),
                         ids=lambda p: p.name)
def test_fallback_parser_agrees_with_pyyaml(path):
    """Without PyYAML (a bare python3 in the pre-commit hook) the manifests
    must read the same."""
    yaml = pytest.importorskip("yaml")
    text = path.read_text(encoding="utf-8")
    assert modes.parse_simple_yaml(text, str(path)) == yaml.safe_load(text)


def test_svglint_without_pyyaml_or_pyside6(tmp_path):
    script = (
        "import sys\n"
        "class Block:\n"
        "    def find_spec(self, name, path=None, target=None):\n"
        "        top = name.split('.')[0]\n"
        "        if top in ('PySide6', 'yaml'):\n"
        "            raise ImportError(top + ' is blocked for this test')\n"
        "        return None\n"
        "sys.meta_path.insert(0, Block())\n"
        f"sys.path.insert(0, {str(REPO / 'src')!r})\n"
        "from diagrammer.svglint import profiles, twins\n"
        "assert 'yaml' not in sys.modules\n"
        "print(sorted(profiles.BUILTIN_PROFILES), dict(twins.TWIN_LIBRARIES))\n"
    )
    # A HOME of its own: TWIN_LIBRARIES now counts the user's twin sets.
    env = {**os.environ, "HOME": str(tmp_path), "USERPROFILE": str(tmp_path)}
    out = subprocess.run([sys.executable, "-c", script],
                         capture_output=True, text=True, env=env)
    assert out.returncode == 0, out.stderr
    assert ("['CRYO_WIRING_6pt', 'ELECTRICAL_2pt', 'ELECTRICAL_3pt', "
            "'FLAIR', 'FLOWCHART_2pt', 'FLOWCHART_3pt', 'HVAC_2pt', "
            "'HVAC_3pt', 'JOETEK_2pt', 'JOETEK_3pt', "
            "'PAPER_2pt', 'PLUMBING_2pt', 'PLUMBING_3pt', 'SLIDES_3pt'] "
            "{'PAPER_2pt': 2.0, 'SLIDES_3pt': 3.0, "
            "'JOETEK_2pt': 2.0, 'JOETEK_3pt': 3.0, 'PLUMBING_2pt': 2.0, "
            "'PLUMBING_3pt': 3.0, 'HVAC_2pt': 2.0, 'HVAC_3pt': 3.0, "
            "'ELECTRICAL_2pt': 2.0, "
            "'ELECTRICAL_3pt': 3.0}") in out.stdout


@pytest.mark.parametrize("text, message", [
    ("id: x\n- a\n", "block lists"),
    ("id: x\nid: y\n", "duplicate key"),
    ("id: x\n  name: y\n", "bad indentation"),
    ("id x\n", "expected 'key: value'"),
])
def test_fallback_parser_refuses_what_it_cannot_read(text, message):
    with pytest.raises(modes.ManifestError, match=message):
        modes.parse_simple_yaml(text)


@pytest.mark.parametrize("data, message", [
    ({"presentations": {"a": {}}}, "id"),
    ({"id": "x"}, "no presentations"),
    ({"id": "x", "presentations": {"a": {"libraries": {"L": {"lead_width": "two"}}}}},
     "lead_width"),
    ({"id": "x", "presentations": {"a": {"libraries": {"L": {"grid": 0}}}}},
     "grid"),
    ({"id": "x", "leads": "maybe", "presentations": {"a": {}}}, "leads"),
    ({"id": "x", "presentations": {"a": {"labels": {"size": 10, "port_sizes": [1]}}}},
     "port_sizes"),
])
def test_bad_manifest_is_refused(data, message):
    with pytest.raises(modes.ManifestError, match=message):
        modes.mode_from_data(data)


def test_unknown_keys_are_ignored():
    """A manifest written for a later phase still loads in this one."""
    mode = modes.mode_from_data({
        "id": "vacuum", "wire_styles": {"hv": {"width": 2}},
        "presentations": {"paper": {"libraries": {"V": {"lead_width": None}},
                                    "scale": {"width": 1.0}}},
    })
    assert mode.libraries[0].name == "V"


_USER_CIRCUITS = """\
id: circuits
name: My circuits
order: 5
presentations:
  paper:
    libraries:
      MY_PAPER:
        lead_width: 1.5
  slides:
    libraries:
      MY_SLIDES:
        lead_width: 2.5
"""


def test_user_overlay_replaces_by_id_and_skips_broken(tmp_path, caplog):
    (tmp_path / "circuits.yaml").write_text(_USER_CIRCUITS, encoding="utf-8")
    (tmp_path / "broken.yaml").write_text("id: [\n", encoding="utf-8")
    got = modes.load_modes(tmp_path)
    assert [m.id for m in got][:2] == ["circuits", "vacuum"]
    circuits = got[0]
    assert circuits.origin == "user" and circuits.name == "My circuits"
    assert modes.twin_libraries(got) == {"MY_PAPER": 1.5, "MY_SLIDES": 2.5,
                                         "JOETEK_2pt": 2.0, "JOETEK_3pt": 3.0,
                                         "PLUMBING_2pt": 2.0,
                                         "PLUMBING_3pt": 3.0,
                                         "HVAC_2pt": 2.0, "HVAC_3pt": 3.0,
                                         "ELECTRICAL_2pt": 2.0,
                                         "ELECTRICAL_3pt": 3.0}
    assert "broken.yaml" in caplog.text
    # Phase 0: the app's constants read the shipped manifests only.
    assert modes.twin_libraries() == {"PAPER_2pt": 2.0, "SLIDES_3pt": 3.0,
                                      "JOETEK_2pt": 2.0, "JOETEK_3pt": 3.0,
                                      "PLUMBING_2pt": 2.0, "PLUMBING_3pt": 3.0,
                              "HVAC_2pt": 2.0, "HVAC_3pt": 3.0,
                              "ELECTRICAL_2pt": 2.0, "ELECTRICAL_3pt": 3.0}


def test_twin_partners_stay_inside_one_set():
    assert modes.twin_partners("PAPER_2pt") == {"PAPER_2pt": 2.0,
                                                "SLIDES_3pt": 3.0}
    assert modes.twin_partners("joetek_3pt") == {"JOETEK_2pt": 2.0,
                                                 "JOETEK_3pt": 3.0}
    assert modes.twin_partners("CRYO_WIRING_6pt") == {}


def test_load_modes_without_user_folder(tmp_path):
    assert modes.load_modes(tmp_path / "absent") == modes.builtin_modes()


def test_duplicate_library_first_mode_wins(caplog):
    a = modes.mode_from_data({"id": "a", "order": 1, "presentations": {
        "p": {"libraries": {"L": {"lead_width": 2}}}}})
    b = modes.mode_from_data({"id": "b", "order": 2, "presentations": {
        "p": {"libraries": {"L": {"lead_width": 3}}}}})
    assert modes.library_profiles([a, b])["L"].lead_width == 2.0
    assert "declared by modes" in caplog.text


def test_mode_of_library_is_case_insensitive():
    assert modes.mode_of_library("flair").id == "flair"
    assert modes.mode_of_library("SLIDES_3pt").id == "circuits"
    assert modes.mode_of_library("NOPE") is None


def test_mcp_instructions_list_libraries_from_manifests():
    pytest.importorskip("mcp")
    from diagrammer import mcp_server
    guide = mcp_server._library_guide()
    assert ("Pick ONE per diagram: Circuits: PAPER_2pt (papers), SLIDES_3pt "
            "(talks), CRYO_WIRING_6pt (fridge and lab wiring); Vacuum: "
            "JOETEK_2pt (papers), JOETEK_3pt (talks); Plumbing: PLUMBING_2pt "
            "(papers), PLUMBING_3pt (talks); HVAC: HVAC_2pt (papers), HVAC_3pt "
            "(talks); House electrical: ELECTRICAL_2pt "
            "(papers), ELECTRICAL_3pt (talks); Flowchart: FLOWCHART_2pt "
            "(papers), FLOWCHART_3pt (talks).") in guide
    # Shared libraries are spelled as their folders, the way keys are.
    assert "flair/ (photon arrows" in guide
    assert "FLAIR" not in guide
    assert "Pick ONE per diagram" in " ".join(mcp_server.INSTRUCTIONS.split())
