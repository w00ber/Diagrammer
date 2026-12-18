---
name: svg-component
description: Author, modify, or review SVG component symbols for the Diagrammer library — the parts that appear in the library panel and get dropped onto the canvas. Use this whenever the request involves adding a new component or family of components (splitters, switches, couplers, filters, amplifiers, connectors, flowchart shapes), changing an existing symbol's geometry or line weights, fixing ports/leads that misbehave on the canvas, or picking between candidate symbol styles. Trigger it even when the user only says "add a part", "draw me a <device>", "make an N-way <thing>", "the wires attach from the wrong side", or names a specific file under src/diagrammer/components/ — and before hand-writing any SVG, since the conventions here are not guessable from reading existing component files.
---

# Diagrammer SVG components

Components are plain SVG files under `src/diagrammer/components/`. There is no
registration step — `ComponentLibrary.scan` walks the tree and every
subdirectory becomes a category in the library panel. Packaging already globs
`components/**/*.svg`.

That ease is a trap: a component can look perfect as a picture and still be
broken as a part, because the things that make it work are invisible. A port
two points off the viewBox edge makes wires attach from the wrong side. A lead
whose endpoint misses its port never shortens, so corners stop meeting cleanly.
A lead drawn at the wrong weight makes every wire step in thickness at the join.
None of this shows up until someone wires the part on the canvas.

## Read the spec first

**`src/diagrammer/docs/svg-component-spec.md`** is the source of truth: the
layer contract (`artwork` / `leads` / `ports` / `labels` / `stretch`), how ports
and approach directions are parsed, how lead shortening works, stretch axes,
and the Illustrator export traps. Its *House Conventions* section covers the
per-library line weights and the port grids the shipped families share.

Read it before writing SVG. Do not infer conventions by reading existing
component files — the libraries are not self-consistent, and you will copy
whichever accident you happened to open.

## Contract versus house style

Two kinds of rule live in the spec and in this skill, and it matters which is
which:

- **The contract** is what the app needs, and breaking it makes a part
  misbehave however it looks: the named layers, ports on the viewBox edge,
  leads ending on their port, lead width equal to the wire width, twins
  sharing ports. Never negotiable.
- **The house style** is taste: butt ends, black outlines with no fill,
  outlines lighter than pipes in the plan-style libraries, a 20 pt port
  pitch, `rx="4"` corners, outlined upright lettering, 10 / 14 pt labels, the
  Paper/Slides 2:3 weight ratio, each library's symbol vocabulary. It is the
  repository owner's, and right for the **shipped** libraries, where a new
  part must match its neighbours.

For a part going into a shipped library, follow the house style. For a
user's **own** library, the house style is only a default: run the style
brief in `src/diagrammer/docs/style-brief.md` first (one question at a time,
each explained, each with a rendered ladder), record the answers in their
`STYLE.md`, and draw to that. Assume they have preferences they have not
put into words; do not decide for them silently. Making a whole new mode or
presentation is the `diagrammer-mode` skill.

## The one rule the spec cannot enforce

Line weight is a property of the **library**, not the part. The same component
ships once per library so a figure reads correctly at its final size:

| Library | Leads |
| ------- | ----- |
| `PAPER_2pt` | 2 px |
| `SLIDES_3pt` | 3 px |
| `CRYO_WIRING_6pt` | 6 px (Circuits · Lab) |
| `JOETEK_2pt` | 2 px (body outline 1.5) |
| `JOETEK_3pt` | 3 px (body outline 2) |
| `PLUMBING_2pt` | 2 px (body outline 1.5) |
| `PLUMBING_3pt` | 3 px (body outline 2) |
| `HVAC_2pt` | 2 px pipe, 4 px duct, 3 px vapor (body outline 1.5) |
| `HVAC_3pt` | 3 px pipe, 6 px duct, 4.5 px vapor (body outline 2) |
| `ELECTRICAL_2pt` | 2 px (body outline 1.5) |
| `ELECTRICAL_3pt` | 3 px (body outline 2) |

