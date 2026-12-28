# From a sketch to a .dgm

Photograph a schematic you drew on paper or a whiteboard, give the picture
to Claude, and get back a Diagrammer file with the parts placed, wired and
labelled. You then tidy spacing and details in the app. The slow part of
redrawing a schematic, getting every part and connection in, is done for
you.

![A hand sketch of an RCSJ junction chain](../mcp-examples/rcsj_chain_sketch.png)

![The same circuit, drawn by Claude in Diagrammer](../mcp-examples/rcsj_chain.png)

This uses Diagrammer's **MCP server**, a small program on your computer that
gives Claude tools to place parts, wire them, look at the result and save a
`.dgm`. It is experimental: the tools change from release to release.

## 1. Install and connect the server

**With the standalone app** there is nothing to install: choose **Help ▸
Connect to Claude…**, press **Connect**, then quit Claude Desktop completely
and reopen it. The same window has the command for Claude Code. Go on to
step 2.

**From source**, install with the `[mcp]` extra: [Installing from source](install-from-source.md).
That puts a `diagrammer-mcp` program in the environment's `bin` (macOS) or
`Scripts` (Windows) folder.

**Claude Desktop.** Open **Settings ▸ Developer ▸ Edit Config** and add the
server, using the full path to that program:

```json
{
  "mcpServers": {
    "diagrammer": {
      "command": "/Users/you/Diagrammer/.venv/bin/diagrammer-mcp"
    }
  }
}
```

On Windows the path looks like
`C:\\Users\\you\\Diagrammer\\.venv\\Scripts\\diagrammer-mcp.exe` (double
backslashes in JSON). Quit Claude Desktop completely and reopen it; the
tools menu in a new chat should list `diagrammer`.

**Claude Code.** From any folder:

```bash
claude mcp add diagrammer -- /Users/you/Diagrammer/.venv/bin/diagrammer-mcp
```

The plain claude.ai website cannot reach a program on your computer; for
that, see [Schematics in a Claude chat](schematics-in-chat.md).

## 2. Take the photo

- Shoot straight on, in even light, with the whole drawing in frame.
- Dark pen on white paper works best. Pencil and a busy whiteboard work, but
  check the labels in the result.
- A screenshot of a figure from a paper works just as well.

## 3. Ask

Attach the picture and keep the request short:

> Using the Diagrammer tools, reproduce this schematic as a Diagrammer file
> for a paper figure, and save it as `~/Desktop/chain.dgm`.

Claude picks parts from the library, wires them, renders the diagram, looks
at it and corrects itself, then saves. "For a paper figure" or "for slides"
sets the line weight; you can also name the library (`PAPER_2pt`,
`SLIDES_3pt`).

## 4. Fix what it missed

Point at specific problems rather than asking to tidy up:

> C2 should be to the right of L1, and use one ground under the bottom rail.

Anything decorative, such as shading, callouts and arrows, is quicker to add
by hand. Then open the `.dgm` in Diagrammer (either app) and finish it there.

## More

[docs/mcp.md](../mcp.md) has the full tool list, a second worked example
(redrawing a published figure), what trips Claude up, and what a session
costs in tokens.
