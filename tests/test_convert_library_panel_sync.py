"""Convert Diagram to Library switches the library panel's weight library
(Settings ▸ Library, ``sync_library_panel_on_convert``)."""

from __future__ import annotations

import pytest
from PySide6.QtWidgets import QApplication

from diagrammer.wirecheck.scene import hidden_after_convert

CATS = [
    "PAPER_2pt/circuits/LCR", "PAPER_2pt/circuits/amps", "PAPER_2pt/only_paper",
    "SLIDES_3pt/circuits/LCR", "SLIDES_3pt/circuits/amps",
    "SLIDES_3pt/only_slides",
    "CRYO_WIRING_6pt/coax", "flair/arrows", "flowchart/basic",
]
PAPER = {c for c in CATS if c.startswith("PAPER_2pt/")}
SLIDES = {c for c in CATS if c.startswith("SLIDES_3pt/")}


def test_switches_from_slides_to_paper():
    hidden = set(PAPER) | {"flowchart/basic"}
    out = hidden_after_convert(CATS, hidden, "PAPER_2pt")
    assert out == SLIDES | {"flowchart/basic"}


def test_hidden_folders_carry_across():
    hidden = PAPER | {"SLIDES_3pt/circuits/amps"}
    out = hidden_after_convert(CATS, hidden, "PAPER_2pt")
    # amps was hidden in SLIDES, so it stays hidden in PAPER; a folder only
    # PAPER has shows.
    assert out == SLIDES | {"PAPER_2pt/circuits/amps"}


def test_target_already_showing_is_left_alone():
    hidden = SLIDES | {"PAPER_2pt/only_paper"}
    assert hidden_after_convert(CATS, hidden, "PAPER_2pt") == hidden


def test_both_hidden_shows_the_target():
    hidden = PAPER | SLIDES
    assert hidden_after_convert(CATS, hidden, "SLIDES_3pt") == PAPER


def test_both_showing_hides_the_twin():
    assert hidden_after_convert(CATS, set(), "SLIDES_3pt") == PAPER


def test_rejects_a_library_without_twins():
    with pytest.raises(ValueError):
        hidden_after_convert(CATS, set(), "CRYO_WIRING_6pt")


# --------------------------------------------------------------------------
# MainWindow
# --------------------------------------------------------------------------

@pytest.fixture
def win(isolate_component_overlay, _ensure_qapp):
    from diagrammer.main_window import MainWindow
    from diagrammer.modes.profile import DocumentProfile

    w = MainWindow()
    # The app-wide panel switch is for Open documents, which show every
    # library; a document in a mode follows its profile instead
    # (tests/test_document_profile.py).
    w._scene.set_profile(DocumentProfile(mode="open"))
    w.resize(1000, 700)
    w.show()
    QApplication.processEvents()
    yield w
    w._scene.undo_stack.clear()
    w.hide()
    w.deleteLater()


def _panel_tops(win) -> set[str]:
    lib = win._library_panel._visible_library()
    return {c.split("/", 1)[0] for c in lib.categories}


def test_convert_switches_the_panel(win, isolate_app_settings):
    settings = isolate_app_settings
    cats = list(win._library.categories)
    settings.hidden_libraries = {c for c in cats if c.startswith("PAPER_2pt/")}
    win._apply_library_visibility()
    assert "SLIDES_3pt" in _panel_tops(win)
    assert "PAPER_2pt" not in _panel_tops(win)

    win._convert_diagram("PAPER_2pt")
    assert "PAPER_2pt" in _panel_tops(win)
    assert "SLIDES_3pt" not in _panel_tops(win)
    assert "Library panel now shows PAPER_2pt" in \
        win.statusBar().currentMessage()

    win._convert_diagram("SLIDES_3pt")
    assert "SLIDES_3pt" in _panel_tops(win)
    assert "PAPER_2pt" not in _panel_tops(win)


def test_convert_leaves_the_panel_when_off(win, isolate_app_settings):
    settings = isolate_app_settings
    settings.sync_library_panel_on_convert = False
    hidden = {c for c in win._library.categories if c.startswith("PAPER_2pt/")}
    settings.hidden_libraries = set(hidden)
    win._convert_diagram("PAPER_2pt")
    assert settings.hidden_libraries == hidden
