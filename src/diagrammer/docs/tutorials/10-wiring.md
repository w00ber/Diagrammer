# Wiring in Depth

Getting Started drew wires port to port. This tutorial covers the rest:
placing corners yourself, editing a wire afterwards, junctions and
crossings, signal-flow arrows and end dots, and keeping wire weights
consistent. It takes about five minutes.

Open **File ▸ Examples… ▸ Getting Started** to have a circuit to work on.

![The Getting Started circuit](../figures/gs-labeled.png)

---

## 1. Draw with the wire tool

Press <kbd data-key="routing.trace">W</kbd>. The pointer becomes a
crosshair, and the free end of the wire shows exactly where the next corner
will land.

- **Click a port** (or the end of a wire, or empty space) to start.
- **Click in empty space** to put a corner there.
- **Click a port** to finish, or **double-click** in empty space to leave
  the wire with a free end.
- **Escape** or **Backspace** takes back the last corner. With none left it
  drops the wire, and one more Escape leaves the tool. A right-click drops
  the wire at once.

While drawing, hold **Shift** to snap to a finer grid (5 pt on the usual
20 pt grid, which is the port spacing of the shipped parts), and hold
**Ctrl** (**Cmd** on macOS) to keep a segment horizontal or vertical.

Try it: draw a wire from the right end of the top rail out to the right and
down, with two corners, and finish it with a double-click.

## 2. Edit a wire

Press <kbd data-key="canvas.select_mode">V</kbd> (or Escape) to go back to
selecting, and click the wire you just drew. Its corners show as small blue
squares.

| Do this | How |
|---------|-----|
| Move a corner | Drag its square |
| Move several corners | Shift-click them, then drag one |
| Move the whole wire | Double-click a segment, then drag |
| Add a corner | Ctrl-click a segment |
| Delete a corner | Ctrl+Shift-click it, or right-click it |
| Extend a wire | With <kbd data-key="routing.trace">W</kbd>, click its free end and carry on |
| Join two wires end to end | Select both, <kbd data-key="edit.join_wires">Ctrl+J</kbd> |

Moving a part drags its wires along with it.

## 3. Junctions and crossings

End a wire on the middle of another wire and they join at a junction. A dot
is drawn where three or more wires meet, and not where only two do, so
deleting the branch of a T leaves a plain bend.

Where two wires cross without joining, the crossing is drawn plain or with a
small hop. **Settings ▸ Line Styles ▸ Wire crossings** sets the default, and
right-clicking a crossing changes that one.

Wires that only look connected can be joined afterwards: right-click where
they cross and choose **Wire Crossing ▸ Convert Crossing to Junction**, or
right-click where an end touches a wire and choose **Convert Tee to
Junction**.

## 4. Arrows and end dots

- **Ctrl+Alt+click** (**Cmd+Option+click** on macOS) on a wire puts a
  signal-flow arrow there. Drag the arrow to slide it along the wire,
  double-click it to reverse it, and Ctrl+Shift-click it to delete it.
- A free wire end can end in a dot. Point at the end and press
  <kbd data-key="edit.cycle_end_dot">D</kbd> to step through no dot,
  filled and open; <kbd data-key="edit.cycle_end_dot_back">Shift+D</kbd>
  steps backwards. A part's lead end takes the same dots.

Try it: put an arrow on the wire from the coax pointing into the circuit,
and an open dot on the free end of the wire you drew in step 1.

## 5. Keep wire weights consistent

A wire takes its width and colour from the lead it starts at, so a Slides
diagram gets 3 pt wires and a Paper one 2 pt. This is **Regularize
Wiring**, on by default; <kbd data-key="routing.regularize">Shift+W</kbd>
or the toolbar checkbox turns it off.

If you wire a 2 pt part to a 3 pt one, the wire is still made and a notice
appears beside it, offering to swap the odd part for its twin in the other
library, to change that one lead, or to set the wire's width by hand.

To tidy a whole diagram:

- **Routing ▸ Check Wiring…** lists every wire that doesn't match its
  leads. Click a finding to zoom to it, then accept or reject the suggested
  fix.
- **Routing ▸ Regularize Now…** shows everything that would change and fixes
  it all in one undo step.

---

## Keys from this tutorial

| Key | Does |
|-----|------|
| <kbd data-key="routing.trace">W</kbd> | Wire tool |
| <kbd data-key="canvas.select_mode">V</kbd> | Select tool |
| Shift while drawing | Finer grid |
| Ctrl (Cmd) while drawing | Horizontal or vertical only |
| <kbd data-key="edit.join_wires">Ctrl+J</kbd> | Join two wires |
| Ctrl+Alt+click (Cmd+Option+click) | Add a direction arrow |
| <kbd data-key="edit.cycle_end_dot">D</kbd> / <kbd data-key="edit.cycle_end_dot_back">Shift+D</kbd> | Cycle an end dot |
| <kbd data-key="routing.regularize">Shift+W</kbd> | Regularize Wiring on / off |

The *Wiring* chapter of the [help](../help.md) has every option, including
45° routing, arrow styles and lead overrides.
