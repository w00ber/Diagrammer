"""MainWindow — the top-level application window for Diagrammer."""

from __future__ import annotations

import logging
from pathlib import Path

from PySide6.QtCore import QPointF, Qt, QTimer
from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import QFileDialog, QLabel, QMainWindow, QMessageBox

from diagrammer.canvas.grid import DEFAULT_GRID_SPACING
from diagrammer.canvas.scene import InteractionMode
from diagrammer.clipboard_ops import ClipboardMixin
from diagrammer.document_tabs import DocumentTabsMixin
from diagrammer.menu_ops import MenuMixin
from diagrammer.models import overrides as overrides_mod
from diagrammer.models.library import ComponentLibrary
from diagrammer.models.overrides import OverrideIndex
from diagrammer.panels.library_panel import LibraryPanel
from diagrammer.panels.settings_dialog import SettingsDialog, app_settings
from diagrammer.shortcuts import get_shortcut
from diagrammer.transform_ops import TransformMixin

logger = logging.getLogger(__name__)


def _native_mouse_hint(text: str) -> str:
    """Render a ``"Mod+Mod+click"`` hint with the platform's modifier names
    (Qt's native text, so it matches the keyboard rows: ``⌥⌘-click`` on
    macOS). Text without a modifier prefix, e.g. ``"Double-click"``, passes
    through unchanged; a bare key name such as ``"Esc"`` is shown natively
    too (``⎋`` on macOS)."""
    mods, sep, rest = text.rpartition("+")
    if not sep:
        seq = QKeySequence(text)
        fmt = QKeySequence.SequenceFormat
        if seq.toString(fmt.PortableText) == text:
            return seq.toString(fmt.NativeText) or text
        return text
    native = QKeySequence(f"{mods}+X").toString(
        QKeySequence.SequenceFormat.NativeText)[:-1]
    if not native:
        return text
    return native + rest if native.endswith("+") else f"{native}-{rest}"


def _find_builtin_components() -> Path:
    """Locate the built-in components directory shipped with the package.

    Components are stored inside the package at diagrammer/components/,
    so the same path works in both development and installed modes.
    """
    here = Path(__file__).resolve().parent
    return here / "components"


