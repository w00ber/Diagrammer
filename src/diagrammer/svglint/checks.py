"""The checks: one function per fault, each returning Findings.

Every check here exists because some app code path misbehaves *silently* on a
file that looks fine as a picture. That is the bar for inclusion, and it is also
why each Finding carries a ``detail`` explaining the consequence — the reader
cannot infer "wires will approach from the wrong side" from a port's
coordinates.

The bar for *severity* is the same distinction. An error means the component is
broken on the canvas. A warning means a human has to look, because the same
geometry can be deliberate: ``circuits/`` parts centre their common port off
the viewBox edge on purpose, and 127 of the 229 shipped files still declare
``stroke-linecap: round`` mid-migration. A validator that reported those as
errors would be noise, and noise gets ignored wholesale.
"""

from __future__ import annotations

import re
from pathlib import Path

from diagrammer.svglint import text_svg as T
from diagrammer.svglint.model import Finding, LibraryProfile, Marker


def _is_pure_extension(x1: float, y1: float, x2: float, y2: float,
                       ex: float, ey: float, px: float, py: float) -> bool:
    """Would snapping this endpoint to the port only *lengthen* the lead?

    The risk in moving a lead endpoint is not how far it moves — any gap the
    check reports is already past the app's 2 pt matching tolerance — it is
    whether the move skews the lead or detaches its other end. It does neither
    when the lead runs along one axis and the port sits further along that same
    axis: the endpoint then slides down the line the author already drew, the
    far end does not budge, and the result is the straight H or V lead the spec
    asks for.

    Anything else — a lead perpendicular to its port, or offset on both axes —
    would be rotated or bent by the move, so it gets no automatic fix.
    """
    vertical = abs(x1 - x2) < 1e-9
    horizontal = abs(y1 - y2) < 1e-9
    if vertical and not horizontal:
        return abs(ex - px) < 1e-9
    if horizontal and not vertical:
        return abs(ey - py) < 1e-9
    return False


def _port_markers(ports: list[tuple[str, float, float]], name: str
                  ) -> tuple[Marker, ...]:
    for pid, x, y in ports:
        if pid == name:
            return (Marker(kind="point", coords=(x, y), label=pid),)
    return ()


def check_parse(text: str, path: Path, profile: LibraryProfile) -> list[Finding]:
    """Does the app's own parser accept this file at all?

    Run first and alone: when it fails, ``ComponentLibrary.scan`` logs a warning
    and drops the component, so the user watches the part disappear from the
    panel with no explanation. Every later check would also be reading a
    document the app cannot load.
    """
    from diagrammer.models.component_def import ComponentDef

    try:
        ComponentDef.from_svg_text(text, path=path, infer_stretch=False)
    except Exception as exc:  # the app would log and skip this file
        return [Finding(
            check_id="parse-failure",
            severity="error",
            message=f"does not parse: {exc}",
            detail=("ComponentLibrary.scan logs this and drops the file, so "
                    "the component silently vanishes from the Library panel "
                    "rather than reporting an error."),
        )]
    return []


def check_layer_wrapper(text: str, path: Path,
                        profile: LibraryProfile) -> list[Finding]:
    """Named layers must be direct children of ``<svg>``."""
    out: list[Finding] = []
    top = T.top_level_layer_ids(text)
    if re.search(r'<g\s+id="Layer_1"', text) and "Layer_1" in top:
        out.append(Finding(
            check_id="layer-wrapper",
            severity="error",
            message='wrapped in <g id="Layer_1"> — named layers must be '
                    "direct children of <svg>",
            detail=("Illustrator wraps an export in a layer group. The parser's "
                    "_find_group_by_id searches recursively so it still finds "
                    "artwork, but document order is what decides paint order, "
                    "and the wrapper also breaks the stretch and lead-group "
                    "conventions that read the top level."),
            element_id="Layer_1",
            fix_ids=("unwrap-layer-group",),
        ))
    return out


def check_artwork_layer(text: str, path: Path,
                        profile: LibraryProfile) -> list[Finding]:
    if re.search(r'<g id="artwork">', text):
        return []
    return [Finding(
        check_id="no-artwork-layer",
        severity="warning",
        message='no <g id="artwork"> layer',
        detail=("The symbol still renders — the parser treats the whole file "
                "as artwork — so nothing looks wrong on the canvas. What it "
                "costs is per-element editing: enumerate_svg_elements and the "
                "Properties panel walk the *named* layers only, so none of the "
                "body can be selected or restyled on its own. On one shipped "
                "SQUID that is 2 selectable elements instead of 8."),
        fix_ids=("wrap-artwork-layer",),
    )]


def check_ports_exist(text: str, path: Path,
                      profile: LibraryProfile) -> list[Finding]:
    from diagrammer.models.component_def import ComponentDef

    try:
        cdef = ComponentDef.from_svg_text(text, path=path, infer_stretch=False)
    except Exception:
        return []  # check_parse already reported it
    if cdef.ports or cdef.decorative:
        return []
    return [Finding(
        check_id="no-ports",
        severity="error",
        message="no ports, and not marked decorative",
        detail=("Nothing can connect to this component. Add <g id=\"ports\"> "
                "markers, or an empty <g id=\"decorative\"/> if it is meant to "
                "be free-floating artwork."),
    )]


