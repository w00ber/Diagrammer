# Schematics in a Claude chat

In a claude.ai chat with code execution turned on, Claude has a small Linux
computer of its own (a sandbox) where it can install software and run it.
It can install Diagrammer there and draw schematics with it, then show you
the picture in the chat or use it in an artifact. Nothing is installed on
your computer, and you don't need the app.

The result uses the same parts as the app, so it looks like a figure you
drew by hand rather than ASCII art or a generic plotting library's lines.

![A schematic Claude drew with Diagrammer's headless API](../../src/diagrammer/docs/figures/guide-chat-rc.png)

## Ask for it

Turn on code execution (in claude.ai, **Settings ▸ Capabilities**), then ask,
for example:

> Install Diagrammer in your sandbox with
> `pip install "diagrammer @ git+https://github.com/w00ber/Diagrammer"` and
> use its headless API (`diagrammer.headless.Diagram`, documented in its
> `docs/mcp.md`) to draw a series RC low-pass filter fed from a coax, in the
> PAPER_2pt library. Render it to PNG and show it to me.

Claude installs the package (under a minute; PySide6 is the large part),
writes a short script, renders, and shows the image. Ask for SVG instead of
PNG if you want to edit it elsewhere, or for the `.dgm` to open it in the
app and keep working by hand.

## What the script looks like

This is all it takes; Claude writes something similar:

```python
from diagrammer.headless import Diagram, ensure_qapp

ensure_qapp()                      # a Qt application with no window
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
open("rc.png", "wb").write(d.render_png(dpi=150))
d.export("rc.svg")                 # or .pdf
d.save("rc.dgm")                   # opens in the app
```

`add` places a part so a named port lands on a point; `attach` places the
next part beside a port and wires it; `connect` wires two existing ports;
`node` makes a junction; `text` adds a label, with `$...$` for math. The
part names are the library's: `search` and `describe` list them and their
ports.

## If the install fails

The install and the script above were tested in a plain Linux container
like Claude's, but not in the claude.ai sandbox itself, which may differ.
What can go wrong, and the fix for each:

- **`ImportError: libEGL.so.1`** (or `libGL`, `libxkbcommon`): Qt needs a few
  system libraries even with no screen. Ask Claude to run
  `apt-get install -y libegl1 libgl1 libxkbcommon0 libfontconfig1` and try
  again.
- **The download is refused**: the sandbox's network may not reach GitHub.
  Then this route is unavailable in that chat; the [MCP route](sketch-to-dgm.md)
  runs on your own computer instead.
- **`QT_QPA_PLATFORM`** errors about a display: set
  `QT_QPA_PLATFORM=offscreen` before starting Python. `ensure_qapp()` sets
  it for you when it creates the application.

## Same thing on your own machine

With the source installed ([Installing from source](install-from-source.md)),
the same script runs locally, which is handy for generating many figures
from data. For Claude to draw interactively on your machine, use the MCP
server instead: [From a sketch to a .dgm](sketch-to-dgm.md).
