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
        # Label text typed in this panel is shown on the canvas as it is
        # typed: at once for plain text, after a pause for math (rendering
        # through matplotlib on every keystroke would stall typing). Nothing
        # reaches the undo stack until the edit is committed.
        from diagrammer.items.label_item import MATH_PREVIEW_DELAY_MS
        self._label_preview_timer = QTimer(self)
        self._label_preview_timer.setSingleShot(True)
        self._label_preview_timer.setInterval(MATH_PREVIEW_DELAY_MS)
        self._label_preview_timer.timeout.connect(self._flush_label_preview)
        self._pending_label_preview = None   # (label item, text)
        self._previewing_labels: list = []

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

    #: Hand-editing one of these on a wire makes it "Custom": it drops its
    #: wire-style key, so a later document edit of that style leaves it be.
    _STYLE_LOOK_PROPS = ("line_width", "line_color", "corner_radius", "dash")

    def _push_style(self, item, prop: str, old_val, new_val) -> None:
        """Push an undoable style change onto the scene's undo stack."""
        if old_val == new_val:
            return
        from diagrammer.commands.style_command import ChangeStyleCommand
        if self._scene and hasattr(self._scene, 'undo_stack'):
            stack = self._scene.undo_stack
            key = getattr(item, 'wire_style', None)
            if key and prop in self._STYLE_LOOK_PROPS:
                stack.beginMacro(f"Change {prop}")
                try:
                    stack.push(ChangeStyleCommand(item, prop, old_val, new_val))
                    stack.push(ChangeStyleCommand(item, 'wire_style', key, None))
                finally:
                    stack.endMacro()
                return
            stack.push(ChangeStyleCommand(item, prop, old_val, new_val))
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
        self._end_label_previews()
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
        self._add_wire_style_rows([item])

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

    # -- Wire styles (modes phase 2) --

    def _add_wire_style_rows(self, conns: list) -> None:
        """"Style" (the presets the wires' mode offers) and "Line" (the
        pattern alone). A style applies all it sets; a pattern, like any
        hand edit of the look, makes the wire Custom."""
        from diagrammer.commands.wire_style_command import styles_offered
        from diagrammer.modes.wire_styles import DASH_PATTERNS, pattern_name
        if self._scene is None:
            return
        try:
            offered: list = []
            for c in conns:
                for key, st in styles_offered(self._scene, c):
                    if all(k != key for k, _s in offered):
                        offered.append((key, st))
        except Exception:  # a broken user manifest: no picker, no crash
            logger.exception("wire styles unavailable")
            offered = []
        keys = {c.wire_style for c in conns}
        modes = {k.split("/")[0] for k, _s in offered}

        style_combo = QComboBox()
        style_combo.setToolTip(
            "The wire styles of the mode this wire starts in. Edit them "
            "for this document under Routing ▸ Wire Styles…")
        for key, st in offered:
            label = st.name if len(modes) < 2 else f"{st.name} ({key.split('/')[0]})"
            style_combo.addItem(label, key)
        current = next(iter(keys)) if len(keys) == 1 else None
        idx = style_combo.findData(current) if current else -1
        if idx < 0:
            style_combo.addItem("Custom" if len(keys) == 1 else "Mixed", None)
            idx = style_combo.count() - 1
        style_combo.setCurrentIndex(idx)
        style_combo.activated.connect(
            lambda i, cb=style_combo, cs=list(conns): self._apply_wire_style(
                cs, cb.itemData(i)))
        self._form.addRow("Style:", style_combo)

        line_combo = QComboBox()
        for name, dash in DASH_PATTERNS:
            line_combo.addItem(name, dash)
        dashes = {tuple(c.dash) for c in conns}
        name = pattern_name(next(iter(dashes))) if len(dashes) == 1 else None
        if name is None:
            line_combo.addItem("Custom" if len(dashes) == 1 else "Mixed", None)
            line_combo.setCurrentIndex(line_combo.count() - 1)
        else:
            line_combo.setCurrentText(name)
        line_combo.setToolTip("Line pattern. Dashes are drawn with round caps.")
        line_combo.activated.connect(
            lambda i, cb=line_combo, cs=list(conns): self._set_wire_dash(
                cs, cb.itemData(i)))
        self._form.addRow("Line:", line_combo)

    def _apply_wire_style(self, conns: list, key) -> None:
        if not key or self._scene is None:
            return
        from diagrammer.commands.wire_style_command import apply_wire_style
        if apply_wire_style(self._scene, conns, key):
            self._refresh_later()

    def _set_wire_dash(self, conns: list, dash) -> None:
        if dash is None or self._scene is None:
            return
        dash = tuple(dash)
        todo = [c for c in conns if tuple(c.dash) != dash]
        if not todo:
            return
        stack = self._scene.undo_stack
        stack.beginMacro("Set line pattern")
        try:
            for c in todo:
                self._push_style(c, 'dash', c.dash, dash)
        finally:
            stack.endMacro()
        self._refresh_later()

    def _refresh_later(self) -> None:
        """Rebuild the form once control returns to the event loop. Never
        from inside a combo's own signal: rebuilding deletes the combo
        mid-emission, and Qt then crashes the app touching it."""
        def run():
            if self._scene is not None:
                self.update_for_selection(self._scene)
        QTimer.singleShot(0, self, run)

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

        edit_btn = QPushButton("Edit Part\u2026")
        edit_btn.setToolTip("Restyle this placed part's elements (or double-click it)")

        def _open_editor(_checked=False, it=item):
            from diagrammer.panels.part_editor import open_part_editor
            open_part_editor(it, self.window())

        edit_btn.clicked.connect(_open_editor)
        self._form.addRow("", edit_btn)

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
            from diagrammer.items.annotation_item import FONT_FAMILIES
            family = QComboBox()
            family.addItem(f"Default ({label.default_family})", None)
            for fam in FONT_FAMILIES:
                family.addItem(fam, fam)
            if st.font is not None and family.findData(st.font) < 0:
                family.addItem(st.font, st.font)
            family.setCurrentIndex(family.findData(st.font))
            # Font names are long; don't let the menu squeeze the text field.
            family.setSizeAdjustPolicy(
                QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
            family.setMinimumContentsLength(10)
            family.setToolTip(
                "Label font on this part. Default follows the library's font "
                f"({label.default_family})")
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
            lay.addWidget(family)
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
            # Live: the canvas follows the field as it is typed in.
            edit.textChanged.connect(
                lambda it=item, n=name, e=edit: self._preview_label_text(
                    it, n, e.text()))
            size.valueChanged.connect(
                lambda v, it=item, n=name: change_label(
                    it, n, "Label Size",
                    size=None if abs(v - it.labels[n].default_size) < 1e-6 else float(v)))
            family.currentIndexChanged.connect(
                lambda _i, it=item, n=name, c=family: change_label(
                    it, n, "Label Font", font=c.currentData()))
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

    # -- Live label preview --

    def _preview_label_text(self, item, name, text) -> None:
        from diagrammer.items.annotation_item import _has_any_math
        label = item.labels.get(name)
        if label is None or item.scene() is None:
            return
        if label not in self._previewing_labels:
            self._previewing_labels.append(label)
        if _has_any_math(text) or _has_any_math(label.shown_text):
            self._pending_label_preview = (label, text)
            self._label_preview_timer.start()
        else:
            self._pending_label_preview = None
            self._label_preview_timer.stop()
            label.preview_text(text)

    def _flush_label_preview(self) -> None:
        # A timer slot: never let an exception escape into Qt (CLAUDE.md).
        try:
            pending, self._pending_label_preview = self._pending_label_preview, None
            if pending is None:
                return
            label, text = pending
            if label.scene() is not None:
                label.preview_text(text)
        except Exception:
            logger.debug("Label preview failed", exc_info=True)

    def _end_label_previews(self) -> None:
        """Put every label previewed from this panel back to its own text
        (a selection change or rebuild with an edit still uncommitted)."""
        self._label_preview_timer.stop()
        self._pending_label_preview = None
        labels, self._previewing_labels = self._previewing_labels, []
        for label in labels:
            try:
                if label.is_previewing:
                    label.preview_text(None)
            except RuntimeError:     # the C++ item is gone
                continue

    def _edit_label_text(self, item, name, text, show_box) -> None:
        """Typing new text implies the user wants to see it."""
        from diagrammer.commands.label_command import change_label
        label = item.labels.get(name)
        if label is None:
            return
        self._label_preview_timer.stop()
        self._pending_label_preview = None
        if label in self._previewing_labels:
            self._previewing_labels.remove(label)
        if text == label.text:
            label.preview_text(None)
            return
        # Drop the preview first so the command records the real old state;
        # setting the new state redraws the label.
        label.clear_preview()
        if not change_label(item, name, "Edit Label", text=text, shown=True):
            label.redraw()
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
            self._add_wire_style_rows(conns)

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
