# Drawing modes: the manifest

A **mode** is a drawing domain: Circuits, Cryo wiring, and later Vacuum,
Plumbing and so on. A mode has one or more **presentations** (Circuits has
Paper and Slides), and each presentation lists the component libraries drawn
for it, with each library's house conventions. One YAML file per mode is the
single place those facts live.

This is **phase 0** of the modes design: the manifests replace constants that
were hardcoded in four places, and nothing the user sees has changed. The app
does not yet record a mode in a document, filter the library panel by mode, or
read wire styles; later phases add those (issue #48 is phase 1).

## Where manifests live

| Location | Who | Notes |
| -------- | --- | ----- |
| `src/diagrammer/modes/*.yaml` | shipped | `circuits`, `cryo_wiring`, `flair`, `flowchart`, `open` |
| `~/.diagrammer/modes/*.yaml` | the user | Same `id` as a shipped one replaces it whole; a broken file is logged and skipped |

The loader is `diagrammer.modes` (no Qt, and it falls back to a small built-in
parser when PyYAML is missing, so svglint still runs under a bare `python3` in
the pre-commit hook). In phase 0 everything that reads the manifests reads the
**shipped** ones only (`builtin_modes()`); `load_modes()` already applies the
user's folder, for the phase that shows modes in the UI.

## What reads them today

| Was hardcoded in | Now | Manifest field |
| ---------------- | --- | -------------- |
| `svglint/profiles.py` `BUILTIN_PROFILES` | `modes.library_profiles()` | each library's `grid`, `lead_width`, `corner_radius`, `linecap`, `linejoin`, `display_name` |
| `svglint/twins.py` `TWIN_LIBRARIES`, `wirecheck/scene.py` `WEIGHT_LIBRARIES` | `modes.twin_libraries()` | a mode with two or more presentations is a twin set |
| `tools/gen_labels.py` `LABEL_SIZE`, `LABEL_FONT`, `PORT_SIZES`, `LIBRARIES` | `modes.label_defaults()` | a presentation's `labels` |
| `mcp_server.py` instructions ("Pick ONE per diagram: …") | `_library_guide()` | every library, its presentation's `purpose`, and `shared` |

So Routing ▸ Convert Diagram to Library, the Swap to Twin context entry, the
twin check (`svglint --twins`), lead-width validation and the label generator
all follow the manifests. A user's `library.json` sidecar and the Settings
overrides still sit on top of the shipped profile, unchanged.

## Fields

```yaml
id: circuits            # unique; a user manifest with this id replaces the shipped one
name: Circuits          # shown to the user (from phase 1)
version: 1              # manifest format version
order: 10               # sort order; ties break on id
shared: false           # true: offered in every mode, never hidden (flair, flowchart)
leads: required         # required | optional | none (read from phase 2)
show_all_libraries: false   # the Open mode: offer everything

presentations:
  paper:                # presentation id; order matters (Convert menu order)
    name: Paper
    purpose: papers     # a few words; the MCP server's instructions use it
    libraries:
      PAPER_2pt:        # the library's top-level folder under components/ (case-insensitive)
        display_name: Paper (2 pt)
        grid: 20
        lead_width: 2   # exact: an attached wire takes this width. null = no convention, check off
        corner_radius: 4    # rx of rounded bodies. null = no convention
        linecap: butt
        linejoin: round
    labels:             # optional: defaults tools/gen_labels.py bakes into parts
      size: 10
      font: null        # null = follow the app's annotation font
      port_sizes: [24, 16]   # (name, value) on a port pentagon
  slides:
    ...
```

Unknown keys are ignored, so a manifest written for a later phase (wire
styles, port kinds) still loads in this one. Write manifests in block style
with flow lists only for short scalar lists (`[24, 16]`): that is the subset
the no-PyYAML fallback reads, and `tests/test_modes.py` checks every shipped
manifest parses the same both ways.

## Twins

A mode with two or more presentations is a twin set. Each presentation's
first library joins the set, and parts are matched across it by relative
path, else by a unique file name, and must agree on port names, positions and
label slots (see the component spec). Twins are **hand-tuned redraws**, not
rescales: each SVG is its own design, and a cheap second presentation for a
new mode is generated as real files by a `tools/gen_*.py` script, never
scaled at render time.

Cryo wiring is a mode of its own with one presentation, so it has no twins.

## Adding a library or a mode

1. Put the library folder under `src/diagrammer/components/`.
2. Declare it in the manifest of the mode it belongs to (a new presentation,
   or a new `*.yaml` for a new mode). Without that it validates against the
   generic profile, with no lead-weight check.
3. If it has twins, run `python -m diagrammer.svglint --twins
   src/diagrammer/components` and, for labels, `python tools/gen_labels.py`.
4. Update the literals in `tests/test_modes.py` if a phase-0 constant moved on
   purpose.

The design and the phases after this one are in the Claude Doc "Diagrammer
modes: design proposal".
