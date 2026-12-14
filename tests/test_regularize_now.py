"""Routing ▸ Regularize Now…: every fix Check Wiring would recommend,
previewed (highlighted) and confirmed, then applied as one undo step."""

from __future__ import annotations

import pytest
from PySide6.QtGui import QColor

PAPER_CAP = "PAPER_2pt/circuits/LCR/CAP1"
PAPER_IND = "PAPER_2pt/circuits/LCR/IND1"
PAPER_RES = "PAPER_2pt/circuits/LCR/RES1"
SLIDES_IND = "SLIDES_3pt/circuits/LCR/IND1"


@pytest.fixture
def d(isolate_app_settings):
    from diagrammer.headless import Diagram, load_library
    lib = load_library(include_overlay=False, include_custom=False)
    isolate_app_settings.default_line_color = QColor("#000000")
    return Diagram(library=lib)


def spoil(d, wid, width):
    from diagrammer.commands.style_command import ChangeStyleCommand
    w = d._items[wid]
    d.undo_stack.push(ChangeStyleCommand(w, "line_width", w.line_width, width))


def chain(d, n=3):
    keys = [PAPER_CAP, PAPER_IND, PAPER_RES, PAPER_CAP]
    for i in range(n):
        d.add(keys[i], (0, 200 * i), anchor="top", id=f"P{i}")
    return [d.connect(f"P{i}", "bottom", f"P{i + 1}", "top", id=f"w{i}")
            for i in range(n - 1)]


def widths(d, ws):
    return [d._items[w].line_width for w in ws]


def test_a_clean_diagram_has_nothing_to_do(d):
    from diagrammer.wirecheck.scene import regularize_now, regularize_plan
    chain(d)
    plan = regularize_plan(d.scene)
    assert plan.empty and not plan.lines and not plan.unresolved
    n = d.undo_stack.count()
    assert regularize_now(d.scene, plan) == 0
    assert d.undo_stack.count() == n


def test_fat_wires_go_back_to_their_leads_in_one_undo_step(d):
    from diagrammer.wirecheck.scene import regularize_now, regularize_plan
    ws = chain(d, 4)
    spoil(d, ws[0], 6.0)
    spoil(d, ws[2], 4.5)
    plan = regularize_plan(d.scene)
    assert set(plan.wire_ids) == {d._items[ws[0]].instance_id,
                                  d._items[ws[2]].instance_id}
    assert not plan.part_ids
    assert any("6 pt → 2 pt" in line for line in plan.lines)
    n = d.undo_stack.count()
    assert regularize_now(d.scene, plan) == 2
    assert widths(d, ws) == [2.0, 2.0, 2.0]
    assert d.undo_stack.count() == n + 1
    d.undo_stack.undo()
    assert widths(d, ws) == [6.0, 2.0, 4.5]


def test_wires_kept_on_purpose_are_left_alone(d):
    from diagrammer.commands.style_command import ChangeStyleCommand
    from diagrammer.wirecheck.scene import regularize_now, regularize_plan
    ws = chain(d, 3)
    spoil(d, ws[0], 6.0)
    spoil(d, ws[1], 6.0)
    kept = d._items[ws[1]]
    d.undo_stack.push(ChangeStyleCommand(kept, "style_deliberate", False, True))
    plan = regularize_plan(d.scene)
    assert plan.kept == 1
    assert set(plan.wire_ids) == {d._items[ws[0]].instance_id}
    regularize_now(d.scene, plan)
    assert widths(d, ws) == [2.0, 6.0]


def test_kept_wires_can_be_included_and_lose_their_mark(d):
    """Joe's case: a wire widened by hand with Regularize Wiring on is
    marked kept on purpose. By default the plan only counts it; asked to,
    it resets it and clears the mark."""
    from diagrammer.commands.style_command import ChangeStyleCommand
    from diagrammer.wirecheck.scene import regularize_now, regularize_plan
    ws = chain(d, 3)
    for w in ws:
        spoil(d, w, 6.0)
        item = d._items[w]
        d.undo_stack.push(ChangeStyleCommand(item, "style_deliberate",
                                             False, True))
    plan = regularize_plan(d.scene)
    assert plan.empty and plan.kept == 2
    plan = regularize_plan(d.scene, include_kept=True)
    assert plan.kept == 0 and len(plan.wire_ids) == 2
    n = d.undo_stack.count()
    regularize_now(d.scene, plan)
    assert widths(d, ws) == [2.0, 2.0]
    assert not any(d._items[w].style_deliberate for w in ws)
    assert d.undo_stack.count() == n + 1
    d.undo_stack.undo()
    assert widths(d, ws) == [6.0, 6.0]
    assert all(d._items[w].style_deliberate for w in ws)


