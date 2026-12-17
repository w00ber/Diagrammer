"""Review sheets: a library's parts drawn the way they behave, for a person
to walk through before the parts are accepted.

A contact sheet (the svg-component skill's) shows parts as pictures. That
is the right view for choosing between drawings, and the wrong one for
accepting a part, because what makes a part work is invisible on the
canvas: where its ports are and which way a wire leaves them, which strokes
are leads (and so take the wire's width), where label slots sit, where it
stretches. This sheet draws all of that, from the app's own parser
(:class:`~diagrammer.models.component_def.ComponentDef`), with twins side by
side at one scale, and pairs it with :func:`review_notes`, a plain-text
table of the same facts and the validator's findings, which is what Claude
walks the user through one part at a time.

Front ends: ``python -m diagrammer.review_sheet``, the MCP server's
``review_library`` tool, and the ``diagrammer-mode`` / ``svg-component``
skills.

Needs Qt (it renders with QSvgRenderer, as the canvas does); call
:func:`diagrammer.headless.ensure_qapp` first, which ``main`` does.
"""

from __future__ import annotations

import math
import re
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QByteArray, QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPen
from PySide6.QtSvg import QSvgRenderer

from diagrammer.models.component_def import ComponentDef

#: Layers the canvas does not draw.
_HIDDEN = ("ports", "labels", "stretch", "snap", "guides")

LEAD_COLOR = QColor("#d81b60")     # leads: magenta, so they read apart
PORT_COLOR = QColor("#00897b")     # a port on the 5 pt grid
OFFGRID_COLOR = QColor("#e53935")  # a port off it
LABEL_COLOR = QColor("#1e63c4")
STRETCH_COLOR = QColor("#ef6c00")
GRID_MINOR = QColor(0, 0, 0, 14)
GRID_MAJOR = QColor(0, 0, 0, 34)

PAD = 46          # px above and below each cell, room for port names
PAD_X = 96        # px either side: label slot names run out sideways
CAPTION_H = 34
HEADER_H = 30


@dataclass(frozen=True)
class Row:
    """One part, by its path inside the library, and its file in each of
    the libraries reviewed (None where that library lacks it)."""
    rel: str
    files: tuple[Path | None, ...]


def _hide(text: str, layers: Sequence[str]) -> str:
    for layer in layers:
        text = re.sub(rf'(<g\b[^>]*\bid="{layer}")',
                      r'\1 display="none"', text)
    return text


def _only_leads(text: str) -> str | None:
    """The SVG with every top-level element but ``<defs>``/``<style>`` and
    the ``leads`` layer removed, or None when it has no leads layer."""
    import xml.etree.ElementTree as ET
    ns = "http://www.w3.org/2000/svg"
    ET.register_namespace("", ns)
    try:
        root = ET.fromstring(text)
    except ET.ParseError:
        return None
    keep = False
    for child in list(root):
        tag = child.tag.rsplit("}", 1)[-1]
        if tag in ("defs", "style"):
            continue
        if tag == "g" and child.get("id") == "leads":
            keep = True
            continue
        root.remove(child)
    return ET.tostring(root, encoding="unicode") if keep else None


def _render(text: str, vb: tuple[float, float, float, float],
            scale: float) -> QImage:
    img = QImage(max(1, math.ceil(vb[2] * scale)),
                 max(1, math.ceil(vb[3] * scale)),
                 QImage.Format.Format_ARGB32_Premultiplied)
    img.fill(Qt.GlobalColor.transparent)
    renderer = QSvgRenderer(QByteArray(text.encode("utf-8")))
    renderer.setViewBox(QRectF(*vb))
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    renderer.render(p, QRectF(0, 0, img.width(), img.height()))
    p.end()
    return img


def _tint(img: QImage, color: QColor) -> QImage:
    p = QPainter(img)
    p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceIn)
    p.fillRect(img.rect(), color)
    p.end()
    return img


def rows_for(libraries: Sequence[Path],
             parts: Sequence[str] | None = None) -> list[Row]:
    """Pair the parts of *libraries* by path inside each (twins share it),
    else by a unique file name, in the first library's order. *parts*
    keeps only rows whose path contains one of the strings."""
    from diagrammer.svglint.twins import find_twin
    keyed = []
    for lib in libraries:
        keyed.append({p.relative_to(lib).as_posix(): p
                      for p in sorted(lib.rglob("*.svg"))
                      if not any(s.startswith(".")
                                 for s in p.relative_to(lib).parts)})
    rows: list[Row] = []
    taken: list[set[str]] = [set() for _ in libraries]
    for i, keys in enumerate(keyed):
        for rel in keys:
            if rel in taken[i]:
                continue
            files: list[Path | None] = []
            for j, other in enumerate(keyed):
                match = rel if j == i else find_twin(rel, other)
                if match is not None and match not in taken[j]:
                    taken[j].add(match)
                    files.append(other[match])
                else:
                    files.append(None)
            rows.append(Row(rel, tuple(files)))
    if parts:
        folded = [s.casefold() for s in parts]
        rows = [r for r in rows if any(s in r.rel.casefold() for s in folded)]
    return rows


