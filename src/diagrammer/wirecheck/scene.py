"""Build a :class:`~diagrammer.wirecheck.model.Snapshot` from a live scene.

The only module in :mod:`diagrammer.wirecheck` that touches Qt items; the
checks themselves never see them.
"""

from __future__ import annotations

from dataclasses import dataclass

from diagrammer.modes import twin_partners
from diagrammer.svglint.twins import TWIN_LIBRARIES
from diagrammer.wirecheck.model import End, Snapshot, Twin, Wire


def _end(port) -> End:
    comp = port.component
    cdef = getattr(comp, "component_def", None)
    if cdef is not None:
        from diagrammer.commands.lead_override import can_override
        from diagrammer.commands.wire_style_command import (
            part_library,
            port_kind,
        )
        return End("part", comp.instance_id, port.port_name,
                   _drawn_lead(comp, port), f"{cdef.name}:{port.port_name}",
                   restylable=can_override(comp, port.port_name),
                   port_kind=port_kind(port), library=part_library(port))
    return End("node", getattr(comp, "instance_id", str(id(comp))))


def _drawn_lead(comp, port):
    """The lead at *port* as the wiring checks should see it.

    A lead element that ends at the port is drawn in the colour of the wire
    on it (``ComponentItem._compute_lead_colors``), so its colour can never
    disagree with that wire and is not reported: ``None``. Only its width
    still speaks for the library it came from. A colour the user set on
    the lead themselves wins over the wire's, so that one is kept.
    """
    from diagrammer.commands.connect_command import lead_style_at
    from diagrammer.commands.lead_override import can_override, lead_override_at
    style = lead_style_at(port)
    if style is None or not can_override(comp, port.port_name):
        return style
    if "color" in lead_override_at(comp, port.port_name):
        return style
    from diagrammer.models.lead_style import LeadStyle
    return LeadStyle(style.width, None)


def snapshot(scene) -> Snapshot:
    """Every wire in *scene*, with what each end is attached to, and the
    twin of every part that has one (so swap fixes can be offered)."""
    from diagrammer.items.component_item import ComponentItem
    from diagrammer.items.connection_item import ConnectionItem
    wires: dict[str, Wire] = {}
    twins: dict[str, Twin] = {}
    library = getattr(scene, "library", None)
    profile = getattr(scene, "profile", None)
    for item in scene.items():
        if isinstance(item, ComponentItem) and library is not None:
            twin = part_twin(library, item.library_key)
            if twin is not None:
                twins[item.instance_id] = twin
        if not isinstance(item, ConnectionItem):
            continue
        a, b = _end(item.source_port), _end(item.target_port)
        sw, sc, sname = _style_values(item, a, b, profile)
        wires[item.instance_id] = Wire(
            id=item.instance_id,
            a=a,
            b=b,
            width=float(item.line_width),
            color=item.line_color.name(),
            deliberate=bool(getattr(item, "style_deliberate", False)),
            kinds_ok=bool(getattr(item, "kinds_ok", False)),
            style_width=sw,
            style_color=sc,
            style_name=sname,
        )
    lib, peers = norm_libraries(profile)
    return Snapshot(wires, twins, norm_width(profile), lib, peers)


def norm_width(profile) -> float | None:
    """The lead width of the document's presentation (its first library),
    or None when it has none (Open mode, no profile)."""
    from diagrammer.modes.profile import resolve
    try:
        _mode, pres = resolve(profile)
    except Exception:       # a broken user manifest must not stop the check
        return None
    if pres is None or not pres.libraries:
        return None
    w = pres.libraries[0].lead_width
    return float(w) if w else None


def norm_libraries(profile) -> tuple[str | None, tuple[str, ...]]:
    """The presentation's own library and every library of its mode's
    presentations; ``(None, ())`` without a profile or in Open mode."""
    from diagrammer.modes.profile import resolve
    try:
        mode, pres = resolve(profile)
    except Exception:       # a broken user manifest must not stop the check
        return None, ()
    if mode is None or pres is None or not pres.libraries:
        return None, ()
    peers = tuple(lib.name for p in mode.presentations for lib in p.libraries)
    return pres.libraries[0].name, peers


