"""The document profile: a diagram's mode and presentation (modes phase 1,
issue #48). See src/diagrammer/modes/profile.py and docs/modes.md."""

from __future__ import annotations

import json
from collections import Counter

import pytest

from diagrammer.modes import builtin_modes, mode_from_data
from diagrammer.modes.profile import (
    OPEN_MODE,
    DocumentProfile,
    infer_profile,
    is_open,
    label,
    other_libraries,
    panel_libraries,
    resolve,
    weight_library,
)

PAPER = DocumentProfile(mode="circuits", presentation="paper")
SLIDES = DocumentProfile(mode="circuits", presentation="slides")
LAB = DocumentProfile(mode="circuits", presentation="lab")
TOPS = ["CRYO_WIRING_6pt", "PAPER_2pt", "SLIDES_3pt", "flair", "FLOWCHART_2pt",
        "FLOWCHART_3pt", "My_Parts"]
PAPER_CAP = "PAPER_2pt/circuits/LCR/CAP1"
SLIDES_CAP = "SLIDES_3pt/circuits/LCR/CAP1"


# --------------------------------------------------------------------------
# The profile itself (no Qt)
# --------------------------------------------------------------------------

def test_round_trips_through_data():
    prof = DocumentProfile(mode="circuits", presentation="paper",
                           libraries=("CRYO_WIRING_6pt",), show_other=True)
    assert DocumentProfile.from_data(prof.to_data()) == prof
    assert PAPER.to_data() == {"mode": "circuits", "presentation": "paper"}


@pytest.mark.parametrize("bad", [None, [], "circuits", {}, {"mode": ""},
                                 {"mode": 3}])
def test_rejects_what_is_not_a_profile(bad):
    assert DocumentProfile.from_data(bad) is None


def test_an_unknown_mode_is_kept_but_behaves_as_open():
    prof = DocumentProfile.from_data({"mode": "optics", "presentation": "x"})
    assert prof.mode == "optics"          # saved again as written
    assert is_open(prof)
    assert panel_libraries(prof, TOPS) is None
    assert "optics" in label(prof)


def test_a_cryo_wiring_file_opens_as_circuits_lab():
    """Cryo wiring was folded into Circuits as the Lab (6 pt) presentation."""
    prof = DocumentProfile.from_data(
        {"mode": "cryo_wiring", "presentation": "wiring",
         "libraries": ["PAPER_2pt"]})
    assert prof == LAB.with_changes(libraries=("PAPER_2pt",))
    assert label(prof) == "Circuits · Lab"


def test_an_unknown_presentation_falls_back_to_the_first():
    mode, pres = resolve(DocumentProfile(mode="circuits", presentation="poster"))
    assert (mode.id, pres.id) == ("circuits", "paper")


def test_labels():
    assert label(PAPER) == "Circuits · Paper"
    assert label(LAB) == "Circuits · Lab"
    assert label(DocumentProfile(mode=OPEN_MODE)) == "Open"
    assert label(None) == "Open"


# --------------------------------------------------------------------------
# Which libraries the panel offers
# --------------------------------------------------------------------------

def test_open_offers_everything():
    assert panel_libraries(DocumentProfile(mode=OPEN_MODE), TOPS) is None
    assert panel_libraries(None, TOPS) is None


def test_own_then_shared_then_the_users_own_folders():
    # flair is declared as FLAIR: matched case-insensitively.
    assert panel_libraries(PAPER, TOPS) == [
        "PAPER_2pt", "flair", "My_Parts"]
    assert panel_libraries(LAB, TOPS) == [
        "CRYO_WIRING_6pt", "flair", "My_Parts"]


def test_show_other_offers_only_the_matching_presentation():
    shown = panel_libraries(PAPER.with_changes(show_other=True), TOPS)
    # Below the mode's own; Flowchart (a mode of its own now) offers its
    # Paper twin like any other mode.
    assert shown[-2:] == ["CRYO_WIRING_6pt", "FLOWCHART_2pt"]
    assert "SLIDES_3pt" not in shown        # the twin is never borrowed
    # Lab is not Paper's twin, so a Paper diagram may borrow it.
    assert other_libraries(PAPER)[0] == "CRYO_WIRING_6pt"
    # No other mode has a "lab" presentation: all of them.
    assert other_libraries(LAB) == ["PAPER_2pt", "SLIDES_3pt",
                                     "JOETEK_2pt", "JOETEK_3pt",
                                     "PLUMBING_2pt", "PLUMBING_3pt",
                                     "HVAC_2pt", "HVAC_3pt",
                                     "ELECTRICAL_2pt", "ELECTRICAL_3pt",
                                     "FLOWCHART_2pt", "FLOWCHART_3pt"]


