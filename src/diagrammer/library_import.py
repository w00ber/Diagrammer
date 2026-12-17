"""Import a library bundle: the zip Claude hands back, or a folder the user
keeps, installed in one step.

A bundle holds one or more library folders (component SVGs), and for a new
mode or presentation its manifest (``*.yaml``), usually with a ``STYLE.md``
and the generator that drew the parts. The app reads mode files at the top
level of every registered library folder (:func:`diagrammer.modes.
manifest_dirs`), so the bundle stays one folder that moves between
computers and versions whole. File ▸ Import Library… (a zip) and Library ▸
Use Library Folder… (a folder):

1. :func:`read_bundle` reads the source without writing anything, finds
   the library folders and the manifests, and checks each manifest loads
   (:class:`ImportPlan`, with ``problems`` that stop the import).
2. The app shows the plan; on OK :func:`install` either copies the bundle
   to ``~/.diagrammer/libraries/<name>/`` with the manifests at its top
   level, or (a folder whose manifests already sit at its top level, the
   user's choice) uses it where it is. A file in ``~/.diagrammer/modes/``
   that would shadow one of the manifests is renamed
   ``<name>.yaml.bak-<time>``, which the loader ignores.
3. The app registers the folder as an Additional Library Folder, re-reads
   modes and libraries, and :func:`validate` reports the manifest check and
   svglint over what was installed.

Nothing in a bundle is run: a generator script is copied, never executed.
A zip is read defensively (no absolute paths or ``..``, no links, bounded
size). No Qt, so it is tested without a window.
"""

from __future__ import annotations

import re
import shutil
import stat
import time
import zipfile
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

from diagrammer import modes as _modes

#: A bundle larger than this is refused (bytes, uncompressed).
MAX_BYTES = 200 * 1024 * 1024
MAX_FILES = 20000

_MANIFEST_SUFFIXES = (".yaml", ".yml")
_SKIP_PARTS = ("__MACOSX", "__pycache__")


def libraries_home() -> Path:
    """``~/.diagrammer/libraries/``: where imported bundles live."""
    return Path.home() / ".diagrammer" / "libraries"


class BundleError(ValueError):
    """A bundle that cannot be read at all."""


@dataclass
class ImportPlan:
    source: Path
    #: the bundle's name, and the folder it installs to.
    name: str
    dest: Path
    #: library folders (top-level folders of the bundle holding SVGs), with
    #: their part counts.
    libraries: dict[str, int] = field(default_factory=dict)
    #: manifest file name -> text.
    manifests: dict[str, str] = field(default_factory=dict)
    #: manifest file name -> what it does ("adds mode 'brewing'").
    manifest_notes: dict[str, str] = field(default_factory=dict)
    #: every other file: bundle-relative path -> bytes.
    files: dict[str, bytes] = field(default_factory=dict)
    #: manifests already in ~/.diagrammer/modes/ that this would replace.
    replaces_manifests: list[str] = field(default_factory=list)
    #: True when ``dest`` already exists (an earlier import of it).
    replaces_bundle: bool = False
    #: a folder source: the folder that holds the library folders (the
    #: source, less any wrapper folder), which "use in place" registers.
    root: Path | None = None
    #: manifests below the top level, which a library folder used in
    #: place would not have read (an import copies them to the top).
    nested_manifests: list[str] = field(default_factory=list)
    #: what stops the import.
    problems: list[str] = field(default_factory=list)
    #: worth saying, does not stop it.
    warnings: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.problems and bool(self.libraries or self.manifests)

    @property
    def can_use_in_place(self) -> bool:
        """A folder whose mode files the app would read where they are."""
        return self.root is not None and not self.nested_manifests

    def summary(self, *, in_place: bool = False) -> str:
        """The plan in words, for the confirmation dialog."""
        lines = []
        if self.libraries:
            lines.append("Libraries:")
            lines += [f"  {n} ({c} part{'s' if c != 1 else ''})"
                      for n, c in self.libraries.items()]
        if self.manifests:
            lines.append("Modes:")
            lines += [f"  {self.manifest_notes.get(m, m)} ({m})"
                      for m in self.manifests]
        if in_place and self.root is not None:
            lines.append(f"Used where it is: {self.root} (keep it there; "
                         "changes to it show up on Refresh Libraries)")
        else:
            lines.append(f"Installs to: {self.dest}")
            if self.replaces_bundle:
                lines.append("Replaces the earlier import of the same name.")
        for m in self.replaces_manifests:
            lines.append(f"Replaces your ~/.diagrammer/modes/{m} (kept as a "
                         "backup beside it).")
        lines += [f"Note: {w}" for w in self.warnings]
        lines += [f"Cannot import: {p}" for p in self.problems]
        return "\n".join(lines)