def _style_values(conn, a: End, b: End, profile
                  ) -> tuple[float | None, str | None, str]:
    """``(width, colour, name)`` that *conn*'s wire style itself sets,
    ``None`` for what it leaves to the leads. A width scale is applied to
    the leads at the wire's own ends when they agree."""
    from diagrammer.modes.wire_styles import resolve
    try:
        st = resolve(getattr(conn, "wire_style", None), profile)
    except Exception:  # a broken user manifest must not stop the check
        st = None
    if st is None:
        return None, None, ""
    width = st.width
    if width is None and st.width_scale not in (None, 1.0):
        from diagrammer.wirecheck.model import WIDTH_TOL
        leads = [e.lead.width for e in (a, b)
                 if e.lead is not None and e.lead.width is not None]
        if leads and all(abs(w - leads[0]) <= WIDTH_TOL for w in leads):
            width = leads[0] * st.width_scale
    color = st.color.lower() if st.color else None
    return (float(width) if width is not None else None), color, st.name


def wanted_style(scene, conn) -> tuple[float | None, str | None]:
    """What *conn* should look like: what its wire style sets, else what
    its leads agree on (:func:`expected_style`); ``None`` per attribute
    where neither says. What Regularize Wiring measures a hand edit
    against."""
    lead_w, lead_c = expected_style(scene, conn)
    sw, sc, _n = _style_values(conn, _end(conn.source_port),
                               _end(conn.target_port),
                               getattr(scene, "profile", None))
    return (sw if sw is not None else lead_w,
            sc if sc is not None else lead_c)


def part_twin(library, key: str) -> Twin | None:
    """:func:`twin_key` with the twin's lead at each port."""
    from diagrammer.commands.connect_command import lead_style_of
    tkey = twin_key(library, key)
    if tkey is None:
        return None
    tdef = library.get(tkey)
    return Twin(tkey, tkey.split("/", 1)[0],
                {p.name: lead_style_of(tdef, p) for p in tdef.ports})


# ---------------------------------------------------------------------------
# Live mode helpers (Regularize Wiring, issue #47 stage 2)
# ---------------------------------------------------------------------------

def regularized_style(scene, source, target) -> tuple[float | None, str | None]:
    """``(width, colour)`` a new wire between *source* and *target* should take.

    A part end's lead first (source, then target). A junction end has no lead,
    so it lends the style of a wire already on it — the net's. ``None`` for
    whatever neither end can say, so the caller keeps its default.
    """
    from diagrammer.commands.connect_command import lead_style_at
    width = color = None
    for port in (source, target):
        style = lead_style_at(port)
        if style is not None:
            width = width if width is not None else style.width
            color = color if color is not None else style.color
    for port in (source, target):
        if width is not None and color is not None:
            break
        if getattr(port.component, "component_def", None) is not None:
            continue
        for conn in scene.connections_on_port(port):
            width = width if width is not None else float(conn.line_width)
            color = color if color is not None else conn.line_color.name()
    return width, color


def lead_values(scene, conn) -> dict[str, list]:
    """The distinct lead widths and colours on *conn*'s net, most common
    first: ``{"width": [...], "color": [...]}``. One value means the leads
    agree; several, that they disagree; none, that there are no leads."""
    from diagrammer.wirecheck.checks import _ATTRS, _distinct, nets
    snap = snapshot(scene)
    net = next((n for n in nets(snap) if any(w.id == conn.instance_id
                                              for w in n)), None)
    out: dict[str, list] = {"width": [], "color": []}
    if net is None:
        return out
    for attr in out:
        spec = _ATTRS[attr]
        out[attr] = _distinct(
            [spec["lead"](e.lead) for w in net for e in w.ends()
             if e.kind == "part" and e.lead is not None
             and spec["lead"](e.lead) is not None],
            spec["same"])
    return out


def expected_style(scene, conn) -> tuple[float | None, str | None]:
    """The width and colour *conn*'s leads agree on, or ``None`` per attribute
    when they disagree or there are none. What a hand-set style is measured
    against."""
    vals = lead_values(scene, conn)
    return tuple(v[0] if len(v) == 1 else None
                 for v in (vals["width"], vals["color"]))  # type: ignore[return-value]


