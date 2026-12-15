# Modes and Presentations

Every diagram has a **mode**, which is what you are drawing, and a
**presentation**, which is where it will be shown. The mode decides which
libraries the panel offers; the presentation decides the line weight. This
tutorial turns the Getting Started slide into a figure for a paper, then
looks at the other modes. It takes about five minutes.

---

## 1. Paper and Slides

The circuit parts come in two libraries that are the same drawings at two
line weights: `SLIDES_3pt`, with 3 pt lines that read well projected, and
`PAPER_2pt`, with 2 pt lines for a printed figure. A part that exists in
both, with the same ports in the same places, is a **twin**.

These are separate drawings, each tuned for its size, not one drawing
scaled.

## 2. Turn a slide into a paper figure

Open **File ▸ Examples… ▸ Getting Started**. The **Mode** button at the top
of the library panel says *Circuits · Slides*.

Click it and choose **Paper (2 pt)**. In one undo step every part is swapped
for its Paper twin, and every wire that followed a lead follows the new,
thinner lead. The library panel now offers `PAPER_2pt`.

![The same circuit in Circuits · Paper](../figures/modes-paper.png)

Labels change too: Paper's default label size is 10 pt, Slides' 14 pt. Text
annotations keep the size you gave them, so you may want to resize those.

If a part has no twin, the status bar names it and the Check Wiring panel
opens with anything left to fix. **Routing ▸ Convert Diagram to Library**
does the same conversion from the menu, and right-clicking a single part
offers **Swap to … Twin** for that part alone.

## 3. The other modes

The Mode button lists every mode. Each has its own libraries, and the panel
hides the libraries of other modes so parts come in at the right weight:

| Mode | Draws |
|------|-------|
| **Circuits** | Schematics, from lumped elements to microwave and quantum parts |
| **Cryo wiring** | Cryostat wiring at 6 pt |
| **Vacuum** | Pumping systems and gas manifolds: pumps, valves, chambers, gauges |
| **Plumbing** | Household piping, fixtures, gas and heating |
| **HVAC** | Ducts, air handlers and the refrigerant line set |
| **House electrical** | A map of which breaker feeds which outlets, switches and lights |
| **Open** | Every library at once, as before modes existed |

The shared *flair* and *flowchart* libraries are offered in every mode.

In modes with piping, a wire starts in a style that matches its port: in
Plumbing a pipe drawn from a hot port is red *Hot water* and from a cold
port blue *Cold water*; in Vacuum a line from a pump is a *Pumping line*.
Right-click a wire and pick another from its **Wire Style** menu.

**File ▸ New in Mode** starts a diagram in a chosen mode, and new diagrams
start in whichever mode you used last.

## 4. Borrow from another mode

A diagram can mix modes. Under **Other libraries** in the Mode menu, tick a
library to show it below the diagram's own, or choose **Show All Other
Libraries**. Only the matching presentation is offered, so a Paper diagram
sees Paper libraries. The choice is saved with the diagram.

Folders you never use can be hidden for good in **Settings ▸ Libraries**
(<kbd data-key="edit.settings">Ctrl+,</kbd>), whatever the mode.

---

The *Modes and presentations* section of the [help](../help.md) describes
each mode's parts and wire styles in detail.
