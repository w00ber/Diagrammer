"""SettingsDialog — application-wide style and behavior settings."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QBrush, QColor, QKeySequence
import logging

from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QKeySequenceEdit,
    QLabel,
    QLineEdit,
    QButtonGroup,
    QPushButton,
    QRadioButton,
    QScrollArea,
    QSplitter,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)


logger = logging.getLogger(__name__)

_SETTINGS_FILE = Path.home() / ".diagrammer" / "settings.json"


def _parse_color(value, default: QColor) -> QColor:
    """Parse a color value from settings/defaults with robust ARGB support.

    Qt's ``QColor`` string constructor is documented to accept
    ``"#AARRGGBB"`` (8 hex digits) as alpha-prefixed hex, but on some
    platform/PySide6 combinations — observed on Windows PyInstaller
    builds — the 8-digit form round-trips through an *invalid* QColor
    on the way back in, which then re-serializes as opaque black on
    save. Once that's written to ``settings.json`` the shape-annotation
    default fill becomes a solid black fill forever.

    To avoid relying on QColor's hex parser for the ARGB case, we parse
    ``"#AARRGGBB"`` manually here and only fall through to the QColor
    constructor for shorter forms. If parsing fails or produces an
    invalid color, we return a copy of ``default``.
    """
    if not isinstance(value, str) or not value:
        return QColor(default)
    if len(value) == 9 and value.startswith("#"):
        try:
            a = int(value[1:3], 16)
            r = int(value[3:5], 16)
            g = int(value[5:7], 16)
            b = int(value[7:9], 16)
            return QColor(r, g, b, a)
        except ValueError:
            pass
    c = QColor(value)
    return c if c.isValid() else QColor(default)


#: The stock canvas: white page, light-grey grid. "Default" in Settings ▸
#: Appearance and View ▸ Appearance.
DEFAULT_CANVAS_COLORS: dict[str, str] = {
    "background": "#ffffff", "grid": "#dcdcdc", "grid_major": "#bebebe",
}


def copy_appearance(state: dict) -> dict:
    """A copy of an appearance state deep enough that edits don't alias."""
    out = dict(state)
    out["custom_canvas_colors"] = dict(state["custom_canvas_colors"])
    return out


