"""A user's own modes, presentations and libraries: loading, validation,
twins, the manifest check and the review sheet (docs/modes.md, "Your own
modes"; docs/guides/new-mode-with-claude.md)."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from diagrammer import modes
from diagrammer.modes.check import check_manifests

COMPONENTS = Path(modes.__file__).resolve().parent.parent / "components"

BREWING = """\
id: brewing
name: Home brewing
order: 60
presentations:
  paper:
    name: Paper
    purpose: notes
    libraries:
      BREW_2pt:
        lead_width: 2
  slides:
    name: Slides
    libraries:
      BREW_3pt:
        lead_width: 3
wire_styles:
  wort:
    name: Wort
    default: true
    color: "#8d6e63"
port_kinds:
  wort:
    name: Wort
    wire_style: wort
"""

POSTER = """\
extends: circuits
presentations:
  poster:
    name: Poster
    purpose: posters
    libraries:
      POSTER_4pt:
        lead_width: 4
"""


def _write(folder: Path, name: str, text: str) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / name
    path.write_text(text, encoding="utf-8")
    return path


def _parts(root: Path) -> Path:
    """BREW_2pt and BREW_3pt holding two shipped twin pairs."""
    for src, dst in (("PAPER_2pt", "BREW_2pt"), ("SLIDES_3pt", "BREW_3pt")):
        out = root / dst / "vessels"
        out.mkdir(parents=True)
        for name in ("CAP1.svg", "CAP1_SHORT.svg"):
            shutil.copy(COMPONENTS / src / "circuits" / "LCR" / name, out)
    return root


# ---------------------------------------------------------------------------
# extends:
# ---------------------------------------------------------------------------

def test_extends_adds_a_presentation_to_a_shipped_mode(tmp_path):
    _write(tmp_path, "circuits-poster.yaml", POSTER)
    got, problems = modes.load_modes_report(tmp_path)
    assert problems == []
    circuits = next(m for m in got if m.id == "circuits")
    assert [p.id for p in circuits.presentations] == [
        "paper", "slides", "lab", "poster"]
    assert circuits.extended_by == (tmp_path / "circuits-poster.yaml",)
    # The rest of the shipped mode is still there, unchanged.
    shipped = next(m for m in modes.builtin_modes() if m.id == "circuits")
    assert circuits.wire_styles == shipped.wire_styles
    assert circuits.presentations[:3] == shipped.presentations
    assert circuits.is_twin_set
    assert modes.twin_partners("POSTER_4pt", [circuits]) == {
        "PAPER_2pt": 2.0, "SLIDES_3pt": 3.0, "POSTER_4pt": 4.0}


def test_extends_merges_styles_and_replaces_by_key(tmp_path):
    _write(tmp_path, "x.yaml", """\
extends: circuits
name: My circuits
wire_styles:
  dashed:
    name: Dashed
    dash: [4, 2]
  signal:
    name: Signal
    color: "#1f6fb2"
""")
    got = modes.load_modes(tmp_path)
    circuits = next(m for m in got if m.id == "circuits")
    assert circuits.name == "My circuits"
    styles = {s.id: s for s in circuits.wire_styles}
    assert styles["dashed"].dash == (4.0, 2.0)
    assert styles["signal"].color == "#1f6fb2"
    assert "solid" in styles and styles["solid"].default


def test_two_extensions_both_apply_and_unknown_target_is_reported(tmp_path):
    _write(tmp_path, "a.yaml", POSTER)
    _write(tmp_path, "b.yaml", POSTER.replace("poster", "banner")
           .replace("POSTER_4pt", "BANNER_6pt"))
    _write(tmp_path, "c.yaml", "extends: nope\n")
    got, problems = modes.load_modes_report(tmp_path)
    circuits = next(m for m in got if m.id == "circuits")
    assert [p.id for p in circuits.presentations][-2:] == ["poster", "banner"]
    assert len(problems) == 1 and "extends 'nope'" in problems[0]


def test_extension_can_extend_a_users_own_mode(tmp_path):
    _write(tmp_path, "brewing.yaml", BREWING)
    _write(tmp_path, "zz-brewing-lab.yaml", """\
extends: brewing
presentations:
  lab:
    name: Lab
    twin: false
    libraries:
      BREW_6pt:
        lead_width: 6