def _verdicts(paths: Sequence[Path]) -> dict[Path, object]:
    from diagrammer.svglint.batch import scan_paths
    return {r.path: r for r in scan_paths(paths)}


def _draw_cell(p: QPainter, x0: float, y0: float, path: Path,
               cdef: ComponentDef, scale: float, report) -> None:
    text = path.read_text(encoding="utf-8", errors="replace")
    vx, vy, vw, vh = cdef.viewbox
    w, h = vw * scale, vh * scale

    def at(px: float, py: float) -> QPointF:
        return QPointF(x0 + (px - vx) * scale, y0 + (py - vy) * scale)

    # 5 pt grid, 20 pt major (the house port grid), over the viewBox.
    for k in range(math.floor(vx / 5), math.ceil((vx + vw) / 5) + 1):
        gx = k * 5
        p.setPen(QPen(GRID_MAJOR if k % 4 == 0 else GRID_MINOR, 1))
        p.drawLine(at(gx, vy), at(gx, vy + vh))
    for k in range(math.floor(vy / 5), math.ceil((vy + vh) / 5) + 1):
        gy = k * 5
        p.setPen(QPen(GRID_MAJOR if k % 4 == 0 else GRID_MINOR, 1))
        p.drawLine(at(vx, gy), at(vx + vw, gy))
    pen = QPen(QColor("#9e9e9e"), 1, Qt.PenStyle.DashLine)
    p.setPen(pen)
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawRect(QRectF(x0, y0, w, h))

    # The part as the canvas draws it, then its leads in magenta on top.
    p.drawImage(QPointF(x0, y0), _render(_hide(text, _HIDDEN), cdef.viewbox,
                                         scale))
    leads_only = _only_leads(text)
    if leads_only is not None:
        leads = _render(leads_only, cdef.viewbox, scale)
        p.drawImage(QPointF(x0, y0), _tint(leads, LEAD_COLOR))

    small = QFont()
    small.setPixelSize(11)
    p.setFont(small)

    # Stretch break lines.
    p.setPen(QPen(STRETCH_COLOR, 1.5, Qt.PenStyle.DashLine))
    if cdef.stretch_h_pos is not None:
        p.drawLine(at(vx, cdef.stretch_h_pos), at(vx + vw, cdef.stretch_h_pos))
    if cdef.stretch_v_pos is not None:
        p.drawLine(at(cdef.stretch_v_pos, vy), at(cdef.stretch_v_pos, vy + vh))

    # Label slots: a small diamond and the slot's name.
    for lab in cdef.labels:
        c = at(lab.x, lab.y)
        p.setPen(QPen(LABEL_COLOR, 1.5))
        p.setBrush(Qt.BrushStyle.NoBrush)
        d = 4.0
        p.drawPolygon([QPointF(c.x(), c.y() - d), QPointF(c.x() + d, c.y()),
                       QPointF(c.x(), c.y() + d), QPointF(c.x() - d, c.y())])
        tag = lab.name + (f" “{lab.default_text}”" if lab.default_text
                          else "")
        tw = p.fontMetrics().horizontalAdvance(tag)
        tx = c.x() - 6 - tw if lab.direction == "left" else c.x() + 6
        p.drawText(QPointF(tx, c.y() - 6), tag)

    # Ports: a ring on the port, an arrow the way a wire leaves it, and the
    # name (and kind). Red when the port is off the 5 pt grid.
    for port in cdef.ports:
        c = at(port.x, port.y)
        on_grid = (abs(port.x / 5 - round(port.x / 5)) < 0.02
                   and abs(port.y / 5 - round(port.y / 5)) < 0.02)
        color = PORT_COLOR if on_grid else OFFGRID_COLOR
        p.setPen(QPen(color, 2))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawEllipse(c, 5, 5)
        dx, dy = port.approach_dx, port.approach_dy
        n = math.hypot(dx, dy)
        if n > 1e-9:
            dx, dy = dx / n, dy / n
            tip = QPointF(c.x() + dx * 22, c.y() + dy * 22)
            p.drawLine(QPointF(c.x() + dx * 6, c.y() + dy * 6), tip)
            for ang in (2.6, -2.6):
                ca, sa = math.cos(ang), math.sin(ang)
                p.drawLine(tip, QPointF(tip.x() + 6 * (dx * ca - dy * sa),
                                        tip.y() + 6 * (dx * sa + dy * ca)))
        name = port.name + (f" [{port.kind}]" if port.kind else "")
        tx = c.x() + (8 if dx <= 0.5 else -8 - p.fontMetrics().horizontalAdvance(name))
        ty = c.y() + (16 if dy <= 0 else -8)
        p.setPen(color)
        p.drawText(QPointF(tx, ty), name)

    # Caption: file, size, verdict.
    verdict = getattr(report, "verdict", "?")
    nerr = len(getattr(report, "errors", ()))
    nwarn = len(getattr(report, "warnings", ()))
    tag = {"ok": "ok", "warn": f"{nwarn} warning(s)",
           "fail": f"FAIL: {nerr} error(s)"}.get(verdict, verdict)
    p.setPen(QColor("#c62828") if verdict == "fail" else QColor("#333333"))
    p.drawText(QPointF(x0, y0 + h + 30),
               f"{path.name} · {vw:g}×{vh:g} · {tag}")