def apply_fix(scene, fix, text: str | None = None) -> None:
    """Apply a wirecheck :class:`Fix` to the scene as one undo step.

    Parts first (swaps), then wires, so a wire's new width lands on the
    wire that is by then attached to the swapped-in part.
    """
    from PySide6.QtGui import QColor

    from diagrammer.commands.style_command import ChangeStyleCommand
    from diagrammer.items.connection_item import ConnectionItem
    stack = scene.undo_stack
    stack.beginMacro(text or fix.label)
    try:
        if fix.swaps:
            _apply_swaps(scene, fix.swaps)
        overrides = {k: v for k, v in fix.leads.items()
                     if k[0] not in fix.swaps}
        if overrides:
            _apply_lead_overrides(scene, overrides)
        conns = {i.instance_id: i for i in scene.items()
                 if isinstance(i, ConnectionItem)}
        for wid, attrs in fix.changes.items():
            conn = conns.get(wid)
            if conn is None:
                continue
            for attr, value in attrs.items():
                if attr == "width":
                    stack.push(ChangeStyleCommand(conn, "line_width",
                                                  conn.line_width, float(value)))
                elif attr == "color":
                    stack.push(ChangeStyleCommand(conn, "line_color",
                                                  QColor(conn.line_color),
                                                  QColor(value)))
                elif attr == "deliberate":
                    stack.push(ChangeStyleCommand(conn, "style_deliberate",
                                                  conn.style_deliberate,
                                                  bool(value)))
                elif attr == "kinds_ok":
                    stack.push(ChangeStyleCommand(conn, "kinds_ok",
                                                  conn.kinds_ok, bool(value)))
    finally:
        stack.endMacro()


def _apply_swaps(scene, swaps: dict[str, str]) -> list:
    """Push a :class:`SwapComponentCommand` per ``{instance id: key}``.
    Returns the swapped-in items."""
    from diagrammer.commands.swap_command import SwapComponentCommand
    from diagrammer.items.component_item import ComponentItem
    library = getattr(scene, "library", None)
    by_id = {i.instance_id: i for i in scene.items()
             if isinstance(i, ComponentItem)}
    out = []
    for ref, key in swaps.items():
        item = by_id.get(ref)
        new_def = library.get(key) if library is not None else None
        if item is None or new_def is None:
            continue
        cmd = SwapComponentCommand(scene, item, new_def)
        if cmd.ok:
            scene.undo_stack.push(cmd)
            out.append(cmd.new_item)
    return out


def _apply_lead_overrides(scene, leads: dict) -> None:
    """Per-instance lead overrides, ``{(part id, port): {attr: value}}``."""
    from diagrammer.commands.lead_override import set_lead_override
    from diagrammer.items.component_item import ComponentItem
    by_id = {i.instance_id: i for i in scene.items()
             if isinstance(i, ComponentItem)}
    for (ref, port), attrs in leads.items():
        item = by_id.get(ref)
        if item is not None and attrs:
            set_lead_override(scene.undo_stack, item, port, **attrs)


def swap_fix_for(scene, item):
    """The :class:`Fix` that swaps *item* for its twin, restyling the
    wires that follow its leads; None when it has no twin.

    What the part's context menu does. Unlike the swap fixes the checks
    offer, it is not refused for disturbing another net: the user asked
    for this part.
    """
    from diagrammer.wirecheck.checks import _follow_leads
    from diagrammer.wirecheck.model import Fix
    library = getattr(scene, "library", None)
    if library is None:
        return None
    twin = part_twin(library, item.library_key)
    if twin is None:
        return None
    snap = snapshot(scene)
    leads: dict = {}
    touched: set[str] = set()
    for w in snap.wires.values():
        for e in w.ends():
            if e.kind == "part" and e.ref == item.instance_id:
                tl = twin.leads.get(e.port)
                if tl is not None:
                    leads[(e.ref, e.port)] = {
                        k: v for k, v in (("width", tl.width),
                                          ("color", tl.color)) if v is not None}
                touched.add(w.id)
    changes = _follow_leads(snap.apply(Fix("", leads=leads)), touched)
    return Fix(f"Swap {item.component_def.name} to {twin.library}", changes,
               swaps={item.instance_id: twin.key}, leads=leads, kind="swap")