def check_port_on_edge(text: str, path: Path,
                       profile: LibraryProfile) -> list[Finding]:
    """A port's approach direction is inferred from its distance to an edge."""
    from diagrammer.models.component_def import ComponentDef

    try:
        cdef = ComponentDef.from_svg_text(text, path=path, infer_stretch=False)
    except Exception:
        return []
    w, h = cdef.width, cdef.height
    out: list[Finding] = []
    for p in cdef.ports:
        if p.approach_override is not None:
            continue  # data-approach says the direction outright
        dists = {
            "left": abs(p.x), "right": abs(p.x - w),
            "top": abs(p.y), "bottom": abs(p.y - h),
        }
        nearest = min(dists, key=lambda k: dists[k])
        if dists[nearest] <= T.EDGE_TOL:
            continue
        out.append(Finding(
            check_id="port-off-edge",
            severity="warning",
            message=(f"port '{p.name}' at ({p.x:g},{p.y:g}) is not on a viewBox "
                     f"edge (0..{w:g} x 0..{h:g})"),
            detail=(f"Nearest edge is {nearest}, {dists[nearest]:g} pt away; "
                    f"the tolerance is {T.EDGE_TOL:g} pt. Approach direction is "
                    "inferred from position, so an interior port gets no "
                    "preferred direction and wires may attach from a side you "
                    "did not intend. This can be deliberate — circuits/ parts "
                    "centre their common port at cy=height/2 — so check it "
                    "rather than assume it is wrong."),
            markers=(Marker(kind="point", coords=(p.x, p.y), label=f"port:{p.name}"),
                     Marker(kind="edge", edge=nearest)),
            element_id=f"port:{p.name}",
            data={"nearest_edge": nearest, "distance": dists[nearest]},
        ))
    return out


def check_lead_endpoints(text: str, path: Path,
                         profile: LibraryProfile) -> list[Finding]:
    """Every lead must end on a port, or it is never shortened."""
    if not re.search(r'<g id="leads', text):
        return []
    ports = [(x, y) for _, x, y in T.ports_from_text(text)]
    if not ports:
        return []
    out: list[Finding] = []
    for x1, y1, x2, y2 in T.lead_endpoints(text):
        best = None
        for px, py in ports:
            for ex, ey in ((x1, y1), (x2, y2)):
                d = ((ex - px) ** 2 + (ey - py) ** 2) ** 0.5
                if best is None or d < best[0]:
                    best = (d, ex, ey, px, py)
        if best is None or best[0] <= T.GRID_TOL:
            continue
        gap, ex, ey, px, py = best
        snappable = _is_pure_extension(x1, y1, x2, y2, ex, ey, px, py)
        lead = {"x1": x1, "y1": y1, "x2": x2, "y2": y2}
        aligned = (abs(x1 - x2) < 1e-9) != (abs(y1 - y2) < 1e-9)
        if gap < T.ENDPOINT_TOL:
            out.append(Finding(
                check_id="lead-endpoint-near-port",
                severity="warning",
                message=(f"lead ({x1:g},{y1:g})-({x2:g},{y2:g}) ends {gap:g} pt "
                         f"from its port at ({px:g},{py:g})"),
                detail=("Close enough for _shorten_leads_in_svg to match it, so "
                        "the lead is shortened — but from where it actually "
                        "ends. The wire runs to the port, so the joint shows a "
                        f"{gap:g} pt gap, overlap or jog where it meets the lead."
                        + ("  The lead runs along the axis the port sits on, "
                           "so extending it to the port is a safe repair."
                           if snappable else
                           "  The offset is across the lead. If the port "
                           "drifted, snap the port to the grid; if the lead "
                           "did, slide the lead onto the port."
                           if aligned else
                           "  The lead is diagonal, so moving its end to the "
                           "port turns it by a fraction of a degree; at this "
                           "distance that is the repair.")),
                markers=(Marker(kind="segment", coords=(x1, y1, x2, y2)),
                         Marker(kind="point", coords=(px, py),
                                label=f"{gap:g} pt off")),
                fix_ids=(("align-lead-with-port",) if aligned and not snappable
                         else ("snap-lead-end-to-port",)),
                data={"gap": gap, "end_x": ex, "end_y": ey,
                      "port_x": px, "port_y": py, **lead},
            ))
            continue
        out.append(Finding(
            check_id="lead-endpoint-off-port",
            severity="error",
            message=(f"lead ({x1:g},{y1:g})-({x2:g},{y2:g}) has no endpoint on "
                     f"a port — nearest is {gap:g} pt away"),
            detail=("_shorten_leads_in_svg only shortens a lead whose endpoint "
                    f"coincides with a port, within {T.ENDPOINT_TOL:g} pt. This "
                    "one is skipped, so the lead keeps its full length and the "
                    "wire's corner rounding overlaps the component."
                    + ("  The lead runs along the axis the port sits on, so "
                       "extending it to reach is a safe repair — review it in "
                       "Overlay mode first, since it does move geometry."
                       if snappable else
                       "  No automatic fix: the lead is not aligned with the "
                       "port, so moving its end would bend or rotate it.")),
            markers=(Marker(kind="segment", coords=(x1, y1, x2, y2)),
                     Marker(kind="point", coords=(ex, ey), label=f"{gap:g} pt off")),
            fix_ids=("snap-lead-end-to-port",) if snappable else (),
            data={"gap": gap, "end_x": ex, "end_y": ey,
                  "port_x": px, "port_y": py, **lead},
        ))
    return out