def review_sheets(libraries: Sequence[Path], out: Path, *,
                  parts: Sequence[str] | None = None, scale: float = 3.0,
                  rows_per_page: int = 8,
                  rows: Sequence[Row] | None = None) -> list[Path]:
    """Draw review sheets for *libraries* (twins side by side, in the order
    given) and write them as PNG: *out* itself for one page, else
    ``out-1.png``, ``out-2.png`` ... Returns the files written. *rows*
    (from :func:`rows_for`) picks the parts instead of *parts*."""
    rows = list(rows) if rows is not None else rows_for(libraries, parts)
    if not rows:
        raise ValueError("no parts to review in "
                         + ", ".join(str(lib) for lib in libraries))
    files = [f for r in rows for f in r.files if f is not None]
    reports = _verdicts(files)
    defs = {f: ComponentDef.from_svg(f) for f in files}
    col_w = []
    for j in range(len(libraries)):
        widths = [defs[r.files[j]].viewbox[2] * scale
                  for r in rows if r.files[j] is not None]
        col_w.append(max([200.0, *widths]) + 2 * PAD_X)
    pages = [rows[i:i + rows_per_page]
             for i in range(0, len(rows), rows_per_page)]
    written: list[Path] = []
    for n, page in enumerate(pages, 1):
        row_h = [max([60.0] + [defs[f].viewbox[3] * scale
                               for f in r.files if f is not None])
                 + 2 * PAD + CAPTION_H for r in page]
        width = max(int(sum(col_w)) + 20, 560)
        height = int(HEADER_H + sum(row_h) + 50)
        img = QImage(width, height, QImage.Format.Format_ARGB32_Premultiplied)
        img.fill(QColor("white"))
        p = QPainter(img)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        head = QFont()
        head.setPixelSize(14)
        head.setBold(True)
        p.setFont(head)
        x = 10.0
        for lib, cw in zip(libraries, col_w):
            p.setPen(QColor("#222222"))
            p.drawText(QPointF(x + PAD_X, 22), lib.name)
            x += cw
        y = float(HEADER_H)
        for r, rh in zip(page, row_h):
            p.setFont(head)
            p.setPen(QColor("#555555"))
            p.drawText(QPointF(10, y + 18), r.rel.rsplit(".svg", 1)[0])
            x = 10.0
            for f, cw in zip(r.files, col_w):
                if f is None:
                    small = QFont()
                    small.setPixelSize(12)
                    p.setFont(small)
                    p.setPen(QColor("#9e9e9e"))
                    p.drawText(QPointF(x + PAD_X, y + PAD + 20), "(no twin)")
                else:
                    _draw_cell(p, x + PAD_X, y + PAD, f, defs[f], scale,
                               reports.get(f))
                x += cw
            p.setPen(QPen(QColor("#e0e0e0"), 1))
            p.drawLine(QPointF(0, y + rh), QPointF(width, y + rh))
            y += rh
        legend = QFont()
        legend.setPixelSize(11)
        p.setFont(legend)
        p.setPen(QColor("#555555"))
        p.drawText(QPointF(10, height - 30),
                   "magenta: leads · ring + arrow: port, and the way a wire "
                   "leaves it (red: off the 5 pt grid)")
        p.drawText(QPointF(10, height - 14),
                   "diamond: label slot · orange dash: stretch line · grid "
                   "5 pt, darker every 20 pt"
                   + (f" · page {n} of {len(pages)}" if len(pages) > 1
                      else ""))
        p.end()
        target = out if len(pages) == 1 else out.with_name(
            f"{out.stem}-{n}{out.suffix or '.png'}")
        target.parent.mkdir(parents=True, exist_ok=True)
        img.save(str(target))
        written.append(target)
    return written


