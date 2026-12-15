"""The first-launch tour: four coach marks, shown once, replayable."""

from __future__ import annotations

import pytest
from PySide6.QtWidgets import QApplication, QLabel, QWidget

from diagrammer import shortcuts
from diagrammer.panels.coachmarks import MARKS, CoachSeries, Mark


@pytest.fixture
def window():
    from diagrammer.main_window import MainWindow
    w = MainWindow()
    w.resize(1100, 700)
    w.show()
    QApplication.processEvents()
    yield w
    coach = getattr(w, "_coach", None)
    if coach is not None:
        coach.stop()
    # Flush the closed marks' deferred deletes while their window exists.
    from PySide6.QtCore import QCoreApplication, QEvent
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    w.close()
    w.deleteLater()
    QApplication.processEvents()


def _show_now(series: CoachSeries) -> None:
    series._show_current()  # start() waits a layout pass; skip the timer
    QApplication.processEvents()


def test_every_mark_finds_its_widget(window):
    series = CoachSeries(window, MARKS)
    assert series.count == len(MARKS) == 4


def test_walk_through_and_finish(window, isolate_app_settings):
    settings = isolate_app_settings
    assert settings.show_coach_marks
    window.start_tour()
    series = window._coach
    _show_now(series)
    titles = []
    for _ in range(series.count):
        mark = series.current
        assert mark is not None and mark.isVisible()
        titles.append(mark.findChildren(QLabel)[0].text())
        mark.next_button.click()
        QApplication.processEvents()
    assert series.current is None
    assert titles == [f"<b>{m.title}</b>" for m in MARKS]
    assert settings.show_coach_marks is False


def test_skip_ends_the_series_and_it_does_not_come_back(window, isolate_app_settings):
    window.start_tour()
    _show_now(window._coach)
    window._coach.current.skip_button.click()
    assert window._coach.current is None
    assert isolate_app_settings.show_coach_marks is False

    window._coach = None
    window.start_tour()  # second launch: nothing
    assert window._coach is None

    window.start_tour(force=True)  # Help ▸ Show Tour
    assert window._coach is not None and window._coach.count == 4


def test_marks_name_the_live_binding(window):
    s = shortcuts.get_shortcut("routing.trace")
    try:
        s.set_override("Ctrl+Alt+M")
        assert s.display_text in MARKS[1].text()
    finally:
        s.reset()
    assert s.display_text in MARKS[1].text()


def test_a_missing_or_hidden_target_is_skipped(window):
    hidden = QWidget(window)
    hidden.hide()
    marks = (Mark(lambda w: None, "gone", "x"),
             Mark(lambda w: hidden, "hidden", "x"),
             Mark(lambda w: 1 / 0, "broken", "x"),
             MARKS[0])
    series = CoachSeries(window, marks)
    assert series.count == 1


def test_no_marks_finishes_at_once(window):
    done = []
    CoachSeries(window, (), lambda: done.append(True)).start()
    assert done == [True]


def test_help_menu_has_show_tour(window):
    texts = [a.text().replace("&", "") for a in window.menuBar().actions()
             for a in (a.menu().actions() if a.menu() else [])]
    assert "Show Tour" in texts