def check_port_grid(text: str, path: Path,
                    profile: LibraryProfile) -> list[Finding]:
    """A port that *nearly* sits on a grid line has drifted off it.

    Whole-grid conformance is deliberately not checked (see the module notes
    in the spec). This is narrower: a port at 59.7 is not a design choice,
    it is an editor export of 60. Components snap by port, so every other
    port on the part, and every wire attached to it, inherits the offset —
    wires between neighbouring parts come out a fraction of a point off
    straight, which is invisible on screen and obvious in an exported figure.
    """
    if profile.grid is None or profile.grid <= 0:
        return []
    out: list[Finding] = []
    for pid, x, y in T.ports_from_text(text):
        tx = T.near_grid_target(x, profile.grid)
        ty = T.near_grid_target(y, profile.grid)
        if tx is None and ty is None:
            continue
        nx = x if tx is None else tx
        ny = y if ty is None else ty
        out.append(Finding(
            check_id="port-off-grid",
            severity="warning",
            message=(f"{pid} at ({x:g},{y:g}) is just off the grid — "
                     f"({nx:g},{ny:g}) intended?"),
            detail=(f"{max(abs(nx - x), abs(ny - y)):g} pt off a "
                    f"{T.snap_lattice(profile.grid):g} pt line, which reads "
                    "as editor drift rather than design. Parts snap to the "
                    "grid by a port, so the offset carries into every wire "
                    "attached here: wires to neighbouring parts come out "
                    "slightly off straight. The fix moves the port and the "
                    "leads that end on it; when every port has drifted the "
                    "same way, it moves the whole symbol instead so the "
                    "leads stay centred on the body."),
            markers=(Marker(kind="point", coords=(x, y), label=pid),
                     Marker(kind="point", coords=(nx, ny), label="grid")),
            element_id=pid,
            fix_ids=("snap-ports-to-grid",),
            data={"port": pid, "x": x, "y": y, "to_x": nx, "to_y": ny},
        ))
    return out


def check_port_names(text: str, path: Path,
                     profile: LibraryProfile) -> list[Finding]:
    """A port named for one side sits on another.

    Routing never reads port names, so the part works on the canvas; the
    name is wrong for everyone who wires by name. See ``port_names``.
    """
    from diagrammer.svglint.port_names import misnamed_ports

    out: list[Finding] = []
    for m in misnamed_ports(text, path):
        where = " / ".join(m.sides)
        out.append(Finding(
            check_id="port-name-wrong-side",
            severity="warning",
            message=(f"{m.pid} sits on the {where} edge"
                     + (f" — {m.new}?" if m.new else "")),
            detail=("The app routes by position and ignores the name, so this "
                    "looks fine on the canvas. It misleads anyone who wires "
                    "by name — the Properties panel, and the headless API, "
                    "which attaches wires by port name alone. Renaming is "
                    "safe for saved diagrams: they reattach by the position "
                    "the port had when saved. "
                    + ("" if m.new else
                       "No rename is offered: a rule would give two ports "
                       "the same name here, or the port is on a corner, so "
                       "the names have to be chosen by hand.")),
            markers=(Marker(kind="point", coords=(m.x, m.y), label=m.pid),),
            element_id=m.pid,
            fix_ids=("name-ports-by-side",) if m.new else (),
            data={"port": m.pid, "to": m.new},
        ))
    return out


def check_lead_width(text: str, path: Path,
                     profile: LibraryProfile) -> list[Finding]:
    """The lead weight becomes the attached wire's weight, so it must be exact."""
    if not re.search(r'<g id="leads', text):
        return []
    found = T.lead_width(text)
    if found is None:
        return [Finding(
            check_id="lead-width-unresolvable",
            severity="error",
            message="lead layer present but its stroke width is unresolvable",
            detail=("ConnectCommand._get_lead_stroke_width reads this to size "
                    "the attached wire. With nothing to read it falls back to "
                    "the app default, so the wire will not match the lead."),
        )]
    if profile.lead_width is None:
        return []  # library has no fixed weight; nothing to conform to
    if profile.kind_widths:
        return _check_lead_widths_by_kind(text, profile)
    if abs(found - profile.lead_width) <= 0.01:
        return []
    return [Finding(
        check_id="lead-width-mismatch",
        severity="error",
        message=(f"lead width {found:g}px but {profile.label} draws leads at "
                 f"{profile.lead_width:g}px"),
        detail=("ConnectCommand._get_lead_stroke_width gives the attached wire "
                "the lead's width, so the wire will visibly step in thickness "
                "where it meets this component."),
        fix_ids=("set-lead-width",),
        data={"found": found, "expected": profile.lead_width},
    )]


