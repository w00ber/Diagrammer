"""PropertiesPanel — shows and edits properties of the selected item."""

from __future__ import annotations

import logging

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QCheckBox,
    QColorDialog,
    QComboBox,
    QDockWidget,
    QDoubleSpinBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)


logger = logging.getLogger(__name__)


class PropertiesPanel(QDockWidget):
    """Dock widget that shows editable properties for the currently selected item."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__("Properties", parent)
        self._current_item = None
        self._scene = None
        self._refresh_timer = QTimer(self)
        self._refresh_timer.setInterval(250)
        self._refresh_timer.timeout.connect(self._live_refresh)

        container = QWidget()
        self._layout = QVBoxLayout(container)
        self._layout.setContentsMargins(6, 6, 6, 6)
        self._layout.setSpacing(4)

        self._info_label = QLabel("No selection")
        self._info_label.setStyleSheet("color: #888;")
        self._layout.addWidget(self._info_label)

        self._form_widget = QWidget()
        self._form = QFormLayout(self._form_widget)
        self._form.setContentsMargins(0, 0, 0, 0)
        self._layout.addWidget(self._form_widget)
        self._form_widget.hide()

        self._layout.addStretch()
        self.setWidget(container)
        self.setAllowedAreas(
            Qt.DockWidgetArea.LeftDockWidgetArea | Qt.DockWidgetArea.RightDockWidgetArea
        )

    def _push_style(self, item, prop: str, old_val, new_val) -> None:
        """Push an undoable style change onto the scene's undo stack."""
        if old_val == new_val:
            return
        from diagrammer.commands.style_command import ChangeStyleCommand
        if self._scene and hasattr(self._scene, 'undo_stack'):
            cmd = ChangeStyleCommand(item, prop, old_val, new_val)
            self._scene.undo_stack.push(cmd)
        else:
            # Fallback: direct mutation
            setattr(item, prop, new_val)
            item.update()

    def update_for_selection(self, scene) -> None:
        from diagrammer.items.annotation_item import AnnotationItem
        from diagrammer.items.component_item import ComponentItem
        from diagrammer.items.connection_item import ConnectionItem
        from diagrammer.items.junction_item import JunctionItem
        from diagrammer.items.shape_item import LineItem, ShapeItem

        self._scene = scene
        selected = scene.selectedItems()
        self._clear_form()
        self._current_item = None
        self._refresh_timer.stop()

        if len(selected) == 0:
            self._info_label.setText("No selection")
            self._info_label.show()
            self._form_widget.hide()
            return
        if len(selected) > 1:
            self._info_label.hide()
            self._form_widget.show()
            self._build_multi_form(selected)
            return

        item = selected[0]
        self._current_item = item
        self._info_label.hide()
        self._form_widget.show()

        if isinstance(item, ConnectionItem):
            self._build_connection_form(item)
        elif isinstance(item, ComponentItem) and getattr(item, '_isolation_mode', False):
            self._build_component_isolation_form(item)
        elif isinstance(item, ComponentItem):
            self._build_component_form(item)
        elif isinstance(item, (ShapeItem, LineItem)):
            self._build_shape_form(item)
        elif isinstance(item, AnnotationItem):
            self._build_annotation_form(item)
        elif isinstance(item, JunctionItem):
            self._info_label.setText("Junction")
            self._info_label.show()
            self._form_widget.hide()
        else:
            self._info_label.setText(type(item).__name__)
            self._info_label.show()
            self._form_widget.hide()

    def _clear_form(self) -> None:
        while self._form.rowCount() > 0:
            self._form.removeRow(0)
        self._live_widgets = {}
        # removeRow deleted them; never touch the C++-dead wrappers.
        self._wire_note = None
        self._wire_match_btn = None

    def _live_refresh(self) -> None:
        """Periodically update read-only fields to reflect transforms."""
        item = self._current_item
        if item is None or item.scene() is None:
            self._refresh_timer.stop()
            return
        for key, widget in self._live_widgets.items():
            if key == "pos_x" and hasattr(item, 'pos'):
                widget.setText(f"{item.pos().x():.1f}")
            elif key == "pos_y" and hasattr(item, 'pos'):
                widget.setText(f"{item.pos().y():.1f}")
            elif key == "rotation" and hasattr(item, 'rotation_angle'):
                widget.setText(f"{item.rotation_angle:.1f}\u00b0")
            elif key == "flip" and hasattr(item, 'flip_h'):
                parts = []
                if item.flip_h:
                    parts.append("H")
                if item.flip_v:
                    parts.append("V")
                widget.setText(", ".join(parts) if parts else "None")

    # -- Connection form --

    def _build_connection_form(self, item) -> None:
        self._form.addRow(QLabel("<b>Connection</b>"))

        width_spin = QDoubleSpinBox()
        width_spin.setRange(0.5, 20.0)
        width_spin.setValue(item.line_width)
        width_spin.setSuffix(" pt")
        width_spin.setSingleStep(0.5)
        width_spin.valueChanged.connect(
            lambda v, it=item: self._push_wire_style(it, 'line_width', v)
        )
        self._form.addRow("Width:", width_spin)

        radius_spin = QDoubleSpinBox()
        radius_spin.setRange(0.0, 50.0)
        radius_spin.setValue(item.corner_radius)
        radius_spin.setSuffix(" pt")
        radius_spin.setSingleStep(1.0)
        radius_spin.valueChanged.connect(
            lambda v, it=item: self._push_style(it, 'corner_radius', it.corner_radius, v)
        )
        self._form.addRow("Corner radius:", radius_spin)

        color_btn = self._make_color_button(
            item.line_color,
            lambda c, it=item: self._push_wire_style(it, 'line_color', c),
        )
        self._form.addRow("Color:", color_btn)

        # Regularize Wiring (#47): say when this wire differs from its leads.
        self._wire_note = QLabel()
        self._wire_note.setWordWrap(True)
        self._wire_note.setStyleSheet("color: #b8860b;")
        self._wire_match_btn = QPushButton("Match Leads")
        self._wire_match_btn.setToolTip(
            "Give this wire the width and colour of the leads it connects")
        self._wire_match_btn.clicked.connect(
            lambda checked=False, it=item, w=width_spin: self._match_leads(it, w))
        self._form.addRow(self._wire_note)
        self._form.addRow("", self._wire_match_btn)
        self._refresh_wire_note(item)

        # Routing mode
        from diagrammer.items.connection_item import ROUTE_ORTHO, ROUTE_ORTHO_45, ROUTE_DIRECT
        mode_combo = QComboBox()
        mode_combo.addItems([ROUTE_ORTHO, ROUTE_ORTHO_45, ROUTE_DIRECT])
        mode_combo.setCurrentText(item.routing_mode)
        mode_combo.currentTextChanged.connect(
            lambda v, it=item: self._push_style(it, 'routing_mode', it.routing_mode, v)
        )
        self._form.addRow("Routing:", mode_combo)

        # Direction arrows (placed with Ctrl+Alt+click on the wire)
        arrows = item.arrows
        if arrows:
            count_label = QLabel(str(len(arrows)))
            count_label.setToolTip(
                "Drag an arrow along the wire to move it; double-click "
                "to flip; right-click for style and deletion.")
            self._form.addRow("Direction arrows:", count_label)
            clear_btn = QPushButton("Remove All Arrows")
            clear_btn.clicked.connect(
                lambda checked=False, it=item:
                self._push_style(it, 'arrows', it.arrows, []))
            self._form.addRow("", clear_btn)

        # Set as Default button
        default_btn = QPushButton("Set as Default")
        default_btn.setToolTip("Use this wire's style as the default for new connections")
        default_btn.clicked.connect(lambda checked=False, it=item: self._set_wire_defaults(it))
        self._form.addRow("", default_btn)

    # -- Regularize Wiring (#47) --

    def _push_wire_style(self, item, prop: str, value) -> None:
        """A hand edit of a wire's width or colour.

        Outside Regularize Wiring mode this is a plain style change. In the
        mode, a value that differs from the wire's leads marks the wire
        deliberate in the same undo step — the warning under the field says
        so — and a value that matches them again clears the mark.
        """
        from diagrammer.panels.settings_dialog import app_settings
        old = getattr(item, prop)
        if prop == 'line_color':
            old = QColor(old)
        if old == value:
            return
        if not (app_settings.regularize_wiring and self._scene
                and hasattr(self._scene, 'undo_stack')):
            self._push_style(item, prop, old, value)
            return
        stack = self._scene.undo_stack
        stack.beginMacro(f"Change {prop}")
        try:
            self._push_style(item, prop, old, value)
            deliberate = self._differs_from_leads(item)
            if deliberate != item.style_deliberate:
                self._push_style(item, 'style_deliberate',
                                 item.style_deliberate, deliberate)
        finally:
            stack.endMacro()
        self._refresh_wire_note(item)

    def _differs_from_leads(self, item) -> bool:
        from diagrammer.wirecheck import WIDTH_TOL, colors_match
        from diagrammer.wirecheck.scene import expected_style
        want_w, want_c = expected_style(self._scene, item)
        return ((want_w is not None
                 and abs(item.line_width - want_w) > WIDTH_TOL)
                or (want_c is not None
                    and not colors_match(item.line_color.name(), want_c)))

    def _refresh_wire_note(self, item) -> None:
        note = getattr(self, "_wire_note", None)
        btn = getattr(self, "_wire_match_btn", None)
        if note is None or btn is None:
            return
        from diagrammer.panels.settings_dialog import app_settings
        text = ""
        disagree = ""
        if app_settings.regularize_wiring and self._scene is not None:
            from diagrammer.wirecheck import WIDTH_TOL, colors_match
            from diagrammer.wirecheck.scene import lead_values
            vals = lead_values(self._scene, item)
            want_w = vals["width"][0] if len(vals["width"]) == 1 else None
            want_c = vals["color"][0] if len(vals["color"]) == 1 else None
            if len(vals["width"]) > 1:
                disagree = ("\u26a0 The leads here differ: "
                            + " / ".join(f"{w:g} pt" for w in vals["width"])
                            + ". Pick one, or swap a part for its version in "
                            "the other library.")
            parts = []
            if want_w is not None and abs(item.line_width - want_w) > WIDTH_TOL:
                parts.append(f"{want_w:g} pt")
            if want_c is not None and not colors_match(item.line_color.name(),
                                                       want_c):
                parts.append(want_c)
            if parts:
                text = (f"\u26a0 The leads here are {' / '.join(parts)}. "
                        + ("Kept as set on purpose, so the wiring check "
                           "will not flag it."
                           if item.style_deliberate else
                           "The wiring check will flag this wire."))
        note.setText(text or disagree)
        note.setVisible(bool(text or disagree))
        btn.setVisible(bool(text))

    def _match_leads(self, item, width_spin) -> None:
        """Give the wire its leads' style and clear the deliberate mark."""
        from diagrammer.wirecheck.scene import expected_style
        want_w, want_c = expected_style(self._scene, item)
        stack = self._scene.undo_stack
        stack.beginMacro("Match leads")
        try:
            if want_w is not None and item.line_width != want_w:
                self._push_style(item, 'line_width', item.line_width, want_w)
            if want_c is not None and QColor(want_c) != item.line_color:
                self._push_style(item, 'line_color', QColor(item.line_color),
                                 QColor(want_c))
            if item.style_deliberate:
                self._push_style(item, 'style_deliberate', True, False)
        finally:
            stack.endMacro()
        width_spin.blockSignals(True)
        width_spin.setValue(item.line_width)
        width_spin.blockSignals(False)
        self._refresh_wire_note(item)

    def _set_wire_defaults(self, item) -> None:
        """Copy this connection's style to app-wide wiring defaults."""
        from diagrammer.panels.settings_dialog import app_settings
        app_settings.default_line_width = item.line_width
        app_settings.default_line_color = item.line_color
        app_settings.default_corner_radius = item.corner_radius
        app_settings.default_routing_mode = item.routing_mode
        app_settings.save()
        if self._scene:
            self._scene.default_routing_mode = item.routing_mode

    # -- Component form --

    def _build_component_form(self, item) -> None:
        self._form.addRow(QLabel(f"<b>{item.component_def.name}</b>"))

        # Position (live-updating)
        pos_x = QLabel(f"{item.pos().x():.1f}")
        self._form.addRow("X:", pos_x)
        pos_y = QLabel(f"{item.pos().y():.1f}")
        self._form.addRow("Y:", pos_y)

        rot_label = QLabel(f"{item.rotation_angle:.1f}\u00b0")
        self._form.addRow("Rotation:", rot_label)

        flip_parts = []
        if item.flip_h:
            flip_parts.append("H")
        if item.flip_v:
            flip_parts.append("V")
        flip_label = QLabel(", ".join(flip_parts) if flip_parts else "None")
        self._form.addRow("Flip:", flip_label)

        self._live_widgets = {
            "pos_x": pos_x,
            "pos_y": pos_y,
            "rotation": rot_label,
            "flip": flip_label,
        }
        self._refresh_timer.start()

        layer_idx = getattr(item, '_layer_index', 0)
        self._form.addRow("Layer:", QLabel(str(layer_idx)))

        if item.component_def.stretch_h or item.component_def.stretch_v:
            self._form.addRow("Stretch:", QLabel(f"dx={item.stretch_dx:.0f}, dy={item.stretch_dy:.0f}"))

        self._build_lead_rows(item)
        self._build_label_rows(item)

    # -- Optional labels --

    def _build_label_rows(self, item) -> None:
        """One row per label slot the part declares: show it, edit its text,
        knock out wires behind it, put a dragged label back."""
        from PySide6.QtWidgets import QCheckBox

        from diagrammer.commands.label_command import JUSTIFY_ITEMS, change_label
        from diagrammer.panels.multiline_field import MultilineField
        if not item.labels:
            return
        title = QLabel("<b>Labels</b>")
        title.setToolTip("Optional labels on this part. Double-click a label "
                         "on the canvas to edit it, drag it to move it.")
        self._form.addRow(title)
        for name, label in item.labels.items():
            st = label.state
            row = QWidget()
            lay = QHBoxLayout(row)
            lay.setContentsMargins(0, 0, 0, 0)
            lay.setSpacing(4)
            # A multi-line label makes the text field taller; keep the
            # buttons level with its first line.
            lay.setAlignment(Qt.AlignmentFlag.AlignTop)
            show = QCheckBox()
            show.setChecked(st.shown)
            show.setToolTip(f"Show the {name} label")
            edit = MultilineField(label.text)
            edit.setPlaceholderText(label.label_def.default_text or name)
            edit.setToolTip("Label text; $...$ for math. "
                            "Shift+Return starts a new line.")
            size = QDoubleSpinBox()
            size.setRange(4.0, 72.0)
            size.setSingleStep(1.0)
            size.setDecimals(1)
            size.setSuffix(" pt")
            size.setValue(label.size)
            size.setKeyboardTracking(False)
            size.setToolTip(
                f"Label size on this part (library default "
                f"{label.default_size:g} pt; set it back to that to follow "
                f"the library again)")
            knock = QCheckBox("KO")
            knock.setChecked(st.knockout)
            knock.setToolTip("Knockout: hide wires that pass behind the label")
            just = QComboBox()
            for text, value in JUSTIFY_ITEMS:
                just.addItem(text, value)
            just.setCurrentIndex(just.findData(st.justify))
            just.setToolTip(
                "How the lines of a multi-line label line up. Auto: flush "
                "on the side facing the part (left of a label to its right, "
                "and so on), centred above or below it")
            turn = QPushButton("\u27f2")
            turn.setToolTip(f"Rotate the label 90\u00b0 (now {st.rotation:g}\u00b0)")
            # Not "Reset": that names the lead rows' button above.
            reset = QPushButton("\u21ba")
            reset.setToolTip("Put the label back at its default position")
            reset.setEnabled(bool(st.offset_x or st.offset_y))
            lay.addWidget(show)
            lay.addSpacing(6)       # macOS draws the box flush to its edge
            lay.addWidget(edit, 1)
            lay.addWidget(size)
            lay.addSpacing(6)
            lay.addWidget(knock)
            lay.addWidget(just)
            lay.addWidget(turn)
            lay.addWidget(reset)
            show.toggled.connect(
                lambda on, it=item, n=name: change_label(
                    it, n, "Show Label" if on else "Hide Label", shown=on))
            edit.editingFinished.connect(
                lambda it=item, n=name, e=edit, b=show: self._edit_label_text(
                    it, n, e.text(), b))
            size.valueChanged.connect(
                lambda v, it=item, n=name: change_label(
                    it, n, "Label Size",
                    size=None if abs(v - it.labels[n].default_size) < 1e-6 else float(v)))
            knock.toggled.connect(
                lambda on, it=item, n=name: change_label(
                    it, n, "Label Knockout", knockout=on))
            just.currentIndexChanged.connect(
                lambda _i, it=item, n=name, c=just: change_label(
                    it, n, "Justify Label", justify=c.currentData()))
            turn.clicked.connect(
                lambda _c=False, it=item, n=name, b=turn: self._turn_label(it, n, b))
            reset.clicked.connect(
                lambda _c=False, it=item, n=name, b=reset: (
                    change_label(it, n, "Reset Label Position",
                                 offset_x=0.0, offset_y=0.0),
                    b.setEnabled(False)))
            self._form.addRow(name, row)

    def _turn_label(self, item, name, button) -> None:
        from diagrammer.commands.label_command import change_label
        label = item.labels.get(name)
        if label is None:
            return
        angle = (label.state.rotation + 90.0) % 360.0
        change_label(item, name, "Rotate Label", rotation=angle)
        button.setToolTip(f"Rotate the label 90\u00b0 (now {angle:g}\u00b0)")

    def _edit_label_text(self, item, name, text, show_box) -> None:
        """Typing new text implies the user wants to see it."""
        from diagrammer.commands.label_command import change_label
        label = item.labels.get(name)
        if label is None or text == label.text:
            return
        change_label(item, name, "Edit Label", text=text, shown=True)
        show_box.blockSignals(True)
        show_box.setChecked(True)
        show_box.blockSignals(False)

    # -- Per-instance lead override (#47 stage 4) --

    def _build_lead_rows(self, item) -> None:
        """One row per port with a lead: its width and colour on this placed
        part, and Reset back to the library's. The library file is never
        touched; see commands/lead_override.py."""
        from diagrammer.commands.connect_command import lead_style_of
        from diagrammer.commands.lead_override import (
            can_override,
            lead_override_at,
        )
        ports = [p for p in item.ports if can_override(item, p.port_name)]
        if not ports:
            return
        title = QLabel("<b>Leads</b>")
        title.setToolTip("Override a lead on this part only. The library "
                         "file is not changed.")
        self._form.addRow(title)
        cdef = item.component_def
        for port in ports:
            name = port.port_name
            lib = lead_style_of(cdef, port.port_def)
            lib_w = getattr(lib, "width", None)
            lib_c = getattr(lib, "color", None) or "#000000"
            ovr = lead_override_at(item, name)
            w = ovr.get("width", lib_w if lib_w is not None else 1.0)
            c = ovr.get("color", lib_c)

            row = QWidget()
            lay = QHBoxLayout(row)
            lay.setContentsMargins(0, 0, 0, 0)
            lay.setSpacing(4)
            spin = QDoubleSpinBox()
            spin.setRange(0.25, 20.0)
            spin.setSingleStep(0.5)
            spin.setSuffix(" pt")
            spin.setValue(float(w))
            lay.addWidget(spin)
            label = QLabel()
            reset = QPushButton("Reset")
            reset.setToolTip(
                f"Back to the library's lead: {lib_w:g} pt, {lib_c}"
                if lib_w is not None else "Back to the library's lead")
            color_btn = self._make_color_button(
                QColor(c),
                lambda col, it=item, n=name, lb=label, rb=reset:
                self._set_lead(it, n, lb, rb, color=col.name()))
            lay.addWidget(color_btn)
            lay.addWidget(reset)
            spin.valueChanged.connect(
                lambda v, it=item, n=name, lb=label, rb=reset:
                self._set_lead(it, n, lb, rb, width=v))
            reset.clicked.connect(
                lambda _c=False, it=item, n=name: self._reset_lead(it, n))
            self._mark_lead(item, name, label, reset)
            self._form.addRow(label, row)

    def _mark_lead(self, item, name, label, reset) -> None:
        from diagrammer.commands.lead_override import lead_override_at
        changed = bool(lead_override_at(item, name))
        label.setText(f"<b>{name}</b> \u2022" if changed else name)
        label.setToolTip("Overridden on this part" if changed
                         else "As drawn in the library")
        reset.setEnabled(changed)

    def _set_lead(self, item, name, label, reset, **attrs) -> None:
        from diagrammer.commands.lead_override import set_lead_override
        if self._scene is None or not hasattr(self._scene, "undo_stack"):
            return
        set_lead_override(self._scene.undo_stack, item, name, **attrs)
        self._mark_lead(item, name, label, reset)

    def _reset_lead(self, item, name) -> None:
        from diagrammer.commands.lead_override import clear_lead_override
        if self._scene is None or not hasattr(self._scene, "undo_stack"):
            return
        clear_lead_override(self._scene.undo_stack, item, name)
        self.update_for_selection(self._scene)

    # -- Shape form --

    def _build_shape_form(self, item) -> None:
        from diagrammer.items.shape_item import (
            ARROW_BACKWARD, ARROW_BOTH, ARROW_FORWARD, ARROW_NONE,
            DASH_PATTERNS, LineItem, RectangleItem, ShapeItem,
        )
        self._form.addRow(QLabel(f"<b>{type(item).__name__}</b>"))

        # Stroke width
        width_spin = QDoubleSpinBox()
        width_spin.setRange(0.5, 20.0)
        width_spin.setValue(item.stroke_width)
        width_spin.setSuffix(" pt")
        width_spin.setSingleStep(0.5)
        width_spin.valueChanged.connect(
            lambda v, it=item: self._push_style(it, 'stroke_width', it.stroke_width, v)
        )
        self._form.addRow("Stroke:", width_spin)

        # Stroke color (with alpha)
        color_btn = self._make_color_button(
            item.stroke_color,
            lambda c, it=item: self._push_style(it, 'stroke_color', it.stroke_color, c),
            alpha=True,
        )
        self._form.addRow("Stroke color:", color_btn)

        # Dash style
        dash_combo = QComboBox()
        dash_combo.addItems(list(DASH_PATTERNS.keys()))
        dash_combo.setCurrentText(item.dash_style)
        dash_combo.currentTextChanged.connect(
            lambda v, it=item: self._push_style(it, 'dash_style', it.dash_style, v)
        )
        self._form.addRow("Dash:", dash_combo)

        if isinstance(item, ShapeItem):
            # Fill color
            fill_btn = self._make_color_button(
                item.fill_color,
                lambda c, it=item: self._push_style(it, 'fill_color', it.fill_color, c),
                alpha=True,
            )
            self._form.addRow("Fill:", fill_btn)

            # Corner radius (rectangle only)
            if isinstance(item, RectangleItem):
                radius_spin = QDoubleSpinBox()
                radius_spin.setRange(0.0, 100.0)
                radius_spin.setValue(item.corner_radius)
                radius_spin.setSuffix(" pt")
                radius_spin.setSingleStep(1.0)
                radius_spin.valueChanged.connect(
                    lambda v, it=item: self._push_style(it, 'corner_radius', it.corner_radius, v)
                )
                self._form.addRow("Corner radius:", radius_spin)

            # Dimensions
            w_spin = QDoubleSpinBox()
            w_spin.setRange(10, 2000)
            w_spin.setValue(item.shape_width)
            w_spin.setSuffix(" pt")
            w_spin.valueChanged.connect(lambda v: item.resize(v, item.shape_height))
            self._form.addRow("Width:", w_spin)

            h_spin = QDoubleSpinBox()
            h_spin.setRange(10, 2000)
            h_spin.setValue(item.shape_height)
            h_spin.setSuffix(" pt")
            h_spin.valueChanged.connect(lambda v: item.resize(item.shape_width, v))
            self._form.addRow("Height:", h_spin)

        elif isinstance(item, LineItem):
            # Cap style
            cap_combo = QComboBox()
            cap_combo.addItems(["round", "square"])
            cap_combo.setCurrentText(item.cap_style)
            cap_combo.currentTextChanged.connect(
                lambda v, it=item: self._push_style(it, 'cap_style', it.cap_style, v)
            )
            self._form.addRow("End caps:", cap_combo)

            # Arrowhead direction
            arrow_combo = QComboBox()
            arrow_combo.addItems([ARROW_NONE, ARROW_FORWARD, ARROW_BACKWARD, ARROW_BOTH])
            arrow_combo.setCurrentText(item.arrow_style)
            arrow_combo.currentTextChanged.connect(
                lambda v, it=item: self._push_style(it, 'arrow_style', it.arrow_style, v)
            )
            self._form.addRow("Arrows:", arrow_combo)

            # Arrowhead type
            from diagrammer.items.shape_item import ARROW_TYPES
            type_combo = QComboBox()
            type_combo.addItems(ARROW_TYPES)
            type_combo.setCurrentText(item.arrow_type)
            type_combo.currentTextChanged.connect(
                lambda v, it=item: self._push_style(it, 'arrow_type', it.arrow_type, v)
            )
            self._form.addRow("Arrow type:", type_combo)

            # Arrowhead scale
            scale_spin = QDoubleSpinBox()
            scale_spin.setRange(0.1, 5.0)
            scale_spin.setValue(item.arrow_scale)
            scale_spin.setSingleStep(0.1)
            scale_spin.setDecimals(1)
            scale_spin.setSuffix("x")
            scale_spin.valueChanged.connect(
                lambda v, it=item: self._push_style(it, 'arrow_scale', it.arrow_scale, v)
            )
            self._form.addRow("Arrow size:", scale_spin)

            # Arrowhead extend
            extend_spin = QDoubleSpinBox()
            extend_spin.setRange(0.0, 50.0)
            extend_spin.setValue(item.arrow_extend)
            extend_spin.setSingleStep(1.0)
            extend_spin.setSuffix(" pt")
            extend_spin.valueChanged.connect(
                lambda v, it=item: self._push_style(it, 'arrow_extend', it.arrow_extend, v)
            )
            self._form.addRow("Arrow extend:", extend_spin)

        # Set as Default button for all shape types
        default_btn = QPushButton("Set as Default")
        default_btn.setToolTip("Use this shape's style as the default for new shapes")
        default_btn.clicked.connect(lambda checked=False, it=item: self._set_shape_defaults(it))
        self._form.addRow("", default_btn)

    def _set_shape_defaults(self, item) -> None:
        """Copy this shape/line's style to app-wide defaults."""
        from diagrammer.items.shape_item import LineItem, RectangleItem, ShapeItem
        from diagrammer.panels.settings_dialog import app_settings
        app_settings.default_shape_stroke_color = item.stroke_color
        app_settings.default_shape_stroke_width = item.stroke_width
        app_settings.default_shape_dash_style = item.dash_style
        if isinstance(item, ShapeItem):
            app_settings.default_shape_fill_color = item.fill_color
            if isinstance(item, RectangleItem):
                app_settings.default_shape_corner_radius = item.corner_radius
        if isinstance(item, LineItem):
            app_settings.default_shape_cap_style = item.cap_style
            app_settings.default_shape_arrow_type = item.arrow_type
            app_settings.default_shape_arrow_scale = item.arrow_scale
            app_settings.default_shape_arrow_extend = item.arrow_extend
        app_settings.save()

    # -- Annotation form --

    def _build_annotation_form(self, item) -> None:
        from diagrammer.items.annotation_item import FONT_FAMILIES
        self._form.addRow(QLabel("<b>Text Annotation</b>"))

        # Font family
        family_combo = QComboBox()
        family_combo.addItems(FONT_FAMILIES)
        current = item.font_family
        if current in FONT_FAMILIES:
            family_combo.setCurrentText(current)
        else:
            family_combo.addItem(current)
            family_combo.setCurrentText(current)
        family_combo.currentTextChanged.connect(
            lambda v, it=item: self._push_style(it, 'font_family', it.font_family, v)
        )
        self._form.addRow("Font:", family_combo)

        # Font size
        size_spin = QDoubleSpinBox()
        size_spin.setRange(4.0, 144.0)
        size_spin.setValue(item.font_size)
        size_spin.setSuffix(" pt")
        size_spin.setSingleStep(1.0)
        size_spin.valueChanged.connect(
            lambda v, it=item: self._push_style(it, 'font_size', it.font_size, v)
        )
        self._form.addRow("Size:", size_spin)

        # Bold / Italic
        bold_cb = QCheckBox("Bold")
        bold_cb.setChecked(item.font_bold)
        bold_cb.toggled.connect(
            lambda v, it=item: self._push_style(it, 'font_bold', it.font_bold, v)
        )
        self._form.addRow("", bold_cb)

        italic_cb = QCheckBox("Italic")
        italic_cb.setChecked(item.font_italic)
        italic_cb.toggled.connect(
            lambda v, it=item: self._push_style(it, 'font_italic', it.font_italic, v)
        )
        self._form.addRow("", italic_cb)

        # Text color
        color_btn = self._make_color_button(
            item.text_color,
            lambda c, it=item: self._push_style(it, 'text_color', it.text_color, c),
        )
        self._form.addRow("Color:", color_btn)

        # Math hint
        self._form.addRow(QLabel("<small>Wrap LaTeX in $...$ for math</small>"))

        # Set as Default button
        default_btn = QPushButton("Set as Default")
        default_btn.setToolTip("Use this annotation's style as the default for new annotations")
        default_btn.clicked.connect(lambda checked=False, it=item: self._set_annotation_defaults(it))
        self._form.addRow("", default_btn)

        # Position (live-updating)
        pos_x = QLabel(f"{item.pos().x():.1f}")
        self._form.addRow("X:", pos_x)
        pos_y = QLabel(f"{item.pos().y():.1f}")
        self._form.addRow("Y:", pos_y)

        self._live_widgets = {"pos_x": pos_x, "pos_y": pos_y}
        self._refresh_timer.start()

    def _set_annotation_defaults(self, item) -> None:
        """Copy this annotation's style to the app-wide defaults."""
        from diagrammer.panels.settings_dialog import app_settings
        app_settings.default_annotation_font = item.font_family
        app_settings.default_annotation_size = item.font_size
        app_settings.default_annotation_color = item.text_color
        app_settings.default_annotation_bold = item.font_bold
        app_settings.default_annotation_italic = item.font_italic
        app_settings.save()

    # -- Component isolation mode form --

    def _build_component_isolation_form(self, item) -> None:
        """Show element list with flash-to-identify and style controls."""
        from PySide6.QtWidgets import QListWidget, QListWidgetItem
        from diagrammer.items.shape_item import DASH_PATTERNS
        from diagrammer.models.svg_style_override import SvgElementStyleOverride

        self._form.addRow(QLabel(f"<b>{item.component_def.name}</b> — Edit Elements"))

        infos = item.get_element_infos()
        if not infos:
            self._form.addRow(QLabel("<small>No editable elements found</small>"))
            return

        # Element list — click to select, Shift+click for multi-select
        from PySide6.QtWidgets import QAbstractItemView, QListWidget, QListWidgetItem
        self._form.addRow(QLabel("<small>Select elements to edit (Shift+click for multi):</small>"))
        elem_list = QListWidget()
        elem_list.setMaximumHeight(150)
        elem_list.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        for info in infos:
            has_ovr = item.style_overrides.get(info.element_path) is not None
            label = f"{'● ' if has_ovr else ''}{info.label}"
            li = QListWidgetItem(label)
            li.setData(Qt.ItemDataRole.UserRole, info.element_path)
            if has_ovr:
                li.setForeground(QColor(0, 100, 200))
            elem_list.addItem(li)

        # Pre-select if item already has selected elements
        if item._selected_element_paths:
            for i in range(elem_list.count()):
                if elem_list.item(i).data(Qt.ItemDataRole.UserRole) in item._selected_element_paths:
                    elem_list.item(i).setSelected(True)

        def _on_selection_changed():
            selected_items = elem_list.selectedItems()
            if not selected_items:
                return
            paths = {si.data(Qt.ItemDataRole.UserRole) for si in selected_items}
            item._selected_element_paths = paths
            # Rebuild controls for the selected element(s)
            self._rebuild_isolation_controls(item, paths)
            # Flash the most recently clicked element
            current = elem_list.currentItem()
            if current:
                self._flash_element(item, current.data(Qt.ItemDataRole.UserRole))

        elem_list.itemSelectionChanged.connect(_on_selection_changed)
        self._form.addRow(elem_list)
        self._isolation_list = elem_list

        # Style controls placeholder — filled when element is selected
        self._isolation_controls_widget = QWidget()
        self._isolation_controls_layout = QFormLayout(self._isolation_controls_widget)
        self._isolation_controls_layout.setContentsMargins(0, 0, 0, 0)
        self._form.addRow(self._isolation_controls_widget)

        # If already selected, show controls
        if item._selected_element_paths:
            self._rebuild_isolation_controls(item, item._selected_element_paths)

    def _rebuild_isolation_controls(self, item, element_paths) -> None:
        """Rebuild the style controls for the selected element(s).

        Args:
            element_paths: A single path string or a set of path strings.
        """
        from diagrammer.models.svg_style_override import SvgElementStyleOverride

        layout = self._isolation_controls_layout
        while layout.rowCount() > 0:
            layout.removeRow(0)

        if isinstance(element_paths, str):
            paths = {element_paths}
        else:
            paths = set(element_paths)

        if not paths:
            return

        if len(paths) > 1:
            layout.addRow(QLabel(f"<b>{len(paths)} elements selected</b>"))

        # Collect effective values for all selected elements
        _FLASH_COLOR = "#ff2222"

        def _effective_val(path, prop, css_prop):
            ovr = item.style_overrides.get(path)
            val = getattr(ovr, prop, None) if ovr else None
            # Skip transient flash highlight values — fall through to CSS
            if val == _FLASH_COLOR:
                val = None
            if val is None:
                css = self._get_element_original_css(item, path)
                val = css.get(css_prop)
            return val

        def _with_default(val, default):
            return val if val is not None else default
        stroke_vals = {_with_default(_effective_val(p, 'stroke_color', 'stroke'), 'none') for p in paths}
        fill_vals = {_with_default(_effective_val(p, 'fill_color', 'fill'), '#000000') for p in paths}
        width_vals = set()
        for p in paths:
            w = _effective_val(p, 'stroke_width', 'stroke-width')
            if w:
                try:
                    width_vals.add(float(str(w).replace('px', '').replace('pt', '').strip()))
                except ValueError:
                    pass
            else:
                width_vals.add(3.0)
        cap_vals = {_effective_val(p, 'stroke_linecap', 'stroke-linecap') for p in paths}

        # For display: use common value if all same, otherwise show "mixed"
        stroke_mixed = len(stroke_vals) > 1
        fill_mixed = len(fill_vals) > 1
        width_mixed = len(width_vals) > 1
        cap_mixed = len(cap_vals) > 1

        stroke_val = next(iter(stroke_vals)) if not stroke_mixed else '#000000'
        fill_val = next(iter(fill_vals)) if not fill_mixed else '#000000'
        width_val = next(iter(width_vals)) if not width_mixed else 3.0
        cap_val = next(iter(cap_vals)) if not cap_mixed else None

        first_path = next(iter(paths))
        ovr = item.style_overrides.get(first_path) or SvgElementStyleOverride()

        # Stroke color (with "none" option)
        stroke_row = QWidget()
        stroke_layout = QHBoxLayout(stroke_row)
        stroke_layout.setContentsMargins(0, 0, 0, 0)
        stroke_layout.setSpacing(4)

        stroke_is_none = stroke_val == "none"
        current_stroke = QColor(stroke_val) if not stroke_is_none else QColor(0, 0, 0)
        if stroke_mixed:
            stroke_btn = QPushButton("Mixed")
            stroke_btn.setFixedSize(60, 24)
            stroke_btn.setStyleSheet("background: qlineargradient(x1:0,y1:0,x2:1,y2:0,"
                                     "stop:0 #ff0000,stop:0.5 #00ff00,stop:1 #0000ff);"
                                     "border:1px solid #888; color:white; font-weight:bold;")
            stroke_btn.clicked.connect(lambda: self._pick_isolation_color(
                item, paths, 'stroke_color', current_stroke))
        else:
            stroke_btn = self._make_color_button(
                current_stroke,
                lambda c, it=item, p=paths: self._set_isolation_style(it, p, 'stroke_color', c.name()),
                alpha=True,
                is_none=stroke_is_none,
            )
        stroke_layout.addWidget(stroke_btn)

        stroke_none_btn = QPushButton("None")
        stroke_none_btn.setFixedSize(40, 24)
        stroke_none_btn.clicked.connect(
            lambda checked=False, it=item, p=paths, btn=stroke_btn: (
                self._set_isolation_style(it, p, 'stroke_color', 'none'),
                btn.setStyleSheet(self._NONE_SWATCH_STYLE),
            )
        )
        stroke_layout.addWidget(stroke_none_btn)
        stroke_layout.addStretch()
        layout.addRow("Stroke:", stroke_row)

        # Fill color (with "none" option)
        fill_row = QWidget()
        fill_layout = QHBoxLayout(fill_row)
        fill_layout.setContentsMargins(0, 0, 0, 0)
        fill_layout.setSpacing(4)

        fill_is_none = (not fill_val) or fill_val == "none"
        current_fill = QColor(fill_val) if not fill_is_none else QColor(255, 255, 255, 0)
        if fill_mixed:
            fill_btn = QPushButton("Mixed")
            fill_btn.setFixedSize(60, 24)
            fill_btn.setStyleSheet("background: qlineargradient(x1:0,y1:0,x2:1,y2:0,"
                                   "stop:0 #ff0000,stop:0.5 #00ff00,stop:1 #0000ff);"
                                   "border:1px solid #888; color:white; font-weight:bold;")
            fill_btn.clicked.connect(lambda: self._pick_isolation_color(
                item, paths, 'fill_color', current_fill))
        else:
            fill_btn = self._make_color_button(
                current_fill,
                lambda c, it=item, p=paths: self._set_isolation_style(
                    it, p, 'fill_color',
                    c.name() if c.alpha() == 255 else f"rgba({c.red()},{c.green()},{c.blue()},{c.alphaF():.2f})"),
                alpha=True,
                is_none=fill_is_none,
            )
        fill_layout.addWidget(fill_btn)

        fill_none_btn = QPushButton("None")
        fill_none_btn.setFixedSize(40, 24)
        fill_none_btn.clicked.connect(
            lambda checked=False, it=item, p=paths, btn=fill_btn: (
                self._set_isolation_style(it, p, 'fill_color', 'none'),
                btn.setStyleSheet(self._NONE_SWATCH_STYLE),
            )
        )
        fill_layout.addWidget(fill_none_btn)
        fill_layout.addStretch()
        layout.addRow("Fill:", fill_row)

        # Stroke width
        width_spin = QDoubleSpinBox()
        width_spin.setRange(0.0, 20.0)
        width_spin.setValue(width_val)
        width_spin.setSuffix(" pt")
        width_spin.setSingleStep(0.5)
        width_spin.valueChanged.connect(
            lambda v, it=item, p=paths: self._set_isolation_style(it, p, 'stroke_width', v)
        )
        layout.addRow("Width:", width_spin)

        # Stroke linecap
        cap_combo = QComboBox()
        cap_combo.addItems(["(default)", "round", "butt", "square"])
        if cap_val:
            cap_combo.setCurrentText(cap_val)
        elif cap_mixed:
            cap_combo.setCurrentText("(default)")
        cap_combo.currentTextChanged.connect(
            lambda v, it=item, p=paths: self._set_isolation_style(
                it, p, 'stroke_linecap', None if v == "(default)" else v)
        )
        layout.addRow("End caps:", cap_combo)

        # Opacity
        opacity_spin = QDoubleSpinBox()
        opacity_spin.setRange(0.0, 1.0)
        opacity_spin.setValue(ovr.opacity if ovr.opacity is not None else 1.0)
        opacity_spin.setSingleStep(0.1)
        opacity_spin.setDecimals(2)
        opacity_spin.valueChanged.connect(
            lambda v, it=item, p=paths: self._set_isolation_style(
                it, p, 'opacity', v if v < 1.0 else None)
        )
        layout.addRow("Opacity:", opacity_spin)

        # Reset
        reset_btn = QPushButton("Reset to Default")
        reset_btn.clicked.connect(
            lambda checked=False, it=item, p=paths: self._reset_isolation_styles(it, p)
        )
        layout.addRow("", reset_btn)

    def _flash_element(self, item, element_path: str) -> None:
        """Flash an SVG element by toggling a bright highlight style.

        Temporarily overrides the element's stroke/fill to a bright color,
        then restores the original. Repeats 3 times for visibility.
        Uses a separate flash overlay dict so the real style overrides
        are never mutated — preventing stale flash colors from appearing
        in rebuilt controls.
        """
        from PySide6.QtCore import QTimer
        import copy
        from diagrammer.models.svg_style_override import SvgElementStyleOverride

        # Save the real override so we can restore after each flash-ON
        orig_ovr = item.style_overrides.get(element_path)
        saved_ovr = copy.deepcopy(orig_ovr) if orig_ovr else None

        flash_color = "#ff2222"
        count = [0]  # mutable counter for closure

        def _do_flash():
            if count[0] >= 6:
                # Final restore — put back the real override
                if saved_ovr:
                    item._style_overrides.overrides[element_path] = copy.deepcopy(saved_ovr)
                else:
                    item._style_overrides.overrides.pop(element_path, None)
                item._invalidate_renderers()
                return

            if count[0] % 2 == 0:
                # Flash ON — use a temporary override for visual only
                flash_ovr = copy.deepcopy(saved_ovr) if saved_ovr else SvgElementStyleOverride()
                flash_ovr.stroke_color = flash_color
                flash_ovr.fill_color = flash_color
                item._style_overrides.overrides[element_path] = flash_ovr
            else:
                # Flash OFF — restore the real override (re-read in case
                # the user changed it since the flash started)
                real_ovr = item.style_overrides.get(element_path)
                # Only restore saved if the current value is our flash override
                current_stroke = getattr(real_ovr, 'stroke_color', None) if real_ovr else None
                if current_stroke == flash_color:
                    if saved_ovr:
                        item._style_overrides.overrides[element_path] = copy.deepcopy(saved_ovr)
                    else:
                        item._style_overrides.overrides.pop(element_path, None)

            item._invalidate_renderers()
            count[0] += 1
            QTimer.singleShot(200, self, _do_flash)

        _do_flash()

    def _get_element_original_css(self, item, element_path: str) -> dict[str, str]:
        """Read the original CSS properties for an SVG element from the component's SVG file."""
        import re
        import xml.etree.ElementTree as ET2

        from diagrammer.io.svg_parse import parse_svg

        def _strip_ns(tag):
            return tag.split("}", 1)[1] if "}" in tag else tag

        try:
            tree = parse_svg(item.component_def.svg_path)
            root = tree.getroot()
        except (OSError, ET2.ParseError) as exc:
            logger.debug("Failed to parse SVG for style extraction: %s", exc)
            return {}

        # Parse CSS classes
        css_classes: dict[str, dict[str, str]] = {}
        for elem in root.iter():
            if _strip_ns(elem.tag) == "style" and elem.text:
                for m in re.finditer(r'([^{}]+)\{([^}]+)\}', elem.text):
                    props = {}
                    for pm in re.finditer(r'([\w-]+)\s*:\s*([^;]+)', m.group(2)):
                        props[pm.group(1).strip()] = pm.group(2).strip()
                    for cm in re.finditer(r'\.([\w-]+)', m.group(1)):
                        css_classes.setdefault(cm.group(1), {}).update(props)

        # Walk to find the element by path
        for layer_id in ("artwork", "leads", "leads-left", "leads-right",
                         "leads-top", "leads-bottom"):
            layer = None
            for elem in root.iter():
                if _strip_ns(elem.tag) == "g" and elem.get("id") == layer_id:
                    layer = elem
                    break
            if layer is None:
                continue

            from diagrammer.models.svg_element_info import _LEAF_TAGS
            result = self._walk_for_css(layer, layer_id, element_path, css_classes, _LEAF_TAGS)
            if result is not None:
                return result
        return {}

    def _walk_for_css(self, elem, path_prefix, target_path, css_classes, leaf_tags) -> dict[str, str] | None:
        """Walk SVG tree to find element at target_path and return its CSS properties."""
        import re

        def _strip_ns(tag):
            return tag.split("}", 1)[1] if "}" in tag else tag

        child_idx = 0
        for child in elem:
            tag = _strip_ns(child.tag)
            child_path = f"{path_prefix}/{child_idx}"
            if tag == "g":
                result = self._walk_for_css(child, child_path, target_path, css_classes, leaf_tags)
                if result is not None:
                    return result
            elif tag in leaf_tags and child_path == target_path:
                props: dict[str, str] = {}
                for cls in child.get("class", "").split():
                    if cls in css_classes:
                        props.update(css_classes[cls])
                for attr in ("stroke", "fill", "stroke-width", "stroke-linecap",
                             "stroke-linejoin", "opacity"):
                    val = child.get(attr)
                    if val:
                        props[attr] = val
                existing = child.get("style", "")
                if existing:
                    for pm in re.finditer(r'([\w-]+)\s*:\s*([^;]+)', existing):
                        props[pm.group(1).strip()] = pm.group(2).strip()
                return props
            child_idx += 1
        return None

    def _pick_isolation_color(self, item, paths, prop, initial_color) -> None:
        """Open color picker for mixed-color multi-selection."""
        from PySide6.QtWidgets import QColorDialog
        c = QColorDialog.getColor(initial_color, self, "Choose Color",
                                  QColorDialog.ColorDialogOption.ShowAlphaChannel)
        if c.isValid():
            if prop == 'fill_color':
                val = c.name() if c.alpha() == 255 else f"rgba({c.red()},{c.green()},{c.blue()},{c.alphaF():.2f})"
            else:
                val = c.name()
            self._set_isolation_style(item, paths, prop, val)
            # Rebuild controls to show the new uniform color
            self._rebuild_isolation_controls(item, paths)

    def _set_isolation_style(self, item, paths: set, prop: str, value) -> None:
        """Apply a style property to all selected sub-elements (undoable)."""
        from diagrammer.commands.svg_style_command import ChangeSvgStyleCommand
        if self._scene and hasattr(self._scene, 'undo_stack'):
            self._scene.undo_stack.beginMacro(f"Set {prop}")
        for path in paths:
            old_val = item.get_element_style(path, prop)
            if old_val != value:
                cmd = ChangeSvgStyleCommand(item, path, prop, old_val, value)
                if self._scene and hasattr(self._scene, 'undo_stack'):
                    self._scene.undo_stack.push(cmd)
                else:
                    item.set_element_style(path, prop, value)
        if self._scene and hasattr(self._scene, 'undo_stack'):
            self._scene.undo_stack.endMacro()

    def _reset_isolation_styles(self, item, paths: set) -> None:
        """Clear all style overrides on selected sub-elements (undoable)."""
        from diagrammer.commands.svg_style_command import ChangeSvgStyleCommand
        from diagrammer.models.svg_style_override import SvgElementStyleOverride
        if self._scene and hasattr(self._scene, 'undo_stack'):
            self._scene.undo_stack.beginMacro("Reset styles")
        for path in paths:
            ovr = item.style_overrides.get(path)
            if ovr and not ovr.is_empty():
                for prop in ('stroke_color', 'fill_color', 'stroke_width',
                             'stroke_dasharray', 'stroke_linecap', 'opacity'):
                    old_val = getattr(ovr, prop, None)
                    if old_val is not None:
                        cmd = ChangeSvgStyleCommand(item, path, prop, old_val, None)
                        if self._scene and hasattr(self._scene, 'undo_stack'):
                            self._scene.undo_stack.push(cmd)
        if self._scene and hasattr(self._scene, 'undo_stack'):
            self._scene.undo_stack.endMacro()
        self.update_for_selection(self._scene)

    # -- Multi-selection form --

    def _build_multi_form(self, items: list) -> None:
        """Show shared editable properties for multiple selected items."""
        from diagrammer.items.annotation_item import AnnotationItem, FONT_FAMILIES
        from diagrammer.items.connection_item import ConnectionItem
        self._form.addRow(QLabel(f"<b>{len(items)} items selected</b>"))

        # Connections
        conns = [i for i in items if isinstance(i, ConnectionItem)]
        if conns:
            self._form.addRow(QLabel(f"{len(conns)} connection(s)"))

            width_spin = QDoubleSpinBox()
            width_spin.setRange(0.5, 20.0)
            width_spin.setValue(conns[0].line_width)
            width_spin.setSuffix(" pt")
            width_spin.setSingleStep(0.5)
            def set_all_width(v):
                if self._scene and hasattr(self._scene, 'undo_stack'):
                    self._scene.undo_stack.beginMacro("Set width")
                for c in conns:
                    self._push_wire_style(c, 'line_width', v)
                if self._scene and hasattr(self._scene, 'undo_stack'):
                    self._scene.undo_stack.endMacro()
            width_spin.valueChanged.connect(set_all_width)
            self._form.addRow("Width:", width_spin)

            radius_spin = QDoubleSpinBox()
            radius_spin.setRange(0.0, 50.0)
            radius_spin.setValue(conns[0].corner_radius)
            radius_spin.setSuffix(" pt")
            radius_spin.setSingleStep(1.0)
            def set_all_radius(v):
                if self._scene and hasattr(self._scene, 'undo_stack'):
                    self._scene.undo_stack.beginMacro("Set corner radius")
                for c in conns:
                    self._push_style(c, 'corner_radius', c.corner_radius, v)
                if self._scene and hasattr(self._scene, 'undo_stack'):
                    self._scene.undo_stack.endMacro()
            radius_spin.valueChanged.connect(set_all_radius)
            self._form.addRow("Corner radius:", radius_spin)

            color_btn = self._make_color_button(
                conns[0].line_color,
                lambda c: self._set_all_color(conns, c),
            )
            self._form.addRow("Color:", color_btn)

        # Annotations
        annots = [i for i in items if isinstance(i, AnnotationItem)]
        if annots:
            self._form.addRow(QLabel(f"{len(annots)} annotation(s)"))

            family_combo = QComboBox()
            family_combo.addItems(FONT_FAMILIES)
            current = annots[0].font_family
            if current in FONT_FAMILIES:
                family_combo.setCurrentText(current)
            else:
                family_combo.addItem(current)
                family_combo.setCurrentText(current)
            def set_all_font(v):
                if self._scene and hasattr(self._scene, 'undo_stack'):
                    self._scene.undo_stack.beginMacro("Set font")
                for a in annots:
                    self._push_style(a, 'font_family', a.font_family, v)
                if self._scene and hasattr(self._scene, 'undo_stack'):
                    self._scene.undo_stack.endMacro()
            family_combo.currentTextChanged.connect(set_all_font)
            self._form.addRow("Font:", family_combo)

            size_spin = QDoubleSpinBox()
            size_spin.setRange(4.0, 144.0)
            size_spin.setValue(annots[0].font_size)
            size_spin.setSuffix(" pt")
            size_spin.setSingleStep(1.0)
            def set_all_size(v):
                if self._scene and hasattr(self._scene, 'undo_stack'):
                    self._scene.undo_stack.beginMacro("Set font size")
                for a in annots:
                    self._push_style(a, 'font_size', a.font_size, v)
                if self._scene and hasattr(self._scene, 'undo_stack'):
                    self._scene.undo_stack.endMacro()
            size_spin.valueChanged.connect(set_all_size)
            self._form.addRow("Size:", size_spin)

            color_btn = self._make_color_button(
                annots[0].text_color,
                lambda c: self._set_all_annot_color(annots, c),
            )
            self._form.addRow("Color:", color_btn)

    def _set_all_annot_color(self, annots, color) -> None:
        if self._scene and hasattr(self._scene, 'undo_stack'):
            self._scene.undo_stack.beginMacro("Set annotation color")
        for a in annots:
            self._push_style(a, 'text_color', a.text_color, color)
        if self._scene and hasattr(self._scene, 'undo_stack'):
            self._scene.undo_stack.endMacro()

    def _set_all_color(self, conns, color) -> None:
        if self._scene and hasattr(self._scene, 'undo_stack'):
            self._scene.undo_stack.beginMacro("Set color")
        for c in conns:
            self._push_style(c, 'line_color', c.line_color, color)
        if self._scene and hasattr(self._scene, 'undo_stack'):
            self._scene.undo_stack.endMacro()

    _NONE_SWATCH_STYLE = (
        "background: qlineargradient(x1:0,y1:0,x2:1,y2:1,"
        "stop:0 white,stop:0.42 white,stop:0.43 red,"
        "stop:0.57 red,stop:0.58 white,stop:1 white);"
        "border: 1px solid #888;"
    )

    def _make_color_button(self, color: QColor, callback, alpha: bool = False,
                           is_none: bool = False) -> QPushButton:
        btn = QPushButton()
        btn.setFixedSize(60, 24)
        if is_none:
            btn.setStyleSheet(self._NONE_SWATCH_STYLE)
        else:
            btn.setStyleSheet(f"background-color: {color.name()}; border: 1px solid #888;")

        def pick():
            opts = QColorDialog.ColorDialogOption.ShowAlphaChannel if alpha else QColorDialog.ColorDialogOption(0)
            c = QColorDialog.getColor(color, self, "Choose Color", opts)
            if c.isValid():
                btn.setStyleSheet(f"background-color: {c.name()}; border: 1px solid #888;")
                callback(c)

        btn.clicked.connect(pick)
        return btn
