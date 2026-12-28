# Installing from source

The standalone app (`Diagrammer.app`, `Diagrammer.exe`) is all you need to
draw, and to let Claude build diagrams with it (**Help ▸ Connect to
Claude…**). Making components with Claude needs more: the component skill and
its checker are Python code that runs from a copy of the source. This page
sets that up. Your standalone app keeps working, and it can use whatever Claude
makes.

## 1. Get Python and git

You need Python 3.10 or newer and git.

- **macOS**: install [Miniforge](https://github.com/conda-forge/miniforge)
  for Python. git comes with the Xcode command-line tools: run
  `xcode-select --install` in Terminal if `git --version` asks for them.
- **Windows**: install Python from [python.org](https://www.python.org/downloads/)
  (tick *Add python.exe to PATH*) and [Git for Windows](https://git-scm.com/download/win).
  Use *PowerShell* for the commands below.

## 2. Get the source

```bash
git clone https://github.com/w00ber/Diagrammer.git
cd Diagrammer
```

## 3. Install it into its own environment

macOS / Linux:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[mcp]"
```

Windows (PowerShell):

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -e ".[mcp]"
```

`[mcp]` adds what the MCP server needs. The install takes a minute or two,
mostly for PySide6.

Check it:

```bash
python -m diagrammer.svglint --help
python -c "import diagrammer; print(diagrammer.__file__)"
```

The second line should print a path inside your `Diagrammer` folder.

## 4. Get Claude Code (for the component guide)

Install Claude Code by following
[its instructions](https://code.claude.com/docs), then
start it from inside the `Diagrammer` folder:

```bash
cd Diagrammer
claude
```

Started there, Claude Code finds the repository's `svg-component` skill in
`.claude/skills/` and its notes in `CLAUDE.md` by itself.

## Keeping it up to date

```bash
cd Diagrammer
git pull
pip install -e ".[mcp]"
```

Run the second line only when `git pull` changed `pyproject.toml`; it does
no harm otherwise.