The table mirrors the **mode manifests**, `src/diagrammer/modes/*.yaml`, which
are the source of truth: each mode (Circuits, Vacuum, Flair, Flowchart, ...)
lists its presentations and their libraries with `lead_width`, `grid`,
`corner_radius` and label defaults, and svglint validates against them. Read
the manifest for the library you are drawing into rather than trusting this
table; a new library folder must be declared in a manifest, or it validates
against the generic profile with no lead-weight check. See `docs/modes.md`.

Each port's lead width and colour are read from the component's CSS when it
loads (`lead_style_at` in `commands/connect_command.py`), and the attached wire
takes them, which is why a mismatch is visible.
**A new part belongs in every library it is relevant to**, drawn at that
library's weight — not in one library only.

**`PAPER_2pt` and `SLIDES_3pt` parts come in twins** (a mode with two or more
presentations is a twin set: Circuits, Vacuum's JOETEK pair, Plumbing's
PLUMBING pair, HVAC's HVAC pair and House electrical's ELECTRICAL pair. Parts
pair only inside their own set, never across modes). Convert to Library swaps
a placed part for its twin and re-attaches wires *by port name*, so the two
files must have the same file name and relative path, the same port names, and
the same port positions; only the weights differ. Author both in the same
change (a generator makes this automatic), and when renaming or adding a port in
one, do it in the other. The per-file checks cannot see a pair drift apart: the
bias tees did (`top`/`bottom`/`dc` vs `RF`/`COM`/`DC`). Renaming a port on a
shipped part also needs a `RENAMED_PORTS` entry in `io/serializer.py`. See "Twins across
PAPER_2pt and SLIDES_3pt" in the spec.

**Vacuum (JOETEK) is generated**: add or change a part in
`tools/gen_joetek.py`, never in the SVGs, and re-run it and
`tools/gen_labels.py`. Its house rules (pipe heavier than outline, lead-less
vessels with ports on the wall, `vac` / `gas` port kinds, Joe's pump and
valve shapes) are in the spec's "The vacuum library (JOETEK)" section;
follow them for a new vacuum part, and show a preview first: they are
Joe's own symbols (the repository owner's), so a change to them is his call.

**Plumbing (PLUMBING) is generated** the same way, by
`tools/gen_plumbing.py`. Its house rules (plan-view fixtures, supplies at the
top with hot left of cold, drain at the bottom, inline parts left to right,
`cold` / `hot` / `drain` / `vent` / `gas` port kinds) are in the spec's "The
plumbing library (PLUMBING)" section. Show the user a preview of a new
symbol before committing it.

**House electrical (ELECTRICAL) is generated** by `tools/gen_electrical.py`.
Its house rules (a circuit map, not a floor plan; `line` port left and
`load` right on every two-terminal device; 10 pt device circles, lettered
switches and appliance boxes; `line` / `line240` / `switched` /
`low_voltage` / `data` / `coax` / `ground` port kinds) are in the spec's
"The house electrical library (ELECTRICAL)" section. Its label defaults
live in `LIBRARY_TABLE` in `tools/gen_labels.py`. Show the user a preview of
a new symbol before committing it.

**HVAC (HVAC) is generated** by `tools/gen_hvac.py`. It is the one library
whose parts carry more than one lead weight: duct leads (`.duct`) at the
duct style's width, vapor leads (`.vapor`) 1.5× the pipe, everything else
(`.pipe`) at the library's lead width; svglint checks each lead against its
port's kind, so give every duct port a duct kind or keep a kindless inline
part's leads at one of those weights. House rules (single-line schematic,
equipment upflow with supply at the top, plan-view terminals fed from the
top, supply = square with X, return = square with one diagonal, duct size
in a label) are in the spec's "The HVAC library (HVAC)" section; label
defaults in `LIBRARY_TABLE` in `tools/gen_labels.py`. Show the user a
preview of a new symbol before committing it.

