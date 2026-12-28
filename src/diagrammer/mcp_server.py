"""MCP server: lets Claude build Diagrammer diagrams, look at them, and save them.

Run it as ``diagrammer-mcp`` (or ``python -m diagrammer.mcp_server``) over
stdio. It holds one :class:`diagrammer.headless.Diagram` per process; every
tool is a thin wrapper over that API, so anything done here can also be done
from a plain Python script.

Two rules this module exists to enforce, both silent failures otherwise:

* **Qt stays on one thread.** The MCP SDK (2.x) runs *synchronous* tools in a
  worker thread via ``anyio.to_thread``. Scene and painter objects must not be
  touched off the thread that created the ``QApplication``, and doing so fails
  intermittently rather than loudly. Every tool here is therefore ``async``,
  which the SDK runs on the event-loop thread — the main thread, the same one
  that called :func:`diagrammer.headless.ensure_qapp`.
* **Nothing may print to stdout.** stdout *is* the protocol channel; a stray
  ``print`` or a matplotlib font warning there corrupts the stream. Each tool
  body runs with ``sys.stdout`` redirected to stderr.
"""

from __future__ import annotations

import contextlib
import functools
import json
import sys

try:  # mcp >= 2
    from mcp.server.mcpserver import MCPServer as _Server
    from mcp.server.mcpserver.exceptions import ToolError
    from mcp.server.mcpserver.utilities.types import Image
except ImportError:  # mcp 1.x
    from mcp.server.fastmcp import FastMCP as _Server
    from mcp.server.fastmcp import Image
    from mcp.server.fastmcp.exceptions import ToolError

from diagrammer.headless import (
    GRID, Diagram, DiagramError, builtin_components_root, ensure_qapp,
)


def _library_guide() -> str:
    """The libraries paragraph of the instructions, from the mode manifests
    (``diagrammer.modes``), so a new library or mode shows up here without
    an edit. Weight libraries are "pick ONE"; shared ones (flair) go with
    any of them. Names are spelled as the folders on disk, which is
    how keys spell them."""
    from diagrammer.modes import available_modes
    root = builtin_components_root()
    on_disk = ({p.name.casefold(): p.name for p in root.iterdir() if p.is_dir()}
               if root.is_dir() else {})
    weights, shared = [], []
    for mode in available_modes():
        libs = []
        for pres in mode.presentations:
            for lib in pres.libraries:
                name = on_disk.get(lib.name.casefold(), lib.name)
                purpose = f" ({pres.purpose})" if pres.purpose else ""
                if mode.shared:
                    shared.append(f"{name}/{purpose}")
                else:
                    libs.append(f"{name}{purpose}")
        if libs:
            weights.append(f"{mode.name}: " + ", ".join(libs))
    text = ("Libraries are line-weight sets, grouped by mode. Pick ONE per "
            "diagram: " + "; ".join(weights) + ". Say which with "
            "new_diagram(mode, presentation); list_modes names them.")
    if shared:
        text += (" Shared, for use with any of them: " + "; ".join(shared)
                 + ". Use those parts rather than drawing them with text.")
    return text


def _indent(text: str, prefix: str = "   ", width: int = 76) -> str:
    import textwrap
    return textwrap.fill(text, width=width, initial_indent=prefix,
                         subsequent_indent=prefix)


