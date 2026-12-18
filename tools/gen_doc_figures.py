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

GS_STAGES = ("parts", "stretched", "rotated", "wired", "labeled")

#: The coax lead-in: the cut-end coax, so the line reads as continuing off
#: the figure, and how far step 2 stretches it.
GS_COAX = "circuits/µwave/coax and twp/COAX1_MED_LCUT"  # under a library
GS_COAX_STRETCH = 80.0


def build_lcr_coupled(stage: str = "wired", library: str = "SLIDES_3pt",
                      values: bool = False):
    """The Getting Started circuit: a coax feeding a parallel LCR through a
    coupling capacitor, grounded at the bottom.

    *stage* is how far the tutorial has got: ``parts`` (placed, nothing
    wired), ``stretched`` (the coax lengthened), ``rotated`` (the coupling capacitor copied and turned on its
    side), ``wired`` and ``labeled``. Every stage puts each part in the same
    place, so the step figures line up. *library* is ``SLIDES_3pt`` or its
    twin ``PAPER_2pt``. *values* also shows each part's value label, with
    the text the labels tutorial types in. Returns the Diagram.
    """
    from diagrammer.headless import Diagram
    if stage not in GS_STAGES:
        raise ValueError(f"stage must be one of {GS_STAGES}")
    at = GS_STAGES.index(stage)
    lib = f"{library}/circuits"
    d = Diagram()
    d.set_mode("circuits", "paper" if library.startswith("PAPER") else "slides")
    # The three branches, 100 pt apart, tops on y = 0.
    for cid, key, x in (("L", "LCR/IND1", 200), ("C", "LCR/CAP1", 300),
                        ("R", "LCR/RES1", 400)):
        d.add(f"{lib}/{key}", (x, 0), anchor="top", id=cid)
    d.add(f"{lib}/gnds/GND3", (300, 180), anchor="top", id="gnd")
    # The coupling capacitor lies on its side between the coax and the top
    # rail: bottom port at (140, -40), top port at (40, -40).
    if at >= GS_STAGES.index("rotated"):
        d.add(f"{lib}/LCR/CAP1", (140, -40), anchor="bottom", rotation=270,
              id="Cc")
    stretch = GS_COAX_STRETCH if at >= GS_STAGES.index("stretched") else None
    d.add(f"{library}/{GS_COAX}", (0, -40), anchor="right", stretch=stretch, id="coax")
    if at < GS_STAGES.index("wired"):
        return d
    # A top and a bottom rail: a node over and under each branch, joined
    # left to right, so every wire is one straight segment.
    for rail, y, port in (("t", -40, "top"), ("b", 140, "bottom")):
        for cid, x in (("L", 200), ("C", 300), ("R", 400)):
            d.node((x, y), id=f"{rail}{cid}")
            d.connect(cid, port, f"{rail}{cid}", "center")
        d.connect(f"{rail}L", "center", f"{rail}C", "center")
        d.connect(f"{rail}C", "center", f"{rail}R", "center")
    d.connect("bC", "center", "gnd", "top")
    d.connect("Cc", "bottom", "tL", "center")
    d.connect("coax", "right", "Cc", "top")
    if at < GS_STAGES.index("labeled"):
        return d
    for cid, text in (("L", None), ("C", None), ("R", None), ("Cc", "$C_c$")):
        _show_label(d, cid, "name", text)
    if values:
        for cid, text in (("L", "10 nH"), ("C", "1 pF"),
                          ("R", "50 Ω")):
            _show_label(d, cid, "value", text)
    d.text("50 Ω line", (-40, -100),
           size=10 if library.startswith("PAPER") else 14, id="note")
    return d


def _show_label(d, cid: str, slot: str, text: str | None = None) -> None:
    """Switch on a part's label slot, as Right-click ▸ Labels does, through
    the same undo command the app uses."""
    from dataclasses import replace
    from diagrammer.commands.label_command import SetLabelStateCommand
    item = d._items[cid]
    old = item.label_state(slot)
    new = replace(old, shown=True, text=text if text is not None else old.text)
    d.undo_stack.push(SetLabelStateCommand(item, slot, old, new, "Show label"))


EXAMPLES = REPO / "src" / "diagrammer" / "examples"


def _write_diagram(d, out: Path, name: str, dpi: int = 144,
                   example: str | None = None) -> None:
    """PNG and .dgm into *out*; with *example*, also the .dgm as a bundled
    example (File ▸ Examples…) of that name, when writing the real docs."""
    out.mkdir(parents=True, exist_ok=True)
    (out / f"{name}.png").write_bytes(d.render_png(dpi=dpi))
    d.save(out / f"{name}.dgm")
    if example and out.resolve() == DEFAULT_OUT.resolve():
        d.save(EXAMPLES / f"{example}.dgm")


@figure("gs-parts", "diagram")
def fig_gs_parts(out: Path) -> None:
    """Getting Started step 2: the parts placed, nothing wired."""
    _write_diagram(build_lcr_coupled("parts"), out, "gs-parts")


@figure("gs-stretched", "diagram")
def fig_gs_stretched(out: Path) -> None:
    """Getting Started step 2: the coax stretched to length."""
    _write_diagram(build_lcr_coupled("stretched"), out, "gs-stretched")


