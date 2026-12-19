"""resource_path must find bundled assets in a frozen build too.

In a PyInstaller bundle ``sys._MEIPASS`` is the bundle root and the spec puts
assets under ``diagrammer/``. Preferring ``_MEIPASS`` made File > Examples
search ``<root>/examples`` and come up empty in the 2.0.0-rc.2 app.
"""

import sys
from pathlib import Path

import diagrammer
from diagrammer._resources import resource_path

PKG = Path(diagrammer.__file__).resolve().parent


def test_resource_path_is_package_relative():
    assert resource_path("examples") == PKG / "examples"


def test_resource_path_ignores_meipass(monkeypatch, tmp_path):
    # A frozen bundle sets _MEIPASS to its root, one level above diagrammer/.
    monkeypatch.setattr(sys, "_MEIPASS", str(tmp_path), raising=False)
    assert resource_path("examples") == PKG / "examples"


def test_bundled_examples_are_listed():
    from diagrammer.panels.examples_dialog import list_example_files

    names = {p.stem for p in list_example_files()}
    # The tutorials send readers to this one.
    assert "Getting Started" in names