Body weight is *not* standardised (bodies range 1.6–3.2 px, and `SP6T` uses
2.7 px while `SPDT` uses 2 px). Open the specific neighbour the new part will
sit beside, read its body weight, and match that.

## Workflow

### 0. Settle the mode and presentations

Every library belongs to one **presentation** of one **mode** (Circuits ·
Paper is `PAPER_2pt`, Circuits · Slides is `SLIDES_3pt`, Circuits · Lab is
`CRYO_WIRING_6pt`, Flowchart · Paper is `FLOWCHART_2pt`), or is **shared**
(flair, offered in every mode).
A document records its mode and presentation, and the app's library panel
offers only that presentation's library plus the shared ones; other modes'
libraries are hidden unless the user borrows them. So a part filed in the
wrong library is not just drawn at the wrong weight, it is missing from the
panel of the diagrams that need it.

Before drawing, ask (or state, when it is obvious) which mode the part belongs
to and which of that mode's presentations it should exist in. A mode with two
or more presentations is a twin set, so the answer is usually "all of them":
a new Circuits part ships in both `PAPER_2pt` and `SLIDES_3pt`. Circuits'
third presentation, **Lab (6 pt)** (`CRYO_WIRING_6pt`), is marked `twin:
false`: its parts are drawn for dilution-fridge and lab wiring diagrams, not
as twins of Paper and Slides, so a part goes there when it is useful on a
fridge diagram (a coax line, an attenuator, a circulator), redrawn at 6 px,
with no obligation to match Paper's ports. Any new fridge or lab-wiring
library is designed at 6 px and declared under Circuits' `lab`
presentation, not as a mode of its own. A part useful in several modes
goes in each, at each library's weight. A new library needs a manifest entry in
`src/diagrammer/modes/` (see `docs/modes.md`), or it shows up in every mode as
one of the user's own folders and validates with no lead-weight check.

Wire styles (dashed, dotted, a heavier or coloured run) belong to the mode
manifest's `wire_styles`, not to the parts: never draw a dashed lead to make
an attached wire look dashed, since the wire is restyled independently and
the lead would not follow. Leads stay solid at the library weight.

Ports may carry an optional `data-kind` attribute (`<circle id="port:a"
data-kind="kf25" .../>`) naming what attaches there: a flange, a fitting, a
connector. The part's mode declares each kind under `port_kinds` in its
manifest (name, the wire style a wire from it starts with, the kinds it
mates with); see the spec's "Port kinds" section and `docs/modes.md`.

- Add kinds where they are real information a wire must respect (flange
  type and size in vacuum, fittings in plumbing), never to circuit parts,
  whose leads already decide the wire.
- Use only kinds the mode declares; a new kind goes into the manifest in
  the same change. svglint warns `port-kind-unknown` otherwise.
- Twins carry the same kind on each port (`twin-port-kinds` is an error).
- A mismatch on the canvas is a warning only: never design a part around
  refusing a connection.

A port off the viewBox edge (a slanted side, a diagonal round a node) states
its direction with `data-approach="n|ne|e|se|s|sw|w|nw"`. Curved wires leave
a port along that direction, so a port with none makes a curve start
straight. svglint rejects an unknown value (`port-bad-approach`).

Flowchart shapes (`FLOWCHART_2pt` / `FLOWCHART_3pt`) come from
`tools/gen_flowchart.py`: no leads, the outline inset by half its width so a
port on the edge touches it, ports at the middle of each side, a centred
`title` slot, coloured fills that are the same in both twins. Add a shape
there, not by hand.

### 1. Find the neighbours

Identify the family the part joins and open one of its members. That tells you
the viewBox size, port grid, body weight and naming pattern to match. For the
circuit libraries this is usually: 80 pt wide viewBox, input at `x=0`, outputs
at `x=80` on a 20 pt pitch, body inset 10 pt with `rx="4"`.

Ask what the part should sit beside if it is not obvious — "next to the
switches" and "next to the couplers" imply different footprints.