INSTRUCTIONS = f"""\
Diagrammer builds technical diagrams (circuit schematics, microwave and
cryogenic wiring, flowcharts) from a library of SVG components with named
ports. You place parts and wire ports together; the app routes the wires.

Workflow:
1. list_categories FIRST: every folder of the catalogue with counts (cheap).
   Then search_components (words match the key and the part's description)
   and describe_component for ports. A search answer is capped: if it says
   truncated, narrow by library/folder rather than assuming it is all there is.
{_indent(_library_guide())}
2. Place the first part with add_component, then grow the circuit outward
   with attach_component, which positions a part relative to a port you
   already have, turns it to face that port, and draws the wire.
3. Use add_node for T-junctions (several wires on one point), connect for
   wires between existing ports.
4. render, LOOK at the image, fix overlaps/misalignment with move, render
   again. Then save_diagram (.dgm, editable in the app) and/or
   export_diagram (.pdf/.svg/.png).

Conventions:
- Coordinates are pixels, x right, y DOWN. Grid is {GRID:g} px: keep ports on
  multiples of it so the user can keep editing on the snapping canvas.
- rotation is degrees CLOCKWISE on screen, multiples of 90.
- Port names like top/bottom/left/right describe the UNROTATED part only;
  once a part is rotated or flipped they no longer say which way the port
  faces. Always use the reported "points" field: the way the port's lead
  sticks out of the part on screen, after rotation and flip.
- Ids are yours to choose (J1, Cc, GND1); short ids are auto-assigned
  otherwise. They are not stored in the .dgm file.
- Text supports LaTeX math between $...$.
- Wires are solid and match their leads unless you pass connect a style
  (list_wire_styles: dashed, long_dash, dash_dot, dotted, ...). Use one
  only when the user asks or a convention calls for it (an optional or
  virtual connection, a boundary); never to decorate.
- Some ports have a kind (describe_component -> "kind": a flange or fitting
  size). Wire a port only to one whose kind mates (list_modes ->
  port_kinds); a mismatch is drawn anyway but comes back as "warnings"
  (from connect, attach_component and get_diagram): report it to the user.
- Vacuum (JOETEK): pumps take their inlet at the top; valves run
  left-right with the actuator up (rotate 90 for a vertical line); vessels
  (chambers, load lock, gas volume) have no leads, their ports sit on the
  wall (top/bottom at the domes, left1..N / right1..N down the sides, top1..N
  on the load lock's flat top). Wires take the pumping or gas line style
  from the port kinds. Name a vessel with add_text inside it. Vessels
  stretch both ways in 40 px steps; the dome and mid-wall ports stay centred.
- Plumbing (PLUMBING): a plan / schematic of household piping. Fixtures
  (lavatory, kitchen_sink, toilet, bathtub, shower, dishwasher,
  washing_machine, floor_drain) take supplies at the top, "hot" left of
  "cold", and drain at the bottom ("drain"). Valves and inline equipment
  run left-right, "in" to "out" (check valve and circulator flow that
  way). Gas parts (gas_cock, gas_regulator, sediment_trap, range,
  fireplace) take gas at the top; boiler has supply (top) / return
  (bottom) / gas / relief; solar_collector in/out at the bottom;
  solar_tank coil_in/coil_out, cold, hot; heat_exchanger p_in/p_out (left),
  s_in/s_out (right). Port kinds cold/hot/drain/vent/gas/heat_supply/
  heat_return/solar set the wire style (Cold water, Hot water, Waste, Vent,
  Gas, Heating supply, Heating return, Solar loop); a wire between two parts with no kind
  (valve to valve, or from a node) takes the style already on the line
  (a wire on that port, or through the valve), else plain Pipe: draw a
  line from its kinded end outward, or pass style= ("cold", "hot",
  "hot_return", "waste", "vent", "gas", "heat_supply", "heat_return",
  "solar"). Use
  add_node for tees. Hot into a cold port is reported as a warning.
- House electrical (ELECTRICAL): a schematic circuit map of a house, not a
  floor plan; one wire is one circuit run. Two-terminal devices
  (breakers, receptacles, switches, lights, meter, subpanel, disconnect,
  transformer, smoke_detector) take power at "line" (left) and pass it on
  from "load" (right): chain them breaker -> receptacle -> switch ->
  light. Appliances (range, dryer, water_heater, ac_condenser, ev_charger,
  furnace, dishwasher, disposal, refrigerator) and low-voltage end points
  (doorbell, chime, thermostat, data_jack, tv_outlet) have one port,
  "line". main_breaker stands up ("line" top, "load" bottom); draw the bus
  as wires through add_node down to each breaker's "line". Port kinds pick
  the style: 120 V Circuit (black), 240 V (red), a switch-to-light run a
  dashed Switch leg, Low voltage, Data, Coax, Ground. Breakers have label
  slots for circuit number and rating. 120 V into a 240 V port, or mains
  into low voltage, is reported as a warning.
- HVAC (HVAC): a single-line schematic of a home's heating and cooling.
  air_handler and furnace stand upflow: "supply" top, "return" bottom,
  refrigerant "vapor"/"liquid" at the right, "condensate" and "control" at
  the left; heat_pump (outdoor unit) takes "vapor", "liquid", "control" at
  the left. Terminals (supply_diffuser, return_grille, floor_register,
  exhaust_fan, range_hood) have one duct port at the top; outdoor_intake /
  outdoor_exhaust one at the bottom. Inline parts (filter, damper,
  motorized_damper, transition, heat_strips, service_valve, filter_drier,
  expansion_valve) run left-right and carry no kind, so a wire from them
  follows the line. Port kinds pick the style: Supply air (blue), Return
  air (red dashed), Outside air, Exhaust air (ducts, drawn heavier), Liquid
  line, Vapor line (heavier), Condensate, Control wire, Gas. Put duct sizes
  in labels (value slot), not in line width. Supply into a return port is
  reported as a warning.
- Flowchart (FLOWCHART_2pt / FLOWCHART_3pt, folder shapes/): terminal,
  process, decision, data, document, database, preparation, ... with ports
  top/bottom/left/right at the middle of each side. Shapes are BLANK until
  you set_label their "title" ("Start", "Read sample", "Valid?"). Wires
  default to the Flow style: a curve that leaves each side square to it
  and ends in an arrowhead; style="flow_square" for orthogonal runs,
  "data" (dashed), "link" (no arrow), "note" (dotted, for an annotation).
  Lay the main flow top to bottom on a column, branches to the side; put
  yes/no next to a decision's outgoing wires with add_text. Process-like
  boxes stretch sideways (stretch=40, 80) for longer text. graph CMT/ has
  a graph node (eight compass ports n, ne, ..., nw) and a home-plate port.
- Any wire may be curved (connect routing="curve") and carry arrowheads
  at its ends (heads="end" | "start" | "both").
- Stretchable parts (describe_component -> stretch_axes) are lengthened with
  stretch= on add_component or with stretch_component. Values are [dx, dy]
  in the part's OWN unrotated frame (or one number for a one-axis part) and
  may snap to whole tiles; placed parts report stretch_axes on screen. A
  coax or transmission-line run is ONE stretched part, not chained segments.
  Decorative parts (borders, shaded regions) have no ports: place them by
  centre and size them with stretch=[dx, dy].

Making parts, presentations or modes (the user's own, in their folders):
- Call authoring_guide first; it says where files go and holds the style
  brief to run with the user (the diagrammer-mode skill, if present, too).
  A mode or presentation is a YAML manifest at the top of the user's
  library folder, beside the library folders it names (a new presentation
  of a shipped mode: extends: <mode id>); parts are SVGs in those library
  folders. Twins are hand-drawn real files, one
  per presentation, never one rescaled.
- check_library after every change: it re-reads everything and validates
  the manifests, the twin set and the parts. Then review_library, and walk
  the user through the sheet (ports, leads, labels, naming) before calling
  the parts done. Place a part in a test diagram and render it, too.
"""