def _port_kinds_at(text: str) -> list[tuple[str, float, float, str | None]]:
    """``(id, x, y, kind)`` for every port marker."""
    span = T.group_body(text, "ports")
    out = []
    pos = {pid: (x, y) for pid, x, y in T.ports_from_text(text)}
    if span is None:
        return out
    for tag in re.finditer(r"<(?:circle|rect)\b[^>]*/>", text[span[0]:span[1]]):
        pid = re.search(r'\sid="(port:[^"]*)"', tag.group(0))
        if pid is None or pid.group(1) not in pos:
            continue
        kind = re.search(r'\sdata-kind="([^"]*)"', tag.group(0))
        x, y = pos[pid.group(1)]
        out.append((pid.group(1), x, y,
                    kind.group(1).strip() or None if kind else None))
    return out


def _check_lead_widths_by_kind(text: str,
                               profile: LibraryProfile) -> list[Finding]:
    """Every lead against its own port, in a library whose mode gives its
    port kinds widths (``LibraryProfile.kind_widths``).

    A lead at a port with a kind must be as wide as that kind's wire style,
    since a wire drawn from the port takes the style. A lead at a port
    without one (a damper, a valve: it sits on any line) may be drawn at the
    library's lead weight or at any weight one of its kinds draws: an HVAC
    filter's leads are duct weight, its service valve's pipe weight."""
    by_kind = dict(profile.kind_widths)
    allowed = {float(profile.lead_width), *by_kind.values()}
    widths = T.css_widths(text)
    ports = _port_kinds_at(text)
    out: list[Finding] = []
    for el in T.lead_elements(text):
        w = T._element_width(text[el.start:el.end], widths)
        if w is None:
            continue
        ends = ((el.ends[0], el.ends[1]), (el.ends[2], el.ends[3]))
        port = next((p for p in ports for ex, ey in ends
                     if (ex - p[1]) ** 2 + (ey - p[2]) ** 2 <= 0.25), None)
        kind = port[3] if port is not None else None
        where = port[0] if port is not None else "a lead"
        if kind in by_kind:
            want = by_kind[kind]
            if abs(w - want) <= 0.01:
                continue
            out.append(Finding(
                check_id="lead-width-mismatch",
                severity="error",
                message=(f"{where}: lead width {w:g}px but {profile.label} "
                         f"draws a {kind} lead at {want:g}px"),
                detail=("A wire drawn from this port takes its kind's wire "
                        "style, whose width is set per presentation in the "
                        "mode manifest; a lead of another width makes the "
                        "wire step in thickness where it meets the part."),
                markers=((Marker(kind="point", coords=port[1:3], label=where),)
                         if port is not None else ()),
                data={"found": w, "expected": want},
            ))
        elif not any(abs(w - a) <= 0.01 for a in allowed):
            out.append(Finding(
                check_id="lead-width-mismatch",
                severity="error",
                message=(f"{where}: lead width {w:g}px; {profile.label} "
                         "draws leads at "
                         + ", ".join(f"{a:g}" for a in sorted(allowed))
                         + "px"),
                detail=("A port with no kind follows the line it sits on, "
                        "so its lead must be at one of the weights the "
                        "library's lines are drawn at."),
                data={"found": w, "expected": profile.lead_width},
            ))
    return out


def check_lead_linecap(text: str, path: Path,
                       profile: LibraryProfile) -> list[Finding]:
    """Leads want butt caps: a round or square cap overhangs the port."""
    if not re.search(r'<g id="leads', text):
        return []
    caps = T.css_property(text, "stroke-linecap")
    used = {caps[c] for c in T.lead_classes(text) if c in caps}
    offenders = sorted(c for c in used if c in ("round", "square"))
    if not offenders:
        return []
    width = T.lead_width(text) or 0.0
    return [Finding(
        check_id="lead-linecap-not-butt",
        severity="warning",
        message=f"leads declare stroke-linecap: {', '.join(offenders)}",
        detail=(f"A {offenders[0]} cap overhangs the endpoint by half the "
                f"stroke width ({width / 2:g} pt here), so the lead reaches "
                "past its port and the join with the wire thickens. The "
                "shipped libraries are mid-migration on this — 74 files still "
                "declare round — so it is a warning, not an error. Only the "
                "lead classes are touched; the artwork's caps are a separate, "
                "optional fix."),
        fix_ids=("set-lead-linecap-butt",),
        data={"found": offenders[0], "expected": profile.linecap},
    )]


