"""Selection halo: a translucent glow that follows a part's own outline.

``halo_svg_bytes`` is pure XML and tested directly. The painting tests check
that the halo appears only when selected, sits outside the artwork's own
strokes, and never reaches an export.
"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

from diagrammer.items.selection_halo import HALO_EXTRA, halo_svg_bytes

BLUE = "#0078d7"


def _halo(svg: str, **kw) -> ET.Element:
    return ET.fromstring(halo_svg_bytes(svg.encode(), **kw))


def _by_id(root: ET.Element) -> dict[str, ET.Element]:
    return {e.get("id"): e for e in root.iter() if e.get("id")}


SVG = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 80 40">'
    "<style>.st1 { fill: none; stroke: #000; stroke-width: 2px; }"
    " .guide { display: none; stroke: #000; }</style>"
    '<g id="artwork">'
    '<line id="body" class="st1" x1="10" y1="20" x2="70" y2="20"/>'
    '<rect id="blob" x="30" y="10" width="20" height="20"/>'
    '<rect id="guide" class="guide" x="0" y="0" width="80" height="40"/>'
    '<rect id="clear" x="0" y="0" width="5" height="5" opacity="0"/>'
    '<text id="word" x="5" y="5">RF</text>'
    "</g>"
    '<g id="upright"><path id="glyph" d="M0,0 L5,5"/></g>'
    '<g id="ports" display="none"><circle id="port:a" cx="0" cy="20" r="3"/></g>'
    "</svg>"
)


def test_stroke_widened_and_recoloured():
    body = _by_id(_halo(SVG))["body"]
    assert body.get("stroke") == BLUE
    assert body.get("fill") == "none"
    assert float(body.get("stroke-width")) == pytest.approx(2 + HALO_EXTRA)
    assert body.get("class") is None, "the class must not outrank the halo"


def test_unstyled_shape_is_filled_like_svg_default():
    blob = _by_id(_halo(SVG))["blob"]
    assert blob.get("fill") == BLUE and blob.get("stroke") == BLUE


@pytest.mark.parametrize("eid", ["guide", "clear", "word", "glyph"])
def test_invisible_and_lettering_get_no_halo(eid):
    """A class-hidden guide, a transparent element, <text> and the upright
    lettering layer must all stay invisible in the halo."""
    els = _by_id(_halo(SVG))
    node = els[eid]
    hidden = node.get("display") == "none"
    if eid == "glyph":
        upright = els["upright"]
        hidden = hidden or upright.get("display") == "none"
    assert hidden


def test_hidden_layers_stay_hidden():
    assert _by_id(_halo(SVG))["ports"].get("display") == "none"


def test_viewbox_padded_for_edge_leads():
    root = _halo(SVG, extra=6.0)
    assert root.get("viewBox") == "-6 -6 92 52"


# -- painting ---------------------------------------------------------------

def _scene_with_part(tmp_path: Path):
    from diagrammer.canvas.scene import DiagramScene
    from diagrammer.items.component_item import ComponentItem
    from diagrammer.models.component_def import ComponentDef

    path = tmp_path / "bar.svg"
    path.write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 80 40">'
        '<g id="artwork"><line x1="10" y1="20" x2="70" y2="20" '
        'stroke="#000" stroke-width="2"/></g>'
        '<g id="ports"><circle id="port:a" cx="0" cy="20" r="3"/>'
        '<circle id="port:b" cx="80" cy="20" r="3"/></g></svg>')
    scene = DiagramScene()
    item = ComponentItem(ComponentDef.from_svg(path))
    scene.addItem(item)
    return scene, item


def _pixel_above_line(scene, item):
    """Colour 3 pt above the line's centre: outside the 2 pt stroke, inside
    a 2 + HALO_EXTRA pt halo."""
    from PySide6.QtCore import QRectF
    from PySide6.QtGui import QColor, QImage, QPainter

    for port in item.ports if hasattr(item, "ports") else []:
        port.setVisible(False)
    img = QImage(80, 40, QImage.Format.Format_ARGB32)
    img.fill(QColor("white"))
    p = QPainter(img)
    scene.render(p, QRectF(0, 0, 80, 40), item.mapRectToScene(QRectF(0, 0, 80, 40)))
    p.end()
    return QColor(img.pixel(40, 17))


def test_halo_only_when_selected(tmp_path):
    scene, item = _scene_with_part(tmp_path)
    plain = _pixel_above_line(scene, item)
    assert plain.name() == "#ffffff"
    item.setSelected(True)
    tinted = _pixel_above_line(scene, item)
    assert tinted.blue() > tinted.red() + 40, tinted.name()


def test_export_has_no_halo(tmp_path):
    """Exports deselect before rendering, so the halo (an embedded raster)
    never appears, and the selection survives the export."""
    from diagrammer.io.exporter import DiagramExporter

    scene, item = _scene_with_part(tmp_path)
    item.setSelected(True)
    out = tmp_path / "out.svg"
    DiagramExporter.export_svg(scene, str(out))
    text = out.read_text().lower()
    assert "<image" not in text and "#0078d7" not in text
    assert item.isSelected()


def test_renderer_keeps_canonical_source():
    from diagrammer.utils.polarity import svg_renderer

    data = SVG.encode()
    assert svg_renderer(data)._dgm_source is data
