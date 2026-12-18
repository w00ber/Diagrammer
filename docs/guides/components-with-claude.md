# Make components with Claude

Diagrammer ships a Claude Code **skill**, `svg-component`, that knows how a
part has to be built to behave on the canvas: where ports go, how long and
how heavy leads are, which layers the app reads, how Paper and Slides twins
must match. With it, you describe a part and Claude draws it, renders it
next to its neighbours for you to look at, and checks it with the same
validator the app uses.

This guide makes parts in **a folder of your own** that the app loads
alongside the shipped library. That works with the standalone app; nothing
is changed inside it. For a whole library in a style of your own, a new
presentation (a Poster weight, say) or a new drawing mode, see
[Make your own library, presentation or mode](new-mode-with-claude.md):
Claude asks about your style first, and walks you through each part before
you accept it.

## Before you start

- Install the source and Claude Code: [Installing from source](install-from-source.md).
- Make a folder for your parts, outside the `Diagrammer` folder so that
  `git pull` never touches it, for example `~/DiagrammerParts`. Subfolders
  become categories in the library panel.

## 1. Ask for a part

Start Claude Code in the `Diagrammer` folder (`claude`) and describe the
part. Say what it is, which mode and presentation it is for, where it should
go, and what it should sit beside. For example:

> Using the svg-component skill, make a variable attenuator and a variable
> phase shifter for Circuits, in both Paper (2 pt) and Slides (3 pt). Match
> the size and port spacing of the shipped `ATTENUATOR`, with a diagonal
> arrow through the body for "variable". Put them in
> `~/DiagrammerParts/PAPER_2pt/µwave/` and
> `~/DiagrammerParts/SLIDES_3pt/µwave/`, with a `library.json` in each
> library folder giving its lead width. Show me a contact sheet next to the
> shipped attenuator before you finish.

Things that make the result better:

- **Name a neighbour.** "Like the shipped attenuator" settles the size, the
  port grid and the body weight at once.
- **Ask for both presentations.** A Circuits part should exist in Paper and
  Slides, as twins with the same file name and ports, so **Convert Diagram
  to Library** can swap it.
- **Ask to see it.** The skill renders candidates to a contact sheet beside
  the existing part. Pick from that, and ask for changes by pointing at
  them: "the arrow is too heavy", "move the ports out one grid step".
- **For a family, ask for a generator.** "Make 1:2, 1:4 and 1:8 splitters"
  is best done by a small script with the numbers as constants, so a later
  change is one edit and a re-run. The skill does this by default.

The `library.json` sidecar tells the validator which conventions your folder
follows. For a Paper-weight folder:

```json
{ "lead_width": 2, "grid": 20 }
```

## 2. Check it

The skill validates as it goes. To check a folder yourself:

```bash
python -m diagrammer.svglint ~/DiagrammerParts
```

An error means the part will misbehave on the canvas (wires attaching from
the wrong side, a lead that does not shorten at corners, a wire that changes
thickness at the join). Warnings can be deliberate.

## 3. Use it in the app

In Diagrammer (the standalone app or the source install, it makes no
difference):

1. Open **Settings ▸ Libraries ▸ Additional Library Folders** and add
   `~/DiagrammerParts`.
2. The parts appear in the library panel, under your folder. Press **F5**
   after adding files later.
3. Place one, wire it, and check that wires meet the leads cleanly.

**Library ▸ Inspect & Validate Component** (Ctrl+I) opens a part on a grid
with its ports marked, if something looks off. Then tell Claude what you
saw.

## Sharing parts

The folder is self-contained: zip it or keep it in a shared drive or a git
repository, and anyone can add it as an Additional Library Folder. A part
that would be useful to everyone can be proposed for the shipped library by
opening an issue or a pull request on
[w00ber/Diagrammer](https://github.com/w00ber/Diagrammer); there the skill
also knows to update the generators and twins inside the repository.
