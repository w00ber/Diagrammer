# Getting Started

In about ten minutes you will draw this: a coax line feeding a parallel LCR
resonator through a coupling capacitor.

![The finished circuit](figures/gs-labeled.png)

Diagrammer keeps its window clear of tool palettes on purpose. Most things
are a single key, and this walkthrough shows each key as you need it. The
keys shown here are the ones bound on your machine: if you change one in
**Settings ▸ Keyboard Shortcuts** (<kbd data-key="edit.settings">Ctrl+,</kbd>),
this page follows. Two keys are worth learning first:

- <kbd data-key="overlay.toggle">?</kbd> shows or hides a cheat sheet in the
  corner of the canvas, listing the keys that apply to what you have
  selected right now.
- <kbd data-key="help.help">F1</kbd> opens the full help.

The finished diagram is bundled: **File ▸ Examples… ▸ Getting Started**
opens a copy, if you would rather look than build.

---

## 1. The window

![The main window with the finished circuit open](figures/main-window.png)

- **Component Library** (left): the parts you can place. The **Mode** button
  at the top, under *Drawing mode*, says what kind of diagram this is. A new diagram starts in
  *Circuits · Slides*, whose parts are drawn with 3 pt lines that read well
  when projected. If the button says something else, click it and choose
  *Circuits*, then *Slides (3 pt)*. The search box below it finds a part by
  name.
- **Canvas** (middle): the diagram, on a 20 pt snapping grid. The **Tool**
  chip in its top right corner says which tool is active: *Select*, or
  *Wiring* and *Zoom*, which also put a coloured frame around the canvas.
- **Annotations** (bottom left): rectangles, ellipses, lines, arrows and
  text.
- **Properties** and **Layers** (right): details of whatever is selected,
  and the diagram's layers.

## 2. Place the parts

Open *SLIDES 3pt ▸ circuits ▸ LCR* in the library and drag `IND1`, `CAP1` and
`RES1` onto the canvas in a row, about five grid squares apart. Then drag
`GND3` from *circuits ▸ gnds* below them, and `COAX1_MED_LCUT` from
*circuits ▸ µwave ▸ coax and twp* off to the upper left. That is the coax
with a cut left end, which reads as a line coming in from off the page.

![The parts placed](figures/gs-parts.png)

Some parts look alike. Rest the pointer on a thumbnail and its name appears;
<kbd data-key="view.toggle_hover_names">T</kbd> turns those names on and off.
You can also double-click a part in the library and then click where it
should go.

Parts snap to the grid as you drag. The port nearest to where you grabbed a
part is the point that snaps, so grab a part by the end of a lead to put
that lead exactly on a grid line.

### Stretch the coax

Some parts stretch, coax among them. Click the coax to
select it, and an orange diamond appears at each end.

![The coax selected, with its stretch handles](figures/gs-stretch-handles.png)

Drag the diamond on the cut end to the left to make the line longer. The
connector end stays where it is, so anything wired to it stays wired. The
length snaps to the grid like everything else.

![The coax stretched](figures/gs-stretched.png)

### Getting around

| Do this | Key |
|---------|-----|
| Zoom at the pointer | scroll wheel, or pinch on a trackpad |
| Zoom in / out | <kbd data-key="view.zoom_in">Ctrl++</kbd> / <kbd data-key="view.zoom_out">Ctrl+-</kbd> |
| Fit the whole diagram | <kbd data-key="view.fit_all2">Ctrl+0</kbd> |
| Zoom to a rectangle you drag | <kbd data-key="view.zoom_window">Z</kbd> |
| Pan | middle-button drag, or two-finger scroll |
| Show / hide the grid | <kbd data-key="view.toggle_grid">G</kbd> |

## 3. Copy, rotate and flip

The coupling capacitor is a second `CAP1`. Hold **Alt** (**Option** on
macOS) and drag the capacitor you already placed: the drag takes a copy and
leaves the original where it was. Plain
<kbd data-key="edit.copy">Ctrl+C</kbd> and
<kbd data-key="edit.paste">Ctrl+V</kbd> work too.

The copy stands upright, and it needs to lie on its side. With it selected,
press <kbd data-key="edit.rotate_ccw">Space</kbd> to turn it 90°, then drag
it between the coax and the LCR.

![The coupling capacitor copied and turned](figures/gs-rotated.png)

| Do this | Key |
|---------|-----|
| Rotate 90° counter-clockwise / clockwise | <kbd data-key="edit.rotate_ccw">Space</kbd> / <kbd data-key="edit.rotate_cw">Shift+Space</kbd> |
| Rotate 15° at a time | <kbd data-key="edit.fine_ccw">R</kbd> / <kbd data-key="edit.fine_cw">Shift+R</kbd> |
| Flip horizontally / vertically | <kbd data-key="edit.flip_h">F</kbd> / <kbd data-key="edit.flip_v">Shift+F</kbd> |
| Undo / redo | <kbd data-key="edit.undo">Ctrl+Z</kbd> / <kbd data-key="edit.redo">Ctrl+Y</kbd> |
| Delete | <kbd data-key="edit.delete">Del</kbd> or Backspace |

