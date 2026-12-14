"""Parts are hit on their artwork, not their box (items/hit_mask.py)."""

from __future__ import annotations

import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

from diagrammer.items.selection_halo import halo_svg_bytes

#: A horizontal 2 pt line across an 80 x 40 box: almost all of the box is empty.
BAR = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 80 40">'
    '<g id="artwork"><line x1="10" y1="20" x2="70" y2="20" '
    'stroke="#000" stroke-width="2"/></g>'
    '<g id="ports"><circle id="port:a" cx="0" cy="20" r="3"/>'
    '<circle id="port:b" cx="80" cy="20" r="3"/></g></svg>'
)
#: An unfilled box outline, size N: its inside is body, not ink.
BOX = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {n} {n}">'
    '<g id="artwork"><rect x="1" y="1" width="{m}" height="{m}" '
    'fill="none" stroke="#000" stroke-width="2"/></g>'
    '<g id="ports"><circle id="port:a" cx="0" cy="{h}" r="3"/></g></svg>'
)


def _part(tmp_path: Path, name: str, svg: str, scene, pos=(0.0, 0.0)):
    from PySide6.QtCore import QPointF

    from diagrammer.items.component_item import ComponentItem
    from diagrammer.models.component_def import ComponentDef

    path = tmp_path / f"{name}.svg"
    path.write_text(svg)
    item = ComponentItem(ComponentDef.from_svg(path))
    scene.addItem(item)
    item.setPos(QPointF(*pos))
    return item


def _box(n: float) -> str:
    return BOX.format(n=n, m=n - 2, h=n / 2)


@pytest.fixture
def view_scene():
    """A scene with a view at 1:1, so the pick tolerance is 5 pt."""
    from diagrammer.canvas.scene import DiagramScene
    from diagrammer.canvas.view import DiagramView

    scene = DiagramScene()
    view = DiagramView(scene)
    view.resetTransform()
    yield scene, view
    view.deleteLater()


def _hits(scene, x, y):
    from PySide6.QtCore import QPointF

    from diagrammer.items.component_item import ComponentItem
    return [i for i in scene.items(QPointF(x, y)) if isinstance(i, ComponentItem)]


# -- the mask ---------------------------------------------------------------

def test_fill_closed_fills_outlines_only():
    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10">'
        '<rect id="r" fill="none" stroke="#000" x="1" y="1" width="8" height="8"/>'
        '<path id="open" fill="none" stroke="#000" d="M0,0 L5,5"/>'
        '<path id="tri" fill="none" stroke="#000" d="M0,0 L5,5 L0,5 Z"/>'
        '<rect id="ghost" fill="none" stroke="none" x="0" y="0" width="9" height="9"/>'
        "</svg>"
    ).encode()
    els = {e.get("id"): e for e in ET.fromstring(halo_svg_bytes(svg, fill_closed=True)).iter()}
    assert els["r"].get("fill") != "none"
    assert els["tri"].get("fill") != "none"
    assert els["open"].get("fill") == "none"
    assert els["ghost"].get("display") == "none", "an invisible guide is no body"
    plain = {e.get("id"): e for e in ET.fromstring(halo_svg_bytes(svg)).iter()}
    assert plain["r"].get("fill") == "none", "the halo itself is unchanged"


def test_mask_distance_and_body(tmp_path, view_scene):
    scene, _ = view_scene
    item = _part(tmp_path, "box", _box(40), scene)
    mask = item._current_hit_mask()
    assert mask.ink_distance(2, 20, 1.0) == pytest.approx(0.0, abs=0.6)
    assert mask.ink_distance(20, 20, 5.0) is None
    assert mask.in_body(20, 20)
    assert not mask.in_body(-5, 20)


# -- single part ------------------------------------------------------------

