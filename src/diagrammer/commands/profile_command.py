"""Undo command for the document profile (mode + presentation).

The profile is saved in the .dgm, so changing it edits the document and
belongs on the undo stack like any other edit (see modes/profile.py).
Changing the presentation of a twin-set mode also swaps the parts; that is
a macro around this command and the wirecheck swap (MainWindow).
"""

from __future__ import annotations

from PySide6.QtGui import QUndoCommand


class SetProfileCommand(QUndoCommand):
    """Replace the document's profile."""

    def __init__(self, scene, profile, text: str = "Change Mode",
                 parent=None) -> None:
        super().__init__(text, parent)
        self._scene = scene
        self._old = getattr(scene, "profile", None)
        self._new = profile

    def redo(self) -> None:
        self._scene.set_profile(self._new)

    def undo(self) -> None:
        self._scene.set_profile(self._old)


def change_profile(scene, profile, text: str = "Change Mode") -> bool:
    """Push a :class:`SetProfileCommand` unless *profile* is already set.
    Returns whether anything was pushed."""
    if profile == getattr(scene, "profile", None):
        return False
    scene.undo_stack.push(SetProfileCommand(scene, profile, text))
    return True