def test_borrowed_libraries_one_by_one():
    prof = LAB.with_changes(libraries=("SLIDES_3pt", "Not_On_Disk"))
    assert panel_libraries(prof, TOPS) == [
        "CRYO_WIRING_6pt", "flair", "My_Parts", "SLIDES_3pt"]


# --------------------------------------------------------------------------
# Inference for files saved before profiles
# --------------------------------------------------------------------------

def test_infers_the_library_most_parts_come_from():
    prof = infer_profile(Counter({"PAPER_2pt": 5, "CRYO_WIRING_6pt": 2,
                                  "flair": 9}))
    assert (prof.mode, prof.presentation) == ("circuits", "paper")
    # Everything else in use stays visible; shared ones need no borrowing.
    assert prof.libraries == ("CRYO_WIRING_6pt",)


def test_infers_open_without_mode_parts():
    assert infer_profile(Counter()) == DocumentProfile(mode=OPEN_MODE)
    assert infer_profile(Counter({"flair": 3, "My_Parts": 1})).mode == OPEN_MODE


def test_a_tie_goes_to_the_earlier_presentation():
    prof = infer_profile(Counter({"SLIDES_3pt": 2, "PAPER_2pt": 2}))
    assert prof.presentation == "paper"
    assert prof.libraries == ("SLIDES_3pt",)


def test_folder_case_does_not_matter_to_inference():
    assert infer_profile(Counter({"paper_2PT": 1})).presentation == "paper"


def test_weight_library_comes_from_the_presentation():
    weights = ["PAPER_2pt", "SLIDES_3pt"]
    assert weight_library(SLIDES, weights) == "SLIDES_3pt"
    assert weight_library(LAB, weights) is None      # no twins: no say
    assert weight_library(None, weights) is None


def test_user_modes_are_offered(isolate_user_modes):
    from diagrammer import modes
    isolate_user_modes.mkdir()
    (isolate_user_modes / "optics.yaml").write_text(
        "id: optics\nname: Optics\norder: 50\npresentations:\n"
        "  paper:\n    name: Paper\n    libraries:\n      LENSES: {}\n")
    assert "optics" in [m.id for m in modes.reload_modes()]
    prof = DocumentProfile(mode="optics", presentation="paper")
    assert panel_libraries(prof, TOPS + ["LENSES"])[0] == "LENSES"
    # Validation still reads the shipped manifests only.
    assert "optics" not in [m.id for m in builtin_modes()]


def test_explicit_modes_argument():
    m = mode_from_data({"id": "m", "presentations": {
        "a": {"libraries": {"L1": None}}, "b": {"libraries": {"L2": None}}}})
    prof = DocumentProfile(mode="m", presentation="b")
    assert panel_libraries(prof, ["L1", "L2"], modes=[m]) == ["L2"]


# --------------------------------------------------------------------------
# Ports: data-kind is parsed (read from phase 3)
# --------------------------------------------------------------------------

def test_port_kind_is_parsed():
    from diagrammer.models.component_def import ComponentDef
    svg = (b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 40 20">'
           b'<g id="artwork"><rect x="10" y="5" width="20" height="10"/></g>'
           b'<g id="ports"><circle id="port:a" cx="0" cy="10" r="1" '
           b'data-kind="kf25"/><circle id="port:b" cx="40" cy="10" r="1"/>'
           b'</g></svg>')
    cdef = ComponentDef.from_embedded({"name": "X", "category": "t"}, svg)
    kinds = {p.name: p.kind for p in cdef.ports}
    assert kinds == {"a": "kf25", "b": None}


# --------------------------------------------------------------------------
# The .dgm
# --------------------------------------------------------------------------

@pytest.fixture
def d(isolate_app_settings):
    from diagrammer.headless import Diagram, load_library
    lib = load_library(include_overlay=False, include_custom=False)
    return Diagram(library=lib)