def check_artwork_linecap(text: str, path: Path,
                          profile: LibraryProfile) -> list[Finding]:
    """Artwork caps that differ from house style — information, not a fault.

    Severity ``info`` on purpose, and separate from the lead check. Unlike a
    lead, a round-capped artwork stroke breaks nothing: a stub, an arrowhead or
    a hand-drawn flourish is often round *because the author wanted it round*.
    Reporting it as a warning beside real faults would be the validator
    overstepping into taste.
    """
    caps = T.css_property(text, "stroke-linecap")
    lead = set(T.lead_classes(text))
    artwork = sorted(c for c, v in caps.items()
                     if v in ("round", "square") and c not in lead)
    if not artwork or profile.linecap not in ("butt",):
        return []
    return [Finding(
        check_id="artwork-linecap-not-house-style",
        severity="info",
        message=(f"{len(artwork)} artwork class(es) declare a non-butt cap: "
                 + ", ".join("." + c for c in artwork)),
        detail=("House style for this library is "
                f"stroke-linecap: {profile.linecap}, but a round or square cap "
                "on artwork is frequently deliberate, so this is reported "
                "rather than flagged. The fix is offered separately from the "
                "lead one and is never pre-selected."),
        fix_ids=("set-artwork-linecap-butt",),
        data={"classes": ", ".join(artwork)},
    )]


def check_viewbox(text: str, path: Path,
                  profile: LibraryProfile) -> list[Finding]:
    """A missing or re-based viewBox breaks edge detection outright."""
    vb = T.viewbox(text)
    if vb is None:
        return [Finding(
            check_id="viewbox-missing",
            severity="error",
            message="no viewBox — the parser falls back to 100x100",
            detail=("Component geometry is 1:1 with the viewBox, so without one "
                    "the symbol is placed and scaled against a frame that has "
                    "nothing to do with its artwork."),
        )]
    x, y, w, h = vb
    out: list[Finding] = []
    if abs(x) > 1e-9 or abs(y) > 1e-9:
        out.append(Finding(
            check_id="viewbox-origin-nonzero",
            severity="warning",
            message=f"viewBox origin is ({x:g},{y:g}), not (0,0)",
            detail=("_assign_approach_directions compares port coordinates "
                    "against the viewBox width and height but ignores its "
                    "origin, so every port's approach direction is computed "
                    "against the wrong frame and wires attach from the wrong "
                    "sides. This is the signature of an Illustrator export "
                    'made without "Use Artboards".'),
            markers=(Marker(kind="rect", coords=(x, y, w, h)),),
            fix_ids=("rebase-viewbox-to-origin",),
            data={"x": x, "y": y, "width": w, "height": h},
        ))
    return out


def check_stray_anchors(text: str, path: Path,
                        profile: LibraryProfile) -> list[Finding]:
    """Illustrator leaves a path behind wherever an anchor outlived its shape."""
    count = 0
    for tag in re.finditer(r"<path\b[^>]*/>", text):
        t = tag.group(0)
        if "id=" in t:
            continue  # addressed by id; never touch one
        dm = re.search(r'\bd="([^"]*)"', t)
        if dm and not any(c in "LlHhVvCcSsQqTtAa" for c in dm.group(1)):
            count += 1
    if not count:
        return []
    return [Finding(
        check_id="stray-anchor-point",
        severity="error",
        message=f"{count} stray anchor point(s): <path> with no drawing command",
        detail=("Invisible in Diagrammer — the app strips these at load — but "
                "they survive into the file itself, so every SVG export and "
                "clipboard paste carries them and a vector editor renders each "
                "as a visible stray anchor point."),
        fix_ids=("strip-stray-anchors",),
        data={"count": count},
    )]


def check_mangled_ids(text: str, path: Path,
                      profile: LibraryProfile) -> list[Finding]:
    """An editor that sanitizes colons out of ``id`` erases every port."""
    out: list[Finding] = []
    existing = set(re.findall(r'\sid="([^"]*)"', text))
    for tag in re.finditer(r"<\w+\b[^>]*>", text):
        t = tag.group(0)
        dn = re.search(r'\sdata-name="([^"]*)"', t)
        if dn is None or not dn.group(1).startswith(T.NAMED_PREFIXES):
            continue
        name = dn.group(1)
        cur = re.search(r'\sid="([^"]*)"', t)
        if cur is None or cur.group(1) != name.replace(":", "_"):
            continue
        collides = name in existing
        out.append(Finding(
            check_id="mangled-named-id",
            severity="error",
            message=(f'id="{cur.group(1)}" was sanitized from '
                     f'data-name="{name}"'),
            detail=("_parse_ports and _parse_stretch read only id and require "
                    "the port:/stretch:/label: prefix, so this element is "
                    "invisible to the parser and the port, stretch axis or "
                    "label it defines does not exist."
                    + ("  Cannot be restored automatically: that id is already "
                       "used elsewhere in the file, so two elements would "
                       "collide." if collides else "")),
            element_id=cur.group(1),
            source_span=(tag.start(), tag.end()),
            fix_ids=() if collides else ("restore-named-ids",),
            data={"sanitized": cur.group(1), "original": name},
        ))
    return out


