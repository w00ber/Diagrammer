# Selecting and Arranging

Lining things up, grouping them, and putting them on layers. About five
minutes. Open **File ▸ Examples… ▸ Getting Started** to follow along.

---

## 1. Selecting

| Do this | How |
|---------|-----|
| Select one item | Click it |
| Add to the selection | Shift-click |
| Select everything in an area | Drag a box from empty canvas |
| Select all | <kbd data-key="edit.select_all">Ctrl+A</kbd> |
| Copy what you drag | Alt-drag (Option-drag on macOS) |
| Delete | <kbd data-key="edit.delete">Del</kbd> or Backspace |

A part is picked by its drawing, not by its bounding box, and the part under
the pointer shows a faint blue halo before you click. When two parts crowd
each other, the one whose lines are nearest the pointer wins.

## 2. Line things up

Drag the resistor a little out of line, then select the inductor, the
capacitor and the resistor.

- <kbd data-key="edit.align_h">Ctrl+Shift+H</kbd> lines up their centres
  horizontally (same height).
- <kbd data-key="edit.align_v">Ctrl+Shift+V</kbd> lines them up vertically.

To line up particular ports rather than centres, Ctrl-click the ports (they
turn red) and then press the same keys.

## 3. Rotate about a port

<kbd data-key="edit.fine_ccw">R</kbd> turns a part 15° about its first
port. To turn it about another port, Shift-click that port (it turns
green), then press <kbd data-key="edit.fine_ccw">R</kbd> or
<kbd data-key="edit.fine_cw">Shift+R</kbd>. Escape clears the pivot.

90° turns and flips (<kbd data-key="edit.rotate_ccw">Space</kbd>,
<kbd data-key="edit.flip_h">F</kbd>) keep parts on the grid.

## 4. Groups

Select the L, C and R with their rails and press
<kbd data-key="edit.group">Ctrl+G</kbd>. The group now selects, moves and
copies as one item. Groups nest; <kbd data-key="edit.ungroup">Ctrl+Shift+G</kbd>
removes one level.

## 5. Stacking order

When items overlap, <kbd data-key="edit.bring_fwd">Ctrl+]</kbd> and
<kbd data-key="edit.send_bwd">Ctrl+[</kbd> move the selection one step up
or down, and <kbd data-key="edit.bring_front">Ctrl+Alt+]</kbd> and
<kbd data-key="edit.send_back">Ctrl+Alt+[</kbd> move it to the top or the
bottom.

## 6. Layers

The **Layers** panel on the right starts with one layer, *Default*. Add a
layer with **+**, and new items go to the layer you click on (its items
flash briefly so you can see which they are). To move items you already
have, select them, right-click, and choose **Move to Layer**.

- <kbd data-key="edit.toggle_layer_visible">Shift+H</kbd> shows or hides
  the active layer.
- <kbd data-key="edit.toggle_layer_lock">Shift+L</kbd> locks or unlocks it.
  Locked items cannot be selected or moved, which protects a finished part
  of a figure while you work on the rest.

While any layer is hidden or locked, the status bar says so, because a
hidden layer otherwise looks like an empty canvas.

Try it: put the coax and the coupling capacitor on a new layer, hide it,
and show it again.

---

## Keys from this tutorial

| Key | Does |
|-----|------|
| <kbd data-key="edit.select_all">Ctrl+A</kbd> | Select all |
| <kbd data-key="edit.align_h">Ctrl+Shift+H</kbd> / <kbd data-key="edit.align_v">Ctrl+Shift+V</kbd> | Align horizontally / vertically |
| Shift-click a port, then <kbd data-key="edit.fine_ccw">R</kbd> | Rotate about that port |
| <kbd data-key="edit.group">Ctrl+G</kbd> / <kbd data-key="edit.ungroup">Ctrl+Shift+G</kbd> | Group / ungroup |
| <kbd data-key="edit.bring_fwd">Ctrl+]</kbd> / <kbd data-key="edit.send_bwd">Ctrl+[</kbd> | Forward / backward |
| <kbd data-key="edit.toggle_layer_visible">Shift+H</kbd> / <kbd data-key="edit.toggle_layer_lock">Shift+L</kbd> | Hide / lock the active layer |

The *Selecting and Arranging* chapter of the [help](../help.md) has the
details.