def test_saved_and_loaded(d, tmp_path):
    d.set_mode("circuits", "slides")
    d.add(SLIDES_CAP, (0, 0))
    path = d.save(tmp_path / "a.dgm")
    data = json.loads(path.read_text())
    assert data["profile"] == {"mode": "circuits", "presentation": "slides"}
    d.load(path)
    assert d.scene.profile == SLIDES


def test_an_old_file_gets_an_inferred_profile(d, tmp_path):
    d.add(PAPER_CAP, (0, 0))
    path = d.save(tmp_path / "old.dgm")
    data = json.loads(path.read_text())
    assert "profile" not in data            # headless with no mode set
    data["version"] = "2.5"
    path.write_text(json.dumps(data))
    d.load(path)
    assert (d.scene.profile.mode, d.scene.profile.presentation) == \
        ("circuits", "paper")


def test_headless_rejects_unknown_modes(d):
    from diagrammer.headless import DiagramError
    with pytest.raises(DiagramError, match="unknown mode"):
        d.set_mode("optics")
    with pytest.raises(DiagramError, match="no presentation"):
        d.set_mode("circuits", "poster")
    with pytest.raises(DiagramError, match="unknown mode"):
        d.set_mode("flair")                  # shared, not a document mode
    assert d.set_mode("circuits", "lab")["label"] == "Circuits · Lab"
    assert d.summary()["mode"]["libraries"] == ["CRYO_WIRING_6pt"]
    # The old Cryo wiring mode is read as what it became.
    assert d.set_mode("cryo_wiring")["label"] == "Circuits · Lab"
    d.clear()
    assert "mode" not in d.summary()


def test_wiring_checks_measure_against_the_profile(d):
    from diagrammer.wirecheck.scene import diagram_library
    d.add(SLIDES_CAP, (0, 0))
    d.add(SLIDES_CAP, (200, 0))
    d.add(PAPER_CAP, (400, 0))
    assert diagram_library(d.scene) == "SLIDES_3pt"     # majority
    d.set_mode("circuits", "paper")
    assert diagram_library(d.scene) == "PAPER_2pt"      # the document says
    d.set_mode("circuits", "lab")
    assert diagram_library(d.scene) == "SLIDES_3pt"     # no say: majority


# --------------------------------------------------------------------------
# Settings: hiding a whole library was the old way to pick a weight
# --------------------------------------------------------------------------

def test_whole_library_hides_are_handed_back_once(library,
                                                  isolate_app_settings):
    settings = isolate_app_settings
    cats = list(library.categories)
    paper = {c for c in cats if c.startswith("PAPER_2pt/")}
    one_slides = next(c for c in cats if c.startswith("SLIDES_3pt/"))
    one_flair = next(c for c in cats if c.casefold().startswith("flair/"))
    flowchart = {c for c in cats if c.startswith("flowchart")}
    settings._first_launch = False
    settings.hidden_libraries = paper | {one_slides, one_flair} | flowchart
    settings.apply_library_defaults(library)
    # PAPER_2pt was hidden whole: shown again. A folder hidden inside a
    # library, and shared libraries, are the user's own filter: kept.
    assert settings.hidden_libraries == {one_slides, one_flair} | flowchart
    assert settings.library_hides_migrated
    settings.hidden_libraries |= paper
    settings.apply_library_defaults(library)       # only once
    assert paper <= settings.hidden_libraries


# --------------------------------------------------------------------------
# MainWindow
# --------------------------------------------------------------------------

@pytest.fixture
def win(isolate_component_overlay, isolate_app_settings, _ensure_qapp):
    from PySide6.QtWidgets import QApplication

    from diagrammer.main_window import MainWindow

    w = MainWindow()
    w.resize(1000, 700)
    w.show()
    QApplication.processEvents()
    yield w
    for doc in w._documents():
        doc.scene.undo_stack.clear()
    w.hide()
    w.deleteLater()


def _tops(win) -> list[str]:
    panel = win._library_panel
    lib = panel._visible_library()
    return list(dict.fromkeys(c.split("/", 1)[0]
                              for c in panel._sorted_categories(lib)))


def _place(win, key, x=0.0):
    from PySide6.QtCore import QPointF
    win._scene.place_component(win._library.get(key), QPointF(x, 0))