def check_degraded_primitives(text: str, path: Path,
                              profile: LibraryProfile) -> list[Finding]:
    """Ports must be ``<circle>``/``<rect>`` and stretch axes ``<line>``."""
    out: list[Finding] = []
    for group_id, want in (("ports", "circle"), ("stretch", "line")):
        span = T.group_body(text, group_id)
        if span is None:
            continue
        body = text[span[0]:span[1]]
        recoverable = 0
        total = 0
        for tag in re.finditer(r"<path\b[^>]*/>", body):
            dm = re.search(r'\sd="([^"]*)"', tag.group(0))
            if dm is None:
                continue
            total += 1
            got = (T.path_as_circle(dm.group(1)) if want == "circle"
                   else T.path_as_line(dm.group(1)))
            if got is not None:
                recoverable += 1
        if not total:
            continue
        out.append(Finding(
            check_id="primitive-degraded",
            severity="error",
            message=(f'<g id="{group_id}"> holds {total} <path> element(s); '
                     f"only <{want}> is parsed"),
            detail=(f"_parse_{'ports' if group_id == 'ports' else 'stretch'} "
                    f"accepts {'<circle> and <rect>' if group_id == 'ports' else '<line>'}"
                    " only, so these are ignored entirely. An editor converted "
                    "the primitives to path approximations on export."
                    + (f"  {recoverable} of {total} can be converted back."
                       if recoverable else
                       "  None can be converted back automatically — the "
                       "geometry is not a recognisable primitive.")),
            fix_ids=("restore-primitives",) if recoverable else (),
            data={"group": group_id, "total": total, "recoverable": recoverable},
        ))
    return out


def check_lead_like_layer(text: str, path: Path,
                          profile: LibraryProfile) -> list[Finding]:
    """A layer named like leads but spelled in a way nothing reads.

    ``<g id="leads1">`` renders — everything outside the hidden set does — so
    the component looks right, and the lead inside it is never shortened,
    because ``_shorten_leads_in_svg`` and ``_get_lead_stroke_width`` match
    ``leads`` and ``leads-left/right/top/bottom`` and nothing else. On a part
    that also has a real ``leads`` layer the result is two leads that behave
    differently from each other, which is invisible until a wire is attached
    to the wrong one.
    """
    out: list[Finding] = []
    known = set(T.KNOWN_LAYER_IDS)
    for gid in T.top_level_layer_ids(text):
        if gid in known or not gid.startswith("leads"):
            continue
        out.append(Finding(
            check_id="lead-layer-misnamed",
            severity="error",
            message=f'<g id="{gid}"> is named like a lead layer but is not one',
            detail=("Only \"leads\" and \"leads-left/right/top/bottom\" are "
                    "read as leads. This one renders as plain artwork, so the "
                    "lead inside it is never shortened for a wire's corner "
                    "rounding and never supplies the wire's stroke width — "
                    "while any lead in the real layer is."),
            element_id=gid,
            fix_ids=("merge-lead-layer",),
            data={"group": gid},
        ))
    return out


def check_duplicate_upright(text: str, path: Path,
                            profile: LibraryProfile) -> list[Finding]:
    """``_apply_upright`` compensates only the *first* ``<g id="upright">``."""
    n = len(re.findall(r'<g\s+id="upright"[^>]*>', text))
    if n < 2:
        return []
    return [Finding(
        check_id="duplicate-upright-group",
        severity="error",
        message=f'{n} <g id="upright"> groups; only the first is compensated',
        detail=("ComponentItem._apply_upright breaks out of its search at the "
                "first match, so every later upright group is treated as plain "
                "artwork and its lettering mirrors on a flipped part. Merge "
                "them into one group — compensation is per child, so one group "
                "handles any number of labels."),
    )]


def check_phantom_stretch(text: str, path: Path,
                          profile: LibraryProfile) -> list[Finding]:
    """``<metadata>`` says the part stretches, but nothing defines where.

    The metadata flag alone moves nothing: ``ComponentItem`` draws a stretch
    handle, and the headless ``stretch`` acts, only where a break line exists
    (a ``stretch`` layer, a ``tile`` group, or direction-tagged leads). The
    Properties panel still offers the stretch fields, which then do nothing.
    """
    from diagrammer.models.component_def import ComponentDef

    meta = re.search(r"<metadata\b.*?</metadata>", text, re.S)
    if not meta:
        return []
    def declared(attr: str) -> bool:
        m = re.search(rf'{attr}\s*=\s*"([^"]*)"', meta.group(0))
        return bool(m) and m.group(1).strip().lower() == "true"
    try:
        cdef = ComponentDef.from_svg_text(text, path=path)
    except Exception:
        return []  # check_parse already reported it
    # Horizontal stretch comes from a *vertical* break line (stretch:v), and
    # vertical from a horizontal one — the ComponentDef field names follow
    # the line, the metadata attributes follow the motion.
    missing = []
    if declared("stretch-h") and (cdef.stretch_v_pos is None
                                  and cdef.stretch_v_repeat is None):
        missing.append(("stretch-h", "horizontally", "stretch:v"))
    if declared("stretch-v") and (cdef.stretch_h_pos is None
                                  and cdef.stretch_h_repeat is None):
        missing.append(("stretch-v", "vertically", "stretch:h"))
    return [Finding(
        check_id="phantom-stretch",
        severity="warning",
        message=f'<metadata> {attr}="true" but no break line for it',
        detail=(f"The part is declared stretchable {how}, but nothing says "
                f"where it breaks, so it never stretches: no handle on the "
                f"canvas, the Properties stretch fields do nothing, and the "
                f"headless API reports it as not stretchable. Add a "
                f'<line id="{line}"> in <g id="stretch">, a <g id="tile">, or '
                f"direction-tagged leads — or drop the flag."),
    ) for attr, how, line in missing]