class AppSettings:
    """Central store for application-wide default settings, persisted to disk."""

    def __init__(self) -> None:
        self.reset_all()
        self.load()

    def reset_all(self) -> None:
        """Reset all settings to factory defaults from defaults.yaml."""
        from diagrammer.defaults import get as _d

        # Appearance / theme
        # One of: "system", "light", "dark". "system" lets the OS style
        # decide (native look, honors Windows dark mode); "light"/"dark"
        # force a Fusion palette in that mode. The canvas and library
        # panel always render on a light background regardless of the
        # chrome theme, because the diagram artwork is authored that way.
        self.theme: str = "system"

        # Display polarity (View ▸ Invert Polarity): draw the canvas
        # white-on-black, and export the same way. A view setting — no
        # stored colour changes; see diagrammer.utils.polarity.
        self.invert_polarity: bool = False

        # View ▸ Appearance ▸ Theme Follows Polarity: keep the interface
        # theme dark exactly when the canvas is inverted, from whichever
        # side changes (diagrammer.utils.theme_lock).
        self.theme_follows_polarity: bool = True

        # Canvas colours, independent of the interface theme above.
        # "default" is white with the stock grid (DEFAULT_CANVAS_COLORS);
        # "custom" uses custom_canvas_colors, which the user edits and which
        # survive switching back to default and out again. ``background``
        # also paints the library panel; ``grid``/``grid_major`` are the
        # minor/major snap-grid lines. Polarity (above) is applied on top
        # of whichever is active and never rewrites them.
        self.canvas_colors: str = "default"
        self.custom_canvas_colors: dict[str, str] = dict(DEFAULT_CANVAS_COLORS)

        # Line styles (wiring)
        self.default_line_width = _d("wiring", "line_width", 3.0)
        self.default_line_color = QColor(_d("wiring", "line_color", "#323232"))
        self.default_corner_radius = _d("wiring", "corner_radius", 8.0)
        self.default_routing_mode = _d("wiring", "routing_mode", "ortho")
        self.default_crossover_style = _d("wiring", "crossover_style", "plain")
        self.show_junction_dots = _d("wiring", "junction_dots", True)
        # Regularize Wiring mode (Routing menu, toolbar, Shift+W): new wires
        # take their leads' width and colour, disagreements are reported on
        # the canvas, hand-set styles are marked deliberate. Issue #47.
        self.regularize_wiring = _d("wiring", "regularize", True)
        # Which components show their ports while a wire is being drawn:
        # "all", "nearby" (source + components near the cursor) or
        # "target" (only the snap target lights up).
        self.wiring_port_reveal = _d("wiring", "port_reveal", "nearby")
        # Wire direction-arrow defaults (per-arrow overrides live on the
        # WireArrow itself; None fields resolve against these at paint time)
        self.default_wire_arrow_style = _d("wiring", "arrow_style", "filled")
        self.default_wire_arrow_size = _d("wiring", "arrow_size", 14.0)
        self.default_wire_arrow_line_width = _d("wiring", "arrow_line_width", 2.0)
        # Routable cables: the bend radius a new cable gets, per
        # "<kind>/<spec>" (Properties > Use as Default). Empty: each cable
        # type's own default from items/cable_render.py.
        self.cable_bend_radius = {}

        # Snap behavior
        self.snap_to_port = _d("snap", "snap_to_port", True)
        self.snap_to_angle = _d("snap", "snap_to_angle", False)
        self.snap_to_grid = _d("snap", "snap_to_grid", True)
        self.angle_snap_increment = _d("snap", "angle_snap_increment", 15.0)
        # Arrow-key nudge step as a fraction of the current grid spacing.
        # Shift+Arrow uses half this value for fine nudge.
        self.nudge_fraction = _d("snap", "nudge_fraction", 0.2)

        # Routing menu state
        self.discrete_angle_routing = _d("routing", "discrete_angle", False)

        # Component styles
        self.default_component_fill = QColor(255, 255, 255, 0)

        # Annotation defaults
        self.default_annotation_font = _d("annotation", "font_family", "STIX Two Text")
        self.default_annotation_size = _d("annotation", "font_size", 12.0)
        self.default_annotation_color = QColor(_d("annotation", "text_color", "#000000"))
        self.default_annotation_bold = _d("annotation", "bold", False)
        self.default_annotation_italic = _d("annotation", "italic", False)

        # Convert annotation text to filled outlines (paths) when copying
        # to the clipboard or exporting to SVG/PDF. Default on so pasted
        # output renders identically on machines that don't have the
        # source font installed — the alternative is type objects that
        # silently fall back to a different glyph set in Illustrator.
        # LaTeX math is unaffected: it's already path-based.
        self.annotation_text_as_outlines: bool = True
        # How optional component labels turn with their part
        # (items/label_item.py, LABEL_ORIENTATIONS): "smart" leans with a
        # slanted part but never reads upside down or mirrored,
        # "horizontal" is always level, "rigid" turns and mirrors with it.
        self.label_orientation: str = "smart"
        # Hovering a part shows its library name: at once in the library
        # panel, after the usual tooltip delay on the canvas.
        self.show_hover_names: bool = True
        # How long the pointer rests on a placed part before its name shows.
        self.hover_name_delay_ms: int = 500
        # Font for inline $...$ math (matplotlib mathtext fontset), for
        # annotations and component labels. "auto" follows the text font:
        # a sans text font gives sans math. See annotation_item.
        self.math_fontset: str = "auto"

        # Shape/line annotation defaults
        self.default_shape_stroke_color = QColor(_d("shape", "stroke_color", "#323232"))
        self.default_shape_stroke_width = _d("shape", "stroke_width", 2.0)
        # Use _parse_color rather than QColor(str) directly so the
        # 8-digit ARGB default ("#00ffffff") is decoded reliably on
        # every platform — see _parse_color's docstring for why.
        self.default_shape_fill_color = _parse_color(
            _d("shape", "fill_color", "#00ffffff"),
            QColor(255, 255, 255, 0),
        )
        self.default_shape_dash_style = _d("shape", "dash_style", "solid")
        self.default_shape_corner_radius = _d("shape", "corner_radius", 0.0)
        self.default_shape_cap_style = _d("shape", "cap_style", "round")
        self.default_shape_arrow_type = _d("shape", "arrow_type", "triangle")
        self.default_shape_arrow_scale = _d("shape", "arrow_scale", 1.0)
        self.default_shape_arrow_extend = _d("shape", "arrow_extend", 0.0)

        # Export scaling — fraction of scene size (0.33 = 33%)
        self.export_scale: float = _d("export", "scale", 0.33)

        # Library
        self.hidden_libraries: set[str] = set()
        self.library_view_mode = "tree"  # "tree" or "grid"
        # Additional library directories. Each entry: {"path": str, "enabled": bool}.
        self.custom_library_paths: list[dict] = []

        # Keyboard shortcut user overrides: {action_id: portable_key_string}
        self.keyboard_shortcuts: dict[str, str] = {}

        # Floating on-canvas keyboard-shortcut hint overlay. Off by default;
        # toggled at runtime with '?' (or Help → Keyboard Shortcut Hints).
        self.show_shortcut_overlay: bool = False
        self.shortcut_overlay_corner: str = "top-right"

        # Library tab UI state: parent group names whose child list is expanded.
        # Default empty = everything collapsed on first run.
        self.library_tab_expanded: list[str] = []

        # Session
        self.last_opened_file: str = ""
        self.last_directory: str = ""
        self.recent_files: list[str] = []

        # User-saved compounds: when enabled, every compound saved via
        # "Create Component from Selection" is automatically registered with
        # the library. The list persists the actual file paths so they
        # reappear on next launch.
        self.auto_add_saved_compounds: bool = True
        self.user_compound_files: list[str] = []
        # Routing ▸ Convert Diagram to Library also switches the library
        # panel to the target weight library (PAPER_2pt <-> SLIDES_3pt), so
        # new parts are drawn at the weight the diagram is now in. Edits
        # hidden_libraries; see wirecheck.scene.hidden_after_convert.
        self.sync_library_panel_on_convert: bool = True
        # The mode and presentation File ▸ New starts a diagram in: the
        # last one picked (modes phase 1, modes/profile.py). Stored as the
        # profile's data; Circuits · Slides on a fresh install, which is
        # what the library panel showed on first launch before modes.
        self.new_document_profile: dict = {"mode": "circuits",
                                           "presentation": "slides"}
        # True once whole-library hides of mode libraries (the old way of
        # choosing a weight) have been handed back to the document profile.
        # See apply_library_defaults.
        self.library_hides_migrated: bool = False
        # The first-launch tour (panels/coachmarks.py). Cleared once it has
        # been seen or skipped; Help ▸ Show Tour plays it regardless.
        self.show_coach_marks: bool = True
        # Per-library convention overrides, keyed by profile name, holding
        # ONLY the fields the user changed. Storing a full profile would
        # freeze the shipped defaults, so a later correction to one — a
        # measured corner radius, say — would never reach anyone who had
        # opened this dialog once.
        self.library_profiles: dict[str, dict] = {}
        # The user's saved wire styles (Properties ▸ Save Style…), shared
        # by every document: {"mode/style": {field: value} | None}, None
        # meaning a shipped style the user deleted. modes/wire_styles.py.
        self.user_wire_styles: dict = {}
        from diagrammer.modes.wire_styles import set_user_styles
        set_user_styles(self.user_wire_styles)

        # External applications offered in the library panel's "Open With"
        # submenu, most-recently-used first. Each entry is a launchable
        # app: a bundle path on macOS, an .exe path on Windows, or an
        # executable name/path elsewhere. Empty by default — the submenu
        # also offers any well-known editor it detects on disk, and an
        # app only lands here once the user picks it.
        self.external_editors: list[str] = []

        # Math rendering: when True, ``$$...$$`` display-math annotations
        # are rendered through matplotlib's ``usetex`` mode (requires a
        # system LaTeX install) in preference to the pure-Python ziamath
        # backend. Useful when ziamath's bracket sizing or layout falls
        # short and the user has MacTeX/TeX Live available.
        # Default to True so users with a system LaTeX install get the
        # highest-quality output (real TeX typesetting) without having
        # to discover the setting. If LaTeX isn't available the renderer
        # in annotation_item.py automatically falls back to ziamath /
        # mathtext, so this default is safe even on machines without
        # MacTeX/TeX Live.
        self.prefer_system_latex_for_math: bool = True
        # Optional explicit path to the directory containing the ``latex``
        # binary (and friends like ``dvips``, ``gs``). Needed on macOS
        # when launching from a .app bundle, because GUI processes don't
        # inherit the shell PATH where ``/Library/TeX/texbin`` is added.
        # Empty string means "use the inherited PATH".
        self.latex_bin_path: str = ""
        # Matrix typography knobs (LaTeX usetex path only). These map to
        # \arraycolsep (inter-column spacing inside bmatrix/pmatrix/array)
        # and \arraystretch (row-height multiplier). The LaTeX defaults
        # are 5pt and 1.0 respectively — both look cramped through
        # matplotlib's tight-bbox cropping.
        self.latex_arraycolsep_pt: float = 48.0
        self.latex_arraystretch: float = 1.15

        # Settings dialog window size [w, h], applied when it is shown (a
        # Qt geometry blob restored before the first show did not stick on
        # macOS), and the library splitter as a hex-encoded QByteArray.
        self.settings_dialog_size: list[int] = []
        self.settings_dialog_page: int = 0
        self.settings_dialog_splitter_state: str = ""

        # True only on the very first launch (no settings file on disk yet).
        # Used to populate sensible default visible libraries once we have
        # a scanned ComponentLibrary to inspect.
        self._first_launch: bool = not _SETTINGS_FILE.exists()

    def apply_library_defaults(self, library) -> None:
        """Library visibility on a fresh install, and once after upgrading
        to document profiles.

        Which libraries the panel offers is now the document's choice: its
        mode and presentation (modes/profile.py). ``hidden_libraries`` stays
        as the user's own filter on top of that. So a fresh install hides
        nothing, and on the first run with profiles every library a mode
        declares that was hidden *whole* is shown again: hiding PAPER_2pt
        to work in SLIDES_3pt was the old way of choosing a weight, and left
        in place it would empty the panel of a Paper document. Folders the
        user hid inside a library stay hidden.
        """
        if library is None:
            return
        if self._first_launch:
            self.hidden_libraries = set()
            self._first_launch = False
            self.library_hides_migrated = True
            self.save()
            return
        if self.library_hides_migrated:
            return
        from diagrammer.modes import builtin_modes
        declared = {lib.name.casefold() for m in builtin_modes()
                    if not m.shared for lib in m.libraries}
        by_top: dict[str, list[str]] = {}
        for cat in library.categories.keys():
            top = cat.split("/", 1)[0]
            if top.casefold() in declared:
                by_top.setdefault(top, []).append(cat)
        for cats in by_top.values():
            if cats and all(c in self.hidden_libraries for c in cats):
                self.hidden_libraries.difference_update(cats)
        self.library_hides_migrated = True
        self.save()

    def save(self) -> None:
        """Persist settings to disk."""
        try:
            # Pull live keyboard overrides from the registry
            from diagrammer import shortcuts as _sc
            self.keyboard_shortcuts = _sc.dump_user_overrides()
            _SETTINGS_FILE.parent.mkdir(parents=True, exist_ok=True)
            data = {
                "default_line_width": self.default_line_width,
                "default_line_color": self.default_line_color.name(),
                "default_corner_radius": self.default_corner_radius,
                "default_routing_mode": self.default_routing_mode,
                "default_crossover_style": self.default_crossover_style,
                "show_junction_dots": self.show_junction_dots,
                "regularize_wiring": self.regularize_wiring,
                "wiring_port_reveal": self.wiring_port_reveal,
                "default_wire_arrow_style": self.default_wire_arrow_style,
                "default_wire_arrow_size": self.default_wire_arrow_size,
                "default_wire_arrow_line_width": self.default_wire_arrow_line_width,
                "cable_bend_radius": dict(self.cable_bend_radius),
                "snap_to_port": self.snap_to_port,
                "snap_to_angle": self.snap_to_angle,
                "snap_to_grid": self.snap_to_grid,
                "angle_snap_increment": self.angle_snap_increment,
                "nudge_fraction": self.nudge_fraction,
                "discrete_angle_routing": self.discrete_angle_routing,
                "hidden_libraries": sorted(self.hidden_libraries),
                "library_view_mode": self.library_view_mode,
                "custom_library_paths": self.custom_library_paths,
                "keyboard_shortcuts": self.keyboard_shortcuts,
                "show_shortcut_overlay": self.show_shortcut_overlay,
                "shortcut_overlay_corner": self.shortcut_overlay_corner,
                "library_tab_expanded": self.library_tab_expanded,
                "last_opened_file": self.last_opened_file,
                "last_directory": self.last_directory,
                "recent_files": self.recent_files[:10],
                "auto_add_saved_compounds": self.auto_add_saved_compounds,
                "sync_library_panel_on_convert": self.sync_library_panel_on_convert,
                "new_document_profile": self.new_document_profile,
                "library_hides_migrated": self.library_hides_migrated,
                "show_coach_marks": self.show_coach_marks,
                "user_compound_files": self.user_compound_files,
                "library_profiles": self.library_profiles,
                "user_wire_styles": self.user_wire_styles,
                "external_editors": self.external_editors,
                "prefer_system_latex_for_math": self.prefer_system_latex_for_math,
                "latex_bin_path": self.latex_bin_path,
                "latex_arraycolsep_pt": self.latex_arraycolsep_pt,
                "latex_arraystretch": self.latex_arraystretch,
                "default_annotation_font": self.default_annotation_font,
                "default_annotation_size": self.default_annotation_size,
                "default_annotation_color": self.default_annotation_color.name(),
                "default_annotation_bold": self.default_annotation_bold,
                "default_annotation_italic": self.default_annotation_italic,
                "annotation_text_as_outlines": self.annotation_text_as_outlines,
                "label_orientation": self.label_orientation,
                "show_hover_names": self.show_hover_names,
                "hover_name_delay_ms": self.hover_name_delay_ms,
                "math_fontset": self.math_fontset,
                "default_shape_stroke_color": self.default_shape_stroke_color.name(),
                "default_shape_stroke_width": self.default_shape_stroke_width,
                # Serialize the fill color as both an explicit RGBA
                # tuple and the legacy "#AARRGGBB" hex string. The
                # tuple is the source of truth on load; the hex is a
                # fallback for older builds and a human-readable hint.
                "default_shape_fill_color": self.default_shape_fill_color.name(QColor.NameFormat.HexArgb),
                "default_shape_fill_rgba": [
                    self.default_shape_fill_color.red(),
                    self.default_shape_fill_color.green(),
                    self.default_shape_fill_color.blue(),
                    self.default_shape_fill_color.alpha(),
                ],
                "default_shape_dash_style": self.default_shape_dash_style,
                "default_shape_corner_radius": self.default_shape_corner_radius,
                "default_shape_cap_style": self.default_shape_cap_style,
                "default_shape_arrow_type": self.default_shape_arrow_type,
                "default_shape_arrow_scale": self.default_shape_arrow_scale,
                "default_shape_arrow_extend": self.default_shape_arrow_extend,
                "export_scale": self.export_scale,
                "theme": self.theme,
                "invert_polarity": self.invert_polarity,
                "theme_follows_polarity": self.theme_follows_polarity,
                "canvas_colors": self.canvas_colors,
                "custom_canvas_colors": self.custom_canvas_colors,
                "settings_dialog_size": self.settings_dialog_size,
                "settings_dialog_page": self.settings_dialog_page,
                "settings_dialog_splitter_state": self.settings_dialog_splitter_state,
            }
            import json
            _SETTINGS_FILE.write_text(json.dumps(data, indent=2))
        except Exception:
            logger.debug("Failed to save settings to %s", _SETTINGS_FILE, exc_info=True)

    def load(self) -> None:
        """Load settings from disk if available."""
        try:
            if _SETTINGS_FILE.exists():
                import json
                data = json.loads(_SETTINGS_FILE.read_text())
                self.default_line_width = data.get("default_line_width", self.default_line_width)
                color = data.get("default_line_color")
                if color:
                    self.default_line_color = QColor(color)
                self.default_corner_radius = data.get("default_corner_radius", self.default_corner_radius)
                self.default_routing_mode = data.get("default_routing_mode", self.default_routing_mode)
                self.default_crossover_style = data.get("default_crossover_style", self.default_crossover_style)
                self.show_junction_dots = data.get("show_junction_dots", self.show_junction_dots)
                self.regularize_wiring = bool(
                    data.get("regularize_wiring", self.regularize_wiring))
                self.wiring_port_reveal = data.get("wiring_port_reveal", self.wiring_port_reveal)
                if self.wiring_port_reveal not in ("all", "nearby", "target"):
                    self.wiring_port_reveal = "nearby"
                self.default_wire_arrow_style = data.get("default_wire_arrow_style", self.default_wire_arrow_style)
                self.default_wire_arrow_size = data.get("default_wire_arrow_size", self.default_wire_arrow_size)
                self.default_wire_arrow_line_width = data.get("default_wire_arrow_line_width", self.default_wire_arrow_line_width)
                radii = data.get("cable_bend_radius")
                if isinstance(radii, dict):
                    self.cable_bend_radius = {
                        str(k): float(v) for k, v in radii.items()
                        if isinstance(v, (int, float)) and v >= 0}
                self.snap_to_port = data.get("snap_to_port", self.snap_to_port)
                self.snap_to_angle = data.get("snap_to_angle", self.snap_to_angle)
                self.snap_to_grid = data.get("snap_to_grid", self.snap_to_grid)
                self.angle_snap_increment = data.get("angle_snap_increment", self.angle_snap_increment)
                self.nudge_fraction = data.get("nudge_fraction", self.nudge_fraction)
                self.discrete_angle_routing = data.get("discrete_angle_routing", self.discrete_angle_routing)
                self.hidden_libraries = set(data.get("hidden_libraries", []))
                self.library_view_mode = data.get("library_view_mode", self.library_view_mode)
                raw_paths = data.get("custom_library_paths", [])
                migrated: list[dict] = []
                for entry in raw_paths:
                    if isinstance(entry, str):
                        migrated.append({"path": entry, "enabled": True})
                    elif isinstance(entry, dict) and "path" in entry:
                        migrated.append({
                            "path": entry["path"],
                            "enabled": bool(entry.get("enabled", True)),
                        })
                self.custom_library_paths = migrated
                # Keyboard shortcut overrides
                self.keyboard_shortcuts = dict(data.get("keyboard_shortcuts", {}))
                self.show_shortcut_overlay = data.get(
                    "show_shortcut_overlay", self.show_shortcut_overlay)
                self.shortcut_overlay_corner = data.get(
                    "shortcut_overlay_corner", self.shortcut_overlay_corner)
                self.library_tab_expanded = list(
                    data.get("library_tab_expanded", []))
                from diagrammer import shortcuts as _sc
                _sc.reset_all_overrides()
                _sc.load_user_overrides(self.keyboard_shortcuts)
                self.last_opened_file = data.get("last_opened_file", "")
                self.last_directory = data.get("last_directory", "")
                self.recent_files = data.get("recent_files", [])[:10]
                self.auto_add_saved_compounds = data.get(
                    "auto_add_saved_compounds", self.auto_add_saved_compounds)
                self.user_compound_files = data.get("user_compound_files", [])
                self.sync_library_panel_on_convert = bool(data.get(
                    "sync_library_panel_on_convert",
                    self.sync_library_panel_on_convert))
                raw_new = data.get("new_document_profile")
                if isinstance(raw_new, dict) and raw_new.get("mode"):
                    self.new_document_profile = dict(raw_new)
                self.library_hides_migrated = bool(data.get(
                    "library_hides_migrated", self.library_hides_migrated))
                self.show_coach_marks = bool(data.get(
                    "show_coach_marks", self.show_coach_marks))
                raw_styles = data.get("user_wire_styles", {})
                if isinstance(raw_styles, dict):
                    from diagrammer.modes.wire_styles import (
                        set_user_styles,
                        user_styles,
                    )
                    set_user_styles(raw_styles)
                    self.user_wire_styles = user_styles()
                raw_profiles = data.get("library_profiles", {})
                if isinstance(raw_profiles, dict):
                    self.library_profiles = {
                        str(k): dict(v) for k, v in raw_profiles.items()
                        if isinstance(v, dict)}
                self.external_editors = data.get("external_editors", [])
                self.prefer_system_latex_for_math = data.get(
                    "prefer_system_latex_for_math",
                    self.prefer_system_latex_for_math)
                self.latex_bin_path = data.get(
                    "latex_bin_path", self.latex_bin_path)
                self.latex_arraycolsep_pt = data.get(
                    "latex_arraycolsep_pt", self.latex_arraycolsep_pt)
                self.latex_arraystretch = data.get(
                    "latex_arraystretch", self.latex_arraystretch)
                self.default_annotation_font = data.get("default_annotation_font", self.default_annotation_font)
                self.default_annotation_size = data.get("default_annotation_size", self.default_annotation_size)
                ac = data.get("default_annotation_color")
                if ac:
                    self.default_annotation_color = QColor(ac)
                self.default_annotation_bold = data.get("default_annotation_bold", self.default_annotation_bold)
                self.default_annotation_italic = data.get("default_annotation_italic", self.default_annotation_italic)
                if "label_orientation" in data:
                    lo = str(data["label_orientation"])
                    if lo in ("smart", "horizontal", "rigid"):
                        self.label_orientation = lo
                elif data.get("keep_labels_upright") is False:
                    # Settings from before the three-way choice: "off"
                    # meant rigid; "on" becomes the new smart default.
                    self.label_orientation = "rigid"
                self.math_fontset = str(data.get("math_fontset", self.math_fontset))
                self.show_hover_names = bool(
                    data.get("show_hover_names", self.show_hover_names))
                try:
                    self.hover_name_delay_ms = max(0, min(5000, int(data.get(
                        "hover_name_delay_ms", self.hover_name_delay_ms))))
                except (TypeError, ValueError):
                    pass
                self.annotation_text_as_outlines = data.get(
                    "annotation_text_as_outlines",
                    self.annotation_text_as_outlines)
                sc = data.get("default_shape_stroke_color")
                if sc:
                    self.default_shape_stroke_color = QColor(sc)
                self.default_shape_stroke_width = data.get("default_shape_stroke_width", self.default_shape_stroke_width)
                # Fill color: prefer the explicit rgba tuple if present
                # (unambiguous, platform-independent). Fall back to the
                # legacy "#AARRGGBB" hex string via _parse_color, which
                # handles the 8-digit form correctly on all platforms.
                rgba = data.get("default_shape_fill_rgba")
                if (
                    isinstance(rgba, (list, tuple))
                    and len(rgba) == 4
                    and all(isinstance(x, int) for x in rgba)
                ):
                    self.default_shape_fill_color = QColor(
                        rgba[0], rgba[1], rgba[2], rgba[3])
                else:
                    fc = data.get("default_shape_fill_color")
                    if fc:
                        parsed = _parse_color(
                            fc, self.default_shape_fill_color)
                        # Heal a known corruption: older builds on
                        # Windows persisted an opaque black fill after
                        # a round-trip of the 8-digit ARGB default.
                        # If we see opaque black in an unupgraded file
                        # (no explicit rgba tuple), treat it as the
                        # transparent-fill default instead.
                        if (
                            parsed.alpha() == 255
                            and parsed.red() == 0
                            and parsed.green() == 0
                            and parsed.blue() == 0
                        ):
                            parsed = QColor(255, 255, 255, 0)
                        self.default_shape_fill_color = parsed
                self.default_shape_dash_style = data.get("default_shape_dash_style", self.default_shape_dash_style)
                self.default_shape_corner_radius = data.get("default_shape_corner_radius", self.default_shape_corner_radius)
                self.default_shape_cap_style = data.get("default_shape_cap_style", self.default_shape_cap_style)
                self.default_shape_arrow_type = data.get("default_shape_arrow_type", self.default_shape_arrow_type)
                self.default_shape_arrow_scale = data.get("default_shape_arrow_scale", self.default_shape_arrow_scale)
                self.default_shape_arrow_extend = data.get("default_shape_arrow_extend", self.default_shape_arrow_extend)
                self.export_scale = data.get("export_scale", self.export_scale)
                self.invert_polarity = bool(
                    data.get("invert_polarity", self.invert_polarity))
                self.theme_follows_polarity = bool(data.get(
                    "theme_follows_polarity", self.theme_follows_polarity))
                theme = data.get("theme", self.theme)
                if theme in ("system", "light", "dark"):
                    self.theme = theme
                self._load_canvas_colors(data)
                self.settings_dialog_size = _size_pair(
                    data.get("settings_dialog_size"))
                self.settings_dialog_page = int(
                    data.get("settings_dialog_page", 0) or 0)
                self.settings_dialog_splitter_state = data.get(
                    "settings_dialog_splitter_state", "")
        except Exception:
            logger.debug("Failed to load settings from %s", _SETTINGS_FILE, exc_info=True)


    def _load_canvas_colors(self, data: dict) -> None:
        """Read canvas colours, migrating the old per-theme ``theme_colors``.

        Older settings kept a background/grid set per interface theme, and
        the Settings theme radios switched between them, so "System" then
        "Light" was the way back to your own colours. Now there is one custom
        set. On first load after the change, the set of the theme that was
        active becomes it, and is selected only if it was actually changed
        from the stock colours.
        """
        def valid(d) -> dict[str, str]:
            out = {}
            if isinstance(d, dict):
                for k in DEFAULT_CANVAS_COLORS:
                    v = d.get(k)
                    if isinstance(v, str) and QColor(v).isValid():
                        out[k] = QColor(v).name()
            return out

        if "canvas_colors" in data or "custom_canvas_colors" in data:
            self.custom_canvas_colors = {**DEFAULT_CANVAS_COLORS,
                                         **valid(data.get("custom_canvas_colors"))}
            mode = data.get("canvas_colors", "default")
            self.canvas_colors = mode if mode in ("default", "custom") else "default"
            return
        legacy = data.get("theme_colors")
        if isinstance(legacy, dict):
            mine = {**DEFAULT_CANVAS_COLORS, **valid(legacy.get(self.theme))}
            self.custom_canvas_colors = mine
            self.canvas_colors = ("custom" if mine != DEFAULT_CANVAS_COLORS
                                  else "default")

    def active_canvas_colors(self) -> dict[str, str]:
        """The canonical canvas colours in force (before polarity)."""
        if self.canvas_colors == "custom":
            return {**DEFAULT_CANVAS_COLORS, **self.custom_canvas_colors}
        return dict(DEFAULT_CANVAS_COLORS)

    def current_background_color(self) -> QColor:
        """Canvas + library panel background, before polarity."""
        return QColor(self.active_canvas_colors()["background"])

    def current_grid_color(self) -> QColor:
        """Minor gridline colour, before polarity."""
        return QColor(self.active_canvas_colors()["grid"])

    def current_grid_major_color(self) -> QColor:
        """Major gridline colour, before polarity."""
        return QColor(self.active_canvas_colors()["grid_major"])

    def enabled_custom_library_paths(self) -> list[str]:
        """Return only the custom library paths the user has enabled."""
        return [
            entry["path"]
            for entry in self.custom_library_paths
            if entry.get("enabled", True)
        ]


