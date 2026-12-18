# Drawing modes: the manifest

A **mode** is a drawing domain: Circuits, Vacuum, Plumbing, HVAC, House
electrical, and later others. A mode has one or more **presentations**
(Circuits has Paper, Slides and Lab), and each presentation lists the component libraries drawn
for it, with each library's house conventions. One YAML file per mode is the
single place those facts live.

Phase 0 of the modes design moved those facts into the manifests without
changing anything the user sees. **Phase 1** (issue #48) adds the
**document profile**: every `.dgm` records its mode and presentation, the
library panel offers that presentation's libraries, and the wiring checks
measure against it. **Phase 2** adds named **wire styles** (below). **Phase 3** adds
**port kinds**: what attaches at a port, which style a wire from it starts
with, and which kinds mate. **Phase 4** adds the first new mode, **Vacuum**,
with the JOETEK library (below), **Phase 5** **Plumbing**, with the
PLUMBING library, **Phase 6** **House electrical**, with ELECTRICAL, and
then **HVAC**, with the HVAC library.

## Where manifests live

| Location | Who | Notes |
| -------- | --- | ----- |
| `src/diagrammer/modes/*.yaml` | shipped | `circuits`, `vacuum`, `plumbing`, `hvac`, `electrical`, `flair`, `flowchart`, `open` |
| `~/.diagrammer/modes/*.yaml` | the user | A new `id` adds a mode; `extends: <id>` adds presentations, wire styles or port kinds to an existing mode; the same `id` as a shipped one replaces it whole. A broken file is logged and skipped; `python -m diagrammer.modes check` says why |
| `<library folder>/*.yaml` | the user | The top level of each enabled Additional Library Folder, beside the library folders, so one folder carries a whole mode between computers. Read after `~/.diagrammer/modes/` (which wins on a clash of `id`). Other YAML there (no `id` or `extends`, or not valid YAML) is not a mode file and is skipped without a word |

The loader is `diagrammer.modes` (no Qt, and it falls back to a small built-in
parser when PyYAML is missing, so svglint still runs under a bare `python3` in
the pre-commit hook). Two entry points:

* `builtin_modes()`: the **shipped** manifests only. The shipped library
  profiles (`BUILTIN_PROFILES`) and label defaults read these.
* `available_modes()`: the user's folder over the shipped ones
  (`load_modes()`), read once and re-read by Library ▸ Refresh Libraries.
  The mode picker, the library panel and the document profile read these.
* `checked_modes()`: `available_modes()` with every **shipped** library
  pinned to its shipped conventions. Twin pairing (`twin_partners`, the
  live `TWIN_LIBRARIES` / `WEIGHT_LIBRARIES`) and a user library's svglint
  profile (`svglint.profiles.manifest_profiles`) read these. So a user's own
  library is checked against the lead width, grid, port kinds and twins its
  manifest declares, and a manifest in the user's folder still cannot change
  how a shipped library is checked.

## What reads them today

| Was hardcoded in | Now | Manifest field |
| ---------------- | --- | -------------- |
| `svglint/profiles.py` `BUILTIN_PROFILES` | `modes.library_profiles()` | each library's `grid`, `lead_width`, `corner_radius`, `linecap`, `linejoin`, `display_name` |
| `svglint/twins.py` `TWIN_LIBRARIES`, `wirecheck/scene.py` `WEIGHT_LIBRARIES` | `modes.twin_libraries()` | a mode with two or more twin presentations (not `twin: false`) is a twin set |
| `tools/gen_labels.py` `LABEL_SIZE`, `LABEL_FONT`, `PORT_SIZES`, `LIBRARIES` | `modes.label_defaults()` | a presentation's `labels` |
| `mcp_server.py` instructions ("Pick ONE per diagram: …") | `_library_guide()` | every library, its presentation's `purpose`, and `shared` |

So Routing ▸ Convert Diagram to Library, the Swap to Twin context entry, the
twin check (`svglint --twins`), lead-width validation and the label generator
all follow the manifests. A user's `library.json` sidecar and the Settings
overrides still sit on top of the shipped profile, unchanged.

## The document profile (phase 1)

`diagrammer.modes.profile.DocumentProfile` is what a document records, saved
as the top-level `"profile"` of a `.dgm` (format 2.6):

```json
"profile": {"mode": "circuits", "presentation": "paper",
            "libraries": ["CRYO_WIRING_6pt"], "show_other": false}
```

| Field | Meaning |
| ----- | ------- |
| `mode` | a mode `id`. An id this machine lacks is kept as written and behaves as Open |
| `presentation` | a presentation id of that mode; missing or unknown means its first |
| `libraries` | other modes' libraries this document borrows (shown below its own) |
| `show_other` | borrow every other mode's library, matching presentation only |

**What the panel shows** (`panel_libraries`): the presentation's own
libraries, then the shared ones (`shared: true`: flair), then every
folder no manifest declares (the user's own), then the borrowed ones. Open
(`show_all_libraries: true`) shows everything in the user's own order. Other
modes are offered at the **matching presentation** (a Paper document borrows
Paper libraries; a mode with no presentation of that id offers all of its
own). Settings ▸ Library hides still apply on top, as the user's own filter.

**Documents mix modes freely.** A part from another mode is welcome on the
canvas; the profile says what the document mainly is, not what it may hold.
Presentation is document-wide.

**Changing it** is one undo step (`commands/profile_command.py`). Changing
the presentation of a twin-set mode also swaps every part with a twin, which
is what Routing ▸ Convert Diagram to Library does; that menu now changes the
presentation too when the document is in the library's mode.

**Wiring checks** (`wirecheck.scene.diagram_library`) take the weight from the
profile's presentation when it is a twin library, instead of the majority
of the parts. Open, or a presentation without twins (Circuits' Lab), falls
back to the majority guess.

**Files without a profile** (saved before 2.6, or by the headless API with no
mode set) get one inferred on load (`infer_profile`): the library holding the
most parts of any non-shared mode decides, every other mode library in use is
borrowed, and a file with no such parts is Open. The file is not marked
modified.

**New documents** use the last mode and presentation the user picked
(`new_document_profile` in settings; Circuits · Slides on a fresh install).
On a fresh install nothing is hidden under Settings ▸ Library any more, and on
the first run with profiles, mode libraries the user had hidden *whole* (the
old way to pick a weight) are shown again; folders hidden inside a library
stay hidden.

## Wire styles (phase 2)

A mode names its wire presets under `wire_styles` (fields below). The code is
`diagrammer.modes.wire_styles` (resolution, no Qt) and
`commands/wire_style_command.py` (applying one as an undo step).

**A wire records two things**: its concrete look (width, colour, corner
radius, routing, and now `dash`), which is what draws it, and the **key** of
the style it was given, `"<mode>/<style>"` (`circuits/dashed`), which is
what lets a later edit of the style find it. A file therefore draws the same
on a machine that lacks the mode. Saved as the connection's `"dash"` and
`"wire_style"` (`.dgm` 2.7, both optional; a 2.6 reader ignores them and
draws the wire solid).

**Resolving a key**, most specific last: the mode's style; the
presentation's override of it (`presentations.<p>.wire_styles.<id>`), for
the document's presentation or, for another mode's wire, the matching one;
the user's saved styles (Properties ▸ Save Style… / Delete Style…, kept in
`~/.diagrammer/settings.json` as `user_wire_styles`: `{key: {fields}}`
changes or adds a style, `{key: null}` deletes a shipped one; Settings ▸
Line Styles resets them). For a shipped style only the fields that differ
are stored, so a later manifest change still reaches the rest; a cleared
field is written as `null` (`[]` for `dash`). Styles are not stored per
document: the wires carry their concrete look, which is all a file needs.

**Which set a wire offers**: the mode of the part it starts on. A junction,
a shared part (flair) or a folder no manifest declares defers to
the far end, then to the document's mode. A mode that declares no
`wire_styles` offers the Open mode's set under its own id (`<mode>/dashed`).
Documents mix modes freely, so a wire keeps its key when it runs into
another mode's part.

**Unset means "as without a style"**: the width and colour the leads agree
on (else the app defaults), the default corner radius, the wire's own
routing. Circuits' default, `solid`, sets nothing, so a new wire draws
exactly as it did before styles. A style with its own width or colour marks
the wire `style_deliberate`, so the wiring checks do not flag it.

**New wires** are tagged with the context mode's `default` style (else its
first) and take whatever it sets. **Save Style…** under a style's own name
re-applies it to every wire of the diagram carrying its key that still
matched the old version, as one undo step. A hand edit of width, colour, corners or
pattern keeps the key, and the wire is then **modified**
(`wire_style_command.style_state`): the panel shows "Dashed\*" and offers
Save Style…, and later style edits leave the wire alone. A key this
machine cannot resolve shows as Custom.

**Dashes** are visible dash/gap lengths in wire widths, drawn round-capped:
Qt measures a pattern in pen widths and a round cap adds half a width at
each end, so each dash is drawn one width shorter and each gap one longer
(`items/connection_item.py`, `dash_pen_pattern`). `0` is a round dot. Solid
wires keep their round caps. The compound SVG export writes the same
`stroke-dasharray`.

## Port kinds (phase 3)

A port circle may carry `data-kind="kf25"` (parsed into `PortDef.kind`):
what attaches there. The part's **own** mode, the manifest declaring its
library, says what the id means under `port_kinds` (fields below). The code
is `diagrammer.modes.port_kinds` (no Qt).

**A new wire's style**, when nobody named one: the source port's kind's
`wire_style`, else the target's, else the context mode's default (as in
phase 2). The style is looked up in the kind's own mode (`vacuum/pumping`),
and a style the user deleted falls back to the default. A style named
explicitly (the MCP `connect(style=)`) wins over the kind.

**Mating.** Two kinds join without an adapter when they are the same id, or
either side lists the other in `mates`. Each end is read in its own part's
mode, never the document's: documents mix modes freely. A kind on a part
whose library no manifest declares, or one its mode does not declare,
mates with the identical id only and starts no style.

**A mismatch is a warning, never a refusal.** The wire is drawn. The
wiring checks report the net (wires joined through junctions) as
`port-kinds-differ`, "KF25 (PUMP:inlet) meets CF 2.75 (GV1:a)". It shows
in the on-canvas notice when Regularize Wiring is on, and in Routing ▸
Check Wiring. Its one fix is **Keep as drawn** (the adapter is implied),
which sets `kinds_ok` on the net's wires, saved in the `.dgm` as
`"kinds_ok": true` (optional, ignored by older readers). That mark is
separate from `style_deliberate`: a wire style with its own width makes a
wire deliberate, and that must not hide a flange mismatch. *Show rejected*
brings a kept one back, with Restore.

**Checks on the parts**: svglint warns `port-kind-unknown` for a kind the
library's mode does not declare (a typo would silently turn it off), and the
twin check reports `twin-port-kinds` when twins disagree on a port's kind.
A library no manifest declares is not checked.

The vacuum mode (phase 4) is the first to declare kinds; plumbing (phase 5)
the second, house electrical (phase 6) the third, HVAC the fourth.

**Lead widths per kind.** svglint checks a lead against the library's
`lead_width` (the first lead only) unless the library's mode gives its port
kinds widths, which it does as soon as a kind's wire style names a width
in the presentation (`port_kinds.kind_lead_widths`). Then *every* lead is
checked against its own port: a lead at a port with a kind must be as wide
as that kind's style, and a lead at a port without one must be at the
library's weight or at one of its kinds' widths. That is what lets HVAC draw
ducts heavier than pipes in one library.

## The vacuum mode (phase 4)

`vacuum.yaml` declares one twin set, the **JOETEK** library: Joe's own
symbols from a 2005 e-gun gas manifold, redrawn by `tools/gen_joetek.py`
(pumps, valves, vessels, gas cylinders and MFC, gauges).
It also carries `logos/fabmonkey`, the original JOETEK evaporator logo: Joe's
pen drawing traced with potrace by `tools/gen_fabmonkey.py` (source scan in
`tools/assets/`). It is decorative (no ports, resize freely); its line is the
outline weight, 1.5 on Paper and 2 on Slides.

| Presentation | Library | Pipe (lead) | Outline | Gate bar |
| ------------ | ------- | ----------- | ------- | -------- |
| Paper | `JOETEK_2pt` | 2 | 1.5 | 3.5 |
| Slides | `JOETEK_3pt` | 3 | 2 | 5 (Joe's original weights) |

Unlike Circuits, the outline is lighter than the pipe, as in the original
drawing. **Vessels have no leads**: their ports sit on the wall, on the
viewBox edge, so a pipe runs straight into it. A wire between two vessels
therefore has no lead to take its width from, so every vacuum wire style
sets its `width` per presentation (2 / 3). Pipes turn with an 8 pt radius,
and the gas line is dark gray (`#555555`) until the user saves their own:
there is no common drawing standard for colouring gas lines.

**Vessels stretch** both ways in 40 pt steps. The break lines run through
the middle and each dome is two halves meeting at the apex, so a stretch
opens a flat run there and the domes keep their shape. The apex ports and
the mid-wall ports carry `data-stretch="center"` and stay in the middle;
the 40 pt step (`data-step` on the break line) keeps them on the grid.

**Port kinds.** The shipped parts use two generic kinds: `vac` on pumping
ports (pumps, chambers, load lock, gauges), whose wires start as *Pumping
line*, and `gas` on gas fittings (cylinders, MFC), whose wires start as *Gas
line*. Valves and the gas volume carry none, so they join either side and a
wire from them takes the far end's style, else the style already on the
line (below). `vac` and `gas` do not mate, so a
gas line run straight into a pumping port is reported. The sized kinds
(`kf16`, `kf25`, `kf40`, `cf133`, `cf275`, `cf450`, `iso100`; `vcr4`,
`swg4`) are declared for parts that know their hardware: each mates with the
generic kind of its side, and two different sizes warn (an adapter is
implied). No shipped part uses a sized kind yet.

**Several twin sets.** With Vacuum, Plumbing, HVAC and House electrical, `twin_libraries()` holds ten libraries.
A part swaps only inside its own set (`modes.twin_partners`): Swap to Twin,
Convert Diagram to Library, the panel switch on convert and `svglint
--twins` all pair PAPER_2pt with SLIDES_3pt, JOETEK_2pt with JOETEK_3pt and
PLUMBING_2pt with PLUMBING_3pt, HVAC_2pt with HVAC_3pt and ELECTRICAL_2pt with ELECTRICAL_3pt, never across (a `gate_valve` is in both
JOETEK and PLUMBING; each pairs inside its own mode).

## The plumbing mode (phase 5)

`plumbing.yaml` declares one twin set, the **PLUMBING** library, generated by
`tools/gen_plumbing.py`: household water supply, drain-waste-vent and gas
piping drawn as a plan / schematic (the isometric riser view is deferred).
Folders: `valves` (gate, globe, ball, check, pressure-reducing, mixing,
hose bib, backflow preventer), `fittings` (union, cap, cleanout, vent
through the roof), `fixtures` in plan view (lavatory, kitchen sink, toilet,
bathtub, shower, dishwasher, washing machine, floor drain) and `equipment`
(tank and tankless water heaters, water and gas meters, softener, filter,
expansion tank, circulator and sump pumps), `gas` (gas cock, regulator,
sediment trap, range and fireplace in plan view) and `heating` (boiler,
solar collector, solar storage tank with coil, plate heat exchanger,
relief valve).

| Presentation | Library | Pipe (lead) | Outline | Fine |
| ------------ | ------- | ----------- | ------- | ---- |
| Paper | `PLUMBING_2pt` | 2 | 1.5 | 0.9 |
| Slides | `PLUMBING_3pt` | 3 | 2 | 1.2 |

Every part has leads. Fixtures take their supplies at the top, hot on the
left of cold, and drain at the bottom; inline parts run left to right.

**Wire styles**: *Pipe* (default, black), *Cold water* (blue `#1f5fbf`),
*Hot water* (red `#c62828`), *Hot return* (red, long dash), *Waste* (dark
gray `#555555`), *Vent* (dark gray, dashed), *Gas* (amber `#b26a00`,
dash-dot), *Heating supply* (orange `#e65100`), *Heating return* (orange,
dashed), *Solar loop* (green `#2e7d32`). Square corners, like elbows; width
2 / 3 per presentation. The patterns keep the lines apart in black and
white.

**Port kinds**: `cold`, `hot`, `drain`, `vent`, `gas`, `heat_supply`,
`heat_return`, `solar`, each picking the style of the same name (`drain`
picks Waste). The boiler's supply and return are `heat_supply` /
`heat_return`, the solar collector and the tank's coil `solar`; the heat
exchanger carries no kind, as it sits between any two loops. `drain` mates with `vent`
(a vent ties into the drain stack); hot and cold never mate, so hot water
run into a cold inlet is reported. Valves, unions, caps, the expansion
tank and the circulator carry no kind. The mixing valve's tempered outlet is `hot`;
the water heater's T&P relief is `drain`.

**A wire with no kind at either end follows the line** (Joe, 2026-12-14),
in any mode that declares port kinds (Vacuum, Plumbing; not Circuits, where
a dashed wire is not continued past a resistor). A pipe drawn on from a
valve or a node takes the style of a wire already on that port, else of a
wire on the part's other ports when the part declares no kinds (the line
passes through a valve or a union). Only a style of the same mode counts;
with nothing on the line it starts as the default (Pipe, Pumping line).
`commands/wire_style_command.line_style_key`. A port kind still wins.

## The house electrical mode (phase 6)

`electrical.yaml` declares one twin set, the **ELECTRICAL** library,
generated by `tools/gen_electrical.py`: a personal circuit map of a house,
drawn as a schematic (which breaker feeds which devices, in order), not a
permit floor plan. One wire is one circuit run. Folders: `service` (meter,
main breaker, 1-pole, 2-pole, GFCI and AFCI breakers, subpanel, disconnect,
generator, ground rod), `receptacles` (duplex, switched, GFCI, weatherproof,
USB, 240 V), `switches` (single-pole, 3-way, 4-way, dimmer, occupancy),
`lights` (ceiling, recessed, wall, outdoor, strip, ceiling fan, fan with
light, exhaust fan), `equipment` (junction box, smoke detector; range,
dryer, water heater, AC, EV charger, furnace, dishwasher, disposal,
refrigerator) and `low_voltage` (transformer, doorbell, chime, thermostat,
data jack, TV outlet).

| Presentation | Library | Wire (lead) | Outline | Fine |
| ------------ | ------- | ----------- | ------- | ---- |
| Paper | `ELECTRICAL_2pt` | 2 | 1.5 | 0.9 |
| Slides | `ELECTRICAL_3pt` | 3 | 2 | 1.2 |

Two-terminal devices take power at `line` (left) and pass it on from
`load` (right), the names on a GFCI's terminals.

**Wire styles**: *Circuit* (default, black), *240 V* (red `#c62828`),
*Switch leg* (black, dashed, as plans draw it), *Low voltage* (purple
`#7b1fa2`, dotted), *Data* (blue `#1f5fbf`), *Coax* (teal `#00838f`,
dash-dot), *Ground* (green `#2e7d32`). Square corners; width 2 / 3 per
presentation.

**Port kinds**: `line` (120 V), `line240`, `switched`, `low_voltage`,
`data`, `coax`, `ground`, each picking its style (`line` picks Circuit,
`switched` Switch leg). Lights' ports are `switched`, and `line` mates
`switched`: a wire from a switch (no kind) into a light starts as a switch
leg, and a light fed straight from an outlet is not flagged. 120 V and
240 V never mate, nor mains and low voltage. Switches, a breaker's bus
side, the meter, disconnect and junction box carry none.

**Labels**: breakers have a name slot for the circuit number and a value
slot for the rating (`20 A`, `30 A` for 2-pole, `200 A` main); other parts
have an empty name slot for a room or circuit. `tools/gen_labels.py` keeps
these in `LIBRARY_TABLE`, because `water_heater` and `dishwasher` share
stems with PLUMBING.

Not yet (from the design's phase 6, deferred while the map is schematic):
curved switch-leg wires, home-run arrows and tick marks, and a floor-plan
underlay.

## The HVAC mode

`hvac.yaml` declares one twin set, the **HVAC** library, generated by
`tools/gen_hvac.py`: a home's heating, ventilation and air conditioning as a
single-line schematic, built first for a split heat pump. Folders:
`equipment` (air handler, heat pump outdoor unit, gas furnace, ductless
mini-split head, ERV/HRV, electric heat strips), `air` (supply diffuser,
return grille, floor register, exhaust fan, range hood, outdoor intake and
exhaust hoods, filter, manual and motorized dampers, transition),
`refrigerant` (service valve, filter drier, TXV), `condensate` (trap,
condensate pump) and `controls` (thermostat).

| Presentation | Library | Duct | Vapor | Pipe (lead) | Outline | Fine |
| ------------ | ------- | ---- | ----- | ----------- | ------- | ---- |
| Paper | `HVAC_2pt` | 4 | 3 | 2 | 1.5 | 0.9 |
| Slides | `HVAC_3pt` | 6 | 4.5 | 3 | 2 | 1.2 |

**Two line weights.** A duct is heavier than a pipe, so air reads apart
from refrigerant before colour does; the vapor (suction) line is 1.5 times
the liquid line, as the copper is. The library's `lead_width` is the pipe
weight; duct and vapor leads are drawn at their styles' widths and checked
per kind (above). A duct's *size* is not its weight: it goes in a label
(`8"`, `14×8`).

**Wire styles**: *Duct* (default, black), *Supply air* (blue `#1565c0`),
*Return air* (red `#c62828`, dashed), *Outside air* (green `#2e7d32`,
dash-dot), *Exhaust air* (brown `#6d4c41`, dotted), all at duct width with
square corners; *Liquid line* (magenta `#ad1457`) and *Vapor line* (teal
`#00838f`, heavier) with 8 pt corners, as bent soft copper; *Condensate*
(grey `#555555`, as plumbing's Waste), *Control wire* (purple `#7b1fa2`,
dotted, as electrical's Low voltage) and *Gas* (amber, dash-dot, as
plumbing's) at pipe width.

**Port kinds**: `supply_air`, `return_air`, `outside_air`, `exhaust_air`,
`liquid`, `vapor`, `condensate`, `gas`, `control`, each picking the style of
the same name. `outside_air` mates `return_air` (a fresh-air intake ducted
into the return); supply and return never mate. Filters, dampers,
transitions, heat strips and the refrigerant valves carry none, so a wire
from them follows the line they sit on.

**Labels**: equipment is rated (`3 ton`, `60 kBTU/h`, `10 kW`), terminals
and transitions sized (`6"`, `20×20`, `8"→6"`), the filter `MERV 11`; the
rest named by abbreviation (AH, ERV, VD, ZD, TXV). `LIBRARY_TABLE` in
`tools/gen_labels.py`.

Not yet: double-line (true-to-size) ducts, a zone controller, humidifier.

## The flowchart mode

`flowchart.yaml` declares one twin set made by `tools/gen_flowchart.py`. It
was a shared library (`flowchart/`, three shapes, offered in every mode)
until 2026-12-15, when Joe made it a mode of its own; another mode reaches
it like any other mode's library, through "show other". Old diagrams'
`flowchart/process`, `decision` and `terminal` rebind on load to the Paper
twins (`io/retired_parts.py`, `MOVED`).

| Presentation | Library | Outline | Title label |
| ------------ | ------- | ------- | ----------- |
| Paper | `FLOWCHART_2pt` | 2 | 11 pt |
| Slides | `FLOWCHART_3pt` | 3 | 15 pt |

Fills are coloured by role and the same in both presentations (Joe's call).
Folders: `shapes` (terminal, process, predefined process, decision, data,
document, multiple documents, database, manual input, manual operation,
preparation, loop limit, delay, display, on- and off-page connectors, merge,
extract, annotation) and `graph CMT` (a graphulator-style node with eight
compass ports, and the home-plate port glyph; an early try at graphs).

**No leads**: a wire starts on the outline, which is inset by half its
width so a port on the viewBox edge touches it. A port on a slanted or
curved side sits on the drawn line and states its direction with
`data-approach` (component spec, *ports*), so a curved wire still leaves
square to the side. The boxes stretch sideways in steps of 40.

**Wire styles**: *Flow* (default: curved, arrowhead at the end), *Flow
(square)* (orthogonal, 8 pt corners), *Data* (dashed), *Link* (curved, no
arrowhead), *Note* (grey, dotted, no arrowhead: an annotation's tie). All
`#333333`, the outline colour, at the presentation's outline width. No port
kinds.

**Curved routing and arrowheads** are wire features, not this mode's: any
wire may take `routing: curve` and `heads`, and any mode's styles may set
them. The geometry is in `utils/geometry.py` ("Curved routing"); `.dgm` 2.8
stores `"routing_mode": "curve"`, optional `"curve_arms"` and `"heads"`.

**Cables** are wire styles too (`items/cable_wire.py`): a style with
`cable: coax` or `cable: twisted_pair` draws its wires as that cable, sized
by `cable_size` (and a coax's `cable_outline`); the wire's width is the
conductor's. Circuits ships Coax thin / med / fat (your COAX1 drawings'
diameters 15 / 27.2 / 37.4) and Twisted pair, with heavier outlines and a
wider twist in its Slides and Lab presentations. `.dgm` 2.10 stores
`"cable": {"kind", "size", "outline", "ends"}` on the connection.

Not yet: shapes that show their title when placed (labels are off by
default everywhere), sliding perimeter ports, graphulator's angle and label
tools.

## Fields

```yaml
id: circuits            # unique; a user manifest with this id replaces the shipped one
name: Circuits          # shown to the user (mode menu, File ▸ New in Mode)
version: 1              # manifest format version
order: 10               # sort order; ties break on id
shared: false           # true: offered in every mode, never hidden (flair)
leads: required         # required | optional | none (read from phase 2)
show_all_libraries: false   # the Open mode: offer everything

presentations:
  paper:                # presentation id; order matters (Convert menu order)
    name: Paper
    purpose: papers     # a few words; the MCP server's instructions use it
    libraries:
      PAPER_2pt:        # the library's top-level folder under components/ (case-insensitive)
        display_name: Paper (2 pt)
        grid: 20
        lead_width: 2   # exact: an attached wire takes this width. null = no convention, check off
        corner_radius: 4    # rx of rounded bodies. null = no convention
        linecap: butt
        linejoin: round
    labels:             # optional: defaults tools/gen_labels.py bakes into parts
      size: 10
      font: null        # null = follow the app's annotation font
      port_sizes: [24, 16]   # (name, value) on a port pentagon
      math_font: null   # cm / stix / stixsans / dejavusans for $...$; null = Settings > Math font
    wire_styles:        # optional: this presentation's overrides, by style id
      heavy:
        width: 4
  slides:
    ...
  lab:
    name: Lab
    twin: false         # its library has parts of its own, not twins of the
    libraries: ...      # others: left out of the twin set and never converted

wire_styles:            # optional (phase 2); none: the Open mode's set
  solid:                # style id: no '/'; the key is circuits/solid
    name: Solid         # shown in the Style menu
    default: true       # what a new wire starts with (at most one)
  dashed:
    name: Dashed
    dash: [3, 2]        # visible dash, gap, ... in wire widths; 0 = dot
  heavy:
    name: Heavy
    width_scale: 1.5    # times the leads' width (width: 4 is absolute pt)
    color: "#1f6fb2"    # #rrggbb; quote it (an unquoted # starts a comment)
    corner_radius: 8
    routing: ortho_45   # ortho | ortho_45 | direct | curve; unset keeps the wire's
    heads: end          # arrowheads: none | end | start | both; unset keeps the wire's
  coax_med:
    name: Coax med
    cable: coax         # draw the wire as a cable: none | coax | twisted_pair
    cable_size: 27.2    # coax diameter, or a twisted pair's full swing (pt)
    cable_outline: 1    # coax outline weight; the wire's width is the pin's

port_kinds:             # optional (phase 3): what attaches at a port
  kf25:                 # the id a part writes as data-kind="kf25"; no spaces
    name: KF25 flange   # shown in warnings and by the MCP server
    wire_style: pumping # a style id of this mode's set; unset: the default
    mates: [kf25_clamp] # kinds it joins without an adapter (besides itself)
```

Unknown keys are ignored, so a manifest written for a later phase still
loads in an earlier one. Write manifests in block style
with flow lists only for short scalar lists (`[24, 16]`, `[3, 2]`): that is the subset
the no-PyYAML fallback reads, and `tests/test_modes.py` checks every shipped
manifest parses the same both ways.

## Twins

A mode with two or more twin presentations is a twin set. Each twin
presentation's first library joins the set, and parts are matched across it by relative
path, else by a unique file name, and must agree on port names, positions and
label slots (see the component spec). Twins are **hand-tuned redraws**, not
rescales: each SVG is its own design, and a cheap second presentation for a
new mode is generated as real files by a `tools/gen_*.py` script, never
scaled at render time.

A presentation marked `twin: false` stays out of its mode's set. Circuits'
**Lab (6 pt)** is one: `CRYO_WIRING_6pt`, large-format dilution-fridge and
lab wiring, whose parts are drawn for the fridge and share none with Paper
or Slides. Changing a diagram to or from Lab changes the libraries offered
and converts nothing; the twin check and Convert to Library leave it out,
and the wiring checks fall back to the majority guess. New fridge and
lab-wiring libraries are designed at 6 pt and join this presentation.
Each twin-set mode is its own set: parts are never paired across modes.

**Folded modes.** Cryo wiring used to be a mode of its own (`cryo_wiring`).
It is now Circuits · Lab: a `.dgm` or setting that names `cryo_wiring` is
read as `circuits` / `lab`, and a wire key `cryo_wiring/<style>` as
`circuits/<style>` (`modes.profile.RENAMED_MODES`, which also takes
`new_diagram(mode="cryo_wiring")` from the MCP server).

## Your own modes, presentations and libraries

Nothing here needs the repository: a user's library is a folder of SVGs the
app scans (`~/.diagrammer/components/` or an Additional Library Folder,
whose top-level folders are libraries), and a user's mode is a manifest at
the top of that library folder (or in `~/.diagrammer/modes/`). The walkthrough, with Claude doing the drawing, is
[guides/new-mode-with-claude.md](guides/new-mode-with-claude.md); the
`diagrammer-mode` skill (`.claude/skills/`) follows it.

| You want | Write |
| -------- | ----- |
| Parts for an existing library (a Circuits part) | SVGs under a folder named like the library (`~/DiagrammerParts/PAPER_2pt/…`); no manifest |
| A **library** of your own in an existing presentation | an `extends:` manifest that adds a presentation, or a sidecar `library.json` if no mode should own it |
| A **presentation** of an existing mode (Circuits · Poster) | `extends: circuits` with only the new `presentations` entry; its library folder |
| A **mode** (Home brewing) | a manifest with a new `id`, at least one presentation, its library folders |

```yaml
# ~/.diagrammer/modes/circuits-poster.yaml
extends: circuits
presentations:
  poster:
    name: Poster
    purpose: posters
    libraries:
      POSTER_4pt:          # a top-level folder in a scanned library root
        display_name: Poster (4 pt)
        lead_width: 4
        grid: 20
```

**`extends:`** merges `presentations`, `wire_styles` and `port_kinds` into
the named mode by key: a new key is appended (a new presentation joins the
Convert menu after the shipped ones), a repeated key replaces that entry
whole; `name` or `order` replace the mode's. The file follows the shipped
manifest when the app updates, which a whole copy does not. Extensions apply
after every plain manifest, in file-name order, so one can extend a user's
own mode too. A new presentation is a twin of the mode's others unless it
says `twin: false`, so Convert Diagram to Library swaps parts that have a
twin in it (by path inside the library) and leaves the rest.

**What follows a user's manifest**, once it loads: the mode menu, File ▸ New
in Mode, the library panel, wire styles and port kinds (phase 1 to 3, as for
a shipped mode); svglint, the in-app validator and the Inspector check its
libraries against its `lead_width`, `grid`, `corner_radius` and port kinds
(the profile's source reads `manifest`; a `library.json` still wins); its
twin set converts, swaps and weight-checks like a shipped one. **What does
not**: a shipped library's conventions, which stay the shipped ones even if
a user's manifest lists the library with other numbers, and `tools/gen_labels.py`,
which bakes label sizes into shipped parts only.

**Installing.** Library ▸ Import Library… (a `.zip`) and Library ▸ Use
Library Folder… (a folder) both go through `diagrammer/library_import.py`.
It reads the bundle (library folders plus any manifests), shows what it
holds, and then either copies it to `~/.diagrammer/libraries/<name>/` with
the manifests at its top level, or, for a folder whose manifests already sit
at its top level, uses it where it is. Either way the folder is registered
as an Additional Library Folder, so its manifests load from there. A file in
`~/.diagrammer/modes/` that would shadow one of them (same file name or same
`id`) is renamed `<name>.yaml.bak-<time>`, which the loader ignores. Then it
reloads and runs the checks below. A manifest that would not load stops the
import before anything is written. Nothing in a bundle is executed; a zip
with absolute or `..` paths is refused.

**Moving between computers.** Keep the library folder, its manifests and
`STYLE.md` included, in a synced or backed-up place, and on each computer
use Library ▸ Use Library Folder… ▸ Use Where It Is (or add it under
Settings ▸ Libraries ▸ Additional Library Folders). A new Diagrammer version
leaves `~/.diagrammer/` and that folder alone. Diagrams need none of this:
a `.dgm` embeds the SVG of every part it uses.

**Checking.** Three front ends, all reading the same code:

* `python -m diagrammer.modes check [FOLDER] [--components ROOT …]`: every
  user manifest that did not load and why (from `~/.diagrammer/modes/`, the
  enabled library folders, and FOLDER, a library folder not added in the
  app yet, whose libraries are looked up there too); what each adds; where each library's
  folder was found (the overlay, the shipped tree and the enabled Additional
  Library Folders, read from `settings.json`); a whole-copy warning that
  suggests `extends:`; and the twin check across the set, wherever its
  folders are. Exit status 1 on an error. No Qt.
* `python -m diagrammer.svglint <library folder>`: the parts, against the
  manifest's conventions.
* `python -m diagrammer.review_sheet LIB_2pt LIB_3pt -o review.png [--notes]`:
  a **review sheet**, twins side by side at one scale, drawn from the app's
  own parser: leads in magenta, each port ringed with an arrow the way a
  wire leaves it (red off the 5 pt grid) and its name and kind, label slots
  with their defaults, stretch lines, and the validator's verdict under each
  part. `--notes` prints the same facts as text. This is what a person
  accepts a part on.

The MCP server has the first and last as `check_library` (which also
re-reads the libraries and modes, so new parts can be placed) and
`review_library` (the sheet and its notes, a page at a time).

## Adding a library or a mode to the repository

1. Put the library folder under `src/diagrammer/components/`.
2. Declare it in the manifest of the mode it belongs to (a new presentation,
   or a new `*.yaml` for a new mode). Without that it validates against the
   generic profile, with no lead-weight check, and the library panel treats
   it as one of the user's own folders (shown in every mode).
3. If it has twins, run `python -m diagrammer.svglint --twins
   src/diagrammer/components` and, for labels, `python tools/gen_labels.py`.
4. Update the literals in `tests/test_modes.py` if a phase-0 constant moved on
   purpose.

The design and the phases after this one are in the Claude Doc "Diagrammer
modes: design proposal".
