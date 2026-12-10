"""Undo commands for optional component labels (see items/label_item.py)."""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtGui import QUndoCommand

if TYPE_CHECKING:
    from diagrammer.items.component_item import ComponentItem
    from diagrammer.items.label_item import LabelState


#: Menu / combo entries for a label's line justification, with the
#: ``LabelState.justify`` value each sets (None = automatic).
JUSTIFY_ITEMS = (
    ("Auto", None),
    ("Left", "left"),
    ("Centre", "center"),
    ("Right", "right"),
)


class SetLabelStateCommand(QUndoCommand):
    """Replace one label slot's per-instance state (show, text, offset,
    knockout). One command covers every kind of label edit."""

    def __init__(self, component: ComponentItem, name: str,
                 old: LabelState, new: LabelState,
                 text: str = "Change Label", parent=None) -> None:
        super().__init__(text, parent)
        self._component = component
        self._name = name
        self._old = old
        self._new = new

    def redo(self) -> None:
        self._component.set_label_state(self._name, self._new)

    def undo(self) -> None:
        self._component.set_label_state(self._name, self._old)


class SetLabelsHiddenCommand(QUndoCommand):
    """Hide or show every label in a document without forgetting which
    slots are switched on. A document property, saved in the .dgm."""

    def __init__(self, scene, hidden: bool, parent=None) -> None:
        super().__init__("Hide Labels" if hidden else "Show Labels", parent)
        self._scene = scene
        self._hidden = hidden
        self._old = bool(getattr(scene, "labels_hidden", False))

    def _apply(self, hidden: bool) -> None:
        self._scene.set_labels_hidden(hidden)

    def redo(self) -> None:
        self._apply(self._hidden)

    def undo(self) -> None:
        self._apply(self._old)


def change_label(component: ComponentItem, name: str,
                 title: str = "Change Label", **changes) -> bool:
    """Push a :class:`SetLabelStateCommand` changing the given fields of one
    slot (``shown``, ``text``, ``offset_x``, ``offset_y``, ``knockout``,
    ``size``, ``rotation``, ``justify``).
    Returns False when nothing changed or the part is not in an undoable
    scene."""
    item = component.labels.get(name)
    scene = component.scene()
    if item is None or scene is None or not hasattr(scene, "undo_stack"):
        return False
    old = item.state
    new = item.with_changes(**changes)
    if new == old:
        return False
    scene.undo_stack.push(SetLabelStateCommand(component, name, old, new, title))
    return True
