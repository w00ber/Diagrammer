"""Shortcut key tokens in the in-app docs stay true to the registry.

A doc names a shortcut as ``<kbd data-key="edit.rotate_ccw">Space</kbd>``.
The help window swaps in the live binding, so the reader sees ⌘ or Ctrl for
their platform and their own rebinding. The written text is what GitHub
shows, so it must stay the shipped default. These tests fail when a doc
names an action that was removed or renamed, or when a default changes and
the doc was not updated.
"""

from __future__ import annotations

from importlib.resources import files
from pathlib import Path

import pytest
from PySide6.QtGui import QKeySequence

from diagrammer import shortcuts
from diagrammer.panels.help_window import expand_key_tokens, key_tokens

_PORTABLE = QKeySequence.SequenceFormat.PortableText


def _docs() -> list[Path]:
    root = Path(str(files("diagrammer") / "docs"))
    return sorted(root.rglob("*.md"))


def _defaults(action_id: str) -> set[str]:
    """Every platform's default binding for an action, in portable text."""
    s = shortcuts.SHORTCUTS[action_id]
    return {shortcuts._to_key_sequence(b).toString(_PORTABLE)
            for b in s._bindings.values()} - {""}


@pytest.mark.parametrize("doc", _docs(), ids=lambda p: p.name)
def test_key_tokens_name_registered_shortcuts(doc):
    for action_id, written in key_tokens(doc.read_text(encoding="utf-8")):
        assert action_id in shortcuts.SHORTCUTS, (
            f"{doc.name}: data-key={action_id!r} is not in shortcuts.py")
        assert written in _defaults(action_id), (
            f"{doc.name}: {action_id} is written as {written!r}, but its "
            f"default is {sorted(_defaults(action_id))}")


def test_help_uses_key_tokens():
    """Guard against the tokens being lost in a rewrite of help.md."""
    help_md = Path(str(files("diagrammer") / "docs" / "help.md"))
    assert len(key_tokens(help_md.read_text(encoding="utf-8"))) >= 20


def test_expand_shows_the_live_binding():
    s = shortcuts.get_shortcut("edit.flip_h")
    md = 'Press <kbd data-key="edit.flip_h">F</kbd> to flip.'
    try:
        s.set_override("Ctrl+Alt+M")
        out = expand_key_tokens(md)
        assert "data-key" not in out
        assert f"<kbd>{s.display_text}</kbd>" in out
        assert s.display_text != "F"
    finally:
        s.reset()
    assert f"<kbd>{s.display_text}</kbd>" in expand_key_tokens(md)


def test_expand_marks_unknown_and_unbound():
    out = expand_key_tokens('<kbd data-key="no.such_action">Q</kbd>')
    assert "line-through" in out and ">Q<" in out

    s = shortcuts.get_shortcut("edit.flip_h")
    try:
        s._user_override = ""  # what an explicitly cleared binding looks like
        out = expand_key_tokens('<kbd data-key="edit.flip_h">F</kbd>')
        assert "unbound" in out
    finally:
        s.reset()


def test_help_window_renders_tokens(monkeypatch):
    from diagrammer.panels.help_window import HelpWindow
    win = HelpWindow(filename="help.md", show_shortcuts=False)
    try:
        text = win._browser.toPlainText()
        assert "data-key" not in text
        assert shortcuts.get_shortcut("routing.trace").display_text in text
    finally:
        win.deleteLater()
