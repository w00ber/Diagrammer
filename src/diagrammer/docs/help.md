# Diagrammer Help

*Help is divided into chapters, listed on the left and in the **Help** menu; click one to jump to it. To find something, type in the **Search** box above. Every match is highlighted, chapters without a match are dimmed, **Return** goes to the next match and **Shift+Return** to the previous one.*

---

## Getting Started

Diagrammer is a tool for building diagrams using SVG components. Drag components from the **Component Library** panel onto the canvas (or double-click one and click where it goes), connect their ports with wires, and arrange them into circuit schematics, flowcharts, or general diagrams.

New here? **Help ▸ Tutorials ▸ Getting Started** walks through a first
circuit in about ten minutes, and the other tutorials in that menu take
one topic each.

### Basic workflow

1. **Place components** — drag from the library panel, or search by name
2. **Connect ports** — click a port (blue circle) and drag to another port
3. **Route wires** — use trace routing mode (W) to click-place waypoints
4. **Arrange** — move, rotate, flip, align components
5. **Save** — Ctrl+S to save as `.dgm`, or export as SVG/PNG/PDF

### Modes and presentations

Every diagram is drawn in a **mode** — what you are drawing, such as
**Circuits**, **Vacuum**, **Plumbing**, **HVAC**, **House electrical** or
**Flowchart** —
and, where the mode has more than one, a **presentation**: where it will be
shown, such as **Paper** (2 pt lines) or **Slides** (3 pt lines). Circuits
has a third, **Lab (6 pt)**, for large-format dilution-fridge and lab wiring
diagrams. The diagram remembers both in its `.dgm` file.

- **The library panel offers the diagram's own library first**, then the
  shared one (flair), then any folders of your own. Libraries of
  other modes are hidden, so parts come in at the right weight without you
  having to think about it.
- **Change it** with the **Mode** button at the top of the library panel
  (under *Drawing mode*, showing e.g. *Circuits · Slides*). Pick
  another mode, or another presentation of the same mode. Changing the
  presentation also swaps every part that has a twin (Paper ⇄ Slides), the
  same as **Routing → Convert Diagram to Library**. Either is one undo step.
  Circuits' **Lab (6 pt)** has parts of its own rather than twins, so moving
  a diagram to or from Lab changes the libraries offered and converts
  nothing.
- **Borrowing parts from another mode**: a diagram may mix modes freely. Under
  **Other libraries** in the same menu, tick the libraries you want to show,
  or **Show All Other Libraries**. They are listed below the diagram's own,
  and only the matching presentation is offered (a Paper diagram sees Paper
  libraries). The choice is saved with the diagram.
- **New diagrams** start in the mode and presentation you picked last.

**Flowchart** has the usual flowchart shapes (terminal, process, decision,
data, document, database, preparation, connectors and more) in
`FLOWCHART_2pt` (Paper) and `FLOWCHART_3pt` (Slides), both with coloured
fills. A shape is blank until you switch on its **title** label (right-click
the shape, or the Properties panel) and type the step. Wires drawn from a
shape are **Flow** wires: curved (see **Curved wires**) with an arrowhead at
the end. **Flow (square)** routes orthogonally instead; **Data** is dashed,
**Link** has no arrowhead, and **Note** is dotted, for tying an annotation
bracket to a shape. Process-like boxes stretch sideways for longer text.
The **graph CMT** folder has a graph node with eight compass ports and the
home-plate port glyph, a first try at graphulator-style graphs. Diagrams
made with the old shared `flowchart` library open on the new shapes.
  **File → New in Mode** picks one explicitly.
- **Open** is the mode that hides nothing and assumes nothing: every library
  is offered, as before modes existed.
- **Older files** have no mode saved. When one is opened, the mode is read
  off its parts: the library most of them come from decides, and any other
  mode library it uses is shown too. Nothing in the file changes until you
  save it.

**Vacuum** draws pumping systems and gas manifolds with the JOETEK library
(pumps, valves, gate valves, chambers, load lock, gas cylinders, MFC,
gauges), at Paper (2 pt pipes) or Slides (3 pt pipes). Pipes turn with
rounded corners (8 pt radius). A pipe drawn from a pump, chamber or gauge starts as a **Pumping
line**, one from a gas cylinder or MFC as a **Gas line** (dark gray; save
your own look with **Save Style…**); running a gas line
straight into a pumping port is drawn but flagged, since it needs a valve or
an adapter. Chambers have no lead stubs: attach a pipe anywhere along the
wall where the ports are (one every 20 pt, and the middle of each dome).
Chambers, the load lock and the gas volume stretch both ways in 40 pt steps;
the middle ports stay in the middle.

**Plumbing** draws household piping as a plan or schematic with the
PLUMBING library: valves (gate, globe, ball, check, pressure-reducing,
mixing, hose bib, backflow preventer), fittings (union, cap, cleanout, vent
through the roof), fixtures in plan view (lavatory, kitchen sink, toilet,
tub, shower, dishwasher, washing machine, floor drain) and equipment (water
heaters, meters, softener, filter, expansion tank, pumps), gas (gas cock,
regulator, sediment trap, range, fireplace) and heating (boiler, solar
collector, solar storage tank, heat exchanger, relief valve), at Paper (2 pt
pipes) or Slides (3 pt). Fixtures take their supplies at the top, hot on the
left of cold, and drain at the bottom. A pipe drawn from a hot port starts
as **Hot water** (red), from a cold port as **Cold water** (blue), from a
drain as **Waste**, from a vent as **Vent** (dashed) and from a gas port as
**Gas** (dash-dot); the boiler's supply and return start as **Heating
supply** (orange) and **Heating return** (orange, dashed), and the solar
collector and tank coil as **Solar loop** (green). A pipe drawn on from a valve or a tee continues the
line it is on: past a valve on a cold line it is Cold water too. With
nothing on the line yet it starts as plain **Pipe**; pick another from the
**Wire Style** menu. Hot water run into a
cold inlet is drawn but flagged.

**House electrical** draws a map of a house's circuits — which breaker
feeds which outlets, switches and lights, in order — as a schematic rather
than a floor plan, with the ELECTRICAL library: the service (meter, main
and branch breakers, GFCI and AFCI breakers, subpanel, disconnect,
generator, ground rod), receptacles (duplex, switched, GFCI, weatherproof,
USB, 240 V), switches (S, S3, S4, dimmer, occupancy), lights (ceiling,
recessed, wall, outdoor, strip, ceiling fan, fan with light, exhaust fan),
equipment (junction box, smoke detector, and appliances as lettered boxes)
and low voltage (doorbell transformer, button and chime, thermostat, data
jack, TV outlet), at Paper (2 pt) or Slides (3 pt). One wire is one
circuit run. Devices take power at their left port (**line**) and pass it on
from the right (**load**), so a daisy chain reads left to right. A wire
from a 120 V part starts as **Circuit** (black), from a 240 V part as
**240 V** (red), into a light as a dashed **Switch leg**, and low voltage,
data, coax and ground each have a style of their own. Breakers have label
slots for the circuit number and the rating. A 120 V circuit run into a
240 V outlet, or mains into a doorbell, is drawn but flagged.

**HVAC** draws a home's heating, ventilation and air conditioning as a
single-line schematic with the HVAC library: equipment (air handler, heat
pump outdoor unit, furnace, mini-split head, ERV, heat strips), air parts
(supply diffuser, return grille, floor register, exhaust fan, range hood,
outdoor intake and exhaust hoods, filter, dampers, transition), refrigerant
(service valve, filter drier, TXV), condensate (trap, pump) and the
thermostat, at Paper or Slides. Ducts are drawn heavier than pipes (4 and
2 pt on Paper, 6 and 3 pt on Slides). A duct from a supply port starts as
**Supply air** (blue), from a return as **Return air** (red, dashed), and
outside and exhaust air have their own; the line set is a **Liquid line**
and a heavier **Vapor line**, with **Condensate** and the thermostat's
**Control wire** beside them. Parts with no kind (filters, dampers, valves)
follow the line they sit on. Put a duct's size in a label: registers and
transitions have a slot for it. Supply air run into a return grille is
drawn but flagged.