mcp = _Server("diagrammer", instructions=INSTRUCTIONS)

_diagram: Diagram | None = None


def _d() -> Diagram:
    global _diagram
    if _diagram is None:
        _diagram = Diagram()
    return _diagram


def _quiet(fn):
    """Run a tool with stdout routed to stderr (stdout is the protocol), and
    hand every failure's text to the model.

    mcp 2.x shows the model only "Error executing tool X" for anything but a
    ``ToolError`` — which would hide exactly the message that says which ports
    or ids *do* exist. This is a local, single-user server, so unexpected
    errors are passed through too: they are the bug report.
    """
    @functools.wraps(fn)
    async def wrapper(*args, **kwargs):
        with contextlib.redirect_stdout(sys.stderr):
            try:
                return await fn(*args, **kwargs)
            except DiagramError as exc:
                raise ToolError(str(exc)) from exc
            except ToolError:
                raise
            except Exception as exc:
                raise ToolError(f"{type(exc).__name__}: {exc}") from exc
    return wrapper


def _brief(cid: str) -> dict:
    """A placed component's id, rotation, stretch and port geometry."""
    for c in _d().summary()["components"]:
        if c["id"] == cid:
            out = {"id": cid, "rotation": c["rotation"], "bbox": c["bbox"],
                   "ports": c["ports"]}
            if c["stretch_axes"]:
                out["stretch"] = c["stretch"]
                out["stretch_axes"] = c["stretch_axes"]
            return out
    return {"id": cid}


