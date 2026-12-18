---
name: diagrammer-mode
description: Create a user's own Diagrammer drawing mode, presentation (a new weight such as Poster beside Paper/Slides/Lab) or component library, in their own folders, then validate it and walk them through accepting it. Use when someone asks for "a new mode", "a library for <domain>", "my own style", "a poster version", "symbols like this picture", or a set of parts the shipped libraries lack.
---

# Diagrammer modes, presentations and libraries

A **library** is a folder of component SVGs. A **presentation** is a venue
(Paper, Slides, Lab) with its own library, drawn at its own weight. A **mode**
is a drawing domain (Circuits, Vacuum, Plumbing) with one or more
presentations, its wire styles and its port kinds. Modes are YAML manifests.

Everything here goes in the **user's own folders**, never the repository,
unless they ask for a change to the shipped tree. Keep the whole thing in
**one folder** (for example `~/DiagrammerParts/`, ideally one they sync), so
it moves between computers and Diagrammer versions as one piece:

- `brewing.yaml`: the manifest, at the top level. The app reads mode files
  at the top of every registered library folder (and in
  `~/.diagrammer/modes/`, which wins on a clash; avoid putting them there).
- `BREW_2pt/`, `BREW_3pt/`: one folder per library, named the way the
  manifest names it.
- `STYLE.md` and the generator.

The user registers it once with **Library ▸ Use Library Folder…** ▸ **Use
Where It Is** (or Settings ▸ Libraries ▸ Additional Library Folders), or
installs a zip of it with **Library ▸ Import Library…** (step 6).

Read first: `docs/modes.md` ("Your own modes, presentations and libraries",
then "Fields"), `src/diagrammer/docs/style-brief.md`, and the
`svg-component` skill for drawing the parts. The user-facing walkthrough is
`docs/guides/new-mode-with-claude.md`.

## 0. Settle what is being made

Ask which of these it is, and say back what that means in files:

| They want | Files |
| --------- | ----- |
| A few parts for a shipped library | SVGs under `<root>/PAPER_2pt/...` (and its twin); no manifest |
| A new presentation of a shipped mode (Circuits · Poster) | `extends: circuits` manifest with one `presentations` entry, plus its library folder |
| A new mode (Home brewing, Optics) | a manifest with a new `id`, its presentations, wire styles, port kinds, plus a library folder per presentation |

Never copy a shipped manifest to change it. Use `extends:`, which keeps
following the shipped one when the app updates (`python -m diagrammer.modes
check` warns about a whole copy).

## 1. Style brief: ask, do not assume

Run the interview in `src/diagrammer/docs/style-brief.md` **before drawing**.
The shipped libraries carry one person's taste: butt ends, no fill, outlines
lighter than pipes, a 20 pt pitch, outlined upright lettering. That taste is
a default, not a rule. Assume the user has preferences they have never put
into words. So:

- Ask one question at a time. Say what each choice does to a finished
  figure, and show a rendered ladder along one axis beside a part they
  know.
- Separate the contract (ports on edges, leads ending on ports, lead width
  equals wire width, twins share ports) from taste. Only taste is up for
  choice.
