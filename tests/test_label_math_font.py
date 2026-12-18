"""A library can pick the math font of its labels (``data-math-font`` on a
slot, ``labels.math_font`` in a manifest), and it wins over Settings."""
from __future__ import annotations

import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

from diagrammer import modes
from diagrammer.models.component_def import _parse_labels

EXAMPLE = Path(__file__).resolve().parent.parent / "docs" / "examples" / "textbook"

SVG = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 40 80">
  <g id="labels">
    <text id="label:name" x="30" y="40" data-dir="right" data-math-font="cm">$v$</text>
    <text id="label:value" x="10" y="40" data-dir="left" data-math-font="comic">1</text>
    <text id="label:note" x="20" y="0" data-dir="up">n</text>
  </g>
</svg>"""


def test_slot_reads_its_math_font_and_ignores_unknown_ones():
    got = {lb.name: lb.math_font for lb in _parse_labels(ET.fromstring(SVG))}
    assert got == {"name": "cm", "value": None, "note": None}


def _manifest(tmp_path, math_font):
    (tmp_path / "x.yaml").write_text(f"""\
extends: circuits
presentations:
  poster:
    name: Poster
    twin: false
    libraries:
      POSTER_2pt: {{}}
    labels:
      size: 12
      math_font: {math_font}
""", encoding="utf-8")


def test_manifest_math_font_is_parsed(tmp_path):
    _manifest(tmp_path, "cm")
    got, problems = modes.load_modes_report(tmp_path)
    assert problems == []
    poster = next(p for m in got if m.id == "circuits"
                  for p in m.presentations if p.id == "poster")
    assert poster.labels.math_font == "cm"


def test_manifest_rejects_an_unknown_math_font(tmp_path):
    _manifest(tmp_path, "comic")
    _, problems = modes.load_modes_report(tmp_path)
    assert problems and "math_font" in str(problems[0])


def test_the_slot_math_font_beats_the_setting():
    from PySide6.QtGui import QColor
    from diagrammer.items.annotation_item import _render_latex_svg
    from diagrammer.panels.settings_dialog import app_settings
    app_settings.math_fontset = "stix"
    black = QColor("black")
    stix = _render_latex_svg("$v$", 20, black, "Times New Roman")
    cm = _render_latex_svg("$v$", 20, black, "Times New Roman", math_font="cm")
    if stix is None or cm is None:
        pytest.skip("matplotlib not available")
    # matplotlib names each glyph after its font: Cmmi10-… is Computer
    # Modern math italic, STIXGeneral-… is STIX.
    assert b"Cmmi10" in cm and b"Cmmi10" not in stix
    app_settings.math_fontset = "dejavusans"
    assert b"Cmmi10" in _render_latex_svg("$v$", 20, black, "Times New Roman",
                                          math_font="cm")

def test_textbook_example_labels_use_computer_modern():
    svg = (EXAMPLE / "BUDAK_2pt" / "sources" / "VSRC.svg").read_text("utf-8")
    labels = _parse_labels(ET.fromstring(svg))
    assert labels and all(lb.math_font == "cm" for lb in labels)
