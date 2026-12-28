# Driving Diagrammer from Claude (MCP)

Diagrammer ships an [MCP](https://modelcontextprotocol.io) server so Claude can
build a diagram from the component library, look at it, and save a `.dgm` you
then finish by hand in the app. It runs locally over stdio, with no window, and
edits the scene through the same undo commands as the mouse — so the file it
writes is an ordinary diagram.

Status: **experimental.** The tool set is small and will change. Treat what it
draws as a starting point: it gets the parts, the wiring and the labels in
place, and you tidy spacing and details in the app. See
[Drawing from a picture](#drawing-from-a-picture) for worked examples.

## With the packaged app

`Diagrammer.app` and the Windows download contain the server, so nothing else
has to be installed. In the app, choose **Help ▸ Connect to Claude…**:

- **Claude Desktop**: press **Connect**, then quit Claude Desktop completely
  and reopen it. Connect adds one entry to Claude Desktop's own config file,
  leaves the rest of it as it was, and keeps the previous version beside it
  as `claude_desktop_config.json.diagrammer-backup`. **Disconnect** removes
  the entry.
- **Claude Code**: copy the command shown there and run it once in a terminal.

Claude starts the program at the path it was given, so **if you move the app,
connect again**. On macOS, move the app to Applications first: until you do,
macOS may run it from a temporary location, and the dialog refuses to connect.
On Windows, quit Claude before replacing the `Diagrammer` folder with a newer
version, because Claude keeps the server's files open.

To set it up by hand, the program is
`/Applications/Diagrammer.app/Contents/MacOS/diagrammer-mcp` on macOS, and
`diagrammer-mcp.exe` beside `Diagrammer.exe` on Windows. Use that path in
[Connect it](#connect-it) below.

**If Diagrammer doesn't appear in Claude Desktop** after a full restart and
you use a work or school account, your organization may have turned off local
MCP servers. Only its administrator can change that.

## Install from source

```bash
~/miniforge3/envs/CMT/bin/pip install -e ".[mcp]"
```

This adds the `mcp` SDK (1.x and 2.x both work) and a `diagrammer-mcp` command.
`python -m diagrammer.mcp_server` starts the same server, if the entry point
is not on the `PATH` a client sees.

## Connect it

**Claude Code** (from any directory):

```bash
claude mcp add diagrammer -- ~/miniforge3/envs/CMT/bin/diagrammer-mcp
```

From source, **Help ▸ Connect to Claude…** works too, and registers the Python
that is running the app. By hand:

**Claude Desktop** — add to `~/Library/Application Support/Claude/claude_desktop_config.json`:

```json
{
  "mcpServers": {
    "diagrammer": {
      "command": "/Users/<you>/miniforge3/envs/CMT/bin/diagrammer-mcp"
    }
  }
}
```

(**Settings → Developer → Edit Config** opens this file.) Use the absolute
path: Desktop does not activate conda or read your shell's `PATH`. Then quit
Desktop fully (⌘Q — closing the window is not enough) and reopen it. The tools
menu in a new chat should list `diagrammer`; if not, read
`~/Library/Logs/Claude/mcp-server-diagrammer.log`.

The plain claude.ai web chat cannot reach a local server.

## What Claude gets

| Tool | Does |
| ---- | ---- |
| `new_diagram` | Discard the current diagram and start an empty one; `mode` / `presentation` record what it is drawn for (saved in the `.dgm`) |
| `list_modes` | The drawing modes, their presentations and libraries with lead widths, the shared libraries, and each mode's `port_kinds` |
| `list_wire_styles` | Named wire styles per mode (Solid, Dashed, Dotted, ...) for `connect`'s `style` |
| `list_categories` | Every folder of the catalogue with counts, and which library roots are loaded — the first call from a sketch |
| `search_components`, `describe_component` | Find parts by key or description (reports `total` and `truncated`); list ports with the direction each lead points and any port `kind` |
| `add_component` | Place a part so a chosen port (or its centre) lands on a point; `stretch=` lengthens it first |
| `stretch_component` | Lengthen or shorten a placed part, keeping one port in place; wires follow |
| `attach_component` | Place a part next to an existing port, turned to face it, and wire them — chains are repeated calls |
| `add_node`, `connect` | T-junctions; wires between existing ports |
| `add_text` | Labels; `$...$` is LaTeX |
| `move`, `remove`, `undo` | Fix layout; wires on a moved part follow it |
| `get_diagram`, `render` | Inspect as JSON; see it as a PNG |
| `save_diagram`, `export_diagram`, `open_diagram` | `.dgm`; `.pdf`/`.svg`/`.png`; reopen a `.dgm` |
| `authoring_guide` | Where a user's own library, presentation or mode goes, and the style brief to run with them before drawing |
| `check_library` | Re-read the libraries and modes, then check the user's manifests, their twin sets, and svglint over given library folders |
| `review_library` | A review sheet (ports, leads, label slots, stretch, verdicts; twins side by side) and its notes, a page at a time, to walk the user through |

Options that change what a tool does (the docstrings have the rest):

- **`attach_component`**: `gap` is how far out from the existing port the new
  one lands, default 40 (two grid steps). `direction` (`right`, `left`, `up`,
  `down`) sets which way to step out, and is required when attaching to a node
  or to a port whose lead has no direction. `wire=false` places without
  wiring. With `gap=0` the ports coincide and the wire is zero-length:
  touching ports are not connected unless a wire joins them.
- **`connect`**: `routing` is `ortho` (default, horizontal and vertical only),
  `ortho_45`, or `direct` (straight). `style` names a wire style of the mode
  the wire starts in (`dashed`), or a full key from another mode
  (`circuits/dashed`); without it the wire is the mode's default, solid and
  matching its leads. `get_diagram` reports each wire's `style` and `dash`.
  A port with a kind (a flange) starts the wire in its kind's style. If the
  ends' kinds don't mate the wire is still drawn, and `connect`,
  `attach_component` and `get_diagram` return `warnings`, which Claude is
  told to pass on to the user.
- **`move`**: either `x`, `y`, which puts the item's `anchor` port (or its
  centre) on that point, or `dx`, `dy`, which shifts it.
- **`add_node`**: the junction dot is drawn only where three or more wires
  meet, as in the app.
- **`render`**: `dpi`, default 96.
- **`save_diagram`** always writes `.dgm`: any other suffix is replaced, so
  `rc.png` is saved as `rc.dgm`. Use `export_diagram` for images.
- **`add_text`** takes its font, size and colour from your app settings
  (`~/.diagrammer/settings.json`), like a label placed by hand; `size`
  overrides the size.

The server's instructions tell Claude the coordinate conventions and to render
and look before it is done. The same operations are a plain Python API in
`diagrammer.headless.Diagram`, for scripts:

```python
from diagrammer.headless import Diagram
d = Diagram()
d.add("PAPER_2pt/circuits/LCR/CAP1", (0, 0), anchor="top", id="C")
d.attach("PAPER_2pt/circuits/gnds/GND1", "top", to=("C", "bottom"))
d.save("~/Desktop/rc.dgm")
```

## Drawing from a picture

The most useful thing to do with the server is to hand Claude a picture, such as
a whiteboard photo, a pencil sketch, or a figure from a paper, and get back a
`.dgm` with the circuit already laid out. **The result is not perfect.** It is
good for setting up the baseline geometry, meaning which parts, how they are
wired, and roughly where they sit, and you then tweak it by hand. That is
usually the slow part of drawing a schematic from scratch.

In Claude Desktop, attach the image to the chat. In Claude Code, paste it or
give its path. The prompt can be very short: both examples below were drawn
from a one-line request, and in both Claude picked the `PAPER_2pt` library on
its own.

### Example 1: a hand sketch

A hand-drawn RCSJ junction chain:

![Hand sketch of an RCSJ junction chain](mcp-examples/rcsj_chain_sketch.png)

The prompt, with the sketch attached:

> Do you have access to the Diagrammer MCP? Can you reproduce this figure as
> Diagrammer file?

Result, as exported from the saved `.dgm`
([rcsj_chain.dgm](mcp-examples/rcsj_chain.dgm)):

![Diagrammer rendering of the RCSJ chain](mcp-examples/rcsj_chain.png)

The handwriting was read into proper labels ($R_0$, $C_{J0}$, $\delta_0$, …),
and the "NODE" arrows became text labels on the rail.

### Example 2: redrawing a published figure

Fig. 14(b) of O. Naaman and J. Aumentado, "Synthesis of parametrically coupled
networks", *PRX Quantum* **3**, 020201 (2022):

![Original figure: a filter network with a central dc SQUID](mcp-examples/naaman2022_fig14b_original.png)

The prompt:

> Ok- now try to reproduce Fig14(b) of the Naaman and Aumentado PRXQ (2022)

**Claude has to see the figure.** This prompt first sent Claude to a paper
library connected through another MCP server, which returned the paper's text
but not its figures. From the text alone, Claude listed the parts and their
values, but it could only guess where the SQUID connects, and it said so and
asked for the image. Pasting a screenshot of the figure fixed that. If a tool
hands Claude a paper but not its images, paste the figure.

Result ([naaman2022_fig14b.dgm](mcp-examples/naaman2022_fig14b.dgm)):

![Diagrammer rendering of the filter network](mcp-examples/naaman2022_fig14b.png)

The topology and labels came across. The shaded background regions were
dropped, and the dashed flux lines are approximated by the SQUID part's own
flux arrows. Those are the kind of details you finish in the app.

### When the first try misses

Start short, as above, and add detail only where the result is wrong:

- **Point at specific problems**, for example "C2 should be to the right of
  L1" or "one ground under the bottom rail", rather than saying "tidy it up".
  Claude checks its work by rendering the diagram and looking at it.
- **Name the library or presentation** (`PAPER_2pt` for Circuits · Paper,
  `SLIDES_3pt` for Slides, `CRYO_WIRING_6pt` for Lab, the 6 pt fridge and lab
  wiring) if you want a different one from the one Claude picked. It sets the line weight of
  the whole diagram. The server's instructions list the libraries from the
  mode manifests ([modes.md](modes.md)), so a library added there is offered
  to Claude without a code change.
- **List the labels** if a hand-written one was misread.
- **Say what to leave out.** Shading, annotations and decorative arrows are
  easier to add by hand than to get right through the tools.
- **Save early, then finish in the app.** The `.dgm` is an ordinary diagram.
  To keep working with Claude later, have it `open_diagram` the file in a new
  chat. The ids then become the file's 12-hex instance ids, not the short names
  used while drawing.

## Things that will trip you up

- **Port names describe the unrotated part.** A capacitor's `top` port
  points right once the part is turned a quarter clockwise. Tools report a
  `points` field computed from the geometry after rotation and flip; Claude
  is told to use it. (Before 2026-11 the shipped names did not even match
  the unrotated part: vertical LCR parts used `left`/`right`, and the
  quantum parts had `bot` at the top.)
- **Short ids are not saved.** `J1`, `Cc` live only in the server session; a
  reopened `.dgm` uses its 12-hex instance ids.
- **Stretch is in the part's own frame; `stretch_axes` is on screen.**
  `stretch=[dx, dy]` is measured in the unrotated part, as
  `ComponentItem.set_stretch` and the `.dgm` store it, so a coax rotated 90°
  still takes `dx`. A placed part's `stretch_axes` says which way that is on
  screen (`["vertical"]` for that coax). A bare number works for a part with
  one stretch axis. Repeat-mode parts (JJ1, TWP1, the photons) snap to whole
  tiles — `describe_component` gives `stretch_tile`, and the tools return the
  value actually applied. `describe_component`'s older `stretch: {h, v}` field
  names the *break line*, so `"v": true` means it lengthens horizontally.
- **`stretch_component` keeps a port fixed, not the part.** By default it keeps
  the wired end when every wire is on one end, so the circuit stays put and
  the free end grows. With wires on both ends (or none) it keeps a port the
  stretch leaves in place, and one side's wires re-route; pass
  `keep="<port>"` to choose which.
- **Only the libraries this machine has.** A local server loads the shipped
  parts, your edited copies in `~/.diagrammer/components/`, and the custom
  library folders enabled in the app's settings. An edited copy takes
  precedence over the shipped part with the same key, as in the app, so
  Claude draws with your fork, not the original. A cloud session has only
  what is in the repository. `list_categories` lists the roots it loaded and
  says so when only the shipped library is there.
- **Say what the diagram is drawn for.** `new_diagram(mode="circuits",
  presentation="paper")` records the mode in the `.dgm`, so the app's library
  panel offers the right library when the user opens it. Search is not
  filtered by it: pick parts from the presentation's library (`list_modes`).
  Without a mode, the app infers one from the parts on open.
- **Search results are capped.** `search_components` returns `total` and
  `truncated`; an empty query does not list everything. Words match the key
  and the part's `<title>`/`<desc>` text, so "wavy arrow" finds the photons.
- **One diagram per server process.** `new_diagram` discards the current one.
  Desktop appears to run one server for all chats, so two chats drawing at
  once would share — and overwrite — the same diagram.
- **Restart to pick up changes.** The server reads the component library and
  its own code once, at startup: after a `git pull`, a branch switch, or a new
  component, restart the client.

## Costs

- **Memory:** about 100 MB idle (mostly the MCP SDK and Qt; the component
  library itself is ~3 MB), about 155 MB once a LaTeX label has loaded
  matplotlib. No CPU when idle.
- **Context:** the tool definitions and instructions are ~3,000 tokens in
  every chat where the server is enabled — switch it off per chat when you
  are not drawing. `list_categories` is ~400 tokens for the shipped tree. Each
  `render` returns an image, roughly 1–1.5k tokens; render after a batch of
  edits rather than after each one.

## For developers

The packaged server is a second program in the same PyInstaller build
(`diagrammer.spec`), sharing every library with the app.
`python tools/ci/smoke_packaged_mcp.py` starts the built one and draws with
it; the release build runs it on macOS and Windows. In the packaged server
`mcp_server.py` is the entry script, so its `__file__` is *not* inside
`diagrammer/`: find assets with `diagrammer._resources.resource_path`. The
dialog's logic is `diagrammer/claude_connect.py`.

Two rules in `mcp_server.py` prevent silent failures — read its docstring
before adding a tool:

1. Every tool is `async`. The SDK runs sync tools in a worker thread, and Qt
   scene/painter objects must stay on the thread that owns the `QApplication`.
2. Every tool is wrapped in `_quiet`: stdout is the protocol channel, so
   prints are routed to stderr, and errors are re-raised as `ToolError` so the
   model sees the message (mcp 2.x otherwise hides it).

Tests: `tests/test_headless.py`.