def convert_diagram(scene, library_name: str) -> tuple[int, list[str]]:
    """Convert to Library for the whole diagram, as one undo step.

    Every part from the other weight library that has a twin in
    *library_name* is swapped for it, and wires that follow the swapped
    leads are restyled with them (deliberate wires are left alone). Parts
    already in *library_name*, or in neither, are untouched.

    Returns ``(parts swapped, names of parts left behind for want of a
    twin)``. Nothing is pushed when nothing would change.
    """
    from diagrammer.items.component_item import ComponentItem
    from diagrammer.wirecheck.checks import _follow_leads
    from diagrammer.wirecheck.model import Fix
    if library_name not in WEIGHT_LIBRARIES:
        raise ValueError(f"not a weight library: {library_name!r}")
    library = getattr(scene, "library", None)
    if library is None:
        return 0, []
    # Only parts of the same twin set swap: Circuits' twins, not JOETEK's.
    partners = twin_partners(library_name)
    snap = snapshot(scene)
    swaps: dict[str, str] = {}
    left: list[str] = []
    for item in scene.items():
        if not isinstance(item, ComponentItem):
            continue
        lib = item.library_key.split("/", 1)[0]
        if lib == library_name or lib not in partners:
            continue
        twin = snap.twins.get(item.instance_id)
        if twin is None or twin.library != library_name:
            left.append(item.component_def.name)
            continue
        swaps[item.instance_id] = twin.key
    if not swaps:
        return 0, sorted(left)
    leads: dict = {}
    touched: set[str] = set()
    for w in snap.wires.values():
        for e in w.ends():
            if e.kind == "part" and e.ref in swaps:
                tl = snap.twins[e.ref].leads.get(e.port)
                if tl is not None:
                    leads[(e.ref, e.port)] = {
                        k: v for k, v in (("width", tl.width),
                                          ("color", tl.color)) if v is not None}
                touched.add(w.id)
    changes = _follow_leads(snap.apply(Fix("", leads=leads)), touched)
    n = len(swaps)
    apply_fix(scene, Fix(f"Convert {n} part{'s' if n != 1 else ''} to "
                         f"{library_name}", changes, swaps=swaps,
                         leads=leads, kind="swap"))
    return n, sorted(left)


def swap_to_twin(scene, item) -> bool:
    """Swap *item* for its twin as one undo step; False when it has none."""
    fix = swap_fix_for(scene, item)
    if fix is None:
        return False
    apply_fix(scene, fix)
    return True


def disagreements_at(scene, ports) -> list:
    """``leads-disagree`` findings (width or colour) and
    ``port-kinds-differ`` warnings on the nets touching *ports*, each fix
    already verified. What the on-canvas notice shows
    after a wire is drawn."""
    from diagrammer.wirecheck.checks import check, verified
    wanted = {c.instance_id for p in ports for c in scene.connections_on_port(p)}
    if not wanted:
        return []
    snap = snapshot(scene)
    out = []
    for f in check(snap):
        if (f.check_id.startswith("leads-disagree")
                or f.check_id == "port-kinds-differ") \
                and wanted & set(f.wire_ids):
            good = tuple(fx for fx in f.fixes if verified(snap, f, fx))
            out.append(type(f)(f.check_id, f.message, f.wire_ids, good, f.data))
    return out


#: Libraries a part can be swapped between, and their lead weight: the twin
#: libraries the mode manifests declare (see ``TWIN_LIBRARIES``).
WEIGHT_LIBRARIES = TWIN_LIBRARIES


def twin_key(library, key: str) -> str | None:
    """The same part in the other weight library, if a safe swap exists.

    Matched by :func:`diagrammer.svglint.twins.find_twin` — the same
    relative path, else a unique file name (the libraries' folders have
    drifted) — and only when the port names agree, or the swap would orphan
    wires. The cross-library twin check (``python -m diagrammer.svglint
    --twins``) keeps the shipped pairs that way. Convert to Library swaps a
    part for this key (:func:`swap_to_twin`).
    """
    from diagrammer.svglint.twins import find_twin
    top, _, rel = key.partition("/")
    if top not in WEIGHT_LIBRARIES or not rel:
        return None
    src = library.get(key)
    if src is None:
        return None
    names = {p.name for p in src.ports}
    for other in twin_partners(top):
        if other == top:
            continue
        rels = {k.partition("/")[2]: k for k in library._by_key
                if k.partition("/")[0].casefold() == other.casefold()}
        match = find_twin(rel, rels)
        cand = rels[match] if match is not None else None
        if cand and {p.name for p in library.get(cand).ports} == names:
            return cand
    return None