@figure("gs-rotated", "diagram")
def fig_gs_rotated(out: Path) -> None:
    """Getting Started step 3: the coupling capacitor copied and turned."""
    _write_diagram(build_lcr_coupled("rotated"), out, "gs-rotated")


@figure("lcr-coupled", "diagram")
def fig_lcr_coupled(out: Path) -> None:
    """Getting Started step 4: the circuit wired."""
    _write_diagram(build_lcr_coupled("wired"), out, "lcr-coupled")


@figure("labels-values", "diagram")
def fig_labels_values(out: Path) -> None:
    """Labels tutorial: names and values shown, one value typed as math."""
    _write_diagram(build_lcr_coupled("labeled", values=True), out,
                   "labels-values")


@figure("modes-paper", "diagram")
def fig_modes_paper(out: Path) -> None:
    """Modes tutorial: the Getting Started circuit in Circuits · Paper."""
    _write_diagram(build_lcr_coupled("labeled", library="PAPER_2pt"), out,
                   "modes-paper")


@figure("guide-chat-rc", "diagram")
def fig_guide_chat_rc(out: Path) -> None:
    """docs/guides/schematics-in-chat.md: exactly the script on that page."""
    from diagrammer.headless import Diagram
    d = Diagram()
    lib = "PAPER_2pt/circuits"
    d.add(f"{lib}/µwave/coax and twp/COAX1_MED_LCUT", (0, 0), anchor="right", id="in")
    d.attach(f"{lib}/LCR/RES1", "top", to=("in", "right"), id="R")
    d.node((180, 0), id="out")
    d.connect("R", "bottom", "out", "center")
    d.attach(f"{lib}/LCR/CAP1", "top", to=("out", "center"), direction="down", id="C")
    d.attach(f"{lib}/gnds/GND1", "top", to=("C", "bottom"))
    d.attach(f"{lib}/terminals/terminal_open", "left", to=("out", "center"),
             direction="right", gap=60)
    d.text("$R$", (80, -40))
    d.text("$C$", (140, 80))
    d.text("$v_{out}$", (230, -40))
    _write_diagram(d, out, "guide-chat-rc", dpi=150)


@figure("guide-review-sheet", "ui")
def fig_guide_review_sheet(out: Path) -> None:
    """docs/guides/new-mode-with-claude.md: a review sheet of two shipped
    twin pairs, as review_library draws one for a user's own library. A
    "ui" figure: an image the app draws, with no diagram behind it."""
    from diagrammer.review_sheet import review_sheets
    comps = REPO / "src" / "diagrammer" / "components"
    libs = [comps / "PAPER_2pt", comps / "SLIDES_3pt"]
    review_sheets(libs, out / "guide-review-sheet.png",
                  parts=["PASSIVE/BIAS_TEE1", "LCR/CAP1_VAR"], scale=2.5)


@figure("gs-labeled", "diagram")
def fig_gs_labeled(out: Path) -> None:
    """Getting Started step 5, the finished circuit; also the bundled
    example "Getting Started"."""
    _write_diagram(build_lcr_coupled("labeled"), out, "gs-labeled",
                   example="Getting Started")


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


def _main_window(size=(1100, 680)):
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
        build_lcr_coupled("labeled").save(Path(tmp) / "lcr.dgm")
        app, win = _main_window()
        try:
            win._open_file(str(Path(tmp) / "lcr.dgm"))
            _settle(app)
            win._fit_active_view()
            _settle(app)
            out.mkdir(parents=True, exist_ok=True)
            win.grab().save(str(out / "main-window.png"))
        finally:
            win.close()
            win.deleteLater()
            _settle(app)


@figure("gs-stretch-handles", "ui")
def fig_gs_stretch_handles(out: Path) -> None:
    """The coax selected on the canvas, showing its stretch handles."""
    from PySide6.QtCore import QRectF, Qt
    with tempfile.TemporaryDirectory() as tmp:
        build_lcr_coupled("stretched").save(Path(tmp) / "lcr.dgm")
        app, win = _main_window()
        try:
            win._open_file(str(Path(tmp) / "lcr.dgm"))
            _settle(app)
            coax = next(it for it in win._scene.items()
                        if getattr(getattr(it, "component_def", None), "name",
                                   "") == Path(GS_COAX).name)
            coax.setSelected(True)
            _settle(app)
            # Render the scene around the coax ourselves: the selection
            # outline and the stretch handles are scene items, so they are
            # drawn, and the result does not depend on the window's layout.
            from PySide6.QtGui import QImage, QPainter, QColor
            r = coax.sceneBoundingRect()
            src = QRectF(r.left() - 40, r.top() - 25, r.width() + 80,
                         r.height() + 50)
            scale = 3.0
            img = QImage(int(src.width() * scale), int(src.height() * scale),
                         QImage.Format.Format_ARGB32)
            img.fill(QColor("white"))
            p = QPainter(img)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            win._scene.render(p, QRectF(img.rect()), src)
            p.end()
            out.mkdir(parents=True, exist_ok=True)
            img.save(str(out / "gs-stretch-handles.png"))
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