def check_near_black(text: str, path: Path,
                     profile: LibraryProfile) -> list[Finding]:
    """Illustrator's "rich black" (#231f20) where the library uses #000."""
    hits = T.near_black_paints(text)
    if not hits:
        return []
    values = sorted({m.group(3).lower() for m in hits})
    return [Finding(
        check_id="near-black",
        severity="warning",
        message=(f"{len(hits)} paint(s) use near-black "
                 + ", ".join(values) + " instead of #000"),
        detail=("Illustrator's default black is #231f20, a rich black, not "
                "#000. A wire drawn from this part is #000, so where it meets "
                "the lead the two blacks differ — invisible on screen, visible "
                "in print and on a projector — and the wiring checks have to "
                "allow a tolerance just to call them the same. Everything else "
                "in the library is #000."),
        fix_ids=("use-pure-black",),
        data={"values": ", ".join(values)},
    )]


def check_label_slots(text: str, path: Path,
                      profile: LibraryProfile) -> list[Finding]:
    """A label slot the app would read differently from what it says.

    ``_parse_labels`` falls back to ``center`` / ``follow`` on a value it does
    not know, and keeps only the first slot of a name, so a typo or a
    duplicate silently puts the label somewhere the author did not ask for.
    """
    import xml.etree.ElementTree as ET

    from diagrammer.models.component_def import (
        LABEL_DIRECTIONS,
        LABEL_STRETCH_MODES,
    )
    try:
        root = ET.fromstring(text)
    except ET.ParseError:
        return []  # check_parse already reported it
    group = next((e for e in root.iter()
                  if e.tag.rsplit("}", 1)[-1] == "g" and e.get("id") == "labels"),
                 None)
    if group is None:
        return []
    out: list[Finding] = []
    seen: set[str] = set()
    for elem in group:
        eid = elem.get("id", "")
        if not eid.startswith("label:"):
            continue
        name = eid[6:]
        if name in seen:
            out.append(Finding(
                check_id="label-duplicate",
                severity="error",
                message=f"label slot {name!r} is declared twice",
                detail=("Only the first slot of a name is used, so the second "
                        "one's position, direction and default text never "
                        "appear. Rename it or remove it."),
                element_id=eid,
            ))
        seen.add(name)
        for attr, allowed, default in (
                ("data-dir", tuple(LABEL_DIRECTIONS), "center"),
                ("data-stretch", LABEL_STRETCH_MODES, "follow")):
            raw = elem.get(attr)
            if raw is not None and raw.strip().lower() not in allowed:
                out.append(Finding(
                    check_id="label-bad-attribute",
                    severity="error",
                    message=f"{eid}: {attr}={raw!r} is not one of "
                            + ", ".join(allowed),
                    detail=(f"The app reads an unknown {attr} as {default!r}, "
                            "so the label is placed as if the attribute were "
                            "missing."),
                    element_id=eid,
                ))
    return out


def check_port_approach(text: str, path: Path,
                        profile: LibraryProfile) -> list[Finding]:
    """A port's ``data-approach`` is not a direction the app knows.

    The app ignores an unknown value and infers the direction from the
    viewBox edge instead, which for an interior port (the reason to write
    the attribute) is no direction at all: a curved wire then leaves it
    in a straight line instead of along the lead.
    """
    import xml.etree.ElementTree as ET

    from diagrammer.models.component_def import PORT_APPROACHES
    try:
        root = ET.fromstring(text)
    except ET.ParseError:
        return []
    out: list[Finding] = []
    for elem in root.iter():
        eid = elem.get("id", "")
        raw = elem.get("data-approach")
        if not eid.startswith("port:") or raw is None:
            continue
        if raw.strip().lower() in PORT_APPROACHES:
            continue
        out.append(Finding(
            check_id="port-bad-approach",
            severity="error",
            message=(f"{eid}: data-approach={raw!r} is not one of "
                     + ", ".join(PORT_APPROACHES)),
            detail=("The app ignores the value and infers the port's "
                    "direction from the viewBox edge, so wires may leave "
                    "the port the wrong way."),
            element_id=eid,
        ))
    return out


def check_port_kinds(text: str, path: Path,
                     profile: LibraryProfile) -> list[Finding]:
    """A port names a kind (``data-kind``) its library's mode does not
    declare (modes phase 3).

    The app reads any kind, so nothing breaks: but an undeclared kind starts
    no particular wire style and mates only with the identical id, so a
    typo (``kf52``) silently turns the kind off. Only checked in a library a
    mode manifest declares; a user's own folder has nothing to check
    against.
    """
    if profile.port_kinds is None:
        return []
    import xml.etree.ElementTree as ET
    try:
        root = ET.fromstring(text)
    except ET.ParseError:
        return []  # check_parse already reported it
    out: list[Finding] = []
    for elem in root.iter():
        eid = elem.get("id", "")
        kind = (elem.get("data-kind") or "").strip()
        if not eid.startswith("port:") or not kind:
            continue
        if kind in profile.port_kinds:
            continue
        known = ", ".join(sorted(profile.port_kinds)) or "none"
        x = float(elem.get("cx", elem.get("x", "0")) or 0)
        y = float(elem.get("cy", elem.get("y", "0")) or 0)
        out.append(Finding(
            check_id="port-kind-unknown",
            severity="warning",
            message=f"{eid}: data-kind={kind!r} is not a port kind of "
                    f"{profile.label}'s mode",
            detail=("The mode manifest says what a port kind means: the "
                    "wire style a wire drawn from it starts with, and the "
                    "kinds it mates with. An undeclared kind does neither, "
                    "so a typo silently turns it off. Declare it under "
                    "port_kinds in the mode's manifest (docs/modes.md), or "
                    f"use a declared one: {known}."),
            markers=(Marker(kind="point", coords=(x, y), label=eid),),
            element_id=eid,
            data={"kind": kind},
        ))
    return out


