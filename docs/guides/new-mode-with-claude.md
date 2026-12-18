# Make your own library, presentation or mode with Claude

Diagrammer's shipped libraries cover circuits, vacuum, plumbing, house
wiring, HVAC and flowcharts. When you need something else, Claude can make it
for you:

- A **library**: a set of parts, such as transistors, optics or brewing
  vessels.
- A **presentation**: a new line weight for an existing mode, such as a
  Poster weight beside Circuits' Paper, Slides and Lab.
- A whole **mode**: a drawing domain, with its own libraries, wire styles
  and fittings.

Claude does the drawing and checks it. The app is where you look at the
result and use it. Nothing you make goes inside the app, so updates never
overwrite it.

This guide is the long form. In short: you tell Claude what you want and how
it should look, Claude asks about your taste, draws, and checks. Then the
two of you go through every part before calling it done.

## What you need

You don't need Python or a source install to make a library. You need **the
app** (the release download) to use it. To make it, pick one of these:

| Way | Good for | What to install |
| --- | -------- | --------------- |
| **Claude Code, given the repository** (the desktop app's Code tab, or a cloud session at claude.ai/code) | Everything. The skills and checks come with the repository | Nothing on your computer. Point it at `https://github.com/w00ber/Diagrammer` |
| **A claude.ai chat with code execution** | Trying it out, a small library | Nothing. Upload the skill once (below) |
| **Claude Desktop with Diagrammer's MCP server** | Claude placing your new parts in real diagrams on your machine | The source install: [Installing from source](install-from-source.md) |

**Claude Code** clones the repository, so it has the `diagrammer-mode` and
`svg-component` skills, the validator and the review sheet. In a cloud
session the files are made in Claude's workspace: ask for them as a zip at
the end (step 7), or to be pushed to a GitHub repository of yours.

**A claude.ai chat** has a small Linux sandbox, but it doesn't read skills
from a repository:

1. Upload the skill once. Download the
   [`.claude/skills/diagrammer-mode`](../../.claude/skills/diagrammer-mode)
   folder, zip it, and add it in **Settings ▸ Capabilities ▸ Skills**. Do
   the same for `svg-component` if you want it too.
2. Turn on code execution, and start with:

   > Clone https://github.com/w00ber/Diagrammer in your sandbox and
   > `pip install -e` it, then use the diagrammer-mode skill to make me ...

This route is not tested in the claude.ai sandbox itself. It works in a
plain Linux container like it. If Qt complains about `libEGL.so.1`, ask
Claude to `apt-get install -y libegl1 libgl1 libxkbcommon0 libfontconfig1`.
If the chat can't reach GitHub (your network setting), use Claude Code
instead.

**The MCP server** gives Claude three tools for this:

- `authoring_guide`: where files go, and the style questions.
- `check_library`: validates, and re-reads your libraries so new parts can
  be placed at once.
- `review_library`: the review sheet below.

## 1. Say what you want

Say what it is for, what it should sit beside, and show a picture if you
have one:

> Use the diagrammer-mode skill. I want a mode for home brewing: kettles,
> mash tun, fermenter, plate chiller, pumps and valves, for the notes I
> write up after a brew day and for slides at the homebrew club. Here's a
> photo of a diagram I like the look of.

> Add a Poster presentation to Circuits: the same parts as Slides, drawn for
> a printed poster seen from two metres. Start with the amplifiers and
> filters.

Claude first tells you which of three things you are asking for, and what
files that means. Those three are: parts for an existing library, a new
presentation of a mode, or a new mode.

## 2. Settle the style: Claude asks, you choose

The shipped libraries follow one person's taste. That taste covers:

- crisp flush line ends;
- black outlines with no fill;
- pipes drawn heavier than the outlines of the parts on them;
- ports every 20 pt;
- lettering that stays upright when a part turns.

These are **defaults, not rules**. Before drawing anything, Claude asks
about yours, one question at a time:

- where the figures will appear;
- how heavy the wires are;
- whether the bodies are lighter or heavier than the wires;
- line ends and corners;
- fill and colour;
- which drafting standard or picture to follow;
- size and spacing;
- lettering;
- which way things face.

You don't need to know the vocabulary. For each question Claude says what
the choice does to a finished figure, shows a **ladder** (one thing varied
over four or five steps, drawn beside a part you know), and lets you point
at a step. "You choose" is a fine answer: Claude takes the shipped default
and says so.

A few things are **not** up for choice, because the app needs them to wire
parts correctly:

- ports sit on the edge of the part;
- leads end exactly on their port;
- a lead is as wide as the wire attached to it;
- twins share their ports.

Claude explains these when it comes to them.

The answers go into a short `STYLE.md` beside your library. The next time
you or Claude add a part, it matches without asking again. The questions
and what they mean are in
[style-brief.md](../../src/diagrammer/docs/style-brief.md).

## 3. The manifest

A mode or a presentation is a small YAML file that sits at the top of your
library folder, beside the library folders it names.
For a new mode:

```yaml
id: brewing
name: Home brewing
presentations:
  paper:
    name: Paper
    purpose: brew-day notes
    libraries:
      BREW_2pt:
        lead_width: 2
  slides:
    name: Slides
    purpose: club talks
    libraries:
      BREW_3pt:
        lead_width: 3
wire_styles:
  wort:
    name: Wort
    default: true
  water:
    name: Water
    color: "#1f5fbf"
port_kinds:
  tri_clamp:
    name: Tri-clamp
```

To add a presentation to a mode that already exists, don't copy that mode's
file. Write only the new presentation, under `extends:`. Your file then
keeps up with the app's own when it is updated:

```yaml
extends: circuits
presentations:
  poster:
    name: Poster
    purpose: posters
    libraries:
      POSTER_4pt:
        lead_width: 4
```

A presentation with its own library pairs with the others as **twins**:

- Each part is drawn again at the new weight, never shrunk or enlarged
  from another.
- Convert Diagram to Library swaps every part that has a twin.

Mark a presentation `twin: false` when its parts are its own. Every field
is described in [modes.md](../modes.md).

## 4. The parts

For more than a couple of parts, Claude writes a small generator script. The
numbers from your `STYLE.md` are named at its top. It writes each part once
for every presentation, so twins can't drift apart, and a change ("the
valves a little smaller") is one edit and a re-run.

The library folders are named the way the manifest names them (`BREW_2pt`,
`BREW_3pt`). They go in a folder of yours, such as `~/DiagrammerParts/`,
beside the manifest (`~/DiagrammerParts/brewing.yaml`) and `STYLE.md`.

## 5. The checks

Claude runs these after every change:

```bash
python -m diagrammer.modes check ~/DiagrammerParts    # the manifests
python -m diagrammer.svglint ~/DiagrammerParts/BREW_2pt ~/DiagrammerParts/BREW_3pt
```

The first says:

- which manifests loaded, and why any did not;
- where each library's folder was found;
- whether the twins agree on their ports, port kinds and label slots.

The second checks each part against the lead width and grid your manifest
gives. A **FAIL** is a part that would misbehave on the canvas: a wire
attaching from the wrong side, or a step in thickness where it meets the
lead. Claude fixes those before showing you anything. Warnings can be
deliberate, and Claude says which.

## 6. Review: you accept each part

The checks can tell that a part works. Only you can tell that it is
right. Claude draws a **review sheet**, twins side by side at one scale:

![A review sheet: two shipped twin pairs, Paper and Slides](../../src/diagrammer/docs/figures/guide-review-sheet.png)

How to read it:

- **Magenta** strokes are leads. They take the wire's width and are trimmed
  at corners.
- A **ring with an arrow** is a port, and the arrow shows the way a wire
  leaves it. A red ring is off the 5 pt grid.
- A **diamond** is a label slot, shown with its default text.
- An **orange dashed** line is where the part stretches.
- Under each part is the validator's verdict.

Claude then goes through it with you, part by part:

1. **Name.** Is it what you would search for, and in the right folder?
2. **Ports.** Their names, where they are and which way wires leave. Are
   they the names you would wire by? Is the spacing right next to the parts
   it will sit beside?
3. **Leads.** Is anything magenta that should be part of the body, or the
   other way round?
4. **Labels.** Which slots, what default text, which way they grow.
5. **Kinds and twins.** Does each port say what really attaches there? Do
   the twins look like the same part at another weight?
6. **Style.** Does it match your `STYLE.md` and its neighbours?

Say what to change. Claude changes the generator, checks again, and shows
you only what changed. A part is done when you say it is.

## 7. Use it in the app

Ask Claude for the result as **one zip**: the library folders, the
manifest, `STYLE.md` and the generator. Then, in the app:

1. **Library ▸ Import Library…** (also under File), and pick the zip.
2. Read what it is about to install (libraries and part counts, the modes
   it adds or extends, anything it replaces) and press OK.

That is all. The app copies the bundle to `~/.diagrammer/libraries/`, adds
it as an Additional Library Folder (the manifest travels inside it),
reloads, and checks every part against your manifest. Your mode is in the
library panel's mode menu and in File ▸ New in Mode; a new presentation
shows up under its mode. Importing a newer zip of the same name replaces
the old one.

Working in your own folders instead (Claude Code on your machine), skip the
zip: **Library ▸ Use Library Folder…**, pick the folder, and choose **Use
Where It Is**. Press **Library ▸ Refresh Libraries** (F5) after each change.

## Moving between computers and versions

Keep one folder: the library folders, the manifest at its top level, and
`STYLE.md` (the generator too, if you have it). Put it anywhere that syncs
or is backed up (Dropbox, iCloud Drive, OneDrive, a git repository). On each
computer, once: **Library ▸ Use Library Folder…**, pick it, **Use Where It
Is**. An edit on one computer shows up on the next after Refresh Libraries.

* A new Diagrammer version changes nothing here. It reads the same folder
  and `~/.diagrammer/` settings; your mode loads as before.
* Diagrams don't depend on the folder at all. A `.dgm` embeds the SVG of
  every part it uses, so it opens on a computer without your library.
* No synced folder? Keep the zip. **Import Library…** on the new computer
  puts everything back.

**Library ▸ Validate Component Libraries** checks your parts in the app
against your manifest. **Library ▸ Inspect & Validate Component** opens one
part on a grid if something looks off.

## Sharing

The zip from step 7 is the thing to share: anyone with the app installs it
with **Library ▸ Import Library…**. If the library would be useful to everyone,
open an issue on [w00ber/Diagrammer](https://github.com/w00ber/Diagrammer)
to propose it for the shipped set.
