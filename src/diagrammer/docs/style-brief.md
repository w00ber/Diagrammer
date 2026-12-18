# Style brief: settling how a library looks before drawing it

The shipped libraries look the way they do because their author chose it:
butt line ends, black strokes with no fill, a pipe heavier than the body
outline, a 20 pt port pitch, outlined lettering that stays upright. Those
choices are a **house style**. They are good defaults, but they are not
rules, and someone making their own library may want different ones, or may
not yet know that they have preferences at all.

This page is for Claude (the `diagrammer-mode` and `svg-component` skills,
and the MCP server's `authoring_guide`) and for the person it is working
with. It separates what the app **requires** from what is **taste**, and
gives a short interview that turns unspoken taste into written decisions
before a single part is drawn.

## What the app requires (not up for choice)

Break any of these and a part misbehaves on the canvas, however it looks:

- The named layers: `artwork`, `leads`, `ports`, optional `labels`,
  `stretch`, `upright` (see the component spec).
- Ports on the viewBox edge (or with `data-approach`), and every lead ending
  exactly on its port.
- A lead's stroke width is the width of the wire attached to it. One lead
  weight per library, unless the mode gives port kinds their own widths.
- Twins share file name, relative path, port names, port positions and
  label slots; only the drawing differs.
- Twins are drawn, never scaled: each presentation's file is its own design.
- Ports on the 5 pt grid (the canvas snaps at 20 pt; a port 0.3 pt off a
  line is a slip, not a design).

## What is taste (ask)

Ask these in order, **one at a time**, and assume the person has never
thought about any of them. For each: say in one sentence what the choice
does to a finished figure, show a **ladder** (one axis, four or five rungs,
rendered beside a part they know, using the svg-component skill's contact
sheet), say what the shipped libraries do, and let them point. "Whatever you
think" is an answer: take the house default and say so.

1. **Where the figures go.** Papers, slides, posters, a wall chart, a
   notebook? Each venue is a *presentation*, drawn at its own weight. Most
   people want two (paper and slides); one is fine. *House: Paper 2 pt,
   Slides 3 pt, Lab 6 pt.*
2. **Wire weight per presentation.** The lead weight, which is every wire's
   weight. Too light vanishes when a figure is shrunk to a column; too heavy
   looks like a cartoon. Ladder: 1.5 / 2 / 2.5 / 3 / 4 pt at final size.
3. **Body versus wire.** Is the symbol's outline lighter than the wire (the
   wire reads as the system, parts sit on it), the same, or heavier (parts
   stand out)? *House: Circuits matches the neighbour family; Vacuum,
   Plumbing, Electrical, HVAC draw outlines at three quarters of the pipe.*
   Then fine detail (glyphs, hatching): *house 0.6 of the outline.*
4. **Line ends and corners.** Butt ends (flush, crisp joins at tees), round
   ends (softer, hand-drawn feel, but they overhang a tee), square. Corners
   of bodies: sharp, slightly rounded, very round. *House: butt ends, round
   joins, `rx` 4.*
5. **Fill and colour.** Outline only, white-filled (covers a wire behind
   it), tinted by role (as flowcharts are), full colour. Colour that carries
   meaning (hot / cold) belongs to *wire styles*, not to parts. *House:
   black, no fill; flowchart fills by role.*
6. **Symbol vocabulary.** Follow a standard (IEEE 315 / IEC 60617 for
   circuits, ASME for valves, NECA for house wiring), a textbook or company
   look, a picture they bring, or their own. A picture is the fastest way
   to say this: ask for one. *House: per library; JOETEK is Joe's own.*
7. **Size and spacing.** How big a part is relative to the 20 pt grid, and
   the port pitch (20 pt is dense, 40 pt airy). *House: 20 pt pitch,
   circuit parts 80 pt wide with a 10 pt body inset.*
8. **Lettering.** Letters inside symbols (GFCI, kWh, M for a motor): which
   font, upright or turning with the part, and outlined text or live text.
   And the default label size per presentation. *House: outlined, upright,
   knocked out in white; labels 10 pt Paper, 14 pt Slides.*
9. **Orientation.** Which way things face when placed: flow left to right,
   inlets at the top, supply before return. A consistent rule makes
   diagrams quick to build. *House: per mode, in the spec.*

Questions 1, 2 and 6 matter most. If the person is impatient, ask those and
take the house default for the rest, saying which defaults you took.

## Emulating a picture

When the person brings a picture (an old book, a vendor's datasheet, a
colleague's figure), measure rather than guess: the ratio of body line to
wire line, corner radii relative to the body, how big a symbol is relative
to its port spacing, the lettering. Draw one part both ways (theirs and the
house style) on one sheet, and ask which features of theirs they actually
want: people often like a picture for one or two traits, not all of them.
Never trace or copy artwork you do not have the right to; re-draw the
style.

## Recording it

Write the decisions as `STYLE.md` beside the library folders (for example
`~/DiagrammerParts/STYLE.md`), in this shape, and make the generator's
named constants come from it:

```markdown
# Style: Home brewing

Presentations: paper (BREW_2pt), slides (BREW_3pt)
Wire weight: 2 / 3 pt
Body outline: 0.75 of the wire (1.5 / 2.25 pt); fine detail 0.6 of the body
Ends and joins: butt, round; body corners rx 3
Fill: white fill on vessels, otherwise none; black strokes
Vocabulary: after the 1970s homebrew book Sam brought (rounded kettles,
  hatched false bottom); valves after ASME
Size: 20 pt port pitch; vessels 80 x 120
Lettering: outlined, upright, Inter; labels 10 / 14 pt
Orientation: flow left to right, inlets at the top
Decided: 2026-12-17, by Sam, from ladders 1-4 in review/brief.png
```

The brief is what the next session (or the next person) reads before adding
a part, so a later part matches without asking again. A change to a decision
is a change to `STYLE.md` and a re-run of the generator, never a hand edit
of one file.
