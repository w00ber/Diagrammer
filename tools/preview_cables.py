#!/usr/bin/env python3
"""Render the routable-cable renderer (items/cable_render.py) on a sheet of
test routes: 90 and 45 degree turns, odd angles, a curve, sharp corners,
swapped and cut ends, and "..." breaks. For eyeballing the geometry while the
cable item is being built; not a doc figure.

    QT_QPA_PLATFORM=offscreen python tools/preview_cables.py [out.png]
"""
from __future__ import annotations

import math
import sys

from PySide6.QtCore import QPointF, QRectF
from PySide6.QtGui import (
    QColor,
    QFont,
    QGuiApplication,
    QImage,
    QPainter,
    QPainterPath,
    QPen,
)

from diagrammer.items.cable_render import (
    END_BACK,
    END_CUT,
    END_FACE,
    PAPER_COAX,
    PAPER_TWISTED_PAIR,
    coax_geometry,
    filleted_path,
    paint_coax,
    paint_twisted_pair,
    twisted_pair_geometry,
)

PANEL_W, PANEL_H = 300, 250
SCALE = 3


def _routes():
    c45 = math.cos(math.pi / 4)
    turn90 = [(40, 70), (190, 70), (190, 230)]
    turn45 = [(30, 190), (140, 190), (140 + 110 * c45, 190 - 110 * c45)]
    odd = [(30, 215), (100, 215), (150, 95), (270, 95), (180, 175)]
    curve = QPainterPath(QPointF(30, 200))
    curve.cubicTo(QPointF(150, 200), QPointF(150, 70), QPointF(275, 70))
    return turn90, turn45, odd, curve


def _path(route, radius):
    if isinstance(route, QPainterPath):
        return route
    return filleted_path([QPointF(*p) for p in route], radius)


def main(out: str) -> None:
    app = QGuiApplication.instance() or QGuiApplication(sys.argv)  # noqa: F841
    turn90, turn45, odd, curve = _routes()
    rows = [
        ("coax", [(turn90, 30, {}), (turn45, 30, {}), (odd, 30, {}), (curve, 0, {})]),
        ("coax", [(turn90, 0, {}), (turn90, 30, {"ends": (END_FACE, END_BACK)}),
                  (turn90, 30, {"breaks": (0.25,)}), (curve, 0, {"breaks": (0.5,), "ends": (END_CUT, END_FACE)})]),
        ("pair", [(turn90, 20, {}), (turn45, 20, {}), (odd, 20, {}), (curve, 0, {})]),
        ("pair", [(turn90, 0, {}), (turn90, 3, {}), (turn90, 20, {"breaks": (0.25,)}), (curve, 0, {"breaks": (0.5,)})]),
    ]
    img = QImage(PANEL_W * 4 * SCALE, PANEL_H * len(rows) * SCALE, QImage.Format.Format_ARGB32)
    img.fill(QColor("white"))
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.scale(SCALE, SCALE)
    font = QFont()
    font.setPixelSize(9)
    p.setFont(font)
    for r, (kind, cells) in enumerate(rows):
        for c, (route, radius, kw) in enumerate(cells):
            p.save()
            p.translate(c * PANEL_W, r * PANEL_H)
            p.setPen(QPen(QColor(232, 236, 242), 0.5))
            for x in range(0, PANEL_W, 20):
                p.drawLine(QPointF(x, 0), QPointF(x, PANEL_H - 20))
            for y in range(0, PANEL_H - 19, 20):
                p.drawLine(QPointF(0, y), QPointF(PANEL_W - 20, y))
            path = _path(route, radius)
            if kind == "coax":
                geo = coax_geometry(path, PAPER_COAX, **kw)
                paint_coax(p, geo, PAPER_COAX)
                ports = [q for q in geo.ports if q is not None]
            else:
                geo = twisted_pair_geometry(path, PAPER_TWISTED_PAIR, **kw)
                paint_twisted_pair(p, geo, PAPER_TWISTED_PAIR)
                ports = [q for pair in geo.ports for q in pair]
            p.setPen(QPen(QColor(204, 102, 102, 160), 0))
            p.setBrush(QColor(204, 102, 102, 120))
            for q in ports:
                p.drawEllipse(QRectF(q.x() - 3, q.y() - 3, 6, 6))
            p.setPen(QColor("#333"))
            label = f"{kind}  R={radius}  " + " ".join(f"{k}={v}" for k, v in kw.items())
            p.drawText(QPointF(4, PANEL_H - 8), label)
            p.restore()
    p.end()
    img.save(out)
    print(out)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "cable_preview.png")