# ---------------------------------------------------------------------------
# Catalogue
# ---------------------------------------------------------------------------

@mcp.tool()
@_quiet
async def search_components(query: str = "", library: str | None = None,
                            limit: int = 40) -> dict:
    """Find components matching every word of query, in the library key or
    the part's description ("photon", "wavy arrow", "shaded region").

    library is a key prefix: a set such as "PAPER_2pt" or a folder such as
    "flair/photons". Keys look like "PAPER_2pt/circuits/quantum/JJ1".
    The answer carries total and truncated; decorative parts are flagged.
    """
    out = _d().search(query, library, limit)
    if out["truncated"]:
        out["hint"] = (f"showing {len(out['results'])} of {out['total']}: "
                       "use list_categories, a library/folder filter, or "
                       "more words to narrow the search")
    return out


@mcp.tool()
@_quiet
async def list_categories() -> dict:
    """Every folder of the component catalogue with its part count, and which
    library roots are loaded. Call this first when working from a sketch."""
    return _d().list_categories()


@mcp.tool()
@_quiet
async def describe_component(key: str) -> dict:
    """Size and ports of a component as drawn unrotated: each port's position
    in the part's own frame and the direction ("points") its lead sticks out.
    A port may carry a "kind" (what attaches there, e.g. a KF25 flange;
    list_modes -> port_kinds): wire ports of kinds that mate."""
    return _d().describe(key)


# ---------------------------------------------------------------------------
# Editing
# ---------------------------------------------------------------------------

@mcp.tool()
@_quiet
async def new_diagram(mode: str | None = None,
                      presentation: str | None = None) -> str:
    """Discard the current diagram and start an empty one.

    mode / presentation (see list_modes) record what the diagram is drawn
    for, e.g. mode="circuits", presentation="paper"; it is saved in the .dgm
    and decides which libraries the app offers when the user opens it.
    Place parts from that presentation's library. Without a mode, the app
    infers one from the parts when the file is opened."""
    d = _d()
    d.clear()
    if mode is None:
        return "empty diagram"
    return "empty diagram, " + json.dumps(d.set_mode(mode, presentation))


@mcp.tool()
@_quiet
async def list_modes() -> str:
    """The drawing modes (Circuits, Vacuum, ...), each with its
    presentations (Paper, Slides, and Circuits' Lab for 6 pt fridge wiring) and their libraries and lead widths, and
    the shared libraries (flair) that go with any of them. A mode
    may list port_kinds: what attaches at its parts' ports, the wire style
    a wire from one starts with, and the other kinds it mates with."""
    return json.dumps(_d().modes())


@mcp.tool()
@_quiet
async def list_wire_styles(mode: str | None = None) -> str:
    """Named wire styles (Solid, Dashed, Dotted, ...) for connect's style
    argument, per mode: key, name, and what each sets. width/color left
    out means the leads' width and the default colour; dash is visible
    dash/gap lengths in wire widths."""
    return json.dumps(_d().wire_styles(mode))


@mcp.tool()
@_quiet
async def add_component(key: str, x: float, y: float,
                        anchor: str | None = None, rotation: float = 0,
                        flip_h: bool = False, flip_v: bool = False,
                        stretch: float | list[float] | None = None,
                        id: str | None = None) -> dict:
    """Place a component so its anchor port (or its centre, if anchor is
    omitted) lands exactly on (x, y). Returns its id and port positions.

    stretch lengthens a stretchable part before it is placed: [dx, dy] in
    its own unrotated frame, or one number for a part with one stretch axis.
    The anchor lands on (x, y) in the stretched geometry."""
    cid = _d().add(key, (x, y), anchor=anchor, rotation=rotation,
                   flip_h=flip_h, flip_v=flip_v, stretch=stretch, id=id)
    return _brief(cid)


