"""Shared pytest fixtures for Diagrammer tests."""

from __future__ import annotations

import gc
import sys

import pytest

# Do NOT import AppKit here.
#
# test_clipboard_svg_paste seeds a real NSPasteboard and reaches PyObjC through
# importorskip part-way through the run. Importing it at conftest scope to get
# ahead of Qt looks like the fix and is not: conftest is imported *after*
# pytest installs its fd-level capture, and initialising PyObjC under
# redirected file descriptors aborts the interpreter inside an unrelated
# QSvgRenderer construction later on. Measured: 1 run in 2 with that import,
# 0 in 12 without it.
#
# The real constraint is narrower — do not drag Qt in from an autouse fixture,
# which runs for every test and reorders Qt against PyObjC. See
# isolate_component_overlay for how to avoid that.

# Import PyObjC before anything pulls in Qt.
#
# test_clipboard_svg_paste seeds a real NSPasteboard and reaches AppKit through
# importorskip, i.e. part-way through the run. Importing AppKit's large
# _metadata module after Qt has initialised aborts the interpreter on this
# machine, and *which* test trips it depends on module import order at
# collection — so adding a test module that imports Qt earlier can break a
# clipboard test that has nothing to do with it. That is how this was found
# twice.
#
# conftest is imported before any test module, so doing it here fixes the order
# once instead of constraining what every future test file may import.


@pytest.fixture(scope="session", autouse=True)
def _ensure_qapp():
    """Create a QApplication instance for the test session.

    Many Diagrammer classes (ComponentItem, DiagramScene, etc.) require a
    running QApplication. This fixture creates one once and reuses it.
    """
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance()
    if app is None:
        app = QApplication(sys.argv[:1])
    # The fonts the app registers at startup, so labels are measured in the
    # default font (STIX Two Text) and not a platform's substitute for it.
    from diagrammer.utils.bundled_fonts import register_qt_fonts
    register_qt_fonts()

    # Move everything allocated so far — Qt's own global state included — into
    # the permanent generation, where the cyclic collector never looks.
    #
    # Without this the suite segfaults *inside* a GC pass once it is large
    # enough: the traceback says "Garbage-collecting" and then points at
    # whichever Qt or PyObjC call came next, so it reads as a bug in whatever
    # that happened to be. It is not. Fourteen no-op tests reproduce it just
    # as well as fourteen real ones, which is what identified it as a
    # collector problem rather than a test one.
    gc.collect()
    gc.freeze()
    yield app


@pytest.fixture(autouse=True)
def isolate_app_settings(tmp_path, monkeypatch):
    """Run every test against factory settings, not the developer's own.

    ``app_settings`` is a module-level singleton whose ``__init__`` ends in
    ``load()``, so merely importing the app reads
    ``~/.diagrammer/settings.json``. Any test that asserts on default
    behaviour then measures whoever happens to be running it. That is not
    hypothetical: with "Show junction dots" switched off in a real install,
    six junction-dot tests in ``test_crossovers``, ``test_tee_junction`` and
    ``test_compound_export`` fail on that machine and pass everywhere else —
    which is what the "fails on a clean tree" note in CLAUDE.md was really
    describing, since a clean checkout still reads the same home directory.

    Redirecting ``_SETTINGS_FILE`` also closes the write direction: anything
    reaching ``app_settings.save()`` would otherwise overwrite the real file
    with whatever a test had just set.

    The redirect target is created empty, because ``reset_all`` derives
    ``_first_launch`` from whether the file exists and ``MainWindow`` applies
    first-launch library defaults when it is True. Tests should see an
    ordinary installed app, not a fresh one.
    """
    from diagrammer.panels import settings_dialog as sd

    settings_file = tmp_path / "settings.json"
    settings_file.write_text("{}")
    monkeypatch.setattr(sd, "_SETTINGS_FILE", settings_file)
    sd.app_settings.reset_all()
    try:
        yield sd.app_settings
    finally:
        # The singleton outlives the test, so leave it at defaults rather
        # than at whatever this test set.
        sd.app_settings.reset_all()
        # Display polarity is process-wide paint state mirrored from the
        # settings; a test that inverted it must not leave the next test
        # rendering white-on-black. (polarity imports no Qt.)
        from diagrammer.utils import polarity
        polarity.set_inverted(False)