def _safe_name(text: str) -> str:
    name = re.sub(r"[^A-Za-z0-9._ -]+", "_", text).strip(" ._")
    return name or "library"


def _entries_from_zip(path: Path) -> dict[str, bytes]:
    try:
        zf = zipfile.ZipFile(path)
    except (OSError, zipfile.BadZipFile) as exc:
        raise BundleError(f"{path.name} is not a readable zip ({exc})") from exc
    out: dict[str, bytes] = {}
    total = 0
    with zf:
        infos = zf.infolist()
        if len(infos) > MAX_FILES:
            raise BundleError(f"{path.name} holds more than {MAX_FILES} files")
        for info in infos:
            if info.is_dir():
                continue
            mode = info.external_attr >> 16
            if stat.S_ISLNK(mode):
                continue
            rel = PurePosixPath(info.filename.replace("\\", "/"))
            if rel.is_absolute() or ".." in rel.parts or (
                    rel.parts and ":" in rel.parts[0]):
                raise BundleError(f"{path.name} has an unsafe path: "
                                   f"{info.filename}")
            total += info.file_size
            if total > MAX_BYTES:
                raise BundleError(f"{path.name} is larger than "
                                   f"{MAX_BYTES // (1024 * 1024)} MB")
            out[rel.as_posix()] = zf.read(info)
    return out


def _entries_from_folder(path: Path) -> dict[str, bytes]:
    out: dict[str, bytes] = {}
    total = 0
    for f in sorted(path.rglob("*")):
        if f.is_symlink() or not f.is_file():
            continue
        total += f.stat().st_size
        if total > MAX_BYTES or len(out) >= MAX_FILES:
            raise BundleError(f"{path.name} is too large to import")
        out[f.relative_to(path).as_posix()] = f.read_bytes()
    return out


def _skipped(rel: str) -> bool:
    parts = rel.split("/")
    return any(p.startswith(".") or p in _SKIP_PARTS for p in parts)


def _strip_wrapper(entries: dict[str, bytes], known: set[str]
                   ) -> tuple[dict[str, bytes], str]:
    """Drop folders that only wrap the bundle (``brewing/BREW_2pt/...``
    zipped as one folder), until a level holds a library or files. Returns
    the entries and the prefix dropped (``"brewing/"`` or ``""``)."""
    prefix = ""
    while entries:
        tops = {rel.split("/", 1)[0] for rel in entries}
        if len(tops) != 1:
            break
        top = tops.pop()
        if any("/" not in rel for rel in entries):
            break                   # files at this level: it is the root
        if top.casefold() in known:
            break                   # the single top folder is a library
        inner = {rel.split("/", 1)[1]: data for rel, data in entries.items()}
        if not any("/" in rel for rel in inner if rel.endswith(".svg")):
            break                   # SVGs directly inside: top is a library
        entries, prefix = inner, prefix + top + "/"
    return entries, prefix


