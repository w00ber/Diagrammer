"""Selection halo for SVG-drawn items: a translucent blue glow that follows
the artwork's own outline instead of a dashed bounding box.

Wires already show selection this way (``connection_item.SELECTION_HALO_*``):
a wide translucent stroke drawn *beneath* the line, so the line keeps its own
colour on top. This module does the same for a component.

How. The symbol is drawn a second time from its own SVG with every visible
element recoloured to one opaque blue and every stroke widened by
``HALO_EXTRA`` (see :func:`halo_svg_bytes`). That copy is rasterised once at
the current device resolution and drawn under the artwork at ``HALO_ALPHA``.
It is rasterised rather than drawn directly because the halo is translucent:
painted as vectors, every place two widened strokes overlap (a lead meeting
the body, a rectangle's corner) would be darker than the rest. Drawn as one
opaque image with a single opacity, the halo is even. The image is cached per
source and zoom, so a repaint at the same zoom costs one ``drawImage``.

The halo is selection chrome. It never reaches an export: exports deselect
everything before rendering (``io/exporter.py``), so ``paint`` never asks for
it. It is not polarity-mapped either, matching the wire halo.

The recolouring is pure ``xml.etree`` and imports no Qt; only
:class:`SvgHalo` needs a ``QPainter``.
"""

from __future__ import annotations

import math
import re
import xml.etree.ElementTree as ET

#: Same blue and alpha as the wire halo (``connection_item``), so a selected
#: wire and a selected part look like the same kind of thing.
HALO_RGB = (0, 120, 215)
HALO_ALPHA = 90 / 255
#: The hover preview (the part a click would pick) is the same halo, fainter.
HOVER_ALPHA = 40 / 255
#: Width added to every stroke, in the symbol's own units (= scene points for
#: a part drawn at 1:1). Wires use 8; a part reads as selected with less,
#: because the halo surrounds a whole shape rather than one line.
HALO_EXTRA = 6.0
#: The rasterised halo is never larger than this on either side, so a huge
#: zoom on a large part cannot allocate an enormous image.
MAX_IMAGE_SIDE = 4096

_LEAF_TAGS = {"line", "path", "rect", "circle", "ellipse", "polyline",
              "polygon", "text", "use"}
_STYLE_PROPS = ("stroke", "fill", "stroke-width", "display", "visibility",
                "opacity", "fill-opacity", "stroke-opacity")


def _local(tag: str) -> str:
    return tag.split("}", 1)[1] if "}" in tag else tag