- If they bring a picture, measure it; never judge it by eye. Take the
  wire as the scale (its width = the library's wire weight), measure every
  other size as a multiple of it on gridded zoomed crops, and line weights
  by darkness across the stroke. Then rebuild one of the picture's figures
  headless at its own spacing and overlay your render on the photo at the
  same scale. Show the user the overlay, not a list of numbers. Check what
  eyes skip: lettering size next to the symbols, arrowhead backs and
  notches, coil ends, joints at high zoom, which math font a letter
  renders in. Ask which traits they actually want. The worked example, with
  its tools, is `docs/guides/emulate-a-book-with-claude.md` and
  `docs/examples/textbook/`.
- Write the answers to `STYLE.md` beside their libraries. Put the numbers
  into the generator's named constants.

If they say "just make it", take the house defaults, say which ones you
took, and still write `STYLE.md`.

## 2. Write the manifest

Use the field reference in `docs/modes.md`. Rules that bite:

- Library names are folder names. Matching is case-insensitive. A new
  library name must not be a shipped one: a shipped library keeps its
  shipped conventions, whatever a user manifest says about it.
- Give every library a `lead_width`. Without one, svglint does not check
  lead weights.
- Two or more presentations are twins by default: every part is drawn once
  per presentation, with the same ports. Use `twin: false` for a
  presentation whose parts are their own (as Circuits' Lab is).
- Use `wire_styles` for what a wire means (colour, dash). Use `port_kinds`
  only where a wire must respect what is attached (flanges, fittings). Each
  kind names the style that a wire from it starts with.
- Write block style. Use flow lists only for short scalar lists
  (`[3, 2]`). Quote colours (`"#1f5fbf"`).

Then run `python -m diagrammer.modes check ~/DiagrammerParts`, which runs
with no Qt and reads the manifest there before the folder is registered. Repeat
until it reports no FAIL and you understand every warning.

## 3. Draw the parts: generate, don't hand-author

Follow the `svg-component` skill. For a library of more than a couple of
parts, write a generator in the user's folder (for example
`~/DiagrammerParts/gen_brewing.py`, modelled on `tools/gen_plumbing.py`).
It should:

- Take every number from `STYLE.md` as a named constant at the top.
- Write each part once per presentation from one geometry function. Twins
  then cannot drift.
- Give each part a `<title>` and a `<desc>`. The MCP search reads them.

## 4. Check

```bash
python -m diagrammer.modes check ~/DiagrammerParts
python -m diagrammer.svglint ~/DiagrammerParts/BREW_2pt ~/DiagrammerParts/BREW_3pt
```

With the MCP server, call `check_library(folders)`. It re-reads the modes
and libraries, so the new parts can be placed straight away. Every FAIL is a
part that misbehaves on the canvas, so fix it before the review. Place two
or three parts in a test diagram (`new_diagram(mode="brewing")`, then
`attach_component`, then `render`), and look at how wires meet the leads.

## 5. Review with the user: they accept each part

Checks catch what is broken. Only the user can say what is right. Make a
review sheet:

```bash
python -m diagrammer.review_sheet ~/DiagrammerParts/BREW_2pt ~/DiagrammerParts/BREW_3pt -o review.png --notes
```

With MCP, call `review_library(folders, page=n)`. It draws twins side by
side at one scale on a 5 pt grid:

- leads in magenta;
- each port as a ring, with an arrow the way a wire leaves it, and its name
  and kind (red if off the grid);
- label slots as diamonds, with their default text;
- stretch lines dashed orange;
- the validator's verdict under each part.

Show the sheet a page at a time. For each part, walk through these, in this
order:

1. **Name.** The file name is the part's name in the panel and in search.
   Is it what they would type? Is the folder the right category?
2. **Ports.** Read out each port's name, where it is and which way a wire
   leaves it. Ask whether those are the names they would use when wiring,
   whether any port is missing, and whether the spacing matches the parts
   it will sit beside.
3. **Leads.** The magenta strokes take the wire's width and get shortened
   at corners. Is anything magenta that should be body, or the reverse? Is
   the weight change where they want it?
4. **Labels.** Which slots exist, the default text (the part's usual name
   and value), and where each grows. Should there be a value slot?
5. **Kinds and twins.** Does each port's kind say what really attaches
   there? Do the twins look like the same part at a different weight?
6. **Style.** Does it match `STYLE.md`, and the neighbours they named?

Record each answer, change the generator, re-run steps 4 and 5, and show
only what changed. A part is done when the user says so, not when the
validator is quiet.

## 6. Hand over

If you worked outside the user's machine (a cloud session, a chat), hand
back **one zip** of the folder. The user installs it in one step with
Library ▸ Import Library…:

```
brewing.zip
  BREW_2pt/...        one folder per library, named as the manifest names it
  BREW_3pt/...
  brewing.yaml        the manifest (or circuits-poster.yaml with extends:)
  STYLE.md
  gen_brewing.py      the generator (copied by the import, never run)
```

Name the zip after the mode. Importing a zip with the same name later
replaces the earlier import.

Before handing over, check that the zip reads as you expect:

```bash
python -c "from pathlib import Path; from diagrammer.library_import import read_bundle; print(read_bundle(Path('brewing.zip')).summary())"
```

Then tell the user:

1. Choose **Library ▸ Import Library…**.
2. Pick the zip, read the list, and press OK.

The mode then appears in the library panel's mode menu and in File ▸ New in
Mode.

If you worked in the user's own folders on their machine, they need no zip:

- They pick the folder once with Library ▸ Use Library Folder… and choose
  **Use Where It Is**.
- Library ▸ Refresh Libraries (F5) picks up later changes.

Tell them how to keep it: the folder is the whole library. Kept in a synced
place, it works on another computer after the same Use Library Folder…
there, and a new Diagrammer version reads it unchanged. Their diagrams
don't depend on it (a `.dgm` embeds the parts it uses).

The zip is also how they share the library. Offer to open an issue or a pull
request if the library belongs in the shipped set. That route goes through
`tools/gen_*.py` and `src/diagrammer/modes/`, as described in "Adding a
library or a mode to the repository" in `docs/modes.md`.