def profile_library(scene) -> str | None:
    """The weight library the document's profile names (its presentation's
    library, e.g. PAPER_2pt for Circuits · Paper), or None when the profile
    does not settle it: no profile, Open, or a mode without twins."""
    from diagrammer.modes.profile import weight_library
    return weight_library(getattr(scene, "profile", None), WEIGHT_LIBRARIES)


def diagram_library(scene) -> str | None:
    """The weight library the diagram is drawn in.

    The document profile's when it names one (modes phase 1: the answer to
    "which side is right?" is the document's choice, not a vote). Otherwise
    the library most of the diagram's parts come from, when one holds a
    strict majority over the others; None for a tie or no parts."""
    from collections import Counter

    from diagrammer.items.component_item import ComponentItem
    chosen = profile_library(scene)
    if chosen is not None:
        return chosen
    usage = Counter(i.library_key.split("/", 1)[0] for i in scene.items()
                    if isinstance(i, ComponentItem)
                    and i.library_key.split("/", 1)[0] in WEIGHT_LIBRARIES)
    if not usage:
        return None
    ranked = usage.most_common(2)
    if len(ranked) > 1 and ranked[0][1] == ranked[1][1]:
        return None
    return ranked[0][0]


#: The order fixes are offered in: the part's own fault first.
FIX_KIND_ORDER = {"swap": 0, "lead": 1, "wire": 2}


def _matches_diagram(fix, weight: float) -> bool:
    t = fix.target
    return isinstance(t, (int, float)) and abs(float(t) - weight) <= 0.01


def recommended_fix(scene, finding, fixes=None):
    """The fix to offer first, or None.

    The first, in :data:`FIX_KIND_ORDER`, whose result is the width most of
    the diagram's library uses. With no such fix, a ``wire-<attr>`` finding
    recommends its wire fix — take the lead's value — since the wire is
    the odd one out; a finding about disagreeing leads recommends nothing.
    """
    fixes = list(finding.fixes if fixes is None else fixes)
    by_kind = sorted(fixes, key=lambda fx: FIX_KIND_ORDER.get(fx.kind, 9))
    lib = diagram_library(scene)
    if lib is not None:
        weight = WEIGHT_LIBRARIES[lib]
        best = next((fx for fx in by_kind if _matches_diagram(fx, weight)),
                    None)
        if best is not None:
            return best
    if finding.check_id in ("wire-width", "wire-color"):
        return next((fx for fx in fixes if fx.kind == "wire"), None)
    return None


def ordered_fixes(scene, finding, fixes=None) -> list:
    """*finding*'s fixes (or the subset *fixes*) in the order the notice
    and the Check Wiring panel offer them: the recommended one first
    (:func:`recommended_fix`), then swap to twin, match this part's lead,
    set the wire; within a kind, the one matching the diagram first."""
    fixes = list(finding.fixes if fixes is None else fixes)
    best = recommended_fix(scene, finding, fixes)
    lib = diagram_library(scene)
    weight = WEIGHT_LIBRARIES[lib] if lib is not None else None

    def rank(ix):
        i, fx = ix
        near = weight is not None and _matches_diagram(fx, weight)
        return (fx is not best, FIX_KIND_ORDER.get(fx.kind, 9), not near, i)

    return [fx for _i, fx in sorted(enumerate(fixes), key=rank)]