def test_new_documents_use_the_remembered_profile(win, isolate_app_settings):
    assert win._scene.profile == SLIDES                 # factory default
    assert _tops(win)[:2] == ["SLIDES_3pt", "flair"]
    assert "FLOWCHART_3pt" not in _tops(win)     # a mode of its own
    assert "PAPER_2pt" not in _tops(win)
    win._file_new_in_mode(LAB)
    assert win._scene.profile == LAB
    assert _tops(win)[0] == "CRYO_WIRING_6pt"
    assert isolate_app_settings.new_document_profile == {
        "mode": "circuits", "presentation": "lab"}
    win._file_new()
    assert win._scene.profile == LAB


def test_a_remembered_cryo_wiring_profile_opens_as_lab(win,
                                                      isolate_app_settings):
    isolate_app_settings.new_document_profile = {
        "mode": "cryo_wiring", "presentation": "wiring"}
    win._file_new()
    assert win._scene.profile == LAB


def test_the_panel_follows_the_active_tab(win):
    first = win._active_doc
    win._file_new_in_mode(PAPER)
    assert _tops(win)[0] == "PAPER_2pt"
    win._tab_widget.setCurrentWidget(first.container)
    assert _tops(win)[0] == "SLIDES_3pt"


def test_changing_mode_is_one_undo_step(win):
    stack = win._scene.undo_stack
    win._set_document_profile(DocumentProfile(mode=OPEN_MODE))
    assert win._library_panel._panel_tops() is None
    assert stack.count() == 1
    stack.undo()
    assert win._scene.profile == SLIDES
    assert _tops(win)[0] == "SLIDES_3pt"


def test_borrowing_libraries(win):
    win._set_document_profile(SLIDES.with_changes(libraries=("CRYO_WIRING_6pt",)))
    assert _tops(win)[-1] == "CRYO_WIRING_6pt"
    win._library_panel._build_profile_menu()
    texts = [a.text() for a in win._library_panel._profile_menu.actions()]
    assert "Show All Other Libraries" in texts
    assert "Paper (2 pt)" in texts and "Lab (6 pt)" in texts
    assert "Cryo wiring" not in texts           # a presentation now


def test_changing_presentation_converts_the_parts(win):
    _place(win, SLIDES_CAP)
    stack = win._scene.undo_stack
    before = stack.count()
    win._set_document_profile(PAPER)
    keys = [i.library_key for i in win._scene.items()
            if hasattr(i, "library_key")]
    assert keys == [PAPER_CAP]
    assert win._scene.profile == PAPER
    assert _tops(win)[0] == "PAPER_2pt"
    assert stack.count() == before + 1                  # one step
    stack.undo()
    keys = [i.library_key for i in win._scene.items()
            if hasattr(i, "library_key")]
    assert keys == [SLIDES_CAP]
    assert win._scene.profile == SLIDES


def test_changing_to_lab_converts_nothing(win):
    """Lab (6 pt) is not a twin of Paper and Slides: moving a diagram there
    and back changes the libraries offered, never the parts."""
    _place(win, SLIDES_CAP)
    stack = win._scene.undo_stack
    before = stack.count()
    win._set_document_profile(LAB)
    keys = [i.library_key for i in win._scene.items()
            if hasattr(i, "library_key")]
    assert keys == [SLIDES_CAP]
    assert win._scene.profile == LAB
    assert _tops(win)[0] == "CRYO_WIRING_6pt"
    assert stack.count() == before + 1
    stack.undo()
    assert win._scene.profile == SLIDES


def test_convert_menu_changes_the_presentation(win):
    _place(win, SLIDES_CAP)
    win._convert_diagram("PAPER_2pt")
    assert win._scene.profile == PAPER
    assert "now drawn for Circuits · Paper" in \
        win.statusBar().currentMessage()


def test_saved_profile_reopens(win, tmp_path):
    _place(win, SLIDES_CAP)
    win._set_document_profile(SLIDES.with_changes(show_other=True))
    path = tmp_path / "p.dgm"
    from diagrammer.io.serializer import DiagramSerializer
    DiagramSerializer.save(win._scene, path)
    win._file_new_in_mode(LAB)
    win._open_file(str(path))
    assert win._scene.profile == SLIDES.with_changes(show_other=True)
    assert _tops(win)[-6:] == ["CRYO_WIRING_6pt", "JOETEK_3pt",
                             "PLUMBING_3pt", "HVAC_3pt", "ELECTRICAL_3pt",
                             "FLOWCHART_3pt"]