def read_bundle(source: Path, *, modes_dir: Path | None = None,
                home: Path | None = None) -> ImportPlan:
    """Read *source* (a ``.zip`` or a folder) into an :class:`ImportPlan`.
    Writes nothing."""
    source = Path(source)
    if source.is_dir():
        entries = _entries_from_folder(source)
    elif source.is_file():
        entries = _entries_from_zip(source)
    else:
        raise BundleError(f"{source} does not exist")
    entries = {rel: data for rel, data in entries.items() if not _skipped(rel)}
    modes_dir = _modes.user_modes_dir() if modes_dir is None else modes_dir
    home = libraries_home() if home is None else home

    # Manifests first: the libraries they declare tell where the root is.
    manifest_texts: dict[str, str] = {}
    for rel, data in entries.items():
        if rel.lower().endswith(_MANIFEST_SUFFIXES):
            try:
                manifest_texts[rel] = data.decode("utf-8")
            except UnicodeDecodeError:
                pass
    declared: set[str] = set()
    for text in manifest_texts.values():
        declared.update(n.casefold() for n in re.findall(
            r"^\s{4,}([A-Za-z0-9_.-]+):\s*$", text, re.M))
    known = declared | {lib.name.casefold() for m in _modes.available_modes()
                        for lib in m.libraries}
    entries, prefix = _strip_wrapper(entries, known)

    name = _safe_name(source.stem if source.is_file() else source.name)
    plan = ImportPlan(source=source, name=name, dest=home / name)
    plan.replaces_bundle = plan.dest.exists()
    if source.is_dir():
        plan.root = source / prefix if prefix else source

    for rel, data in entries.items():
        if rel.lower().endswith(_MANIFEST_SUFFIXES):
            try:
                text = data.decode("utf-8")
            except UnicodeDecodeError:
                plan.problems.append(f"{rel} is not UTF-8 text")
                continue
            fname = PurePosixPath(rel).name
            if fname in plan.manifests:
                plan.problems.append(f"two manifests named {fname}")
                continue
            plan.manifests[fname] = text
            if "/" in rel:
                plan.nested_manifests.append(rel)
            continue
        plan.files[rel] = data
        if rel.endswith(".svg") and "/" in rel:
            top = rel.split("/", 1)[0]
            plan.libraries[top] = plan.libraries.get(top, 0) + 1
    plan.libraries = dict(sorted(plan.libraries.items(),
                                 key=lambda kv: kv[0].casefold()))
    loose = [rel for rel in plan.files
             if rel.endswith(".svg") and "/" not in rel]
    if loose:
        plan.warnings.append(
            f"{len(loose)} part(s) sit outside any library folder and will "
            "show under the bundle's own name")

    _check_manifests(plan, modes_dir)
    if not plan.libraries and not plan.manifests:
        plan.problems.append("no component SVGs and no mode manifest in it")
    return plan


def _check_manifests(plan: ImportPlan, modes_dir: Path) -> None:
    """Load each manifest as the app will (from the library folder, after
    the user's ``~/.diagrammer/modes/``) and say what it does; a manifest
    that would be skipped stops the import. A file in the modes folder
    that would shadow one of them (the same file name, or the same mode
    ``id``) is listed to be backed up."""
    import tempfile
    lib_names = {n.casefold() for n in plan.libraries}
    ids = {}
    for fname, text in plan.manifests.items():
        try:
            data = _modes._map(_modes._load_yaml(text, fname), fname)
        except _modes.ManifestError:
            continue
        if data.get("extends") is None and data.get("id") is not None:
            ids[str(data.get("id"))] = fname
    with tempfile.TemporaryDirectory() as tmp:
        mine, theirs = Path(tmp) / "modes", Path(tmp) / "bundle"
        mine.mkdir()
        theirs.mkdir()
        for f in _modes._manifest_files(modes_dir):
            shadow = f.name in plan.manifests
            if not shadow and ids:
                try:
                    shadow = str(_modes._read_user_manifest(f).get("id")) in ids
                except _modes.ManifestError:
                    shadow = False
            if shadow:
                plan.replaces_manifests.append(f.name)
            else:
                shutil.copy(f, mine / f.name)
        before = {m.id: m for m in _modes.load_modes_report(
            mine, extra_dirs=())[0]}
        for fname, text in plan.manifests.items():
            (theirs / fname).write_text(text, encoding="utf-8")
        after, problems = _modes.load_modes_report(mine, extra_dirs=[theirs])
        trial = theirs
    for problem in problems:
        for fname in plan.manifests:
            where = str(trial / fname)
            if where in problem:
                plan.problems.append(problem.replace(where, fname))
                break
    by_file: dict[str, list[str]] = {}
    for mode in after:
        sources = [p.name for p in (mode.path, *mode.extended_by)
                   if p is not None]
        for fname in plan.manifests:
            if fname not in sources:
                continue
            if mode.extended_by and fname in [p.name for p in mode.extended_by]:
                new = [p.name for p in mode.presentations
                       if p.id not in {q.id for q in getattr(
                           before.get(mode.id), "presentations", ())}]
                note = (f"adds {', '.join(new)} to {mode.name}" if new
                        else f"extends {mode.name}")
            elif mode.id in before and before[mode.id].origin == "builtin":
                note = f"replaces the shipped mode {mode.name}"
            else:
                note = f"adds the mode {mode.name}"
            by_file.setdefault(fname, []).append(note)
            shipped = {b.name.casefold() for m in _modes.builtin_modes()
                       for b in m.libraries}
            for lib in mode.libraries:
                key = lib.name.casefold()
                if key not in lib_names and key not in shipped:
                    plan.warnings.append(
                        f"{fname} declares {lib.name}, which is not in the "
                        "bundle (it must come from elsewhere)")
    for fname in plan.manifests:
        plan.manifest_notes[fname] = "; ".join(dict.fromkeys(
            by_file.get(fname, ["(loads, adds nothing)"])))
    if plan.root is not None and plan.nested_manifests:
        plan.warnings.append(
            "to use this folder where it is, move "
            + ", ".join(plan.nested_manifests) + " to its top level, "
            "beside the library folders; importing a copy does that for you")


