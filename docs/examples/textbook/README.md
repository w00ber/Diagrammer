# Textbook (after Budak): an example user mode

A presentation, **Textbook**, added to the shipped Circuits mode, with 20
parts (`BUDAK_2pt`) in the style of A. Budak, *Circuit Theory Fundamentals
and Applications*, plus six transistors the book does not have. How it was
made, with the reviewer's corrections, is
[the worked example](../../guides/emulate-a-book-with-claude.md).

To use it, register this folder: in the app, **Library ▸ Use Library
Folder…** and choose *Use Where It Is*. Then pick *Circuits · Textbook* with
the Mode button.

| File | What |
| --- | --- |
| `budak.yaml` | the manifest (`extends: circuits`) |
| `BUDAK_2pt/` | the parts; generated, do not edit by hand |
| `gen_budak.py` | the generator: change a constant, run it again |
| `STYLE.md` | the measured decisions the constants come from |
| `build_demo_figures.py`, `*.dgm` | the demo figures, built headless |
| `tools/` | measuring aids: `zoom.py` (gridded crop), `stroke_width.py` (line weight by darkness), `overlay.py` (render over photo at the same scale) |
| `figures/` | images used by the worked example |

Its bad twin, broken on purpose, is in
[`../textbook-deranged/`](../textbook-deranged/).