@mcp.tool()
@_quiet
async def attach_component(key: str, port: str, to_id: str, to_port: str,
                           gap: float = 2 * GRID,
                           rotation: float | None = None,
                           flip_h: bool = False, flip_v: bool = False,
                           wire: bool = True, direction: str | None = None,
                           id: str | None = None) -> dict:
    """Place a new component next to an existing port and wire them.

    The new part's `port` lands `gap` px out from `to_id.to_port`, along the
    direction that port points. Unless rotation is given, the new part is
    turned so `port` faces back toward `to_port` — so chaining parts in a
    line is just repeated attach calls. `direction` (right/left/up/down)
    overrides the step direction and is required when attaching to a node or
    to a port that has no lead direction. wire=false places without wiring;
    with gap=0 the wire is zero-length (touching ports are not connected
    unless wired).
    """
    cid = _d().attach(key, port, (to_id, to_port), gap=gap, rotation=rotation,
                      flip_h=flip_h, flip_v=flip_v, wire=wire,
                      direction=direction, id=id)
    out = _brief(cid)
    if wire:
        warnings = _d().warnings(component=cid)
        if warnings:
            out["warnings"] = warnings
    return out


@mcp.tool()
@_quiet
async def add_node(x: float, y: float, id: str | None = None) -> dict:
    """A junction point with one port, "center", that any number of wires can
    share. Use for T-junctions; the dot appears when 3+ wires meet."""
    nid = _d().node((x, y), id=id)
    return {"id": nid, "port": "center", "at": [x, y]}


@mcp.tool()
@_quiet
async def connect(a: str, a_port: str, b: str, b_port: str,
                  routing: str | None = None,
                  style: str | None = None,
                  heads: str | None = None) -> dict:
    """Wire port a.a_port to b.b_port. routing: "ortho" (default, H/V only),
    "ortho_45", "direct" (straight), or "curve" (a smooth curve leaving each
    port along its lead; Flowchart mode's styles use it). heads: arrowheads
    at the ends, "none" | "end" | "start" | "both" (Flowchart's Flow style
    already draws one at the end). style: a wire style (list_wire_styles)
    such as "dashed" (from the mode of the part the wire starts on) or a full
    key like "circuits/dashed"; omit it for the mode's default, solid wire
    matching the leads. A port with a kind (describe_component -> kind, e.g.
    a KF25 flange) may start the wire in its kind's style instead. If the
    two ends' kinds do not mate, the wire is still drawn and the answer
    carries "warnings": tell the user (it may need an adapter part)."""
    d = _d()
    wid = d.connect(a, a_port, b, b_port, routing=routing, style=style,
                    heads=heads)
    out = {"id": wid, "from": [a, a_port], "to": [b, b_port]}
    warnings = d.warnings(wid)
    if warnings:
        out["warnings"] = warnings
    return out


@mcp.tool()
@_quiet
async def set_label(id: str, text: str | None = None, slot: str | None = None,
                    shown: bool = True) -> dict:
    """Show a part's optional label with *text* (the words inside a flowchart
    shape, a resistor's name). slot: which label (describe_component ->
    labels; omit for the part's first, a flowchart shape's "title"). text
    None keeps the default wording; shown=False hides it again. Labels are
    off until set: a flowchart shape is blank without one."""
    name = _d().label(id, slot, text, shown=shown)
    return {"id": id, "slot": name, "shown": shown}


@mcp.tool()
@_quiet
async def add_text(text: str, x: float, y: float,
                   size: float | None = None, id: str | None = None) -> dict:
    """A text label with its top-left corner at (x, y). $...$ is LaTeX math."""
    tid = _d().text(text, (x, y), size=size, id=id)
    return {"id": tid}


@mcp.tool()
@_quiet
async def move(id: str, x: float | None = None, y: float | None = None,
               dx: float | None = None, dy: float | None = None,
               anchor: str | None = None) -> dict:
    """Move an item. Either to (x, y) — placing its anchor port, or centre —
    or by (dx, dy). Wires attached to it follow."""
    if x is not None and y is not None:
        _d().move(id, to=(x, y), anchor=anchor)
    elif dx is not None or dy is not None:
        _d().move(id, by=(dx or 0.0, dy or 0.0))
    else:
        raise DiagramError("give x and y, or dx and/or dy")
    return _brief(id)


@mcp.tool()
@_quiet
async def stretch_component(id: str, to: float | list[float] | None = None,
                            by: float | list[float] | None = None,
                            keep: str | None = None) -> dict:
    """Lengthen or shorten a placed part; its wires follow.

    to sets the stretch, by adds to it: [dx, dy] in the part's own unrotated
    frame, or one number for a one-axis part. keep is the port that must not
    move (default: the wired end, if all wires are on one end; else one the
    stretch leaves in place). Returns the applied
    stretch, which may be snapped to whole tiles."""
    applied = _d().stretch(id, to=to, by=by, keep=keep)
    return {**_brief(id), **applied}