### 2. Generate, don't hand-author

A part that exists at several N across several libraries is a cross product —
the splitters are 11 symbols times 2 libraries. Hand-authoring those drifts, and
a late change to one number means re-editing every file.

Write a generator under `tools/`, with every tuned number as a named constant at
the top. `tools/gen_splitters.py` is the worked example. When the user asks for
a corner to move by two points, that is then a one-line change and a re-run.

### 3. Show the work before installing

Geometry questions — how tight a corner reads, whether a symbol survives at 1:8,
whether it is distinguishable from the switch beside it — cannot be settled from
source. Generate candidates into a scratch directory, render them, and look.

```bash
python .claude/skills/svg-component/scripts/contact_sheet.py sheet.png --scale 2.6 \
    --row "Candidate A" out/A_1x2.svg out/A_1x4.svg out/A_1x8.svg \
    --row "Candidate B" out/B_1x2.svg out/B_1x4.svg out/B_1x8.svg \
    --row "Existing"    src/diagrammer/components/PAPER_2pt/circuits/µwave/switches/SP6T.svg
```

Then read the PNG. Always include the existing neighbour in the sheet — the
question is never "is this good" but "does this belong next to that".

When the user is choosing a style, give them a **ladder along one axis** rather
than scattered alternatives. Varying one parameter across four or five rungs
lets someone point at a rung; four unrelated designs only produce more
discussion. If a request is ambiguous ("smaller corner radii"), build the ladder
so it spans both readings instead of guessing which was meant.

### 3b. Walk the user through the finished parts

Before calling a part done, make a **review sheet** and go through it with
the user; the validator cannot tell whether a port has the name they would
wire by:

```bash
python -m diagrammer.review_sheet LIB_2pt LIB_3pt -o review.png --notes
```

(MCP: `review_library`.) It draws twins side by side on a 5 pt grid with the
leads in magenta, each port ringed with an arrow the way a wire leaves it
(red off the grid), label slots with their defaults, stretch lines, and the
validator's verdict. For each part ask, in order: the **name** (what they
would search for, and the folder), the **ports** (names, positions,
directions, spacing against the neighbours), the **leads** (which strokes
are leads; where the weight changes), the **labels** (slots, default text,
growth), **kinds and twins**, and whether it matches their **style**.
Change the generator, re-run, show only what changed. The `diagrammer-mode`
skill has the full walkthrough.

### 4. Validate against the app, not your eyes

```bash
python .claude/skills/svg-component/scripts/validate_components.py \
    src/diagrammer/components/PAPER_2pt/circuits/µwave/splitters
```

