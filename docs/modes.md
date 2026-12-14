# Drawing modes: the manifest

A **mode** is a drawing domain: Circuits, Cryo wiring, and later Vacuum,
Plumbing and so on. A mode has one or more **presentations** (Circuits has
Paper and Slides), and each presentation lists the component libraries drawn
for it, with each library's house conventions. One YAML file per mode is the
single place those facts live.

Phase 0 of the modes design moved those facts into the manifests without
changing anything the user sees. **Phase 1** (issue #48) adds the
**document profile**: every `.dgm` records its mode and presentation, the
library panel offers that presentation's libraries, and the wiring checks
measure against it. Wire styles and port kinds come in later phases.

## Where manifests live

| Location | Who | Notes |
| -------- | --- | ----- |
| `src/diagrammer/modes/*.yaml` | shipped | `circuits`, `cryo_wiring`, `flair`, `flowchart`, `open` |
| `~/.diagrammer/modes/*.yaml` | the user | Same `id` as a shipped one replaces it whole; a broken file is logged and skipped |

The loader is `diagrammer.modes` (no Qt, and it falls back to a small built-in
parser when PyYAML is missing, so svglint still runs under a bare `python3` in
the pre-commit hook). Two entry points:

* `builtin_modes()`: the **shipped** manifests only. Validation, twins and
  label defaults read these, so a manifest in the user's folder cannot change
  how the shipped libraries are checked.
* `available_modes()`: the user's folder over the shipped ones
  (`load_modes()`), read once and re-read by Library ▸ Refresh Libraries.
  The mode picker, the library panel and the document profile read these.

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

## The document profile (phase 1)

`diagrammer.modes.profile.DocumentProfile` is what a document records, saved
as the top-level `"profile"` of a `.dgm` (format 2.6):

```json
"profile": {"mode": "circuits", "presentation": "paper",
            "libraries": ["CRYO_WIRING_6pt"], "show_other": false}
```

| Field | Meaning |
| ----- | ------- |
| `mode` | a mode `id`. An id this machine lacks is kept as written and behaves as Open |
| `presentation` | a presentation id of that mode; missing or unknown means its first |
| `libraries` | other modes' libraries this document borrows (shown below its own) |
| `show_other` | borrow every other mode's library, matching presentation only |

**What the panel shows** (`panel_libraries`): the presentation's own
libraries, then the shared ones (`shared: true`: flair, flowchart), then every
folder no manifest declares (the user's own), then the borrowed ones. Open
(`show_all_libraries: true`) shows everything in the user's own order. Other
modes are offered at the **matching presentation** (a Paper document borrows
Paper libraries; a mode with no presentation of that id offers all of its
own). Settings ▸ Library hides still apply on top, as the user's own filter.

**Documents mix modes freely.** A part from another mode is welcome on the
canvas; the profile says what the document mainly is, not what it may hold.
Presentation is document-wide.

**Changing it** is one undo step (`commands/profile_command.py`). Changing
the presentation of a twin-set mode also swaps every part with a twin, which
is what Routing ▸ Convert Diagram to Library does; that menu now changes the
presentation too when the document is in the library's mode.

**Wiring checks** (`wirecheck.scene.diagram_library`) take the weight from the
profile's presentation when it is a twin library, instead of the majority
of the parts. Open, or a mode without twins (Cryo wiring), falls back to the
majority guess.

**Files without a profile** (saved before 2.6, or by the headless API with no
mode set) get one inferred on load (`infer_profile`): the library holding the
most parts of any non-shared mode decides, every other mode library in use is
borrowed, and a file with no such parts is Open. The file is not marked
modified.

**New documents** use the last mode and presentation the user picked
(`new_document_profile` in settings; Circuits · Slides on a fresh install).
On a fresh install nothing is hidden under Settings ▸ Library any more, and on
the first run with profiles, mode libraries the user had hidden *whole* (the
old way to pick a weight) are shown again; folders hidden inside a library
stay hidden.

**Port kinds.** A port circle may carry `data-kind="kf25"`; it is parsed into
`PortDef.kind` and not used until phase 3.

## Fields

```yaml
id: circuits            # unique; a user manifest with this id replaces the shipped one
name: Circuits          # shown to the user (mode menu, File ▸ New in Mode)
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
   generic profile, with no lead-weight check, and the library panel treats
   it as one of the user's own folders (shown in every mode).
3. If it has twins, run `python -m diagrammer.svglint --twins
   src/diagrammer/components` and, for labels, `python tools/gen_labels.py`.
4. Update the literals in `tests/test_modes.py` if a phase-0 constant moved on
   purpose.

The design and the phases after this one are in the Claude Doc "Diagrammer
modes: design proposal".
