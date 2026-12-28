"""Menu and toolbar construction mixin for MainWindow."""

from __future__ import annotations

import logging

from PySide6.QtCore import Qt
from PySide6.QtGui import QAction, QActionGroup, QKeySequence
from PySide6.QtWidgets import (
    QDoubleSpinBox,
    QLabel,
    QPushButton,
    QToolBar,
)

from diagrammer.canvas.grid import DEFAULT_GRID_SPACING
from diagrammer.canvas.scene import InteractionMode
from diagrammer.panels.settings_dialog import app_settings
from diagrammer.shortcuts import get as get_shortcut

logger = logging.getLogger(__name__)


class MenuMixin:
    """Mixin that builds menus and the toolbar for the main window.

    Expects the host class to expose ``_scene``, ``_view``,
    ``_shortcut_actions``, and the various slot methods wired up here.
    """

    # ------------------------------------------------------------------ Menus

    def _create_menus(self) -> None:
        menu_bar = self.menuBar()

        # ---- File ----
        file_menu = menu_bar.addMenu("&File")

        new_act = QAction("&New", self)
        self._register_shortcut(new_act, "file.new")
        new_act.triggered.connect(self._file_new)
        file_menu.addAction(new_act)

        # New in a chosen mode and presentation (modes phase 1). Plain New
        # uses the last one picked; this picks explicitly.
        self._new_in_mode_menu = file_menu.addMenu("New &in Mode")
        self._new_in_mode_menu.aboutToShow.connect(self._build_new_in_mode_menu)
        self._build_new_in_mode_menu()

        open_act = QAction("&Open...", self)
        self._register_shortcut(open_act, "file.open")
        open_act.triggered.connect(self._file_open)
        file_menu.addAction(open_act)

        examples_act = QAction("E&xamples...", self)
        examples_act.triggered.connect(self._file_open_example)
        file_menu.addAction(examples_act)

        save_act = QAction("&Save", self)
        self._register_shortcut(save_act, "file.save")
        save_act.triggered.connect(self._file_save)
        file_menu.addAction(save_act)

        save_as_act = QAction("Save &As...", self)
        self._register_shortcut(save_as_act, "file.save_as")
        save_as_act.triggered.connect(self._file_save_as)
        file_menu.addAction(save_as_act)

        file_menu.addSeparator()

        export_svg_act = QAction("Export as SV&G...", self)
        export_svg_act.triggered.connect(self._export_svg)
        file_menu.addAction(export_svg_act)

        export_png_act = QAction("Export as &PNG...", self)
        export_png_act.triggered.connect(self._export_png)
        file_menu.addAction(export_png_act)

        export_pdf_act = QAction("Export as P&DF...", self)
        export_pdf_act.triggered.connect(self._export_pdf)
        file_menu.addAction(export_pdf_act)

        file_menu.addSeparator()

        import_svg_act = QAction("&Import SVG Image...", self)
        import_svg_act.triggered.connect(self._import_svg_image)
        file_menu.addAction(import_svg_act)

        import_lib_act = QAction("Import &Library...", self)
        import_lib_act.setStatusTip(
            "Install a library bundle (a .zip of parts and, for a new mode, "
            "its manifest) and check it")
        import_lib_act.triggered.connect(self._import_library)
        file_menu.addAction(import_lib_act)

        file_menu.addSeparator()

        create_comp_act = QAction("Create &Component from Selection...", self)
        create_comp_act.triggered.connect(self._create_component_from_selection)
        file_menu.addAction(create_comp_act)

        refresh_lib_act = QAction("Re&fresh Libraries", self)
        self._register_shortcut(refresh_lib_act, "file.refresh_libraries")
        refresh_lib_act.triggered.connect(self._refresh_libraries)
        file_menu.addAction(refresh_lib_act)

        file_menu.addSeparator()

        restore_act = QAction("&Restore Previous Session", self)
        restore_act.triggered.connect(self._restore_session)
        file_menu.addAction(restore_act)

        file_menu.addSeparator()

        self._recent_menu = file_menu.addMenu("Recent &Files")
        self._rebuild_recent_menu()

        file_menu.addSeparator()

        quit_act = QAction("&Quit", self)
        quit_act.setMenuRole(QAction.MenuRole.QuitRole)
        self._register_shortcut(quit_act, "file.quit")
        quit_act.triggered.connect(self.close)
        file_menu.addAction(quit_act)

        # ---- Edit ----
        edit_menu = menu_bar.addMenu("&Edit")

        # From the undo group, so Undo/Redo follow whichever diagram tab is
        # active (document_tabs.py).
        undo_act = self._undo_group.createUndoAction(self, "&Undo")
        self._register_shortcut(undo_act, "edit.undo")
        edit_menu.addAction(undo_act)

        redo_act = self._undo_group.createRedoAction(self, "&Redo")
        self._register_shortcut(redo_act, "edit.redo")
        edit_menu.addAction(redo_act)

        edit_menu.addSeparator()

        cut_act = QAction("Cu&t", self)
        self._register_shortcut(cut_act, "edit.cut")
        cut_act.triggered.connect(self._cut)
        edit_menu.addAction(cut_act)

        copy_act = QAction("&Copy", self)
        self._register_shortcut(copy_act, "edit.copy")
        copy_act.triggered.connect(self._copy)
        edit_menu.addAction(copy_act)

        paste_act = QAction("&Paste", self)
        self._register_shortcut(paste_act, "edit.paste")
        paste_act.triggered.connect(self._paste)
        edit_menu.addAction(paste_act)

        copy_image_act = QAction("Copy Selection as &Image", self)
        self._register_shortcut(copy_image_act, "edit.copy_as_image")
        copy_image_act.triggered.connect(self._copy_selection_as_image)
        edit_menu.addAction(copy_image_act)

        edit_menu.addSeparator()

        select_all_act = QAction("Select &All", self)
        self._register_shortcut(select_all_act, "edit.select_all")
        select_all_act.triggered.connect(self._select_all)
        edit_menu.addAction(select_all_act)

        delete_act = QAction("&Delete", self)
        self._register_shortcut(
            delete_act, "edit.delete",
            extra=[QKeySequence(Qt.Key.Key_Backspace)],
        )
        delete_act.triggered.connect(self._delete_selected)
        edit_menu.addAction(delete_act)

        edit_menu.addSeparator()

        # -- Rotation (90°, hovered port or center) --
        rotate_ccw_act = QAction("Rotate CCW (&90\u00b0)", self)
        self._register_shortcut(rotate_ccw_act, "edit.rotate_ccw")
        rotate_ccw_act.triggered.connect(lambda: self._rotate_selected(-90))
        edit_menu.addAction(rotate_ccw_act)

        rotate_cw_act = QAction("Rotate CW (9&0\u00b0)", self)
        self._register_shortcut(rotate_cw_act, "edit.rotate_cw")
        rotate_cw_act.triggered.connect(lambda: self._rotate_selected(90))
        edit_menu.addAction(rotate_cw_act)

        # -- Fine rotation (15°, hovered port or center) --
        fine_cw_act = QAction("Fine Rotate C&W (15\u00b0)", self)
        self._register_shortcut(fine_cw_act, "edit.fine_cw")
        fine_cw_act.triggered.connect(lambda: self._fine_rotate_selected(15))
        edit_menu.addAction(fine_cw_act)

        fine_ccw_act = QAction("Fine Rotate CC&W (15\u00b0)", self)
        self._register_shortcut(fine_ccw_act, "edit.fine_ccw")
        fine_ccw_act.triggered.connect(lambda: self._fine_rotate_selected(-15))
        edit_menu.addAction(fine_ccw_act)

        # -- Flip --
        flip_h_act = QAction("Flip &Horizontal", self)
        self._register_shortcut(flip_h_act, "edit.flip_h")
        flip_h_act.triggered.connect(lambda: self._flip_selected(horizontal=True))
        edit_menu.addAction(flip_h_act)

        flip_v_act = QAction("Flip &Vertical", self)
        self._register_shortcut(flip_v_act, "edit.flip_v")
        flip_v_act.triggered.connect(lambda: self._flip_selected(horizontal=False))
        edit_menu.addAction(flip_v_act)

        edit_menu.addSeparator()

        edit_menu.addSeparator()

        # -- Alignment --
        align_h_act = QAction("Align Hori&zontally", self)
        self._register_shortcut(align_h_act, "edit.align_h")
        align_h_act.triggered.connect(lambda: self._align_selected("horizontal"))
        edit_menu.addAction(align_h_act)

        align_v_act = QAction("Align Vert&ically", self)
        self._register_shortcut(align_v_act, "edit.align_v")
        align_v_act.triggered.connect(lambda: self._align_selected("vertical"))
        edit_menu.addAction(align_v_act)

        edit_menu.addSeparator()

        toggle_vis_act = QAction("Show / &Hide Active Layer", self)
        self._register_shortcut(toggle_vis_act, "edit.toggle_layer_visible")
        toggle_vis_act.triggered.connect(self._toggle_active_layer_visible)
        edit_menu.addAction(toggle_vis_act)

        toggle_lock_act = QAction("&Lock / Unlock Active Layer", self)
        self._register_shortcut(toggle_lock_act, "edit.toggle_layer_lock")
        toggle_lock_act.triggered.connect(self._toggle_active_layer_lock)
        edit_menu.addAction(toggle_lock_act)

        edit_menu.addSeparator()

        bring_fwd_act = QAction("Bring For&ward", self)
        self._register_shortcut(bring_fwd_act, "edit.bring_fwd")
        bring_fwd_act.triggered.connect(self._bring_forward)
        edit_menu.addAction(bring_fwd_act)

        send_bwd_act = QAction("Send Back&ward", self)
        self._register_shortcut(send_bwd_act, "edit.send_bwd")
        send_bwd_act.triggered.connect(self._send_backward)
        edit_menu.addAction(send_bwd_act)

        bring_front_act = QAction("Bring to &Front", self)
        self._register_shortcut(bring_front_act, "edit.bring_front")
        bring_front_act.triggered.connect(self._bring_to_front)
        edit_menu.addAction(bring_front_act)

        send_back_act = QAction("Send to &Back", self)
        self._register_shortcut(send_back_act, "edit.send_back")
        send_back_act.triggered.connect(self._send_to_back)
        edit_menu.addAction(send_back_act)

        edit_menu.addSeparator()

        group_act = QAction("&Group", self)
        self._register_shortcut(group_act, "edit.group")
        group_act.triggered.connect(self._group_selected)
        edit_menu.addAction(group_act)

        ungroup_act = QAction("U&ngroup", self)
        self._register_shortcut(ungroup_act, "edit.ungroup")
        ungroup_act.triggered.connect(self._ungroup_selected)
        edit_menu.addAction(ungroup_act)

        join_wires_act = QAction("&Join Wires", self)
        self._register_shortcut(join_wires_act, "edit.join_wires")
        join_wires_act.triggered.connect(self._join_wires)
        edit_menu.addAction(join_wires_act)

        end_dot_act = QAction("Cycle End Dot", self)
        self._register_shortcut(end_dot_act, "edit.cycle_end_dot")
        end_dot_act.triggered.connect(lambda: self._cycle_end_dots(1))
        edit_menu.addAction(end_dot_act)

        end_dot_back_act = QAction("Cycle End Dot (Reverse)", self)
        self._register_shortcut(end_dot_back_act, "edit.cycle_end_dot_back")
        end_dot_back_act.triggered.connect(lambda: self._cycle_end_dots(-1))
        edit_menu.addAction(end_dot_back_act)

        edit_menu.addSeparator()

        settings_act = QAction("Se&ttings\u2026", self)
        # Claim the macOS Preferences slot explicitly. Left to Qt's text
        # heuristic, any later action whose text mentions "settings" (the
        # Help menu's "Settings" chapter) takes the slot -- and Cmd+, with it.
        settings_act.setMenuRole(QAction.MenuRole.PreferencesRole)
        self._register_shortcut(settings_act, "edit.settings")
        settings_act.triggered.connect(self._open_settings)
        edit_menu.addAction(settings_act)

        # ---- View ----
        view_menu = menu_bar.addMenu("&View")

        zoom_in_act = QAction("Zoom &In", self)
        self._register_shortcut(zoom_in_act, "view.zoom_in")
        zoom_in_act.triggered.connect(lambda: self._zoom_active_view(1.25))
        view_menu.addAction(zoom_in_act)

        zoom_out_act = QAction("Zoom &Out", self)
        self._register_shortcut(zoom_out_act, "view.zoom_out")
        zoom_out_act.triggered.connect(lambda: self._zoom_active_view(0.8))
        view_menu.addAction(zoom_out_act)

        fit_act = QAction("Zoom &All / Fit", self)
        self._register_shortcut(fit_act, "view.fit_all", "view.fit_all2")
        fit_act.triggered.connect(self._fit_active_view)
        view_menu.addAction(fit_act)

        view_menu.addSeparator()

        toggle_grid_act = QAction("Show &Grid", self)
        toggle_grid_act.setCheckable(True)
        toggle_grid_act.setChecked(True)
        self._register_shortcut(toggle_grid_act, "view.toggle_grid")
        toggle_grid_act.toggled.connect(self._toggle_grid)
        view_menu.addAction(toggle_grid_act)
        # Kept so a newly opened diagram tab starts with the same grid state.
        self._toggle_grid_act = toggle_grid_act

        # White-on-black for dark slides. Exports follow what the canvas
        # shows; stored colours never change (diagrammer.utils.polarity).
        polarity_act = QAction("&Invert Polarity", self)
        polarity_act.setCheckable(True)
        polarity_act.setChecked(app_settings.invert_polarity)
        polarity_act.setStatusTip(
            "Draw black as white and greys mirrored; exports match the canvas")
        self._register_shortcut(polarity_act, "view.invert_polarity")
        polarity_act.toggled.connect(self._set_polarity)
        view_menu.addAction(polarity_act)
        self._polarity_act = polarity_act

        # Tooltips naming a part, in the library panel and on the canvas
        # (panels/hover_names.py). App-wide, like the Settings checkbox.
        hover_names_act = QAction("Show Part &Names on Hover", self)
        hover_names_act.setCheckable(True)
        hover_names_act.setChecked(app_settings.show_hover_names)
        hover_names_act.setStatusTip(
            "Name a part in a tooltip when the pointer rests on it")
        self._register_shortcut(hover_names_act, "view.toggle_hover_names")
        hover_names_act.toggled.connect(self._set_hover_names)
        view_menu.addAction(hover_names_act)
        self._hover_names_act = hover_names_act

        # Document-wide: hide every optional component label without
        # forgetting which ones are on. Saved with the diagram.
        hide_labels_act = QAction("Hide Component &Labels", self)
        hide_labels_act.setCheckable(True)
        hide_labels_act.setStatusTip(
            "Hide every part's optional labels in this diagram")
        hide_labels_act.toggled.connect(self._set_labels_hidden)
        view_menu.addAction(hide_labels_act)
        self._hide_labels_act = hide_labels_act

        view_menu.addSeparator()

        self._zoom_window_act = QAction("&Zoom Window", self)
        self._zoom_window_act.setCheckable(True)
        self._zoom_window_act.setShortcut(get_shortcut("view.zoom_window"))
        self._zoom_window_act.toggled.connect(self._toggle_zoom_window)
        view_menu.addAction(self._zoom_window_act)

        view_menu.addSeparator()

        # ---- Panels ----
        # Populated at the end of ``_create_panels``: the docks do not exist
        # yet when the menus are built, so only the empty submenu is made
        # here and the toggle actions are appended once the panels are up.
        self._panels_menu = view_menu.addMenu("&Panels")

        view_menu.addSeparator()

        # ---- Appearance ----
        appearance_menu = view_menu.addMenu("&Appearance")
        self._theme_group = QActionGroup(self)
        self._theme_group.setExclusive(True)
        self._theme_actions: dict[str, QAction] = {}
        for mode, label in (
            ("system", "&System"),
            ("light", "&Light"),
            ("dark", "&Dark"),
        ):
            act = QAction(label, self)
            act.setCheckable(True)
            act.setData(mode)
            act.triggered.connect(
                lambda _checked=False, m=mode: self._on_theme_selected(m)
            )
            self._theme_group.addAction(act)
            appearance_menu.addAction(act)
            self._theme_actions[mode] = act
        current = app_settings.theme if app_settings.theme in self._theme_actions \
            else "system"
        self._theme_actions[current].setChecked(True)

        # Dark chrome around a black canvas, light around a white one,
        # whichever of the two the user changes (utils/theme_lock.py).
        theme_follows_act = QAction("Theme &Follows Polarity", self)
        theme_follows_act.setCheckable(True)
        theme_follows_act.setChecked(app_settings.theme_follows_polarity)
        theme_follows_act.setStatusTip(
            "Dark theme when the canvas is inverted, Light when it is not; "
            "picking a theme sets the polarity to match")
        theme_follows_act.toggled.connect(self._set_theme_follows_polarity)
        appearance_menu.addAction(theme_follows_act)
        self._theme_follows_act = theme_follows_act

        # Canvas colours, independent of the interface theme. Mirrors
        # Settings ▸ Appearance; _sync_appearance_actions keeps them agreeing.
        appearance_menu.addSeparator()
        self._canvas_group = QActionGroup(self)
        self._canvas_group.setExclusive(True)
        self._canvas_actions: dict[str, QAction] = {}
        for mode, label in (("default", "Canvas: &Default (White)"),
                            ("custom", "Canvas: &Custom Colors")):
            act = QAction(label, self)
            act.setCheckable(True)
            act.setChecked(app_settings.canvas_colors == mode)
            act.triggered.connect(
                lambda _checked=False, m=mode: self._on_canvas_colors_selected(m))
            self._canvas_group.addAction(act)
            appearance_menu.addAction(act)
            self._canvas_actions[mode] = act
        appearance_menu.addSeparator()
        appearance_menu.addAction(self._polarity_act)   # same action as View's

        view_menu.addSeparator()

        next_tab_act = QAction("Show Next Tab", self)
        self._register_shortcut(next_tab_act, "view.next_tab")
        next_tab_act.triggered.connect(self._show_next_tab)
        view_menu.addAction(next_tab_act)

        prev_tab_act = QAction("Show Previous Tab", self)
        self._register_shortcut(prev_tab_act, "view.prev_tab")
        prev_tab_act.triggered.connect(self._show_previous_tab)
        view_menu.addAction(prev_tab_act)

        close_tab_act = QAction("Close Tab", self)
        self._register_shortcut(close_tab_act, "view.close_tab")
        close_tab_act.triggered.connect(self.close_active_tab)
        view_menu.addAction(close_tab_act)

        # ---- Routing ----
        routing_menu = menu_bar.addMenu("&Routing")

        self._trace_mode_act = QAction("&Wiring Tool", self)
        self._trace_mode_act.setCheckable(True)
        self._trace_mode_act.setShortcut(get_shortcut("routing.trace"))
        self._trace_mode_act.toggled.connect(self._toggle_trace_mode)
        routing_menu.addAction(self._trace_mode_act)

        self._direct_select_act = QAction("&Direct Select Tool", self)
        self._direct_select_act.setCheckable(True)
        self._direct_select_act.setToolTip(
            "Select wire segments: click, Shift-click or drag a box; "
            "then drag or Delete them")
        self._register_shortcut(self._direct_select_act, "routing.direct_select")
        self._direct_select_act.toggled.connect(self._toggle_direct_select)
        routing_menu.addAction(self._direct_select_act)

        routing_menu.addSeparator()

        self._snap_grid_act = QAction("Snap to &Grid", self)
        self._snap_grid_act.setCheckable(True)
        self._snap_grid_act.setChecked(True)
        self._snap_grid_act.toggled.connect(self._toggle_snap)
        routing_menu.addAction(self._snap_grid_act)

        self._snap_port_act = QAction("Snap to &Port", self)
        self._snap_port_act.setCheckable(True)
        self._snap_port_act.setChecked(app_settings.snap_to_port)
        self._snap_port_act.toggled.connect(self._toggle_snap_to_port)
        routing_menu.addAction(self._snap_port_act)

        self._snap_angle_act = QAction("Snap to &Angle", self)
        self._snap_angle_act.setCheckable(True)
        self._snap_angle_act.setChecked(app_settings.snap_to_angle)
        self._snap_angle_act.toggled.connect(self._toggle_snap_to_angle)
        routing_menu.addAction(self._snap_angle_act)

        routing_menu.addSeparator()

        self._discrete_angle_act = QAction("&Discrete Angle Routing", self)
        self._discrete_angle_act.setCheckable(True)
        self._discrete_angle_act.setChecked(False)
        self._discrete_angle_act.toggled.connect(self._toggle_discrete_angle_routing)
        routing_menu.addAction(self._discrete_angle_act)

        routing_menu.addSeparator()

        # Regularize Wiring (#47): new wires take their leads' width and
        # colour; mismatches are reported on the canvas. Mirrored by a
        # toolbar checkbox; _set_regularize_wiring keeps the two agreeing.
        self._regularize_act = QAction("Re&gularize Wiring", self)
        self._regularize_act.setCheckable(True)
        self._regularize_act.setChecked(app_settings.regularize_wiring)
        self._regularize_act.setStatusTip(
            "New wires match the leads they connect; mismatches are reported")
        self._register_shortcut(self._regularize_act, "routing.regularize")
        self._regularize_act.toggled.connect(self._set_regularize_wiring)
        routing_menu.addAction(self._regularize_act)

        # The mode above only styles new wires; this fixes the ones already
        # drawn, after showing what would change (Check Wiring's
        # recommendations, all at once, one undo step).
        self._regularize_now_act = QAction("Regularize &Now…", self)
        self._regularize_now_act.setStatusTip(
            "Highlight every wire and part that doesn't match its leads or "
            "style, then fix them all in one undo step")
        self._regularize_now_act.triggered.connect(self._regularize_now)
        routing_menu.addAction(self._regularize_now_act)

        # The auditor for wires that already exist (#47 stage 3).
        self._check_wiring_act = check_wiring_act = QAction(
            "&Check Wiring…", self)
        check_wiring_act.setStatusTip(
            "List wires whose width or colour does not match their leads, "
            "and accept or reject each fix")
        check_wiring_act.triggered.connect(self._show_wiring_check)
        routing_menu.addAction(check_wiring_act)

        # Convert to Library, whole diagram (#47 stage 4): swap every part
        # with a twin to one weight library, as one undo step.
        # For a document in the library's own mode this is a change of
        # presentation (the mode menu in the library panel does the same).
        convert_menu = routing_menu.addMenu("Con&vert Diagram to Library")
        from diagrammer.modes.profile import library_owner
        from diagrammer.wirecheck.scene import WEIGHT_LIBRARIES
        for lib_name, weight in WEIGHT_LIBRARIES.items():
            owner = library_owner(lib_name)
            text = (f"{owner[0].name} \u00b7 {owner[1].name} "
                    f"({lib_name}, {weight:g} pt)"
                    if owner is not None else f"{lib_name} ({weight:g} pt)")
            act = QAction(text, self)
            act.setStatusTip(f"Swap every part that has a twin in {lib_name} "
                             "for it, then check the wiring")
            act.triggered.connect(
                lambda _c=False, n=lib_name: self._convert_diagram(n))
            convert_menu.addAction(act)

        routing_menu.addSeparator()

        hv_info_act = QAction("Hold Shift for &H/V Constraint", self)
        hv_info_act.setEnabled(False)
        routing_menu.addAction(hv_info_act)

        # ---- Draw ----
        draw_menu = menu_bar.addMenu("&Draw")

        draw_rect_act = QAction("&Rectangle", self)
        draw_rect_act.triggered.connect(lambda: self._add_shape("rectangle"))
        draw_menu.addAction(draw_rect_act)

        draw_ellipse_act = QAction("&Ellipse", self)
        draw_ellipse_act.triggered.connect(lambda: self._add_shape("ellipse"))
        draw_menu.addAction(draw_ellipse_act)

        draw_line_act = QAction("&Line", self)
        draw_line_act.triggered.connect(lambda: self._add_shape("line"))
        draw_menu.addAction(draw_line_act)

        draw_menu.addSeparator()

        draw_text_act = QAction("&Text", self)
        self._register_shortcut(draw_text_act, "draw.text")
        draw_text_act.triggered.connect(self._add_annotation)
        draw_menu.addAction(draw_text_act)

        # ---- Library ----
        # A menu of its own because the library actions were stranded in File,
        # where nobody looks for them. The two File entries are mirrored rather
        # than moved, so existing muscle memory still works.
        library_menu = menu_bar.addMenu("&Library")

        inspect_act = QAction("&Inspect && Validate Component\u2026", self)
        self._register_shortcut(inspect_act, "library.inspect_component")
        inspect_act.setStatusTip(
            "Check the selected component against its library's conventions, "
            "on a grid, and preview suggested fixes")
        inspect_act.triggered.connect(self._inspect_selected_component)
        library_menu.addAction(inspect_act)
        self._inspect_component_act = inspect_act

        inspect_file_act = QAction("Inspect SVG &File\u2026", self)
        inspect_file_act.setStatusTip(
            "Validate any SVG, whether or not it is in a library — use this "
            "after editing a component in an external editor")
        inspect_file_act.triggered.connect(self._inspect_svg_file)
        library_menu.addAction(inspect_file_act)

        library_menu.addSeparator()

        import_lib_mirror = QAction("&Import Library\u2026", self)
        import_lib_mirror.setStatusTip(
            "Install a library bundle (a .zip of parts and, for a new mode, "
            "its manifest) and check it")
        import_lib_mirror.triggered.connect(self._import_library)
        library_menu.addAction(import_lib_mirror)

        use_folder_act = QAction("&Use Library Folder\u2026", self)
        use_folder_act.setStatusTip(
            "Use a library folder you keep (a synced folder, with its mode "
            "files at the top) where it is, or copy it in, and check it")
        use_folder_act.triggered.connect(self._use_library_folder)
        library_menu.addAction(use_folder_act)

        validate_act = QAction("&Validate Component Libraries\u2026", self)
        self._register_shortcut(validate_act, "library.validate_all")
        validate_act.triggered.connect(self._validate_libraries)
        library_menu.addAction(validate_act)

        overrides_act = QAction("Library &Overrides\u2026", self)
        overrides_act.setStatusTip(
            "Your edited copies of shipped components, and anything you have "
            "hidden")
        overrides_act.triggered.connect(self._show_library_overrides)
        library_menu.addAction(overrides_act)

        library_menu.addSeparator()

        create_comp_mirror = QAction("&Create Component from Selection\u2026", self)
        create_comp_mirror.triggered.connect(self._create_component_from_selection)
        library_menu.addAction(create_comp_mirror)

        refresh_mirror = QAction("&Refresh Libraries", self)
        self._register_shortcut(refresh_mirror, "file.refresh_libraries")
        refresh_mirror.triggered.connect(self._refresh_libraries)
        library_menu.addAction(refresh_mirror)

        reveal_act = QAction("Reveal My Components Folder", self)
        reveal_act.triggered.connect(self._reveal_overlay_folder)
        library_menu.addAction(reveal_act)

        library_menu.aboutToShow.connect(self._sync_library_menu)

        # ---- Help ----
        help_menu = menu_bar.addMenu("&Help")

        help_act = QAction("&Help", self)
        self._register_shortcut(help_act, "help.help")
        help_act.triggered.connect(self._show_help)
        help_menu.addAction(help_act)

        # Each Help chapter (a ## heading in help.md) directly in the menu.
        from diagrammer.panels.help_window import HelpWindow, help_chapters
        help_menu.addSeparator()
        for chapter in help_chapters():
            act = QAction(chapter, self)
            # Chapter titles are arbitrary text: never let Qt's macOS role
            # heuristic move one into the app menu ("Settings" became the
            # Preferences item and hijacked Cmd+,).
            act.setMenuRole(QAction.MenuRole.NoRole)
            act.triggered.connect(
                lambda _=False, c=chapter: HelpWindow.show_help(self, chapter=c))
            help_menu.addAction(act)
        help_menu.addSeparator()

        tour_act = QAction("Show &Tour", self)
        tour_act.setMenuRole(QAction.MenuRole.NoRole)
        tour_act.triggered.connect(lambda: self.start_tour(force=True))
        help_menu.addAction(tour_act)

        # Help ▸ Tutorials: Getting Started, then every docs/tutorials/*.md.
        from diagrammer.panels.help_window import tutorials
        tut_menu = help_menu.addMenu("&Tutorials")
        for filename, title in tutorials():
            act = QAction(title, self)
            act.setMenuRole(QAction.MenuRole.NoRole)
            act.triggered.connect(
                lambda _=False, f=filename: HelpWindow.show_doc(f, self))
            tut_menu.addAction(act)

        claude_act = QAction("&Connect to Claude\u2026", self)
        claude_act.setMenuRole(QAction.MenuRole.NoRole)
        claude_act.triggered.connect(self._show_connect_claude)
        help_menu.addAction(claude_act)

        # Toggle for the floating on-canvas shortcut cheat-sheet. Kept as a
        # single-key ('?') menu action like the other single-key shortcuts, so
        # Qt routes '?' to a focused text field instead of firing while typing.
        hints_act = QAction("Keyboard Shortcut &Hints", self)
        hints_act.setCheckable(True)
        self._register_shortcut(hints_act, "overlay.toggle")
        hints_act.triggered.connect(self._toggle_shortcut_overlay)
        help_menu.addAction(hints_act)
        self._shortcut_hints_act = hints_act

        help_menu.addSeparator()

        # On macOS Qt automatically relocates any action whose text matches
        # "About …" into the application menu, regardless of its menu role.
        about_act = QAction("&About Diagrammer", self)
        about_act.setMenuRole(QAction.MenuRole.AboutRole)
        about_act.triggered.connect(self._show_about)
        help_menu.addAction(about_act)

    # ---------------------------------------------------------------- Toolbar

    def _create_toolbar(self) -> None:
        toolbar = QToolBar("Grid", self)
        toolbar.setObjectName("GridToolBar")
        toolbar.setMovable(False)
        self.addToolBar(Qt.ToolBarArea.TopToolBarArea, toolbar)

        toolbar.addWidget(QLabel("  Grid: "))

        self._grid_spin = QDoubleSpinBox()
        self._grid_spin.setRange(2.0, 200.0)
        self._grid_spin.setValue(DEFAULT_GRID_SPACING)
        self._grid_spin.setSuffix(" pt")
        self._grid_spin.setDecimals(1)
        self._grid_spin.setSingleStep(1.0)
        self._grid_spin.setFixedWidth(90)
        self._grid_spin.valueChanged.connect(self._on_grid_spacing_changed)
        toolbar.addWidget(self._grid_spin)

        reset_btn = QPushButton("Reset")
        reset_btn.setFixedWidth(50)
        reset_btn.clicked.connect(self._reset_grid_spacing)
        toolbar.addWidget(reset_btn)

        toolbar.addSeparator()
        # Visible switch for Routing ▸ Regularize Wiring (Shift+W).
        from PySide6.QtWidgets import QCheckBox
        self._regularize_cb = QCheckBox("Regularize wiring")
        self._regularize_cb.setChecked(app_settings.regularize_wiring)
        self._regularize_cb.setToolTip(
            "New wires take the width and colour of the leads they connect, "
            "and a wire joining leads that disagree is reported. (Shift+W)")
        self._regularize_cb.toggled.connect(self._regularize_act.setChecked)
        toolbar.addWidget(self._regularize_cb)

    # ----------------------------------------------------------- shortcuts

    def _register_shortcut(self, action: QAction, *ids: str, extra=None) -> None:
        """Apply shortcut(s) by id and remember them for later refresh."""
        seqs = [get_shortcut(i) for i in ids]
        if extra:
            seqs.extend(extra)
        if len(seqs) == 1:
            action.setShortcut(seqs[0])
        else:
            action.setShortcuts(seqs)
        self._shortcut_actions.append((action, list(ids), list(extra or [])))

    def _refresh_action_shortcuts(self) -> None:
        """Re-apply shortcuts from the registry to all menu actions."""
        for action, ids, extra in self._shortcut_actions:
            seqs = [get_shortcut(i) for i in ids] + list(extra)
            if len(seqs) == 1:
                action.setShortcut(seqs[0])
            else:
                action.setShortcuts(seqs)