@dataclass
class InstallResult:
    dest: Path
    manifests: list[Path]
    backups: list[Path]


def install(plan: ImportPlan, *, in_place: bool = False,
            modes_dir: Path | None = None) -> InstallResult:
    """Write *plan*. The mode files stay with the libraries, at the top of
    the folder the app is then pointed at, where it reads them:

    * a copy (default): the bundle to ``plan.dest`` (an earlier import of
      the same name is replaced), its manifests at the top level;
    * *in_place*: nothing is copied; ``plan.root``, a folder the user keeps
      (a synced folder), is the library folder.

    A file in ``~/.diagrammer/modes/`` that would shadow one of the bundle's
    mode files (``plan.replaces_manifests``) is renamed to
    ``<name>.bak-<time>``, which the loader ignores. Raises on a plan with
    problems, or *in_place* for a zip."""
    if not plan.ok:
        raise BundleError("; ".join(plan.problems) or "nothing to import")
    if in_place and not plan.can_use_in_place:
        raise BundleError("only a folder with its mode files at the top "
                          "level can be used where it is")
    modes_dir = _modes.user_modes_dir() if modes_dir is None else modes_dir
    stamp = time.strftime("%Y%m%d-%H%M%S")
    if in_place:
        dest = plan.root
    else:
        dest = plan.dest
        staging = dest.with_name(dest.name + f".importing-{stamp}")
        staging.mkdir(parents=True)
        try:
            for rel, data in plan.files.items():
                out = staging / rel
                out.parent.mkdir(parents=True, exist_ok=True)
                out.write_bytes(data)
            for fname, text in plan.manifests.items():
                (staging / fname).write_text(text, encoding="utf-8")
            if dest.exists():
                old = dest.with_name(dest.name + f".old-{stamp}")
                dest.rename(old)
                shutil.rmtree(old, ignore_errors=True)
            staging.rename(dest)
        except BaseException:
            shutil.rmtree(staging, ignore_errors=True)
            raise
    backups = []
    for fname in plan.replaces_manifests:
        target = modes_dir / fname
        if target.is_file():
            backup = target.with_name(f"{fname}.bak-{stamp}")
            target.rename(backup)
            backups.append(backup)
    return InstallResult(dest, [dest / f for f in plan.manifests], backups)


def validate(dest: Path, libraries: list[str] | None = None
             ) -> tuple[int, int, str]:
    """``(errors, warnings, text)`` for an installed bundle: the manifest
    check (with *dest* as a library root) and svglint over its library
    folders. Call after :func:`diagrammer.modes.reload_modes`."""
    from diagrammer.modes.check import check_manifests, default_component_roots
    from diagrammer.svglint.batch import scan_paths
    lines: list[str] = []
    roots = default_component_roots()
    if dest not in roots:
        roots.append(dest)
    found = [f for f in check_manifests(roots=roots, twins=True)
             if f.severity != "info" or "twin" in f.message]
    errors = sum(f.severity == "error" for f in found)
    warnings = sum(f.severity == "warning" for f in found)
    lines += [f.line() for f in found]
    folders = [dest / n for n in (libraries or [])
               if (dest / n).is_dir()] or [dest]
    bad = warned = total = 0
    for rep in scan_paths(folders):
        total += 1
        if rep.verdict == "fail":
            bad += 1
            lines.append(f"FAIL {rep.path.relative_to(dest)}: "
                         + "; ".join(f.message for f in rep.errors))
        elif rep.verdict == "warn":
            warned += 1
    lines.append(f"{total - bad - warned} of {total} parts sound, {warned} "
                 f"with warnings, {bad} failing")
    return errors + bad, warnings + warned, "\n".join(lines)


__all__ = ["BundleError", "ImportPlan", "InstallResult", "install",
           "libraries_home", "read_bundle", "validate"]