""")
    got = modes.load_modes(tmp_path)
    brewing = next(m for m in got if m.id == "brewing")
    assert [p.id for p in brewing.presentations] == ["paper", "slides", "lab"]
    assert brewing.origin == "user"


# ---------------------------------------------------------------------------
# Validation and twins follow a user's manifest, never for a shipped library
# ---------------------------------------------------------------------------

def test_user_twin_set_is_live_and_shipped_weights_are_pinned(
        isolate_user_modes):
    _write(isolate_user_modes, "brewing.yaml", BREWING)
    _write(isolate_user_modes, "poster.yaml", POSTER.replace(
        "      POSTER_4pt:\n        lead_width: 4\n",
        "      POSTER_4pt:\n        lead_width: 4\n"
        "      SLIDES_3pt:\n        lead_width: 9\n"))
    from diagrammer.svglint.twins import TWIN_LIBRARIES
    from diagrammer.wirecheck.scene import WEIGHT_LIBRARIES
    modes.reload_modes()
    assert TWIN_LIBRARIES["BREW_2pt"] == 2.0
    assert TWIN_LIBRARIES["POSTER_4pt"] == 4.0
    assert TWIN_LIBRARIES["SLIDES_3pt"] == 3.0       # not the user's 9
    assert "BREW_3pt" in WEIGHT_LIBRARIES
    assert modes.twin_partners("BREW_3pt") == {"BREW_2pt": 2.0,
                                               "BREW_3pt": 3.0}
    # The shipped constants are not moved by the user's folder.
    assert modes.twin_libraries() == modes.twin_libraries(
        modes.builtin_modes())


def test_profile_for_reads_a_users_manifest(isolate_user_modes, tmp_path):
    from diagrammer.svglint.profiles import profile_for
    part = tmp_path / "parts" / "BREW_3pt" / "vessels" / "x.svg"
    assert profile_for(part).source == "default"
    _write(isolate_user_modes, "brewing.yaml", BREWING)
    modes.reload_modes()
    prof = profile_for(part)
    assert (prof.name, prof.lead_width, prof.source) == ("BREW_3pt", 3.0,
                                                         "manifest")
    assert prof.port_kinds == frozenset({"wort"})
    # A library.json still wins, as it does for a shipped library.
    _write(part.parent.parent, "library.json", '{"lead_width": 2.5}')
    assert profile_for(part).lead_width == 2.5
    # A shipped library is untouched by a user manifest.
    assert profile_for(tmp_path / "PAPER_2pt" / "a.svg").source == "builtin"


# ---------------------------------------------------------------------------
# python -m diagrammer.modes check
# ---------------------------------------------------------------------------

def test_check_reports_what_it_skipped_and_what_it_found(tmp_path):
    mdir = tmp_path / "modes"
    _write(mdir, "brewing.yaml", BREWING)
    _write(mdir, "broken.yaml", "id: x\npresentations:\n  p:\n    "
           "libraries:\n      L:\n        grid: -1\n")
    roots = [_parts(tmp_path / "parts")]
    lines = [f.line() for f in check_manifests(mdir, roots)]
    text = "\n".join(lines)
    assert "FAIL" in text and "grid: must be positive" in text
    assert "adds the mode 'brewing'" in text
    assert "BREW_2pt (2 part(s))" in text.replace(
        str(roots[0] / "BREW_2pt") + " ", "BREW_2pt ")
    assert "twin set: BREW_2pt ⇄ BREW_3pt" in text
    assert "twins agree" in text


def test_check_finds_twin_drift_and_missing_folders(tmp_path):
    mdir = tmp_path / "modes"
    _write(mdir, "brewing.yaml", BREWING)
    root = _parts(tmp_path / "parts")
    cap = root / "BREW_3pt" / "vessels" / "CAP1.svg"
    cap.write_text(cap.read_text(encoding="utf-8").replace(
        'id="port:bottom"', 'id="port:out"'), encoding="utf-8")
    findings = check_manifests(mdir, [root])
    assert any(f.severity == "error" for f in findings)
    shutil.rmtree(root / "BREW_3pt")
    findings = check_manifests(mdir, [root])
    assert any(f.severity == "warning" and "no folder" in f.message
               for f in findings)


def test_check_warns_on_a_whole_copy_of_a_shipped_manifest(tmp_path):
    shipped = next(m for m in modes.builtin_modes() if m.id == "vacuum")
    _write(tmp_path, "vacuum.yaml", shipped.path.read_text(encoding="utf-8"))
    findings = check_manifests(tmp_path, [])
    assert any("extends: vacuum" in f.message for f in findings)


def test_modes_cli(tmp_path, capsys):
    from diagrammer.modes.check import main
    _write(tmp_path, "brewing.yaml", BREWING)
    assert main(["check", str(tmp_path), "--components",
                 str(_parts(tmp_path / "parts"))]) == 0
    assert "0 error(s)" in capsys.readouterr().out
    _write(tmp_path, "bad.yaml", "id: bad\n")
    assert main(["check", str(tmp_path), "--quiet"]) == 1


def test_modes_cli_reads_a_library_folder(tmp_path, capsys):
    """``check FOLDER`` on a library folder not yet added in the app: its
    mode file and its libraries are found there."""
    from diagrammer.modes.check import main
    root = _kept_folder(tmp_path)
    assert main(["check", str(root)]) == 0
    out = capsys.readouterr().out
    assert "adds the mode 'brewing'" in out
    assert "twins agree" in out


# ---------------------------------------------------------------------------
# The review sheet
# ---------------------------------------------------------------------------

def test_review_sheet_pairs_twins_and_draws(tmp_path):
    from PySide6.QtGui import QImage

    from diagrammer.review_sheet import review_notes, review_sheets, rows_for
    root = _parts(tmp_path / "parts")
    libs = [root / "BREW_2pt", root / "BREW_3pt"]
    (libs[1] / "vessels" / "CAP1_SHORT.svg").unlink()
    rows = rows_for(libs)
    assert [(r.rel, [f is not None for f in r.files]) for r in rows] == [
        ("vessels/CAP1.svg", [True, True]),
        ("vessels/CAP1_SHORT.svg", [True, False])]
    out = review_sheets(libs, tmp_path / "sheet.png", rows_per_page=1)
    assert [p.name for p in out] == ["sheet-1.png", "sheet-2.png"]
    img = QImage(str(out[0]))
    assert not img.isNull() and img.width() > 300
    # Leads are tinted magenta somewhere on the sheet.
    assert any(img.pixelColor(x, y).name() == "#d81b60"
               for x in range(0, img.width(), 2)
               for y in range(0, img.height(), 2))
    notes = review_notes(libs, ["CAP1_SHORT"])
    assert "port top: (30, 0), wire leaves up, lead 2" in notes
    assert "BREW_3pt: no twin" in notes
    assert "label name:" in notes


def test_mcp_check_and_review_library(tmp_path, isolate_user_modes):
    pytest.importorskip("mcp")
    import asyncio

    from diagrammer import mcp_server
    _write(isolate_user_modes, "brewing.yaml", BREWING)
    root = _parts(tmp_path / "parts")
    folders = [str(root / "BREW_2pt"), str(root / "BREW_3pt")]
    report = asyncio.run(mcp_server.check_library(folders))
    assert "adds the mode 'brewing'" in report
    assert "failing (of 4)" in report
    assert "(as BREW_" in report or "4 sound" in report
    notes, image = asyncio.run(mcp_server.review_library(
        folders, rows_per_page=1, page=2))
    assert "Page 2 of 2" in notes and "CAP1_SHORT" in notes
    assert image is not None
    with pytest.raises(Exception, match="not a folder"):
        asyncio.run(mcp_server.check_library([str(tmp_path / "nope")]))


def test_mcp_authoring_guide_holds_the_style_brief():
    pytest.importorskip("mcp")
    import asyncio

    from diagrammer import mcp_server
    text = asyncio.run(mcp_server.authoring_guide())
    assert "extends: <mode id>" in text
    assert "What is taste (ask)" in text


def test_svglint_sweeps_a_folder_under_a_dot_folder(tmp_path):
    from diagrammer import svglint
    lib = tmp_path / ".diagrammer" / "libraries" / "x" / "L"
    (lib / ".backups").mkdir(parents=True)
    (lib / "a.svg").write_text("<svg/>", encoding="utf-8")
    (lib / ".backups" / "b.svg").write_text("<svg/>", encoding="utf-8")
    assert [p.name for p in svglint.iter_svgs([lib])] == ["a.svg"]


# ---------------------------------------------------------------------------
# File ▸ Import Library…
# ---------------------------------------------------------------------------

def _bundle(tmp_path: Path, *, wrap: bool = True, manifest: str = BREWING
            ) -> Path:
    import zipfile
    root = _parts(tmp_path / "src")
    (root / "STYLE.md").write_text("# Style\n", encoding="utf-8")
    (root / "brewing.yaml").write_text(manifest, encoding="utf-8")
    out = tmp_path / "brewing.zip"
    with zipfile.ZipFile(out, "w") as zf:
        for f in sorted(root.rglob("*")):
            if f.is_file():
                rel = f.relative_to(root).as_posix()
                zf.write(f, f"brewing/{rel}" if wrap else rel)
        zf.writestr("__MACOSX/._junk", b"x")
    return out


@pytest.fixture
def lib_home(tmp_path, monkeypatch):
    from diagrammer import library_import
    home = tmp_path / "libraries-home"
    monkeypatch.setattr(library_import, "libraries_home", lambda: home)
    return home


@pytest.mark.parametrize("wrap", [True, False])
def test_read_bundle_finds_libraries_and_manifest(tmp_path, lib_home,
                                                  isolate_user_modes, wrap):
    from diagrammer.library_import import read_bundle
    plan = read_bundle(_bundle(tmp_path, wrap=wrap))
    assert plan.ok, plan.problems
    assert plan.libraries == {"BREW_2pt": 2, "BREW_3pt": 2}
    assert list(plan.manifests) == ["brewing.yaml"]
    assert plan.manifest_notes["brewing.yaml"] == "adds the mode Home brewing"
    assert "STYLE.md" in plan.files
    assert not any("__MACOSX" in rel for rel in plan.files)
    assert plan.dest == lib_home / "brewing"
    assert "BREW_2pt (2 parts)" in plan.summary()


def test_read_bundle_refuses_a_broken_manifest_and_unsafe_paths(
        tmp_path, lib_home, isolate_user_modes):
    import zipfile

    from diagrammer.library_import import BundleError, read_bundle
    plan = read_bundle(_bundle(tmp_path, manifest="id: x\n"))
    assert not plan.ok
    assert any("brewing.yaml" in p and "presentations" in p
               for p in plan.problems)
    evil = tmp_path / "evil.zip"
    with zipfile.ZipFile(evil, "w") as zf:
        zf.writestr("../escape.svg", "<svg/>")
    with pytest.raises(BundleError, match="unsafe path"):
        read_bundle(evil)


def test_install_and_validate(tmp_path, lib_home, isolate_user_modes,
                              monkeypatch):
    from diagrammer.library_import import install, read_bundle, validate
    bundle = _bundle(tmp_path)
    # An earlier import (before mode files moved to the library folder) left
    # a brewing.yaml in the modes folder, which would shadow the new one.
    _write(isolate_user_modes, "brewing.yaml",
           BREWING.replace("Home brewing", "Old brewing"))
    plan = read_bundle(bundle)
    assert plan.replaces_manifests == ["brewing.yaml"]
    assert not plan.can_use_in_place          # a zip is always copied
    result = install(plan)
    assert (result.dest / "BREW_2pt" / "vessels" / "CAP1.svg").is_file()
    # The mode file stays with the libraries, at the top of the folder.
    assert (result.dest / "brewing.yaml").read_text(
        encoding="utf-8") == BREWING
    assert result.manifests == [result.dest / "brewing.yaml"]
    assert not (isolate_user_modes / "brewing.yaml").exists()
    assert len(result.backups) == 1 and result.backups[0].name.startswith(
        "brewing.yaml.bak-")
    monkeypatch.setattr(modes, "library_folder_dirs", lambda: [result.dest])
    modes.reload_modes()
    assert any(m.id == "brewing" and m.name == "Home brewing"
               for m in modes.available_modes())
    errors, _warnings, text = validate(result.dest, list(plan.libraries))
    assert errors == 0, text
    assert "of 4 parts sound" in text
    # Importing again replaces the earlier copy.
    again = read_bundle(bundle)
    assert again.replaces_bundle and not again.replaces_manifests
    install(again)
    assert not list(lib_home.glob("*.importing-*"))
    assert not list(lib_home.glob("*.old-*"))


# ---------------------------------------------------------------------------
# Mode files kept in a library folder (moving between computers)
# ---------------------------------------------------------------------------

def _kept_folder(tmp_path: Path) -> Path:
    """A folder a user keeps in a synced place: the libraries, the mode
    file at the top, and things that are not mode files."""
    root = _parts(tmp_path / "Sync" / "brewing")
    _write(root, "brewing.yaml", BREWING)
    _write(root, "notes.yaml", "todo: [label the fermenter]\n")
    _write(root, "broken.yml", "id: [unclosed\n")
    _write(root, "STYLE.md", "# Style\n")
    return root


def test_mode_files_in_a_library_folder_load(tmp_path, isolate_user_modes,
                                              monkeypatch):
    root = _kept_folder(tmp_path)
    monkeypatch.setattr(modes, "library_folder_dirs", lambda: [root])
    assert modes.manifest_dirs() == [isolate_user_modes, root]
    got, problems = modes.load_modes_report()
    # Other YAML in a library folder is not a mode file: skipped quietly.
    assert problems == []
    brewing = next(m for m in got if m.id == "brewing")
    assert brewing.origin == "user" and brewing.path == root / "brewing.yaml"
    # The modes folder wins over a library folder on the same id.
    _write(isolate_user_modes, "mine.yaml",
           BREWING.replace("Home brewing", "My brewing"))
    got, _ = modes.load_modes_report()
    assert [m.name for m in got if m.id == "brewing"] == ["My brewing"]


def test_library_folders_come_from_the_app_settings(tmp_path,
                                                    isolate_user_modes,
                                                    monkeypatch):
    from diagrammer.panels.settings_dialog import app_settings
    root = _kept_folder(tmp_path)
    monkeypatch.setattr(modes, "library_folder_dirs",
                        modes._settings_library_dirs)
    app_settings.custom_library_paths = [
        {"path": str(root), "enabled": True},
        {"path": str(tmp_path / "gone"), "enabled": True},
        {"path": str(tmp_path), "enabled": False}]
    assert modes.library_folder_dirs() == [root]
    modes.reload_modes()
    assert any(m.id == "brewing" for m in modes.available_modes())


def test_a_kept_folder_is_used_in_place(tmp_path, lib_home,
                                        isolate_user_modes):
    from diagrammer.library_import import BundleError, install, read_bundle
    root = _kept_folder(tmp_path)
    (root / "notes.yaml").unlink()
    (root / "broken.yml").unlink()
    plan = read_bundle(root)
    assert plan.ok, plan.problems
    assert plan.can_use_in_place and plan.root == root
    assert "Used where it is" in plan.summary(in_place=True)
    result = install(plan, in_place=True)
    assert result.dest == root and not lib_home.exists()
    # A mode file below the top level is not read where it is: the plan
    # says so and only a copy (which lifts it to the top) is offered.
    (root / "brewing.yaml").rename(root / "BREW_2pt" / "brewing.yaml")
    nested = read_bundle(root)
    assert nested.ok and not nested.can_use_in_place
    assert nested.nested_manifests == ["BREW_2pt/brewing.yaml"]
    assert any("top level" in w for w in nested.warnings)
    with pytest.raises(BundleError):
        install(nested, in_place=True)
    copied = install(nested)
    assert (copied.dest / "brewing.yaml").is_file()


def test_import_library_in_the_app(tmp_path, lib_home, isolate_user_modes,
                                   monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    from diagrammer.main_window import MainWindow
    from diagrammer.panels.settings_dialog import app_settings
    monkeypatch.setattr(QMessageBox, "exec",
                        lambda self: QMessageBox.StandardButton.Ok)
    monkeypatch.setattr(modes, "library_folder_dirs",
                        modes._settings_library_dirs)
    win = MainWindow()
    try:
        assert win._import_library(_bundle(tmp_path))
        dest = str(lib_home / "brewing")
        assert {"path": dest, "enabled": True} in \
            app_settings.custom_library_paths
        assert not (isolate_user_modes / "brewing.yaml").exists()
        assert any(m.id == "brewing" for m in modes.available_modes())
        keys = [d.category for d in win._library.all_defs()]
        assert "BREW_2pt/vessels" in keys and "BREW_3pt/vessels" in keys
        # A kept folder, used where it is.
        kept = _parts(tmp_path / "Sync" / "cellar")
        _write(kept, "cellar.yaml", BREWING.replace("id: brewing",
                                                    "id: cellar").replace(
            "Home brewing", "Cellar").replace("BREW_", "CELLAR_"))
        for old in kept.glob("BREW_*"):
            old.rename(kept / old.name.replace("BREW_", "CELLAR_"))
        assert win._use_library_folder.__doc__
        assert win._import_library(kept, folder=True, in_place=True)
        assert {"path": str(kept), "enabled": True} in \
            app_settings.custom_library_paths
        assert any(m.id == "cellar" for m in modes.available_modes())
        assert not (lib_home / "cellar").exists()
    finally:
        win.hide()