A part turns about its centre. To turn it about one of its ports instead,
hover over that port until its dot turns orange and press the key: the port
stays put, and so does any wire attached to it.

To select several parts, Shift-click them or drag a box around them. They
then move, rotate and flip together.

## 4. Wire it up

Move the pointer over a part and its ports appear as small blue circles.
Press on one and drag to a port on another part: the target pulses when the
wire will snap to it, and letting go makes the wire. Wires route themselves
at right angles and round their corners.

For more control, press <kbd data-key="routing.trace">W</kbd> for the wire
tool. Click a port to start, click in empty space to put a corner where you
want it, and click a port to finish. Escape takes back the last corner; keep
pressing it to drop the wire and then leave the tool. <kbd data-key="canvas.select_mode">V</kbd>
also goes back to selecting.

To join a wire to the middle of another wire, end it on that wire. A dot
appears where three or more wires meet.

Wire the circuit: the top of each of L, C and R to a top rail, their bottoms
to a bottom rail, the bottom rail to the ground, and the coax through the
coupling capacitor to the top rail.

![The circuit wired](figures/lcr-coupled.png)

Each wire takes its width and colour from the lead it starts at. A Slides
part has 3 pt leads, so its wires are 3 pt too. If you mix a 2 pt Paper part
into a Slides diagram, a notice beside the wire offers to fix it. The
*Wiring* chapter of the help covers this in detail.

## 5. Label it

Many parts carry optional labels, such as a name and a value, that are
switched off until you want them. Right-click the inductor, choose
**Labels**, and tick **name (L)**. Do the same for C and R.

To change a label's text, select the part and edit it in the **Labels**
section at the bottom of the Properties panel, or double-click the label on
the canvas. Text between dollar signs is typeset as math, so `$C_c$` gives
the coupling capacitor a subscript. Drag a label to move it.

For a note that isn't attached to a part, press
<kbd data-key="draw.text">Ctrl+Shift+T</kbd> to add text in the middle of
the view, then drag it where you want it.

![The finished circuit](figures/gs-labeled.png)

## 6. Save and share

- <kbd data-key="file.save">Ctrl+S</kbd> saves the diagram as a `.dgm` file
  that you can open and edit later.
- <kbd data-key="edit.copy_as_image">Ctrl+Shift+C</kbd> copies the selection
  as an image. Paste it straight into PowerPoint, Keynote, Illustrator or
  Inkscape, and it arrives as a vector drawing.
- **File ▸ Export** writes SVG, PDF or PNG.

Exports come out at a third of their size on the canvas, because parts are
drawn large to make them easy to design. **Settings ▸ Export** changes the
scale.

---

## Keys from this walkthrough

| Key | Does |
|-----|------|
| <kbd data-key="overlay.toggle">?</kbd> | Cheat sheet for the current selection |
| <kbd data-key="help.help">F1</kbd> | Help |
| <kbd data-key="view.toggle_hover_names">T</kbd> | Part names on hover |
| <kbd data-key="view.fit_all2">Ctrl+0</kbd> | Fit the diagram in the view |
| <kbd data-key="view.zoom_window">Z</kbd> | Zoom to a rectangle |
| <kbd data-key="view.toggle_grid">G</kbd> | Grid on / off |
| Drag an orange diamond | Stretch a part |
| Alt-drag (Option-drag) | Copy what you drag |
| <kbd data-key="edit.rotate_ccw">Space</kbd> | Rotate 90° |
| <kbd data-key="edit.fine_ccw">R</kbd> | Rotate 15° |
| <kbd data-key="edit.flip_h">F</kbd> | Flip |
| <kbd data-key="routing.trace">W</kbd> | Wire tool |
| <kbd data-key="canvas.select_mode">V</kbd> | Select tool |
| <kbd data-key="draw.text">Ctrl+Shift+T</kbd> | Add text |
| <kbd data-key="edit.copy_as_image">Ctrl+Shift+C</kbd> | Copy as an image for other apps |
| <kbd data-key="file.save">Ctrl+S</kbd> | Save |

The complete list is the last chapter of the [help](help.md).

## Where to go next

Each of these is a short tutorial of its own, about five minutes, under
**Help ▸ Tutorials**:

- [Wiring in Depth](tutorials/10-wiring.md): corners, editing wires,
  junctions and crossings, arrows and end dots, matching wire weights.
- [Labels, Text and Math](tutorials/20-labels-and-text.md): label slots,
  LaTeX, free text and shapes.
- [Modes and Presentations](tutorials/30-modes-and-presentations.md):
  turning this slide into a paper figure in one step, and the other kinds
  of diagram.
- [Selecting and Arranging](tutorials/40-arranging.md): alignment, groups,
  stacking and layers.
- [Saving, Exporting and Sharing](tutorials/50-saving-and-sharing.md):
  files, pasting into slides, export scale, dark slides.
- [Your Own Parts](tutorials/60-your-own-parts.md): restyling a part,
  making parts, editing the library, adding folders of parts.

The [help](help.md) (<kbd data-key="help.help">F1</kbd>) is the full
reference.
