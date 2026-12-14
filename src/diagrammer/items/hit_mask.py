"""Artwork hit-testing for placed parts: click the drawing, not its box.

A part used to be hit anywhere inside its SVG viewBox plus a 12 pt pad (the
default ``shape()`` is ``boundingRect()``). Across the shipped libraries only
about 8% of that area is ink, so two parts drawn close together had
overlapping invisible boxes and whichever was added last won the click.

Now a part answers a point query (``QGraphicsItem.contains``, which Qt uses for
clicks, hover and ``scene.items(point)``) from a raster of its own drawing:

* **Ink** — every visible stroke and fill, drawn opaque at
  :data:`RESOLUTION` pixels per point. A click counts if ink lies within the
  pick tolerance: :data:`PICK_PIXELS` screen pixels, so it feels the same at
  every zoom, clamped to [:data:`MIN_TOLERANCE`, :data:`MAX_TOLERANCE`] pt.
* **Body** — the same drawing with every closed outline (box, disc, triangle)
  filled, so the inside of an unfilled amplifier triangle still means that
  amplifier.

When more than one part qualifies at a point, :func:`best_component_at` ranks
them: a stretch handle of a selected part first, then ink before body, then
the nearest ink, then the smaller part (so an enclosure never swallows the
parts drawn inside it), then the one on top. A part's ``contains`` is true
only where it is that winner, so Qt's own press dispatch, hover and
``itemAt`` all agree with the ranking without the view having to know.

Rectangle queries (the rubber band) use ``shape()``, not ``contains``, and
stay on the artwork's box: dragging a marquee over a part still selects it.

The raster comes from :func:`selection_halo.halo_svg_bytes` with no widening,
the same recolouring the selection halo uses, so no second SVG interpretation
exists to drift from the first.
"""

from __future__ import annotations

import math
from functools import lru_cache

#: Mask pixels per point. Distances are known to half a point, well under
#: the pick tolerance.
RESOLUTION = 2.0
#: Neither side of a mask exceeds this; a huge part gets a coarser mask.
MAX_MASK_SIDE = 2048
#: Pick tolerance on screen, in logical (device-independent) pixels, so a
#: 150%-scaled Windows display and a Retina Mac feel alike.
PICK_PIXELS = 5.0
#: Tolerance floor and ceiling, in points. The ceiling stays inside the pad
#: of ``ComponentItem.boundingRect`` (12 pt): Qt only asks ``contains`` about
#: points inside the bounding rect.
MIN_TOLERANCE = 2.0
MAX_TOLERANCE = 10.0
#: Alpha (0-255) above which an antialiased mask pixel counts as drawn.
INK_ALPHA = 64

#: Rank tiers, lowest wins.
TIER_HANDLE = 0
TIER_INK = 1
TIER_BODY = 2


@lru_cache(maxsize=64)
def _disk(radius_px: int) -> tuple[tuple[int, int, float], ...]:
    """Pixel offsets within *radius_px*, nearest first."""
    out = []
    for dy in range(-radius_px, radius_px + 1):
        for dx in range(-radius_px, radius_px + 1):
            d = math.hypot(dx, dy)
            if d <= radius_px + 0.5:
                out.append((dx, dy, d))
    out.sort(key=lambda o: o[2])
    return tuple(out)


def _alpha_plane(svg: bytes, width: float, height: float, res: float):
    """Render *svg* into ``(bytes, stride, w, h)`` of 8-bit alpha."""
    from PySide6.QtCore import QByteArray, QRectF, Qt
    from PySide6.QtGui import QImage, QPainter
    from PySide6.QtSvg import QSvgRenderer

    w = max(1, math.ceil(width * res))
    h = max(1, math.ceil(height * res))
    image = QImage(w, h, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    renderer = QSvgRenderer(QByteArray(svg))
    if renderer.isValid():
        p = QPainter(image)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        renderer.render(p, QRectF(0, 0, width * res, height * res))
        p.end()
    alpha = image.convertToFormat(QImage.Format.Format_Alpha8)
    return bytes(alpha.constBits()), alpha.bytesPerLine(), w, h


class HitMask:
    """Ink and body rasters of one drawing at one size, in item units."""

    def __init__(self, source: bytes, width: float, height: float) -> None:
        import xml.etree.ElementTree as ET

        from diagrammer.items.selection_halo import halo_svg_bytes

        self.width = width
        self.height = height
        side = max(width, height, 1e-6)
        self.res = min(RESOLUTION, MAX_MASK_SIDE / side)
        try:
            ink_svg = halo_svg_bytes(source, extra=0.0, pad=0.0)
            body_svg = halo_svg_bytes(source, extra=0.0, pad=0.0, fill_closed=True)
        except ET.ParseError:
            ink_svg = body_svg = b""
        self._ink, self._ink_stride, self._w, self._h = _alpha_plane(
            ink_svg, width, height, self.res)
        self._body, self._body_stride, _, _ = _alpha_plane(
            body_svg, width, height, self.res)

    def ink_distance(self, x: float, y: float, limit: float) -> float | None:
        """Distance in item units from (x, y) to the nearest ink, if within *limit*."""
        px, py = int(x * self.res), int(y * self.res)
        radius = int(math.ceil(limit * self.res))
        w, h, ink, stride = self._w, self._h, self._ink, self._ink_stride
        # Quick reject: the whole disk lies off the mask.
        if px + radius < 0 or py + radius < 0 or px - radius >= w or py - radius >= h:
            return None
        for dx, dy, d in _disk(radius):
            if d > limit * self.res:
                break
            qx, qy = px + dx, py + dy
            if 0 <= qx < w and 0 <= qy < h and ink[qy * stride + qx] >= INK_ALPHA:
                return d / self.res
        return None

    def in_body(self, x: float, y: float) -> bool:
        px, py = int(x * self.res), int(y * self.res)
        if not (0 <= px < self._w and 0 <= py < self._h):
            return False
        return self._body[py * self._body_stride + px] >= INK_ALPHA


def pick_tolerance(scene) -> float:
    """The ink pick tolerance, in scene points, for *scene*'s current zoom."""
    views = scene.views() if scene is not None else []
    if not views:
        return MIN_TOLERANCE
    t = views[0].transform()
    scale = math.sqrt(abs(t.m11() * t.m22() - t.m12() * t.m21())) or 1.0
    return min(MAX_TOLERANCE, max(MIN_TOLERANCE, PICK_PIXELS / scale))


def best_component_at(scene, scene_pos, tolerance: float | None = None):
    """The part a click at *scene_pos* means, or ``None``.

    Candidates are found by bounding rect (which never calls ``contains``,
    so this is safe to call from inside one) and ranked by ``hit_rank``.
    """
    from PySide6.QtCore import Qt

    if scene is None:
        return None
    tol = pick_tolerance(scene) if tolerance is None else tolerance
    best = None
    best_key = None
    items = scene.items(scene_pos, Qt.ItemSelectionMode.IntersectsItemBoundingRect,
                        Qt.SortOrder.DescendingOrder)
    for order, item in enumerate(items):
        rank = getattr(item, "hit_rank", None)
        if rank is None or not item.isVisible():
            continue
        key = rank(item.mapFromScene(scene_pos), tol)
        if key is None:
            continue
        key = (*key, order)
        if best_key is None or key < best_key:
            best, best_key = item, key
    return best
