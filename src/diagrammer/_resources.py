"""Resource path resolution that works in dev, pip-installed, and frozen modes.

All bundled assets (icons, fonts, components, examples, ...) live next to the
``diagrammer`` package on disk, so ``Path(__file__).parent`` is the answer in
every mode: a source checkout, a ``pip install``, and a PyInstaller build,
where ``__file__`` points into the bundle's ``diagrammer/`` folder and the
spec's ``datas`` put the assets beside it.

Do not prefer ``sys._MEIPASS``. It is the *root* of the bundle, one level
above ``diagrammer/``, so ``_MEIPASS/examples`` does not exist (the spec puts
them at ``diagrammer/examples``). That is how File > Examples came up empty in
the 2.0.0-rc.2 app while working from source. Every other module already
resolves its assets from ``__file__``.

Use this helper instead of computing paths manually.
"""

from __future__ import annotations

from pathlib import Path

_PACKAGE_ROOT = Path(__file__).resolve().parent


def resource_path(*parts: str) -> Path:
    """Return an absolute path to a bundled resource inside the package.

    Pass path components relative to the ``diagrammer/`` package directory,
    e.g. ``resource_path("examples")`` or ``resource_path("icons", "icon_64.png")``.

    The returned path is not guaranteed to exist — callers should check
    ``.is_dir()`` / ``.is_file()`` as appropriate.
    """
    return _PACKAGE_ROOT.joinpath(*parts)
