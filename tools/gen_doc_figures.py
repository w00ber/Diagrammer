#!/usr/bin/env python
"""Regenerate the figures in the in-app tutorial and help.

Every figure a doc uses is built here from code, so a change to a part, a
wire rule or the window layout reaches the docs by running this script
instead of by someone re-taking screenshots. There are two kinds:

* **diagram** figures are built with the headless API
  (:class:`diagrammer.headless.Diagram`) and rendered the way an export is.
  Each also writes its ``.dgm``, so a tutorial can offer "open the finished
  diagram" from the same source.
* **ui** figures build a real ``MainWindow`` offscreen, put it in a state,
  and grab a widget (the whole window, the library panel, a dialog).

Output goes to ``src/diagrammer/docs/figures/`` so it ships with the app.
The run is isolated from the person running it: ``HOME`` points at an empty
temporary directory before Diagrammer is imported, so their settings,
forked components and modes never leak into a shipped figure.

    python tools/gen_doc_figures.py              # all figures
    python tools/gen_doc_figures.py lcr-coupled  # just these
    python tools/gen_doc_figures.py --list
    python tools/gen_doc_figures.py --out /tmp/figs

Run it before a release, or whenever a change makes a figure wrong, and
commit the PNGs. Rendered text depends on the platform's fonts, so the
output is not byte-identical across machines; tests check that every figure
builds and that every ``figures/`` image a doc names has a recipe here, not
that the pixels match.

GIFs are deliberately not generated: Qt's help browser shows only the first
frame of an animated GIF, so animation is for the GitHub guides only, and
those are recorded by hand.

To add a figure: write a function taking the output directory, decorate it
with ``@figure("name", kind)``, and reference ``figures/<name>.png`` from the
doc.
"""

from __future__ import annotations

import argparse
import os
import sys
import tempfile
from pathlib import Path
from typing import Callable

REPO = Path(__file__).resolve().parent.parent
DEFAULT_OUT = REPO / "src" / "diagrammer" / "docs" / "figures"

# name -> (kind, builder)
FIGURES: dict[str, tuple[str, Callable[[Path], None]]] = {}


def figure(name: str, kind: str):
    if kind not in ("diagram", "ui"):
        raise ValueError(f"kind must be 'diagram' or 'ui', not {kind!r}")

    def deco(fn: Callable[[Path], None]):
        FIGURES[name] = (kind, fn)
        fn.figure_name = name
        return fn
    return deco


def isolate_home() -> Path:
    """Point HOME (and USERPROFILE) at an empty temporary directory.

    Must run before anything from ``diagrammer`` is imported: the settings
    singleton reads ``~/.diagrammer/settings.json`` at import time.
    """
    home = Path(tempfile.mkdtemp(prefix="diagrammer-figs-home-"))
    os.environ["HOME"] = str(home)
    os.environ["USERPROFILE"] = str(home)
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    return home


# ---------------------------------------------------------------------------
# Diagram figures
# ---------------------------------------------------------------------------

def build_lcr_coupled():
    """The Getting Started circuit: a coax feeding a parallel LCR through a
    coupling capacitor, grounded at the bottom. Returns the Diagram."""
    from diagrammer.headless import Diagram
    lib = "SLIDES_3pt/circuits"
    d = Diagram()
    d.set_mode("circuits", "slides")
    # The three branches, 100 pt apart, tops on y = 0.
    for cid, key, x in (("L", "LCR/IND1", 200), ("C", "LCR/CAP1", 300),
                        ("R", "LCR/RES1", 400)):
        d.add(f"{lib}/{key}", (x, 0), anchor="top", id=cid)
    # A top and a bottom rail: a node over and under each branch, joined
    # left to right, so every wire is one straight segment.
    for rail, y, port in (("t", -40, "top"), ("b", 140, "bottom")):
        for cid, x in (("L", 200), ("C", 300), ("R", 400)):
            d.node((x, y), id=f"{rail}{cid}")
            d.connect(cid, port, f"{rail}{cid}", "center")
        d.connect(f"{rail}L", "center", f"{rail}C", "center")
        d.connect(f"{rail}C", "center", f"{rail}R", "center")
    d.attach(f"{lib}/gnds/GND3", "top", to=("bC", "center"),
             direction="down", id="gnd")
    # Coupling capacitor, turned on its side, then the coax feeding it.
    d.attach(f"{lib}/LCR/CAP1", "bottom", to=("tL", "center"),
             direction="left", gap=60, id="Cc")
    d.attach(f"{lib}/µwave/coax and twp/COAX1_MED", "right", to=("Cc", "top"),
             id="coax")
    return d


def _write_diagram(d, out: Path, name: str, dpi: int = 144) -> None:
    out.mkdir(parents=True, exist_ok=True)
    (out / f"{name}.png").write_bytes(d.render_png(dpi=dpi))
    d.save(out / f"{name}.dgm")


@figure("lcr-coupled", "diagram")
def fig_lcr_coupled(out: Path) -> None:
    _write_diagram(build_lcr_coupled(), out, "lcr-coupled")


# ---------------------------------------------------------------------------
# UI figures
# ---------------------------------------------------------------------------

def _settle(app, ms: int = 50) -> None:
    from PySide6.QtCore import QEventLoop, QTimer
    for _ in range(3):
        loop = QEventLoop()
        QTimer.singleShot(ms, loop, loop.quit)
        loop.exec()
        app.processEvents()


def _main_window(size=(1280, 800)):
    from diagrammer.headless import ensure_qapp
    app = ensure_qapp()
    from diagrammer.main_window import MainWindow
    win = MainWindow()
    win.resize(*size)
    win.show()
    _settle(app)
    return app, win


@figure("main-window", "ui")
def fig_main_window(out: Path) -> None:
    """The whole window with the Getting Started circuit open: the library
    panel on the left (in Circuits · Slides), the canvas, the properties."""
    with tempfile.TemporaryDirectory() as tmp:
        build_lcr_coupled().save(Path(tmp) / "lcr.dgm")
        app, win = _main_window()
        try:
            win._open_file(str(Path(tmp) / "lcr.dgm"))
            _settle(app)
            out.mkdir(parents=True, exist_ok=True)
            win.grab().save(str(out / "main-window.png"))
        finally:
            win.close()
            win.deleteLater()
            _settle(app)


# ---------------------------------------------------------------------------

def run(names: list[str] | None, out: Path) -> list[Path]:
    """Build the named figures (all when *names* is empty) into *out*."""
    unknown = [n for n in names or () if n not in FIGURES]
    if unknown:
        raise SystemExit(f"unknown figure(s): {', '.join(unknown)}; "
                         f"see --list")
    from diagrammer.headless import ensure_qapp
    ensure_qapp()
    written = []
    for name in names or list(FIGURES):
        kind, fn = FIGURES[name]
        fn(out)
        written.append(out / f"{name}.png")
        print(f"  {kind:7s} {name}.png")
    return written


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("names", nargs="*", help="figures to build (default all)")
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT)
    ap.add_argument("--list", action="store_true", help="list the figures")
    args = ap.parse_args(argv)
    if args.list:
        for name, (kind, fn) in FIGURES.items():
            doc = (fn.__doc__ or "").strip().split("\n")[0]
            print(f"{name:24s} {kind:8s} {doc}")
        return 0
    run(args.names, args.out)
    return 0


if __name__ == "__main__":
    isolate_home()
    sys.path.insert(0, str(REPO / "src"))
    sys.exit(main())