def swap_hint(scene, finding) -> str:
    """Say which way the diagram leans, and which part would swap to match.

    A recommendation the user can't see the reason for reads as arbitrary,
    so the sentence leads with the reason (what most of the diagram uses).
    With no clear majority it says so and names every part that has a
    version in the other library, rather than guessing.
    """
    from diagrammer.items.component_item import ComponentItem
    library = getattr(scene, "library", None)
    if library is None:
        return ""
    by_id = {i.instance_id: i for i in scene.items()
             if isinstance(i, ComponentItem)}
    snap = snapshot(scene)
    # A wire can be gone by the time the notice asks (deleted, merged).
    refs = sorted({e.ref for wid in finding.wire_ids if wid in snap.wires
                   for e in snap.wires[wid].ends() if e.kind == "part"})
    twins = []                       # (item, its library, twin's library)
    for ref in refs:
        item = by_id.get(ref)
        if item is None:
            continue
        twin = twin_key(library, item.library_key)
        if twin:
            twins.append((item, item.library_key.split("/", 1)[0],
                          twin.split("/", 1)[0]))
    lead = diagram_library(scene)
    if lead is not None:
        if profile_library(scene) == lead:
            from diagrammer.modes.profile import label
            reason = (f"This diagram is drawn for "
                      f"{label(scene.profile)} ({lead}, "
                      f"{WEIGHT_LIBRARIES[lead]:g} pt).")
        else:
            reason = (f"Most of this diagram is {lead} "
                      f"({WEIGHT_LIBRARIES[lead]:g} pt).")
        movers = [it.component_def.name for it, src, dst in twins
                  if src != lead and dst == lead]
        if movers:
            verb = "comes" if len(movers) == 1 else "come"
            return (f"{reason} {', '.join(movers)} {verb} in {lead} too; "
                    "swapping would match.")
        return reason
    if not twins:
        return ""
    return ("No library dominates this diagram. "
            + "; ".join(f"{it.component_def.name} also comes in {dst}"
                        for it, _src, dst in twins) + ".")


def hidden_after_convert(categories, hidden: set[str],
                         library_name: str) -> set[str]:
    """``hidden_libraries`` once the panel follows a convert to
    *library_name* (Settings ▸ Library, "Switch the library panel…").

    The other weight libraries are hidden and *library_name* is shown, so
    the panel offers parts at the weight the diagram is now drawn in.
    Folders the user had hidden carry across: a folder of the target shows
    iff the same folder of a library being hidden was showing. When none of
    the other weight libraries was showing, the target is left as the user
    set it, unless it too was wholly hidden, in which case all of it shows.
    Every category outside the weight libraries (FLAIR, CRYO_WIRING_6pt,
    which is Circuits' Lab and has no twins, flowchart, custom paths)
    keeps its state.
    """
    if library_name not in WEIGHT_LIBRARIES:
        raise ValueError(f"not a weight library: {library_name!r}")
    cats = list(categories)

    def split(cat: str) -> tuple[str, str]:
        top, _, rest = cat.partition("/")
        return top, rest

    partners = twin_partners(library_name)
    others = [c for c in cats
              if split(c)[0] in partners and split(c)[0] != library_name]
    target = [c for c in cats if split(c)[0] == library_name]
    shown_rel = {split(c)[1] for c in others if c not in hidden}
    others_rel = {split(c)[1] for c in others}
    out = set(hidden) | set(others)
    if shown_rel:
        for c in target:
            rel = split(c)[1]
            if rel in others_rel and rel not in shown_rel:
                out.add(c)
            else:
                out.discard(c)
    elif all(c in hidden for c in target):
        out.difference_update(target)
    return out


# ---------------------------------------------------------------------------
# Regularize Now (Routing ▸ Regularize Now…)
# ---------------------------------------------------------------------------

#: Findings Regularize Now never acts on: a port-kind warning's only fix is
#: to keep it, which is a judgement, not a regularization.
_NOT_REGULARIZED = {"port-kinds-differ", "wire-width-norm",
                    "part-library-norm"}


@dataclass(frozen=True)
class RegularizePlan:
    """What Regularize Now would do to a diagram, before it does it.

    ``fix`` is every change folded into one :class:`Fix` (one undo step);
    ``lines`` say what changes, one per wire or part; ``wire_ids`` and
    ``part_ids`` are what the preview highlights. ``unresolved`` are the
    findings with no recommended fix (leads that disagree with no answer in
    the diagram's library, wires joined at junctions with no lead to follow):
    a decision, left to Check Wiring. ``kept`` counts the wires that would
    be flagged but are marked as kept on purpose, and so are left alone.
    """

    fix: object
    lines: tuple[str, ...]
    wire_ids: frozenset
    part_ids: frozenset
    unresolved: tuple = ()
    kept: int = 0

    @property
    def empty(self) -> bool:
        return not (self.fix.changes or self.fix.swaps or self.fix.leads)


