"""Library ▸ Inspect… actions reach their dialogs without a NameError.

main_window used QMessageBox and QFileDialog without importing them, so
Inspect SVG File… and inspecting an embedded part raised instead of
showing a dialog."""

from __future__ import annotations

import pytest


@pytest.fixture
def win(isolate_component_overlay, isolate_app_settings, _ensure_qapp):
    from diagrammer.main_window import MainWindow
    w = MainWindow()
    yield w
    for doc in w._documents():
        doc.scene.undo_stack.clear()
    w.deleteLater()


def test_inspect_svg_file_opens_the_file_dialog(win, monkeypatch):
    import diagrammer.main_window as mw
    asked = []
    monkeypatch.setattr(mw.QFileDialog, "getOpenFileName", staticmethod(
        lambda *a, **k: asked.append(a) or ("", "")))
    win._inspect_svg_file()                 # cancelled: nothing opens
    assert asked


def test_inspecting_an_embedded_part_explains_why_not(win, monkeypatch):
    import diagrammer.main_window as mw
    told = []
    monkeypatch.setattr(mw.QMessageBox, "information", staticmethod(
        lambda *a, **k: told.append(a)))

    class Embedded:
        is_embedded = True
        svg_path = None

    monkeypatch.setattr(win, "_selected_component_def", lambda: Embedded())
    win._inspect_selected_component()
    assert told and told[0][1] == "Nothing to Inspect"