def test_empty_corner_of_box_is_not_the_part(tmp_path, view_scene):
    scene, _ = view_scene
    _part(tmp_path, "bar", BAR, scene)
    assert _hits(scene, 40, 20), "on the line"
    assert _hits(scene, 40, 24), "4 pt off the line: within 5 px at 1:1"
    assert not _hits(scene, 40, 30), "10 pt off the line, inside the box"
    assert not _hits(scene, 5, 5), "corner of the viewBox"
    assert not _hits(scene, -8, 20), "inside the old 12 pt pad"


def test_inside_a_closed_body_is_the_part(tmp_path, view_scene):
    scene, _ = view_scene
    _part(tmp_path, "box", _box(40), scene)
    assert _hits(scene, 20, 20)


def test_tolerance_is_constant_on_screen(tmp_path, view_scene):
    scene, view = view_scene
    _part(tmp_path, "bar", BAR, scene)
    assert _hits(scene, 40, 24.5)
    view.scale(4, 4)        # 5 px is now 1.25 pt; the floor is 2 pt
    assert not _hits(scene, 40, 24.5)
    assert _hits(scene, 40, 22.5)


def test_rubber_band_still_uses_the_box(tmp_path, view_scene):
    from PySide6.QtCore import QRectF

    scene, _ = view_scene
    item = _part(tmp_path, "bar", BAR, scene)
    assert item in scene.items(QRectF(2, 2, 4, 4))          # empty corner
    assert item not in scene.items(QRectF(-10, 2, 4, 4))    # old pad only


# -- neighbours -------------------------------------------------------------

def test_ink_of_a_part_under_a_neighbours_box_wins(tmp_path, view_scene):
    """B's line runs through the empty half of A's box. A is on top (added
    last), which used to make it win everywhere in its box."""
    scene, _ = view_scene
    b = _part(tmp_path, "b", BAR, scene, pos=(0, 12))   # B's line at y = 32
    a = _part(tmp_path, "a", BAR, scene, pos=(0, 0))    # A's line at y = 20
    assert _hits(scene, 40, 32) == [b]
    assert _hits(scene, 40, 20) == [a]


def test_nearest_ink_wins_between_two_close_lines(tmp_path, view_scene):
    scene, _ = view_scene
    b = _part(tmp_path, "b", BAR, scene, pos=(0, 6))    # line at y = 26
    a = _part(tmp_path, "a", BAR, scene, pos=(0, 0))    # line at y = 20
    assert _hits(scene, 40, 21.5) == [a]
    assert _hits(scene, 40, 24.5) == [b]


def test_part_inside_an_enclosure(tmp_path, view_scene):
    """Ink beats body: a small part drawn inside a big box stays clickable,
    and the box's empty inside still selects the box."""
    scene, _ = view_scene
    small = _part(tmp_path, "small", BAR, scene, pos=(60, 60))   # line y = 80
    big = _part(tmp_path, "big", _box(200), scene)               # added last
    assert _hits(scene, 100, 80) == [small]
    assert _hits(scene, 100, 83) == [small]
    assert _hits(scene, 100, 150) == [big]


# -- hover preview ----------------------------------------------------------

def _pixel_above_line(item, widget):
    from PySide6.QtGui import QColor, QImage, QPainter
    from PySide6.QtWidgets import QStyleOptionGraphicsItem

    img = QImage(80, 40, QImage.Format.Format_ARGB32)
    img.fill(QColor("white"))
    p = QPainter(img)
    item.paint(p, QStyleOptionGraphicsItem(), widget)
    p.end()
    return QColor(img.pixel(40, 17))


def test_hover_preview_on_screen_only(tmp_path, view_scene):
    scene, view = view_scene
    item = _part(tmp_path, "bar", BAR, scene)
    assert _pixel_above_line(item, view.viewport()).name() == "#ffffff"
    item._hovered = True
    tinted = _pixel_above_line(item, view.viewport())
    assert tinted.blue() > tinted.red() + 10, tinted.name()
    assert _pixel_above_line(item, None).name() == "#ffffff", "no preview in exports"
    item.setSelected(True)
    selected = _pixel_above_line(item, view.viewport())
    assert selected.red() < tinted.red(), "selection halo is the stronger one"