@mcp.tool()
@_quiet
async def remove(id: str) -> str:
    """Delete an item; deleting a component also deletes its wires."""
    _d().remove(id)
    return f"removed {id}"


@mcp.tool()
@_quiet
async def undo() -> str:
    """Undo the last edit (an add_component, attach_component or
    stretch_component is one step)."""
    _d().undo()
    return "undone"


# ---------------------------------------------------------------------------
# Inspection and output
# ---------------------------------------------------------------------------

@mcp.tool()
@_quiet
async def get_diagram() -> str:
    """Everything placed so far: components (with port positions and
    directions), nodes, wires and text, as JSON."""
    return json.dumps(_d().summary())


@mcp.tool()
@_quiet
async def render(dpi: int = 96) -> Image:
    """A PNG of the whole diagram. Look at it before declaring the job done."""
    return Image(data=_d().render_png(dpi=dpi), format="png")


@mcp.tool()
@_quiet
async def save_diagram(path: str) -> str:
    """Save as .dgm, which the user can open in Diagrammer and keep editing."""
    return str(_d().save(path))


@mcp.tool()
@_quiet
async def export_diagram(path: str) -> str:
    """Export for publication; the format follows the suffix: .pdf .svg .png"""
    return str(_d().export(path))


@mcp.tool()
@_quiet
async def open_diagram(path: str) -> str:
    """Replace the current diagram with a .dgm file. Ids become the file's
    instance ids; call get_diagram to see them."""
    _d().load(path)
    return json.dumps(_d().summary())


# ---------------------------------------------------------------------------
# Authoring: checking and reviewing a user's own modes and libraries
# ---------------------------------------------------------------------------

def _folders(folders: list[str] | None) -> list:
    from pathlib import Path
    out = [Path(f).expanduser() for f in folders or ()]
    missing = [str(f) for f in out if not f.is_dir()]
    if missing:
        raise ToolError("not a folder: " + ", ".join(missing))
    return out


_AUTHORING = """\
Making a user's own library, presentation or mode (full walkthrough:
docs/guides/new-mode-with-claude.md in the repository).

Where things go (the user's folders, never the installed package):
- One folder of the user's (e.g. ~/DiagrammerParts/brewing/, ideally one
  they sync) holds everything, so it moves between computers whole:
  - <folder>/<name>.yaml  the mode manifest, at the top level. A new mode
    has its own id; a new presentation of an existing mode is
    `extends: <mode id>` with only its `presentations` entry. list_modes
    shows what exists.
  - <folder>/BREW_2pt/...  each library: a folder of component SVGs named
    as the manifest names it.
  - <folder>/STYLE.md and the generator.
  The app reads it once the user picks it with Library > Use Library
  Folder... (Use Where It Is), or adds it under Settings > Libraries >
  Additional Library Folders.

Order of work: (1) the style brief below, one question at a time; record
the answers in STYLE.md beside the libraries; (2) the manifest; (3) the
parts, from a small generator whose constants come from STYLE.md, one file
per presentation (twins are drawn, never rescaled); (4) check_library until
nothing FAILs; place a few parts in a test diagram and render; (5)
review_library, walking the user through every part: name, ports, leads,
labels, kinds and twins, style. Done when the user accepts each part.
(6) Hand back that folder, or one zip of it when you worked outside the
user's machine; the user installs it with Library > Use Library Folder...
or Library > Import Library... in the app, which registers it (manifest
included) and checks it.

"""


@mcp.tool()
@_quiet
async def authoring_guide() -> str:
    """How to make a user's own component library, presentation (a new
    weight such as Poster) or drawing mode, and the style brief to run with
    the user before drawing: which choices are the app's contract and which
    are taste, and the questions to ask about taste. Call this first when
    asked for new parts in a style of their own, a new library or a mode."""
    # Not this file's own __file__: in the packaged server this module is the
    # entry script, which sits at the bundle root, outside diagrammer/.
    from diagrammer._resources import resource_path
    brief = resource_path("docs", "style-brief.md")
    return _AUTHORING + brief.read_text(encoding="utf-8")