Folders you hide under **Settings → Library** stay hidden whatever the mode.
Modes are described by small manifest files (`src/diagrammer/modes/`); you
can add your own at the top of one of your library folders (or in
`~/.diagrammer/modes/`).

### Navigation

| Action | How |
|--------|-----|
| Pan | Middle-click drag, or two-finger scroll on trackpad |
| Zoom at cursor | Scroll wheel (pinch on trackpad) |
| Zoom in/out (centered) | <kbd data-key="view.zoom_in">Ctrl++</kbd> / <kbd data-key="view.zoom_out">Ctrl+-</kbd> |
| Zoom to fit all | <kbd data-key="view.fit_all2">Ctrl+0</kbd> |
| Zoom to rectangle | <kbd data-key="view.zoom_window">Z</kbd>, then click-drag a rectangle (click to zoom in, Shift+click to zoom out) |
| Show / hide grid | <kbd data-key="view.toggle_grid">G</kbd> |

### Tips

- **Grid alignment**: Design SVG ports at multiples of the grid spacing (default 20pt) for clean snapping
- **Stroke matching**: A wire takes its width from the lead it starts at, so draw leads at the library's weight — 2 pt in PAPER_2pt, JOETEK_2pt, PLUMBING_2pt and ELECTRICAL_2pt, 3 pt in SLIDES_3pt, JOETEK_3pt, PLUMBING_3pt and ELECTRICAL_3pt, 6 pt in CRYO_WIRING_6pt; HVAC draws duct leads heavier, at their wire style's width (each library's weight is declared in its mode manifest, `src/diagrammer/modes/`)
- **Butt caps**: Use `stroke-linecap: butt` on leads so they end flush at the port; see the component spec
- **Corner rounding**: The corner radius (Settings > Line Styles) controls how smoothly wires turn. Components with a `leads` layer get automatic lead shortening for seamless rounded corners.
- **Zoom for precision**: Use Z (zoom window) to zoom into detailed areas
- **Double-click wire to move**: Double-click a wire segment to select all its waypoints, then grab any handle to move the entire wire
- **Wire extension**: In trace mode (W), click a wire endpoint to extend it with new segments

---

## Placing and Managing Components

### Placing Components

- **Drag and drop** from the Component Library panel on the left
- **Search** by typing in the search box at the top of the library
- **Grid view** — click the Grid toggle for a compact thumbnail view
- **List view** — click the List toggle for a tree view with nested categories
- **Part names on hover** — rest the pointer on a thumbnail or row in the library and its name appears at once; rest it on a placed part on the canvas and, after a short pause, you get its name and the library it came from. **View › Show Part Names on Hover** (key <kbd data-key="view.toggle_hover_names">T</kbd>) turns this on and off; Settings › Libraries has the same switch and sets the canvas pause (500 ms by default, 0 for at once).
- **Favorites** — right-click a component, select "Add to Favorites"
- **Recently used** — automatically shown at the top of the library
- **Show in File Browser** — right-click a component or category to open its directory in Finder/Explorer
- **Open in Default App** — right-click a component to open its SVG in whatever app your system associates with SVG files
- **Open With** — right-click a component and pick an editor (Inkscape, Illustrator, a text editor…). Editors found on your machine are offered automatically; anything you choose is remembered, and the list is editable under Settings › Libraries › External Editors. Edits to a component file show up after restarting Diagrammer.

Components snap to the grid by default. The nearest port to your click determines which grid point the component snaps to.

### Library Table View

View all components in a library category as a reference table:

- **Right-click** a category in the tree view and select **View as Table**
- Click the **grid button** on a category header in grid view
- Click **View All as Table** at the top of the library panel

The grid button and **View All as Table** are toggles: while their table is the tab in front they show pressed, and clicking again closes the table and returns to the diagram you were last in.

Table views open in separate tabs. They support zoom (scroll wheel), pan (middle-button drag or two-finger scroll), and zoom window (Z key). Export the table view via File > Export as SVG/PNG/PDF while the table tab is active.

**Placing a part by double-click:** double-click a part in the library panel (list or grid) or in a table. From a table, Diagrammer switches back to the diagram you were last in with the part held under the pointer; click to place it. From the panel, nothing is drawn until the pointer reaches the canvas (the status bar says a part is waiting), and then the part appears right under it. **Shift+click** places a copy and keeps holding the part for another; <kbd data-key="canvas.escape">Esc</kbd> or a right-click puts it back without placing. The table stays open in its tab for the next part.

- **Ctrl+W** — close the active tab
- <kbd data-key="view.next_tab">Ctrl+Shift+]</kbd> / <kbd data-key="view.prev_tab">Ctrl+Shift+[</kbd> — show the next / previous tab (diagrams, tables and the Validation report alike)
- The tab bar is hidden while only one diagram is open

### Managing Your Components

Everything in the Library panel is one of two things, and the panel says which:

- **Shipped** components come with Diagrammer. They update when the app does.
- **Your copies**, marked with a small blue dot, live in
  `~/.diagrammer/components/` and are never touched by an update.

#### Editing a shipped component

Just edit it. Diagrammer cannot change a shipped file — it lives inside the
application — so when you save, it writes **your own copy** instead and uses
that from then on. The Save button says so before you press it. The shipped
version is left alone, so you can go back at any time.

Because only the components you actually edit get copied, everything else keeps
receiving updates. If a future release changes something you have edited,
Diagrammer tells you in the status bar and **Library ▸ Library Overrides** lets
you compare the two side by side, keep yours, or revert.

#### Right-click a component

- **Inspect & Validate…** (⌘I) — see below
- **Move to Category…** — for a shipped component this puts *your copy* in the
  new category and hides the shipped one; both are reversible
- **Hide from Library…** / **Remove…** — a shipped component can only be
  hidden, and that can be undone from Library ▸ Library Overrides. One of your
  own can be hidden *or* moved to the Trash.
- **Compare with / Revert to Shipped Version…** — on one of your copies
- **Open With** — hand the file to Illustrator, Inkscape or any editor you
  choose, then come back and re-check it

### Stretchable Components

Some components (e.g., coax cables) can be stretched. When selected, orange diamond handles appear at the edges. Drag a handle to stretch the component while keeping connections intact.

### Component Labels

Some parts carry optional labels, such as a designator (`R`) and a value
(`50 Ω`). They are off until you switch them on:

- **Right-click the part ▸ Labels** and tick a label, or use the **Labels**
  rows at the bottom of the Properties panel.
- **Edit the text** in the Properties panel, or **double-click the label** on
  the canvas. Press Return (or Cmd/Ctrl+Return) to finish, Escape to cancel.
  `$...$` gives math, as in annotations. The canvas follows as you type:
  text typed in the Properties field shows on the part at once (math after
  a short pause), and while you edit a math label on the canvas its rendered
  form is shown just below the edit box. The whole edit is one undo step.
- **Several lines**: press **Shift+Return** for a line break, on the canvas or
  in the Properties field. The lines line up on the side facing the part:
  flush left for a label to the right of the part, flush right for one to its
  left, centred above, below or inside it. Math labels follow the same rule.
  To choose for yourself, set **Left**, **Centre** or **Right** in the
  label's justify box in the Properties panel, or right-click the label ▸
  Justify Label Lines; **Auto** goes back to the rule above.
- **Drag a label** to move it. It keeps that place relative to the part when
  you rotate or flip it. **Labels ▸ Reset Label Positions** puts it back.
- **Size**: each library sets a default (10 pt in PAPER, 14 pt in SLIDES).
  The *pt* field in the Properties panel overrides it for one label; set it
  back to the default to follow the library again.
- **Rotate** a label 90° at a time with the *⟲* button in the Properties
  panel, or right-click the label ▸ Rotate Label 90°.
- **Knockout** (the *KO* box, or right-click the label) paints the canvas
  colour behind the text, so a wire routed through the label stops short of
  the text instead of striking through it.
- **View ▸ Hide Component Labels** hides every label in the diagram without
  forgetting which ones were on.
- **Settings ▸ Component labels on a rotated part** chooses how labels turn
  with their part. The default, *Lean with the part, never upside down*, tilts
  a label with a slanted part (by at most 45°) but never lets it read upside
  down or mirrored: a part turned 150° gets a label leaning 30°, and a part at
  a quarter turn gets level text. *Always horizontal* keeps every label level;
  *Turn and mirror with the part* rotates labels rigidly with it.

### Compound Components

Create reusable components from your diagrams:

1. Select the components, wires, and shapes you want to combine
2. File > **Create Component from Selection**
3. Choose a name and save location
4. The new component appears in the library (press <kbd data-key="file.refresh_libraries">F5</kbd> / File → Refresh Libraries if it does not)

Unconnected ports become the new component's ports. Stretched and styled components are baked into the exported SVG.

---

## Selecting and Arranging

### Selecting and Moving

| Action | How |
|--------|-----|
| Select | Click an item |
| Multi-select | Shift+click, or drag a rubber-band rectangle |
| Move | Click and drag a selected item |
| Copy | Ctrl+C |
| Cut | Ctrl+X |
| Paste | Ctrl+V (offset from original) |
| Duplicate | Option/Alt+drag |
| Select all | Ctrl+A |
| Delete | Delete or Backspace |
| Bring forward / send backward | Ctrl+] / Ctrl+[ |
| Bring to front / send to back | Ctrl+Alt+] / Ctrl+Alt+[ |

When moving a component, the port nearest to your grab point snaps to the grid.

A component is picked by its drawing, not its bounding box: click on (or within a few pixels of) its lines, or inside a closed body such as an amplifier triangle. The part the pointer is over shows a faint blue halo, so you can see what a click will pick before you click. When two parts crowd each other, the one whose lines are nearest the pointer wins, and a small part drawn inside a larger enclosure stays clickable. A rubber-band rectangle still selects any part whose box it touches.

### Transforms

| Key | Action |
|-----|--------|
| <kbd data-key="edit.rotate_ccw">Space</kbd> | Rotate 90° counter-clockwise |
| <kbd data-key="edit.rotate_cw">Shift+Space</kbd> | Rotate 90° clockwise |
| <kbd data-key="edit.fine_ccw">R</kbd> | Fine rotate 15° CCW |
| <kbd data-key="edit.fine_cw">Shift+R</kbd> | Fine rotate 15° CW |
| <kbd data-key="edit.flip_h">F</kbd> | Flip horizontal |
| <kbd data-key="edit.flip_v">Shift+F</kbd> | Flip vertical |

#### Rotation pivot

Both kinds of rotation turn about the same point:

- **The port under the pointer.** Hover over a port of the selected part (or of any part in a selected group) until its dot turns orange, then press <kbd data-key="edit.rotate_ccw">Space</kbd>, <kbd data-key="edit.rotate_cw">Shift+Space</kbd>, <kbd data-key="edit.fine_ccw">R</kbd> or <kbd data-key="edit.fine_cw">Shift+R</kbd>. That port stays exactly where it is, so a wire attached there keeps its end, and you can keep pressing the key to step around it.
- **A pinned port.** **Shift+click** a port to pin it as the pivot (it pulses green); rotations then turn about it without your having to hover. Press **Escape** to clear the pin. A port under the pointer wins over the pin.
- **Otherwise, the centre** of the selection (a lone part's own centre).

A port counts only if its part is being rotated: hovering a port on some other part, or a pin left on one, is ignored and the selection turns about its centre.

With grid snapping on, 90° rotations and flips about the centre keep parts on the grid: the selection turns about the grid point (or grid-cell centre) nearest its centre, so ports that were on the grid stay on it. A single part may shift slightly — up to about half a grid cell — to make this work. Turning about a port that sits on the grid keeps the grid without any shift. Wires inside the selection keep their shape and their routing mode, so they still route orthogonally when you move a part afterwards. Fine rotation can't keep the grid, and wires inside the selection switch to Direct routing.

### Groups

| Shortcut | Action |
|----------|--------|
| <kbd data-key="edit.group">Ctrl+G</kbd> | Group selected items |
| <kbd data-key="edit.ungroup">Ctrl+Shift+G</kbd> | Ungroup (pops one nesting level) |
| <kbd data-key="edit.join_wires">Ctrl+J</kbd> | Join two wires at overlapping endpoints |

Groups support nesting — grouping already-grouped items creates an outer group. Ungrouping removes only the outermost level.

### Layers

Layers let you organize diagram elements and control their visibility and editability.

#### Layers panel (right side)

- **Click** a layer to make it active — new items go to this layer
- Items on the active layer **flash briefly** when you switch layers
- **Double-click** a layer to toggle visibility
- **Right-click** a layer for Show/Hide, Lock/Unlock, Rename

#### Keyboard shortcuts

| Key | Action |
|-----|--------|
| <kbd data-key="edit.toggle_layer_visible">Shift+H</kbd> | Show / hide active layer |
| <kbd data-key="edit.toggle_layer_lock">Shift+L</kbd> | Lock / unlock active layer |

Both toggles are undoable, and the status bar carries a standing
⚠ warning for as long as any layer is hidden or locked — a hidden
layer otherwise looks exactly like an empty canvas.

**Hidden layers** — items are invisible but preserved. Wires to hidden items remain in the file.

**Locked layers** — items cannot be selected, moved, or modified. Useful for protecting a finished layer while working on another.

### Alignment

Select two or more components, then:

| Shortcut | Action |
|----------|--------|
| <kbd data-key="edit.align_h">Ctrl+Shift+H</kbd> | Align centers horizontally (same Y) |
| <kbd data-key="edit.align_v">Ctrl+Shift+V</kbd> | Align centers vertically (same X) |

#### Port-based alignment

For precise port alignment instead of center alignment:

1. **Ctrl+click** specific ports on different components (they turn red)
2. Press <kbd data-key="edit.align_h">Ctrl+Shift+H</kbd> or <kbd data-key="edit.align_v">Ctrl+Shift+V</kbd>
3. The components move so the selected ports line up

---

## Wiring

What the mouse does on the canvas is the **tool**: **Select**, **Direct
Select**, **Wiring** or **Zoom** ("mode" always means the diagram's drawing
mode above). The **Tool** chip at the top right of the canvas names it. Select
is drawn quietly; while Direct Select
(<kbd data-key="routing.direct_select">A</kbd>), Wiring
(<kbd data-key="routing.trace">W</kbd>) or Zoom
(<kbd data-key="view.zoom_window">Z</kbd>) is on, the chip is filled in a soft
colour and a thin frame of the same colour runs around the canvas, so you can
tell at a glance. <kbd data-key="canvas.escape">Esc</kbd> goes back to Select.
The cursor is a **crosshair** while Wiring.

While a wire is being drawn, ports are shown on the part you started from and on parts near the cursor; the port the wire will snap to pulses. **Settings → Line Styles → Show ports while wiring** changes this to every part on the canvas, or to the snap target only. Snapping works the same in every mode.

### Quick connect (drag)

1. Hover over a component to reveal its ports (blue circles)
2. Click a port and drag — a rubber-band line appears
3. Drag near another port — it highlights green with a pulse
4. Release to complete the connection

### Trace routing mode (W)

For precise routing with waypoints:

1. Press <kbd data-key="routing.trace">W</kbd> to enter trace routing mode (crosshair cursor)
2. Click a source port, wire endpoint, or empty space to start
3. Click on empty space to place waypoints (anchor points)
4. Click a target port to complete the connection
5. **Double-click** on empty space to finish with a free end
6. **Escape** (or **Backspace**) takes back the last waypoint; with none left it drops the wire, and one more **Escape** leaves trace mode. Right-click drops the wire at once.

The wire's free end shows exactly where the next waypoint will go: the nearest grid point, or the port or wire it will snap to. Hold **Shift** to snap to a finer grid instead: 5 pt on a 10, 20 or 25 pt grid (the port pitch of the shipped parts), 1 pt on a 5 pt grid, 0.5 pt on a 1 pt grid. Hold **Ctrl** (**Cmd** on macOS) to lock the segment to horizontal or vertical; it still snaps along that line, so a wire leaving an off-grid port stays straight. Shift and Ctrl combine.

### Starting from existing wires

- Click near an existing wire's **endpoint** to start a new trace from there
- The new segment is automatically joined to the existing wire when finished
- To **extend** a wire: in trace mode, click the wire's endpoint, place new waypoints, then double-click or click a port to finish. The new waypoints are appended to the existing wire.

### Editing wires

- **Select** a wire to see waypoint handles (blue squares)
- **Drag** a waypoint handle to move it (snaps to grid)
- **Shift+click** waypoints to multi-select, then drag any selected handle to move them together
- **Drag-select** (rubber-band) waypoints when a single wire is selected
- **Double-click** a wire segment to select all waypoints for easy whole-wire dragging
- **Ctrl+click** a segment to insert a new waypoint
- **Ctrl+Shift+click** a waypoint to delete it
- **Right-click** a waypoint for a context menu with "Delete Waypoint"

### Curved wires

Set a wire's **Routing** to **curve** in the Properties panel (or pick a
style that uses it, such as Flowchart's **Flow**) and it becomes one smooth
curve instead of horizontal and vertical runs. It leaves each port straight
along the port's lead, or square to the side of a shape, and bends in
between, the way wires leave the ports of a node editor.

- **Select** a curved wire to see a round handle off each end, on a dashed
  line from the port. **Drag** a handle along that line to set how far the
  wire runs straight before it bends: further out makes a wider, squarer
  bend, closer in a tighter one. **Double-click** a handle to put it back to
  automatic. Each drag is one undo step.
- **Waypoints** work as on any wire (**Ctrl+click** to add one, drag to
  move it): the curve passes through each one smoothly.
- A curved wire has no segments to drag (Direct Select passes over it) and
  draws no crossover hops.
- Curves are offered in every mode, and export to SVG and PDF as true
  curves.

How the curve is built: each stretch between two points is a cubic Bézier.
Its two inner control points sit out along the direction the wire leaves and
arrives at, so the curve starts and ends exactly along those directions. How
far out (the handle you drag) is 0.45 of the distance between the ends,
kept between about one and four grid squares; at 0.45 a bend is a little
squarer than a quarter circle.

### Arrowheads at the ends

**Arrowheads** in the Properties panel puts a filled arrowhead at the wire's
**end** (the port you drew it to), its **start**, or **both**. The wire stops
at the arrowhead's base, so no line shows under the tip, and the head points
along the wire's last stretch (on a curve, square into the shape). Its size
follows the direction-arrow size in **Settings → Line Styles**, and grows
with a heavy wire. Flowchart's styles set it for you.

### Selecting wire segments (Direct Select, A)

The **Direct Select** tool works on the segments of wires rather than on whole
wires, like the direct-selection tool in Illustrator. Press
<kbd data-key="routing.direct_select">A</kbd> (or **Routing › Direct Select
Tool**); the pointer becomes a hollow arrow and the Tool chip reads
**Direct Select**.

- **Click** a segment to select it. A straight run is one segment, even where an
  old bend point sits in the middle of it.
- **Shift+click** adds a segment to the selection, or takes a selected one out.
- **Drag a box** from empty canvas to select every segment the box touches, on
  any wire. Shift+drag adds to what is already selected.
- **Drag** any selected segment to move all of them together, on the grid.
  Segments next to them stretch, or gain a corner, so every wire stays
  horizontal and vertical and stays connected. A wire end on a part stays where
  it is; a free end on a selected segment moves with it.
- **Arrow keys** nudge the selected segments (Shift for a finer step).
- <kbd data-key="edit.delete">Del</kbd> removes the selected segments. Each
  wire splits at the gaps; every new loose end is a free wire end you can wire
  to later, and a piece with nothing left goes. One undo puts it all back.

<kbd data-key="canvas.escape">Esc</kbd> or
<kbd data-key="canvas.select_mode">V</kbd> goes back to Select. Parts can't be
selected with this tool.

### Free wire endpoints

Wires terminated in empty space (free ends) have draggable anchor points at both ends. Dragging an endpoint anchor moves the wire's end. Dragging anywhere else along a wire that touches no part moves the whole wire, bends and all. Free wires can be copied (Ctrl+C/V) and duplicated (Option/Alt+drag).

A wire from a part to a free end (a stub) is not part of the part. Dragging the part leaves the free end where it is and re-routes the stub; Option/Alt+drag and Copy take the part alone. To take the stub too, select it as well (Shift+click, or drag a box around both). Drop a part so one of its ports lands on a free end and the two connect: the wire now ends on the port, and one undo takes back both the move and the connection.

### Wire end dots

A free end can carry a terminal marker: **No Dot** (the default), **Filled Dot**, or **Open Dot** (a hollow circle). This is separate from the automatic dot drawn where three or more wires meet, which is controlled by the junction-dot setting.

- <kbd data-key="edit.cycle_end_dot">D</kbd> cycles the dot No Dot → Filled → Open → No Dot; <kbd data-key="edit.cycle_end_dot_back">Shift+D</kbd> cycles the other way. With the mouse over a free end, it changes that end. Otherwise it changes every free end of the selected wires, and they all switch to the same style.
- **Ctrl+Alt+click** (Cmd+Option+click on macOS) on a free end cycles its dot. Within about 10 screen pixels of a free end, this gesture changes the dot; farther along the wire it places a direction arrow (see below).
- **Right-click** a free end and choose **Wire End** → **No Dot / Filled Dot / Open Dot**.

Each change is one undo step. Ends where two or more wires meet have no end dot.

**Part lead ends** take the same dots. Right-click near the tip of a part's lead and choose **Lead End** → **No Dot / Filled Dot / Open Dot**; <kbd data-key="edit.cycle_end_dot">D</kbd> / <kbd data-key="edit.cycle_end_dot_back">Shift+D</kbd> with the mouse over a lead end, and **Ctrl+Alt+click** on it, cycle it too. The dot is sized from the lead's line width and drawn in the lead's colour, so a lead that has taken its wire's colour gives the dot that colour as well. It stays on the part through moves, rotation, copy and paste, and swapping to a twin, and it is saved with the diagram. A lead end with a wire attached keeps its dot, which then marks the connection.

### Wire joining

- **Automatic**: When routing a new wire to an existing wire's endpoint, the wires are merged automatically with corner rounding at the join
- **Manual (Ctrl+J)**: Select two wires with overlapping endpoints, press <kbd data-key="edit.join_wires">Ctrl+J</kbd> to join them into one continuous wire

### Wire-to-wire junctions

To tap into an existing wire:
- While routing, click near an existing wire — a junction is created
- Turn junction dots off everywhere with **Settings → Line Styles → Show junction dots**

A junction gets the automatic dot only where three or more wires meet. Two wires meeting at a junction are just a bend or a straight run, so no dot is drawn there — for example, after you delete the branch of a tee.

To drop the dot on **one** tee and keep it everywhere else, right-click the tee and untick **Junction → Show Dot**, or put the mouse over it and press <kbd data-key="edit.cycle_end_dot">D</kbd> (or **Ctrl+Alt+click** it). Do the same again to bring the dot back. The choice is one undo step, is saved with the diagram, and survives copy and paste.

### Wire crossings

Where two unconnected wires cross, the crossing is drawn plain or as a
semicircle **hop** on the top wire. The default is set in **Settings → Line
Styles → Wire crossings**. Right-click any crossing for **Wire Crossing →
Default / Plain Crossing / Hop Over**, **Swap Which Wire Hops**, and **Flip
Hop Side** to override that one crossing.

### Joining wires that only look connected

Wires that only *look* connected can be joined after the fact:
- **Crossing:** right-click where two wires cross and choose **Wire Crossing → Convert Crossing to Junction**. Both wires are split so four legs meet at one dotted junction.
- **Tee:** right-click where a wire end or a component's lead touches the middle of another wire without being connected, and choose **Convert Tee to Junction**. The wire is split at a dotted junction. A component lead is joined through a zero-length connector that draws nothing; if you later move the component, it becomes an ordinary wire that keeps the part connected. An element running *along* the wire, or touching its end, is not a tee.

Each conversion is one undo step.

### Direction arrows (signal flow)

Add arrows to a wire to indicate signal flow:

- **Ctrl+Alt+click** (Cmd+Option+click on macOS) on a wire places an arrow at that point — no selection needed. You can also right-click a wire and choose **Add Direction Arrow Here**. Very close to a free wire end the same gesture changes the end dot instead (see **Wire end dots**).
- **Drag** an arrow to slide it along its wire (it stays on the wire, and follows the wire through reroutes)
- **Double-click** an arrow to flip its direction
- **Ctrl+Shift+click** an arrow to delete it
- **Right-click** an arrow for a **Direction Arrow** menu: **Flip Direction**; style (**Default Style / Filled / Hollow**); **Properties…** (direction, size, and outline width, each with a "use default" option); and **Delete Arrow**
- **Remove All Arrows** in the Properties panel clears every arrow on the selected wire

Placing, dragging, flipping, and deleting all work without first selecting the wire.

**Direction is sticky.** When you flip an arrow (double-click or **Flip Direction**) or set Forward/Backward in its **Properties…** dialog, arrows you place afterward — on any wire — inherit that same direction, until you flip again or restart the app.

New arrows use the default style from **Settings → Line Styles** (filled or hollow, size, outline width); arrows without per-arrow overrides update live when the default changes.

### Cables (coax and twisted pair)

A cable is a wire style: draw it with the **Wiring** tool like any wire, and it is drawn as a coax or a twisted pair. Circuits offers **Coax thin**, **Coax med**, **Coax fat** and **Twisted pair**, sized and weighted like the COAX1_THIN / MED / FAT parts of the document's presentation (Paper, Slides or Lab). Draw the wire, then pick one in Properties ▸ **Wire Style** or right-click ▸ **Wire Style**.

- **Anchors, segment drags, curved routing and Direct Select** work as on any wire. Each end points along the wire's last segment, so add an anchor to aim an end.
- **Properties ▸ Cable** sets the kind (None, Coax, Twisted pair), the **Size** (a coax's diameter, a twisted pair's swing) a coax's **Outline** weight, its **Fill** and its **Outline color** (unset, the outline takes the wire's colour; **Default Colors** goes back). The wire's **Width** and **Color** are the centre pin's, or the strands'. **Save Style…** keeps a look you made as a style of your own, with its corner radius.
- **Ends**: each coax end is **Face** (the dielectric, with the centre pin), **Back** or **Cut** (the wavy broken-off end). <kbd data-key="edit.flip_h">F</kbd> with only cables selected swaps the two ends; with anything else selected, F mirrors as usual. Right-click also has **Swap Cable Ends** and each end's style.
- A twisted pair's two strands meet at each end's port.
- **Breaks** ("..." gaps, as on the _EXT coax parts) place, drag and delete like direction arrows: **Ctrl+Alt+click** on the cable, or right-click ▸ **Add Break Here**; drag a break to slide it; **Ctrl+Shift+click** or right-click ▸ **Delete Break** removes it.
- A cable is never joined, extended or teed into, and never hops over another wire.
- Changing the presentation (Paper, Slides, Lab) restyles every cable and styled wire that still looks as its style says, so a Slides coax gets the Slides outline and pin weight. A wire you changed by hand keeps its look.

Not yet: cables in Create Component from Selection or the Claude (MCP) tools, and ribbon or multi-line cables.

### Routing options (Routing menu)

| Option | Description |
|--------|-------------|
| Wiring Tool | Click-to-place waypoints (W key) |
| Snap to Grid | Waypoints snap to grid |
| Snap to Port | Wire endpoints snap to nearby ports |
| Snap to Angle | Waypoints snap to angle increments |
| Discrete Angle Routing | Route with configurable angle steps (default 15°) |
| Show Junctions | Toggle junction dot visibility |
| Regularize Wiring | New wires match the leads they connect (Shift+W; also a toolbar checkbox) |
| Regularize Now… | Highlight every wire (and part) that doesn't match, then fix them all in one undo step after you confirm |
| Check Wiring… | List wires that don't match their leads, and fix or keep each one |
| Convert Diagram to Library | Swap every part with a twin to Paper or Slides: `PAPER_2pt` / `SLIDES_3pt` for Circuits, `JOETEK_2pt` / `JOETEK_3pt` for Vacuum, `PLUMBING_2pt` / `PLUMBING_3pt` for Plumbing, `HVAC_2pt` / `HVAC_3pt` for HVAC, `ELECTRICAL_2pt` / `ELECTRICAL_3pt` for House electrical, `FLOWCHART_2pt` / `FLOWCHART_3pt` for Flowchart; in a diagram of that mode this changes its presentation |

### Regularize Wiring (Shift+W)

On by default; toggle it with the **Regularize wiring** checkbox in the
toolbar, **Routing → Regularize Wiring**, or <kbd data-key="routing.regularize">Shift+W</kbd>. A wire continues a
part's lead, so in this mode:

- **A new wire takes the width and color of the lead it starts from** (or ends
  on, when it starts at a junction). A wire between two junctions takes the
  style of the wires already on them.
- **Wiring leads that don't match** — a 2 pt `PAPER_2pt` part to a 3 pt
  `SLIDES_3pt` one — still makes the wire, and a notice appears beside it.
  It offers, in this order: **Swap** the part to its twin in the other
  library (see *Swap to Twin* below); **Set … lead to …**, which changes the
  lead on that one placed part (see *Lead overrides*); **Use 2 pt** /
  **Use 3 pt** for the wire, which marks it as set on purpose; or
  **Ignore**. The choice that matches the diagram's presentation comes
  first, in bold (in Open, Circuits' Lab, or a mode without twins, the
  library most of the diagram uses).
- **Setting a wire's width or color by hand** in the Properties panel shows a
  note under the fields when it no longer matches its leads. Keeping it marks
  the wire as set on purpose, so it is not flagged; **Match Leads** puts it
  back.

With the mode off, wires keep the default color and nothing is reported.

### Swap to Twin

Most `PAPER_2pt` parts have a **twin** in `SLIDES_3pt`, and every
`JOETEK_2pt` part one in `JOETEK_3pt` (and every `PLUMBING_2pt` part one in
`PLUMBING_3pt`, every `HVAC_2pt` part one in `HVAC_3pt`, every `ELECTRICAL_2pt` part one in `ELECTRICAL_3pt`): the same drawing at the other line
weight, with the same ports in the same places. Right-click a
placed part and choose **Swap to SLIDES_3pt Twin** (or **PAPER_2pt**) to
replace it. It keeps its position, rotation, flip, stretch, layer and groups,
and each wire stays on the port of the same name. Wires that followed the old
lead follow the new one where the leads at their ends now agree; wires set on
purpose are left alone. It is one undo step. A part with no twin shows the
entry greyed out.

**Routing → Convert Diagram to Library** does the same for every part at
once: pick `PAPER_2pt` or `SLIDES_3pt` and each part from the other library
that has a twin is swapped, in one undo step. The status bar says how many
were converted and names any part left as it was for want of a twin; if any
wiring findings remain, the Check Wiring panel opens with them.

In a Circuits diagram, converting changes its presentation too (Paper or
Slides), in the same undo step, and the library panel follows. In an Open
diagram, which shows every library, the panel instead shows the library you
converted to and hides its twin. Folders you had hidden in one library stay
hidden in the other, and every other library keeps its setting. Turn that off
under **Settings → Library → Open-mode diagrams: switch the library panel to
the target library on Convert Diagram to Library**.

### Lead overrides

Select a part and the Properties panel lists its **Leads**: one row per port,
with the lead's width and colour on *this* placed part. Changing one
overrides that lead here only; the component file in the library is never
changed. An overridden port is shown in bold with a dot, and **Reset** puts
it back to the library's lead. Overrides are saved with the diagram and
travel with copy, paste and duplicate. New wires and the wiring checks see
the lead as overridden, so a wire on it is expected to match it.

You rarely need a colour override: **a lead is drawn in the colour of the
wire attached to it**, so recolouring a wire recolours the leads it joins.
Only the colour follows; the width stays the library's, so a 2 pt part on a
3 pt wire still stands out as coming from the other library. A colour set
here wins over the wire's. Leads and wires are drawn beneath the part's
outline, so a coloured wire or lead never paints over the part's linework.

### Check Wiring…

Regularize Wiring only sees a wire as it is drawn. **Routing → Check
Wiring…** audits the wires a diagram already has, which is what you want for
an older diagram or one built with the mode off. It opens a panel beside the
canvas listing every wire whose width or color differs from its leads,
grouped by kind:

- **Wire width / colour differs from its lead** — the fix takes the lead's.
  A lead takes its wire's colour, so colour is only reported for a lead
  given a colour by override, or a part whose lead is not a separate stem.
  Making the lead match the wire instead (a swap, or a lead override) is
  offered after it.
- **Leads at the ends differ** — a 2 pt lead wired to a 3 pt one. Swapping a
  part to its twin is offered first, then both widths for the wires, the
  choice matching most of the diagram first within each; choosing a width
  marks the wires as set on purpose.
- **Joined wires differ** — wires meeting at junctions, with no part lead to
  say which is right. One option per width or color present.
- **Wire width differs from the presentation's** — a run with no part lead
  to follow (junction to junction) whose width isn't the one the diagram's
  presentation draws: a 2 pt run in a Slides diagram. It is only a flag:
  **Use 3 pt** sets it, **Keep as drawn** (or **Reject**) keeps your width.
- **Part from another presentation's library** — a wired part from Paper in
  a Slides diagram (or any presentation's part in another's). Also only a
  flag, since it may be on purpose: **Swap** to its twin when there is one,
  or **Keep as drawn**.

Selecting a finding selects its wires and frames them on the canvas.
**Accept** applies the chosen fix as one undo step; **Accept all like this**
applies the same fix to every finding of that kind, also as one undo step.
**Reject** keeps the wires as they are and marks them as set on purpose, which
is saved with the diagram, so they are not flagged again. Tick **Show
rejected** to list those too, greyed; **Restore** clears the mark. The list
follows the diagram in front and updates as you edit, including on undo.

### Regularize Now…

Regularize Wiring styles new wires only; a wire you resized by hand stays as
you left it. **Routing → Regularize Now…** fixes every existing wire at once:
it applies the fix Check Wiring would recommend for each finding, all as
**one undo step**.

Before anything changes, every wire and part that would change is selected
on the canvas (the view widens to include them if needed) and a dialog lists
what each becomes, e.g. *Wire CAP1:bottom – IND1:top: width 6 pt → 2 pt*.
**Regularize** applies it; **Cancel** puts your selection and view back.

What it leaves alone:

- wires marked as **kept on purpose**. A wire whose width or colour you type
  in Properties while Regularize Wiring is on is marked this way (the note
  under the field says so), as is a rejected finding or a width chosen for
  disagreeing leads. The dialog counts them, and its **Also regularize the
  wires kept on purpose** checkbox includes them: they are then highlighted
  and reset with the rest, and lose the mark;
- findings with no recommended fix, such as leads that disagree when the
  diagram has no clear library, or junction runs with no lead to follow:
  those are decisions, so the dialog counts them and Check Wiring lists them;
- port kinds that don't mate, runs whose width differs from the
  presentation's, and parts from another presentation's library.

Where the diagram's library settles it, the recommended fix can be a swap to
a part's twin or a lead override rather than a wire change, exactly as Check
Wiring preselects it; the dialog names those parts.

### Wire properties

Select a wire to edit in the Properties panel: style, line pattern, width, color, corner radius, routing mode (Ortho, Ortho+45°, Direct, Curve) and arrowheads at its ends. When the wire carries direction arrows, the panel also shows a **Direction arrows: N** count and a **Remove All Arrows** button.

### Wire styles

Each mode comes with named **wire styles**: Circuits has **Solid**, **Dashed**, **Long dash**, **Dash-dot** and **Dotted**. Pick one under **Style** in the Properties panel (for one wire or a whole selection; one undo step), or right-click a wire and choose **Wire Style**. The settings in the outlined box under **Style** (line pattern, width, corner radius, colour, routing) belong to the style. **Line → Custom…** takes your own dash and gap lengths in wire widths (`4, 1`; `0` draws round dots).

- **Which styles are offered** depends on the part the wire starts on: a wire from a Circuits part offers Circuits' styles, a wire from a Vacuum part offers Vacuum's. A wire from a junction or a flair part offers the diagram's mode's. A wire keeps its style when it runs into another mode's part.
- **New wires** get the mode's default style, which is solid and takes its leads' width and colour, the same as before styles existed.
- **Dashes** are drawn with round caps, and pattern lengths are measured in wire widths, so a dash reads the same on a 2 pt and a 3 pt wire.
- **Changing a setting by hand** marks the style modified: it shows as **Dashed\***, with *\* Style modified. Not saved.* under the settings. Pick the style again to drop your changes.
- **Save Style…** keeps the wire's look as a style. Keep the name to update that style (other wires still using it follow, one undo step), or type a new one to add a style to the mode. Saved styles belong to you, not the diagram, so every diagram offers them.
- **Delete Style…** removes the wire's style from the list, after asking. Wires that use it keep how they look. The mode's default style can't be deleted.
- **Settings → Line Styles → Reset Wire Styles to Factory Defaults…** removes your saved styles and brings deleted ones back.
- Files from before wire styles open unchanged: their wires are Custom and solid.

### Port kinds

Some parts say what attaches at a port: a KF25 flange, a CF 2.75 flange, a pipe fitting. The part's mode decides what each kind means.

- **A wire drawn from such a port** starts in the style that kind calls for (a pumping line, a gas line) instead of the mode's default. If the start has no kind, the other end's kind counts. You can change the style afterwards as usual.
- **Kinds that don't mate** (a KF25 flange piped to a CF one) are never refused: the wire is drawn and, with **Regularize Wiring** on, a notice says *Port kinds don't mate*. **Routing → Check Wiring…** lists it too. **Keep as drawn** (or **Reject**) marks it as intended, for when the adapter is implied; that mark is saved with the diagram, and **Show rejected** brings it back.
- Each end is checked against its own part's mode, so a diagram mixing modes is fine.
- Circuit parts have no kinds: their leads already decide the wire.

---

## Text, Shapes and Images

### Annotations

Add text annotations to your diagrams:

- <kbd data-key="draw.text">Ctrl+Shift+T</kbd> — add a text annotation at the center of the view
- Double-click an annotation to edit its text. Return starts a new line;
  Shift+Return or Cmd/Ctrl+Return finishes, as does Escape or clicking elsewhere
- Supports **LaTeX math**: `$...$` for inline math, `$$...$$` for display math (matrices, `align`, …)
- Edit font, size, bold/italic, and color in the Properties panel

### Simple Shapes

**Draw menu** provides basic shapes:

- **Rectangle** — resizable with 8 grab handles, adjustable corner radius
- **Ellipse** — resizable
- **Line** — two-point line with optional arrowheads

**Double-click** any shape to edit its properties (stroke color, width, fill, dash pattern, arrowheads).

### SVG Images

Place any SVG — a logo, a plot, a figure from another program — on the canvas
as a picture rather than a component:

- **File → Import SVG Image…**, or
- **Paste** SVG copied from another app (Illustrator, VectorCraft, a browser…).
  Diagrammer's own Ctrl+C takes priority while it is the most recent copy.

Images resize from 8 handles, and rotate and flip like components. They have no
ports, so wires cannot attach to them.

### Per-Instance Style Overrides

Double-click a component (or right-click ▸ **Edit Part…**, or **Edit Part…**
in the Properties panel) to open the **Edit Part** window for that placed part:

- The part is drawn large, unrotated and unstretched. Hover over an element
  to highlight it; click to select it. **Shift**+click adds or removes an
  element. Where elements overlap, click the same spot again to step to the
  one beneath.
- The element list beside the drawing offers the same elements, for ones
  that are hard to click.
- Change stroke colour, fill, width, line caps and opacity for the selected
  elements. **Reset to Default** removes this part's overrides from them.
  A colour button drops down a grid of common colours, the colours already
  used in this diagram (wires, shapes, annotations, other parts' element
  styles; most used first) and the ones you picked recently this session;
  **Custom…** opens the full colour dialog.
- Changes apply to this placed part only; other copies and the library
  symbol are unchanged. Every change can be undone from the main window.
- The window stays on its part when you select something else on the canvas,
  and the part keeps its blue halo while the window is open. Opening it again
  brings the same window forward; it closes when the part is deleted.

An element style is saved with the diagram by the element's *position* in the
component's SVG file (the second shape in the artwork layer, say), not by
what it looks like. Editing the component file afterwards so that elements
are added, removed or reordered (in Illustrator, or with a validator fix
such as *Remove stray anchor points*) can move a saved style onto a
neighbouring element. After editing a part, open diagrams that restyle it,
check the styled elements, and use **Reset to Default** and reapply any that
moved. Lead overrides are stored the same way.

---

## Saving and Exporting

| Action | Shortcut |
|--------|----------|
| New diagram (in a new tab) | Ctrl+N |
| Open | Ctrl+O |
| Save | Ctrl+S |
| Save As | Ctrl+Shift+S |
| Export SVG | File > Export as SVG |
| Export PNG | File > Export as PNG |
| Export PDF | File > Export as PDF |
| Copy selection as image (for other apps) | Ctrl+Shift+C |
| Close Tab | Ctrl+W |
| Next / Previous Tab | Ctrl+Shift+] / Ctrl+Shift+[ |

### Several diagrams at once

Each diagram opens in its own tab. **New** and **Open** add a tab rather than
replacing the diagram in front of you — unless that one is an empty, untouched
Untitled, which is reused. Opening a file that is already open just switches to
its tab. Undo history, layers and selection belong to each diagram; grid, snap
and routing settings apply to all of them. Copy in one tab and paste in another
to move parts between diagrams. A **•** after a tab's name means unsaved
changes; closing that tab, or quitting, asks first.

### Pasting into other apps

**Edit → Copy Selection as Image** (Ctrl+Shift+C) puts the selection on the
system clipboard as PDF, SVG *and* PNG, so Keynote, PowerPoint, Illustrator,
Inkscape and VectorCraft each take the best format they understand. Plain
<kbd data-key="edit.copy">Ctrl+C</kbd> copies inside Diagrammer only — for pasting into another diagram.

### Light-on-dark (Invert Polarity)

**View → Invert Polarity** (Ctrl+Alt+I) draws every diagram white-on-black,
for dark slides. Every colour's lightness is mirrored and its hue kept: black
and white swap, greys mirror, pale fills become dark fills of the same hue, and
strong mid-tone colours (a red photon) barely change — so text on a filled box
stays readable.

The library panel and library tables switch too, so a part looks in the
panel the way it will once placed.

Polarity is drawn *on top of* your canvas colors and never changes them:
turning it off brings back exactly the background and grid you had. Canvas
colors are their own setting, independent of the interface theme — **View →
Appearance** offers **Canvas: Default (White)** or **Canvas: Custom Colors**,
and **Settings → Appearance** is where the custom background and grid are
picked. The menu, the Appearance submenu and Settings always show the same
state, whichever one you changed last.

**Theme Follows Polarity** (View → Appearance, on by default) keeps the
interface theme matched to the canvas: inverting switches to the **Dark**
theme, and turning inversion off switches to **Light**. It works the other way
too — picking **Dark** inverts the canvas and picking **Light** restores it.
**System** stays selected as long as your operating system's light or dark
mode already matches the canvas; otherwise the theme becomes Light or Dark
explicitly. When the app starts, the saved polarity wins and the theme is
brought into line with it. Turn the option off to set the theme and the
polarity independently. The same checkbox is in **Settings → Appearance**.

Exports and **Copy Selection as Image** come out as the canvas shows them.
SVG, PDF and the clipboard keep a transparent page (white ink, ready for a
dark slide); PNG gets a black page. Nothing in the diagram changes — the
switch is not an undo step, and the file opens normally in either mode. **Create Component from Selection**
always saves the normal colours, so the new part inverts like any other.
Text coloured with an inline rich-text colour keeps that colour.

**Picking colours while inverted.** Every colour picker — the swatch buttons
in Properties and Edit Part, their swatch grids and **Custom…**, the shape
dialog and Settings — shows colours as the canvas paints them, and the popup
says so. The swatch grid swaps to a palette tuned for a black page (white
to black neutrals, brighter hues). Pick the colour you want to *see*: Diagrammer stores the colour that
inverts to it, so it lands on the canvas, and in exports, exactly as picked.
The catch is the other polarity: a colour picked while inverted looks
mirrored once you turn polarity off (a dark brown becomes a pale tan). Only
strong mid-tone colours and mid grey look the same both ways.

### Examples and sessions

- **File → Examples…** opens the bundled example diagrams.
- On quit, the diagram in front is autosaved; **File → Restore Previous
  Session** brings it back.

### File format

Diagrams are saved as `.dgm` JSON files. All component positions, connections, waypoints, styles, layers, and transforms are preserved.

**Unsaved changes** — a prompt appears when closing a diagram's tab or quitting with unsaved changes. Choose Save, Discard, or Cancel.

### Export scaling

By default, exports are scaled to **33 %** of the on-screen scene size. This odd scaling has to do with the fact that we are using pts for scaling in the app and wanted to keep the default component sizes at round numbers (e.g. 100 pt strokes, 20 pt grid) for easy SVG authoring. For reference, 1 inch is 72 pt, so a 100 pt stroke becomes ~1.39 inches if exported at 100% scaling. By exporting at 33 %, that same 100 pt stroke becomes ~0.46 inches. For many of the elements that we define in the default libraries, this results in more typical on-paper sizing. As always, if your diagrams are destined for print, you should print out tests at the final scaling to ensure everything looks good at the intended size.

Change the scale in **Settings > Export**. A 100 pt object at 33 % becomes ~33 pt in the exported SVG, PNG, or PDF. The same scale is applied when copying to the clipboard (Ctrl+Shift+C).

Use **Reset to Default** in the Export settings tab to restore the factory default (33 %).

---

## Settings

Open Settings with <kbd data-key="edit.settings">Ctrl+,</kbd>.

### Line Styles
- Default wire width, color, corner radius and routing style
- Wire crossings (plain or hop) and **Show junction dots**
- **Show ports while wiring** — near the cursor (default), every part, or the snap target only
- Default direction-arrow style (filled or hollow), size, and outline width — arrows without per-arrow overrides update live when these change

### Snap Behavior
- Snap to port, snap to angle, angle increment, nudge step

### Libraries
- Which component libraries are visible
- **Additional Library Folders**: folders of your own component SVGs.
  Each subfolder becomes a category in the library panel; after adding files
  to one, <kbd data-key="file.refresh_libraries">F5</kbd> rescans. This is
  how the standalone app picks up parts made elsewhere, for example by Claude.
  (The shipped parts live inside the app: in `Diagrammer.app/Contents/Resources/`
  on macOS, in the `_internal` folder beside `Diagrammer.exe` on Windows.
  Leave them be: parts you save from the app go to
  `~/.diagrammer/components/`, which is read first, so your copy of a part
  wins without changing the shipped one.)
- **External Editors** offered under Open With
- Per-library conventions used by validation (see **Checking a Component**)

### Appearance
- Interface theme, and whether it follows the canvas polarity
- Canvas colors (default or custom background and grid) and Invert Polarity
- Keyboard shortcut hints overlay: shown at startup or not, and which corner

### Annotations
- Default font, size and color for new text
- LaTeX: optional system-LaTeX path, matrix column gap and row stretch

### Export
- Export scale (default 33 %) — controls the size of SVG/PNG/PDF exports and clipboard copies relative to the scene

### Keyboard Shortcuts
- Rebind any action; this help and the hints overlay follow your bindings

Settings persist across sessions in `~/.diagrammer/settings.json`.

---

## Making Components

### SVG Component Design

See [svg-component-spec.md](svg-component-spec.md) for the full specification on creating custom SVG components.

Key layers in a component SVG:
- `artwork` — the visual body
- `leads` — connection stems (dynamically shortened for rounded corners; painted beneath `artwork` and in the attached wire's colour)
- `ports` — connection points
- `labels` — optional per-part label slots (see *Component Labels*)
- `stretch` — break lines for stretchable components
- `tile` — repeating stretch content
- `snap` — snap anchor for decorative components
- `decorative` — marks component as freely resizable

### Checking a Component

Components are data, and a component can be wrong in ways that look perfectly
fine as a picture: a port a few points off the frame edge makes wires approach
from the wrong side, a lead that does not quite touch its port stops being
shortened, and a lead drawn at the wrong weight makes the attached wire step in
thickness at the join. Round-tripping a file through a vector editor causes all
three.

**Library ▸ Inspect & Validate Component** (⌘I) opens the component on a grid,
with its frame outlined, and marks anything it finds. Hover a mark for an
explanation of why it matters.

- **Grid** — 5, 10, 20 pt or your own. Components are designed on a 20 pt grid,
  but plenty of good ones sit off it deliberately, so the grid is shown rather
  than enforced.
- **Show ports** — ports, labels and stretch axes are drawn behind the symbol
  and faded, so a lead end stays visible under its port marker. Switch it off
  to see the drawing on its own.
- **Highlight changes** — rings the places where the fixed version actually
  draws differently. Worth reading the line above the diff: **many fixes change
  the file without changing the drawing at all**, and it says so when that is
  the case. Restoring a mangled port id or wrapping the artwork in a layer
  render identically by design — the preview looking unchanged is the fix
  working, not failing. When something *does* change it is often a single point
  at the end of a lead, which is what the rings are for.
- **Suggested fixes** — tick any you want. The preview updates as you tick, and
  the **Changes** box shows exactly what would be written. A fix marked ▲ moves
  geometry and is never pre-selected.
- **Fixed / Side by side / Overlay** — Side by side puts the original and the
  result over one continuous grid; Overlay ghosts the original underneath, which
  is the only way to see a change smaller than a point.
- **Save** writes the component (creating your copy if it was a shipped one);
  **Save as New** keeps both.

**Library ▸ Inspect SVG File…** does the same for any SVG, in a library or not —
use it after editing a component in an external editor. If the file changes while
the window is open, a bar offers to reload it.

**Library ▸ Validate Component Libraries…** checks a whole library and groups
what it finds by issue rather than by file, so a style point affecting seventy
components is one line with one button rather than seventy lines. Double-click
any row to open that component.

The report opens in a **Validation** tab beside your diagrams (⇧⌘] / ⇧⌘[ to
reach it) and keeps itself current: saving a component from the inspector
re-checks it at once, and coming back to the tab or the app re-checks any file
that changed on disk, e.g. in an external editor. Saving a shipped component
usually makes your own copy instead of changing the shipped file; the shipped
file's rows then read *replaced by your copy*, and opening one opens the copy.

### Importing a Library

**Library ▸ Import Library…** (also in the File menu) installs a library
bundle in one step: a `.zip` of component folders, and, for a new drawing
mode or presentation, its mode file (`.yaml`). It is what Claude hands back
when it makes a library for you (see *Building Diagrams with Claude*), and
how you install one someone shares.

Before anything is written it lists what the bundle holds: its libraries
with their part counts, the modes it adds or extends, and anything it would
replace. On OK it copies the bundle to your own folder, adds it under
**Settings ▸ Libraries ▸ Additional Library Folders** (the mode file stays
inside it), reloads the libraries and checks the parts against the
conventions the mode file declares. A new mode then appears in the library
panel's mode menu and in **File ▸ New in Mode**. Importing the same bundle
again replaces the earlier copy; an older mode file of yours that it would
clash with is kept as a backup beside it. Nothing in a bundle is run.

**Library ▸ Use Library Folder…** does the same for a folder. If the
folder's mode files sit at its top level, beside the library folders, you
can choose **Use Where It Is**: nothing is copied, and the app reads the
folder in place, so your later edits show up on **Library ▸ Refresh
Libraries**.

#### Moving between computers

Keep your library as one folder (library folders, mode file at the top,
`STYLE.md`) somewhere that syncs or is backed up, and on each computer use
**Library ▸ Use Library Folder…** ▸ **Use Where It Is** once. Installing a
new version of Diagrammer leaves it alone. Diagrams never depend on it: a
`.dgm` carries a copy of every part it uses. Without a synced folder, keep
the zip and import it again on the new computer.

#### Library conventions

Each library has its own house style — lead weight above all, since the wire you
attach takes its width from the lead. Settings ▸ Libraries lets you adjust what
each one is checked against, and a blank field means "no convention", which
switches that check off rather than failing it. A folder can also carry its own
`library.json`, which travels with the folder and wins over the setting.

---

## Building Diagrams with Claude (experimental)

Diagrammer includes an MCP server, `diagrammer-mcp`, that lets Claude (Claude
Desktop or Claude Code) build a diagram from this component library: place and
wire parts, look at a rendering, then save a `.dgm` you open here and finish by
hand. It runs on your machine, separately from this app.

A good use is to give Claude a picture, such as a hand sketch or a figure from
a paper, and ask for the same circuit as a `.dgm`. Don't expect a finished
figure. It gets the parts, the wiring and the labels in place, and you adjust
spacing and details here.

To set it up, choose **Help ▸ Connect to Claude…**. For Claude Desktop, press
**Connect**, then quit Claude Desktop completely and reopen it. For Claude
Code, copy the command shown and run it once in a terminal. If you later move
this app, connect again. If Diagrammer doesn't appear in Claude Desktop on a
work or school account, your organization may have turned off local servers.

It is experimental: the tools and their behavior may change.

Step-by-step guides are in the source repository, because each needs a
terminal or a Claude product rather than this app:

- [Installing from source](https://github.com/w00ber/Diagrammer/blob/main/docs/guides/install-from-source.md),
  which making components needs even if you use the standalone app.
- [Make components with Claude](https://github.com/w00ber/Diagrammer/blob/main/docs/guides/components-with-claude.md):
  new parts in a folder of your own, which this app then loads from
  **Settings ▸ Libraries ▸ Additional Library Folders**.
- [Make your own library, presentation or mode with Claude](https://github.com/w00ber/Diagrammer/blob/main/docs/guides/new-mode-with-claude.md):
  a whole set of parts in a style you choose, or a new drawing mode, which
  you then install here with **Library ▸ Import Library…**. Needs no
  installation beyond this app.
- [From a sketch to a .dgm](https://github.com/w00ber/Diagrammer/blob/main/docs/guides/sketch-to-dgm.md):
  a photo of a hand-drawn schematic, turned into a diagram.
- [Schematics in a Claude chat](https://github.com/w00ber/Diagrammer/blob/main/docs/guides/schematics-in-chat.md):
  Claude drawing with Diagrammer in its own sandbox, nothing installed here.
