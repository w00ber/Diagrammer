"""Theme follows polarity: keep the interface theme and the canvas polarity
agreeing, so an inverted (black) canvas sits in dark chrome and a normal
(white) one in light chrome.

One invariant, ``theme is dark == canvas is inverted``, enforced from
whichever side the user just changed:

* flipping polarity picks the matching theme (:func:`theme_for_polarity`);
* picking a theme sets the matching polarity (:func:`polarity_for_theme`).

"System" is a theme whose darkness is the operating system's. It is kept
whenever it already agrees, so a user on System in a dark OS who inverts the
canvas stays on System; only a disagreement swaps it for an explicit Light or
Dark. The rules are pure functions of plain values; only :func:`system_is_dark`
touches Qt.
"""

from __future__ import annotations


def system_is_dark() -> bool:
    """True when the OS asks for a dark appearance. Unknown counts as light
    (Qt < 6.5, or a platform that does not report a scheme)."""
    try:
        from PySide6.QtCore import Qt
        from PySide6.QtGui import QGuiApplication
        if QGuiApplication.instance() is None:
            return False
        return QGuiApplication.styleHints().colorScheme() == Qt.ColorScheme.Dark
    except Exception:
        return False


def theme_is_dark(theme: str, system_dark: bool) -> bool:
    """Whether *theme* shows dark chrome; System defers to the OS."""
    if theme == "system":
        return bool(system_dark)
    return theme == "dark"


def polarity_for_theme(theme: str, system_dark: bool) -> bool:
    """The polarity that goes with *theme*: inverted exactly when dark."""
    return theme_is_dark(theme, system_dark)


def theme_for_polarity(theme: str, inverted: bool, system_dark: bool) -> str:
    """The theme to show with *inverted*: *theme* itself if it already
    agrees (System included), otherwise the explicit Dark or Light."""
    if theme_is_dark(theme, system_dark) == bool(inverted):
        return theme
    return "dark" if inverted else "light"
