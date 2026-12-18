"""Check the user's mode manifests, and the libraries they declare.

``python -m diagrammer.modes check`` (and the MCP server's
``check_library``) run this. The app itself never refuses a manifest: a
broken one is logged and skipped (:func:`diagrammer.modes.load_modes`), and
that is too quiet for someone who has just written one. This says what was
skipped and why, and then what the app *will* do with each mode that
loaded: which folders it found for each library, which libraries pair as
twins, and whether the twins agree.

The parts themselves are checked by :mod:`diagrammer.svglint`, which reads
these manifests for a user's library (``svglint.profiles.manifest_profiles``).

Like the rest of :mod:`diagrammer.modes`, no Qt.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path

from diagrammer import modes as _modes
from diagrammer.modes import (
    Mode,
    builtin_modes,
    checked_modes,
    load_modes_report,
)


@dataclass(frozen=True)
class ManifestFinding:
    #: ``error`` (the manifest or a part of it is ignored), ``warning``
    #: (it loads, but probably not as meant) or ``info``.
    severity: str
    message: str
    where: str = ""

    def line(self) -> str:
        tag = {"error": "FAIL", "warning": "warn"}.get(self.severity, "info")
        where = f"{self.where}: " if self.where else ""
        return f"{tag} {where}{self.message}"


def default_component_roots() -> list[Path]:
    """Where the app looks for libraries: the user's overlay, the shipped
    tree, and the enabled Additional Library Folders from
    ``~/.diagrammer/settings.json`` (read as JSON, so no Qt)."""
    from diagrammer.models.overrides import default_overlay_root
    roots = [default_overlay_root(),
             Path(__file__).resolve().parent.parent / "components"]
    roots += [d for d in _modes.library_folder_dirs() if d not in roots]
    return [r for r in roots if r.is_dir()]


def find_library(name: str, roots: Iterable[Path]) -> Path | None:
    """The folder holding library *name* (a top-level folder of a root,
    case-insensitive, as the library panel matches it), or None."""
    folded = name.casefold()
    for root in roots:
        try:
            children = list(root.iterdir())
        except OSError:
            continue
        for child in children:
            if child.is_dir() and child.name.casefold() == folded:
                return child
    return None


def _is_users(mode: Mode) -> bool:
    return mode.origin == "user" or bool(mode.extended_by)


def check_manifests(user_dir: Path | None = None,
                    roots: Sequence[Path] | None = None, *,
                    twins: bool = True,
                    extra_dirs: Sequence[Path] = ()) -> list[ManifestFinding]:
    """Everything worth saying about the user's manifests in *user_dir*
    (default: ``~/.diagrammer/modes/`` and the top level of each enabled
    Additional Library Folder, as the app reads them), with libraries
    looked up under *roots* (default :func:`default_component_roots`).
    *extra_dirs* are read after those: a library folder not registered yet,
    whose mode file sits at its top level."""
    folder = _modes.user_modes_dir() if user_dir is None else user_dir
    roots = default_component_roots() if roots is None else list(roots)
    out: list[ManifestFinding] = []
    # With no folder named, every place the app reads mode files from.
    modes, problems = load_modes_report(user_dir, extra_dirs=extra_dirs)
    out.extend(ManifestFinding("error", p) for p in problems)
    shipped_owner = {lib.name.casefold(): m.id
                     for m in builtin_modes() for lib in m.libraries}
    shipped = {m.id: m for m in builtin_modes()}
    owner: dict[str, str] = {}
    for mode in modes:
        for lib in mode.libraries:
            owner.setdefault(lib.name.casefold(), mode.id)

    mine = [m for m in modes if _is_users(m)]
    if not mine and not problems:
        out.append(ManifestFinding(
            "info", "no mode manifests in " + (str(folder) if user_dir
            else ", ".join(str(d) for d in _modes.manifest_dirs()))))
    for mode in mine:
        where = str(mode.extended_by[-1] if mode.extended_by else mode.path)
        how = ("extends the shipped mode" if mode.extended_by
               and mode.origin == "builtin" else
               "replaces the shipped mode" if mode.id in shipped
               else "adds the mode")
        out.append(ManifestFinding(
            "info", f"{how} {mode.id!r} ({mode.name}): presentations "
            + ", ".join(f"{p.id} ({', '.join(l.name for l in p.libraries) or 'no libraries'})"
                        for p in mode.presentations), where))
        if mode.id in shipped and not mode.extended_by:
            out.append(ManifestFinding(
                "warning", "a whole copy of a shipped manifest stops "
                "following it when the app is updated; to add a "
                f"presentation, style or port kind, write 'extends: "
                f"{mode.id}' with only the new entries", where))
        seen: set[str] = set()
        for pres in mode.presentations:
            pw = f"{where}: presentations.{pres.id}"
            if not pres.libraries and not mode.show_all_libraries:
                out.append(ManifestFinding(
                    "warning", "no libraries: choosing this presentation "
                    "shows only shared and undeclared folders", pw))
            for lib in pres.libraries:
                key = lib.name.casefold()
                lw = f"{pw}.libraries.{lib.name}"
                if key in seen:
                    out.append(ManifestFinding(
                        "warning", "listed in two presentations of this "
                        "mode; the first one owns it", lw))
                seen.add(key)
                if key in shipped_owner and shipped_owner[key] != mode.id:
                    out.append(ManifestFinding(
                        "warning", f"a shipped library of "
                        f"{shipped_owner[key]!r}; it keeps that mode's "
                        "conventions here. To borrow it in a document, use "
                        "the library panel's 'show other modes' instead",
                        lw))
                elif owner.get(key, mode.id) != mode.id:
                    out.append(ManifestFinding(
                        "warning", f"also declared by mode {owner[key]!r}, "
                        "which wins", lw))
                if key in shipped_owner:
                    continue
                found = find_library(lib.name, roots)
                if found is None:
                    out.append(ManifestFinding(
                        "warning", "no folder of this name in "
                        + ", ".join(str(r) for r in roots)
                        + "; add the folder that holds it under Settings ▸ "
                        "Libraries ▸ Additional Library Folders", lw))
                else:
                    n = sum(1 for _ in found.rglob("*.svg"))
                    out.append(ManifestFinding(
                        "info", f"found {found} ({n} part(s))", lw))
                if lib.lead_width is None and mode.leads == "required":
                    out.append(ManifestFinding(
                        "info", "no lead_width: svglint will not check "
                        "lead weights in this library", lw))
        if mode.wire_styles and not any(s.default for s in mode.wire_styles):
            out.append(ManifestFinding(
                "info", f"no default wire style; new wires start as "
                f"{mode.wire_styles[0].name!r}", where))
        if twins:
            out.extend(_twin_findings(mode, roots, where))
    return out


def _twin_findings(mode: Mode, roots: Sequence[Path],
                   where: str) -> list[ManifestFinding]:
    """Run the twin check over *mode*'s twin set, as far as its folders are
    found. Parts pair by their path inside each library folder."""
    checked = next((m for m in checked_modes([mode])), mode)
    if not checked.is_twin_set:
        return []
    libs = [p.libraries[0].name for p in checked.twin_presentations
            if p.libraries]
    found = {lib: find_library(lib, roots) for lib in libs}
    present = {lib: f for lib, f in found.items() if f is not None}
    out = [ManifestFinding("info", "twin set: " + " ⇄ ".join(libs), where)]
    if len(present) < 2:
        return out
    # Absolute folders, so twins may sit in different places (a new
    # presentation's library beside the shipped tree); only this set's
    # libraries are given, so each pairs with the others.
    from diagrammer.svglint.twins import check_twins
    findings = check_twins(Path("/"), [str(f) for f in present.values()])
    errors = [t for t in findings if t.finding.severity == "error"]
    lonely = [t for t in findings if t.finding.check_id == "no-twin"]
    for t in errors:
        out.append(ManifestFinding("error", t.finding.message, str(t.path)))
    if lonely:
        out.append(ManifestFinding(
            "info", f"{len(lonely)} part(s) without a twin (Convert to "
            "Library leaves those as they are)", where))
    if not errors:
        out.append(ManifestFinding("info", "twins agree on ports, kinds and "
                                   "label slots", where))
    return out


def main(argv: Sequence[str] | None = None) -> int:
    import argparse
    ap = argparse.ArgumentParser(
        prog="python -m diagrammer.modes",
        description=("Check the user's mode manifests (~/.diagrammer/modes/ "
                     "and the registered library folders, plus FOLDER) and "
                     "the libraries they declare."))
    sub = ap.add_subparsers(dest="cmd", required=True)
    chk = sub.add_parser("check", help="check user manifests")
    chk.add_argument("folder", nargs="?", type=Path,
                     help=("your library folder, with its mode file at the "
                           "top level: read as the app will once you add it "
                           "(its libraries are looked up there too)"))
    chk.add_argument("--components", action="append", type=Path,
                     help=("a folder holding library folders; repeat. "
                           "Default: the user's overlay, the shipped tree "
                           "and the Additional Library Folders"))
    chk.add_argument("--quiet", action="store_true",
                     help="only print warnings and errors")
    args = ap.parse_args(argv)
    roots = args.components
    extra: list[Path] = []
    if args.folder is not None:
        folder = args.folder.expanduser()
        extra = [folder]
        if roots is None:
            roots = default_component_roots()
            if folder not in roots:
                roots.append(folder)
    findings = check_manifests(None, roots, extra_dirs=extra)
    for f in findings:
        if args.quiet and f.severity == "info":
            continue
        print(f.line())
    errors = sum(f.severity == "error" for f in findings)
    warnings = sum(f.severity == "warning" for f in findings)
    print(f"\n{errors} error(s), {warnings} warning(s)")
    return 1 if errors else 0


__all__ = ["ManifestFinding", "check_manifests", "default_component_roots",
           "find_library", "main"]