class MainWindow(DocumentTabsMixin, MenuMixin, ClipboardMixin, TransformMixin,
                 QMainWindow):
    """Top-level window containing the diagram canvas, menus, and panels."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Diagrammer")
        self.resize(1200, 800)

        # Action → list of shortcut ids (populated as menus are built;
        # used to re-apply shortcuts when the user customizes them)
        self._shortcut_actions: list[tuple[QAction, list[str], list[QKeySequence]]] = []

        # Display polarity is process-wide paint state; set it before any
        # document builds its renderers so the first paint is already right.
        from diagrammer.utils import polarity
        polarity.set_inverted(app_settings.invert_polarity)
        # Theme Follows Polarity: polarity is the master, so a theme that
        # disagrees (settings from before the option, or System after the
        # OS changed scheme) is brought into line before the first paint.
        self._follow_polarity_at_startup()
        self._watch_system_color_scheme()

        # -- Component library --
        self._library = ComponentLibrary()
        self._builtin_components_path = _find_builtin_components()
        self._overlay_root = overrides_mod.default_overlay_root()
        self._overrides = OverrideIndex.load(self._overlay_root,
                                             self._builtin_components_path)
        self._rebuild_library()
        # Fresh install: hide nothing, the document's mode decides. First
        # run with document profiles: hand whole-library hides back to it.
        app_settings.apply_library_defaults(self._library)
        # Load individually-registered user compounds (saved via
        # "Create Component from Selection"). Drop any whose file is gone.
        surviving: list[str] = []
        for f in app_settings.user_compound_files:
            fp = Path(f)
            if fp.is_file():
                self._library.add_file(fp)
                surviving.append(f)
        if len(surviving) != len(app_settings.user_compound_files):
            app_settings.user_compound_files = surviving
            app_settings.save()

        # -- Diagram documents, one per tab, beside library table tabs --
        # ``_scene``/``_view``/``_current_file`` resolve to the active one;
        # see document_tabs.py.
        self._init_document_tabs()
        self.setCentralWidget(self._tab_widget)

        # -- Clipboard for copy/paste --
        self._clipboard: list = []

        # -- Status bar --
        self._pos_label = QLabel("X: 0.0  Y: 0.0")
        self.statusBar().addWidget(self._pos_label)

        # Standing warning for hidden/locked layers (see _refresh_layer_warning).
        self._layer_warning_label = QLabel("")
        self._layer_warning_label.setStyleSheet(
            "color: #b36b00; font-weight: bold;")
        self.statusBar().addPermanentWidget(self._layer_warning_label)

        # -- Menus --
        self._create_menus()

        # -- Toolbar --
        self._create_toolbar()

        # -- Panels --
        self._create_panels()

        # -- Keyboard-shortcut hint overlay (floats over the canvas) --
        self._init_shortcut_overlay()

        # -- Pin canvas + library to a light background regardless of
        # the current chrome theme, so grid and component artwork stay
        # legible in dark mode.
        self._reassert_light_surfaces()

        # -- Restore state from settings --
        self._restore_from_settings()

    # ----------------------------------------------------------------- Panels

    def _create_panels(self) -> None:
        self._library_panel = LibraryPanel(self._library, self)
        self._library_panel.setObjectName("LibraryPanel")
        self._library_panel.table_view_requested.connect(self._open_library_table)
        self._library_panel.table_toggle_requested.connect(
            self._toggle_library_table)
        self._library_panel.place_requested.connect(
            self._place_from_library_table)
        self._library_panel.profile_requested.connect(self._set_document_profile)
        self.addDockWidget(Qt.DockWidgetArea.LeftDockWidgetArea, self._library_panel)
        # The first document was made before the panel existed.
        self._sync_profile()

        # Annotations tool palette below library
        from diagrammer.panels.annotations_panel import AnnotationsPanel
        self._annotations_panel = AnnotationsPanel(self)
        self._annotations_panel.setObjectName("AnnotationsPanel")
        self.addDockWidget(Qt.DockWidgetArea.LeftDockWidgetArea, self._annotations_panel)
        self.splitDockWidget(self._library_panel, self._annotations_panel, Qt.Orientation.Vertical)
        self._annotations_panel.tool_activated.connect(self._on_annotation_tool)

        from diagrammer.panels.properties_panel import PropertiesPanel
        self._props_panel = PropertiesPanel(self)
        self._props_panel.setObjectName("PropertiesPanel")
        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, self._props_panel)

        from diagrammer.panels.layers_panel import LayersPanel
        self._layers_panel = LayersPanel(self._scene.layer_manager, self)
        self._layers_panel.setObjectName("LayersPanel")
        self._layers_panel.layers_changed.connect(self._on_layers_changed)
        # Resolved per call: the panel serves whichever diagram is active.
        self._layers_panel.layers_reordered.connect(
            lambda *a: self._scene.remap_layer_swap(*a))
        self._layers_panel.layer_removed.connect(
            lambda *a: self._scene.remap_layer_removed(*a))
        self._layers_panel.active_layer_switched.connect(self._on_layer_switched)
        # The panel's eye / lock toggles are canvas mutations like any other.
        self._layers_panel.set_undo_stack(self._scene.undo_stack)
        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, self._layers_panel)

        # Stack Properties (top, ~65%) and Layers (bottom, ~35%) vertically
        self.splitDockWidget(self._props_panel, self._layers_panel, Qt.Orientation.Vertical)
        self.resizeDocks(
            [self._props_panel, self._layers_panel],
            [500, 270],  # approximate 65/35 ratio
            Qt.Orientation.Vertical,
        )

        # Routing ▸ Check Wiring… (#47 stage 3). Hidden until asked for; a
        # dock so the canvas stays visible while it zooms to each finding.
        from diagrammer.panels.wiring_check import WiringCheckPanel
        self._wiring_panel = WiringCheckPanel(self)
        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea,
                           self._wiring_panel)
        self._wiring_panel.hide()

        # Restore saved dock layout (overrides defaults if previously saved)
        self._restore_dock_state()

        self._populate_panels_menu()

        # Give the library panel's context menus the management actions. Set
        # after the panel exists, and left None in a bare panel so it degrades
        # to its read-only entries rather than failing.
        from diagrammer.panels.library_actions import ComponentActions
        self._component_actions = ComponentActions(self)
        self._library_panel.component_actions = self._component_actions

        # Deferred so the window is up first: this is information, not a
        # decision that has to be made before the app is usable.
        QTimer.singleShot(0, self, self._report_fork_drift)

    def _populate_panels_menu(self) -> None:
        """Fill View > Panels with a show/hide toggle per dock.

        Without this a panel closed from its title-bar X is only
        recoverable through Qt's dock context menu, which is easy to
        miss.
        """
        menu = getattr(self, "_panels_menu", None)
        if menu is None:
            return
        menu.clear()
        for panel in (
            self._library_panel,
            self._annotations_panel,
            self._props_panel,
            self._layers_panel,
            self._wiring_panel,
        ):
            act = panel.toggleViewAction()
            act.setText(panel.windowTitle() or act.text())
            menu.addAction(act)

    # --------------------------------------------------------- Tab management
    # Tabs, documents and the active-diagram properties live in
    # DocumentTabsMixin (document_tabs.py).

    def _zoom_active_view(self, factor: float) -> None:
        """Zoom the active tab's view."""
        v = self._active_view()
        if hasattr(v, 'zoom_centered'):
            v.zoom_centered(factor)
        else:
            v.scale(factor, factor)

    def _fit_active_view(self) -> None:
        """Fit-all on the active tab's view."""
        v = self._active_view()
        if hasattr(v, 'fit_all'):
            v.fit_all()

    # ------------------------------------------------------------------ Slots

    def _update_pos_label(self, x: float, y: float) -> None:
        snapped = self._view.snap(QPointF(x, y))
        self._pos_label.setText(
            f"X: {x:.1f}  Y: {y:.1f}  (grid: {snapped.x():.0f}, {snapped.y():.0f})"
        )

    def _update_mode_label(self, mode: InteractionMode) -> None:
        self._tool_indicator.sync(self._view, self._scene)
        self._sync_direct_select_action()
        # The cheat sheet has a panel of its own for the Wiring tool.
        self._update_shortcut_overlay()
        # Sync zoom window checkbox
        if not self._view.zoom_window_mode and self._zoom_window_act.isChecked():
            self._zoom_window_act.blockSignals(True)
            self._zoom_window_act.setChecked(False)
            self._zoom_window_act.blockSignals(False)

    def _toggle_grid(self, visible: bool) -> None:
        for doc in self._documents():
            doc.view.grid_visible = visible

    def _set_regularize_wiring(self, on: bool) -> None:
        """Routing ▸ Regularize Wiring / the toolbar checkbox / Shift+W."""
        app_settings.regularize_wiring = bool(on)
        cb = getattr(self, "_regularize_cb", None)
        if cb is not None and cb.isChecked() != bool(on):
            cb.blockSignals(True)
            cb.setChecked(bool(on))
            cb.blockSignals(False)
        if not on:
            for doc in self._documents():
                notice = getattr(doc.view, "_wiring_notice", None)
                if notice is not None:
                    notice.dismiss()
        app_settings.save()

    def _regularize_now(self) -> None:
        """Routing ▸ Regularize Now…: show what every recommended wiring fix
        would change, and apply them all as one undo step if confirmed.

        Wires kept on purpose (a width typed by hand while Regularize Wiring
        is on, or a rejected finding) are left alone unless the dialog's
        checkbox includes them; the dialog always says how many there are.
        """
        from PySide6.QtWidgets import QCheckBox, QMessageBox

        from diagrammer.wirecheck.scene import regularize_now, regularize_plan
        scene = self._scene
        base = regularize_plan(scene)
        if base.empty and not base.kept:
            text = "Every wire already matches its leads and style."
            if base.unresolved:
                n = len(base.unresolved)
                text = (f"Nothing can be regularized automatically. {n} "
                        f"finding{'s need' if n != 1 else ' needs'} a "
                        "decision; Routing ▸ Check Wiring… lists "
                        f"{'them' if n != 1 else 'it'}.")
            QMessageBox.information(self, "Regularize Now", text)
            return

        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Question)
        box.setWindowTitle("Regularize Now")
        apply_btn = box.addButton("Regularize",
                                  QMessageBox.ButtonRole.AcceptRole)
        box.addButton(QMessageBox.StandardButton.Cancel)
        box.setDefaultButton(apply_btn)
        state = {"plan": base, "restore": None}
        if base.kept:
            k = base.kept
            cb = QCheckBox(f"Also regularize the {k} wire"
                           f"{'s' if k != 1 else ''} kept on purpose")
            cb.setToolTip(
                "A wire whose width or colour you set by hand while "
                "Regularize Wiring is on, or whose Check Wiring finding you "
                "rejected, is marked as kept on purpose. Tick to reset "
                "those too; their mark is cleared.")
            box.setCheckBox(cb)

        def show(plan) -> None:
            if state["restore"] is not None:
                state["restore"]()
            state["plan"] = plan
            state["restore"] = self._highlight_for_preview(plan)
            box.setText(self._regularize_summary(plan, base.kept))
            shown = list(plan.lines[:8])
            info = ["\n".join(shown)] if shown else []
            if len(plan.lines) > len(shown):
                info.append(f"…and {len(plan.lines) - len(shown)} more "
                            "(Show Details).")
            if plan.kept:
                k = plan.kept
                info.append(
                    f"{k} wire{'s' if k != 1 else ''} that "
                    f"{'differ' if k != 1 else 'differs'} from "
                    f"{'their' if k != 1 else 'its'} leads "
                    f"{'are' if k != 1 else 'is'} kept on purpose (set by "
                    "hand, or rejected in Check Wiring) and will be left "
                    "alone. Tick the box below to include "
                    f"{'them' if k != 1 else 'it'}.")
            if plan.unresolved:
                n = len(plan.unresolved)
                info.append(f"{n} finding{'s need' if n != 1 else ' needs'} a "
                            "decision and will be left for Check Wiring.")
            if not plan.empty:
                info.append("This is one undo step.")
            box.setInformativeText("\n\n".join(info))
            box.setDetailedText("\n".join(plan.lines)
                                if len(plan.lines) > len(shown) else "")
            apply_btn.setEnabled(not plan.empty)

        if box.checkBox() is not None:
            box.checkBox().toggled.connect(
                lambda on: show(regularize_plan(scene, include_kept=on)))
        show(base)
        try:
            box.exec()
            confirmed = box.clickedButton() is apply_btn
        finally:
            state["restore"]()
        plan = state["plan"]
        if confirmed and not plan.empty:
            n = regularize_now(scene, plan)
            self.statusBar().showMessage(
                f"Regularized {n} item{'s' if n != 1 else ''}", 5000)

    @staticmethod
    def _regularize_summary(plan, kept: int) -> str:
        """The dialog's first line for *plan*."""
        nw, np_ = len(plan.wire_ids), len(plan.part_ids)
        what = " and ".join(s for s in (
            f"{nw} wire{'s' if nw != 1 else ''}" if nw else "",
            f"{np_} part{'s' if np_ != 1 else ''}" if np_ else "") if s)
        if what:
            return (f"Regularize {what}? The selection on the canvas shows "
                    "what will change.")
        return (f"Nothing to change except {kept} wire"
                f"{'s' if kept != 1 else ''} kept on purpose.")

    def _highlight_for_preview(self, plan):
        """Select what *plan* changes and bring it into view. Returns a
        callable that puts the selection and the view back as they were."""
        from PySide6.QtCore import QRectF

        from diagrammer.items.component_item import ComponentItem
        from diagrammer.items.connection_item import ConnectionItem
        scene, view = self._scene, self._view
        before = list(scene.selectedItems())
        transform = view.transform()
        h, v = view.horizontalScrollBar().value(), view.verticalScrollBar().value()
        scene.clearSelection()
        rect = QRectF()
        for item in scene.items():
            hit = ((isinstance(item, ConnectionItem)
                    and item.instance_id in plan.wire_ids)
                   or (isinstance(item, ComponentItem)
                       and item.instance_id in plan.part_ids))
            if hit:
                item.setSelected(True)
                rect = rect.united(item.sceneBoundingRect())
        visible = view.mapToScene(view.viewport().rect()).boundingRect()
        if not rect.isNull() and not visible.contains(rect):
            whole = visible.united(rect)
            m = max(whole.width(), whole.height()) * 0.05
            view.fitInView(whole.adjusted(-m, -m, m, m),
                           Qt.AspectRatioMode.KeepAspectRatio)

        def restore() -> None:
            scene.clearSelection()
            for item in before:
                if item.scene() is scene:
                    item.setSelected(True)
            view.setTransform(transform)
            view.horizontalScrollBar().setValue(h)
            view.verticalScrollBar().setValue(v)
        return restore

    def _show_wiring_check(self) -> None:
        """Routing ▸ Check Wiring…: open the panel on the active diagram."""
        panel = self._wiring_panel
        panel.set_document(self._scene, self._view)
        panel.show()
        panel.raise_()

    def _properties_panel_refresh(self) -> None:
        panel = getattr(self, "_props_panel", None)
        if panel is not None and self._scene is not None:
            panel.update_for_selection(self._scene)

    def _set_document_profile(self, profile) -> None:
        """The library panel's mode menu picked *profile* for the active
        document. One undo step. A new presentation of a mode with twins
        (Circuits: Paper ⇄ Slides) also swaps every part that has a twin,
        which is what Convert Diagram to Library does. The mode and
        presentation are remembered for File ▸ New."""
        from diagrammer.commands.profile_command import change_profile
        from diagrammer.modes.profile import resolve
        from diagrammer.wirecheck.scene import WEIGHT_LIBRARIES
        scene = self._scene
        old = scene.profile
        old_mode, old_pres = resolve(old)
        new_mode, new_pres = resolve(profile)
        if (profile.mode, profile.presentation) != (
                getattr(old, "mode", None), getattr(old, "presentation", None)):
            app_settings.new_document_profile = {
                "mode": profile.mode, "presentation": profile.presentation}
            app_settings.save()
        lib = new_pres.libraries[0].name if (
            new_pres is not None and new_pres.libraries) else None
        if (old_mode is not None and new_mode is not None
                and old_mode.id == new_mode.id and old_pres.id != new_pres.id
                and lib in WEIGHT_LIBRARIES):
            self._convert_diagram(lib, profile=profile)
            return
        text = ("Change Mode" if getattr(old, "mode", None) != profile.mode
                else "Change Libraries Shown")
        from diagrammer.commands.wire_style_command import (
            reapply_styles,
            unmodified_styled_wires,
        )
        changed = profile != getattr(scene, "profile", None)
        if changed:
            pending = unmodified_styled_wires(scene)
            scene.undo_stack.beginMacro(text)
            try:
                change_profile(scene, profile, text)
                reapply_styles(scene, pending)
            finally:
                scene.undo_stack.endMacro()
        if changed:
            from diagrammer.modes.profile import label
            self.statusBar().showMessage(
                f"This diagram is now drawn for {label(profile)}.", 5000)

    def _convert_diagram(self, library_name: str, profile=None) -> None:
        """Routing ▸ Convert Diagram to Library ▸ <library>: one undo step,
        then the wiring is checked again and anything left is listed.

        When the document is in the mode that owns *library_name*, this is
        a change of presentation: the profile follows (or *profile* is set,
        when the mode menu asked), in the same undo step, and the library
        panel follows the profile."""
        from diagrammer import wirecheck
        from diagrammer.commands.profile_command import SetProfileCommand
        from diagrammer.modes.profile import (
            is_open,
            label,
            library_owner,
            resolve,
        )
        from diagrammer.wirecheck.scene import convert_diagram, snapshot
        scene = self._scene
        current = scene.profile
        target = profile
        if target is None:
            owner = library_owner(library_name)
            mode, _pres = resolve(current)
            if owner is not None and mode is not None and mode.id == owner[0].id:
                target = current.with_changes(presentation=owner[1].id)
        if target is not None and target != current:
            from diagrammer.commands.wire_style_command import (
                reapply_styles,
                unmodified_styled_wires,
            )
            pending = unmodified_styled_wires(scene)
            stack = scene.undo_stack
            stack.beginMacro(f"Convert Diagram to {library_name}")
            try:
                stack.push(SetProfileCommand(scene, target))
                n, left = convert_diagram(scene, library_name)
                # Styled wires take the new presentation's version of
                # their style: a Slides coax's outline, a 3 pt run.
                reapply_styles(scene, pending)
            finally:
                stack.endMacro()
        else:
            n, left = convert_diagram(scene, library_name)
        remaining = wirecheck.check(snapshot(scene))
        parts = f"{n} part{'s' if n != 1 else ''}"
        msg = (f"Converted {parts} to {library_name}." if n
               else f"Nothing to convert to {library_name}.")
        if left:
            msg += (f" No twin for {len(left)}: "
                    + ", ".join(sorted(set(left))) + ".")
        if target is not None and target != current:
            msg += f" This diagram is now drawn for {label(target)}."
        elif is_open(current) and self._sync_library_panel(library_name):
            # Open shows every library, so the old app-wide panel switch
            # (Settings ▸ Library) still applies there.
            msg += f" Library panel now shows {library_name}."
        if remaining:
            msg += f" {len(remaining)} wiring finding(s) remain."
            self._show_wiring_check()
            self._wiring_panel.recheck()
        self.statusBar().showMessage(msg, 10000)

    def _rerender_math(self) -> None:
        """Settings ▸ Math font changed: re-typeset math already on the
        canvas, in annotations and component labels, in every diagram."""
        from diagrammer.items.annotation_item import AnnotationItem, _has_any_math
        from diagrammer.items.label_item import ComponentLabelItem
        for doc in self._documents():
            for item in doc.scene.items():
                if isinstance(item, AnnotationItem) and not item.is_editing \
                        and _has_any_math(item.source_text):
                    item._try_render_math()
                    item.update()
                elif isinstance(item, ComponentLabelItem) and not item.is_editing \
                        and _has_any_math(item.text):
                    item._set_display_text()
                    item.refresh()

    def _set_labels_hidden(self, hidden: bool) -> None:
        """View ▸ Hide Component Labels, for the diagram in front. A
        document property saved in the .dgm, so it is an undo step."""
        scene = self._scene
        if scene is None or bool(scene.labels_hidden) == bool(hidden):
            return
        from diagrammer.commands.label_command import SetLabelsHiddenCommand
        scene.undo_stack.push(SetLabelsHiddenCommand(scene, hidden))

    def _sync_labels_hidden_action(self) -> None:
        act = getattr(self, "_hide_labels_act", None)
        scene = self._scene
        if act is None or scene is None:
            return
        act.blockSignals(True)
        act.setChecked(bool(getattr(scene, "labels_hidden", False)))
        act.blockSignals(False)

    def _sync_library_panel(self, library_name: str) -> bool:
        """After a convert, show *library_name* in the library panel and
        hide its twin, when Settings ▸ Library asks for it. Not an undo
        step: it changes the window, not the diagram. True if the panel's
        visible libraries changed."""
        if not app_settings.sync_library_panel_on_convert:
            return False
        from diagrammer.wirecheck.scene import hidden_after_convert
        before = set(app_settings.hidden_libraries)
        after = hidden_after_convert(
            self._library.categories.keys(), before, library_name)
        if after == before:
            return False
        app_settings.hidden_libraries = after
        app_settings.save()
        self._apply_library_visibility()
        return True

    def _set_polarity(self, inverted: bool) -> None:
        """View ▸ Invert Polarity. Window-wide, like the grid: every open
        diagram repaints, and exports follow. Not an undo step — nothing in
        any document changes, only how it is drawn."""
        app_settings.invert_polarity = bool(inverted)
        self._apply_appearance()
        app_settings.save()
        self._follow_polarity_with_theme()

    def _set_theme_follows_polarity(self, on: bool) -> None:
        """View ▸ Appearance ▸ Theme Follows Polarity. Turning it on brings
        the theme into line with the polarity at once."""
        app_settings.theme_follows_polarity = bool(on)
        app_settings.save()
        self._sync_appearance_actions()
        self._follow_polarity_with_theme()

    def _follow_polarity_with_theme(self) -> None:
        """With Theme Follows Polarity on, switch to the theme that matches
        the canvas polarity: Dark when inverted, Light when not. System is
        kept when the OS scheme already agrees."""
        if not app_settings.theme_follows_polarity:
            return
        from diagrammer.utils.theme_lock import system_is_dark, theme_for_polarity
        want = theme_for_polarity(app_settings.theme,
                                  app_settings.invert_polarity, system_is_dark())
        if want != app_settings.theme:
            self._on_theme_selected(want)

    def _follow_polarity_at_startup(self) -> None:
        """The lock, applied before any widget exists: only the QApplication
        theme and the setting change, nothing in the window to refresh."""
        if not app_settings.theme_follows_polarity:
            return
        from PySide6.QtWidgets import QApplication

        from diagrammer.app import apply_theme
        from diagrammer.utils.theme_lock import system_is_dark, theme_for_polarity
        want = theme_for_polarity(app_settings.theme,
                                  app_settings.invert_polarity, system_is_dark())
        app = QApplication.instance()
        if want != app_settings.theme and app is not None:
            apply_theme(app, want)
            app_settings.theme = want
            app_settings.save()

    def _watch_system_color_scheme(self) -> None:
        """Re-check the lock when the OS switches light/dark while the
        theme is System (Qt 6.5+; silently absent before)."""
        try:
            from PySide6.QtGui import QGuiApplication
            QGuiApplication.styleHints().colorSchemeChanged.connect(
                self._on_system_color_scheme_changed)
        except Exception:
            logger.debug("No colour-scheme change signal", exc_info=True)

    def _on_system_color_scheme_changed(self, _scheme=None) -> None:
        self._follow_polarity_with_theme()

    def _set_hover_names(self, on: bool) -> None:
        """View ▸ Show Part Names on Hover: the Settings checkbox, from the
        menu or its key. Turning it off also takes down a tip on show."""
        from PySide6.QtWidgets import QToolTip
        app_settings.show_hover_names = bool(on)
        if not on:
            QToolTip.hideText()
        self.statusBar().showMessage(
            "Part names on hover: " + ("on" if on else "off"), 2500)
        app_settings.save()

    def _on_canvas_colors_selected(self, mode: str) -> None:
        """View ▸ Appearance ▸ Default / Custom canvas colours."""
        app_settings.canvas_colors = mode
        self._apply_appearance()
        app_settings.save()

    def _apply_appearance(self) -> None:
        """Make the window match app_settings' canvas colours and polarity.

        The one path every appearance control goes through — the View menu
        toggle, the Appearance submenu, and Settings (live preview, OK and
        Cancel) — so the canvas, the library and every menu check mark agree
        whichever control was used last.
        """
        from diagrammer.utils import polarity
        changed = polarity.is_inverted() != bool(app_settings.invert_polarity)
        polarity.set_inverted(app_settings.invert_polarity)
        if changed:
            for doc in self._documents():
                doc.scene.refresh_polarity()
            try:
                self._library_panel._refresh_views()   # thumbnails re-render
                self._refresh_library_tables()
            except Exception:
                logger.debug("Failed to refresh library for polarity", exc_info=True)
            # Colour buttons show colours as painted, so rebuild them.
            try:
                self._props_panel.update_for_selection(self._scene)
            except Exception:
                logger.debug("Failed to refresh properties for polarity", exc_info=True)
        self._reassert_light_surfaces()
        for doc in self._documents():
            overlay = getattr(doc, "shortcut_overlay", None)
            if overlay is not None:
                overlay.apply_polarity()
        self._sync_appearance_actions()

    def _sync_appearance_actions(self) -> None:
        """Check marks in View ▸ Appearance and View ▸ Invert Polarity."""
        pairs = [(getattr(self, "_theme_actions", {}), app_settings.theme),
                 (getattr(self, "_canvas_actions", {}), app_settings.canvas_colors)]
        for actions, current in pairs:
            for key, act in actions.items():
                act.blockSignals(True)
                act.setChecked(key == current)
                act.blockSignals(False)
        for name, on in (("_polarity_act", app_settings.invert_polarity),
                         ("_theme_follows_act",
                          app_settings.theme_follows_polarity),
                         ("_hover_names_act", app_settings.show_hover_names)):
            act = getattr(self, name, None)
            if act is not None:
                act.blockSignals(True)
                act.setChecked(bool(on))
                act.blockSignals(False)

    def _on_theme_selected(self, mode: str) -> None:
        """Handle Appearance submenu selection: live-switch the theme."""
        from PySide6.QtWidgets import QApplication

        from diagrammer.app import apply_theme

        app = QApplication.instance()
        if app is None:
            return
        apply_theme(app, mode)
        app_settings.theme = mode
        app_settings.save()
        self._sync_appearance_actions()
        self._library_panel.refresh_theme()
        for doc in self._documents():
            doc.tool_indicator.refresh_theme()
        # The canvas and library panel are pinned to a light background
        # regardless of theme; re-assert that pin so a style change
        # can't leak a dark Base palette into their viewports.
        self._reassert_light_surfaces()
        # Theme Follows Polarity, from the theme side: picking a theme sets
        # the polarity it goes with (Dark inverts, Light restores).
        if app_settings.theme_follows_polarity:
            from diagrammer.utils.theme_lock import polarity_for_theme, system_is_dark
            inverted = polarity_for_theme(mode, system_is_dark())
            if inverted != bool(app_settings.invert_polarity):
                self._set_polarity(inverted)

    def _reassert_light_surfaces(self) -> None:
        """Re-pin canvas + library panel to the light surface color.

        Called after a live theme switch. Qt propagates the new app
        palette to every widget, but we want the diagram canvas and the
        library dock to stay on a white background so the grid and
        component artwork remain legible.
        """
        from PySide6.QtGui import QBrush

        from diagrammer.utils.polarity import display_color
        bg = app_settings.current_background_color()
        try:
            for doc in self._documents():
                # The canvas follows display polarity; the library and
                # annotations panels below are UI and stay canonical.
                doc.view.setBackgroundBrush(QBrush(display_color(bg)))
                doc.view.viewport().update()
        except Exception:
            logger.debug("Failed to reassert canvas background brush", exc_info=True)
        try:
            # The library previews what will land on the canvas, so it
            # follows polarity too.
            self._library_panel.apply_light_surface(display_color(bg))
        except Exception:
            logger.debug("Failed to reassert library panel light surface", exc_info=True)
        try:
            # So does the annotations tool palette.
            self._annotations_panel.apply_light_surface(display_color(bg))
        except Exception:
            logger.debug("Failed to reassert annotations panel light surface", exc_info=True)

    def _toggle_snap(self, enabled: bool) -> None:
        app_settings.snap_to_grid = enabled
        app_settings.save()
        for doc in self._documents():
            doc.view.snap_enabled = enabled
            self._sync_angle_snap(doc.view)

    def _on_grid_spacing_changed(self, value: float) -> None:
        for doc in self._documents():
            doc.view.grid_spacing = value

    def _reset_grid_spacing(self) -> None:
        # valueChanged applies it to every open diagram.
        self._grid_spin.setValue(DEFAULT_GRID_SPACING)

    def _rebuild_library(self) -> None:
        """Wipe and re-scan: overlay + built-ins + custom paths + compounds.

        **The overlay is scanned first, and that is the whole precedence
        mechanism.** ``ComponentLibrary.scan`` skips a key that is already
        loaded, so whichever root is scanned first wins. The overlay mirrors the
        built-in tree by relative path, so a forked component produces the same
        key as the shipped one and shadows it — the panel still shows a single
        component, badged as the user's.

        Until now ``~/.diagrammer/components/`` was created on demand as the
        default save location but never scanned, so a saved component only ever
        appeared if the user accepted the "add this library path?" prompt.
        """
        self._library.clear()
        if self._overlay_root.is_dir():
            self._library.scan(self._overlay_root, source_kind="overlay",
                               flat_category="My Components")
        if self._builtin_components_path.is_dir():
            self._library.scan(self._builtin_components_path,
                               source_kind="builtin")
        for custom_path in app_settings.enabled_custom_library_paths():
            p = Path(custom_path)
            if p.is_dir():
                self._library.scan(p, source_kind="custom")
        # Individually-registered user compounds
        surviving: list[str] = []
        for f in app_settings.user_compound_files:
            fp = Path(f)
            if fp.is_file():
                comp = self._library.add_file(fp)
                if comp is not None:
                    comp.source_kind = "compound"
                surviving.append(f)
        if len(surviving) != len(app_settings.user_compound_files):
            app_settings.user_compound_files = surviving
            app_settings.save()
        self._apply_component_tombstones()

    def _apply_component_tombstones(self) -> None:
        """Drop components the user has hidden individually.

        Kept separate from ``app_settings.hidden_libraries``, which hides whole
        libraries and keeps working untouched. Per-component tombstones are
        numerous and per-file, so they live with the overlay they travel with;
        hiding a library creates none of them, and un-hiding it restores exactly
        what its own tombstones allow.
        """
        index = self._overrides
        if index is None or not index.hidden:
            return
        builtin_rels = index.hidden_builtin_rels()
        custom_paths = index.hidden_custom_paths()
        if not builtin_rels and not custom_paths:
            return

        from diagrammer.models.overrides import rel_posix

        for key, comp in list(self._library._by_key.items()):
            path = comp.svg_path
            hidden = str(path) in custom_paths
            if not hidden and comp.is_builtin:
                rel = rel_posix(path, self._builtin_components_path)
                hidden = rel is not None and rel in builtin_rels
            if hidden:
                self._library.remove_key(key)

    def _refresh_libraries(self) -> None:
        """Re-scan SVG component sources and refresh the library panel.

        Existing canvas items keep their current ComponentDef references,
        so open diagrams are unaffected. Only newly placed components
        pick up the freshly-scanned artwork.
        """
        from diagrammer.modes import reload_modes
        reload_modes()
        self._rebuild_library()
        self._library_panel._refresh_views()
        count = len(self._library.all_defs())
        self.statusBar().showMessage(
            f"Libraries refreshed — {count} components loaded", 3000
        )

    def _import_library(self, path: Path | None = None, *,
                        folder: bool = False,
                        in_place: bool | None = None) -> bool:
        """File ▸ Import Library… (a zip) and Library ▸ Use Library Folder…
        (*folder*): install a bundle in one step. Its library folders, with
        the mode files at their top level, become an Additional Library
        Folder, and the result is checked. The plan is shown first; nothing
        is written before OK.

        A folder whose mode files sit at its top level can be used where it
        is (a synced folder the user keeps, so the same library follows them
        to another computer) or copied in; *in_place* answers that without
        asking (tests). Returns True when something was installed."""
        from PySide6.QtWidgets import QFileDialog, QMessageBox

        from diagrammer import library_import as li
        title = "Use Library Folder" if folder else "Import Library"
        if path is None:
            if folder:
                name = QFileDialog.getExistingDirectory(
                    self, title, str(Path.home()))
            else:
                name, _ = QFileDialog.getOpenFileName(
                    self, title, str(Path.home()),
                    "Library bundles (*.zip);;All files (*)")
            if not name:
                return False
            path = Path(name)
        try:
            plan = li.read_bundle(Path(path))
        except (li.BundleError, OSError) as exc:
            QMessageBox.warning(self, title, str(exc))
            return False
        if not plan.ok:
            QMessageBox.warning(
                self, title,
                f"{Path(path).name} cannot be imported.\n\n{plan.summary()}")
            return False
        if in_place is None:
            box = QMessageBox(self)
            box.setWindowTitle(title)
            box.setIcon(QMessageBox.Icon.Question)
            if plan.can_use_in_place:
                box.setText(f"Use {Path(path).name} where it is, or copy it "
                            "into Diagrammer?")
                box.setInformativeText(
                    plan.summary(in_place=True)
                    + "\n\nWhere it is: keep the folder there (a synced "
                    "folder works on every computer). Copy: a snapshot in "
                    f"{li.libraries_home()}.")
                use_btn = box.addButton("Use Where It Is",
                                        QMessageBox.ButtonRole.AcceptRole)
                copy_btn = box.addButton("Copy It In",
                                         QMessageBox.ButtonRole.AcceptRole)
                box.addButton(QMessageBox.StandardButton.Cancel)
                box.setDefaultButton(use_btn)
                box.exec()
                if box.clickedButton() is use_btn:
                    in_place = True
                elif box.clickedButton() is copy_btn:
                    in_place = False
                else:
                    return False
            else:
                box.setText(f"Install {Path(path).name}?")
                box.setInformativeText(plan.summary())
                box.setStandardButtons(QMessageBox.StandardButton.Ok
                                       | QMessageBox.StandardButton.Cancel)
                box.setDefaultButton(QMessageBox.StandardButton.Ok)
                if box.exec() != QMessageBox.StandardButton.Ok:
                    return False
                in_place = False
        try:
            result = li.install(plan, in_place=bool(in_place))
        except (li.BundleError, OSError) as exc:
            QMessageBox.warning(self, title, f"Could not install it: {exc}")
            return False
        entry = self._find_custom_library_entry(result.dest)
        if entry is None:
            app_settings.custom_library_paths.append(
                {"path": str(result.dest), "enabled": True})
        else:
            entry["enabled"] = True
        app_settings.save()
        self._refresh_libraries()
        errors, warnings, text = li.validate(result.dest,
                                             list(plan.libraries))
        where = ("the mode menu of the library panel and File ▸ New in "
                 "Mode" if plan.manifests else "the library panel")
        verdict = ("It passed the checks." if not errors and not warnings
                   else f"The checks found {errors} error(s) and "
                        f"{warnings} warning(s); details below.")
        done = QMessageBox(self)
        done.setWindowTitle(title)
        done.setIcon(QMessageBox.Icon.Warning if errors
                     else QMessageBox.Icon.Information)
        how = "Using" if in_place else "Installed"
        done.setText(f"{how} {plan.name}. Find it in {where}. {verdict}")
        done.setDetailedText(text)
        done.exec()
        return True

    def _use_library_folder(self) -> bool:
        """Library ▸ Use Library Folder…: :meth:`_import_library` on a
        folder."""
        return self._import_library(folder=True)

    def _is_under_builtin(self, folder: Path) -> bool:
        """True if ``folder`` is the built-in components dir or a subdir."""
        if not self._builtin_components_path.is_dir():
            return False
        try:
            target = folder.resolve()
            base = self._builtin_components_path.resolve()
        except OSError:
            return False
        if target == base:
            return True
        try:
            target.relative_to(base)
            return True
        except ValueError:
            return False

    def _find_custom_library_entry(self, folder: Path) -> dict | None:
        """Return the ``custom_library_paths`` entry whose path equals
        ``folder`` or is an ancestor of it, or None."""
        try:
            target = folder.resolve()
        except OSError:
            target = folder
        for entry in app_settings.custom_library_paths:
            p = Path(entry.get("path", ""))
            if not str(p):
                continue
            try:
                cp = p.resolve()
            except OSError:
                cp = p
            if target == cp:
                return entry
            try:
                target.relative_to(cp)
                return entry
            except ValueError:
                continue
        return None

    def _offer_register_library_path(self, folder: Path) -> None:
        """Ask the user whether to add ``folder`` to the additional library
        paths and, if so, whether to enable it immediately. The compound
        file has already been written to disk; this only governs visibility
        in the Library panel."""
        from PySide6.QtWidgets import QMessageBox
        reply = QMessageBox.question(
            self,
            "Add Library Path?",
            f"The folder\n\n{folder}\n\nis not in your library paths.\n\n"
            "Add it as an additional library path?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.Yes,
        )
        if reply != QMessageBox.StandardButton.Yes:
            QMessageBox.information(
                self,
                "Component Saved",
                "The component was saved. You can register this folder "
                "later via Settings → Libraries.",
            )
            return

        enable_reply = QMessageBox.question(
            self,
            "Enable Library?",
            "Enable this library now so its components are visible in the "
            "Library panel?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.Yes,
        )
        enabled = enable_reply == QMessageBox.StandardButton.Yes

        app_settings.custom_library_paths.append(
            {"path": str(folder), "enabled": enabled}
        )
        app_settings.save()
        if enabled:
            self._rebuild_library()

    def _offer_enable_existing_path(self, entry: dict) -> None:
        """The compound was saved into a folder already covered by a
        registered custom library path that is currently disabled. Offer
        to turn it on."""
        from PySide6.QtWidgets import QMessageBox
        reply = QMessageBox.question(
            self,
            "Enable Library?",
            f"The library path\n\n{entry.get('path', '')}\n\n"
            "is registered but currently disabled. Enable it now so the "
            "new component is visible in the Library panel?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.Yes,
        )
        if reply == QMessageBox.StandardButton.Yes:
            entry["enabled"] = True
            app_settings.save()
            self._rebuild_library()

    # ------------------------------------------------------------------
    # Component inspector
    # ------------------------------------------------------------------

    def _selected_component_def(self):
        """The one component the Inspect action should act on, or None.

        Looks at the canvas first and the Library panel second, because the
        canvas is where a fault is usually *noticed* — a wire stepping in
        thickness at a join sends you to the part, not to the panel.
        """
        from diagrammer.items.component_item import ComponentItem

        comps = [it for it in self._scene.selectedItems()
                 if isinstance(it, ComponentItem)]
        if len(comps) == 1:
            # ``component_def``, not ``comp_def``: the latter is what the
            # library panel's table item carries, and reaching for it here
            # raised every time a single component was selected.
            return comps[0].component_def
        panel = getattr(self, "_library_panel", None)
        if panel is not None:
            key = panel.selected_key()
            if key:
                return self._library.get(key)
        return None

    def _sync_library_menu(self) -> None:
        comp = self._selected_component_def()
        act = getattr(self, "_inspect_component_act", None)
        if act is None:
            return
        act.setEnabled(comp is not None and not comp.is_embedded)
        act.setText(
            f"&Inspect && Validate “{comp.name}”…" if comp is not None
            else "&Inspect && Validate Component…")

    def _inspect_selected_component(self) -> None:
        comp = self._selected_component_def()
        if comp is None:
            self.statusBar().showMessage(
                "Select a component on the canvas or in the Library panel "
                "first", 4000)
            return
        if comp.is_embedded or not comp.svg_path:
            QMessageBox.information(
                self, "Nothing to Inspect",
                "This component is embedded in the document rather than "
                "loaded from a library file, so there is no file to check.")
            return
        self.open_component_inspector(Path(comp.svg_path))

    def _inspect_svg_file(self) -> None:
        """Inspect any SVG, in a library or not.

        The route that closes the external-editor loop: right-click a part,
        open it in Illustrator, then come back and check it here before it goes
        anywhere near the library.
        """
        start = (app_settings.last_directory
                 or str(self._overlay_root if self._overlay_root.is_dir()
                        else self._builtin_components_path))
        path, _ = QFileDialog.getOpenFileName(
            self, "Inspect SVG Component", start,
            "SVG Files (*.svg);;All Files (*)")
        if path:
            self.open_component_inspector(Path(path))

    def open_component_inspector(self, path: Path, *, finding=None):
        """Open (or raise) the inspector for ``path``.

        One dialog per file: re-inspecting a component the user already has open
        should bring that window forward rather than stack a second copy with
        its own, divergent set of ticked fixes.
        """
        from diagrammer.panels.component_inspector import (
            ComponentInspectorDialog,
        )

        if not hasattr(self, "_inspectors"):
            self._inspectors = {}
        key = str(Path(path).resolve())
        existing = self._inspectors.get(key)
        if existing is not None:
            existing.raise_()
            existing.activateWindow()
            return existing

        dlg = ComponentInspectorDialog(
            path, self,
            index=self._overrides,
            builtin_root=self._builtin_components_path,
            overlay_root=self._overlay_root,
            on_saved=self._on_component_saved,
            profile_overrides=getattr(app_settings, "library_profiles", None),
        )
        dlg.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        dlg.finished.connect(lambda _r, k=key: self._inspectors.pop(k, None))
        self._inspectors[key] = dlg
        dlg.start_watching()
        dlg.show()
        return dlg

    def _on_component_saved(self, result) -> None:
        """Refresh the library after the inspector writes a component.

        A fork or a new name changes the key set and the shadow map, so those
        need a full rebuild; a plain in-place overwrite only changed one file's
        contents, and ``reload_one`` swaps it without moving it in the panel.
        """
        if result.forked or result.rel is None:
            self._rebuild_library()
        else:
            key = None
            for k, comp in self._library._by_key.items():
                if comp.svg_path == result.path:
                    key = k
                    break
            if key is None or self._library.reload_one(key) is None:
                self._rebuild_library()
        self._library_panel._refresh_views()
        report = self._validation_report_tab()
        if report is not None:
            replaces = (self._overrides.builtin_path(result.rel)
                        if result.forked and result.rel else None)
            report.file_saved(result.path, replaces=replaces)
        where = "your copy" if result.forked else result.path.name
        self.statusBar().showMessage(f"Saved {where} — {result.path}", 6000)

    def _validate_libraries(self) -> None:
        self._show_validation_report(self._validation_roots())

    def _shadowing_copy(self, path: Path) -> Path | None:
        """The user's own copy that replaces shipped ``path`` on the canvas."""
        from diagrammer.models.overrides import rel_posix

        rel = rel_posix(Path(path), self._builtin_components_path)
        if rel is None or not self._overrides.is_fork(rel):
            return None
        copy = self._overrides.overlay_path(rel)
        return copy if copy.is_file() else None

    def _validation_roots(self) -> list[tuple[str, Path]]:
        """Scopes the validation report offers, in precedence order."""
        roots: list[tuple[str, Path]] = []
        if self._overlay_root.is_dir():
            roots.append(("My Components", self._overlay_root))
        if self._builtin_components_path.is_dir():
            for child in sorted(p for p in self._builtin_components_path.iterdir()
                                if p.is_dir() and not p.name.startswith(".")):
                roots.append((child.name, child))
        for entry in app_settings.enabled_custom_library_paths():
            p = Path(entry)
            if p.is_dir():
                roots.append((p.name, p))
        return roots

    def _show_library_overrides(self) -> None:
        from diagrammer.panels.library_overrides import LibraryOverridesDialog

        dlg = LibraryOverridesDialog(
            self, index=self._overrides,
            builtin_root=self._builtin_components_path,
            on_changed=self._after_overrides_changed,
            on_compare=self.open_component_inspector,
        )
        dlg.exec()

    def _after_overrides_changed(self) -> None:
        self._overrides.save(__import__("diagrammer").__version__)
        self._rebuild_library()
        self._library_panel._refresh_views()

    def _reveal_overlay_folder(self) -> None:
        from diagrammer.panels.library_panel import _show_in_file_browser

        self._overlay_root.mkdir(parents=True, exist_ok=True)
        _show_in_file_browser(self._overlay_root)

    def _report_fork_drift(self) -> None:
        """Tell the user, non-modally, when a shipped part they forked moved on.

        Deliberately not a dialog at startup: it is information, not a
        decision that has to be made now, and a modal on launch would be
        read as an error.
        """
        drifted = self._overrides.drift()
        if not drifted:
            return
        n = len(drifted)
        self.statusBar().showMessage(
            f"{n} of your edited component{'s' if n > 1 else ''} "
            f"{'have' if n > 1 else 'has'} a newer shipped version — "
            "see Library › Library Overrides…", 12000)

    def _open_settings(self) -> None:
        dlg = SettingsDialog(app_settings, self, library=self._library)
        math_font_before = app_settings.math_fontset
        if dlg.exec() == SettingsDialog.DialogCode.Accepted:
            dlg.apply()
            if app_settings.math_fontset != math_font_before:
                self._rerender_math()
            self._apply_settings()
            self._apply_appearance()
            # If the user changed the LaTeX bin path, force the next math
            # render to re-probe so the new path takes effect immediately.
            from diagrammer.items.annotation_item import (
                invalidate_latex_availability_cache,
            )
            invalidate_latex_availability_cache()
            # Rebuild library from scratch (handles add/remove + enable/disable);
            # a library folder may carry mode files, so re-read those too.
            from diagrammer.modes import reload_modes
            reload_modes()
            self._rebuild_library()
            self._apply_library_visibility()
            # Re-apply keyboard shortcuts (may have been customized)
            self._refresh_action_shortcuts()
            # Re-sync the overlay to the (possibly changed) default + corner,
            # and re-render so any rebound keys show up live.
            self._apply_shortcut_overlay_settings()
            # Refresh help window if open so the live shortcut table updates
            try:
                from diagrammer.panels.help_window import HelpWindow
                for inst in HelpWindow._instances.values():
                    if inst.isVisible():
                        inst._load_help()
            except Exception:
                logger.debug("Failed to refresh open help windows after settings change", exc_info=True)

    def _apply_settings(self) -> None:
        """Push current app_settings into the scene/view."""
        for doc in self._documents():
            # Update snap-to-angle based on grid snap state
            self._sync_angle_snap(doc.view)
            # Repaint wires so a changed crossover default takes effect at once
            doc.scene.update_connections()
            # Full scene repaint for items update_connections doesn't touch
            # (junction dots react to the "Show junction dots" toggle)
            doc.scene.update()
            # Component labels follow the label-orientation setting
            from diagrammer.items.component_item import ComponentItem
            for item in doc.scene.items():
                if isinstance(item, ComponentItem):
                    item.refresh_labels()

    def _apply_library_visibility(self) -> None:
        """Rebuild library panel with only visible categories."""
        self._library_panel._refresh_views()

    def _group_selected(self) -> None:
        """Group all selected items so they act as a single unit.

        Supports nesting: grouping two existing groups pushes a new
        parent group_id on top of each item's group stack.
        """
        from diagrammer.commands.group_command import GroupCommand

        selected = [i for i in self._scene.selectedItems()
                    if hasattr(i, '_group_ids')]
        if len(selected) < 2:
            return

        # Also auto-include internal connections between selected items
        from diagrammer.items.connection_item import ConnectionItem
        item_ids = set(id(i) for i in selected)
        for item in self._scene.items():
            if isinstance(item, ConnectionItem) and id(item) not in item_ids:
                if (id(item.source_port.component) in item_ids and
                        id(item.target_port.component) in item_ids):
                    selected.append(item)
                    item_ids.add(id(item))

        # Junctions by the same rule as a drag: the sub-circuit up to
        # the first unselected component.
        from diagrammer.canvas.closure import movable_closure
        selected.extend(movable_closure(self._scene.items(), selected).junctions)

        cmd = GroupCommand(selected)
        self._scene.undo_stack.push(cmd)

    def _ungroup_selected(self) -> None:
        """Pop the top group level from selected items.

        For nested groups, this removes only the outermost group —
        child groups remain intact.
        """
        from diagrammer.commands.group_command import UngroupCommand, get_top_group

        # Find the top-level group_id(s) among selected items
        top_gids = set()
        for item in self._scene.selectedItems():
            gid = get_top_group(item)
            if gid:
                top_gids.add(gid)
        if not top_gids:
            return

        # Collect all members of these top-level groups and pop one level
        all_members = []
        seen = set()
        for gid in top_gids:
            for item in self._scene.get_group_members(gid):
                if id(item) not in seen:
                    all_members.append(item)
                    seen.add(id(item))

        if not all_members:
            return

        # Use the first top gid (there should typically be only one)
        cmd = UngroupCommand(all_members, top_gids.pop())
        self._scene.undo_stack.push(cmd)

    def _cycle_end_dots(self, step: int) -> None:
        """Cycle the free-end dot under the cursor, else on the selected
        wires' free ends (D / Shift+D)."""
        v = self._active_view()
        if hasattr(v, 'cycle_end_dots'):
            v.cycle_end_dots(step)

    def _join_wires(self) -> None:
        """Join two or more selected wires that share overlapping endpoints (Ctrl+J)."""
        from diagrammer.items.connection_item import ConnectionItem
        from diagrammer.items.junction_item import JunctionItem
        from diagrammer.utils.geometry import point_distance

        SNAP = 15.0  # endpoint overlap tolerance

        # Gather selected connections
        conns = [i for i in self._scene.selectedItems() if isinstance(i, ConnectionItem)]
        if len(conns) < 2:
            return

        # Build a list of (connection, end, port, position) for all endpoints
        endpoints = []
        for conn in conns:
            endpoints.append((conn, "source", conn.source_port, conn.source_port.scene_center()))
            endpoints.append((conn, "target", conn.target_port, conn.target_port.scene_center()))

        # Find a pair of endpoints from different wires that overlap
        wire_a = wire_b = None
        end_a = end_b = None
        for i in range(len(endpoints)):
            for j in range(i + 1, len(endpoints)):
                ci, ei, pi, posi = endpoints[i]
                cj, ej, pj, posj = endpoints[j]
                if ci is cj:
                    continue  # same wire
                if point_distance(posi, posj) < SNAP:
                    wire_a, end_a = ci, ei
                    wire_b, end_b = cj, ej
                    break
            if wire_a is not None:
                break

        if wire_a is None:
            return

        # Determine merged source, target, and waypoints.
        # Use _key_points() which includes port positions, so we capture the
        # full path even for wires with no intermediate waypoints.
        kps_a = wire_a._key_points()  # [source_pos, *waypoints, target_pos]
        kps_b = wire_b._key_points()

        # Wire A contributes from its far end to the join point
        if end_a == "target":
            # A goes source→...→target(join), keep as-is, far end is source
            merged_source = wire_a.source_port
            path_a = kps_a  # already source→...→join
        else:
            # A goes source(join)→...→target, reverse it, far end is target
            merged_source = wire_a.target_port
            path_a = list(reversed(kps_a))  # target→...→join

        # Wire B contributes from the join point to its far end
        if end_b == "source":
            # B goes source(join)→...→target, keep as-is, far end is target
            merged_target = wire_b.target_port
            path_b = kps_b  # join→...→target
        else:
            # B goes source→...→target(join), reverse it, far end is source
            merged_target = wire_b.source_port
            path_b = list(reversed(kps_b))  # join→...→source

        # Combine: path_a leads to join, path_b leads away from join
        raw = path_a + path_b
        new_radius = min(wire_a.corner_radius, wire_b.corner_radius)

        # Deduplicate consecutive identical points
        merged_wps = [raw[0]] if raw else []
        for pt in raw[1:]:
            prev = merged_wps[-1]
            if abs(pt.x() - prev.x()) > 0.5 or abs(pt.y() - prev.y()) > 0.5:
                merged_wps.append(pt)

        # Execute as undoable macro
        from diagrammer.commands.delete_command import DeleteCommand
        from diagrammer.commands.connect_command import CreateConnectionCommand

        self._scene.undo_stack.beginMacro("Join wires")
        del_cmd = DeleteCommand(self._scene, [wire_a, wire_b])
        self._scene.undo_stack.push(del_cmd)

        cmd = CreateConnectionCommand(self._scene, merged_source, merged_target)
        self._scene.undo_stack.push(cmd)
        if cmd.connection:
            cmd.connection.routing_mode = wire_a.routing_mode
            cmd.connection.corner_radius = new_radius
            cmd.connection.vertices = merged_wps
            cmd.connection.line_width = wire_a.line_width
            cmd.connection.line_color = wire_a.line_color
            cmd.connection.style_deliberate = wire_a.style_deliberate
        self._scene.undo_stack.endMacro()
        self._scene.update_connections()

    def _on_selection_changed(self) -> None:
        self._props_panel.update_for_selection(self._scene)
        self._update_shortcut_overlay()

    # ------------------------------------------- Shortcut hint overlay

    # Curated per-context hint rows. Each entry is either
    # ``(action_id, label)`` -- the key string is resolved live from the
    # shortcut registry so rebindings show up automatically -- or
    # ``(None, keys, label)`` for a verbatim, non-registry hint (e.g. mouse).
    _SHORTCUT_HINTS = {
        "none": [
            ("canvas.select_mode", "Select mode"),
            ("routing.trace", "Connect / wire mode"),
            ("routing.direct_select", "Direct select (wire segments)"),
            ("canvas.escape", "Exit to select mode"),
            ("view.fit_all2", "Zoom to fit"),
            ("view.zoom_window", "Zoom window"),
            ("view.toggle_grid", "Toggle grid"),
            ("view.toggle_hover_names", "Toggle part names on hover"),
            ("draw.text", "Add text"),
            ("edit.undo", "Undo"),
            ("edit.settings", "Settings"),
            ("help.help", "Help"),
            ("overlay.toggle", "Hide hints"),
        ],
        "component": [
            (("edit.rotate_ccw", "edit.rotate_cw"), "Rotate CCW / CW 90°"),
            (("edit.fine_ccw", "edit.fine_cw"), "Fine rotate CCW / CW 15°"),
            (("edit.flip_h", "edit.flip_v"), "Flip horizontal / vertical"),
            ("edit.align_h", "Align horizontally"),
            ("edit.align_v", "Align vertically"),
            ("edit.group", "Group"),
            ("edit.bring_fwd", "Bring forward"),
            ("edit.copy", "Copy"),
            ("edit.delete", "Delete"),
            ("overlay.toggle", "Hide hints"),
        ],
        "wire": [
            (None, "Ctrl+click", "Add anchor on a segment"),
            (None, "Ctrl+Shift+click", "Delete anchor / arrow"),
            (None, "Ctrl+Alt+click", "Add arrow (at a free end: dot)"),
            (None, "Double-click", "Flip arrow"),
            (("edit.cycle_end_dot", "edit.cycle_end_dot_back"),
             "Cycle end dot / reverse"),
            ("edit.join_wires", "Join wires"),
            ("edit.bring_fwd", "Bring forward"),
            ("edit.send_bwd", "Send backward"),
            ("edit.copy", "Copy"),
            ("edit.delete", "Delete"),
            ("overlay.toggle", "Hide hints"),
        ],
        # While the Wiring tool is active, whatever is selected: these are
        # the keys of the gesture in progress. The take-back keys are read
        # by the view itself (CanvasView.event), not the registry.
        "wiring": [
            (None, "Click", "Place anchor / end on a port"),
            (None, "Double-click", "Finish with a free end"),
            (None, "Esc / Backspace", "Take back last anchor"),
            (None, "Shift+move", "Snap to the finer grid"),
            (None, "Ctrl+move", "Lock horizontal / vertical"),
            (None, "Right-click", "Drop the wire"),
            ("canvas.select_mode", "Back to Select tool"),
            ("overlay.toggle", "Hide hints"),
        ],
        "annotation": [
            (None, "Double-click", "Edit text"),
            (("edit.rotate_ccw", "edit.rotate_cw"), "Rotate CCW / CW 90°"),
            (("edit.fine_ccw", "edit.fine_cw"), "Fine rotate CCW / CW 15°"),
            (("edit.flip_h", "edit.flip_v"), "Flip horizontal / vertical"),
            ("edit.copy", "Copy"),
            ("edit.delete", "Delete"),
            ("overlay.toggle", "Hide hints"),
        ],
    }

    _SHORTCUT_CONTEXT_TITLES = {
        "none": "Shortcuts",
        "component": "Component selected",
        "wire": "Wire selected",
        "annotation": "Annotation selected",
        "wiring": "Wiring tool",
    }

    def _init_shortcut_overlay(self) -> None:
        """Arm the hint overlay. Each document builds its own over its view's
        viewport (document_tabs.py); this seeds the shared on/off state."""
        # Runtime visibility flag, seeded from the persisted default (set in
        # Settings → Appearance). The '?' hotkey / Help menu item toggle it for
        # the session; the default is re-applied when Settings are accepted.
        self._shortcut_overlay_on = bool(
            getattr(app_settings, "show_shortcut_overlay", False))
        act = getattr(self, "_shortcut_hints_act", None)
        if act is not None:
            act.setChecked(self._shortcut_overlay_on)
        self._update_shortcut_overlay()
        self._refresh_overlay_hint_label()

    def _shortcut_context(self) -> str:
        """Context: 'wiring' while the Wiring tool is on, else by selection:
        'none' | 'component' | 'wire' | 'annotation'."""
        from diagrammer.items.annotation_item import AnnotationItem
        from diagrammer.items.component_item import ComponentItem
        from diagrammer.items.connection_item import ConnectionItem
        from diagrammer.items.shape_item import LineItem, ShapeItem
        from diagrammer.items.svg_image_item import SvgImageItem

        if self._scene.mode == InteractionMode.CONNECT:
            return "wiring"
        sel = self._scene.selectedItems()
        if not sel:
            return "none"
        obj_types = (ComponentItem, ShapeItem, LineItem, SvgImageItem)
        if any(isinstance(i, obj_types) for i in sel):
            return "component"
        if any(isinstance(i, ConnectionItem) for i in sel):
            return "wire"
        if any(isinstance(i, AnnotationItem) for i in sel):
            return "annotation"
        return "component"

    def _shortcut_hint_rows(self, context: str):
        """Build ``[(keys, label), ...]`` for a context, resolving keys live.

        Each source entry is one of:
        - ``(action_id, label)`` — a single shortcut.
        - ``((action_id_a, action_id_b), label)`` — a pair of related
          shortcuts (e.g. CCW/CW) collapsed onto one row as ``"keyA / keyB"``.
        - ``(None, keys, label)`` — a verbatim hint (e.g. a mouse gesture);
          a ``"Mod+click"`` prefix is shown with the platform's modifier names.
        """
        rows = []
        for entry in self._SHORTCUT_HINTS.get(context, []):
            first = entry[0]
            if first is None:
                rows.append((" / ".join(_native_mouse_hint(part)
                                        for part in entry[1].split(" / ")),
                             entry[2]))
                continue
            if isinstance(first, tuple):
                parts = [get_shortcut(aid).display_text for aid in first]
                keys = " / ".join(p for p in parts if p)
            else:
                keys = get_shortcut(first).display_text
            if keys:
                rows.append((keys, entry[1]))
        return rows

    def _update_shortcut_overlay(self) -> None:
        """Refresh the overlay for the current selection + on/off state."""
        overlay = getattr(self, "_shortcut_overlay", None)
        if overlay is None:
            return
        if not getattr(self, "_shortcut_overlay_on", False):
            overlay.hide()
            return
        corner = getattr(app_settings, "shortcut_overlay_corner", "top-right")
        overlay.set_corner(corner)
        context = self._shortcut_context()
        title = self._SHORTCUT_CONTEXT_TITLES.get(context, "Shortcuts")
        rows = self._shortcut_hint_rows(context)
        overlay.set_rows(title, rows)
        if overlay.isHidden() and rows:
            overlay.show()

    def _toggle_shortcut_overlay(self) -> None:
        """'?' hotkey / Help menu: flip the overlay on or off for this session.

        This is a session-only toggle; the persistent default lives in
        Settings → Appearance ("Show shortcut hints overlay by default").
        """
        self._shortcut_overlay_on = not getattr(
            self, "_shortcut_overlay_on", False)
        act = getattr(self, "_shortcut_hints_act", None)
        if act is not None:
            act.setChecked(self._shortcut_overlay_on)
        self._update_shortcut_overlay()

    def _apply_shortcut_overlay_settings(self) -> None:
        """Re-sync the overlay to the persisted default (called on Settings OK)."""
        self._shortcut_overlay_on = bool(
            getattr(app_settings, "show_shortcut_overlay", False))
        act = getattr(self, "_shortcut_hints_act", None)
        if act is not None:
            act.setChecked(self._shortcut_overlay_on)
        self._update_shortcut_overlay()
        self._refresh_overlay_hint_label()

    def _refresh_overlay_hint_label(self) -> None:
        """Update the persistent 'X to toggle …' hint under the canvas so it
        always shows the current (possibly rebound) overlay toggle key."""
        from diagrammer.app import hint_text_color
        keys = get_shortcut("overlay.toggle").display_text or "?"
        for doc in self._documents():
            doc.hint_label.setText(f"{keys} to toggle keyboard shortcut overlay")
            doc.hint_label.setStyleSheet(
                f"color: {hint_text_color()}; font-size: 11px;")

    def _on_layers_changed(self) -> None:
        """Apply layer visibility/lock state to all scene items."""
        self._scene.apply_layer_state()
        self._refresh_layer_warning()

    def _on_layer_switched(self, layer_index: int) -> None:
        """Flash items on the newly selected layer."""
        self._scene.flash_layer(layer_index)

    def _after_layer_state_change(self) -> None:
        """Re-sync panel, items and warning after a layer flag changed."""
        self._layers_panel.refresh()
        self._scene.apply_layer_state()
        self._refresh_layer_warning()

    def _set_active_layer_state(self, *, visible=None, locked=None) -> None:
        """Push an undoable change to the active layer's visible/lock flag."""
        from diagrammer.commands.layer_command import SetLayerStateCommand
        lm = self._scene.layer_manager
        self._scene.undo_stack.push(SetLayerStateCommand(
            lm, lm.active_index, visible=visible, locked=locked,
            on_change=self._after_layer_state_change,
        ))

    def _toggle_active_layer_visible(self) -> None:
        self._set_active_layer_state(
            visible=not self._scene.layer_manager.active_layer.visible)

    def _toggle_active_layer_lock(self) -> None:
        self._set_active_layer_state(
            locked=not self._scene.layer_manager.active_layer.locked)

    def _hide_active_layer(self) -> None:
        self._set_active_layer_state(visible=False)

    def _show_active_layer(self) -> None:
        self._set_active_layer_state(visible=True)

    def _lock_active_layer(self) -> None:
        self._set_active_layer_state(locked=True)

    def _unlock_active_layer(self) -> None:
        self._set_active_layer_state(locked=False)

    def _refresh_layer_warning(self) -> None:
        """Keep a standing status-bar warning while a layer is hidden/locked.

        A hidden layer is indistinguishable from an empty canvas, and a
        locked one from a canvas that has stopped responding — which is how
        a stray keystroke gets read as data loss. Say so permanently rather
        than with a message that times out.
        """
        label = getattr(self, "_layer_warning_label", None)
        if label is None:
            return
        layers = self._scene.layer_manager.layers
        hidden = [lyr for lyr in layers if not lyr.visible]
        locked = [lyr for lyr in layers if lyr.locked]
        parts = []
        if hidden:
            parts.append(f"{len(hidden)} layer{'s' if len(hidden) != 1 else ''} hidden")
        if locked:
            parts.append(f"{len(locked)} locked")
        if not parts:
            label.setText("")
            return
        keys = get_shortcut("edit.toggle_layer_visible").display_text
        suffix = f" \u2014 {keys} to show" if hidden and keys else ""
        label.setText(f"\u26a0 {', '.join(parts)}{suffix}")

    def _toggle_zoom_window(self, enabled: bool) -> None:
        v = self._active_view()
        if v is self._view:
            self._view.zoom_window_mode = enabled
        elif hasattr(v, 'set_zoom_window_mode'):
            v.set_zoom_window_mode(enabled)
        self._tool_indicator.sync(self._view, self._scene)

    def _toggle_direct_select(self, enabled: bool) -> None:
        self._view.direct_select = enabled

    def _sync_direct_select_action(self) -> None:
        act = getattr(self, "_direct_select_act", None)
        if act is not None and act.isChecked() != self._view.direct_select:
            act.blockSignals(True)
            act.setChecked(self._view.direct_select)
            act.blockSignals(False)

    def _toggle_trace_mode(self, enabled: bool) -> None:
        if enabled:
            self._scene.mode = InteractionMode.CONNECT
            self._view.trace_routing = True
        else:
            self._scene.mode = InteractionMode.SELECT
            self._view.trace_routing = False

    def _toggle_snap_to_port(self, enabled: bool) -> None:
        app_settings.snap_to_port = enabled
        app_settings.save()

    def _toggle_snap_to_angle(self, enabled: bool) -> None:
        app_settings.snap_to_angle = enabled
        app_settings.save()
        for doc in self._documents():
            self._sync_angle_snap(doc.view)

    def _toggle_discrete_angle_routing(self, enabled: bool) -> None:
        from diagrammer.items.connection_item import ROUTE_ORTHO, ROUTE_ORTHO_45
        mode = ROUTE_ORTHO_45 if enabled else ROUTE_ORTHO
        for doc in self._documents():
            doc.scene.default_routing_mode = mode
        app_settings.default_routing_mode = mode
        app_settings.discrete_angle_routing = enabled
        app_settings.save()

    def _restore_from_settings(self) -> None:
        """Restore UI state from persisted settings on startup."""
        # Block signals on toggle actions to prevent their handlers from
        # firing (and calling app_settings.save()) during restoration.
        toggle_acts = [self._snap_grid_act, self._snap_port_act,
                       self._snap_angle_act, self._discrete_angle_act]
        for act in toggle_acts:
            act.blockSignals(True)

        # Snap to grid
        for doc in self._documents():
            doc.view.snap_enabled = app_settings.snap_to_grid
        self._snap_grid_act.setChecked(app_settings.snap_to_grid)

        # Snap to port
        self._snap_port_act.setChecked(app_settings.snap_to_port)

        # Snap to angle
        self._snap_angle_act.setChecked(app_settings.snap_to_angle)

        # Discrete angle routing
        self._discrete_angle_act.setChecked(app_settings.discrete_angle_routing)

        # Default routing mode (sync scenes with persisted setting)
        for doc in self._documents():
            doc.scene.default_routing_mode = app_settings.default_routing_mode

        for act in toggle_acts:
            act.blockSignals(False)

        # Library view mode
        self._library_panel._set_view_mode(app_settings.library_view_mode)
        if app_settings.library_view_mode == "grid":
            self._library_panel._grid_btn.setChecked(True)
            self._library_panel._tree_btn.setChecked(False)

        # Library visibility
        self._apply_library_visibility()

    # ------------------------------------------------------------ Selection

    def _select_all(self) -> None:
        from diagrammer.items.annotation_item import AnnotationItem
        from diagrammer.items.component_item import ComponentItem
        from diagrammer.items.connection_item import ConnectionItem
        from diagrammer.items.junction_item import JunctionItem
        from diagrammer.items.shape_item import LineItem, ShapeItem
        from diagrammer.items.svg_image_item import SvgImageItem
        for item in self._scene.items():
            if isinstance(item, (ComponentItem, ConnectionItem, JunctionItem, ShapeItem, LineItem, AnnotationItem, SvgImageItem)):
                if item.flags() & item.GraphicsItemFlag.ItemIsSelectable:
                    item.setSelected(True)

    # NOTE: _rotate_closed_polygons, _rotate_selected, _fine_rotate_selected,
    # _flip_selected, and _align_selected are provided by TransformMixin.
    # _delete_selected, _copy, _cut,
    # _try_paste_external_svg, and _paste are provided by ClipboardMixin.
    # _create_menus, _create_toolbar, _register_shortcut, and
    # _refresh_action_shortcuts are provided by MenuMixin.

    # ------------------------------------------------------- Z-ordering

    def _push_z_change(self, items_with_z, label: str) -> None:
        """Push a ``ChangeZOrderCommand`` so the bulk z-value rewrite
        from one z-order action is a single undoable unit."""
        from diagrammer.commands.layer_command import ChangeZOrderCommand
        if not items_with_z:
            return
        self._scene.undo_stack.push(ChangeZOrderCommand(items_with_z, label))

    def _bring_forward(self) -> None:
        """Move selected items one step forward in the stacking order (Ctrl+])."""
        selected = self._scene.selectedItems()
        if not selected:
            return
        selected_ids = set(id(i) for i in selected)
        states: list[tuple[object, float, float]] = []
        for item in selected:
            best_z = None
            for other in self._scene.items():
                if id(other) in selected_ids:
                    continue
                if other.zValue() > item.zValue():
                    if best_z is None or other.zValue() < best_z:
                        best_z = other.zValue()
            if best_z is not None:
                states.append((item, item.zValue(), best_z + 0.001))
        self._push_z_change(states, "Bring forward")

    def _send_backward(self) -> None:
        """Move selected items one step backward in the stacking order (Ctrl+[)."""
        selected = self._scene.selectedItems()
        if not selected:
            return
        selected_ids = set(id(i) for i in selected)
        states: list[tuple[object, float, float]] = []
        for item in selected:
            best_z = None
            for other in self._scene.items():
                if id(other) in selected_ids:
                    continue
                if other.zValue() < item.zValue():
                    if best_z is None or other.zValue() > best_z:
                        best_z = other.zValue()
            if best_z is not None:
                states.append((item, item.zValue(), best_z - 0.001))
        self._push_z_change(states, "Send backward")

    def _bring_to_front(self) -> None:
        """Move selected items to the top of the stacking order (Ctrl+Alt+])."""
        selected = self._scene.selectedItems()
        if not selected:
            return
        max_z = max(item.zValue() for item in self._scene.items()) if self._scene.items() else 0
        states: list[tuple[object, float, float]] = []
        for item in selected:
            max_z += 0.01
            states.append((item, item.zValue(), max_z))
        self._push_z_change(states, "Bring to front")

    def _send_to_back(self) -> None:
        """Move selected items to the bottom of the stacking order (Ctrl+Alt+[)."""
        selected = self._scene.selectedItems()
        if not selected:
            return
        min_z = min(item.zValue() for item in self._scene.items()) if self._scene.items() else 0
        states: list[tuple[object, float, float]] = []
        for item in selected:
            min_z -= 0.01
            states.append((item, item.zValue(), min_z))
        self._push_z_change(states, "Send to back")

    # ------------------------------------------------- Copy Selection as Image

    def _copy_selection_as_image(self) -> None:
        """Copy selected items (or entire scene) to clipboard as PDF + SVG + PNG."""
        from diagrammer.io import exporter as _exp

        scene = self._active_scene()
        ok = _exp.DiagramExporter.copy_selection_to_clipboard(scene)
        if ok:
            method = _exp.last_clipboard_method
            if method.startswith("native") or method.startswith("subprocess"):
                vectors = [
                    name for uti, name in (
                        (_exp._UTI_PDF, "PDF"), (_exp._UTI_SVG, "SVG"),
                    ) if uti in _exp.last_clipboard_flavors
                ]
                detail = f"as vector ({' + '.join(vectors)})" if vectors else "as vector"
            else:
                detail = "as image (PNG)"
            self.statusBar().showMessage(
                f"Copied to clipboard {detail}  [{method}]", 5000,
            )
        else:
            self.statusBar().showMessage("Nothing to copy", 3000)

    # ----------------------------------------------------------- Annotation tools

    def _on_annotation_tool(self, tool_id: str) -> None:
        """Handle click from the Annotations panel."""
        if tool_id == "text":
            self._add_annotation()
        elif tool_id == "arrow":
            self._add_arrow()
        elif tool_id in ("rectangle", "ellipse", "line"):
            self._add_shape(tool_id)

    def _add_arrow(self) -> None:
        """Add a line with a forward arrowhead, using saved defaults."""
        from diagrammer.commands.shape_command import AddShapeCommand
        from diagrammer.items.shape_item import ARROW_FORWARD, LineItem

        center = self._view.mapToScene(self._view.viewport().rect().center())
        snapped = self._view.snap(center)
        item = LineItem(start=QPointF(0, 0), end=QPointF(100, 0))
        item.arrow_style = ARROW_FORWARD
        item.stroke_color = app_settings.default_shape_stroke_color
        item.stroke_width = app_settings.default_shape_stroke_width
        item.dash_style = app_settings.default_shape_dash_style
        item.cap_style = app_settings.default_shape_cap_style
        item.arrow_type = app_settings.default_shape_arrow_type
        item.arrow_scale = app_settings.default_shape_arrow_scale
        item.arrow_extend = app_settings.default_shape_arrow_extend

        cmd = AddShapeCommand(self._scene, item, snapped)
        self._scene.undo_stack.push(cmd)

    # ----------------------------------------------------------- Shape drawing

    def _add_shape(self, shape_type: str) -> None:
        """Add a simple shape at the center of the current view."""
        from diagrammer.commands.shape_command import AddShapeCommand
        from diagrammer.items.shape_item import EllipseItem, LineItem, RectangleItem

        # Place shape at the center of the visible area
        center = self._view.mapToScene(
            self._view.viewport().rect().center()
        )
        snapped = self._view.snap(center)

        if shape_type == "rectangle":
            item = RectangleItem(width=100, height=60)
            item.corner_radius = app_settings.default_shape_corner_radius
        elif shape_type == "ellipse":
            item = EllipseItem(width=80, height=80)
        elif shape_type == "line":
            item = LineItem(start=QPointF(0, 0), end=QPointF(100, 0))
            item.cap_style = app_settings.default_shape_cap_style
        else:
            return

        # Apply saved shape defaults
        item.stroke_color = app_settings.default_shape_stroke_color
        item.stroke_width = app_settings.default_shape_stroke_width
        item.dash_style = app_settings.default_shape_dash_style
        if hasattr(item, 'fill_color'):
            item.fill_color = app_settings.default_shape_fill_color

        cmd = AddShapeCommand(self._scene, item, snapped)
        self._scene.undo_stack.push(cmd)

    def _add_annotation(self) -> None:
        """Add a text annotation at the center of the current view."""
        from diagrammer.items.annotation_item import AnnotationItem

        center = self._view.mapToScene(
            self._view.viewport().rect().center()
        )
        snapped = self._view.snap(center)

        item = AnnotationItem("Text")
        item.font_family = app_settings.default_annotation_font
        item.font_size = app_settings.default_annotation_size
        item.text_color = app_settings.default_annotation_color
        item.font_bold = app_settings.default_annotation_bold
        item.font_italic = app_settings.default_annotation_italic
        item.setPos(snapped)

        # Undoable add: push a command that adds/removes the item
        from PySide6.QtGui import QUndoCommand

        class AddAnnotationCommand(QUndoCommand):
            def __init__(self, scene, annotation):
                super().__init__("Add text annotation")
                self._scene = scene
                self._item = annotation
                self._first = True

            def redo(self):
                if self._first:
                    self._first = False
                    return  # item added manually below
                self._scene.addItem(self._item)

            def undo(self):
                self._scene.removeItem(self._item)

        cmd = AddAnnotationCommand(self._scene, item)
        self._scene.addItem(item)
        self._scene.assign_active_layer(item)
        self._scene.undo_stack.push(cmd)

        self._scene.clearSelection()
        item.setSelected(True)
        item.start_editing()

    # --------------------------------------------------------- File operations

    def _restore_session(self) -> None:
        """Restore the last session — tries autosave first, then last opened file."""
        from diagrammer.io.serializer import DiagramSerializer
        auto_save = Path.home() / ".diagrammer" / "_autosave.dgm"

        restore_path = None
        if auto_save.exists():
            restore_path = str(auto_save)
        elif app_settings.last_opened_file and Path(app_settings.last_opened_file).exists():
            restore_path = app_settings.last_opened_file

        if restore_path:
            existing = (self._find_document(restore_path)
                        if restore_path != str(auto_save) else None)
            if existing is not None:
                self._tab_widget.setCurrentWidget(existing.container)
                return
            doc, _created = self._document_for_load()
            fallback_keys = DiagramSerializer.load(doc.scene, restore_path, library=self._library)
            self._warn_embedded_components(fallback_keys)
            self._sync_panels_to_document()
            doc.scene.apply_layer_state()
            # If restoring from autosave, don't set _current_file (it's unsaved)
            if restore_path != str(auto_save):
                self._current_file = restore_path
            self._update_title()
        else:
            from PySide6.QtWidgets import QMessageBox
            QMessageBox.information(self, "No Previous Session",
                                   "No previous session file found.")

    def _save_dock_state(self) -> None:
        """Persist window geometry and dock layout to QSettings."""
        from PySide6.QtCore import QSettings
        settings = QSettings()
        settings.setValue("mainwindow/geometry", self.saveGeometry())
        settings.setValue("mainwindow/state", self.saveState())

    def _restore_dock_state(self) -> None:
        """Restore window geometry and dock layout from QSettings."""
        from PySide6.QtCore import QSettings
        settings = QSettings()
        geom = settings.value("mainwindow/geometry")
        if geom is not None:
            self.restoreGeometry(geom)
        state = settings.value("mainwindow/state")
        if state is not None:
            self.restoreState(state)

    def closeEvent(self, event) -> None:
        """Prompt for unsaved changes, then auto-save session state and dock layout.

        Every open diagram is offered for saving; the autosave (Restore
        Previous Session) still holds the active one only.
        """
        if not self._confirm_close_all():
            event.ignore()
            return
        try:
            self._save_dock_state()
            from diagrammer.io.serializer import DiagramSerializer
            auto_save_path = Path.home() / ".diagrammer" / "_autosave.dgm"
            auto_save_path.parent.mkdir(parents=True, exist_ok=True)
            DiagramSerializer.save(self._scene, str(auto_save_path))
            app_settings.last_opened_file = self._current_file or ""
            app_settings.save()
        except Exception:
            logger.debug("Failed to autosave on close", exc_info=True)
        super().closeEvent(event)

    def _show_help(self) -> None:
        from diagrammer.panels.help_window import HelpWindow
        HelpWindow.show_help(self)

    def start_tour(self, force: bool = False) -> None:
        """The first-launch coach marks (panels/coachmarks.py).

        Called by ``__main__`` after the window is shown, so tests that
        build a MainWindow never see it. Without *force* it runs only until
        it has been seen or skipped once; Help ▸ Show Tour forces it.
        """
        from diagrammer.panels.settings_dialog import app_settings
        if not force and not app_settings.show_coach_marks:
            return
        old = getattr(self, "_coach", None)
        if old is not None:
            old.stop()
        from diagrammer.panels.coachmarks import MARKS, CoachSeries

        def _seen() -> None:
            if app_settings.show_coach_marks:
                app_settings.show_coach_marks = False
                app_settings.save()

        self._coach = CoachSeries(self, MARKS, _seen)
        self._coach.start()

    def _show_tutorial(self) -> None:
        from diagrammer.panels.help_window import HelpWindow
        HelpWindow.show_tutorial(self)

    def _show_connect_claude(self) -> None:
        from diagrammer.panels.connect_claude_dialog import ConnectClaudeDialog
        ConnectClaudeDialog(self).exec()

    def _show_about(self) -> None:
        import sys

        import PySide6
        from PySide6.QtCore import qVersion
        from PySide6.QtWidgets import QMessageBox

        from diagrammer import __version__

        py = ".".join(str(p) for p in sys.version_info[:3])
        text = (
            f"<h3>Diagrammer {__version__}</h3>"
            "<p>A tool for building diagrams, including flowcharts, "
            "circuits, and more.</p>"
            f"<p><small>PySide6 {PySide6.__version__} &middot; "
            f"Qt {qVersion()} &middot; Python {py}</small></p>"
            "<p><small>&copy; J Aumentado &middot; "
            "<a href='https://github.com/w00ber/Diagrammer'>"
            "github.com/w00ber/Diagrammer</a></small></p>"
        )
        QMessageBox.about(self, "About Diagrammer", text)

    def _last_dir(self) -> str:
        """Return the last used directory for file dialogs."""
        d = app_settings.last_directory
        if d and Path(d).is_dir():
            return d
        return ""

    def _track_file(self, path: str) -> None:
        """Record a file as recently used and update the last directory."""
        app_settings.last_directory = str(Path(path).parent)
        # Add to recent files (most recent first, deduplicated, max 10)
        recent = app_settings.recent_files
        abs_path = str(Path(path).resolve())
        recent = [f for f in recent if f != abs_path]
        recent.insert(0, abs_path)
        app_settings.recent_files = recent[:10]
        app_settings.save()
        self._rebuild_recent_menu()

    def _rebuild_recent_menu(self) -> None:
        """Populate the Recent Files submenu."""
        self._recent_menu.clear()
        for path in app_settings.recent_files:
            name = Path(path).name
            act = self._recent_menu.addAction(name)
            act.setToolTip(path)
            act.triggered.connect(lambda checked=False, p=path: self._open_file(p))
        if not app_settings.recent_files:
            act = self._recent_menu.addAction("(No recent files)")
            act.setEnabled(False)
        else:
            self._recent_menu.addSeparator()
            clear_act = self._recent_menu.addAction("Clear Recent Files")
            clear_act.triggered.connect(self._clear_recent_files)

    def _clear_recent_files(self) -> None:
        app_settings.recent_files = []
        app_settings.save()
        self._rebuild_recent_menu()

    def _open_file(self, path: str) -> None:
        """Open a specific .dgm file (used by recent files and file_open)."""
        if not Path(path).exists():
            app_settings.recent_files = [f for f in app_settings.recent_files if f != path]
            app_settings.save()
            self._rebuild_recent_menu()
            return
        existing = self._find_document(path)
        if existing is not None:
            # Already open: show it rather than load a second, diverging copy.
            self._tab_widget.setCurrentWidget(existing.container)
            self._track_file(path)
            return
        from diagrammer.io.serializer import DiagramSerializer
        doc, created = self._document_for_load()
        try:
            fallback_keys = DiagramSerializer.load(doc.scene, path, library=self._library)
        except Exception as exc:
            self._discard_failed_load(doc, created)
            from PySide6.QtWidgets import QMessageBox
            QMessageBox.critical(self, "Open Diagram",
                                 f"Failed to open {Path(path).name}:\n\n{exc}")
            return
        self._warn_embedded_components(fallback_keys)
        self._sync_panels_to_document()
        doc.scene.apply_layer_state()
        self._current_file = path
        self._track_file(path)

    def _warn_embedded_components(self, fallback_keys: list[str]) -> None:
        """Show a warning if any components were loaded from embedded data."""
        if not fallback_keys:
            return
        from PySide6.QtWidgets import QMessageBox
        # Deduplicate while preserving order
        seen: set[str] = set()
        unique: list[str] = []
        for k in fallback_keys:
            if k not in seen:
                seen.add(k)
                unique.append(k)
        keys_text = "\n".join(f"  \u2022 {k}" for k in unique)
        QMessageBox.warning(
            self,
            "Missing Library Components",
            f"The following components were not found in the current "
            f"library and were reconstructed from embedded data:\n\n"
            f"{keys_text}\n\n"
            f"These components will not receive library updates.",
        )

    def _file_new(self) -> None:
        """A new Untitled diagram in its own tab; nothing open is disturbed."""
        self._new_document()

    def _file_new_in_mode(self, profile) -> None:
        """File ▸ New in Mode ▸ …: a new diagram in *profile*, which File ▸
        New then remembers."""
        app_settings.new_document_profile = {
            "mode": profile.mode, "presentation": profile.presentation}
        app_settings.save()
        self._new_document(profile=profile)

    def _build_new_in_mode_menu(self) -> None:
        """One entry per mode and presentation ("Circuits · Paper"), the
        one File ▸ New would use checked."""
        from PySide6.QtGui import QAction

        from diagrammer.modes.profile import (
            DocumentProfile,
            label,
            selectable_modes,
        )
        menu = self._new_in_mode_menu
        menu.clear()
        current = self._new_document_profile()
        for mode in selectable_modes():
            for pres in mode.presentations or ():
                prof = DocumentProfile(mode=mode.id, presentation=pres.id)
                text = (mode.name if len(mode.presentations) == 1
                        else f"{mode.name} \u00b7 {pres.name}")
                act = QAction(text, menu, checkable=True)
                act.setChecked(label(prof) == label(current))
                act.triggered.connect(
                    lambda _c=False, p=prof: self._file_new_in_mode(p))
                menu.addAction(act)

    def _file_open(self) -> None:
        from PySide6.QtWidgets import QFileDialog
        path, _ = QFileDialog.getOpenFileName(
            self, "Open Diagram", self._last_dir(),
            "Diagrammer Files (*.dgm);;All Files (*)"
        )
        if path:
            self._open_file(path)

    def _file_open_example(self) -> None:
        """Show the Examples dialog and load the chosen example as Untitled."""
        from diagrammer.panels.examples_dialog import ExamplesDialog
        dlg = ExamplesDialog(self._library, self)
        if dlg.exec() != dlg.DialogCode.Accepted:
            return
        path = dlg.selected_path
        if path is None:
            return
        from diagrammer.io.serializer import DiagramSerializer
        doc, created = self._document_for_load()
        try:
            fallback_keys = DiagramSerializer.load(doc.scene, str(path), library=self._library)
        except Exception as exc:
            self._discard_failed_load(doc, created)
            from PySide6.QtWidgets import QMessageBox
            QMessageBox.critical(self, "Open Example", f"Failed to open example:\n\n{exc}")
            return
        self._warn_embedded_components(fallback_keys)
        self._sync_panels_to_document()
        doc.scene.apply_layer_state()
        # Open as untitled — Save will become Save As, protecting the bundled file.
        self._current_file = None
        # Mark scene as dirty so the user is prompted to save before discarding.
        # (load() leaves the undo stack clean, but the example is unsaved work
        # from the user's perspective the moment they pick it.)
        # We deliberately do NOT call _track_file — examples shouldn't pollute
        # the Recent Files list.

    def _file_save(self) -> None:
        if self._current_file:
            from diagrammer.io.serializer import DiagramSerializer
            DiagramSerializer.save(self._scene, self._current_file)
            self._scene.undo_stack.setClean()
            self._track_file(self._current_file)
        else:
            self._file_save_as()

    def _file_save_as(self) -> None:
        from PySide6.QtWidgets import QFileDialog
        path, _ = QFileDialog.getSaveFileName(
            self, "Save Diagram", self._last_dir(),
            "Diagrammer Files (*.dgm);;All Files (*)"
        )
        if path:
            if not path.endswith(".dgm"):
                path += ".dgm"
            from diagrammer.io.serializer import DiagramSerializer
            DiagramSerializer.save(self._scene, path)
            self._scene.undo_stack.setClean()
            self._current_file = path
            self._track_file(path)

    def _check_unsaved_changes(self) -> bool:
        """Check the active diagram for unsaved changes and prompt the user.

        Returns True if it's OK to proceed (saved, discarded, or no changes).
        Returns False if the user cancelled.
        """
        if self._scene.undo_stack.isClean():
            return True
        # Also treat an empty scene as clean
        if not self._scene.items():
            return True
        from PySide6.QtWidgets import QMessageBox
        name = Path(self._current_file).name if self._current_file else "Untitled"
        reply = QMessageBox.warning(
            self,
            "Unsaved Changes",
            f'"{name}" has unsaved changes.\n\nDo you want to save before continuing?',
            QMessageBox.StandardButton.Save
            | QMessageBox.StandardButton.Discard
            | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Save,
        )
        if reply == QMessageBox.StandardButton.Save:
            self._file_save()
            # If user cancelled the Save As dialog, the stack is still dirty
            return self._scene.undo_stack.isClean()
        if reply == QMessageBox.StandardButton.Discard:
            return True
        return False  # Cancel

    def _export_svg(self) -> None:
        from PySide6.QtWidgets import QFileDialog
        path, _ = QFileDialog.getSaveFileName(
            self, "Export SVG", self._last_dir(), "SVG Files (*.svg);;All Files (*)"
        )
        if path:
            from diagrammer.io.exporter import DiagramExporter
            DiagramExporter.export_svg(self._active_scene(), path)
            app_settings.last_directory = str(Path(path).parent)
            app_settings.save()

    def _export_png(self) -> None:
        from PySide6.QtWidgets import QFileDialog
        path, _ = QFileDialog.getSaveFileName(
            self, "Export PNG", self._last_dir(), "PNG Files (*.png);;All Files (*)"
        )
        if path:
            from diagrammer.io.exporter import DiagramExporter
            DiagramExporter.export_png(self._active_scene(), path)
            app_settings.last_directory = str(Path(path).parent)
            app_settings.save()

    def _export_pdf(self) -> None:
        from PySide6.QtWidgets import QFileDialog
        path, _ = QFileDialog.getSaveFileName(
            self, "Export PDF", self._last_dir(), "PDF Files (*.pdf);;All Files (*)"
        )
        if path:
            from diagrammer.io.exporter import DiagramExporter
            DiagramExporter.export_pdf(self._active_scene(), path)
            app_settings.last_directory = str(Path(path).parent)
            app_settings.save()

    def _import_svg_image(self) -> None:
        """Import an arbitrary SVG file as a resizable image on the canvas."""
        from PySide6.QtWidgets import QFileDialog
        path, _ = QFileDialog.getOpenFileName(
            self, "Import SVG Image", self._last_dir(),
            "SVG Files (*.svg);;All Files (*)",
        )
        if not path:
            return
        svg_data = Path(path).read_bytes()
        if not svg_data:
            return
        from diagrammer.commands.shape_command import AddShapeCommand
        from diagrammer.items.svg_image_item import SvgImageItem
        item = SvgImageItem(svg_data)
        # Place at center of current view
        view = self._view
        center = view.mapToScene(view.viewport().rect().center())
        cmd = AddShapeCommand(self._scene, item, center)
        self._scene.undo_stack.push(cmd)
        # Select the newly placed item
        self._scene.clearSelection()
        item.setSelected(True)
        app_settings.last_directory = str(Path(path).parent)
        app_settings.save()
        self.statusBar().showMessage(f"Imported SVG: {Path(path).name}", 5000)

    def _create_component_from_selection(self) -> None:
        """Export selected items as a reusable component in the library.

        The user picks one of two formats:

        * **Flattened SVG** — bakes the current geometry into a single static
          SVG. Smallest, most portable, and renders identically anywhere; but
          stretchable sub-components lose their stretchability and the
          placement is a single opaque item that can't be ungrouped.

        * **Structural compound (.dgmcomp + preview .svg)** — writes a JSON
          manifest of the sub-items alongside a preview SVG. Stretchable
          sub-components stay stretchable, individual styles round-trip,
          and the placement can be ungrouped to edit pieces. Requires the
          original sub-components' library entries to be present on the
          machine where the file is opened.
        """
        from PySide6.QtWidgets import (
            QDialog,
            QDialogButtonBox,
            QFileDialog,
            QInputDialog,
            QLabel,
            QMessageBox,
            QRadioButton,
            QVBoxLayout,
        )

        selected = self._scene.selectedItems()
        if not selected:
            QMessageBox.information(self, "No Selection",
                                   "Select components and connections first.")
            return

        # Ask for component name
        name, ok = QInputDialog.getText(self, "Create Component",
                                        "Component name:")
        if not ok or not name.strip():
            return
        name = name.strip()

        # Ask which format to save in
        fmt_dlg = QDialog(self)
        fmt_dlg.setWindowTitle("Save Compound — Choose Format")
        fmt_layout = QVBoxLayout(fmt_dlg)
        intro = QLabel(
            "Save '<b>{n}</b>' as:".format(n=name))
        intro.setTextFormat(Qt.TextFormat.RichText)
        fmt_layout.addWidget(intro)

        rb_compound = QRadioButton("Structural compound (.dgmcomp + preview .svg)")
        rb_compound.setChecked(True)
        fmt_layout.addWidget(rb_compound)
        compound_caveats = QLabel(
            "  • Stretchable sub-components stay stretchable.\n"
            "  • Per-instance styles round-trip exactly.\n"
            "  • Placement can be ungrouped to edit individual pieces.\n"
            "  • Requires the original sub-component libraries on any\n"
            "    machine where the file is opened."
        )
        from diagrammer.app import hint_text_color as _htc
        compound_caveats.setStyleSheet(
            f"color: {_htc()}; margin-left: 18px;")
        fmt_layout.addWidget(compound_caveats)

        rb_svg = QRadioButton("Flattened SVG (single static file)")
        fmt_layout.addWidget(rb_svg)
        svg_caveats = QLabel(
            "  • Self-contained, smallest, most portable.\n"
            "  • Renders identically anywhere.\n"
            "  • Sub-components lose their stretchability.\n"
            "  • Placement is a single opaque item — cannot be ungrouped\n"
            "    or edited piece-by-piece."
        )
        svg_caveats.setStyleSheet(f"color: {_htc()}; margin-left: 18px;")
        fmt_layout.addWidget(svg_caveats)

        btns = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        btns.accepted.connect(fmt_dlg.accept)
        btns.rejected.connect(fmt_dlg.reject)
        fmt_layout.addWidget(btns)

        if fmt_dlg.exec() != QDialog.DialogCode.Accepted:
            return
        write_manifest = rb_compound.isChecked()

        # Default save location: a writable user directory, NOT the builtin
        # components folder. On macOS the package is shipped inside a signed
        # .app bundle, so its components/ subdir lives under
        # Foo.app/Contents/Resources/... which is read-only — opening the
        # save dialog there causes "New Folder" to silently fail and the
        # save panel treats the .app as an opaque package, blocking outward
        # navigation. Use the user's home library dir instead.
        comp_dir = Path(app_settings.last_directory) if app_settings.last_directory else Path()
        if not comp_dir.is_dir():
            comp_dir = Path.home() / ".diagrammer" / "components"
            comp_dir.mkdir(parents=True, exist_ok=True)

        path, _ = QFileDialog.getSaveFileName(
            self, "Save Component", str(comp_dir / f"{name}.svg"),
            "SVG Files (*.svg);;All Files (*)"
        )
        if not path:
            return
        if not path.endswith(".svg"):
            path += ".svg"

        from diagrammer.io.compound_export import export_compound_component
        from diagrammer.io.compound_manifest import save_compound_manifest
        # Both formats need the preview SVG (the library scans .svg files
        # and the panel uses it for the thumbnail). The structural manifest
        # is the optional sidecar that triggers the manifest-based drop
        # path; without it, drops fall back to placing the static SVG.
        success = export_compound_component(
            self._scene, selected, Path(path), name
        )
        if success and write_manifest:
            manifest_path = Path(path).with_suffix(".dgmcomp")
            save_compound_manifest(self._scene, selected, manifest_path, name)
        elif success and not write_manifest:
            # User explicitly chose flat SVG. If a stale manifest from a
            # previous save exists at this path, remove it so the drop
            # handler doesn't keep using the old structural version.
            stale = Path(path).with_suffix(".dgmcomp")
            if stale.exists():
                try:
                    stale.unlink()
                except OSError:
                    pass
        if success:
            parent_dir = Path(path).parent
            app_settings.last_directory = str(parent_dir)
            # The compound has been written to disk regardless of what
            # follows. Now decide whether to surface it in the Library
            # panel — by registering the parent folder as a library path
            # (if it isn't already), or by enabling an existing-but-off
            # custom path that already covers it.
            if app_settings.auto_add_saved_compounds:
                if self._is_under_builtin(parent_dir):
                    pass  # already visible via the built-in scan
                else:
                    entry = self._find_custom_library_entry(parent_dir)
                    if entry is None:
                        self._offer_register_library_path(parent_dir)
                    elif not entry.get("enabled", True):
                        self._offer_enable_existing_path(entry)
            app_settings.save()
            # Hot-load the newly written SVG so it appears immediately
            # without a full library rebuild.
            self._library.add_file(Path(path))
            self._library_panel._refresh_views()
            QMessageBox.information(self, "Component Created",
                                   f"'{name}' saved to:\n{path}")
        else:
            QMessageBox.warning(self, "Export Failed",
                                "Could not create component from selection.")