def _stroke_ends(body: str) -> list[tuple[tuple[float, float], str]]:
    """Both ends of every straight ``<line>``, ``<polyline>`` and M/L/H/V
    ``<path>`` in ``body``, each with its tag name."""
    out: list[tuple[tuple[float, float], str]] = []
    for m in re.finditer(r"<line\b([^>]*)>", body):
        a = m.group(1)
        out += [((T.line_attr(a, "x1"), T.line_attr(a, "y1")), "line"),
                ((T.line_attr(a, "x2"), T.line_attr(a, "y2")), "line")]
    for m in re.finditer(r'<polyline\b[^>]*\bpoints="([^"]+)"', body):
        n = [float(v) for v in re.findall(T.NUM, m.group(1))]
        if len(n) >= 4:
            out += [((n[0], n[1]), "polyline"), ((n[-2], n[-1]), "polyline")]
    for m in re.finditer(r'<path\b[^>]*\bd="([^"]+)"', body):
        ends = T.simple_path_ends(m.group(1))
        if ends:
            out += [((ends[0], ends[1]), "path"), ((ends[2], ends[3]), "path")]
    return out


def check_lead_in_artwork(text: str, path: Path,
                          profile: LibraryProfile) -> list[Finding]:
    """A straight stroke in ``artwork`` that ends on a port: a lead drawn in
    the wrong layer.

    It looks exactly like a lead, so the part reads fine on its own. But only
    the lead layers take the attached wire's colour, are shortened for its
    corner rounding, and paint beneath the outline, so a coloured wire turns
    black at this port. When the check was added it flagged only the double
    circulator (CIRC2_2X) in the shipped tree.
    """
    span = T.group_body(text, "artwork")
    if span is None:
        return []
    ports = T.ports_from_text(text)
    if not ports:
        return []
    out: list[Finding] = []
    seen: set[str] = set()
    for (ex, ey), tag in _stroke_ends(text[span[0]:span[1]]):
        for pid, px, py in ports:
            if pid in seen:
                continue
            if abs(ex - px) > T.ENDPOINT_TOL or abs(ey - py) > T.ENDPOINT_TOL:
                continue
            seen.add(pid)
            out.append(Finding(
                check_id="lead-in-artwork",
                severity="warning",
                message=(f"a <{tag}> in artwork ends on {pid} at "
                         f"({px:g},{py:g}): a lead outside the leads layer"),
                detail=("Only strokes in \"leads\" (or leads-left/right/top/"
                        "bottom) take the attached wire's colour, are "
                        "shortened for its corner rounding, and paint under "
                        "the outline. This one stays black when a coloured "
                        "wire is attached. Move it into the leads layer as a "
                        "<line> or <path> drawn from the port."),
                markers=_port_markers(ports, pid),
                data={"port": pid, "x": px, "y": py},
            ))
    return out


#: Run order. ``check_parse`` is first because a file the app cannot load makes
#: every other result meaningless; the rest are grouped structure, then ports,
#: then leads, then style, which is also roughly how a reader wants them.
ALL_CHECKS = (
    check_parse,
    check_layer_wrapper,
    check_mangled_ids,
    check_degraded_primitives,
    check_duplicate_upright,
    check_label_slots,
    check_phantom_stretch,
    check_lead_like_layer,
    check_viewbox,
    check_artwork_layer,
    check_ports_exist,
    check_port_on_edge,
    check_port_grid,
    check_port_names,
    check_port_approach,
    check_port_kinds,
    check_lead_endpoints,
    check_lead_in_artwork,
    check_lead_width,
    check_lead_linecap,
    check_artwork_linecap,
    check_near_black,
    check_stray_anchors,
)


def run_checks(text: str, *, path: Path,
               profile: LibraryProfile) -> list[Finding]:
    """Run every check, worst findings first.

    A ``parse-failure`` short-circuits the rest: the remaining checks read the
    same document and would pile unrelated noise on top of the one fault the
    user has to fix first.
    """
    findings: list[Finding] = []
    for check in ALL_CHECKS:
        got = check(text, path, profile)
        findings.extend(got)
        if check is check_parse and got:
            break
    findings = [f for f in findings if f.check_id not in profile.ignored_checks]
    return sorted(findings, key=lambda f: (f.rank, f.check_id, f.message))