def regularize_plan(scene, *, include_kept: bool = False) -> RegularizePlan:
    """Every fix Check Wiring would recommend, folded into one.

    Per finding, the fix :func:`recommended_fix` puts first among those
    :func:`~diagrammer.wirecheck.verified` passes — the same choice the
    Check Wiring panel preselects — so Regularize Now is exactly "accept
    every recommendation". The picks are combined with
    :func:`~diagrammer.wirecheck.combine`, which re-verifies each against
    the diagram as the earlier ones leave it.

    Wires kept on purpose (``style_deliberate``: a width typed by hand with
    Regularize Wiring on, a rejected finding, a width chosen for leads that
    disagree) are left alone and only counted in ``kept``, unless
    *include_kept*: then they are checked like any other wire, and a kept
    wire the plan restyles loses its mark, since it no longer differs.
    """
    from dataclasses import replace

    from diagrammer.wirecheck.checks import check, combine, rejected, verified
    snap = snapshot(scene)
    kept = len({wid for f in rejected(snap)
                if f.check_id not in _NOT_REGULARIZED
                for wid in f.wire_ids
                if wid in snap.wires and snap.wires[wid].deliberate})
    was_kept = {wid for wid, w in snap.wires.items() if w.deliberate}
    if include_kept and was_kept:
        snap = replace(snap, wires={wid: replace(w, deliberate=False)
                                    for wid, w in snap.wires.items()})
    picks, unresolved = [], []
    for f in check(snap):
        if f.check_id in _NOT_REGULARIZED:
            continue
        good = [fx for fx in f.fixes if verified(snap, f, fx)]
        best = recommended_fix(scene, f, good) if good else None
        if best is None:
            unresolved.append(f)
        else:
            picks.append((f, best))
    fix, _taken = combine(snap, picks, "Regularize wiring now")
    if include_kept:
        for wid, attrs in fix.changes.items():
            if wid in was_kept and "deliberate" not in attrs:
                attrs["deliberate"] = False
    lines, wires, parts = _describe_plan(scene, snap, fix)
    return RegularizePlan(fix, tuple(lines), frozenset(wires),
                          frozenset(parts), tuple(unresolved),
                          0 if include_kept else kept)


def _describe_plan(scene, snap, fix):
    """``(lines, wire ids, part ids)`` for *fix*: one line per changed wire,
    swapped part and overridden lead."""
    from diagrammer.items.component_item import ComponentItem
    from diagrammer.wirecheck.checks import _ATTRS
    names = {i.instance_id: i.component_def.name for i in scene.items()
             if isinstance(i, ComponentItem)}
    lines: list[str] = []
    parts: set[str] = set()
    for ref, key in sorted(fix.swaps.items()):
        parts.add(ref)
        lines.append(f"Swap {names.get(ref, ref)} to {key.split('/', 1)[0]}")
    for (ref, port), attrs in sorted(fix.leads.items()):
        if ref in fix.swaps:
            continue            # the swap already says it
        parts.add(ref)
        what = ", ".join(f"{_ATTRS[a]['word']} {_ATTRS[a]['fmt'](v)}"
                         for a, v in attrs.items() if a in _ATTRS)
        lines.append(f"{names.get(ref, ref)}:{port} lead → {what}")
    wires: set[str] = set()
    for wid, attrs in sorted(fix.changes.items()):
        w = snap.wires.get(wid)
        if w is None:
            continue
        what = []
        for a, v in attrs.items():
            if a not in _ATTRS:
                continue
            spec = _ATTRS[a]
            what.append(f"{spec['word']} {spec['fmt'](spec['wire'](w))} → "
                        f"{spec['fmt'](v)}")
        if attrs.get("deliberate"):
            what.append("kept on purpose")
        if not what:
            continue
        wires.add(wid)
        ends = " – ".join(e.label or e.ref for e in w.ends()
                          if e.kind == "part") or "junction wire"
        lines.append(f"Wire {ends}: {', '.join(what)}")
    return lines, wires, parts


def regularize_now(scene, plan: RegularizePlan | None = None) -> int:
    """Apply *plan* (computed now when None) as one undo step. Returns how
    many wires and parts it changed; nothing is pushed when that is 0."""
    plan = plan if plan is not None else regularize_plan(scene)
    if plan.empty:
        return 0
    apply_fix(scene, plan.fix, "Regularize wiring now")
    return len(plan.wire_ids) + len(plan.part_ids)
