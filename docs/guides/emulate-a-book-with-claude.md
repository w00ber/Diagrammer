# Emulating a book's drawing style with Claude: a worked example

This guide is the real conversation in which Claude built a Diagrammer
library in the style of an old textbook. The reviewer's corrections are
quoted as they were written, mistakes included, because they are the useful
part. The finished library is in
[`docs/examples/textbook/`](../examples/textbook/), and its bad twin, broken
on purpose, is in [`docs/examples/textbook-deranged/`](../examples/textbook-deranged/).

What it shows:

- how to turn photographs of a book into a mode, a presentation and a
  library (`extends: circuits`, presentation **Textbook**, library
  `BUDAK_2pt`) with the [`diagrammer-mode` skill](../../.claude/skills/diagrammer-mode/SKILL.md);
- why "make it look like this picture" fails when judged by eye, and what
  works instead: measure the picture, then overlay your render on it at the
  same scale;
- what the app's checks catch by themselves, and what only a person
  catches.

You need no local install to do this. Claude Code in the cloud, pointed at
this repository, can generate, check and render everything headless. You
need the app only to use the result.

## The starting point

Joe photographed ten pages of A. Budak, *Circuit Theory Fundamentals and
Applications*. The photos are not in this repository (the book is under
copyright); the parts here are redrawn from measurements, not traced. His
request:

> I have some pictures that we can use for our MCP/skills demo. These are
> taken from Circuit theory fundamentals and applications by Aram Budak. It
> would be nice to reproduce these elements and their style, along with new
> elements (like the transistors that I mentioned earlier) in the same style
> as part of the example.

The book has resistors, inductors, capacitors, transformers, voltage and
current sources, meters, lamps, terminals, and mesh-current arrows. It has
no transistors, so NPN, PNP, N/P-JFET and N/P-MOS are new parts in the same
vocabulary.

Claude set up a user mode that extends the shipped Circuits mode with one
presentation, so the book's parts sit beside Paper, Slides and Lab rather
than replacing them ([`budak.yaml`](../examples/textbook/budak.yaml)):

```yaml
extends: circuits
presentations:
  textbook:
    name: Textbook
    twin: false          # not a rescale of Paper; parts of its own
    libraries:
      BUDAK_2pt: {grid: 20, lead_width: 2, linecap: butt, linejoin: round}
    labels: {size: 21, font: Times New Roman, math_font: cm}
    wire_styles:         # the book's wires turn square corners
      solid: {corner_radius: 0}
```

The parts come from a generator,
[`gen_budak.py`](../examples/textbook/gen_budak.py). Every size is a
named constant, so a correction means changing a number and running the
script again, never hand-editing an SVG.

## Round 1: drawn by eye

Claude looked at the photos and drew the parts.

![Round 1: the first attempt](../examples/textbook/figures/round1-parts.png)

Every part passed `svglint`. Joe's review:

> Maybe there's a deficiency in our skill but the type sizes are relatively
> small here. The capacitor is different (the original is closer to our
> CAP3), the filaments inside the original lamp objects are closer to
> inductors, whereas the derived reproduction looks kind of like a candle.
> The arrows in the original have slightly barbed heads. … The Budak
> inductors also don't have the extra little loop at the end that you've
> drawn.

And on the sheet itself:

> please watch these noncontinous joints

> although hard to see in the original, let's use rounded corners as part
> of the style

**Lesson.** The checks say a part *works*; they cannot say it *looks
right*. The misses were in exactly the details that are hard to see at a
glance: how big the lettering is next to the symbols, the shape of an
arrowhead's back, how a coil ends, and whether a lead meets its body
without a notch (you only see that zoomed in).

## Round 2: details fixed, still by eye

Claude made the capacitor one flat and one curved plate, barbed the arrowheads,
ended the coils on an arch, smoothed the joints with round joins, and made the
type bigger. Joe:

> The overall vibe should be a little more old-school. The graphic design
> language of this era is a little more refined with line weights, and not
> overly uniform.

> there's a white gap between the arrowhead and the shaft

> the arrowhead is close to the vertical bar and hard to see

> rounded endcaps on these bars

> for all the sources/meters the plus sign should be offset so that it
> doesn't touch their respective circles.

**Lesson.** A barbed arrowhead has a notch in its back. A shaft that stops
at the head's base leaves white in that notch, so the shaft must reach into
it.

## Round 3: three weight variants, still by eye

![Round 3](../examples/textbook/figures/round3-parts.png)

Claude offered three line-weight variants, A, B and C. Joe:

> pay attention to the appearance of the arrowheads. We can resolve the back
> points of the arrowheads in the original. Also, please pay attention to
> the relative size of the type in the original.

> none of those are great. your arrows are smaller and relatively shorter.
> … The relative scale of every element in your copies are off. Aspect
> ratios, linewidths, element widths, loop sizes, type sizes. It's a little
> difficult to list everything every time.

This was the turning point. Three rounds of "fix what the reviewer named"
had left everything the reviewer *didn't* name still wrong. The reviewer
should not have to list every dimension.

## Round 4: measured, then overlaid

Claude stopped judging by eye and measured:

1. **Set the scale from the wire.** The book's wire is the reference: call
   it 2 units, the library's wire weight. In the photo of Fig. 4-33 the wire
   is 1.37 px wide, measured by adding up darkness across the stroke (a
   blurred line is wider than it is dark), so 1 px = 1.46 units.