def test_disagreeing_leads_take_the_recommendation_or_wait(d):
    from diagrammer.wirecheck.scene import regularize_plan
    # Mostly PAPER, one SLIDES part: Check Wiring recommends swapping it.
    d.add(SLIDES_IND, (0, 0), anchor="top", id="S")
    d.add(PAPER_CAP, (0, 200), anchor="top", id="A")
    d.add(PAPER_RES, (300, 0), anchor="top", id="R")
    d.connect("S", "bottom", "A", "top")
    plan = regularize_plan(d.scene)
    assert plan.part_ids == {d._items["S"].instance_id}
    assert plan.lines[0] == "Swap IND1 to PAPER_2pt"


def test_no_majority_leaves_disagreeing_leads_unresolved(d):
    from diagrammer.wirecheck.scene import regularize_plan
    d.add(SLIDES_IND, (0, 0), anchor="top", id="S")
    d.add(PAPER_CAP, (0, 200), anchor="top", id="A")
    d.connect("S", "bottom", "A", "top")
    plan = regularize_plan(d.scene)
    assert plan.empty
    assert [f.check_id for f in plan.unresolved] == ["leads-disagree"]


# ==========================================================================
# the window: preview, confirm, cancel
# ==========================================================================

@pytest.fixture
def win(isolate_component_overlay, isolate_app_settings, _ensure_qapp):
    from diagrammer.main_window import MainWindow
    isolate_app_settings.default_line_color = QColor("#000000")
    w = MainWindow()
    yield w
    w.hide()
    w.deleteLater()


def _on(win):
    """A headless Diagram driving the window's active scene."""
    from diagrammer.headless import Diagram
    d = Diagram(library=win._scene.library)
    d.scene, d.undo_stack = win._scene, win._scene.undo_stack
    return d


@pytest.fixture
def answer(monkeypatch):
    """Answer the confirmation with the button named in ``answer.reply``,
    recording what was selected while it was showing."""
    from PySide6.QtWidgets import QMessageBox
    state = type("Answer", (), {"reply": "Regularize", "seen": None,
                                "text": "", "tick": False,
                                "enabled": None})()

    def fake_exec(box):
        if state.tick:
            assert box.checkBox() is not None
            box.checkBox().setChecked(True)
        state.enabled = [b.isEnabled() for b in box.buttons()
                         if b.text() == "Regularize"][0]
        state.seen = {i.instance_id for i in box.parent()._scene.selectedItems()}
        state.text = box.text() + "\n" + box.informativeText()
        for b in box.buttons():
            if b.text().replace("&", "") == state.reply:
                b.click()
                break
        return 0

    monkeypatch.setattr(QMessageBox, "exec", fake_exec)
    monkeypatch.setattr(QMessageBox, "information",
                        lambda *a, **k: setattr(state, "text", a[2]))
    return state


def test_menu_previews_then_applies(win, answer):
    act = win._regularize_now_act
    assert act.text().replace("&", "") == "Regularize Now…"
    d = _on(win)
    ws = chain(d)
    spoil(d, ws[0], 6.0)
    d._items["P2"].setSelected(True)
    n = d.undo_stack.count()
    act.trigger()
    assert answer.seen == {d._items[ws[0]].instance_id}
    assert "Regularize 1 wire?" in answer.text
    assert widths(d, ws) == [2.0, 2.0]
    assert d.undo_stack.count() == n + 1
    # The user's selection is back once the preview is gone.
    assert [i.instance_id for i in win._scene.selectedItems()] == \
        [d._items["P2"].instance_id]


def test_cancel_changes_nothing(win, answer):
    answer.reply = "Cancel"
    d = _on(win)
    ws = chain(d)
    spoil(d, ws[0], 6.0)
    n = d.undo_stack.count()
    win._regularize_now_act.trigger()
    assert answer.seen == {d._items[ws[0]].instance_id}
    assert widths(d, ws) == [6.0, 2.0]
    assert d.undo_stack.count() == n
    assert win._scene.selectedItems() == []


def test_nothing_to_do_says_so(win, answer):
    d = _on(win)
    chain(d)
    n = d.undo_stack.count()
    win._regularize_now_act.trigger()
    assert answer.seen is None
    assert "already matches" in answer.text
    assert d.undo_stack.count() == n


def test_hand_set_wire_is_named_and_can_be_included(win, answer):
    """The dialog no longer says every wire matches when a kept wire
    differs; ticking the box regularizes it."""
    from diagrammer.commands.style_command import ChangeStyleCommand
    d = _on(win)
    ws = chain(d)
    spoil(d, ws[0], 6.0)
    d.undo_stack.push(ChangeStyleCommand(d._items[ws[0]], "style_deliberate",
                                         False, True))
    answer.reply = "Cancel"
    win._regularize_now_act.trigger()
    assert "already matches" not in answer.text
    assert "kept on purpose" in answer.text
    assert answer.enabled is False         # nothing to do without the box
    assert widths(d, ws) == [6.0, 2.0]

    answer.reply, answer.tick = "Regularize", True
    win._regularize_now_act.trigger()
    assert answer.seen == {d._items[ws[0]].instance_id}
    assert answer.enabled is True
    assert widths(d, ws) == [2.0, 2.0]
    assert not d._items[ws[0]].style_deliberate
