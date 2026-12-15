# Labels, Text and Math

Parts carry their own labels, such as a name and a value, and anything else
goes in a text annotation. Both take LaTeX math. This tutorial takes about
five minutes.

Open **File ▸ Examples… ▸ Getting Started**. By the end it will look like
this:

![Names and values on every part](../figures/labels-values.png)

---

## 1. Show a part's labels

Right-click the inductor and open **Labels**. Each slot is listed with its
default text, such as **name (L)** and **value (1 nH)**. Tick **value**.
Do the same for C and R.

The **Labels** section at the bottom of the Properties panel has the same
switches for the selected part, with a text field for each.

**View ▸ Hide Component Labels** hides every label at once without
forgetting which ones were on, which is handy while you arrange things.

## 2. Edit, move and style a label

- **Change the text** in the Properties panel, or double-click the label on
  the canvas. Return finishes and Escape cancels. Type `10 nH` for the
  inductor.
- **Drag** a label to move it. It keeps its place relative to the part when
  you rotate or flip the part. **Labels ▸ Reset Label Positions** puts it
  back.
- **Size**: each library sets a default (14 pt in Slides, 10 pt in Paper).
  The *pt* field in Properties overrides it for one label.
- **Several lines**: Shift+Return starts a new line.
- **Knockout** (the *KO* box) paints the background behind the text, so a
  wire passing under the label stops short of it instead of striking
  through it.

## 3. Math

Text between dollar signs is typeset as math, in labels and annotations
alike:

| Type | Get |
|------|-----|
| `$C_c$` | C with a subscript c |
| `$\omega_0 = 1/\sqrt{LC}$` | the resonance frequency |
| `$Z_0 = 50\Omega$` | an impedance |
| `$$\begin{pmatrix} a & b \\ c & d \end{pmatrix}$$` | a matrix, centred |

Single dollars give inline math, double dollars display math. The
coupling capacitor in the example already uses `$C_c$`; double-click it to
see the source.

## 4. Free text

<kbd data-key="draw.text">Ctrl+Shift+T</kbd> adds a text annotation in
the middle of the view. Double-click it to edit: Return starts a new line,
and Shift+Return, Escape or a click elsewhere finishes. Font, size, bold,
italic and colour are in the Properties panel, and **Settings ▸
Annotations** sets the defaults for new text.

Try it: add the resonance frequency, `$\omega_0 = 1/\sqrt{LC}$`, under the
circuit.

The **Annotations** panel at the bottom left also draws rectangles,
ellipses, lines and arrows; double-click a shape to change its stroke,
fill, dashes and arrowheads.

---

## Keys from this tutorial

| Key | Does |
|-----|------|
| <kbd data-key="draw.text">Ctrl+Shift+T</kbd> | Add text |
| Double-click a label or text | Edit it |
| Shift+Return | New line in a label |
| <kbd data-key="view.toggle_hover_names">T</kbd> | Part names on hover |

The *Component Labels* and *Text, Shapes and Images* chapters of the
[help](../help.md) cover label rotation, justification and fonts, and the
math reference is in the source repository's `docs/math-annotations.md`.
