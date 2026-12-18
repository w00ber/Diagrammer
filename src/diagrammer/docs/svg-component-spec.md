# SVG Component Specification

This document defines the SVG structure required for Diagrammer components. Components are standard SVG files with specific named layers that Diagrammer uses for rendering, port detection, lead management, and stretchability.

## Units and Scaling

Diagrammer renders SVG components at **1:1 with the viewBox dimensions**. One viewBox unit equals one scene point (pt).

| Concept | Value |
|---------|-------|
| 1 viewBox unit | 1 pt (scene unit) |
| Default grid spacing | 20 pt |
| Default wire stroke width | 3 pt |
| Default corner radius | 8 pt |

**Artboard sizing in Illustrator:** Set your artboard to the exact size you want the component to appear in the diagram. The artboard dimensions become the SVG `viewBox`, which defines the component's display size. There is no automatic scaling.

> ⚠️ **Export with "Use Artboards" — the `viewBox` must equal the artboard, not the artwork.**
>
> When you **Save As / Export → SVG**, make sure the **Use Artboards** option is checked (Export → Export As… → SVG shows it directly; it scopes the `viewBox` to the active artboard). Without it — and this became the *default behaviour in some Illustrator 30.6+ builds* — the exporter sizes the `viewBox` to the **bounding box of all artwork** instead of the artboard. Two things routinely sit *outside* the artboard and then inflate that box:
>
> - **Guide/grid layers** drawn past the artboard edges (e.g. a 120-wide alignment grid around a 40-wide component).
> - **Edge ports:** a `port` circle centred on an edge (`cx=0`, `cy=0`, …) extends half its radius past the artboard, and edge artwork extends half a stroke width past it.
>
> The exporter also **re-bases** coordinates so nothing is negative, shifting the whole component inward. The symptoms:
>
> - The component renders with a **much larger bounding box** than the artboard would suggest.
> - **Ports no longer land on the `viewBox` edges**, so edge/approach detection (2 pt tolerance) fails and wires attach from the wrong direction.
> - **Stretch misbehaves** — the break line and ports are in the wrong place relative to the inflated frame.
>
> **How to catch it:** after export, confirm the `viewBox` numbers equal your artboard size. If the width/height are larger (often by the port radius, ~3 pt per edge, or by a whole guide grid), re-export with **Use Artboards** on. The generator comment near the top of the SVG records the Illustrator version, which helps when a tool upgrade silently changes the default.

**Anything outside the `viewBox` is clipped.** Every render path — the canvas,
the library thumbnails, every export — goes through
`QSvgRenderer.render(painter, rect)`, which clips to that rect. So a stroke that
overhangs the frame is cut off at it rather than drawn. This matters most at the
edges, where ports live: a 2 pt lead ending exactly on the frame with a *round*
cap has 1 pt of cap outside the frame, and that pt is never drawn. The symbol
looks the same with `butt` caps, which is why the cap fix appears to do nothing
on those ends — the difference was already being clipped away. Leads meeting the
body *inside* the frame are where the cap actually shows.

**Nest freely inside a layer.** `<g id="leads"><g><path/></g></g>` is read the
same as a flat one: lead shortening walks the whole subtree. Illustrator nests
its own groups and 14 shipped components rely on this.

**Grid alignment tip:** Design port positions at multiples of the grid spacing (20 pt) for clean alignment. For example, place ports at x=0, x=20, x=40, x=60, x=80, x=100, and y values at multiples of 20.

## SVG Root Element

```xml
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}">
```

- The `viewBox` defines the component's coordinate space and display size.
- Do **not** nest all content inside a single wrapper `<g>` (e.g., no `<g id="Layer_1">`). All named layers should be direct children of `<svg>`.

**Illustrator note:** By default, Illustrator wraps all content in a `<g id="Layer_1">`. To avoid this, either:
- Manually edit the exported SVG to move groups to the root level, or
- Use multiple top-level layers in Illustrator named `artwork`, `ports`, `leads`, etc.

## Layer Hierarchy

All layers are `<g>` elements with specific `id` attributes, placed as **direct children of the `<svg>` root**:

```xml
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 60">
  <defs>...</defs>

  <g id="artwork">    <!-- visible component body (always rendered) -->
    ...
  </g>

  <g id="leads">      <!-- connection lead lines (shortened at render time) -->
    ...
  </g>
  <!-- Or, for stretchable components, split leads by direction
       (preferred — each group rides as a unit with its port): -->
  <!-- <g id="leads-left">...</g> <g id="leads-right">...</g>      -->
  <!-- <g id="leads-top">...</g>  <g id="leads-bottom">...</g>     -->

  <g id="ports">      <!-- port markers (hidden, parsed for positions) -->
    ...
  </g>

  <g id="labels">     <!-- label placeholders (hidden, parsed for positions) -->
    ...
  </g>

  <g id="stretch">    <!-- stretch axis definitions (hidden, parsed) -->
    ...
  </g>

  <metadata>           <!-- optional component metadata -->
    ...
  </metadata>
</svg>
```

### Rendering behavior

| Layer | Rendered? | Purpose |
|-------|-----------|---------|
| `artwork` | Yes | The main visual body of the component |
| `leads` | Yes (modified) | Lead/stem lines connecting the body to ports. Shortened at render time to accommodate wire corner rounding. Per-coordinate stretch shifting. |
| `leads-left` / `leads-right` / `leads-top` / `leads-bottom` | Yes (modified) | Same as `leads` but tagged by direction. Each group translates as a single unit when stretched (preferred for stretchable components). |
| `ports` | No (hidden) | Defines connection port positions |
| `labels` | No (hidden) | Defines label placeholder positions |
| `stretch` | No (hidden) | Optional explicit stretch break axes. When absent, axes are inferred from `tile` and direction-tagged leads. |
| `tile` | Yes (cloned) | Tile unit for repeating stretch (inside artwork) |
| `upright` | Yes (compensated) | Baked lettering that stays readable when the component is flipped or rotated. Top level, **after** `leads` — see below |
| `decorative` | No (hidden) | Marks component as freely resizable |
| `snap` | No (hidden) | Defines grid snap anchor point |

Diagrammer sets `display="none"` on `ports`, `labels`, `stretch`, `snap`, and `decorative` layers before rendering. The `artwork` and `leads` layers are always rendered, but `leads` elements may be modified (shortened) based on connected wire properties.

**Leads paint beneath the artwork.** Write `leads` after `artwork` as usual;
at render time every top-level lead group is moved to just before `artwork`,
so a lead's butt end tucks under the outline stroke it meets instead of
covering half of it. That matters because a lead is drawn in the colour of
the wire attached to it: a grey pipe on a black valve must not repaint the
valve's outline grey. A lead meant to be *seen* crossing the body, like a
coax centre pin in front of its white end face, opts out with
`data-stack="over"` on its lead group (`CPL_COAX_*` do this for
`leads-right`). The wire on a part is likewise stacked beneath the part.

