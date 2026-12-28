"""Start the packaged ``diagrammer-mcp`` as Claude would, and draw with it.

    python tools/ci/smoke_packaged_mcp.py [path/to/diagrammer-mcp]

With no path it looks in ``dist/`` after ``pyinstaller diagrammer.spec``. It
talks to the server over stdio through the MCP SDK's own client, and covers
what only a packaged build can get wrong: imports PyInstaller missed, the
component tree and docs, the offscreen Qt platform, LaTeX, and each export.
Exits non-zero on the first problem.
"""

from __future__ import annotations

import asyncio
import base64
import json
import plistlib
import sys
import tempfile
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

REPO = Path(__file__).resolve().parents[2]
DIST = REPO / "dist"
CAP = "PAPER_2pt/circuits/LCR/CAP1"


def packaged_server() -> Path:
    if sys.platform == "darwin":
        return DIST / "Diagrammer.app/Contents/MacOS/diagrammer-mcp"
    name = "diagrammer-mcp.exe" if sys.platform == "win32" else "diagrammer-mcp"
    return DIST / "Diagrammer" / name


def check_bundle(server: Path) -> None:
    """The app must still open as the GUI, not as the server beside it."""
    info = plistlib.loads((server.parents[1] / "Info.plist").read_bytes())
    assert info["CFBundleExecutable"] == "Diagrammer", info
    assert not info.get("LSBackgroundOnly"), info


async def call(session: ClientSession, tool: str, **args):
    result = await session.call_tool(tool, args)
    failed = getattr(result, "is_error", None) or getattr(result, "isError", None)
    text = "\n".join(c.text for c in result.content if c.type == "text")
    if failed:
        raise SystemExit(f"{tool} failed: {text}")
    print(f"  ok  {tool}")
    return result.content, text


async def smoke(server: Path, out: Path) -> None:
    # A client passes its own short environment, with no Qt or Python settings.
    params = StdioServerParameters(command=str(server), args=[], cwd=str(out))
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            tools = {t.name for t in (await session.list_tools()).tools}
            print(f"  ok  connected, {len(tools)} tools")

            _, text = await call(session, "search_components", query="CAP1")
            assert json.loads(text)["total"] > 0, text
            await call(session, "list_modes")
            await call(session, "authoring_guide")
            lib = str(REPO / "src/diagrammer/components/FLOWCHART_2pt")
            await call(session, "check_library", folders=[lib])
            await call(session, "review_library", folders=[lib],
                       parts=["process"])
            await call(session, "new_diagram", mode="circuits",
                       presentation="paper")
            await call(session, "add_component", key=CAP, x=0, y=0, id="C1")
            await call(session, "add_component", key=CAP, x=200, y=0, id="C2")
            await call(session, "add_text", text=r"$\frac{C_1}{2}$", x=0, y=120)
            content, _ = await call(session, "render")
            image = next(c for c in content if c.type == "image")
            assert base64.b64decode(image.data).startswith(b"\x89PNG")

            await call(session, "save_diagram", path=str(out / "smoke.dgm"))
            for suffix in ("pdf", "svg", "png"):
                await call(session, "export_diagram",
                           path=str(out / f"smoke.{suffix}"))
            for suffix in ("dgm", "pdf", "svg", "png"):
                assert (out / f"smoke.{suffix}").stat().st_size > 500, suffix


def main() -> None:
    server = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else packaged_server()
    if not server.is_file():
        raise SystemExit(f"No packaged server at {server}")
    print(f"Checking {server}")
    if sys.platform == "darwin" and server.parent.name == "MacOS":
        check_bundle(server)
        print("  ok  Info.plist starts the app")
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        asyncio.run(asyncio.wait_for(smoke(server, Path(tmp)), timeout=300))
    print("Packaged MCP server works.")


if __name__ == "__main__":
    main()
