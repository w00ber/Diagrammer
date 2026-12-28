"""Register the MCP server (``diagrammer-mcp``) with Claude on this computer.

The logic behind Help ▸ Connect to Claude…, with no Qt in it. Claude Desktop
reads a JSON file listing the local servers to start; this adds one entry to
it. The file is the user's and holds their other servers and preferences, so:

* everything but our own entry is kept as it was;
* a file that is not valid JSON is refused, never replaced;
* the previous version is kept beside it as ``*.diagrammer-backup``.

Claude Code has its own command for this, so for it we only build the command
to paste (:func:`claude_code_command`).
"""

from __future__ import annotations

import importlib.util
import json
import os
import shlex
import shutil
import sys
import tempfile
from pathlib import Path

SERVER_NAME = "diagrammer"
CONFIG_NAME = "claude_desktop_config.json"


class ConnectError(Exception):
    """Something the user has to know about; the text is shown to them."""


# ------------------------------------------------------------- the server

def server_command() -> list[str]:
    """The command that starts this installation's MCP server.

    Packaged app: the ``diagrammer-mcp`` program beside the app's own.
    Otherwise: this Python, running the module.
    """
    if not getattr(sys, "frozen", False):
        if importlib.util.find_spec("mcp") is None:
            raise ConnectError(
                "This Python does not have the MCP SDK. Install it with\n"
                'pip install -e ".[mcp]"')
        return [sys.executable, "-m", "diagrammer.mcp_server"]

    exe = Path(sys.executable)
    if "/AppTranslocation/" in exe.as_posix():
        # macOS runs a freshly downloaded app from a random read-only copy
        # until it is moved, and that path is gone after the app quits.
        raise ConnectError(
            "macOS is running Diagrammer from a temporary location. Quit "
            "Diagrammer, move it to your Applications folder in Finder, open "
            "it from there and try again.")
    server = exe.with_name(
        "diagrammer-mcp.exe" if sys.platform == "win32" else "diagrammer-mcp")
    if not server.is_file():
        raise ConnectError(f"The MCP server is missing from this copy of "
                           f"Diagrammer:\n{server}")
    return [str(server)]


def claude_code_command(command: list[str]) -> str:
    """The shell line that adds the server to Claude Code, for every project."""
    if sys.platform == "win32":
        quoted = " ".join(f'"{c}"' if " " in c else c for c in command)
    else:
        quoted = shlex.join(command)
    return f"claude mcp add --scope user {SERVER_NAME} -- {quoted}"


# --------------------------------------------------- Claude Desktop's file

def desktop_config_paths() -> list[Path]:
    """The config file of each Claude Desktop found here (empty if none).

    On Windows the current installer is an MSIX package, which reads a
    private copy of ``%APPDATA%`` under ``Packages``; older installs read the
    real one. Both folders can exist, and which Claude is in use can't be
    told from them, so both are returned.
    """
    home = Path.home()
    if sys.platform == "darwin":
        folders = [home / "Library/Application Support/Claude"]
    elif sys.platform == "win32":
        local = Path(os.environ.get("LOCALAPPDATA") or home / "AppData/Local")
        roaming = Path(os.environ.get("APPDATA") or home / "AppData/Roaming")
        folders = [p / "LocalCache/Roaming/Claude"
                   for p in sorted((local / "Packages").glob("Claude_*"))]
        folders.append(roaming / "Claude")
    else:
        config = Path(os.environ.get("XDG_CONFIG_HOME") or home / ".config")
        folders = [config / "Claude"]
    return [f / CONFIG_NAME for f in folders if f.is_dir()]


def _read(path: Path) -> dict:
    try:
        text = path.read_text(encoding="utf-8-sig")
    except FileNotFoundError:
        return {}
    except (OSError, UnicodeDecodeError) as exc:
        raise ConnectError(f"Could not read {path}:\n{exc}") from exc
    if not text.strip():
        return {}
    try:
        data = json.loads(text)
    except ValueError as exc:
        raise ConnectError(f"{path} is not valid JSON, so it was left alone. "
                           f"Fix it and try again.\n{exc}") from exc
    if not isinstance(data, dict) or not isinstance(
            data.get("mcpServers", {}), dict):
        raise ConnectError(f"{path} is not laid out as expected, so it was "
                           "left alone.")
    return data


def _write(path: Path, data: dict) -> None:
    path = path.resolve()   # a dotfiles symlink stays a symlink
    try:
        if path.exists():
            shutil.copy2(path, path.with_name(path.name + ".diagrammer-backup"))
        fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=path.name)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2, ensure_ascii=False)
                f.write("\n")
            if path.exists():
                shutil.copymode(path, tmp)
            os.replace(tmp, path)
        except BaseException:
            Path(tmp).unlink(missing_ok=True)
            raise
    except OSError as exc:
        raise ConnectError(f"Could not write {path}:\n{exc}") from exc


def registered_command(path: Path) -> list[str] | None:
    """What *path* starts for Diagrammer now, or None if it has no entry."""
    entry = _read(path).get("mcpServers", {}).get(SERVER_NAME)
    if not isinstance(entry, dict):
        return None
    args = entry.get("args")
    return [str(entry.get("command", ""))] + [
        str(a) for a in (args if isinstance(args, list) else [])]


def connect(path: Path, command: list[str]) -> None:
    """Point the Diagrammer entry in *path* at *command*."""
    data = _read(path)
    servers = data.setdefault("mcpServers", {})
    entry = servers.get(SERVER_NAME)
    entry = dict(entry) if isinstance(entry, dict) else {}   # keeps "env"
    entry["command"] = command[0]
    entry.pop("args", None)
    if command[1:]:
        entry["args"] = command[1:]
    servers[SERVER_NAME] = entry
    _write(path, data)


def disconnect(path: Path) -> None:
    """Remove the Diagrammer entry from *path*, if it has one."""
    data = _read(path)
    if data.get("mcpServers", {}).pop(SERVER_NAME, None) is not None:
        _write(path, data)