This parses each file through `ComponentDef.from_svg` and checks ports land on
viewBox edges, lead endpoints coincide with ports, lead weights match the host
library, and no Illustrator wrapper `<g>` is hiding the named layers. Errors
mean the part will misbehave on the canvas; warnings may be deliberate (a
terminal's centred port is fine).

Run it on the whole tree occasionally — it currently finds four pre-existing
problems in the shipped libraries.

### 5. Check nothing else broke

```bash
QT_QPA_PLATFORM=offscreen ~/miniforge3/envs/CMT/bin/python -m pytest tests -q
```

The default `python3` has neither pytest nor PySide6. The suite is fully green,
so a failure is yours — but measure it *in this checkout*, never in a
`git worktree`: the env's editable-install `.pth` hardcodes this directory's
`src`, so a worktree run imports the wrong source. See the "Running tests"
section of [CLAUDE.md](../../../CLAUDE.md) for both of the traps here.

## Scripts

| Script | Use |
| ------ | --- |
| `scripts/validate_components.py` | Parse and check components the way the app does. Exits non-zero on error, so it can gate a commit. |
| `scripts/contact_sheet.py` | Compose SVGs into one captioned sheet (`--row` groups them) for visual review. `.png` output needs `rsvg-convert`. |

Plus, in the repo itself, `scripts/normalize_editor_svgs.py` — repairs the
`id`/primitive/wrapper mangling an SVG editor leaves behind; see *Things that go
wrong*.

Both take `--help`.

## Things that go wrong

**Illustrator wraps everything in `<g id="Layer_1">`**, which hides the named
layers from the parser. The spec also documents the "Use Artboards" export trap
(the viewBox silently grows to the artwork bounding box, pushing ports off the
edge) and the decimal-precision setting that kinks smooth curves. If a
hand-exported component behaves strangely, check those first.

**Round-tripping a component through a non-Illustrator editor can silently
un-make it.** VectorCraft, for one, does three things that each on their own
leave the part parsing as a picture with no ports and no stretch: it sanitizes
the colon out of `id="port:left"` (demoting the real name to
`data-name="port:left"`, which the parser never reads), it converts `<circle>`
and `<line>` into `<path>` (`_parse_ports` takes only `circle`/`rect`, stretch
only `line`), and it may re-wrap everything in `<g id="Layer_1">`. None of it
changes the rendered picture, so it survives review by eye.

`scripts/normalize_editor_svgs.py` reverses all three, losslessly and
idempotently:

```bash
python scripts/normalize_editor_svgs.py src/diagrammer/components --dry-run
```

Install `scripts/install_git_hooks.sh` once and a pre-commit hook normalizes
staged component SVGs and validates them, so a mangled export cannot reach
the history.

It also strips the `<metadata>` block Illustrator writes when **Preserve
Illustrator Editing Capabilities** is left checked on export. That block holds
`<i:aipgf>` — the whole document a second time as a zstd/base64 private stream,
45–90 KB against a median component of 1.5 KB. Nothing but Illustrator reads
it, so removing it cannot change the rendered symbol or what the parser sees;
what it costs is Illustrator's editing state on re-open, so keep the `.ai`
beside it if that matters. Uncheck the option and the problem does not arise.

Two cautions, both learned from the shipped tree. The script restores an `id`
*only* when it is the colon-sanitized form of the `data-name` — Illustrator uses
the same pair of attributes to de-duplicate a clashing id (`id="port:21"` with
`data-name="port:2"` is a **different** port from `port:2`, and rewriting it
would destroy one), so anything that is not a plain colon swap is left alone.
And its `--snap`/`--check-grid` grid alignment is opt-in: a part that centres a
port in a frame which is not a whole number of grid cells is off-grid by design,
and most of the library is like that, so `--check-grid` warns on 97 of 208 files
and `--snap` would rewrite 14 the validator already calls sound.

**Leads must end exactly on their port.** `_find_port_at` matches within 2 pt.
Put the weight transition on the body outline — leads spanning only the inset
(`x=0→10`, `x=80→70`) means the 2 px/3 px difference lands on the outline rather
than somewhere inside the body where it looks like a mistake.

**Caps are `butt`, and that changes how you draw a corner.** `round` and
`square` both overhang the endpoint by half the stroke width, which pokes out
past tee-junction joins and past the body outline. With butt caps, a right-angled
run drawn as separate `<line>` elements notches at every corner — draw it as one
`<path>` (`M … H … V … H …`) so the corners are joins rather than free ends.

**Lettering mirrors when the part is flipped.** Put it in a top-level
`<g id="upright">` *after* `leads` (the one place that paints after every stroke of the part),
with `data-anchor="x,y"` on each child; the renderer cancels the flip and
rotation so the text stays readable and still moves with its port. Put a white knockout `<rect>` under each glyph — a rectangle, not a
white-stroked copy, which scallops any wire that grazes it — and size the
label's offset from the lead by the glyph's largest reach — the label stays upright
while its offset rotates, so a wide glyph like "LO" needs more room than a
narrow one like "I". `tools/gen_mixers.py` shows the whole pattern.

**Odd N needs a centre arm, powers of two aren't universal.** A binary cascade
only lands on N = 2, 4, 8; a fanout works at any N. If a family cannot cover
every N, say so rather than quietly shipping a gap.
