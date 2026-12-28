"""Help ▸ Connect to Claude…: register the MCP server with Claude.

A thin face on :mod:`diagrammer.claude_connect`, which has the rules about
the user's config file.
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QFontDatabase, QGuiApplication
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
)

from diagrammer import claude_connect as cc

_RESTART = ("Now quit Claude Desktop completely (closing its window is not "
            "enough) and reopen it. If Diagrammer is still not among its "
            "tools, your organization may have turned off local servers.")


def _label(text: str = "") -> QLabel:
    label = QLabel(text)
    label.setTextFormat(Qt.TextFormat.PlainText)
    label.setWordWrap(True)
    label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    return label


class ConnectClaudeDialog(QDialog):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Connect to Claude")
        self.setMinimumWidth(560)
        layout = QVBoxLayout(self)
        layout.addWidget(_label(
            "Claude can build diagrams from your component library and save "
            "them as .dgm files you open here. It does this through a small "
            "program that comes with Diagrammer and runs on this computer. "
            "This is experimental."))

        self._command: list[str] = []
        self._paths = cc.desktop_config_paths()

        desktop = QGroupBox("Claude Desktop")
        box = QVBoxLayout(desktop)
        self.status = _label()
        box.addWidget(self.status)
        row = QHBoxLayout()
        self.connect_btn = QPushButton("Connect")
        self.connect_btn.clicked.connect(self._connect)
        self.disconnect_btn = QPushButton("Disconnect")
        self.disconnect_btn.clicked.connect(self._disconnect)
        row.addWidget(self.connect_btn)
        row.addWidget(self.disconnect_btn)
        row.addStretch(1)
        box.addLayout(row)
        layout.addWidget(desktop)

        code = QGroupBox("Claude Code")
        box = QVBoxLayout(code)
        box.addWidget(_label("Run this once in a terminal:"))
        row = QHBoxLayout()
        self.code_line = QLineEdit()
        self.code_line.setReadOnly(True)
        self.code_line.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.code_line.setFont(
            QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont))
        self.copy_btn = QPushButton("Copy")
        self.copy_btn.clicked.connect(
            lambda: QGuiApplication.clipboard().setText(self.code_line.text()))
        row.addWidget(self.code_line, 1)
        row.addWidget(self.copy_btn)
        box.addLayout(row)
        layout.addWidget(code)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

        try:
            self._command = cc.server_command()
        except cc.ConnectError as exc:
            self.status.setText(str(exc))
            for w in (self.connect_btn, self.disconnect_btn, code):
                w.setEnabled(False)
            return
        self.code_line.setText(cc.claude_code_command(self._command))
        self.code_line.setCursorPosition(0)
        self._refresh()

    def _refresh(self, note: str = "") -> None:
        """Show what Claude Desktop's file says now, then *note*."""
        if not self._paths:
            self.status.setText("Claude Desktop was not found on this computer. "
                                "Install it and open it once, then come back.")
            self.connect_btn.setEnabled(False)
            self.disconnect_btn.setEnabled(False)
            return
        try:
            current = [cc.registered_command(p) for p in self._paths]
        except cc.ConnectError as exc:
            self.status.setText(str(exc))
            self.connect_btn.setEnabled(False)
            self.disconnect_btn.setEnabled(False)
            return
        others = [c for c in current if c and c != self._command]
        done = all(c == self._command for c in current)
        if done:
            text = "Connected to this copy of Diagrammer."
        elif others:
            text = ("Connected to a different copy of Diagrammer:\n"
                    + " ".join(others[0]))
        else:
            text = "Not connected."
        self.status.setText(f"{text}\n\n{note}" if note else text)
        self.connect_btn.setText("Use This Copy" if others else "Connect")
        self.connect_btn.setEnabled(not done)
        self.disconnect_btn.setEnabled(any(current))

    def _apply(self, action, note: str) -> None:
        try:
            for path in self._paths:
                action(path)
        except cc.ConnectError as exc:
            note = str(exc)
        self._refresh(note)

    def _connect(self) -> None:
        self._apply(lambda p: cc.connect(p, self._command), _RESTART)

    def _disconnect(self) -> None:
        self._apply(cc.disconnect,
                    "Quit and reopen Claude Desktop for this to take effect.")