![Layer anatomy: exploded view showing artwork, leads, ports, and labels layers separated vertically with rendering status annotations](fig-layer-anatomy.svg)

## Layer Details

### `artwork` — Component Body

Contains the main visual elements of the component (coil windings, capacitor plates, resistor zigzag, logic gate shape, etc.). This is everything **except** the straight lead/stem lines that connect the body to the ports.

```xml
<g id="artwork">
  <!-- Resistor zigzag -->
  <path d="M21.9,20 l4.7-10.9 9.4,21.9 ..." stroke="#000" stroke-width="3" fill="none"/>
</g>
```

### `leads` — Connection Leads

Contains the straight line segments that connect the component body to the port positions. These are the "stems" or "wires" that extend from the component body to the connection points.

**Why a separate layer?** When a wire connects to a port with corner rounding enabled, Diagrammer shortens the lead line to accommodate the rounded corner. The wire's rounded transition replaces the end of the lead, creating a seamless visual junction.

![Lead shortening: comparison showing sharp corner without shortening vs seamless rounded junction with lead shortened by corner radius](fig-lead-shortening.svg)

```xml
<g id="leads">
  <!-- Left lead: horizontal line from port (x=0) to body (x=22) -->
  <path d="M0,29.6 H22.2" stroke="#000" stroke-width="3"
        stroke-linecap="butt" fill="none"/>

  <!-- Right lead: horizontal line from body (x=76) to port (x=98) -->
  <path d="M76.2,29.6 H98.4" stroke="#000" stroke-width="3"
        stroke-linecap="butt" fill="none"/>
</g>
```

**If no `leads` layer exists:** The component renders entirely from `artwork` with no automatic lead shortening. Wires connect directly to ports with whatever corner style the routing produces. This is fine for components without straight lead stems, or when seamless rounded junctions aren't needed.

