"""Register the fonts that ship in ``diagrammer/fonts`` with Qt and matplotlib.

Two families ship:

* **CMU Serif / CMU Sans Serif** (``cmun*.otf``), registered always: no
  platform has them.
* **STIX Two Text** (``STIXTwoText-*.ttf``, the Google Fonts build of STIX
  2.13), the default label and annotation font. macOS ships it; Windows and
  most Linux desktops do not, and without it Qt substituted whatever serif it
  found, so the default look and every label's metrics differed by platform.
  It is registered only where the system lacks the family, so a Mac keeps
  drawing with its own copy exactly as before.

matplotlib has its own font list, separate from Qt's. It draws the text runs
around inline math (``R$_1$``) in the item's font family, and fell back to
DejaVu Sans, with a warning, for any family it could not find. Each bundled
file is added there too, again only where matplotlib cannot already find the
family, once matplotlib has been imported for the first math render.

Both fonts are under the SIL Open Font License (``fonts/OFL.txt`` for CMU,
``fonts/OFL-STIX.txt`` for STIX).
"""

from __future__ import annotations

import logging
from pathlib import Path

logger = logging.getLogger(__name__)

FONTS_DIR = Path(__file__).resolve().parent.parent / "fonts"

#: Registered with Qt only where the system has no copy of its own.
_STIX = "STIX Two Text"

_mpl_done = False


def _files() -> list[Path]:
    if not FONTS_DIR.is_dir():
        return []
    return sorted(FONTS_DIR.glob("*.otf")) + sorted(FONTS_DIR.glob("*.ttf"))


def _is_stix(path: Path) -> bool:
    return path.name.startswith("STIXTwoText")


def register_qt_fonts() -> None:
    """Add the bundled fonts to Qt's font database. Needs a QGuiApplication."""
    from PySide6.QtGui import QFontDatabase

    have_stix = _STIX in QFontDatabase.families()
    for path in _files():
        if _is_stix(path) and have_stix:
            continue
        if QFontDatabase.addApplicationFont(str(path)) < 0:
            logger.warning("Could not load bundled font %s", path.name)


def register_matplotlib_fonts() -> None:
    """Add the bundled fonts matplotlib cannot already find. Idempotent and
    cheap after the first call; call it before matplotlib lays out text."""
    global _mpl_done
    if _mpl_done:
        return
    _mpl_done = True
    try:
        from matplotlib import font_manager
    except ImportError:
        return
    present: dict[str, bool] = {}
    for path in _files():
        try:
            family = font_manager.FontProperties(fname=str(path)).get_name()
        except Exception:
            logger.debug("Could not read %s", path, exc_info=True)
            continue
        if family not in present:
            try:
                font_manager.findfont(
                    font_manager.FontProperties(family=family),
                    fallback_to_default=False)
                present[family] = True
            except ValueError:
                present[family] = False
        if present[family]:
            continue
        try:
            font_manager.fontManager.addfont(str(path))
        except Exception:
            logger.debug("matplotlib could not add %s", path, exc_info=True)
