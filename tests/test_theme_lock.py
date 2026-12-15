"""Theme Follows Polarity: dark chrome exactly when the canvas is inverted,
enforced from whichever side the user changed."""

from __future__ import annotations

import pytest

from diagrammer.utils.theme_lock import (
    polarity_for_theme,
    theme_for_polarity,
    theme_is_dark,
)


# ==========================================================================
# the rules
# ==========================================================================

@pytest.mark.parametrize("system_dark", [False, True])
def test_polarity_picks_the_matching_theme(system_dark):
    assert theme_for_polarity("light", True, system_dark) == "dark"
    assert theme_for_polarity("dark", False, system_dark) == "light"
    assert theme_for_polarity("dark", True, system_dark) == "dark"
    assert theme_for_polarity("light", False, system_dark) == "light"


def test_system_is_kept_when_it_already_agrees():
    assert theme_for_polarity("system", True, system_dark=True) == "system"
    assert theme_for_polarity("system", False, system_dark=False) == "system"
    assert theme_for_polarity("system", True, system_dark=False) == "dark"
    assert theme_for_polarity("system", False, system_dark=True) == "light"


def test_theme_picks_the_matching_polarity():
    assert polarity_for_theme("dark", False) is True
    assert polarity_for_theme("light", True) is False
    assert polarity_for_theme("system", True) is True
    assert polarity_for_theme("system", False) is False


def test_the_two_directions_agree():
    for theme in ("system", "light", "dark"):
        for sd in (False, True):
            inv = polarity_for_theme(theme, sd)
            assert theme_for_polarity(theme, inv, sd) == theme
            for inv in (False, True):
                t = theme_for_polarity(theme, inv, sd)
                assert theme_is_dark(t, sd) == inv


def test_on_by_default_and_persisted(tmp_path, monkeypatch, isolate_app_settings):
    import json

    from diagrammer.panels import settings_dialog as sd
    s = isolate_app_settings
    assert s.theme_follows_polarity is True
    s.theme_follows_polarity = False
    s.save()
    assert json.loads(sd._SETTINGS_FILE.read_text())["theme_follows_polarity"] is False
    s.reset_all()
    s.load()
    assert s.theme_follows_polarity is False


# ==========================================================================
# the window
# ==========================================================================

@pytest.fixture
def light_os(monkeypatch):
    """Pin the OS scheme so System resolves the same on every machine."""
    from diagrammer.utils import theme_lock
    monkeypatch.setattr(theme_lock, "system_is_dark", lambda: False)


@pytest.fixture
def applied(monkeypatch):
    """Record theme switches instead of restyling the QApplication. A real
    apply_theme repolishes every widget alive, including the windows earlier
    tests left hidden, which late in a full run takes minutes per call."""
    import diagrammer.app
    calls: list[str] = []
    monkeypatch.setattr(diagrammer.app, "apply_theme",
                        lambda _app, mode: calls.append(mode))
    return calls


@pytest.fixture
def make_win(isolate_component_overlay, isolate_app_settings, _ensure_qapp,
             light_os, applied):
    from diagrammer.main_window import MainWindow
    made = []

    def make():
        w = MainWindow()
        made.append(w)
        return w
    yield make
    for w in made:
        w.hide()
        w.deleteLater()


def _state(w):
    from diagrammer.panels.settings_dialog import app_settings
    return (app_settings.theme, app_settings.invert_polarity,
            [k for k, a in w._theme_actions.items() if a.isChecked()],
            w._polarity_act.isChecked())


def test_inverting_switches_to_dark_and_back_to_light(make_win):
    w = make_win()
    assert _state(w) == ("system", False, ["system"], False)
    w._polarity_act.setChecked(True)
    assert _state(w) == ("dark", True, ["dark"], True)
    w._polarity_act.setChecked(False)
    assert _state(w) == ("light", False, ["light"], False)


def test_picking_a_theme_sets_the_polarity(make_win):
    w = make_win()
    w._theme_actions["dark"].trigger()
    assert _state(w) == ("dark", True, ["dark"], True)
    w._theme_actions["light"].trigger()
    assert _state(w) == ("light", False, ["light"], False)
    w._theme_actions["dark"].trigger()
    w._theme_actions["system"].trigger()          # the OS is light here
    assert _state(w) == ("system", False, ["system"], False)


def test_off_leaves_them_independent(make_win):
    w = make_win()
    w._theme_follows_act.setChecked(False)
    w._polarity_act.setChecked(True)
    assert _state(w) == ("system", True, ["system"], True)
    w._theme_actions["light"].trigger()
    assert _state(w)[:2] == ("light", True)


def test_turning_it_on_brings_the_theme_into_line(make_win):
    w = make_win()
    w._theme_follows_act.setChecked(False)
    w._polarity_act.setChecked(True)
    w._theme_follows_act.setChecked(True)
    assert _state(w) == ("dark", True, ["dark"], True)


def test_startup_matches_the_theme_to_the_saved_polarity(make_win, applied):
    from diagrammer.panels.settings_dialog import app_settings
    app_settings.theme = "light"
    app_settings.invert_polarity = True
    w = make_win()
    assert _state(w) == ("dark", True, ["dark"], True)
    assert applied == ["dark"]


def test_lock_switches_really_restyle_the_app(make_win, applied):
    w = make_win()
    w._polarity_act.setChecked(True)
    w._polarity_act.setChecked(False)
    assert applied == ["dark", "light"]


def test_settings_dialog_couples_both_ways_and_cancel_restores(make_win):
    from diagrammer.panels.settings_dialog import SettingsDialog, app_settings
    w = make_win()
    start = _state(w)
    dlg = SettingsDialog(app_settings, w, library=w._library)
    assert dlg._theme_follows_cb.isChecked()
    dlg._polarity_cb.setChecked(True)
    assert dlg._theme_radios["dark"].isChecked()
    assert _state(w) == ("dark", True, ["dark"], True)       # live preview
    dlg._theme_radios["light"].setChecked(True)
    assert not dlg._polarity_cb.isChecked()
    assert _state(w)[:2] == ("light", False)
    dlg.reject()
    assert _state(w) == start