def _parse_decls(text: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for m in re.finditer(r"([\w-]+)\s*:\s*([^;]+)", text):
        out[m.group(1).strip()] = m.group(2).strip()
    return out


def _class_rules(root: ET.Element) -> dict[str, dict[str, str]]:
    rules: dict[str, dict[str, str]] = {}
    for elem in root.iter():
        if _local(elem.tag) == "style" and elem.text:
            for m in re.finditer(r"([^{}]+)\{([^}]+)\}", elem.text):
                decls = _parse_decls(m.group(2))
                for cls in re.finditer(r"\.([\w-]+)", m.group(1)):
                    rules.setdefault(cls.group(1), {}).update(decls)
    return rules


def _number(value: str | None, default: float) -> float:
    if not value:
        return default
    m = re.match(r"\s*([-+]?\d*\.?\d+(?:[eE][-+]?\d+)?)", value)
    return float(m.group(1)) if m else default


def _hidden(elem: ET.Element) -> bool:
    return (elem.get("display") == "none"
            or "display:none" in (elem.get("style") or "").replace(" ", ""))


#: Leaves that enclose an area whatever their path data says.
_CLOSED_TAGS = {"rect", "circle", "ellipse", "polygon"}


def _encloses(elem: ET.Element, tag: str) -> bool:
    """Whether *elem* outlines a closed body (a box, a disc, a triangle)."""
    if tag in _CLOSED_TAGS:
        return True
    return tag == "path" and bool(re.search(r"[zZ]", elem.get("d") or ""))


def halo_svg_bytes(data: bytes, extra: float = HALO_EXTRA,
                   pad: float | None = None, fill_closed: bool = False) -> bytes:
    """Return *data* redrawn as its own halo, in opaque halo blue.

    Every visible leaf keeps its geometry. A stroked element gets a stroke
    ``extra`` wider than its own; a filled one is filled and outlined with
    ``extra``; an element with neither stays invisible. Joins and caps are
    rounded so the glow has no spikes. Hidden layers (ports, labels, stretch)
    stay hidden, because the caller hands over bytes already prepared for
    the canvas.

    The viewBox grows by ``pad`` (default ``extra``) on every side, so a
    lead that ends exactly on the symbol's edge keeps its halo past the end.
    Draw the result into the item's rect grown by the same amount.

    With ``fill_closed`` every visible closed outline (rect, circle, ellipse,
    polygon, a path with a ``Z``) is filled as well, so the result covers a
    body's inside too. Hit-testing uses that; the halo itself does not.
    """
    pad = extra if pad is None else pad
    root = ET.fromstring(data)
    rules = _class_rules(root)
    blue = "#{:02x}{:02x}{:02x}".format(*HALO_RGB)

    def walk(elem: ET.Element, inherited: dict[str, str]) -> None:
        for child in list(elem):
            tag = _local(child.tag)
            if tag in ("style", "defs", "clipPath", "mask", "title", "desc",
                       "metadata", "symbol", "linearGradient",
                       "radialGradient", "pattern", "marker"):
                continue
            if _hidden(child):
                continue
            # Resolve the presentation the element would draw with:
            # inherited < class rules < attributes < inline style.
            eff = dict(inherited)
            for cls in (child.get("class") or "").split():
                eff.update({k: v for k, v in rules.get(cls, {}).items()
                            if k in _STYLE_PROPS})
            for prop in _STYLE_PROPS:
                if child.get(prop) is not None:
                    eff[prop] = child.get(prop)
            eff.update({k: v for k, v in _parse_decls(child.get("style") or "").items()
                        if k in _STYLE_PROPS})
            # Hidden by a class rule (a guide rect Illustrator left in the
            # artwork) or fully transparent: nothing to glow around. Say so
            # with an attribute, since the class is about to be stripped.
            # ``display`` and ``opacity`` do not inherit as values, so they
            # are read from the element alone.
            own = {**{k: v for c in (child.get("class") or "").split()
                      for k, v in rules.get(c, {}).items()},
                   **{k: child.get(k) for k in ("display", "opacity") if child.get(k)},
                   **_parse_decls(child.get("style") or "")}
            if (own.get("display") == "none" or eff.get("visibility") == "hidden"
                    or _number(own.get("opacity"), 1.0) <= 0):
                child.set("display", "none")
                continue
            if tag == "g":
                # The ``upright`` layer is baked lettering (outlined glyphs
                # and their knockout rects); like <text>, it gets no glow.
                if child.get("id") == "upright":
                    child.set("display", "none")
                    continue
                walk(child, eff)
                continue
            if tag not in _LEAF_TAGS:
                continue
            # Lettering is left out: a glow around each glyph reads as a
            # blob, and the symbol's outline already says "selected".
            if tag == "text":
                child.set("display", "none")
                continue
            stroke = eff.get("stroke", "none")
            # SVG's initial fill is black, so an element that never says
            # otherwise is a filled one.
            fill = eff.get("fill", "#000")
            stroked = (stroke not in ("none", "transparent")
                       and _number(eff.get("stroke-opacity"), 1.0) > 0)
            filled = (fill not in ("none", "transparent")
                      and _number(eff.get("fill-opacity"), 1.0) > 0)
            # Strip whatever styled it so the halo blue cannot be outranked.
            for attr in ("class", "style", "opacity", "fill-opacity",
                         "stroke-opacity", "stroke-dasharray"):
                child.attrib.pop(attr, None)
            if not (stroked or filled):
                child.set("display", "none")
                continue
            width = _number(eff.get("stroke-width"), 1.0) if stroked else 0.0
            if fill_closed and _encloses(child, tag):
                filled = True
            child.set("fill", blue if filled else "none")
            child.set("stroke", blue)
            child.set("stroke-width", f"{width + extra:g}")
            child.set("stroke-linejoin", "round")
            child.set("stroke-linecap", "round")

    walk(root, {})

    # <use> elements point into <defs>; recolour what they point at too,
    # with nothing inherited, since a referenced symbol is drawn afresh.
    for defs in [e for e in root.iter() if _local(e.tag) in ("defs", "symbol")]:
        walk(defs, {})

    vb = (root.get("viewBox") or "").replace(",", " ").split()
    if len(vb) == 4:
        x, y, w, h = (float(v) for v in vb)
    else:
        x, y = 0.0, 0.0
        w = _number(root.get("width"), 0.0)
        h = _number(root.get("height"), 0.0)
    if w > 0 and h > 0:
        root.set("viewBox", f"{x - pad:g} {y - pad:g} {w + 2 * pad:g} {h + 2 * pad:g}")
        for dim in ("width", "height"):
            root.attrib.pop(dim, None)
    return ET.tostring(root, encoding="unicode").encode("utf-8")


class SvgHalo:
    """Paints, and caches, the halo of whichever renderer an item draws with.

    A renderer made by ``utils.polarity.svg_renderer`` carries the canonical
    bytes it was built from as ``_dgm_source``; the halo is built from those.
    One instance per item.
    """

    def __init__(self) -> None:
        self._source: bytes | None = None
        self._halo_renderer = None
        self._image = None
        self._image_key: tuple | None = None

    def paint(self, painter, renderer, target_rect, extra: float = HALO_EXTRA,
              alpha: float = HALO_ALPHA) -> None:
        from PySide6.QtCore import QRectF, Qt
        from PySide6.QtGui import QImage, QPainter
        from PySide6.QtSvg import QSvgRenderer

        source = getattr(renderer, "_dgm_source", None)
        if source is None or target_rect.isEmpty():
            return
        if source is not self._source:
            self._source = source
            try:
                self._halo_renderer = QSvgRenderer(halo_svg_bytes(source, extra))
            except ET.ParseError:
                self._halo_renderer = None
            self._image_key = None
        if self._halo_renderer is None or not self._halo_renderer.isValid():
            return

        # Scale from viewBox units to the item rect, so the pad lands on
        # the same units the halo bytes used.
        vb = renderer.viewBoxF()
        sx = target_rect.width() / vb.width() if vb.width() > 0 else 1.0
        sy = target_rect.height() / vb.height() if vb.height() > 0 else 1.0
        rect = QRectF(target_rect).adjusted(-extra * sx, -extra * sy,
                                            extra * sx, extra * sy)

        # Rasterise at device resolution: world scale times pixel ratio.
        t = painter.worldTransform()
        scale = math.sqrt(abs(t.determinant())) or 1.0
        device = painter.device()
        dpr = device.devicePixelRatioF() if hasattr(device, "devicePixelRatioF") else 1.0
        px = scale * dpr
        px = round(px * 8) / 8 or 0.125   # quantise so a tiny zoom wobble reuses the image
        w = max(1, min(MAX_IMAGE_SIDE, math.ceil(rect.width() * px)))
        h = max(1, min(MAX_IMAGE_SIDE, math.ceil(rect.height() * px)))
        key = (w, h)
        if key != self._image_key:
            image = QImage(w, h, QImage.Format.Format_ARGB32_Premultiplied)
            image.fill(Qt.GlobalColor.transparent)
            p = QPainter(image)
            p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            self._halo_renderer.render(p, QRectF(0, 0, w, h))
            p.end()
            self._image = image
            self._image_key = key

        painter.save()
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        painter.setOpacity(painter.opacity() * alpha)
        painter.drawImage(rect, self._image)
        painter.restore()