def _fmt(v: float | None) -> str:
    return "-" if v is None else f"{v:g}"


def review_notes(libraries: Sequence[Path],
                 parts: Sequence[str] | None = None,
                 rows: Sequence[Row] | None = None) -> str:
    """The facts a person accepts a part on, as text, one block per part:
    each port (position, which way a wire leaves, kind, lead width), each
    label slot (default text, size, growth), stretch, and the validator's
    findings. Twins are listed together so a difference stands out."""
    from diagrammer.headless import _direction_name
    rows = list(rows) if rows is not None else rows_for(libraries, parts)
    files = [f for r in rows for f in r.files if f is not None]
    reports = _verdicts(files)
    out: list[str] = []
    for r in rows:
        out.append(f"## {r.rel.rsplit('.svg', 1)[0]}")
        for lib, f in zip(libraries, r.files):
            if f is None:
                out.append(f"- {lib.name}: no twin")
                continue
            cdef = ComponentDef.from_svg(f)
            rep = reports.get(f)
            prof = getattr(rep, "profile", None)
            vx, vy, vw, vh = cdef.viewbox
            out.append(f"- {lib.name}: {f.name}, {vw:g}×{vh:g} pt, "
                       f"checked as {getattr(prof, 'label', '?')} "
                       f"(lead {_fmt(getattr(prof, 'lead_width', None))}, "
                       f"grid {_fmt(getattr(prof, 'grid', None))})")
            for port in cdef.ports:
                out.append(
                    f"  - port {port.name}: ({port.x:g}, {port.y:g}), wire "
                    f"leaves {_direction_name(port.approach_dx, port.approach_dy)}"
                    + (f", kind {port.kind}" if port.kind else "")
                    + (f", lead {port.lead_width:g}" if port.lead_width
                       else ", no lead")
                    + (f", stretch {port.stretch}" if port.stretch != "follow"
                       else ""))
            for lab in cdef.labels:
                out.append(
                    f"  - label {lab.name}: at ({lab.x:g}, {lab.y:g}), grows "
                    f"{lab.direction}"
                    + (f", default {lab.default_text!r}" if lab.default_text
                       else "")
                    + (f", {lab.font_size:g} pt" if lab.font_size else ""))
            axes = [a for a, on in (("horizontal", cdef.stretch_v_pos is not None),
                                    ("vertical", cdef.stretch_h_pos is not None))
                    if on]
            if axes:
                out.append(f"  - stretches {' and '.join(axes)}")
            if cdef.decorative:
                out.append("  - decorative: resizes freely, no ports")
            for finding in getattr(rep, "findings", ()):
                out.append(f"  - {finding.severity}: {finding.message}")
        out.append("")
    return "\n".join(out)


def main(argv: Sequence[str] | None = None) -> int:
    import argparse
    ap = argparse.ArgumentParser(
        prog="python -m diagrammer.review_sheet",
        description=("Draw a review sheet of one library, or of twin "
                     "libraries side by side: ports with the way wires "
                     "leave them, leads, label slots and stretch lines, "
                     "with the validator's verdict under each part."))
    ap.add_argument("libraries", nargs="+", type=Path,
                    help="library folders, e.g. BREW_2pt BREW_3pt")
    ap.add_argument("-o", "--out", type=Path, default=Path("review.png"))
    ap.add_argument("--part", action="append",
                    help="only parts whose path contains this; repeat")
    ap.add_argument("--scale", type=float, default=3.0,
                    help="pixels per point (default 3)")
    ap.add_argument("--rows", type=int, default=8, help="parts per page")
    ap.add_argument("--notes", action="store_true",
                    help="also print the per-part notes")
    args = ap.parse_args(argv)
    from diagrammer.headless import ensure_qapp
    ensure_qapp()
    for path in review_sheets(args.libraries, args.out, parts=args.part,
                              scale=args.scale, rows_per_page=args.rows):
        print(path)
    if args.notes:
        print(review_notes(args.libraries, args.part))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