@mcp.tool()
@_quiet
async def check_library(folders: list[str] | None = None) -> str:
    """Validate a user's own modes and libraries, as the app will see them.

    Re-reads the mode files (~/.diagrammer/modes/, the registered library
    folders, and the top level of the folder holding *folders*) and every
    component folder (so parts and manifests written since start-up can be
    placed), then reports: each
    user manifest that failed to load and why; what each one adds (mode,
    presentations, libraries) and where its library folders were found;
    the twin check of its twin set; and svglint over *folders* (library
    folders such as ~/DiagrammerParts/BREW_2pt), checked against the lead
    width and grid their manifest declares. FAIL lines are parts that
    misbehave on the canvas; fix them before review_library."""
    from diagrammer.modes.check import check_manifests, default_component_roots
    from diagrammer.svglint.batch import scan_paths
    paths = _folders(folders)
    n = _d().reload_library()
    roots = default_component_roots()
    parents = [p.parent for p in paths if p.parent not in roots]
    roots += list(dict.fromkeys(parents))
    lines = [f"Re-read the libraries: {n} parts.", "", "Mode manifests:"]
    # A mode file at the top of the folder holding *folders* is read even
    # before the user registers that folder in the app.
    lines += ["  " + f.line() for f in check_manifests(
        roots=roots, extra_dirs=list(dict.fromkeys(parents)))]
    bad = warned = total = 0
    if paths:
        lines += ["", "Parts:"]
        for rep in scan_paths(paths):
            total += 1
            if rep.verdict == "ok":
                continue
            bad += rep.verdict == "fail"
            warned += rep.verdict == "warn"
            lines.append(f"  {'FAIL' if rep.verdict == 'fail' else 'warn'} "
                         f"{rep.path} (as {rep.profile.label})")
            if rep.read_error:
                lines.append(f"      error: cannot read: {rep.read_error}")
            lines += [f"      {f.severity}: {f.message}"
                      for f in rep.findings if f.severity != "info"]
        lines.append(f"  {total - bad - warned} sound, {warned} with "
                     f"warnings, {bad} failing (of {total})")
    return "\n".join(lines)


@mcp.tool()
@_quiet
async def review_library(folders: list[str], parts: list[str] | None = None,
                         page: int = 1, rows_per_page: int = 6,
                         scale: float = 3.0) -> list:
    """A review sheet for the user to accept parts on, with its notes.

    *folders* are library folders shown side by side, twins in order
    (["~/DiagrammerParts/BREW_2pt", "~/DiagrammerParts/BREW_3pt"]); parts
    are paired by path. *parts* keeps only paths containing one of the
    strings. Each part is drawn on a 5 pt grid with its leads in magenta,
    each port ringed with an arrow the way a wire leaves it (red when off
    the grid) and its name and kind, label slots as diamonds with their
    default text, stretch lines dashed orange, and the validator's verdict.
    The notes list the same facts as text. Show the image to the user and
    walk through it part by part: ports (names, positions, direction,
    kinds), leads (which strokes, which weight), labels (slots, defaults),
    naming; then ask them to accept or name changes. Returns the notes, then
    the image; the notes end by saying how many pages there are."""
    import tempfile
    from pathlib import Path

    from diagrammer.review_sheet import review_notes, review_sheets, rows_for
    libs = _folders(folders)
    if not libs:
        raise ToolError("give one or more library folders")
    rows = rows_for(libs, parts)
    if not rows:
        raise ToolError("no parts match")
    pages = max(1, -(-len(rows) // max(1, rows_per_page)))
    page = min(max(1, page), pages)
    chunk = rows[(page - 1) * rows_per_page: page * rows_per_page]
    out = Path(tempfile.mkdtemp(prefix="diagrammer-review-")) / "review.png"
    review_sheets(libs, out, scale=scale, rows_per_page=len(chunk),
                  rows=chunk)
    notes = review_notes(libs, rows=chunk)
    notes += (f"\nPage {page} of {pages} ({len(rows)} parts). Sheet saved "
              f"as {out}.")
    return [notes, Image(path=str(out))]


def main() -> None:
    ensure_qapp()   # on the main thread, which also runs the async tools
    mcp.run()


if __name__ == "__main__":
    main()
