"""Help ▸ Connect to Claude…: the entry it writes, and what it must not touch."""

from __future__ import annotations

import json
import sys

import pytest

from diagrammer import claude_connect as cc

CMD = ["/Applications/Diagrammer.app/Contents/MacOS/diagrammer-mcp"]


@pytest.fixture()
def config(tmp_path):
    return tmp_path / cc.CONFIG_NAME


def test_connect_keeps_everything_else(config):
    before = {"preferences": {"theme": "dårk"},
              "mcpServers": {"other": {"command": "x", "args": ["y"]}}}
    config.write_text(json.dumps(before), encoding="utf-8")
    cc.connect(config, CMD)
    after = json.loads(config.read_text(encoding="utf-8"))
    assert after["mcpServers"].pop("diagrammer") == {"command": CMD[0]}
    assert after == before
    backup = config.with_name(config.name + ".diagrammer-backup")
    assert json.loads(backup.read_text(encoding="utf-8")) == before


def test_connect_then_disconnect_from_nothing(config):
    assert cc.registered_command(config) is None
    cc.connect(config, ["py", "-m", "diagrammer.mcp_server"])
    assert cc.registered_command(config) == ["py", "-m", "diagrammer.mcp_server"]
    cc.disconnect(config)
    assert cc.registered_command(config) is None


def test_replacing_an_entry_keeps_its_env_and_drops_old_args(config):
    config.write_text(json.dumps({"mcpServers": {"diagrammer": {
        "command": "old", "args": ["-m", "x"], "env": {"A": "1"}}}}))
    cc.connect(config, CMD)
    assert json.loads(config.read_text())["mcpServers"]["diagrammer"] == {
        "command": CMD[0], "env": {"A": "1"}}


@pytest.mark.parametrize("text", ['{"mcpServers": {', "[]", '{"mcpServers": 3}'])
def test_a_file_it_cannot_understand_is_left_alone(config, text):
    config.write_text(text)
    with pytest.raises(cc.ConnectError):
        cc.connect(config, CMD)
    assert config.read_text() == text


def test_a_byte_order_mark_is_read(config):
    """Notepad and PowerShell write one, and json.loads rejects it."""
    config.write_text('{"a": 1}', encoding="utf-8-sig")
    cc.connect(config, CMD)
    assert json.loads(config.read_text(encoding="utf-8"))["a"] == 1


def test_windows_finds_both_kinds_of_install(monkeypatch, tmp_path):
    msix = tmp_path / "Local/Packages/Claude_abc/LocalCache/Roaming/Claude"
    classic = tmp_path / "Roaming/Claude"
    msix.mkdir(parents=True)
    classic.mkdir(parents=True)
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "Local"))
    monkeypatch.setenv("APPDATA", str(tmp_path / "Roaming"))
    assert cc.desktop_config_paths() == [msix / cc.CONFIG_NAME,
                                         classic / cc.CONFIG_NAME]


def _freeze(monkeypatch, exe):
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(exe))


def test_packaged_app_uses_the_server_beside_it(monkeypatch, tmp_path):
    name = "diagrammer-mcp.exe" if sys.platform == "win32" else "diagrammer-mcp"
    _freeze(monkeypatch, tmp_path / "Diagrammer")
    with pytest.raises(cc.ConnectError, match="missing"):
        cc.server_command()
    (tmp_path / name).touch()
    assert cc.server_command() == [str(tmp_path / name)]


def test_a_translocated_app_is_refused(monkeypatch):
    """That path disappears when the app quits, so never register it."""
    _freeze(monkeypatch, "/private/var/folders/x/T/AppTranslocation/ABC/d/"
                         "Diagrammer.app/Contents/MacOS/Diagrammer")
    with pytest.raises(cc.ConnectError, match="Applications"):
        cc.server_command()


def test_claude_code_line_quotes_spaces(monkeypatch):
    monkeypatch.setattr(sys, "platform", "darwin")
    assert cc.claude_code_command(["/My Apps/diagrammer-mcp"]) == (
        "claude mcp add --scope user diagrammer -- '/My Apps/diagrammer-mcp'")


def test_dialog_connects_and_disconnects(monkeypatch, config):
    from diagrammer.panels.connect_claude_dialog import ConnectClaudeDialog
    monkeypatch.setattr(cc, "server_command", lambda: CMD)
    monkeypatch.setattr(cc, "desktop_config_paths", lambda: [config])
    cc.connect(config, ["/old/diagrammer-mcp"])
    dlg = ConnectClaudeDialog()
    assert "/old/diagrammer-mcp" in dlg.status.text()
    assert dlg.connect_btn.text() == "Use This Copy"
    dlg.connect_btn.click()
    assert cc.registered_command(config) == CMD
    assert dlg.status.text().startswith("Connected to this copy")
    assert not dlg.connect_btn.isEnabled()
    dlg.disconnect_btn.click()
    assert cc.registered_command(config) is None
    assert dlg.status.text().startswith("Not connected")


def test_dialog_without_claude_desktop(monkeypatch):
    from diagrammer.panels.connect_claude_dialog import ConnectClaudeDialog
    monkeypatch.setattr(cc, "server_command", lambda: CMD)
    monkeypatch.setattr(cc, "desktop_config_paths", lambda: [])
    dlg = ConnectClaudeDialog()
    assert "not found" in dlg.status.text()
    assert not dlg.connect_btn.isEnabled()
    assert CMD[0] in dlg.code_line.text()
