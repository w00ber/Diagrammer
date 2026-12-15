# Saving, Exporting and Sharing

Getting a diagram out of Diagrammer and into a slide, a paper or another
program. About five minutes.

---

## 1. Save

<kbd data-key="file.save">Ctrl+S</kbd> saves a `.dgm` file, which keeps
everything: parts, wires, labels, layers, the mode and presentation.
<kbd data-key="file.save_as">Ctrl+Shift+S</kbd> saves a copy under a new
name, and <kbd data-key="file.open">Ctrl+O</kbd> opens one.

Each diagram has its own tab. <kbd data-key="file.new">Ctrl+N</kbd> opens a
new one, and <kbd data-key="view.next_tab">Ctrl+Shift+]</kbd> and
<kbd data-key="view.prev_tab">Ctrl+Shift+[</kbd> step between tabs. Copy in
one tab and paste in another to move parts between diagrams.

When you quit, the diagram in front is saved for you, and **File ▸ Restore
Previous Session** brings it back.

## 2. Paste into another program

Select what you want and press
<kbd data-key="edit.copy_as_image">Ctrl+Shift+C</kbd>. The clipboard now
holds the selection as PDF, SVG and PNG at once, so PowerPoint, Keynote,
Illustrator and Inkscape each take the best format they understand, usually
a vector drawing you can still scale and recolour.

Plain <kbd data-key="edit.copy">Ctrl+C</kbd> copies within Diagrammer only.

## 3. Export a file

**File ▸ Export as SVG**, **as PDF** or **as PNG** writes the whole
diagram. SVG and PDF stay vector drawings; PNG is a picture.

Exports come out at **33 %** of their size on the canvas. Parts are drawn
large (a resistor is 100 pt tall, on a 20 pt grid), because that makes them
easy to design, and the export scale brings them back to a sensible size: a
100 pt part comes out about 33 pt across. Change it in **Settings ▸
Export**. It applies to every export and to Ctrl+Shift+C.

## 4. Dark slides

**View ▸ Invert Polarity** (<kbd data-key="view.invert_polarity">Ctrl+Alt+I</kbd>)
draws the diagram white on black. Black and white swap and colours keep
their hue, so a red stays red. Exports and copies come out the way the
canvas shows them: SVG, PDF and the clipboard keep a transparent page with
white lines, ready for a dark slide. Nothing in the diagram itself changes,
so turning it off brings everything back.

---

## Keys from this tutorial

| Key | Does |
|-----|------|
| <kbd data-key="file.save">Ctrl+S</kbd> | Save |
| <kbd data-key="file.save_as">Ctrl+Shift+S</kbd> | Save As |
| <kbd data-key="file.open">Ctrl+O</kbd> | Open |
| <kbd data-key="file.new">Ctrl+N</kbd> | New diagram in a new tab |
| <kbd data-key="view.next_tab">Ctrl+Shift+]</kbd> / <kbd data-key="view.prev_tab">Ctrl+Shift+[</kbd> | Next / previous tab |
| <kbd data-key="edit.copy_as_image">Ctrl+Shift+C</kbd> | Copy as an image for other programs |
| <kbd data-key="view.invert_polarity">Ctrl+Alt+I</kbd> | Light on dark |

The *Saving and Exporting* chapter of the [help](../help.md) has the rest.