def _size_pair(value) -> list[int]:
    """``[w, h]`` from a saved value, or ``[]`` if it isn't two positive ints."""
    try:
        w, h = (int(v) for v in value)
    except (TypeError, ValueError):
        return []
    return [w, h] if w > 0 and h > 0 else []


# Singleton instance
app_settings = AppSettings()


class _PageList(QWidget):
    """Settings pages picked from a list down the left side.

    Replaces a QTabWidget, whose tab row stopped fitting once there were
    seven pages: macOS elides the titles rather than wrapping or scrolling
    them. A list has room for any number of pages and shows every title
    in full. Mirrors the bits of QTabWidget's API the dialog uses.
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        from PySide6.QtWidgets import QListWidget, QStackedWidget
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)
        self._list = QListWidget()
        self._list.setObjectName("settingsPageList")
        self._list.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._stack = QStackedWidget()
        self._list.currentRowChanged.connect(self._stack.setCurrentIndex)
        lay.addWidget(self._list)
        lay.addWidget(self._stack, 1)

    def addTab(self, widget: QWidget, title: str) -> int:
        from PySide6.QtCore import QSize
        from PySide6.QtWidgets import QListWidgetItem
        fm = self._list.fontMetrics()
        item = QListWidgetItem(f"  {title}")
        item.setSizeHint(QSize(0, fm.height() + 12))
        self._list.addItem(item)
        index = self._stack.addWidget(widget)
        # Wide enough for the longest title, no wider.
        widest = max(fm.horizontalAdvance(self._list.item(i).text())
                     for i in range(self._list.count()))
        self._list.setFixedWidth(widest + 32)
        if self._list.currentRow() < 0:
            self._list.setCurrentRow(0)
        return index

    def count(self) -> int:
        return self._stack.count()

    def currentIndex(self) -> int:
        return self._stack.currentIndex()

    def setCurrentIndex(self, index: int) -> None:
        if 0 <= index < self.count():
            self._list.setCurrentRow(index)

    def tabText(self, index: int) -> str:
        item = self._list.item(index)
        return item.text().strip() if item is not None else ""

    def widget(self, index: int) -> QWidget | None:
        return self._stack.widget(index)


class SettingsDialog(QDialog):
    """Dialog for editing application-wide style, snap, and library settings."""

    def __init__(self, settings: AppSettings, parent=None, library=None):
        super().__init__(parent)
        self._settings = settings
        self._library = library
        self.setWindowTitle("Settings")
        self.setMinimumWidth(400)
        # Default size; showEvent applies the size the user left it at.
        self.resize(720, 780)
        self._size_restored = False

        layout = QVBoxLayout(self)
        tabs = _PageList()
        self._pages = tabs
        layout.addWidget(tabs)

        def _scrollable(content: QWidget) -> QScrollArea:
            # Wrap a tab's content in a scroll area so that tabs with a lot
            # of widgets (notably the library category list) don't force the
            # whole dialog's minimum size to match their natural height,
            # which otherwise makes the dialog fill the screen vertically
            # with no way to shrink it.
            sa = QScrollArea()
            sa.setWidgetResizable(True)
            sa.setFrameShape(QScrollArea.Shape.NoFrame)
            sa.setWidget(content)
            return sa

        # -- Line Styles tab --
        line_tab = QWidget()
        line_layout = QVBoxLayout(line_tab)

        line_group = QGroupBox("Connection Line Defaults")
        line_form = QFormLayout()

        self._line_width_spin = QDoubleSpinBox()
        self._line_width_spin.setRange(0.5, 20.0)
        self._line_width_spin.setValue(settings.default_line_width)
        self._line_width_spin.setSuffix(" pt")
        self._line_width_spin.setSingleStep(0.5)
        line_form.addRow("Line width:", self._line_width_spin)

        self._line_color = QColor(settings.default_line_color)
        self._line_color_btn = QPushButton()
        self._line_color_btn.setFixedSize(60, 24)
        self._line_color_btn.setAutoDefault(False)
        self._update_color_btn(self._line_color_btn, self._line_color)
        self._line_color_btn.clicked.connect(self._pick_line_color)
        line_form.addRow("Line color:", self._line_color_btn)

        self._corner_radius_spin = QDoubleSpinBox()
        self._corner_radius_spin.setRange(0.0, 50.0)
        self._corner_radius_spin.setValue(settings.default_corner_radius)
        self._corner_radius_spin.setSuffix(" pt")
        self._corner_radius_spin.setSingleStep(1.0)
        line_form.addRow("Corner radius:", self._corner_radius_spin)

        from diagrammer.items.connection_item import ROUTINGS
        self._routing_mode_combo = QComboBox()
        self._routing_mode_combo.addItems(list(ROUTINGS))
        self._routing_mode_combo.setCurrentText(settings.default_routing_mode)
        line_form.addRow("Routing style:", self._routing_mode_combo)

        self._crossover_combo = QComboBox()
        self._crossover_combo.addItems(["plain", "hop"])
        self._crossover_combo.setCurrentText(settings.default_crossover_style)
        self._crossover_combo.setToolTip(
            "How unconnected wire crossings render by default: a plain "
            "crossing, or a semicircle hop on the top wire. Right-click "
            "any crossing on the canvas to override it individually.")
        line_form.addRow("Wire crossings:", self._crossover_combo)

        self._junction_dots_cb = QCheckBox("Show junction dots")
        self._junction_dots_cb.setChecked(settings.show_junction_dots)
        self._junction_dots_cb.setToolTip(
            "Draw a filled dot where two or more wires meet at a junction. "
            "Visual only — the wires stay electrically connected either way.")
        line_form.addRow("", self._junction_dots_cb)

        self._port_reveal_combo = QComboBox()
        for label, key in (("Nearby components", "nearby"),
                           ("All components", "all"),
                           ("Snap target only", "target")):
            self._port_reveal_combo.addItem(label, key)
        idx = self._port_reveal_combo.findData(settings.wiring_port_reveal)
        self._port_reveal_combo.setCurrentIndex(max(idx, 0))
        self._port_reveal_combo.setToolTip(
            "Which ports are shown while you draw a wire. 'Nearby' shows "
            "ports on the source part and on parts close to the cursor; "
            "'All' shows every port on the canvas; 'Snap target only' shows "
            "just the port the wire will attach to. Snapping works the same "
            "in every mode.")
        line_form.addRow("Show ports while wiring:", self._port_reveal_combo)

        self._wire_arrow_style_combo = QComboBox()
        self._wire_arrow_style_combo.addItems(["filled", "open"])
        self._wire_arrow_style_combo.setCurrentText(settings.default_wire_arrow_style)
        self._wire_arrow_style_combo.setToolTip(
            "Default style for wire direction arrows (Ctrl+Alt+click a "
            "wire to place one). Arrows without an explicit per-arrow "
            "style follow this setting.")
        line_form.addRow("Direction arrows:", self._wire_arrow_style_combo)

        self._wire_arrow_size_spin = QDoubleSpinBox()
        self._wire_arrow_size_spin.setRange(4.0, 60.0)
        self._wire_arrow_size_spin.setValue(settings.default_wire_arrow_size)
        self._wire_arrow_size_spin.setSuffix(" pt")
        self._wire_arrow_size_spin.setSingleStep(1.0)
        line_form.addRow("Arrow size:", self._wire_arrow_size_spin)

        self._wire_arrow_lw_spin = QDoubleSpinBox()
        self._wire_arrow_lw_spin.setRange(0.5, 10.0)
        self._wire_arrow_lw_spin.setValue(settings.default_wire_arrow_line_width)
        self._wire_arrow_lw_spin.setSuffix(" pt")
        self._wire_arrow_lw_spin.setSingleStep(0.5)
        self._wire_arrow_lw_spin.setToolTip(
            "Outline width of hollow (open) direction arrows.")
        line_form.addRow("Arrow outline:", self._wire_arrow_lw_spin)

        line_group.setLayout(line_form)
        line_layout.addWidget(line_group)

        line_reset = QPushButton("Reset to Default")
        line_reset.setAutoDefault(False)
        line_reset.clicked.connect(self._reset_line_defaults)
        line_layout.addWidget(line_reset, alignment=Qt.AlignmentFlag.AlignRight)

        # Wire styles the user saved or deleted (Properties ▸ Save Style…).
        styles_group = QGroupBox("Wire Styles")
        styles_box = QVBoxLayout(styles_group)
        self._wire_styles_note = QLabel()
        self._wire_styles_note.setWordWrap(True)
        styles_box.addWidget(self._wire_styles_note)
        self._wire_styles_reset = QPushButton(
            "Reset Wire Styles to Factory Defaults…")
        self._wire_styles_reset.setAutoDefault(False)
        self._wire_styles_reset.clicked.connect(self._reset_wire_styles)
        styles_box.addWidget(self._wire_styles_reset,
                             alignment=Qt.AlignmentFlag.AlignRight)
        self._refresh_wire_styles_note()
        line_layout.addWidget(styles_group)
        line_layout.addStretch()

        tabs.addTab(_scrollable(line_tab), "Line Styles")

        # -- Snap Behavior tab --
        snap_tab = QWidget()
        snap_layout = QVBoxLayout(snap_tab)

        snap_group = QGroupBox("Snap Options")
        snap_form = QFormLayout()

        self._snap_to_port_cb = QCheckBox("Snap to port when dragging connections")
        self._snap_to_port_cb.setChecked(settings.snap_to_port)
        snap_form.addRow(self._snap_to_port_cb)

        self._snap_to_angle_cb = QCheckBox("Snap to angle (0\u00b0/45\u00b0/90\u00b0) when grid snap is off")
        self._snap_to_angle_cb.setChecked(settings.snap_to_angle)
        snap_form.addRow(self._snap_to_angle_cb)

        self._angle_increment_spin = QDoubleSpinBox()
        self._angle_increment_spin.setRange(5.0, 90.0)
        self._angle_increment_spin.setValue(settings.angle_snap_increment)
        self._angle_increment_spin.setSuffix("\u00b0")
        self._angle_increment_spin.setSingleStep(5.0)
        snap_form.addRow("Angle increment:", self._angle_increment_spin)

        self._nudge_fraction_spin = QDoubleSpinBox()
        self._nudge_fraction_spin.setRange(0.01, 5.0)
        self._nudge_fraction_spin.setSingleStep(0.05)
        self._nudge_fraction_spin.setDecimals(2)
        self._nudge_fraction_spin.setValue(settings.nudge_fraction)
        self._nudge_fraction_spin.setToolTip(
            "Arrow-key nudge step as a fraction of the current grid spacing. "
            "Shift+Arrow uses half this value."
        )
        snap_form.addRow("Nudge step (× grid):", self._nudge_fraction_spin)

        snap_group.setLayout(snap_form)
        snap_layout.addWidget(snap_group)

        snap_reset = QPushButton("Reset to Default")
        snap_reset.setAutoDefault(False)
        snap_reset.clicked.connect(self._reset_snap_defaults)
        snap_layout.addWidget(snap_reset, alignment=Qt.AlignmentFlag.AlignRight)
        snap_layout.addStretch()

        tabs.addTab(_scrollable(snap_tab), "Snap Behavior")

        # -- Libraries tab --
        lib_tab = QWidget()
        lib_layout = QVBoxLayout(lib_tab)
        self._lib_splitter = QSplitter(Qt.Orientation.Vertical)
        self._lib_splitter.setChildrenCollapsible(False)
        lib_group = QGroupBox("Visible Component Libraries")
        lib_form = QVBoxLayout()
        # Maps category name → QTreeWidgetItem (leaf items: actual categories;
        # parent items: synthetic group rows)
        self._lib_checkboxes: dict[str, QTreeWidgetItem] = {}
        self._parent_checkboxes: dict[str, QTreeWidgetItem] = {}
        if library:
            # Group categories by parent
            parents: dict[str, list[str]] = {}
            top_level: list[str] = []
            for cat in sorted(library.categories.keys()):
                parts = cat.split("/")
                if len(parts) > 1:
                    parent = parts[0]
                    parents.setdefault(parent, []).append(cat)
                else:
                    top_level.append(cat)

            # Native QTreeWidget with checkable items + auto tri-state parents
            self._lib_tree = QTreeWidget()
            self._lib_tree.setHeaderHidden(True)
            self._lib_tree.setRootIsDecorated(True)
            self._lib_tree.setUniformRowHeights(True)
            self._lib_tree.setMinimumHeight(220)
            lib_form.addWidget(self._lib_tree)

            expanded_set = set(settings.library_tab_expanded)

            def _make_checkable(item: QTreeWidgetItem, checked: bool) -> None:
                item.setFlags(
                    item.flags()
                    | Qt.ItemFlag.ItemIsUserCheckable
                )
                item.setCheckState(
                    0,
                    Qt.CheckState.Checked if checked
                    else Qt.CheckState.Unchecked,
                )

            # Top-level categories (no children) — leaf items at root
            for cat in top_level:
                item = QTreeWidgetItem(self._lib_tree)
                item.setText(0, cat.replace("_", " ").title())
                _make_checkable(item, cat not in settings.hidden_libraries)
                self._lib_checkboxes[cat] = item

            # Parent groups with children — tri-state via ItemIsAutoTristate
            for parent, children in sorted(parents.items()):
                parent_item = QTreeWidgetItem(self._lib_tree)
                parent_item.setText(0, parent.replace("_", " ").title())
                font = parent_item.font(0)
                font.setBold(True)
                parent_item.setFont(0, font)
                parent_item.setFlags(
                    parent_item.flags()
                    | Qt.ItemFlag.ItemIsUserCheckable
                    | Qt.ItemFlag.ItemIsAutoTristate
                )
                self._parent_checkboxes[parent] = parent_item

                for cat in children:
                    display = cat.split("/")[-1].replace("_", " ").title()
                    child_item = QTreeWidgetItem(parent_item)
                    child_item.setText(0, display)
                    _make_checkable(
                        child_item, cat not in settings.hidden_libraries)
                    self._lib_checkboxes[cat] = child_item

                # Set the parent's check state explicitly (it'll be auto-managed
                # afterward by ItemIsAutoTristate as the user toggles children)
                n_total = parent_item.childCount()
                n_checked = sum(
                    1 for i in range(n_total)
                    if parent_item.child(i).checkState(0) == Qt.CheckState.Checked
                )
                if n_checked == 0:
                    parent_item.setCheckState(0, Qt.CheckState.Unchecked)
                elif n_checked == n_total:
                    parent_item.setCheckState(0, Qt.CheckState.Checked)
                else:
                    parent_item.setCheckState(0, Qt.CheckState.PartiallyChecked)

                parent_item.setExpanded(parent in expanded_set)
        else:
            lib_form.addWidget(QLabel("No library loaded"))
        lib_group.setLayout(lib_form)
        self._lib_splitter.addWidget(lib_group)

        # Custom library paths
        from PySide6.QtWidgets import QListWidget, QListWidgetItem
        paths_group = QGroupBox("Additional Library Folders")
        paths_layout = QVBoxLayout()
        paths_hint = QLabel(
            "Check a folder to include it in the library. "
            "Removing a folder also clears its visibility selections."
        )
        from diagrammer.app import hint_text_color as _htc
        paths_hint.setStyleSheet(f"color: {_htc()}; font-size: 11px;")
        paths_hint.setWordWrap(True)
        paths_layout.addWidget(paths_hint)
        self._lib_paths_list = QListWidget()
        for entry in settings.custom_library_paths:
            item = QListWidgetItem(entry["path"])
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(
                Qt.CheckState.Checked if entry.get("enabled", True)
                else Qt.CheckState.Unchecked
            )
            self._lib_paths_list.addItem(item)
        paths_layout.addWidget(self._lib_paths_list)
        paths_btn_row = QHBoxLayout()
        add_path_btn = QPushButton("Add...")
        add_path_btn.setAutoDefault(False)
        add_path_btn.clicked.connect(self._add_library_path)
        remove_path_btn = QPushButton("Remove")
        remove_path_btn.setAutoDefault(False)
        remove_path_btn.clicked.connect(self._remove_library_path)
        paths_btn_row.addWidget(add_path_btn)
        paths_btn_row.addWidget(remove_path_btn)
        paths_btn_row.addStretch()
        paths_layout.addLayout(paths_btn_row)
        paths_group.setLayout(paths_layout)
        self._lib_splitter.addWidget(paths_group)
        self._lib_splitter.setStretchFactor(0, 3)
        self._lib_splitter.setStretchFactor(1, 1)
        lib_layout.addWidget(self._lib_splitter, 1)
        if settings.settings_dialog_splitter_state:
            try:
                from PySide6.QtCore import QByteArray
                self._lib_splitter.restoreState(
                    QByteArray.fromHex(
                        settings.settings_dialog_splitter_state.encode("ascii")
                    )
                )
            except Exception:
                logger.debug("Failed to restore splitter state", exc_info=True)

        # Auto-add saved compounds toggle
        self._hover_names_cb = QCheckBox(
            "Show a part's name when the pointer rests on it")
        self._hover_names_cb.setToolTip(
            "In the component library the name appears at once; on the "
            "canvas, a placed part shows its name and library after the "
            "delay below. View menu: Show Part Names on Hover.")
        self._hover_names_cb.setChecked(settings.show_hover_names)
        lib_layout.addWidget(self._hover_names_cb)
        from PySide6.QtWidgets import QSpinBox
        delay_row = QHBoxLayout()
        delay_row.setContentsMargins(24, 0, 0, 0)
        delay_row.addWidget(QLabel("Delay on the canvas:"))
        self._hover_delay_spin = QSpinBox()
        self._hover_delay_spin.setRange(0, 5000)
        self._hover_delay_spin.setSingleStep(100)
        self._hover_delay_spin.setSuffix(" ms")
        self._hover_delay_spin.setValue(settings.hover_name_delay_ms)
        self._hover_delay_spin.setToolTip(
            "How long the pointer rests on a placed part before its name "
            "shows; 0 shows it at once. The library panel is always at once.")
        self._hover_delay_spin.setEnabled(settings.show_hover_names)
        self._hover_names_cb.toggled.connect(self._hover_delay_spin.setEnabled)
        delay_row.addWidget(self._hover_delay_spin)
        delay_row.addStretch(1)
        lib_layout.addLayout(delay_row)

        self._auto_add_compounds_cb = QCheckBox(
            "Automatically add saved compounds to the library")
        self._auto_add_compounds_cb.setChecked(settings.auto_add_saved_compounds)
        lib_layout.addWidget(self._auto_add_compounds_cb)

        # Convert Diagram to Library also switches the panel's weight library
        from diagrammer.modes import twin_sets
        self._sync_convert_cb = QCheckBox(
            "Open-mode diagrams: switch the library panel to the target "
            "library on Convert Diagram to Library ("
            + ", ".join(" \u21c4 ".join(g) for g in twin_sets()) + ")")
        self._sync_convert_cb.setToolTip(
            "A diagram in a mode shows its presentation's library, so "
            "converting it changes the panel anyway. For a diagram in the "
            "Open mode, which shows every library, this hides the twin "
            "converted from instead, keeping any folders you had hidden.")
        self._sync_convert_cb.setChecked(settings.sync_library_panel_on_convert)
        lib_layout.addWidget(self._sync_convert_cb)

        # External editors offered by the library panel's "Open With" submenu.
        editors_group = QGroupBox("External Editors")
        editors_layout = QVBoxLayout()
        editors_hint = QLabel(
            "Applications offered in the library panel's right-click "
            "\u201cOpen With\u201d submenu. Well-known SVG editors found on "
            "this machine are offered automatically; anything you pick is "
            "remembered here."
        )
        editors_hint.setStyleSheet(f"color: {_htc()}; font-size: 11px;")
        editors_hint.setWordWrap(True)
        editors_layout.addWidget(editors_hint)
        self._editors_list = QListWidget()
        self._editors_list.setMaximumHeight(110)
        for app in settings.external_editors:
            self._editors_list.addItem(QListWidgetItem(app))
        editors_layout.addWidget(self._editors_list)
        editors_btn_row = QHBoxLayout()
        add_editor_btn = QPushButton("Add...")
        add_editor_btn.setAutoDefault(False)
        add_editor_btn.clicked.connect(self._add_external_editor)
        remove_editor_btn = QPushButton("Remove")
        remove_editor_btn.setAutoDefault(False)
        remove_editor_btn.clicked.connect(self._remove_external_editor)
        editors_btn_row.addWidget(add_editor_btn)
        editors_btn_row.addWidget(remove_editor_btn)
        editors_btn_row.addStretch()
        editors_layout.addLayout(editors_btn_row)
        editors_group.setLayout(editors_layout)
        lib_layout.addWidget(editors_group)

        lib_layout.addWidget(self._build_profiles_group(settings))

        tabs.addTab(_scrollable(lib_tab), "Libraries")

        # -- Appearance tab (canvas/library background + grid colors per theme) --
        appearance_tab = QWidget()
        appearance_layout = QVBoxLayout(appearance_tab)

        theme_group = QGroupBox("Interface Theme")
        theme_v = QVBoxLayout()
        theme_hint = QLabel(
            "Menus, panels and dialogs. The canvas colors below are separate "
            "and do not change with the theme."
        )
        from diagrammer.app import hint_text_color as _htc
        theme_hint.setStyleSheet(f"color: {_htc()}; font-size: 11px;")
        theme_hint.setWordWrap(True)
        theme_v.addWidget(theme_hint)

        radio_row = QHBoxLayout()
        self._theme_radios: dict[str, QRadioButton] = {}
        self._theme_btn_group = QButtonGroup(self)
        self._theme_btn_group.setExclusive(True)
        for label, key in (("System", "system"), ("Light", "light"), ("Dark", "dark")):
            rb = QRadioButton(label)
            self._theme_radios[key] = rb
            self._theme_btn_group.addButton(rb)
            radio_row.addWidget(rb)
        radio_row.addStretch()
        theme_v.addLayout(radio_row)
        self._theme_follows_cb = QCheckBox(
            "Theme follows polarity (Dark when the canvas is inverted)")
        theme_v.addWidget(self._theme_follows_cb)
        theme_group.setLayout(theme_v)
        appearance_layout.addWidget(theme_group)

        # Shortcut-hints overlay (the '?'-toggled on-canvas cheat-sheet)
        hints_group = QGroupBox("Keyboard Shortcut Hints")
        hints_form = QFormLayout()
        self._overlay_default_cb = QCheckBox(
            "Show shortcut hints overlay by default")
        self._overlay_default_cb.setChecked(settings.show_shortcut_overlay)
        hints_form.addRow(self._overlay_default_cb)
        self._overlay_corner_combo = QComboBox()
        for _label, _val in (
            ("Top Left", "top-left"),
            ("Top Right", "top-right"),
            ("Bottom Left", "bottom-left"),
            ("Bottom Right", "bottom-right"),
        ):
            self._overlay_corner_combo.addItem(_label, _val)
        _ci = self._overlay_corner_combo.findData(settings.shortcut_overlay_corner)
        if _ci >= 0:
            self._overlay_corner_combo.setCurrentIndex(_ci)
        hints_form.addRow("Overlay position:", self._overlay_corner_combo)
        hints_group.setLayout(hints_form)

        # Working copy and the snapshot Cancel restores. Edits preview live
        # (see _live_apply_appearance); done() rolls back unless accepted.
        self._appearance_orig = {
            "theme": settings.theme,
            "canvas_colors": settings.canvas_colors,
            "custom_canvas_colors": dict(settings.custom_canvas_colors),
            "invert_polarity": settings.invert_polarity,
            "theme_follows_polarity": settings.theme_follows_polarity,
        }
        self._appearance_edit = copy_appearance(self._appearance_orig)

        canvas_group = QGroupBox("Canvas Colors")
        canvas_v = QVBoxLayout()
        canvas_row = QHBoxLayout()
        self._canvas_radios: dict[str, QRadioButton] = {}
        self._canvas_btn_group = QButtonGroup(self)
        self._canvas_btn_group.setExclusive(True)
        for label, key in (("Default (white)", "default"), ("Custom", "custom")):
            rb = QRadioButton(label)
            self._canvas_radios[key] = rb
            self._canvas_btn_group.addButton(rb)
            canvas_row.addWidget(rb)
        canvas_row.addStretch()
        canvas_v.addLayout(canvas_row)

        colors_form = QFormLayout()
        self._bg_color_btn = QPushButton()
        self._bg_color_btn.setFixedSize(60, 24)
        self._bg_color_btn.setAutoDefault(False)
        self._bg_color_btn.clicked.connect(
            lambda: self._pick_canvas_color("background", "Background Color"))
        colors_form.addRow("Background:", self._bg_color_btn)

        self._grid_color_btn = QPushButton()
        self._grid_color_btn.setFixedSize(60, 24)
        self._grid_color_btn.setAutoDefault(False)
        self._grid_color_btn.clicked.connect(
            lambda: self._pick_canvas_color("grid", "Minor Grid Color"))
        colors_form.addRow("Grid (minor):", self._grid_color_btn)

        self._grid_major_color_btn = QPushButton()
        self._grid_major_color_btn.setFixedSize(60, 24)
        self._grid_major_color_btn.setAutoDefault(False)
        self._grid_major_color_btn.clicked.connect(
            lambda: self._pick_canvas_color("grid_major", "Major Grid Color"))
        colors_form.addRow("Grid (major):", self._grid_major_color_btn)
        canvas_v.addLayout(colors_form)

        self._canvas_reset_btn = QPushButton("Reset Custom Colors")
        self._canvas_reset_btn.setAutoDefault(False)
        self._canvas_reset_btn.clicked.connect(self._reset_custom_canvas_colors)
        canvas_v.addWidget(self._canvas_reset_btn,
                           alignment=Qt.AlignmentFlag.AlignRight)

        self._polarity_cb = QCheckBox(
            "Invert polarity (white on black; exports match the canvas)")
        canvas_v.addWidget(self._polarity_cb)
        polarity_hint = QLabel(
            "Drawn on top of the colors above and never changes them: "
            "turning it off brings back exactly what you had. Also in "
            "View \u25b8 Invert Polarity.")
        polarity_hint.setStyleSheet(f"color: {_htc()}; font-size: 11px;")
        polarity_hint.setWordWrap(True)
        canvas_v.addWidget(polarity_hint)

        canvas_group.setLayout(canvas_v)
        appearance_layout.addWidget(canvas_group)
        appearance_layout.addWidget(hints_group)
        appearance_layout.addStretch()

        # Wire controls after they all exist, then load the working copy.
        self._sync_appearance_controls()
        for key, rb in self._theme_radios.items():
            rb.toggled.connect(
                lambda checked, k=key: checked and self._edit_appearance(theme=k))
        for key, rb in self._canvas_radios.items():
            rb.toggled.connect(
                lambda checked, k=key: checked
                and self._edit_appearance(canvas_colors=k))
        self._polarity_cb.toggled.connect(
            lambda on: self._edit_appearance(invert_polarity=on))
        self._theme_follows_cb.toggled.connect(
            lambda on: self._edit_appearance(theme_follows_polarity=on))

        tabs.addTab(_scrollable(appearance_tab), "Appearance")

        # -- Annotations tab --
        annot_tab = QWidget()
        annot_layout = QVBoxLayout(annot_tab)
        annot_group = QGroupBox("Default Annotation Style")
        annot_form = QFormLayout()

        from diagrammer.items.annotation_item import FONT_FAMILIES
        self._annot_font_combo = QComboBox()
        self._annot_font_combo.addItems(FONT_FAMILIES)
        current_font = settings.default_annotation_font
        if current_font in FONT_FAMILIES:
            self._annot_font_combo.setCurrentText(current_font)
        else:
            self._annot_font_combo.addItem(current_font)
            self._annot_font_combo.setCurrentText(current_font)
        annot_form.addRow("Font:", self._annot_font_combo)

        from diagrammer.items.annotation_item import MATH_FONTSETS
        self._math_font_combo = QComboBox()
        for key, label in MATH_FONTSETS:
            self._math_font_combo.addItem(label, key)
        idx = self._math_font_combo.findData(settings.math_fontset)
        self._math_font_combo.setCurrentIndex(max(idx, 0))
        self._math_font_combo.setToolTip(
            "Font for inline $...$ math in annotations and component labels. "
            "Automatic follows the text font, so a sans text font gives sans "
            "math. $$...$$ display math typeset by LaTeX is unaffected.")
        annot_form.addRow("Math font:", self._math_font_combo)

        self._annot_size_spin = QDoubleSpinBox()
        self._annot_size_spin.setRange(4.0, 144.0)
        self._annot_size_spin.setValue(settings.default_annotation_size)
        self._annot_size_spin.setSuffix(" pt")
        self._annot_size_spin.setSingleStep(1.0)
        annot_form.addRow("Size:", self._annot_size_spin)

        self._annot_color = QColor(settings.default_annotation_color)
        self._annot_color_btn = QPushButton()
        self._annot_color_btn.setFixedSize(60, 24)
        self._annot_color_btn.setAutoDefault(False)
        self._update_color_btn(self._annot_color_btn, self._annot_color)
        self._annot_color_btn.clicked.connect(self._pick_annot_color)
        annot_form.addRow("Color:", self._annot_color_btn)

        annot_group.setLayout(annot_form)
        annot_layout.addWidget(annot_group)

        # Copy/export: convert text to filled outlines (paths) so pasted
        # output renders identically in Illustrator, etc. on machines
        # that don't have the source font installed.
        self._annot_outlines_cb = QCheckBox(
            "Convert text to outlines on copy / SVG / PDF export")
        self._annot_outlines_cb.setChecked(settings.annotation_text_as_outlines)
        self._annot_outlines_cb.setToolTip(
            "When on, annotation text is rendered as filled vector paths "
            "in clipboard PDFs and exported SVG / PDF files. The result "
            "pastes into Illustrator and other apps with consistent glyph "
            "shapes even when the source font isn't installed on the "
            "destination machine — at the cost of the text no longer "
            "being editable as type. LaTeX math is always path-based and "
            "is unaffected."
        )
        annot_layout.addWidget(self._annot_outlines_cb)

        orient_row = QHBoxLayout()
        orient_row.addWidget(QLabel("Component labels on a rotated part:"))
        self._label_orient_combo = QComboBox()
        for text, value in (
                ("Lean with the part, never upside down", "smart"),
                ("Always horizontal", "horizontal"),
                ("Turn and mirror with the part", "rigid")):
            self._label_orient_combo.addItem(text, value)
        idx = self._label_orient_combo.findData(settings.label_orientation)
        self._label_orient_combo.setCurrentIndex(max(idx, 0))
        self._label_orient_combo.setToolTip(
            "Lean: a label tilts with a slanted part (at most 45°) but is "
            "never upside down or mirrored; at a quarter turn it is level.\n"
            "Always horizontal: labels stay level whatever the part's angle.\n"
            "Turn and mirror: labels rotate and mirror rigidly with the part.")
        orient_row.addWidget(self._label_orient_combo)
        orient_row.addStretch(1)
        annot_layout.addLayout(orient_row)

        annot_hint = QLabel("Use $...$ in annotations for inline LaTeX math\n"
                            "and $$...$$ for display math (matrices, etc.).\n"
                            "STIX Two Text and CMU Serif closely match\n"
                            "TeX's Computer Modern style.")
        from diagrammer.app import hint_text_color as _htc
        annot_hint.setStyleSheet(
            f"color: {_htc()}; font-size: 11px; margin-top: 8px;")
        annot_layout.addWidget(annot_hint)

        # Display-math backend toggle. By default we prefer ziamath
        # (pure-Python, no install) when available; users with a working
        # MacTeX/TeX Live install may flip this on to get matplotlib's
        # usetex pipeline instead — useful when ziamath's bracket sizing
        # or layout falls short.
        self._prefer_latex_cb = QCheckBox(
            "Prefer system LaTeX over ziamath for $$...$$ display math")
        self._prefer_latex_cb.setChecked(settings.prefer_system_latex_for_math)
        self._prefer_latex_cb.setToolTip(
            "Requires a system LaTeX install (MacTeX, TeX Live, MiKTeX). "
            "When unchecked, ziamath is used if available."
        )
        annot_layout.addWidget(self._prefer_latex_cb)

        # Explicit path to the LaTeX bin directory. macOS GUI apps
        # launched from a .app bundle don't inherit the shell PATH where
        # /Library/TeX/texbin lives, so users need a way to point us at
        # the install explicitly.
        from PySide6.QtWidgets import QLineEdit
        latex_path_row = QHBoxLayout()
        latex_path_row.addWidget(QLabel("LaTeX bin path:"))
        self._latex_path_edit = QLineEdit(settings.latex_bin_path)
        self._latex_path_edit.setPlaceholderText(
            "Auto-detect (e.g. /Library/TeX/texbin)")
        self._latex_path_edit.setToolTip(
            "Directory containing the 'latex' binary. Leave blank to "
            "use the inherited PATH. Typical values:\n"
            "  • macOS (MacTeX): /Library/TeX/texbin\n"
            "  • Linux (TeX Live): /usr/local/texlive/2024/bin/x86_64-linux\n"
            "  • Homebrew (BasicTeX): /usr/local/texlive/.../bin/universal-darwin"
        )
        latex_path_row.addWidget(self._latex_path_edit, 1)
        browse_btn = QPushButton("Browse…")
        browse_btn.setAutoDefault(False)
        browse_btn.clicked.connect(self._browse_latex_bin_path)
        latex_path_row.addWidget(browse_btn)
        annot_layout.addLayout(latex_path_row)

        # Matrix typography knobs (LaTeX usetex path)
        matrix_form = QFormLayout()
        self._latex_arraycolsep_spin = QDoubleSpinBox()
        self._latex_arraycolsep_spin.setRange(0.0, 128.0)
        self._latex_arraycolsep_spin.setSingleStep(0.5)
        self._latex_arraycolsep_spin.setSuffix(" pt")
        self._latex_arraycolsep_spin.setValue(settings.latex_arraycolsep_pt)
        self._latex_arraycolsep_spin.setToolTip(
            "Inter-column spacing inside bmatrix / pmatrix / array. "
            "LaTeX default is 5 pt; 6 pt feels closer to standard "
            "typeset matrices."
        )
        matrix_form.addRow("Matrix column gap (\\arraycolsep):",
                           self._latex_arraycolsep_spin)

        self._latex_arraystretch_spin = QDoubleSpinBox()
        self._latex_arraystretch_spin.setRange(0.5, 3.0)
        self._latex_arraystretch_spin.setSingleStep(0.05)
        self._latex_arraystretch_spin.setDecimals(2)
        self._latex_arraystretch_spin.setValue(settings.latex_arraystretch)
        self._latex_arraystretch_spin.setToolTip(
            "Row-height multiplier inside matrix / array environments. "
            "LaTeX default is 1.0; 1.15 adds a bit of vertical breathing "
            "room."
        )
        matrix_form.addRow("Matrix row stretch (\\arraystretch):",
                           self._latex_arraystretch_spin)

        annot_layout.addLayout(matrix_form)

        reset_all_btn = QPushButton("Reset All to Original Defaults")
        reset_all_btn.setAutoDefault(False)
        reset_all_btn.clicked.connect(self._reset_to_factory)
        annot_layout.addWidget(reset_all_btn, alignment=Qt.AlignmentFlag.AlignRight)
        annot_layout.addStretch()
        tabs.addTab(_scrollable(annot_tab), "Annotations")

        # -- Export tab --
        export_tab = QWidget()
        export_layout = QVBoxLayout(export_tab)

        export_group = QGroupBox("Export Scaling")
        export_form = QFormLayout()

        self._export_scale_spin = QDoubleSpinBox()
        self._export_scale_spin.setRange(1.0, 100.0)
        self._export_scale_spin.setValue(settings.export_scale * 100.0)
        self._export_scale_spin.setSuffix(" %")
        self._export_scale_spin.setSingleStep(1.0)
        self._export_scale_spin.setDecimals(0)
        self._export_scale_spin.setToolTip(
            "Scale factor applied when exporting to SVG, PNG, or PDF,\n"
            "and when copying to the clipboard.\n\n"
            "A 100 pt object at 33 % becomes ~33 pt in the export.\n"
            "This is useful when components are authored at a large\n"
            "size for easy editing but need to export smaller."
        )
        export_form.addRow("Export scale:", self._export_scale_spin)

        export_group.setLayout(export_form)
        export_layout.addWidget(export_group)

        export_hint = QLabel(
            "Controls the size of exported SVG, PNG, PDF files and\n"
            "clipboard images relative to the on-screen scene size.\n"
            "For example, 33 % means a 100 pt object exports as ~33 pt."
        )
        from diagrammer.app import hint_text_color as _htc2
        export_hint.setStyleSheet(
            f"color: {_htc2()}; font-size: 11px; margin-top: 8px;")
        export_layout.addWidget(export_hint)

        export_reset = QPushButton("Reset to Default")
        export_reset.setAutoDefault(False)
        export_reset.clicked.connect(self._reset_export_defaults)
        export_layout.addWidget(export_reset, alignment=Qt.AlignmentFlag.AlignRight)
        export_layout.addStretch()

        tabs.addTab(_scrollable(export_tab), "Export")

        # -- Keyboard Shortcuts tab --
        tabs.addTab(self._build_shortcuts_tab(), "Keyboard Shortcuts")

        # -- OK / Cancel --
        btn_row = QHBoxLayout()
        self._ok_btn = QPushButton("OK")
        self._ok_btn.setAutoDefault(False)
        self._ok_btn.clicked.connect(self.accept)
        cancel_btn = QPushButton("Cancel")
        cancel_btn.setAutoDefault(False)
        cancel_btn.clicked.connect(self.reject)
        btn_row.addStretch()
        btn_row.addWidget(self._ok_btn)
        btn_row.addWidget(cancel_btn)
        layout.addLayout(btn_row)
        # Initial conflict pass
        self._refresh_shortcut_conflicts()

        tabs.setCurrentIndex(settings.settings_dialog_page)

    def _persist_window_state(self) -> None:
        """Save dialog geometry and library splitter state to settings.json."""
        try:
            self._settings.settings_dialog_size = [self.width(), self.height()]
            self._settings.settings_dialog_page = self._pages.currentIndex()
            if hasattr(self, "_lib_splitter"):
                self._settings.settings_dialog_splitter_state = bytes(
                    self._lib_splitter.saveState().toHex()).decode("ascii")
            self._settings.save()
        except Exception:
            logger.debug("Failed to persist window state", exc_info=True)

    def showEvent(self, event):
        # Resize once the window exists: a size set before the first show
        # can be overridden by the platform (it was, on macOS, with the
        # saveGeometry/restoreGeometry blob this replaces). Kept within the
        # screen, in case the dialog last stood on a larger monitor.
        super().showEvent(event)
        if self._size_restored:
            return
        self._size_restored = True
        size = self._settings.settings_dialog_size
        if not size:
            return
        w, h = size
        screen = self.screen()
        if screen is not None:
            avail = screen.availableGeometry()
            w, h = min(w, avail.width()), min(h, avail.height())
        self.resize(max(w, self.minimumWidth()), h)

    def closeEvent(self, event):  # noqa: N802 (Qt override)
        self._persist_window_state()
        super().closeEvent(event)

    def done(self, result):  # noqa: D401 (Qt override)
        # Persist on both Accept and Reject so geometry/splitter changes
        # survive even when the user dismisses without clicking OK.
        self._persist_window_state()
        # If the user dismissed without accepting, roll back any live
        # appearance previews to the colors/theme captured at open.
        if result != QDialog.DialogCode.Accepted:
            try:
                self._restore_appearance_snapshot()
            except Exception:
                logger.debug("Failed to restore appearance snapshot on cancel", exc_info=True)
        super().done(result)

    def _inverted(self) -> bool:
        """The polarity the colour buttons show: the dialog's working copy,
        which the canvas previews live, not the setting as saved."""
        edit = getattr(self, "_appearance_edit", None)
        if edit is not None:
            return bool(edit["invert_polarity"])
        from diagrammer.utils import polarity
        return polarity.is_inverted()

    def _update_color_btn(self, btn: QPushButton, color: QColor) -> None:
        from diagrammer.panels.color_swatches import swatch_css
        btn.setStyleSheet(swatch_css(color, self._inverted()))

    def _get_color(self, initial: QColor, title: str) -> QColor:
        from diagrammer.panels.color_swatches import get_color
        return get_color(initial, self, title, inverted=self._inverted())

    def _pick_line_color(self) -> None:
        c = self._get_color(self._line_color, "Default Line Color")
        if c.isValid():
            self._line_color = c
            self._update_color_btn(self._line_color_btn, c)

    def _refresh_wire_styles_note(self) -> None:
        saved = self._settings.user_wire_styles
        changed = sum(1 for v in saved.values() if v is not None)
        deleted = sum(1 for v in saved.values() if v is None)
        if not saved:
            text = "Every wire style is as shipped."
        else:
            parts = []
            if changed:
                parts.append(f"{changed} saved")
            if deleted:
                parts.append(f"{deleted} deleted")
            text = ("You have " + " and ".join(parts) + " wire style"
                    + ("s" if changed + deleted > 1 else "")
                    + ". Wires keep how they look when styles are reset.")
        self._wire_styles_note.setText(text)
        self._wire_styles_reset.setEnabled(bool(saved))

    def _reset_wire_styles(self) -> None:
        """Forget every saved or deleted wire style. Takes effect at once,
        like a library operation, not on OK: there is nothing to undo it
        against."""
        from PySide6.QtWidgets import QMessageBox

        from diagrammer.modes.wire_styles import set_user_styles
        answer = QMessageBox.question(
            self, "Reset Wire Styles",
            "Put every wire style back as shipped? Styles you saved are "
            "removed and deleted ones come back. Wires already drawn keep "
            "how they look.")
        if answer != QMessageBox.StandardButton.Yes:
            return
        self._settings.user_wire_styles = {}
        set_user_styles({})
        self._settings.save()
        self._refresh_wire_styles_note()

    def _reset_line_defaults(self) -> None:
        self._line_width_spin.setValue(3.0)
        self._line_color = QColor(50, 50, 50)
        self._update_color_btn(self._line_color_btn, self._line_color)
        self._corner_radius_spin.setValue(8.0)
        from diagrammer.items.connection_item import ROUTE_ORTHO
        self._routing_mode_combo.setCurrentText(ROUTE_ORTHO)
        self._crossover_combo.setCurrentText("plain")
        self._junction_dots_cb.setChecked(True)
        self._port_reveal_combo.setCurrentIndex(
            max(self._port_reveal_combo.findData("nearby"), 0))
        self._wire_arrow_style_combo.setCurrentText("filled")
        self._wire_arrow_size_spin.setValue(14.0)
        self._wire_arrow_lw_spin.setValue(2.0)

    def _reset_snap_defaults(self) -> None:
        self._snap_to_port_cb.setChecked(True)
        self._snap_to_angle_cb.setChecked(False)
        self._angle_increment_spin.setValue(15.0)
        self._nudge_fraction_spin.setValue(0.2)

    def _reset_export_defaults(self) -> None:
        from diagrammer.defaults import get as _d
        self._export_scale_spin.setValue(_d("export", "scale", 0.33) * 100.0)

    # ---- Appearance tab helpers ----

    def _sync_appearance_controls(self) -> None:
        """Show the working copy in the controls, without re-triggering."""
        e = self._appearance_edit
        for group in (self._theme_radios, self._canvas_radios):
            for rb in group.values():
                rb.blockSignals(True)
        self._polarity_cb.blockSignals(True)
        self._theme_follows_cb.blockSignals(True)
        try:
            self._theme_radios.get(e["theme"],
                                   self._theme_radios["system"]).setChecked(True)
            self._canvas_radios[e["canvas_colors"]].setChecked(True)
            self._polarity_cb.setChecked(e["invert_polarity"])
            self._theme_follows_cb.setChecked(e["theme_follows_polarity"])
        finally:
            for group in (self._theme_radios, self._canvas_radios):
                for rb in group.values():
                    rb.blockSignals(False)
            self._polarity_cb.blockSignals(False)
            self._theme_follows_cb.blockSignals(False)
        custom = e["canvas_colors"] == "custom"
        colors = (e["custom_canvas_colors"] if custom
                  else DEFAULT_CANVAS_COLORS)
        for btn, key in ((self._bg_color_btn, "background"),
                         (self._grid_color_btn, "grid"),
                         (self._grid_major_color_btn, "grid_major")):
            self._update_color_btn(btn, QColor(colors[key]))
            btn.setEnabled(custom)
        self._canvas_reset_btn.setEnabled(custom)
        # Every colour button shows the colour as painted in the previewed
        # polarity, so the default line and annotation colours follow too.
        for btn, attr in (("_line_color_btn", "_line_color"),
                          ("_annot_color_btn", "_annot_color")):
            if hasattr(self, btn) and hasattr(self, attr):
                self._update_color_btn(getattr(self, btn), getattr(self, attr))

    def _edit_appearance(self, **changes) -> None:
        e = self._appearance_edit
        e.update(changes)
        if e["theme_follows_polarity"]:
            # The same lock the menus apply (MainWindow._on_theme_selected /
            # _set_polarity): a theme pick sets the polarity, anything else
            # (polarity, or turning the lock on) sets the theme.
            from diagrammer.utils.theme_lock import (
                polarity_for_theme, system_is_dark, theme_for_polarity)
            dark = system_is_dark()
            if "theme" in changes:
                e["invert_polarity"] = polarity_for_theme(e["theme"], dark)
            else:
                e["theme"] = theme_for_polarity(
                    e["theme"], e["invert_polarity"], dark)
        self._sync_appearance_controls()
        self._live_apply_appearance()

    def _pick_canvas_color(self, key: str, title: str) -> None:
        cur = QColor(self._appearance_edit["custom_canvas_colors"][key])
        c = self._get_color(cur, title)
        if c.isValid():
            custom = dict(self._appearance_edit["custom_canvas_colors"])
            custom[key] = c.name()
            self._edit_appearance(custom_canvas_colors=custom)

    def _reset_custom_canvas_colors(self) -> None:
        self._edit_appearance(custom_canvas_colors=dict(DEFAULT_CANVAS_COLORS))

    def _push_appearance(self, state: dict) -> None:
        """Write *state* into the settings and onto the running app."""
        # Compare against what is on screen, not the settings object:
        # reset_all() changes the latter without restyling anything.
        old_theme = getattr(self, "_applied_theme", self._appearance_orig["theme"])
        self._applied_theme = state["theme"]
        self._settings.theme = state["theme"]
        self._settings.canvas_colors = state["canvas_colors"]
        self._settings.custom_canvas_colors = dict(state["custom_canvas_colors"])
        self._settings.invert_polarity = state["invert_polarity"]
        self._settings.theme_follows_polarity = state["theme_follows_polarity"]
        if state["theme"] != old_theme:
            try:
                from PySide6.QtWidgets import QApplication
                from diagrammer.app import apply_theme
                app = QApplication.instance()
                if app is not None:
                    apply_theme(app, state["theme"])
            except Exception:
                logger.debug("Failed to apply theme '%s'", state["theme"], exc_info=True)
        parent = self.parent()
        if parent is not None and hasattr(parent, "_apply_appearance"):
            try:
                parent._apply_appearance()
            except Exception:
                logger.debug("Failed to apply appearance to the window", exc_info=True)

    def _live_apply_appearance(self) -> None:
        """Preview the working copy on the running app. Cancel undoes it
        via _restore_appearance_snapshot."""
        self._push_appearance(self._appearance_edit)

    def _restore_appearance_snapshot(self) -> None:
        """Roll the running app back to what it was when the dialog opened."""
        self._push_appearance(self._appearance_orig)

    def _browse_latex_bin_path(self) -> None:
        from PySide6.QtWidgets import QFileDialog
        start = self._latex_path_edit.text() or "/Library/TeX/texbin"
        path = QFileDialog.getExistingDirectory(
            self, "Select LaTeX bin directory", start)
        if path:
            self._latex_path_edit.setText(path)

    def _build_profiles_group(self, settings) -> QWidget:
        """Per-library conventions, for the component validator to check against.

        These are the spec's House Conventions, which are deliberately *not*
        app-enforced and differ per library: the same symbol ships into
        PAPER_2pt at a 2 px lead and CRYO_WIRING_6pt at 6 px, so a validator
        cannot compare against a constant. A blank field means "no convention",
        which disables that check rather than comparing against zero.

        A folder carrying its own ``library.json`` wins over anything set here
        and is shown read-only, because the sidecar travels with the folder
        while this is per-machine.
        """
        from diagrammer.app import hint_text_color as _htc
        from diagrammer.svglint import profiles as _profiles

        group = QGroupBox("Library Conventions")
        v = QVBoxLayout()
        hint = QLabel(
            "What “Validate Component Libraries” checks each library "
            "against. Leave a field blank for “no convention”, which "
            "turns that check off for the library rather than failing it."
        )
        hint.setStyleSheet(f"color: {_htc()}; font-size: 11px;")
        hint.setWordWrap(True)
        v.addWidget(hint)

        form = QFormLayout()
        self._profile_edits: dict[str, dict[str, QWidget]] = {}
        for name, base in _profiles.BUILTIN_PROFILES.items():
            over = settings.library_profiles.get(name, {})
            row = QHBoxLayout()

            grid = QDoubleSpinBox()
            grid.setRange(1.0, 200.0)
            grid.setDecimals(2)
            grid.setValue(float(over.get("grid", base.grid)))
            grid.setToolTip("Port grid, in points")
            row.addWidget(QLabel("grid"))
            row.addWidget(grid)

            lead = QLineEdit()
            lead_val = over.get("lead_width", base.lead_width)
            lead.setText("" if lead_val is None else f"{float(lead_val):g}")
            lead.setPlaceholderText("none")
            lead.setFixedWidth(60)
            lead.setToolTip(
                "Lead stroke width. The attached wire takes its width from "
                "this, so a mismatch makes the wire step in thickness at the "
                "join. Blank means the library has no fixed weight.")
            row.addWidget(QLabel("lead"))
            row.addWidget(lead)

            radius = QLineEdit()
            r_val = over.get("corner_radius", base.corner_radius)
            radius.setText("" if r_val is None else f"{float(r_val):g}")
            radius.setPlaceholderText("none")
            radius.setFixedWidth(60)
            radius.setToolTip("rx on rounded bodies")
            row.addWidget(QLabel("radius"))
            row.addWidget(radius)

            cap = QComboBox()
            cap.addItems(["butt", "round", "square"])
            cap.setCurrentText(str(over.get("linecap", base.linecap)))
            row.addWidget(QLabel("cap"))
            row.addWidget(cap)
            row.addStretch()

            holder = QWidget()
            holder.setLayout(row)
            form.addRow(base.label, holder)
            self._profile_edits[name] = {
                "grid": grid, "lead_width": lead,
                "corner_radius": radius, "linecap": cap,
            }

        v.addLayout(form)
        reset = QPushButton("Reset Conventions to Defaults")
        reset.setAutoDefault(False)
        reset.clicked.connect(self._reset_library_profiles)
        btn_row = QHBoxLayout()
        btn_row.addWidget(reset)
        btn_row.addStretch()
        v.addLayout(btn_row)
        group.setLayout(v)
        return group

    def _reset_library_profiles(self) -> None:
        from diagrammer.svglint import profiles as _profiles

        for name, widgets in self._profile_edits.items():
            base = _profiles.BUILTIN_PROFILES[name]
            widgets["grid"].setValue(base.grid)
            widgets["lead_width"].setText(
                "" if base.lead_width is None else f"{base.lead_width:g}")
            widgets["corner_radius"].setText(
                "" if base.corner_radius is None else f"{base.corner_radius:g}")
            widgets["linecap"].setCurrentText(base.linecap)

    def _collect_library_profiles(self) -> dict[str, dict]:
        """Read the editor back, keeping only what differs from the default."""
        from diagrammer.svglint import profiles as _profiles

        out: dict[str, dict] = {}
        for name, widgets in getattr(self, "_profile_edits", {}).items():
            base = _profiles.BUILTIN_PROFILES[name]
            changed: dict = {}
            if abs(widgets["grid"].value() - base.grid) > 1e-9:
                changed["grid"] = widgets["grid"].value()
            for field in ("lead_width", "corner_radius"):
                text = widgets[field].text().strip()
                value = None
                if text:
                    try:
                        value = float(text)
                    except ValueError:
                        continue  # keep the default rather than store rubbish
                if value != getattr(base, field):
                    changed[field] = value
            if widgets["linecap"].currentText() != base.linecap:
                changed["linecap"] = widgets["linecap"].currentText()
            if changed:
                out[name] = changed
        return out

    def _add_library_path(self) -> None:
        from PySide6.QtWidgets import QFileDialog, QListWidgetItem
        path = QFileDialog.getExistingDirectory(self, "Select Library Folder")
        if not path:
            return
        existing = [self._lib_paths_list.item(i).text()
                    for i in range(self._lib_paths_list.count())]
        if path in existing:
            return
        item = QListWidgetItem(path)
        item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
        item.setCheckState(Qt.CheckState.Checked)
        self._lib_paths_list.addItem(item)

    def _remove_library_path(self) -> None:
        row = self._lib_paths_list.currentRow()
        if row < 0:
            return
        item = self._lib_paths_list.item(row)
        removed_path = item.text()
        self._lib_paths_list.takeItem(row)
        # Strip any hidden_libraries entries that came from this path's
        # categories. We re-derive them by scanning the directory now (cheap;
        # the user just removed it). Categories also present in another
        # source are left alone.
        try:
            from pathlib import Path
            from diagrammer.models.library import ComponentLibrary
            removed_lib = ComponentLibrary()
            p = Path(removed_path)
            if p.is_dir():
                removed_lib.scan(p)
            removed_cats = set(removed_lib.categories.keys())
            # Categories still provided by other enabled sources
            other_cats: set[str] = set()
            if self._library is not None:
                other_cats |= set(self._library.categories.keys())
            # Subtract: only purge from hidden_libraries the cats unique to removed path
            unique_to_removed = removed_cats - other_cats
            # But _library may already include the removed path's cats — also
            # purge any hidden cat that lives under removed_cats since the
            # user explicitly removed the source.
            for cat in list(self._lib_checkboxes.keys()):
                if cat in removed_cats and cat not in (other_cats - removed_cats):
                    # If the same category exists from another source, leave it.
                    pass
            for cat in unique_to_removed:
                self._settings.hidden_libraries.discard(cat)
        except Exception:
            logger.debug("Failed to clean up hidden_libraries after removing path '%s'", removed_path, exc_info=True)

    def _add_external_editor(self) -> None:
        from PySide6.QtWidgets import QListWidgetItem
        from diagrammer.panels.open_with import choose_app
        app = choose_app(self)
        if not app:
            return
        existing = [self._editors_list.item(i).text()
                    for i in range(self._editors_list.count())]
        if app in existing:
            return
        self._editors_list.addItem(QListWidgetItem(app))

    def _remove_external_editor(self) -> None:
        row = self._editors_list.currentRow()
        if row >= 0:
            self._editors_list.takeItem(row)

    def _reset_to_factory(self) -> None:
        """Reset ALL settings to factory defaults from defaults.yaml."""
        self._settings.reset_all()
        self._settings.save()
        # Update dialog controls to reflect reset values
        self._line_width_spin.setValue(self._settings.default_line_width)
        self._line_color = QColor(self._settings.default_line_color)
        self._update_color_btn(self._line_color_btn, self._line_color)
        self._corner_radius_spin.setValue(self._settings.default_corner_radius)
        self._snap_to_port_cb.setChecked(self._settings.snap_to_port)
        self._snap_to_angle_cb.setChecked(self._settings.snap_to_angle)
        self._angle_increment_spin.setValue(self._settings.angle_snap_increment)
        self._annot_font_combo.setCurrentText(self._settings.default_annotation_font)
        self._annot_size_spin.setValue(self._settings.default_annotation_size)
        self._annot_color = QColor(self._settings.default_annotation_color)
        self._update_color_btn(self._annot_color_btn, self._annot_color)
        self._annot_outlines_cb.setChecked(self._settings.annotation_text_as_outlines)
        self._export_scale_spin.setValue(self._settings.export_scale * 100.0)
        # reset_all() put theme, canvas colours and polarity back to stock;
        # adopt that as the working copy and show it.
        self._edit_appearance(
            theme=self._settings.theme,
            canvas_colors=self._settings.canvas_colors,
            custom_canvas_colors=dict(self._settings.custom_canvas_colors),
            invert_polarity=self._settings.invert_polarity)

    def _pick_annot_color(self) -> None:
        c = self._get_color(self._annot_color, "Default Annotation Color")
        if c.isValid():
            self._annot_color = c
            self._update_color_btn(self._annot_color_btn, c)

    # ----------------------- Keyboard Shortcuts tab -----------------------

    def _build_shortcuts_tab(self) -> QWidget:
        from diagrammer import shortcuts as _sc

        tab = QWidget()
        v = QVBoxLayout(tab)

        hint = QLabel(
            "Customize keyboard shortcuts. Conflicts must be resolved before "
            "you can save."
        )
        from diagrammer.app import hint_text_color as _htc
        hint.setStyleSheet(f"color: {_htc()};")
        hint.setWordWrap(True)
        v.addWidget(hint)

        # Search box
        search_row = QHBoxLayout()
        search_row.addWidget(QLabel("Search:"))
        self._sc_search = QLineEdit()
        self._sc_search.setPlaceholderText("Filter by action, category, or key…")
        self._sc_search.setClearButtonEnabled(True)
        self._sc_search.textChanged.connect(self._filter_shortcut_rows)
        search_row.addWidget(self._sc_search, 1)
        v.addLayout(search_row)

        # Tree
        self._sc_tree = QTreeWidget()
        self._sc_tree.setColumnCount(4)
        self._sc_tree.setHeaderLabels(["Action", "Shortcut", "Default", ""])
        self._sc_tree.setRootIsDecorated(True)
        self._sc_tree.setUniformRowHeights(False)
        self._sc_tree.setAlternatingRowColors(True)
        v.addWidget(self._sc_tree, 1)

        # action_id -> {item, edit, reset_btn, default_str, group_item, description}
        self._sc_rows: dict[str, dict] = {}

        for category, shortcuts in _sc.shortcuts_by_category().items():
            group = QTreeWidgetItem(self._sc_tree, [category])
            font = group.font(0)
            font.setBold(True)
            group.setFont(0, font)
            group.setFirstColumnSpanned(True)
            group.setExpanded(True)
            for s in shortcuts:
                item = QTreeWidgetItem(group)
                label = s.description or s.action_id
                item.setText(0, label)
                item.setToolTip(0, s.action_id)
                # Shortcut editor
                edit = QKeySequenceEdit(s.key_sequence)
                edit.keySequenceChanged.connect(self._refresh_shortcut_conflicts)
                self._sc_tree.setItemWidget(item, 1, edit)
                # Default column
                item.setText(2, s.default_display_text or "—")
                item.setForeground(2, QBrush(QColor("#888")))
                # Per-row reset
                reset_btn = QPushButton("Reset")
                reset_btn.setAutoDefault(False)
                reset_btn.setFixedWidth(60)
                reset_btn.clicked.connect(
                    lambda _=False, aid=s.action_id: self._reset_one_shortcut(aid))
                self._sc_tree.setItemWidget(item, 3, reset_btn)

                self._sc_rows[s.action_id] = {
                    "item": item,
                    "edit": edit,
                    "reset_btn": reset_btn,
                    "default_str": s.default_key_sequence.toString(
                        QKeySequence.SequenceFormat.PortableText),
                    "group_item": group,
                    "description": s.description or s.action_id,
                    "category": category,
                }

        for col in (0, 2, 3):
            self._sc_tree.resizeColumnToContents(col)

        # Status + reset all
        bottom_row = QHBoxLayout()
        self._sc_status = QLabel("")
        self._sc_status.setStyleSheet("color: #b00;")
        bottom_row.addWidget(self._sc_status, 1)
        reset_all_btn = QPushButton("Reset Keyboard Shortcuts")
        reset_all_btn.setAutoDefault(False)
        reset_all_btn.clicked.connect(self._reset_all_shortcuts)
        bottom_row.addWidget(reset_all_btn)
        v.addLayout(bottom_row)

        return tab

    def _current_proposed_shortcuts(self) -> dict[str, str]:
        """Snapshot of every row's editor as {action_id: portable_string}."""
        out: dict[str, str] = {}
        for aid, row in self._sc_rows.items():
            seq = row["edit"].keySequence()
            out[aid] = seq.toString(QKeySequence.SequenceFormat.PortableText)
        return out

    def _refresh_shortcut_conflicts(self) -> None:
        from diagrammer import shortcuts as _sc

        if not hasattr(self, "_sc_rows"):
            return
        proposed = self._current_proposed_shortcuts()
        conflicts = _sc.find_conflicts(proposed)

        # Map action_id -> list of other action_ids it conflicts with
        conflict_partners: dict[str, list[str]] = {}
        for _key, ids in conflicts.items():
            for aid in ids:
                conflict_partners[aid] = [o for o in ids if o != aid]

        red = QBrush(QColor("#ffd5d5"))
        clear = QBrush(Qt.GlobalColor.transparent)
        for aid, row in self._sc_rows.items():
            item = row["item"]
            if aid in conflict_partners:
                others = conflict_partners[aid]
                others_desc = ", ".join(
                    self._sc_rows[o]["description"] for o in others
                    if o in self._sc_rows
                )
                tip = f"Conflicts with: {others_desc}"
                for c in range(self._sc_tree.columnCount()):
                    item.setBackground(c, red)
                    item.setToolTip(c, tip)
            else:
                for c in range(self._sc_tree.columnCount()):
                    item.setBackground(c, clear)
                item.setToolTip(0, aid)

        n = len({a for ids in conflicts.values() for a in ids})
        if n:
            self._sc_status.setText(
                f"{n} shortcut conflict{'s' if n != 1 else ''} — resolve before saving"
            )
            if hasattr(self, "_ok_btn"):
                self._ok_btn.setEnabled(False)
        else:
            self._sc_status.setText("")
            if hasattr(self, "_ok_btn"):
                self._ok_btn.setEnabled(True)

    def _filter_shortcut_rows(self, text: str) -> None:
        text = text.strip().lower()
        for row in self._sc_rows.values():
            item = row["item"]
            if not text:
                item.setHidden(False)
                continue
            haystack = " ".join([
                row["description"].lower(),
                row["category"].lower(),
                row["edit"].keySequence().toString(
                    QKeySequence.SequenceFormat.NativeText).lower(),
                row["default_str"].lower(),
            ])
            item.setHidden(text not in haystack)
        # Hide group rows whose children are all hidden
        root = self._sc_tree.invisibleRootItem()
        for i in range(root.childCount()):
            group = root.child(i)
            visible_children = any(
                not group.child(j).isHidden() for j in range(group.childCount())
            )
            group.setHidden(not visible_children)

    def _reset_one_shortcut(self, action_id: str) -> None:
        from diagrammer import shortcuts as _sc
        s = _sc.SHORTCUTS.get(action_id)
        if s is None:
            return
        row = self._sc_rows.get(action_id)
        if row is None:
            return
        row["edit"].setKeySequence(s.default_key_sequence)
        self._refresh_shortcut_conflicts()

    def _reset_all_shortcuts(self) -> None:
        from diagrammer import shortcuts as _sc
        for aid, row in self._sc_rows.items():
            s = _sc.SHORTCUTS.get(aid)
            if s is not None:
                row["edit"].setKeySequence(s.default_key_sequence)
        self._refresh_shortcut_conflicts()

    def apply(self) -> None:
        """Write dialog values into the settings object."""
        self._settings.default_line_width = self._line_width_spin.value()
        self._settings.default_line_color = QColor(self._line_color)
        self._settings.default_corner_radius = self._corner_radius_spin.value()
        self._settings.default_routing_mode = self._routing_mode_combo.currentText()
        self._settings.default_crossover_style = self._crossover_combo.currentText()
        self._settings.show_junction_dots = self._junction_dots_cb.isChecked()
        self._settings.wiring_port_reveal = self._port_reveal_combo.currentData()
        self._settings.default_wire_arrow_style = self._wire_arrow_style_combo.currentText()
        self._settings.default_wire_arrow_size = self._wire_arrow_size_spin.value()
        self._settings.default_wire_arrow_line_width = self._wire_arrow_lw_spin.value()
        self._settings.snap_to_port = self._snap_to_port_cb.isChecked()
        self._settings.snap_to_angle = self._snap_to_angle_cb.isChecked()
        self._settings.angle_snap_increment = self._angle_increment_spin.value()
        self._settings.nudge_fraction = self._nudge_fraction_spin.value()
        # Library visibility (children are independently controllable;
        # parent items use auto tri-state purely as a UI convenience)
        self._settings.hidden_libraries = {
            cat for cat, item in self._lib_checkboxes.items()
            if item.checkState(0) != Qt.CheckState.Checked
        }
        # Library tab UI state: which parent groups are currently expanded
        if self._parent_checkboxes:
            self._settings.library_tab_expanded = sorted(
                p for p, item in self._parent_checkboxes.items()
                if item.isExpanded()
            )
        # Custom library paths (each entry: {"path": str, "enabled": bool})
        new_paths: list[dict] = []
        for i in range(self._lib_paths_list.count()):
            item = self._lib_paths_list.item(i)
            new_paths.append({
                "path": item.text(),
                "enabled": item.checkState() == Qt.CheckState.Checked,
            })
        self._settings.custom_library_paths = new_paths
        # Auto-add toggle for compounds saved via "Create Component"
        self._settings.auto_add_saved_compounds = self._auto_add_compounds_cb.isChecked()
        self._settings.show_hover_names = self._hover_names_cb.isChecked()
        self._settings.hover_name_delay_ms = self._hover_delay_spin.value()
        self._settings.sync_library_panel_on_convert = self._sync_convert_cb.isChecked()
        self._settings.library_profiles = self._collect_library_profiles()
        # External "Open With" applications, in menu order
        self._settings.external_editors = [
            self._editors_list.item(i).text()
            for i in range(self._editors_list.count())
        ]
        # Prefer system LaTeX over ziamath for display math
        self._settings.prefer_system_latex_for_math = self._prefer_latex_cb.isChecked()
        self._settings.latex_bin_path = self._latex_path_edit.text().strip()
        self._settings.latex_arraycolsep_pt = self._latex_arraycolsep_spin.value()
        self._settings.latex_arraystretch = self._latex_arraystretch_spin.value()
        # Export scaling
        self._settings.export_scale = self._export_scale_spin.value() / 100.0
        # Annotation defaults
        self._settings.default_annotation_font = self._annot_font_combo.currentText()
        self._settings.default_annotation_size = self._annot_size_spin.value()
        self._settings.default_annotation_color = QColor(self._annot_color)
        self._settings.annotation_text_as_outlines = self._annot_outlines_cb.isChecked()
        self._settings.label_orientation = (
            self._label_orient_combo.currentData() or "smart")
        self._settings.math_fontset = self._math_font_combo.currentData() or "auto"
        # Shortcut-hints overlay defaults
        self._settings.show_shortcut_overlay = self._overlay_default_cb.isChecked()
        self._settings.shortcut_overlay_corner = (
            self._overlay_corner_combo.currentData())
        # Keyboard shortcut overrides
        from diagrammer import shortcuts as _sc
        for aid, row in self._sc_rows.items():
            s = _sc.SHORTCUTS.get(aid)
            if s is not None:
                s.set_override(row["edit"].keySequence())
        # Appearance: already previewed live; make the working copy final.
        self._push_appearance(self._appearance_edit)
        # Persist to disk (save() also dumps live overrides)
        self._settings.save()