@pytest.fixture(autouse=True)
def dismiss_wiring_notices():
    """No wiring notice outlives the test that raised it.

    A notice runs its own linger and fade timers. One a test left on screen
    fired eight seconds later into whatever test was running then, and its
    deferred delete segfaulted inside ~QWidget there — far from the test
    that caused it (it showed up in test_validation_report.py). Dismissed
    here, and its delete flushed, while the test's own objects still exist.

    Only if the module is already loaded: importing it from an autouse
    fixture would pull Qt widgets in ahead of every test (see
    ``isolate_component_overlay`` on why import order matters here).
    """
    yield
    import sys
    mod = sys.modules.get("diagrammer.canvas.wiring_notice")
    if mod is None or not mod.WiringNotice._live:
        return
    from PySide6.QtCore import QCoreApplication, QEvent
    notices = list(mod.WiringNotice._live)
    mod.WiringNotice.dismiss_all()
    for n in notices:
        QCoreApplication.sendPostedEvents(n, QEvent.Type.DeferredDelete)


@pytest.fixture(autouse=True)
def isolate_component_overlay(tmp_path, monkeypatch):
    """Keep tests out of the real ``~/.diagrammer/components/`` overlay.

    The same trap as ``isolate_app_settings``, one layer down. ``MainWindow``
    now scans the user's copy-on-write overlay *first*, because scan order is
    what makes a fork shadow the shipped component. Seven test modules build a
    MainWindow, so without this they would load whatever the developer happens
    to have forked — and a test asserting on a built-in component would measure
    that person's edit instead.

    Patched on ``diagrammer.models.overrides``, which MainWindow calls through
    by module reference for exactly this reason. Patching a name bound inside
    ``main_window`` would mean importing ``main_window`` in an autouse fixture,
    which pulls Qt and AppKit in for every test in the run — and that reordering
    segfaults the ``importorskip("AppKit")`` in test_clipboard_svg_paste.
    ``overrides`` itself imports no Qt, so this is free.
    """
    from diagrammer.models import overrides

    overlay = tmp_path / "overlay-components"
    monkeypatch.setattr(overrides, "default_overlay_root", lambda: overlay)
    yield overlay


@pytest.fixture(autouse=True)
def isolate_user_modes(tmp_path, monkeypatch):
    """Keep tests out of the real ``~/.diagrammer/modes/``.

    From phase 1 the mode picker and library panel read the user's mode
    manifests over the shipped ones (``diagrammer.modes.available_modes``),
    so a developer's own manifest would otherwise change what a test sees.
    ``diagrammer.modes`` imports no Qt, so this is free (see above).
    """
    from diagrammer import modes

    folder = tmp_path / "user-modes"
    monkeypatch.setattr(modes, "user_modes_dir", lambda: folder)
    # Mode files kept in the developer's Additional Library Folders, read
    # from the real settings file until the app's settings module loads.
    monkeypatch.setattr(modes, "library_folder_dirs", lambda: [])
    monkeypatch.setattr(modes, "_AVAILABLE", None)
    yield folder
    modes._AVAILABLE = None


@pytest.fixture
def scene():
    """Create a fresh DiagramScene for each test."""
    from diagrammer.canvas.scene import DiagramScene
    from diagrammer.models.library import ComponentLibrary

    library = ComponentLibrary()
    return DiagramScene(library=library)


@pytest.fixture
def library():
    """Create a ComponentLibrary loaded with built-in components."""
    from pathlib import Path

    from diagrammer.models.library import ComponentLibrary

    components_dir = Path(__file__).parent.parent / "src" / "diagrammer" / "components"
    lib = ComponentLibrary()
    if components_dir.is_dir():
        lib.scan(components_dir)
    return lib