2. **Measure everything else as px × scale**, from zoomed crops with a
   pixel grid over them: the source circle's diameter, the inductor's length
   and pitch, how far its arches rise above the wire and how far its loops
   dip below it, the capacitor's plate width, gap and curve, the arrowheads'
   length, width and notch, the cap height of the lettering, and where the +
   sits relative to the lead.
3. **Measure line weights as ratios.** Circles and arcs come out at about
   0.87 of the wire, so 1.75, lighter than the wire. That ratio is the
   "refined, not overly uniform" quality Joe meant.
4. **Overlay to check.** Rebuild one of the book's figures at the book's own
   spacing with the headless API, render it, warp the photo onto the
   render at the same scale, and print ours in red over the book in blue.
   Where they agree the ink goes black. Anything left red or blue is an
   error you can see without being told.

The three small scripts used for this are in
[`docs/examples/textbook/tools/`](../examples/textbook/tools/).

What the measurements changed:

| | Round 3 (by eye) | Round 4 (measured) |
| --- | --- | --- |
| Arrowhead | 7 × 3.6, barb 0.35 | 13 × 8.5, barb 0.15 |
| Labels | 16 | 21 |
| Source radius | 16 | 18 |
| Inductor | 40 long, centred on the wire | 47 long, arches 6.5 above, loops 4 below |
| Capacitor plates | 14 wide, 6 apart | 18 wide, 4 apart |
| Mesh-arrow radius | 32 | 34, the head running straight down off the arc |
| Body line | 2.0 / 1.5 / 1.25 (variants) | 1.75 |
| Lamp | a coil between the legs | the legs run up through the bulb into a filament with one hanging loop; 6 rays with a gap at the top |

Two photos disagreed with each other by about 20 % once scaled to their own
wire. Real books are like that: figures are reduced by different amounts.
Claude matched the figure it overlaid and kept the lamp the same size as the
source, as the book does on that page.

Joe's verdict on the overlay:

> I think these are good enough except it looks like you're using \nu in
> stead "v" for the voltage labels

The label was a plain `$v$`. But the app pairs Times New Roman with the STIX
math font, and STIX's italic *v* has a pointed bottom that reads as ν. The
book's *v* is round, like Computer Modern's. So label slots gained an
optional `data-math-font` (and presentations a `labels.math_font`), and
Textbook uses `cm`. It wins over Settings ▸ Math font for that library only.

> ok- I think we're good

![The finished parts on the review sheet](../examples/textbook/figures/final-review-sheet-1.png)

![A two-mesh circuit after the book's Fig. 4-33a](../examples/textbook/figures/final-mesh.png)

![The book's Fig. 1-22 rebuilt with the lamps](../examples/textbook/figures/final-lamps.png)

![A common-emitter amplifier with the new NPN part](../examples/textbook/figures/final-amp.png)

The decisions are recorded in
[`STYLE.md`](../examples/textbook/STYLE.md), the brief the next session
reads before it adds a part.

## The deranged twin: what the checks catch, and what they don't

[`gen_deranged.py`](../examples/textbook-deranged/gen_deranged.py) copies
ten Textbook parts and breaks each one in a way people really do. Register
the folder (Library ▸ Use Library Folder…, or `custom_library_paths` in
settings) first, so the checks know this library's lead width. Then:

```text
$ python -m diagrammer.svglint --quiet docs/examples/textbook-deranged/DERANGED_2pt
FAIL …/loads/LAMP.svg      label:name: data-dir='sideways' is not one of up, down, left, right, center
warn …/meters/AMMETER.svg  7 paint(s) use near-black #111111 instead of #000
FAIL …/passive/CAP.svg     lead (20,76)-(20,42) has no endpoint on a port — nearest is 4 pt away
FAIL …/passive/IND.svg     lead width 3px but Deranged (do not use) draws leads at 2px
                           leads declare stroke-linecap: round
FAIL …/passive/RES.svg     port 'bottom' at (20,83) is not on a viewBox edge
warn …/sources/VSRC.svg    port:bottom sits on the top edge — port:top?
```

The other four pass every check:

- the current source's arrowhead is shrunk and pulled off its shaft;
- the voltmeter's + sits half inside the circle;
- the terminal's label is 40 pt Comic Sans on a part 20 wide;
- the NPN body is drawn at 4, twice the wire, so it shouts over the
  circuit.

![The deranged review sheet](../examples/textbook/figures/deranged-review-sheet.png)

The review sheet shows the first three of those to anyone who looks.
The label defect shows only when the part is used with its label switched
on, so the review should include a demo figure with labels on (the review
sheet marks slots, not their size). The split is the point: the checks
prove a part *works* on the canvas, and only a person can say whether it
*looks right*.

## What to take from it

- **Measure, don't eyeball.** Pick one reference in the picture (the wire),
  give it a number, and express every other size as a multiple of it.
- **Measure weights by darkness, not by edge**: a photographed line is
  blurred wider than its ink.
- **Check by overlay at the same scale.** One overlay sheet replaces a list
  of corrections that the reviewer would otherwise have to write out.
- **Look for the details that eyes skip:** lettering size relative to the
  symbols, the shape of an arrowhead's back and its notch, coil end
  conditions, joints at high zoom, which math font a letter comes out in.
- **A picture is a source of decisions, not a law.** Joe kept the book's
  square wire corners, but asked for round joins on bodies, even though the
  book's are hard to see.

The [style brief](../../src/diagrammer/docs/style-brief.md) and the
`diagrammer-mode` skill now follow this method.