**Lead requirements (when using the `leads` layer):**
- Use the host library's lead weight so wires join without a step in thickness —
  3 pt matches the default wire width, but see
  [Line weight is a property of the library](#line-weight-is-a-property-of-the-library).
- Use `stroke-linecap="butt"` so the lead ends flush at its port; `round`
  and `square` overhang by half the stroke width (see Style Guidelines).
- Each lead should be a simple straight line (horizontal or vertical) from the component body to a port position.
- The lead's endpoint must coincide with the corresponding port's position.

#### Direction-tagged leads (preferred for stretchable components)

Instead of one `leads` group, split leads by the port they serve:

| Group ID       | Behavior under stretch                                       |
| -------------- | ------------------------------------------------------------ |
| `leads-left`   | Stays anchored to the left edge — does not move              |
| `leads-right`  | Translates by the horizontal stretch amount as a single unit |
| `leads-top`    | Stays anchored to the top edge — does not move               |
| `leads-bottom` | Translates by the vertical stretch amount as a single unit   |

Why prefer this over the legacy `leads` group? With direction-tagged groups Diagrammer applies a single `transform="translate(dx,0)"` (or `translate(0,dy)`) to the whole group, so every path, polygon, and shape inside rides together — its intent is unambiguous. The legacy `leads` group (and `artwork`) is shifted **per coordinate**. Diagrammer normalizes each path to absolute coordinates before shifting, so an Adobe-exported path (one absolute moveto + relative segments) is handled correctly rather than sliding apart — but the *per-coordinate* rule still has to infer, from the geometry alone, whether a subpath should stretch across the break or ride past it as a unit. Direction-tagged groups state that intent explicitly, so reach for them whenever a lead's role could be ambiguous.

```xml
<g id="leads-left">
  <!-- Left-side leads stay put when the component stretches horizontally -->
  <path d="M0,10 H17" stroke="#000" stroke-width="3"
        stroke-linecap="butt" fill="none"/>
</g>

<g id="leads-right">
  <!-- Right-side leads + arrowhead translate together with the right port -->
  <path d="M27,10 c…"
        stroke="#000" stroke-width="3" stroke-linecap="butt" fill="none"/>
  <polygon points="53,12 60,10 53,8" fill="#000"/>
</g>
```

You can mix direction-tagged groups with a legacy `leads` group; the legacy group still uses per-coordinate shifting. Direction-tagged groups also receive lead shortening, style overrides, and id/class prefixing on compound export — no other authoring changes required.

![Direction-tagged leads: before/after stretch comparison showing leads-right group translating as a single unit, with side-by-side illustration of the legacy `leads` group's coordinate-rounding failure mode where a lead path detaches from its arrowhead](fig-direction-tagged-leads.svg)

**Avoiding visible "comb teeth" on smooth strokes.** When a path is built from many short cubic-Bézier segments (typical of Adobe-Illustrator wave / oscillator artwork), each segment-to-segment join with the SVG default `stroke-linejoin: miter` produces a small spike. Across dozens of segments these spikes look like a regular jagged pattern. Set `stroke-linejoin: round` on the relevant CSS class (or attribute) to absorb those joins:

```css
.st1 {
  stroke: #0e72ba;
  stroke-linecap: butt;
  stroke-linejoin: round;   /* avoids miter-spike artifacts */
  stroke-width: 1.7px;
}
```

**Adobe Illustrator export precision.** When you author or paste a smooth path in Illustrator and then **Save As → SVG**, the export's *Decimal Places* setting controls how aggressively coordinates are rounded. The default is **1**, which is far too coarse for typical component viewBoxes — a control point at `(17.4523, 13.9217)` rounds to `(17.5, 13.9)`, and across a smooth multi-segment cubic those rounding errors break G1 continuity at the joints, producing visibly kinked curves. (You can spot this by reopening the saved SVG in Illustrator: the curves there will look just as jagged as in Diagrammer — the precision is already lost in the file.)

In the **SVG Options** dialog, expand **More Options** and set:

- **Decimal Places: 3** (or **4** if your viewBox is unusually small).
- **CSS Properties: Style Elements** — emits a single `<style>` block with `.st0`/`.st1`/… class rules, matching the convention of the bundled components. ("Style Attributes" inlines `style="…"` on every element, which works but defeats the per-class style-override system Diagrammer uses.)

A complementary practice: author at a **larger working viewBox** (e.g., `0 0 600 200` instead of `0 0 60 20`). Adobe's interactive tools are less twitchy at larger scales, and any residual rounding error becomes proportionally smaller. The on-canvas rendered size in Diagrammer is unaffected — viewBox sets the internal coordinate system, not the placed size.

Don't open and re-save an already-degraded SVG to "fix" it — each Save round-trip compounds the precision loss. If a component looks wrong, re-export from the original Illustrator source with higher Decimal Places.

### `ports` — Connection Ports

Defines where wires can connect to the component. Each port is a `<circle>` element with a specific `id` format.

```xml
<g id="ports">
  <circle id="port:left"   cx="0"    cy="29.6" r="3"/>
  <circle id="port:right"  cx="98.4" cy="29.6" r="3"/>
  <circle id="port:top"    cx="50"   cy="0"    r="3"/>
  <circle id="port:bottom" cx="50"   cy="60"   r="3"/>
</g>
```

**Port naming:** `id="port:{name}"` where `{name}` is a descriptive identifier (e.g., `left`, `right`, `top`, `bottom`, `in`, `out`, `gate`, `drain`, `source`).

A directional name (`left`, `right`, `top`, `bottom`, optionally followed by digits such as `left1`) must name the viewBox edge the port actually sits on, as the app infers it below. Spell out `bottom`, not `bot`. Several ports on one edge take a suffix (`left1`, `left2`) or a non-directional name (XFORMER1 uses `top_left` / `bottom_right`, which are not judged). The validator's `port-name-wrong-side` warning enforces this, and the Component Inspector offers a rename. Routing never reads names, but a person in the Properties panel and the headless API (which wires by name) do. Renaming a port does not break saved diagrams: on load, a wire binds to the library port at the position the saved copy had, not by name alone.

**Port positioning:** The `cx`/`cy` attributes define the exact connection point in viewBox coordinates. Place ports at the ends of lead lines, typically on the viewBox edges.

**Approach direction:** Diagrammer auto-detects the port's lead direction based on its position relative to the viewBox edges:

| Port position | Detected approach direction |
|--------------|---------------------------|
| `cx` near 0 (left edge) | Wire approaches from left |
| `cx` near viewBox width (right edge) | Wire approaches from right |
| `cy` near 0 (top edge) | Wire approaches from top |
| `cy` near viewBox height (bottom edge) | Wire approaches from bottom |
| Interior position | No preferred direction |

Edge detection tolerance: 2 pt from the viewBox edge.

**Stating the direction** (`data-approach`). A port that is not on an edge,
or one whose side is not the edge it is nearest, says its direction outright
on its circle: `n`, `ne`, `e`, `se`, `s`, `sw`, `w`, `nw` (or `up`, `down`,
`left`, `right`), the way the lead points and a wire leaves, y down. The
port on a flowchart parallelogram's slanted side is `w`; the diagonal ports
round a graph node are `ne` and so on. It matters most for curved wires,
which leave a port along this direction; an interior port without one gives
a curve nothing to leave along, so it starts straight at its far end. An
unknown value is the `port-bad-approach` error, and a port with a valid one
is not reported as `port-off-edge`.

```xml
<circle id="port:left" cx="10" cy="30" r="3" data-approach="w"/>
```

![Port direction detection: viewBox with edge ports showing approach arrows, interior port with no preferred direction, and 2pt tolerance zones highlighted](fig-port-direction.svg)

**Recommendation:** Always define at least one port, even for simple shapes. Ports control snap-to-grid alignment and connection behavior.

#### Port kinds (optional)

A port may say what attaches there with `data-kind` on its circle: a flange,
a fitting, a connector.

```xml
<circle id="port:inlet" data-kind="kf25" cx="0" cy="40" r="3"/>
```

The kind id means nothing on its own. The **mode** the part's library belongs
to declares it under `port_kinds` in its manifest (`docs/modes.md`): its
display name, the wire style a wire drawn from such a port starts with (a
pumping line, a gas line), and the other kinds it mates with without an
adapter. A kind always mates with itself.

- Use a kind only where it is real information a wire must respect: flange
  type and size in a vacuum diagram, a fitting in plumbing. Circuit parts do
  not need one: their leads already decide the wire.
- A kind is read in the part's own mode, so the same id can mean different
  things in two modes. Spell ids in lower case without spaces (`kf25`,
  `cf275`, `npt_half`).
- An id the library's mode does not declare is a `port-kind-unknown`
  warning: the app reads it, but it starts no style and mates only with the
  identical id, so a typo silently turns it off.
- Twins carry the same kind on each port (`twin-port-kinds`, an error).
- Wiring two kinds that do not mate is allowed and draws the wire; the
  wiring checks report it as a warning (`port-kinds-differ`), which the user
  may keep.

### `labels` — Optional Labels

> **Status: implemented.** Every PAPER_2pt / SLIDES_3pt twin except the
> grounds and `cross_over` has slots, generated by `tools/gen_labels.py`
> (never hand-edit them there: twins must declare the same slots, or Convert
> to Library drops labels, and `svglint --twins` checks it). The flowchart
> shapes have a `title` slot. CRYO_WIRING_6pt has none yet. Issue #56.

A label is a piece of editable text the *user* may switch on for a placed part:
a designator such as `R`, a value such as `50 Ω`, a short note. Labels are
optional and **off by default**. That is the difference from `upright`
lettering, which is part of the drawing and always shows.

```xml
<g id="labels">
  <text id="label:name"  class="lbl" x="50" y="-6"  data-dir="up">R</text>
  <text id="label:value" class="lbl" x="50" y="26"  data-dir="down">50 Ω</text>
</g>
```

Each `<text>` child is one **slot**:

| Declares | How | Notes |
| -------- | --- | ----- |
| Slot name | `id="label:{name}"` | Use `name` (designator), `value`, or `note` where they fit, so the app, the MCP server and wirecheck can rely on them. Other names are allowed. |
| Anchor | `x`, `y` | In viewBox coordinates, like a port. |
| Default text | element text content | What the label reads when the user first turns it on. May contain `$…$` math. Empty is allowed. |
| Growth direction | `data-dir` = `up` / `down` / `left` / `right` / `center` | Which way the text extends from the anchor. Default `center`. See *Rotation* below. |
| Style | `class` from the file's `<style>` | Size and weight come from the library, so a SLIDES label is larger than a PAPER one. Font family defaults to the app settings. |
| Math font | `data-math-font` = `cm` / `stix` / `stixsans` / `dejavusans` | Optional. The font set for `$…$` in this slot, for a library whose look depends on it (Computer Modern's round italic *v* against STIX's pointed one). It wins over Settings ▸ Math font. Omit it to follow that setting. |
| Stretch rule | `data-stretch` = `follow` / `center` | `follow` (default): the anchor moves by the same break-line rule as a port. `center`: the anchor tracks the middle of the stretched body, for a centred title on a flowchart box or a tiled inductor. |

The layer stays hidden when the SVG renders; the app draws labels itself as
live text so they can be edited and dragged.

**Per instance** the `.dgm` stores, for each slot the user has touched: whether
it is shown, its text, and an optional drag offset. The offset is kept in the
part's *local* frame, so a nudged label still travels with the part when it is
rotated or flipped. Every change is an undo command.

**User interaction**

- Show or hide a slot from the part's context menu or the properties panel.
- Edit the text in the properties panel, or by double-clicking the label on
  the canvas.
- Drag a label away from its default position; *Reset label position* puts it
  back.
- A document-wide toggle hides every label without forgetting which ones were
  on.
- A per-label *Knockout* toggle (off by default) paints a box in the canvas
  background colour behind the text, so a wire routed through the label is cut
  cleanly instead of striking through it.

**Rotation.** The *Component labels on a rotated part* setting picks one of
three behaviours. In the default, *lean*, a label is compensated the way
`upright` glyphs are for mirroring and quarter turns, but keeps whatever is
left of the part's tilt (within ±45°): its anchor follows the part, the text
leans with a slanted part and never reads upside down, and the growth direction
rotates with the part. A label that grows `right` of a vertical resistor grows
`down` once the resistor is laid horizontal, so it is never stranded off to one
side. *Always horizontal* is the same with no lean. *Turn and mirror* rotates
and mirrors the label rigidly with the part.

**No auto-numbering.** `name` carries whatever default the author wrote; the
app does not number designators (`R1`, `R2`, …). That may come later.

### `stretch` — Stretch Axes (optional override)

Defines break lines for stretchable components. A break line indicates where the component can be stretched along a particular axis.

```xml
<g id="stretch">
  <!-- Vertical break line at X=60: component stretches horizontally -->
  <line id="stretch:v" x1="60" y1="0" x2="60" y2="20"/>

  <!-- Horizontal break line at Y=30: component stretches vertically -->
  <line id="stretch:h" x1="0" y1="30" x2="100" y2="30"/>
</g>
```

#### When you can omit the stretch layer

For each axis, Diagrammer infers stretchability from the new layer convention if no `<g id="stretch">` declaration exists for that axis:

1. **Repeat stretch** is inferred from a `<g id="tile">` group inside `<g id="artwork">`. The tile element's bbox along the stretch axis (X for horizontal, Y for vertical) becomes the repeat region. The axis is chosen by which direction-tagged lead groups are present (`leads-left`/`leads-right` → horizontal, `leads-top`/`leads-bottom` → vertical). With no directional leads at all, a tile is assumed to be horizontal.
2. **Anchored gap stretch** is inferred from direction-tagged lead groups when no tile is present. The break line sits between the inner edges of the two groups (`leads-left.right` ↔ `leads-right.left`, or top/bottom equivalents) so the moving lead group translates while everything else stays put.
3. The **explicit stretch layer takes precedence per-axis**: if you declare `stretch:v` but not `stretch:h`, Diagrammer uses your X-axis declaration and infers Y from the layer convention.

When to keep an explicit `<g id="stretch">`:

- Your tile element extends visually past its repeat region (e.g., overlapping rounded caps), so the bbox-based inference would be too wide. Declare `stretch:v1`/`v2` precisely.
- You want gap stretch on a component with no direction-tagged leads (legacy `<g id="leads">` only).
- Your component has artwork past the tile region that should stay anchored differently than what the inferred break line would do.

**Gap stretch (single break line):**
- A vertical break line (`stretch:v`) at X=B means: everything with X > B shifts right when the component is stretched horizontally.
- A horizontal break line (`stretch:h`) at Y=B means: everything with Y > B shifts down when stretched vertically.
- SVG element coordinates beyond the break line are modified at render time.
- Port positions beyond the break also shift accordingly.
- The SVG content at the break line is extended to fill the gap (vector stretch, not raster).

> **Tip:** Direction-tagged lead groups (`leads-right`, `leads-bottom`) translate as a unit by the stretch amount, regardless of where their inner coordinates fall relative to the break — the clearest option when a lead should ride past the break intact. The break line still applies per-coordinate to the legacy `leads` group and to `artwork`; Diagrammer normalizes those paths to absolute coordinates first, so Adobe-style `M` + relative-curves authoring is handled correctly (a subpath that straddles the break stretches; one lying entirely past it translates as a unit). Direction-tagged groups are still preferable when you want that intent stated explicitly rather than inferred.

**Repeating stretch (two break lines):**

Defines a tile region between two break lines. When stretched, the content between the breaks is repeated (tiled) to fill the new length. Content outside the region stays intact; content beyond the second break shifts.

```xml
<g id="stretch">
  <!-- Horizontal repeating: tile content between X=20 and X=40 -->
  <line id="stretch:v1" x1="20" y1="0" x2="20" y2="20"/>
  <line id="stretch:v2" x1="40" y1="0" x2="40" y2="20"/>

  <!-- Vertical repeating: tile content between Y=10 and Y=30 -->
  <line id="stretch:h1" x1="0" y1="10" x2="100" y2="10"/>
  <line id="stretch:h2" x1="0" y1="30" x2="100" y2="30"/>
</g>
```

- The stretch amount snaps to integer multiples of the tile width (break2 - break1)

**Stretch steps and centred ports (optional).** `data-step="40"` on a
gap-stretch line (`stretch:v` or `stretch:h`) makes that axis stretch only in
whole multiples of 40. A port circle with `data-stretch="center"` that lies
*on* a gap break line moves by half the stretch along that axis, so it stays
in the middle of the stretched body (the apex of a domed vessel); along the
other axis it follows as usual. A step of twice the grid keeps such a port on
the grid. The JOETEK vessels use both.
- **Design tip:** Make the tile width an integer multiple of the grid spacing (20pt) so ports still align to the grid after stretching
- Elements beyond the second break line shift by the total growth amount
- **Tile content must be in a `<g id="tile">` group** within the artwork layer. Only this group is cloned and repeated. If no tile group is found, the entire artwork is cloned with clipPath clipping (less reliable).

```xml
<g id="artwork">
  <!-- Left end cap (not repeated) -->
  <path d="..."/>

  <!-- Tile unit: this group is cloned and repeated -->
  <g id="tile">
    <path d="..."/>  <!-- one period of the repeating pattern -->
  </g>

  <!-- Right end cap (not repeated, shifts right) -->
  <path d="..."/>
</g>
```

**Important:** The tile group should contain ONLY the geometry between the two break lines. Paths should not extend beyond the break boundaries.

![Stretch mechanics: gap stretch vs repeating stretch, showing before and after states with break lines, gap fill regions, and cloned tiles](fig-stretch-mechanics.svg)

### `upright` — Lettering That Stays Readable

A component's transform is `translate(c) * scale(flip) * rotate(angle) *
translate(-c)`, applied to everything the item draws. Lettering baked into
`artwork` therefore comes out mirrored on a flipped part and lying on its side
on a rotated one.

Put such lettering in a `<g id="upright">` at the **top level, after `leads`**,
and give each child a `data-anchor="x,y"` — the point it should stay pinned to:

```xml
<g id="artwork">
  <circle class="st1" cx="60" cy="60" r="24"/>
</g>
<g id="leads">
  <path class="st1" d="M60,0v36"/>
</g>
<g id="upright">
  <path class="st3" data-anchor="18,54" transform="translate(10.3,54) scale(1,-1)"
        d="M4.5,4.3 …"/>
</g>
```

At render time `ComponentItem._apply_upright` prepends
`translate(p) * M⁻¹ * translate(-p)` to each child, where `M` is the linear part
of the item transform. That cancels the rotation and the mirroring for the glyph
while leaving its anchor wherever the item transform puts it — so the text stays
readable *and* still travels with the port it names. Compensation is per child,
not per group, which is what makes a label follow its own port under rotation.

The placement is not a style preference. SVG paints in document order, and
the leads now paint beneath `artwork` (see *Leads paint beneath the artwork*),
so a top-level `upright` after `leads` is the one place that paints after
every stroke of the part. `_apply_upright` walks the whole document for
`<g id="upright">`, so a group nested inside `artwork` still gets its
compensation, but any artwork written after it paints over it.

**Two things keep a label clear of the wiring**, and they solve different halves
of the problem:

- *Clearance* handles the component's own leads. Size the perpendicular offset
  by the glyph's largest reach from its anchor, not its height: the label stays
  upright while its offset vector rotates, so after a quarter turn the glyph
  presents a different edge to the lead. `"LO"` is nearly twice as wide as it is
  tall, and a flat offset that suits `"I"` leaves it overlapping.
- *A white knockout box* handles everything else. A wire the user routes past
  the part can cross a label wherever it is placed, so put a white `<rect>`
  covering the glyph's bounding box underneath it.

  Make it a rectangle, **not** a white-stroked copy of the glyph. A stroked halo
  follows the letterforms, so a wire grazing its edge comes away scalloped and
  reads as a damaged conductor; a rectangle either cuts the wire cleanly or
  leaves it alone. Get the clearance right as well, or the knockout will punch a
  gap in the component's own lead.

This is for lettering that is part of the drawing, so it always shows. The
`labels` layer is the optional counterpart the user switches on per part. The
plan is for `upright` lettering to become editable too (override the text on
one instance) while staying always on; see issue #56.

> The `_LBL` filter components predate this and bake their lettering directly
> into `artwork`, so they still mirror when flipped. Moving them into an
> `upright` group is a drop-in fix whenever they are next touched.

### `decorative` — Decorative Component Marker

An empty `<g id="decorative"/>` element marks the component as **decorative** — freely resizable in both width and height with no ports or leads. These are intended for visual elements like borders, shaded regions, title blocks, and other non-electrical decorations.

```xml
<g id="decorative"/>
```

Decorative components:

- Show resize handles on all 4 edges when selected (like shape items)
- Scale the entire SVG to fit the current size (no break-line stretching)
- Have no ports, leads, or connection behavior
- Can define a **snap point** for grid alignment (see below)

**Auto-detection:** A component is also treated as decorative if it has no ports and has a snap point defined (even without the explicit `<g id="decorative"/>` marker).

### `snap` — Snap Anchor Point

Defines a single point used for grid snapping when the component is dragged. Most useful for decorative components that have no ports.

```xml
<g id="snap">
  <circle cx="0" cy="0" r="2"/>
</g>
```

The `cx`/`cy` attributes define the snap anchor in viewBox coordinates. Common choices:

- `(0, 0)` — top-left corner (useful for shaded regions placed behind circuits)
- `(width/2, height/2)` — center (default behavior for regular components)

If no snap layer is defined, the component center is used for grid snapping.

### `metadata` — Component Properties

Optional metadata for component behavior.

```xml
<metadata>
  <component
    stretch-h="true"
    stretch-v="false"
    min-width="60"
    min-height="20"/>
</metadata>
```

| Attribute | Type | Description |
|-----------|------|-------------|
| `stretch-h` | boolean | Can be stretched horizontally |
| `stretch-v` | boolean | Can be stretched vertically |
| `min-width` | number | Minimum width when stretched (pt) |
| `min-height` | number | Minimum height when stretched (pt) |

### `<title>` / `<desc>` — What the Part Is, in Words

Optional direct children of the root `<svg>`. Their text is the part's
description: the headless API and the MCP server search it alongside the key,
so a caller asking for what a part *is* ("wavy arrow", "shaded region") finds
it without guessing the file name. Nothing on the canvas reads it.

```xml
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 40">
  <desc>Photon: wavy (sinusoidal) arrow, blue. A propagating signal or wave packet.</desc>
  ...
```

Write the words someone would search for, not a restatement of the name. A
`<title>` that is only the file name (Illustrator writes `COAX1_FAT.svg`) is
ignored. Put the text in `<desc>`, not `<metadata>`: the
`strip-editor-metadata` fix removes whole `<metadata>` blocks.

## Style Guidelines

### Stroke widths
- **Lead lines:** match the host library's lead weight — see
  [Line weight is a property of the library](#line-weight-is-a-property-of-the-library)
  below. 3 pt is the default wire width and the right answer for a standalone
  component, but a part dropped into `PAPER_2pt` must use 2 pt or its wires will
  step in thickness at the port.
- **Component body:** not standardised — see
  [Body weight is per-family](#body-weight-is-per-family).

### Stroke caps and joins
- **Caps:** `stroke-linecap: butt` — a flush end. Both `round` and `square`
  overhang the endpoint by half the stroke width, and that overhang shows:
  it pokes out past a tee-junction line join, and past the body outline
  wherever an interior line runs up to it.
- **Joins:** `stroke-linejoin: round`.

> **Butt caps change how you draw a multi-segment run.** A right-angled branch
> drawn as separate `<line>` elements relied on round caps to fill its corners;
> with butt caps each corner notches by a quarter of the stroke width. Draw the
> whole run as one `<path>` (`M … H … V … H …`) so the corners are *joins*
> rather than free ends. `tools/gen_splitters.py`'s square cascade does this.

Much of the existing library still declares `stroke-linecap: round` (127 of 229
files; the other 102 declare nothing and so already get `butt`). New components
should use `butt`; the older files are worth converting whenever they are next
touched.

### Colors
- Default: `#000` (black) for strokes
- Components may use custom colors; lead lines should match the wire color for seamless joins (default `#000`)

### Fill
- Most electrical components: `fill: none` (transparent)
- Flowchart shapes: `fill: white` or light colors for solid backgrounds

### No stray anchor points

Illustrator leaves a path behind wherever an anchor point outlived the shape
it belonged to:

```xml
<path class="st0" d="M40.1,24.1"/>   <!-- a moveto and nothing else -->
```

A `d` with no drawing command (`L H V C S Q T A`) has no geometry. On the
canvas it is invisible or a sub-pixel speck, so it is easy to miss — but it
survives into every SVG export and clipboard paste, where a vector editor
shows it as a stray anchor point on the pasted object.

The app strips these when it loads a component
(`ComponentItem._strip_degenerate_paths`), so a stray point will not reach an
export even from a custom library folder. Keep them out of the files anyway:
`python scripts/strip_stray_anchor_points.py --dry-run` reports them, and
`tests/test_stray_anchor_points.py` fails if one is committed.

## House Conventions (the shipped libraries)

Everything above is the contract the *application* enforces: get it wrong and
ports go undetected or leads fail to shorten. This section is different — it is
what the bundled libraries happen to agree on. A part that ignores it looks
wrong sitting next to its neighbours.

Some of it is now *checked* rather than merely written down, but only the parts
with a mechanical consequence, and against the host library's own profile rather
than a constant. The profiles are declared in the mode manifests
(`src/diagrammer/modes/*.yaml`, read by `svglint/profiles.py`), with values
measured from the shipped artwork. Lead weight is checked because the attached wire takes
its width from it. Grid conformance and body weight are deliberately **not**:
97 of 208 shipped files miss the 20 pt grid and most do so by design, and body
weight is inconsistent per family on purpose (see below), so any threshold
would be wrong.

What *is* checked is grid **drift**, which is narrower: a port within 1 pt of
a 5 pt line but not on it (59.7 for 60, 30.1 for 30) is an editor slip, not a
design, and `port-off-grid` warns about it. `lead-endpoint-near-port` warns
about a lead that ends near its port but not on it (inside the app's 2 pt
match, so it is shortened, but the joint shows a gap or jog). Both offer
geometry-moving fixes in the Component Inspector, never as a bulk fix: when
every port drifted the same way the whole symbol is moved, otherwise each port
moves with the leads that end on it. Review them in Overlay mode before
saving. Run the checks with:

```bash
python -m diagrammer.svglint src/diagrammer/components
```

or, in the app, Library ▸ Validate Component Libraries. The Component Inspector
(⌘I) shows one part on a grid with its findings marked, which is the right tool
for the positional questions no check can settle.

### Line weight is a property of the library

The same component is shipped once per library at a different line weight, so a
diagram drawn for a paper and the same diagram drawn for slides both read
correctly at their final size. **A new part belongs in every library it is
relevant to, drawn at that library's weight** — not in one library only.

| Library | Lead weight | Intended for |
| ------- | ----------- | ------------ |
| `PAPER_2pt` | 2 px | figures in papers |
| `SLIDES_3pt` | 3 px | presentation slides |
| `CRYO_WIRING_6pt` | 6 px | Circuits · Lab: large-format fridge and lab wiring diagrams |
| `JOETEK_2pt` | 2 px (outline 1.5) | vacuum diagrams in papers |
| `JOETEK_3pt` | 3 px (outline 2) | vacuum diagrams on slides |
| `PLUMBING_2pt` | 2 px (outline 1.5) | plumbing plans in papers |
| `PLUMBING_3pt` | 3 px (outline 2) | plumbing plans on slides |
| `HVAC_2pt` | 2 px pipe, 4 px duct (outline 1.5) | HVAC schematics in papers |
| `HVAC_3pt` | 3 px pipe, 6 px duct (outline 2) | HVAC schematics on slides |
| `ELECTRICAL_2pt` | 2 px (outline 1.5) | house circuit maps in papers |
| `ELECTRICAL_3pt` | 3 px (outline 2) | house circuit maps on slides |
| `FLAIR` | n/a | illustrative/decorative parts, no fixed weight |
| `flowchart` | n/a | flowchart shapes, no leads |

The table mirrors the **mode manifests** in `src/diagrammer/modes/`, which are
the source of truth for each library's lead weight, grid, corner radius and
label defaults, and for which libraries are twins. A *mode* is a drawing
domain (Circuits, Vacuum); its *presentations* (Paper, Slides, Lab) are its
libraries. A new library folder must be declared in a manifest, or it is
validated against the generic profile with no lead-weight check. The field
reference is `docs/modes.md` in the repository.

The lead weight is the one that must be exact. Each port's lead width and
colour are read from the CSS when the part loads (`PortDef.lead_width` /
`lead_color`, served by `lead_style_at` in `commands/connect_command.py`), and
a new wire takes them, so a mismatch shows up as a visible step in thickness at
the port. Regularize Wiring and Routing ▸ Check Wiring report the steps that
remain.

### Twins across PAPER_2pt and SLIDES_3pt

A part in `PAPER_2pt` and the same part in `SLIDES_3pt` are **twins**: the
same drawing at the other weight. Convert to Library (issue #47) swaps a placed
part for its twin and moves its wires across, so twins must agree on everything
a wire attaches to:

- **The same file name**, at the same path under the library root. A name that
  is unique in the other library is still found when folders have drifted, but
  do not add new drift.
- **The same port names.** A wire is re-attached by port name; a port that is
  `top` in one twin and `RF` in the other leaves the wire with nowhere to go,
  and the swap is refused for that part.
- **The same port positions**, so a swap moves no wire. Only the line weights
  differ.
- **The same port kinds** (`data-kind`), if any, on each port.

Each twin is still valid on its own, so the per-file checks cannot catch a
twin that drifts; checking the pair is a cross-library job:
`python -m diagrammer.svglint --twins src/diagrammer/components` reports
differing port names or positions as errors and a part with no twin as info,
and the pre-commit hook runs it whenever a file in either library is staged. When adding or
renaming a port in one library, do the same in the other in the same change.
Renaming a port on a shipped part also needs an entry in `RENAMED_PORTS`
(`io/serializer.py`): a saved diagram that embeds the part's SVG is rebound by
position anyway, but one without the embed reconnects by name and would lose
its wires.
Which libraries are twins is declared, not inferred: the presentations of a
mode with more than one (Circuits: Paper and Slides). `CRYO_WIRING_6pt` is
Circuits' third presentation, **Lab (6 pt)**, marked `twin: false`: it shares
no parts with the other two and has no twins. New fridge and lab-wiring
libraries are designed at 6 px and join the Lab presentation.

### The vacuum library (JOETEK)

`JOETEK_2pt` / `JOETEK_3pt` are the Vacuum mode's twins, generated by
`tools/gen_joetek.py` from Joe's 2005 symbols. Edit the generator, not the
files. Their conventions differ from the circuit libraries on purpose:

- **Pipe heavier than outline.** Leads (pipes) are 2 / 3 px; bodies are
  1.5 / 2 px; the gate valve's bar 3.5 / 5 px; actuator stems, squares and
  fine glyph strokes three quarters of the outline.
- **Pumps** are a circle (r = 22.2) with an inscribed trapezoid body and a
  crossbar; the glyph in the head names the pump (turbo rings, scroll
  spiral, cryo six-arm snowflake, ion coils). Inlet at the top.
- **Valves** are a bowtie along the flow, left to right; actuated valves add
  a stem and a small square on top, and a gate valve a bar across the throat.
- **Vessels have no leads.** Their ports sit on the wall, on the viewBox
  edge (outline inset by half its stroke so it is not clipped): domed ends
  take one port at the apex, flat ends and side walls one every 20 pt.
  Their wires take their width from the vacuum wire styles instead.
- **Vessels stretch** both ways in 40 pt steps, with break lines through
  the middle; each dome is two halves meeting at the apex, so it gains a
  flat run and keeps its shape, and the apex and mid-wall ports are
  `data-stretch="center"`.
- **Lettering** (gas cylinders, gauges) is outlined text in `upright`; the
  MFC's lettering is in `artwork`, so a vertical MFC reads along its length.
- **Port kinds**: `vac` on pumping ports, `gas` on gas fittings, none on
  valves and the gas volume. See `docs/modes.md`.

### The plumbing library (PLUMBING)

`PLUMBING_2pt` / `PLUMBING_3pt` are the Plumbing mode's twins, generated by
`tools/gen_plumbing.py`. Edit the generator, not the files.

- **Pipe heavier than outline**, as in JOETEK: leads 2 / 3 px, bodies
  1.5 / 2 px, fine strokes (shower cross, inner basins, PRV arrow) 0.6 of
  the outline.
- **Every part has leads.** Fixtures are drawn in plan view; supplies enter
  at the top (`hot` left of `cold`), the drain leaves at the bottom. Inline
  parts run left to right, `in` to `out`; the check valve and circulator
  flow that way.
- **Valves** are the ASME bowtie: a dot at the throat for globe, an open
  circle for ball; check is a triangle against a bar.
- **Lettering** (meters, water heaters, softener, filter, BFP, CO, DW, WM,
  BLR) is outlined text in `upright`.
- **Port kinds**: `cold`, `hot`, `drain`, `vent`, `gas`, `heat_supply`,
  `heat_return`, `solar`; none on valves, unions, caps, the expansion tank,
  the circulator and the heat exchanger. See `docs/modes.md`.

### The house electrical library (ELECTRICAL)

`ELECTRICAL_2pt` / `ELECTRICAL_3pt` are the House electrical mode's twins,
generated by `tools/gen_electrical.py`. Edit the generator, not the files.

- **A circuit map, not a floor plan.** One wire is one circuit run (a
  cable). Symbols borrow the plan vocabulary (NECA 100 / ANSI Y32.9),
  simplified to the 20 pt grid.
- **Wire heavier than outline**, as in PLUMBING: leads 2 / 3 px, bodies
  1.5 / 2 px, fine strokes (fan blades, strip-light centre line) 0.6 of the
  outline.
- **Every part has leads.** Two-terminal devices have `line` at the left
  and `load` at the right on the centre line (power in, then on to the next
  device); appliances and low-voltage end points have one port, `line`, at
  the left. The main breaker stands up (`line` top, `load` bottom), the
  junction box has four ports, the ground rod one at the top.
- **Shapes**: devices are a 10 pt-radius circle (duplex receptacle: two
  bars through it; switched: half filled; light: four ticks); switches are
  lettering only (S, S3, S4, SD, SOC); breakers are two terminals under an
  arc (doubled for 2-pole); appliances are lettered boxes.
- **Lettering** (GFCI, WP, USB, 240, kWh, SUB, appliance letters) is
  outlined text in `upright`; variants with lettering above the body are
  60 pt tall with the ports at y = 40.
- **Port kinds**: `line`, `line240`, `switched` (lights), `low_voltage`,
  `data`, `coax`, `ground`; none on switches, a breaker's bus side, the
  meter, disconnect and junction box. See `docs/modes.md`.

### The HVAC library (HVAC)

`HVAC_2pt` / `HVAC_3pt` are the HVAC mode's twins, generated by
`tools/gen_hvac.py`. Edit the generator, not the files.

- **Single-line schematic.** A duct is one heavy line, a refrigerant,
  condensate or control line a lighter one. Duct sizes are labels.
- **More than one lead weight in a part**, the only library that does it:
  duct leads 4 / 6 px, vapor leads 3 / 4.5 px, every other lead 2 / 3 px
  (the library's `lead_width`); bodies 1.5 / 2 px, fine strokes (fan
  blades, coil fins, register slats) 0.6 of the outline. Each lead is
  checked against its port kind's wire style, so a lead's class must match
  its port's kind (`.duct`, `.vapor`, `.pipe`).
- **Equipment** stands up as installed: air handler and furnace upflow,
  supply out at the top, return in at the bottom, refrigerant at the right,
  condensate and the thermostat wire at the left. Outdoor units take the
  line set at the left.
- **Terminals** (diffuser, grille, register, exhaust fan, hood) are plan
  views fed from the top; a supply diffuser is a square with an X, a return
  grille a square with one diagonal, as drafting draws them. Inline parts
  (filter, dampers, transition, heat strips, refrigerant valves) run left
  to right and carry no kind.
- **Port kinds**: `supply_air`, `return_air`, `outside_air`, `exhaust_air`,
  `liquid`, `vapor`, `condensate`, `gas`, `control`. See `docs/modes.md`.

### The flowchart library (FLOWCHART)

`FLOWCHART_2pt` / `FLOWCHART_3pt` are Flowchart mode's twins, generated by
`tools/gen_flowchart.py`. Edit the generator, not the files.

- **No leads.** Outline 2 / 3 px (`#333333`), inset by half its width so
  the stroke's outer edge is on the viewBox edge and a port there touches
  the drawn line (a wire's arrowhead then stops exactly on the shape).
- **Fills by role, the same in both twins**: terminal green, process blue,
  decision amber, data purple, document cyan, storage blue-grey, manual
  pink, preparation and loop limit yellow, delay and display peach.
- **Ports at the middle of each side**, `top` / `bottom` / `left` /
  `right`. A port on a slanted or curved side sits on the line (at the
  Paper outline's centre line in both twins, so twins agree) and carries
  `data-approach`.
- **A `title` label slot**, centred (`data-stretch="center"`), 11 / 15 pt.
- **Boxes stretch sideways** in steps of 40 (`data-step`), with top and
  bottom ports `data-stretch="center"`; the decision diamond, document and
  round shapes do not stretch.
- **graph CMT/**: a node (eight compass ports, diagonal ones with
  `data-approach`) and the home-plate port glyph, graphulator style.

### Body weight is per-family

Body weight is *not* standardised, and the libraries are not self-consistent
about it — bodies in `PAPER_2pt` range from 1.6 px to 3.2 px, and even within the
switch family `SP6T` uses a 2.7 px body while `SPDT` uses 2 px.

Nor is there a single rule about body versus interior. The families do opposite
things, deliberately:

- In `switches`, the body is the heaviest line (`SP6T`: 2.7 px box, 2 px
  contacts and arms) so the outline reads above its contents.
- In `PASSIVE`, the *signal path* is the heaviest line and the box recedes
  (`90degHYBRID0`, `DIR_COUPLER1`: 4 px transmission lines, 2 px box,
  1.6 px flanges) so the coupling topology is what you see first.

When adding to an existing family, **open the specific neighbour you want to sit
beside, read its body weight, and match that** rather than reaching for a
nominal value. Record which part you matched in the generator or a comment, so
the next person does not have to re-derive it.

### Port grids in the circuit libraries

The `circuits/` families share a footprint so that parts are interchangeable on
the canvas — a splitter can replace a switch without moving a wire:

- viewBox 80 pt wide, with the common/input port at `x=0` and outputs at `x=80`
- ports on a 20 pt pitch (40 pt when there are only two, matching `SPDT`)
- the common port centred vertically: `cy = height / 2`
- body inset 10 pt from the viewBox on all sides, `rx="4"` on the rounded rect
- leads spanning the inset only (`x=0→10` and `x=80→70`), so the lead/body weight
  change lands exactly on the outline rather than somewhere inside the body

### Generate families, do not hand-author them

A part that exists at several N, across several libraries, is a cross product —
eleven symbols times two libraries for the splitters. Hand-authoring those
drifts. Write a generator under `tools/`, put the settled numbers in named
constants at the top, and regenerate the whole set when one changes.

[`tools/gen_splitters.py`](../../../tools/gen_splitters.py) is the worked
example: one geometry definition, three styles, two libraries, with every tuned
parameter (`FAN_LAND`, `TREE_SHIFT`, `SQ_RISER`) named and commented.

Validate the output against the application's own parser rather than by eye
alone — `ComponentDef.from_svg` for port maps and `ComponentLibrary.scan` for
discovery. A cheap check that catches the common mistake: every lead endpoint
must coincide with a port coordinate, or `ComponentItem._shorten_leads_in_svg`
will silently skip that lead.

## Component Library Organization

Components are organized in a directory tree:

```
components/
  electrical/
    resistor.svg
    capacitor.svg
    inductor.svg
    ground.svg
  flowchart/
    process.svg
    decision.svg
    terminal.svg
  custom/
    my_component.svg
```

Each subdirectory becomes a **category** in the library panel. File names (without `.svg`) become the component names displayed in the library.

## Example: Complete Resistor Component

![Annotated resistor: all layers visible and color-coded — artwork (black), leads (teal), ports (red), label anchor (orange) — with viewBox boundary shown](fig-resistor-annotated.svg)

```xml
<?xml version="1.0" encoding="UTF-8"?>
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 40">
  <defs>
    <style>
      .stroke { fill: none; stroke: #000; stroke-width: 3px;
                stroke-linecap: butt; stroke-linejoin: round; }
    </style>
  </defs>

  <g id="artwork">
    <!-- Resistor zigzag body -->
    <path class="stroke"
      d="M22,20 l4.7-10.9 9.4,21.9 9.4-21.9 9.4,21.9 9.4-21.9 9.4,21.9 4.7-10.9"/>
  </g>

  <g id="leads">
    <!-- Left lead: port to body -->
    <path class="stroke" d="M0,20 H22"/>
    <!-- Right lead: body to port -->
    <path class="stroke" d="M78,20 H100"/>
  </g>

  <g id="ports">
    <circle id="port:left"  cx="0"   cy="20" r="3"/>
    <circle id="port:right" cx="100" cy="20" r="3"/>
  </g>

  <g id="labels">
    <text id="label:value" x="50" y="10"/>
  </g>
</svg>
```

## Example: Stretchable Coax Component

```xml
<?xml version="1.0" encoding="UTF-8"?>
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 120 20">
  <g id="artwork">
    <!-- Connector stubs -->
    <rect x="15" y="4" width="6" height="12" rx="1"
          fill="none" stroke="#000" stroke-width="1.5"/>
    <rect x="99" y="4" width="6" height="12" rx="1"
          fill="none" stroke="#000" stroke-width="1.5"/>
    <!-- Cable body -->
    <line x1="21" y1="10" x2="99" y2="10"
          stroke="#000" stroke-width="3"/>
    <line x1="21" y1="10" x2="99" y2="10"
          stroke="#666" stroke-width="1.5" stroke-dasharray="4,3"/>
  </g>

  <g id="leads">
    <line x1="0" y1="10" x2="15" y2="10"
          stroke="#000" stroke-width="3" stroke-linecap="butt"/>
    <line x1="105" y1="10" x2="120" y2="10"
          stroke="#000" stroke-width="3" stroke-linecap="butt"/>
  </g>

  <g id="ports">
    <circle id="port:left"  cx="0"   cy="10" r="3"/>
    <circle id="port:right" cx="120" cy="10" r="3"/>
  </g>

  <g id="stretch">
    <line id="stretch:v" x1="60" y1="0" x2="60" y2="20"/>
  </g>

  <metadata>
    <component stretch-h="true" min-width="60"/>
  </metadata>
</svg>
```

## Example: Decorative Shaded Region

```xml
<?xml version="1.0" encoding="UTF-8"?>
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 120 80">
  <defs>
    <style>
      .bg { fill: #e8f0ff; stroke: #b0c4de; stroke-width: 1; }
    </style>
  </defs>

  <g id="decorative"/>

  <g id="artwork">
    <rect class="bg" x="0.5" y="0.5" width="119" height="79" rx="6" ry="6"/>
  </g>

  <g id="snap">
    <circle cx="0" cy="0" r="2"/>
  </g>
</svg>
```

This component has no ports or leads. The `<g id="decorative"/>` marker enables free resize on all edges. The snap point at `(0, 0)` means the top-left corner aligns to the grid when dragged.

## Compound Components (Create from Selection)

You can create a new reusable component from a selection of existing components, connections, and annotations using **File > Create Component from Selection** or the right-click context menu.

**How it works:**

- The selected circuit is rendered as flat SVG artwork — all visual state (including stretched components) is captured at their current dimensions
- Unterminated ports (ports with no connection or connected outside the selection) become the new component's port markers
- The result is a standard SVG component file with `<g id="artwork">` and `<g id="ports">` layers

**Important notes:**

- Compound components are **not stretchable** — the exported SVG contains flat geometry with no break lines. Any stretchable sub-components are baked at their current stretched length.
- Connections are rendered as artwork — they become part of the visual body, not interactive wires.
- To modify a compound component, edit the original circuit and re-export.
