"""MultilineField — a one-line-looking text field that can hold line breaks.

Used for component label text in the Properties panel. It behaves like a
``QLineEdit`` (Return commits, Escape reverts, ``editingFinished`` on commit
or focus loss) except that Shift+Return starts a new line, matching the
canvas label editor, and the field grows to show every line (up to
``MAX_LINES``, then it scrolls).
"""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QFrame, QPlainTextEdit, QSizePolicy

#: Lines shown before the field starts to scroll.
MAX_LINES = 4


class MultilineField(QPlainTextEdit):
    """See the module docstring."""

    editingFinished = Signal()

    def __init__(self, text: str = "", parent=None) -> None:
        super().__init__(parent)
        self.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.setTabChangesFocus(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setFrameShape(QFrame.Shape.StyledPanel)
        self.document().setDocumentMargin(2)
        self._committed = text
        self.setPlainText(text)
        self.textChanged.connect(self._fit_height)
        self._fit_height()

    def text(self) -> str:
        """The text, with a trailing line break dropped."""
        return self.toPlainText().rstrip("\n")

    def setText(self, text: str) -> None:
        self._committed = text
        if text != self.toPlainText():
            self.setPlainText(text)

    def line_count(self) -> int:
        return max(1, self.document().blockCount())

    def _fit_height(self) -> None:
        lines = min(self.line_count(), MAX_LINES)
        fm = self.fontMetrics()
        margin = 2 * self.document().documentMargin()
        frame = 2 * self.frameWidth()
        self.setFixedHeight(int(lines * fm.lineSpacing() + margin + frame + 2))

    def _commit(self) -> None:
        self._committed = self.text()
        self.editingFinished.emit()

    def keyPressEvent(self, event) -> None:
        key = event.key()
        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            if event.modifiers() & Qt.KeyboardModifier.ShiftModifier:
                # Insert a real line break; Qt's own Shift+Return would put
                # a U+2028 separator inside the paragraph instead.
                self.insertPlainText("\n")
            else:
                self._commit()
            event.accept()
            return
        if key == Qt.Key.Key_Escape:
            self.setPlainText(self._committed)
            event.accept()
            return
        super().keyPressEvent(event)

    def focusOutEvent(self, event) -> None:
        super().focusOutEvent(event)
        if self.text() != self._committed:
            self._commit()
