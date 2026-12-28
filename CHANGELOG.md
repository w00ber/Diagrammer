# Changelog

All notable changes to Diagrammer are recorded here. Versions follow
[semantic versioning](https://semver.org/); pre-releases are tagged
`vX.Y.Z-rc.N` and carry the version `X.Y.ZrcN` inside the app.

## [2.0.0-rc.4] — unreleased

### Claude

- The packaged app now includes the MCP server, so Claude can build diagrams
  without a Python install. **Help ▸ Connect to Claude…** registers it with
  Claude Desktop and gives the command for Claude Code. Still experimental.

## [2.0.0-rc.3] — unreleased

### Fixes

- File ▸ Examples… is no longer empty in the packaged app (macOS and
  Windows), so the tutorials' Getting Started example opens again (#131).

## [2.0.0-rc.2] — unreleased

Everything on main as of #128: the routable cables held out of rc.1 are now
in, plus fixes from testing rc.1 and users' own modes.

### Routable cables

- Coax and twisted-pair cables you route like wires: the renderer (#116),
  the cable object (#117), and cables as wire styles, coax thin / med / fat
  and twisted pair, in Slides and Lab too (#118).
- A coax with a break drags quickly and keeps its outline (#122); a coax's
  end leads reach the port round a short stub (#125).

### Your own modes, presentations and libraries

- Make your own drawing modes, presentations (a new weight beside Paper,
  Slides and Lab) and component libraries in your own folders, with
  `extends:` to build on a shipped mode, a validation report, Library ▸
  Import Library, a review sheet and a style brief (#127).
- A worked example: the Textbook (Budak) mode and its guide (#128).

### Fixes

- A library tile no longer stays highlighted after a drag (#121).
- Free wire stubs detach from parts, and a free wire drags whole (#123, #124).
- No more gaps between a wire and a part's leads after clicking the part
  (#126).

## [2.0.0-rc.1] — unreleased

<!-- DRAFT: a skeleton generated from the merged pull requests since v0.13.1a.
     Polish the wording, reorder, and drop anything not worth a line. -->

The first release candidate for 2.0. The headline is **drawing modes**: a
diagram now knows what kind of drawing it is (circuit, vacuum, plumbing, house
electrical, HVAC, flowchart) and at what presentation weight (paper, slides,
lab), and the library panel, wire styles and port checks follow from that.

Routable coax and twisted-pair cables were **not** in rc.1; they arrive in
rc.2.

### Drawing modes

- Mode manifests: which libraries exist, their line weights, twins and label
  defaults now come from YAML, not code (#72).
- Each document stores its mode and presentation, which filters the library
  panel (#73).
- Wire-style presets (#74); port kinds pick the wire style, and a mismatched
  connection warns (#77).
- New modes and libraries:
  - Vacuum, with the JOETEK library (#78) and the fabmonkey logo (#98).
  - Plumbing, with the PLUMBING library (#79) and gas and heating/solar parts
    (#97); a pipe between valves follows the line (#94).
  - House electrical (#88).
  - HVAC, with its own port kinds, wire styles and per-kind lead widths (#99).
  - Flowchart, with curved (Bézier) wire routing (#114).
- Circuits: a Lab (6 pt) presentation for fridge and lab wiring (#112).

### Labels

- Optional per-symbol component labels: spec (#57) and implementation (#58).
- Multi-line labels with Shift+Return, aligned to the part (#65).
- Port labels: name inside the box, value smaller outside (#66), at house
  sizes with ink-aligned text and a per-label font (#68).
- Labels lean with the part and are never upside down (#67).
- Labels update live while you edit them (#69).

### Canvas and wiring

- Direct Select tool (A): select, move and delete individual wire segments
  (#113).
- Selection halo for components and shapes instead of a dashed box (#61).
- Pick parts by their artwork, not their padded bounding box (#89).
- Leads and wires are drawn beneath part outlines, and leads take their
  wire's colour (#80).
- Dot ends on part leads, with the same right-click menu as wire ends (#87).
- Drag a free wire end on its own, not the whole wire (#93); the free end
  snaps, Shift for the fine grid, and Esc takes back anchors (#103).
- Branching from a wire corner makes a true tee (#104); one tee's junction
  dot can be turned off (#115).
- Rotate about the hovered port, else the centre (#108).
- A wired part's stretch handle wins over the wire ending on it (#53).
- Wire end dots stay visible under the hover handle (#64).
- Routing ▸ Regularize Now… with a preview and confirmation (#95), optionally
  including wires kept on purpose (#96).
- Direction-arrow edits preview live in the Properties dialog (#91).

### Library and parts

- Edit Part window replaces canvas isolation mode (#62).
- Library table: a toggle button, and double-click a part to place it (#83,
  #85, #86, #102).
- Hover names for parts, a Settings page for the list and its size, and
  two-line label rows (#81).
- Convert Diagram to Library switches the library panel to the target (#59).
- Style overrides land on the picked element when a part has empty anchors
  (#52).
- New and changed parts:
  - Cut coax: a real wavy S-cut instead of a white mask (#55), with
    SLIDES_3pt twins (#60); extended coax symbols `COAX*_EXT` (#70).
  - AMPG1, an amplifier with an auto-rotating G label (#82), replacing AMP1a,
    AMPG1a and AMPGrot1a (#100).
  - JJ and SNTJ artwork centred on the lead axis (#75).
  - The double circulator's leads are real leads (#90).

### Appearance

- Make the current drawing mode and canvas tool easier to see (#109).
- Theme Follows Polarity: lock the interface theme to the canvas polarity
  (#110).
- Colour pickers show colours as they look in inverted polarity (#111).

### Help and documentation

- New Getting Started tutorial (#106), six short sub-tutorials under
  Help ▸ Tutorials, guides for using Diagrammer with Claude, and a
  first-launch tour (#107).
- Docs show live shortcut keys, and figures are generated rather than
  screenshotted (#105).

### Windows

- Text size, default font, trash, and a crash at exit fixed on Windows
  (#101); the test suite now runs on Windows in CI (#92).

### Fixes

- NameError in Inspect actions (#76).

### Internal

- Inspector tests expect leads painted beneath artwork (#84).
- Pre-release tags (`v*-*`) build as draft pre-releases in CI.

[2.0.0-rc.1]: https://github.com/w00ber/Diagrammer/compare/v0.13.1a...v2.0.0-rc.1
