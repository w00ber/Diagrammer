"""The docs' figures come from tools/gen_doc_figures.py and stay buildable.

Pixels are not compared: text renders with each platform's fonts, so a
figure built on macOS and one built on Linux differ. What would go wrong
silently is a recipe that stops running (a part renamed, a port gone, an
API changed) or a doc pointing at a figure no recipe produces, which would
then never be refreshed. Those are what these tests catch.
"""

from __future__ import annotations

import importlib.util
import re
from importlib.resources import files
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
DOCS = Path(str(files("diagrammer") / "docs"))
FIG_DIR = DOCS / "figures"
_FIG_REF = re.compile(r"figures/([\w.-]+)\.png")


def _gen():
    spec = importlib.util.spec_from_file_location(
        "gen_doc_figures", REPO / "tools" / "gen_doc_figures.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


GEN = _gen()


def test_every_referenced_figure_has_a_recipe():
    for doc in DOCS.rglob("*.md"):
        for name in _FIG_REF.findall(doc.read_text(encoding="utf-8")):
            assert name in GEN.FIGURES, (
                f"{doc.name} uses figures/{name}.png, which "
                f"tools/gen_doc_figures.py does not build")


def test_every_recipe_is_committed():
    for name in GEN.FIGURES:
        assert (FIG_DIR / f"{name}.png").is_file(), (
            f"figures/{name}.png is missing: run tools/gen_doc_figures.py "
            f"{name} and commit it")


@pytest.mark.parametrize("name", sorted(GEN.FIGURES))
def test_figure_builds(name, tmp_path):
    kind, build = GEN.FIGURES[name]
    build(tmp_path)
    png = tmp_path / f"{name}.png"
    assert png.is_file() and png.stat().st_size > 1000
    if kind == "diagram":
        assert (tmp_path / f"{name}.dgm").is_file()
