"""PropertiesPanel — shows and edits properties of the selected item."""

from __future__ import annotations

import logging
from dataclasses import replace

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QCheckBox,
    QColorDialog,
    QComboBox,
    QDockWidget,
    QDoubleSpinBox,
    QFormLayout,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from diagrammer.panels.color_swatches import get_color, swatch_css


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

    def _push_style(self, item, prop: str, old_val, new_val) -> None:
        """Push an undoable style change onto the scene's undo stack."""
        if old_val == new_val:
            return
        from diagrammer.commands.style_command import ChangeStyleCommand
        if self._scene and hasattr(self._scene, 'undo_stack'):
            self._scene.undo_stack.push(
                ChangeStyleCommand(item, prop, old_val, new_val))
        else:
            # Fallback: direct mutation
            setattr(item, prop, new_val)
            item.update()
        self._refresh_style_state()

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
        self._style_ui = {}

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

    # -- Cable rows (a wire drawn as a coax or twisted pair) --

    def _add_cable_rows(self, group, item) -> None:
        """Cable: none / coax / twisted pair, its size and outline, and a
        coax's two end styles. items/cable_wire.py."""
        from diagrammer.items import cable_render as cr
        from diagrammer.items.cable_wire import (
            COAX,
            DEFAULT_OUTLINE,
            DEFAULT_SIZE,
            TWISTED_PAIR,
            CableLook,
            swap_cable_ends,
        )
        look = item.cable
        kind_combo = QComboBox()
        kinds = (("None", None), ("Coax", COAX), ("Twisted pair", TWISTED_PAIR))
        for text, kind in kinds:
            kind_combo.addItem(text, kind)
        kind_combo.setCurrentIndex([k for _t, k in kinds].index(
            look.kind if look is not None else None))
        kind_combo.setToolTip(
            "Draw this wire as a cable. Its width is then the centre pin's "
            "(coax) or the strands' (twisted pair).")

        def set_kind(_i, it=item, cb=kind_combo):
            kind = cb.currentData()
            old = it.cable
            new = None if kind is None else CableLook(
                kind=kind, size=DEFAULT_SIZE[kind], outline=DEFAULT_OUTLINE)
            if (old is None) != (new is None) or (old and new and old.kind != new.kind):
                self._push_style(it, 'cable', old, new)
                self.update_for_selection(self._scene)
        kind_combo.currentIndexChanged.connect(set_kind)
        group.addRow("Cable:", kind_combo)
        if look is None:
            return

        size_spin = QDoubleSpinBox()
        size_spin.setRange(2.0, 200.0)
        size_spin.setDecimals(1)
        size_spin.setValue(look.size)
        size_spin.setSuffix(" pt")
        size_spin.setToolTip(
            "Coax: diameter, outline centre to centre (thin 15, med 27.2, "
            "fat 37.4). Twisted pair: the full swing of the twist.")
        size_spin.valueChanged.connect(
            lambda v, it=item: self._push_style(
                it, 'cable', it.cable, replace(it.cable, size=float(v))))
        group.addRow("Size:", size_spin)

        if look.kind != COAX:
            return
        outline_spin = QDoubleSpinBox()
        outline_spin.setRange(0.1, 10.0)
        outline_spin.setSingleStep(0.1)
        outline_spin.setValue(look.outline)
        outline_spin.setSuffix(" pt")
        outline_spin.setToolTip("Weight of the coax's outline")
        outline_spin.valueChanged.connect(
            lambda v, it=item: self._push_style(
                it, 'cable', it.cable, replace(it.cable, outline=float(v))))
        group.addRow("Outline:", outline_spin)

        def set_color(field, c, it=item):
            self._push_style(it, 'cable', it.cable,
                             replace(it.cable, **{field: QColor(c).name().lower()}))

        fill_btn = self._make_color_button(
            QColor(look.fill or cr.PAPER_COAX.fill),
            lambda c: set_color("fill", c))
        fill_btn.setToolTip("The coax body's fill")
        group.addRow("Fill:", fill_btn)
        oc_btn = self._make_color_button(
            QColor(look.outline_color or item.line_color.name()),
            lambda c: set_color("outline_color", c))
        oc_btn.setToolTip("The coax's outline colour (unset: the wire's "
                          "colour, which the centre pin always takes)")
        group.addRow("Outline color:", oc_btn)
        if look.fill or look.outline_color:
            reset_btn = QPushButton("Default Colors")
            reset_btn.setToolTip("Grey body, outline in the wire's colour")
            reset_btn.clicked.connect(
                lambda _c=False, it=item: (
                    self._push_style(it, 'cable', it.cable, replace(
                        it.cable, fill=None, outline_color=None)),
                    self.update_for_selection(self._scene)))
            group.addRow("", reset_btn)

        names = (("Face (dielectric)", cr.END_FACE), ("Back", cr.END_BACK),
                 ("Cut", cr.END_CUT))
        for idx, label in ((0, "Start end:"), (1, "Finish end:")):
            combo = QComboBox()
            for text, style in names:
                combo.addItem(text, style)
            combo.setCurrentIndex([s for _t, s in names].index(item.cable_ends[idx]))
            combo.currentIndexChanged.connect(
                lambda _i, it=item, i=idx, cb=combo:
                self._set_cable_end(it, i, cb.currentData()))
            group.addRow(label, combo)
        swap_btn = QPushButton("Swap Ends")
        swap_btn.setToolTip("Swap the two ends' styles (F)")
        swap_btn.clicked.connect(
            lambda _c=False, it=item: (swap_cable_ends(self._scene, [it]),
                                       self.update_for_selection(self._scene)))
        group.addRow("", swap_btn)
        if item.arrows:
            clear_btn = QPushButton("Remove All Breaks")
            clear_btn.clicked.connect(
                lambda _c=False, it=item: it._push_arrows_change(it.arrows, []))
            group.addRow("", clear_btn)

    def _set_cable_end(self, cable, index: int, style: str) -> None:
        new = list(cable.cable_ends)
        new[index] = style
        self._push_style(cable, 'cable_ends', cable.cable_ends, tuple(new))

    # -- Connection form --

    def _build_connection_form(self, item) -> None:
        self._form.addRow(QLabel("<b>Connection</b>"))
        group = self._add_wire_style_rows([item])

        self._add_line_row(group, [item])

        width_spin = QDoubleSpinBox()
        width_spin.setRange(0.5, 20.0)
        width_spin.setValue(item.line_width)
        width_spin.setSuffix(" pt")
        width_spin.setSingleStep(0.5)
        width_spin.valueChanged.connect(
            lambda v, it=item: self._push_wire_style(it, 'line_width', v)
        )
        group.addRow("Width:", width_spin)

        radius_spin = QDoubleSpinBox()
        radius_spin.setRange(0.0, 200.0)
        radius_spin.setValue(item.corner_radius)
        radius_spin.setSuffix(" pt")
        radius_spin.setSingleStep(1.0)
        radius_spin.valueChanged.connect(
            lambda v, it=item: self._push_style(it, 'corner_radius', it.corner_radius, v)
        )
        group.addRow("Corner radius:", radius_spin)

        color_btn = self._make_color_button(
            item.line_color,
            lambda c, it=item: self._push_wire_style(it, 'line_color', c),
        )
        group.addRow("Color:", color_btn)

        # Routing mode
        from diagrammer.items.connection_item import ROUTINGS, WIRE_HEADS
        mode_combo = QComboBox()
        mode_combo.addItems(list(ROUTINGS))
        mode_combo.setCurrentText(item.routing_mode)
        mode_combo.setToolTip(
            "ortho: horizontal and vertical runs; ortho_45: with 45° "
            "diagonals; direct: straight between waypoints; curve: smooth, "
            "leaving each port along its lead (drag the round handles of a "
            "selected curve to bend it, double-click one to reset it)")
        mode_combo.currentTextChanged.connect(
            lambda v, it=item: self._push_style(it, 'routing_mode', it.routing_mode, v)
        )
        group.addRow("Routing:", mode_combo)

        heads_combo = QComboBox()
        heads_combo.addItems(list(WIRE_HEADS))
        heads_combo.setCurrentText(item.heads)
        heads_combo.setToolTip(
            "Arrowheads at the wire's ends: none, at the end it was drawn "
            "to, at the start, or both")
        heads_combo.currentTextChanged.connect(
            lambda v, it=item: self._push_style(it, 'heads', it.heads, v)
        )
        group.addRow("Arrowheads:", heads_combo)
        if item.is_cable:
            heads_combo.setEnabled(False)
            heads_combo.setToolTip("A cable draws its own ends")
        self._add_cable_rows(group, item)

        # Regularize Wiring (#47): say when this wire differs from its
        # leads. A wire with a style says it with "Name*" instead.
        self._wire_note = QLabel()
        self._wire_note.setWordWrap(True)
        self._wire_note.setStyleSheet("color: #b8860b;")
        self._wire_match_btn = QPushButton("Match Leads")
        self._wire_match_btn.setToolTip(
            "Give this wire the width and colour of the leads it connects")
        self._wire_match_btn.clicked.connect(
            lambda checked=False, it=item, w=width_spin: self._match_leads(it, w))
        group.addRow(self._wire_note)
        group.addRow("", self._wire_match_btn)
        self._refresh_wire_note(item)

        # "* Style modified. Not saved", Save Style…, Delete Style…
        ui = self._style_ui
        ui["note"] = QLabel("* Style modified. Not saved.")
        ui["note"].setStyleSheet("color: #b8860b;")
        ui["save"] = QPushButton("Save Style…")
        ui["save"].setToolTip(
            "Save this wire's look as a wire style (keep the name to update "
            "the style, or give a new one). Saved styles are offered in "
            "every diagram; Settings ▸ Line Styles resets them.")
        ui["save"].clicked.connect(
            lambda _c=False, it=item: self._save_style(it))
        ui["delete"] = QPushButton("Delete Style…")
        ui["delete"].setToolTip("Remove this style from the list. Wires that "
                                "use it keep how they look.")
        ui["delete"].clicked.connect(
            lambda _c=False, it=item: self._delete_style(it))
        buttons = QHBoxLayout()
        buttons.addWidget(ui["save"])
        buttons.addWidget(ui["delete"])
        group.addRow(ui["note"])
        group.addRow(buttons)
        self._refresh_style_state()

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

    def _add_wire_style_rows(self, conns: list) -> QFormLayout:
        """The "Style" picker, and an outlined, indented box under it for
        the settings that belong to the style; returns the box's form, for
        the caller's rows. A wire changed since it took its style shows
        "Name*"; picking the style again drops the changes."""
        from PySide6.QtWidgets import QGroupBox
        self._style_ui = {"conns": list(conns)}
        combo = QComboBox()
        combo.setToolTip(
            "The wire styles of the mode this wire starts in. A * means the "
            "wire was changed since; pick the style again to undo that.")
        combo.activated.connect(
            lambda i, cb=combo, cs=list(conns): self._apply_wire_style(
                cs, cb.itemData(i)))
        self._style_ui["combo"] = combo
        self._form.addRow("Style:", combo)

        box = QGroupBox()
        form = QFormLayout(box)
        form.setContentsMargins(14, 8, 8, 8)
        row = QHBoxLayout()
        row.setContentsMargins(12, 0, 0, 0)        # indent under "Style"
        row.addWidget(box)
        self._form.addRow(row)
        return form

    def _offered_styles(self, conns: list) -> list:
        from diagrammer.commands.wire_style_command import styles_offered
        offered: list = []
        try:
            for c in conns:
                for key, st in styles_offered(self._scene, c):
                    if all(k != key for k, _s in offered):
                        offered.append((key, st))
        except Exception:  # a broken user manifest: no picker, no crash
            logger.exception("wire styles unavailable")
        return offered

    def _refresh_style_state(self) -> None:
        """Bring the Style picker and the modified note up to date with
        the wires (after any edit, without rebuilding the form)."""
        ui = getattr(self, "_style_ui", None)
        if not ui or self._scene is None or "combo" not in ui:
            return
        from diagrammer.commands.wire_style_command import style_state
        conns = ui["conns"]
        combo = ui["combo"]
        offered = self._offered_styles(conns)
        modes = {k.split("/")[0] for k, _s in offered}
        keys = {c.wire_style for c in conns}
        current = next(iter(keys)) if len(keys) == 1 else None
        modified = False
        known = False
        try:
            for c in conns:
                st, mod = style_state(self._scene, c)
                known = known or st is not None
                modified = modified or mod
        except Exception:
            logger.exception("wire style state unavailable")
        combo.blockSignals(True)
        combo.clear()
        for key, st in offered:
            label = st.name if len(modes) < 2 else f"{st.name} ({key.split('/')[0]})"
            if key == current and modified:
                label += "*"
            combo.addItem(label, key)
        idx = combo.findData(current) if current else -1
        if idx < 0:
            combo.addItem("Custom" if len(keys) == 1 else "Mixed", None)
            idx = combo.count() - 1
        combo.setCurrentIndex(idx)
        combo.blockSignals(False)
        line = ui.get("line")
        if line is not None:
            from diagrammer.modes.wire_styles import pattern_name
            dashes = {tuple(c.dash) for c in conns}
            name = pattern_name(next(iter(dashes))) if len(dashes) == 1 else None
            line.blockSignals(True)
            extra = line.findData("custom")
            if extra >= 0:
                line.removeItem(extra)
            if name is None:
                if len(dashes) == 1:
                    text = "Custom (" + ", ".join(
                        f"{v:g}" for v in next(iter(dashes))) + ")"
                else:
                    text = "Mixed"
                # Above "Custom…", which stays last.
                line.insertItem(line.count() - 1, text, "custom")
                line.setCurrentIndex(line.count() - 2)
            else:
                line.setCurrentText(name)
            line.blockSignals(False)
        if "note" in ui:
            single = len(conns) == 1
            ui["note"].setVisible(single and modified)
            ui["save"].setVisible(single)
            ui["delete"].setVisible(single)
            st = None
            if single and known:
                st, _m = style_state(self._scene, conns[0])
            ui["delete"].setEnabled(st is not None and not st.default)
            ui["delete"].setToolTip(
                "The mode's default style can't be deleted."
                if st is not None and st.default else
                "Remove this style from the list. Wires that use it keep "
                "how they look.")
        if len(conns) == 1:
            self._refresh_wire_note(conns[0])

    def _add_line_row(self, form: QFormLayout, conns: list) -> None:
        """"Line": the pattern alone (a hand edit, so the style gets a *)."""
        from diagrammer.modes.wire_styles import DASH_PATTERNS
        line_combo = QComboBox()
        for name, dash in DASH_PATTERNS:
            line_combo.addItem(name, dash)
        line_combo.addItem("Custom\u2026", "ask")
        line_combo.setToolTip(
            "Line pattern. Dashes are drawn with round caps. Custom\u2026 "
            "takes dash and gap lengths in wire widths.")
        line_combo.activated.connect(
            lambda i, cb=line_combo, cs=list(conns): self._set_wire_dash(
                cs, cb.itemData(i)))
        self._style_ui["line"] = line_combo
        form.addRow("Line:", line_combo)
        self._refresh_style_state()

    def _apply_wire_style(self, conns: list, key) -> None:
        if not key or self._scene is None:
            return
        from diagrammer.commands.wire_style_command import apply_wire_style
        if apply_wire_style(self._scene, conns, key):
            self._refresh_later()

    def _set_wire_dash(self, conns: list, dash) -> None:
        if dash == "ask":
            # After the popup has closed: the dialog is modal, and the
            # combo is rebuilt when it is done.
            QTimer.singleShot(0, self, lambda cs=list(conns):
                              self._ask_custom_dash(cs))
            return
        if dash is None or dash == "custom" or self._scene is None:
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

    def _ask_custom_dash(self, conns: list) -> None:
        """Line ▸ Custom…: ask for dash and gap lengths, in wire widths."""
        from PySide6.QtWidgets import QInputDialog

        from diagrammer.modes import ManifestError, _dash
        if not conns or self._scene is None:
            return
        current = ", ".join(f"{v:g}" for v in conns[0].dash)
        prompt = ("Dash and gap lengths, in wire widths (e.g. 4, 1).\n"
                  "0 draws round dots; more pairs make dash-dot patterns.")
        error = ""
        while True:
            text, ok = QInputDialog.getText(
                self, "Custom Line Pattern", error + prompt,
                text=current)
            if not ok:
                self._refresh_style_state()   # put the combo back
                return
            try:
                dash = _dash(text, "pattern")
            except ManifestError:
                error = "Use numbers \u2265 0, not all 0.\n\n"
                current = text
                continue
            break
        self._set_wire_dash(conns, dash if dash else ())

    def _save_style(self, conn) -> None:
        """Save Style…: this wire's look as a named style of its mode."""
        from PySide6.QtWidgets import QInputDialog, QMessageBox

        from diagrammer.commands.wire_style_command import (
            context_mode_for,
            restyle_wires,
            style_from_wire,
            style_state,
        )
        from diagrammer.modes import WireStyle
        from diagrammer.modes.wire_styles import (
            new_style_id,
            resolve,
            save_user_style,
            saved_styles,
            set_user_styles,
            split_key,
            style_key,
        )
        from diagrammer.panels.settings_dialog import app_settings
        scene = self._scene
        profile = getattr(scene, "profile", None)
        style, _mod = style_state(scene, conn)
        parts = split_key(conn.wire_style) if style is not None else None
        mode_id = parts[0] if parts else context_mode_for(
            scene, conn.source_port, conn.target_port)
        name, ok = QInputDialog.getText(
            self, "Save Wire Style", "Style name:",
            text=style.name if style is not None else "")
        name = name.strip()
        if not ok or not name:
            return
        same = [(k, s) for k, s in saved_styles(mode_id, profile)
                if s.name.casefold() == name.casefold()]
        if same:
            key = same[0][0]
            if key != conn.wire_style and QMessageBox.question(
                    self, "Save Wire Style",
                    f"There is already a style called \u201c{same[0][1].name}"
                    "\u201d. Replace it with this wire's look?"
            ) != QMessageBox.StandardButton.Yes:
                return
        else:
            key = style_key(mode_id, new_style_id(mode_id, name, profile))
        before = resolve(key, profile)
        base = before or WireStyle(id=split_key(key)[1], name=name)
        new = style_from_wire(scene, conn, base, name)
        user = save_user_style(key, new, profile)
        app_settings.user_wire_styles = user
        set_user_styles(user)
        app_settings.save()
        restyle_wires(scene, key, before, resolve(key, profile), extra=[conn])
        self._refresh_later()

    def _delete_style(self, conn) -> None:
        """Delete Style…: drop the wire's style from its mode's list."""
        from PySide6.QtWidgets import QMessageBox

        from diagrammer.commands.wire_style_command import style_state
        from diagrammer.modes.wire_styles import (
            delete_user_style,
            set_user_styles,
        )
        from diagrammer.panels.settings_dialog import app_settings
        style, _mod = style_state(self._scene, conn)
        if style is None or style.default:
            return
        if QMessageBox.question(
                self, "Delete Wire Style",
                f"Delete the wire style \u201c{style.name}\u201d? Wires that "
                "use it keep how they look. Settings \u25b8 Line Styles can "
                "bring back shipped styles."
        ) != QMessageBox.StandardButton.Yes:
            return
        user = delete_user_style(conn.wire_style,
                                 getattr(self._scene, "profile", None))
        app_settings.user_wire_styles = user
        set_user_styles(user)
        app_settings.save()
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
        from diagrammer.wirecheck.scene import wanted_style
        # A styled wire is measured against its style (Cold water is blue).
        want_w, want_c = wanted_style(self._scene, item)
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
        styled = False
        if self._scene is not None:
            from diagrammer.commands.wire_style_command import style_state
            try:
                styled = style_state(self._scene, item)[0] is not None
            except Exception:
                styled = False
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
            if parts and not styled:   # a styled wire shows "Name*"
                text = (f"\u26a0 The leads here are {' / '.join(parts)}. "
                        + ("Kept as set on purpose, so the wiring check "
                           "will not flag it."
                           if item.style_deliberate else
                           "The wiring check will flag this wire."))
        note.setText(text or disagree)
        note.setVisible(bool(text or disagree))
        btn.setVisible(bool(text))

    def _match_leads(self, item, width_spin) -> None:
        """Give the wire its leads' style (its wire style's, where that sets
        one) and clear the deliberate mark."""
        from diagrammer.wirecheck.scene import wanted_style
        want_w, want_c = wanted_style(self._scene, item)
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
            # Two lines, to keep the panel narrow: show / text / size / font,
            # then knockout / justify / rotate / reset starting under size.
            row = QWidget()
            grid = QGridLayout(row)
            grid.setContentsMargins(0, 0, 0, 0)
            grid.setHorizontalSpacing(4)
            grid.setVerticalSpacing(2)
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
            # Tool buttons: a push button is wide on every platform, and
            # these two only carry a glyph.
            turn = QToolButton()
            turn.setText("\u27f2")
            turn.setToolTip(f"Rotate the label 90\u00b0 (now {st.rotation:g}\u00b0)")
            # Not "Reset": that names the lead rows' button above.
            reset = QToolButton()
            reset.setText("\u21ba")
            reset.setToolTip("Put the label back at its default position")
            reset.setEnabled(bool(st.offset_x or st.offset_y))
            # A multi-line label makes the text field taller; keep the
            # widgets beside it level with its first line.
            top = Qt.AlignmentFlag.AlignTop
            # macOS draws the box flush to its edge: pad it off the field.
            show.setStyleSheet("QCheckBox { margin-right: 6px; }")
            grid.addWidget(show, 0, 0, 2, 1, top)
            grid.addWidget(edit, 0, 1)
            grid.addWidget(size, 0, 2, top)
            grid.addWidget(family, 0, 3, top)
            tools = QHBoxLayout()
            tools.setContentsMargins(0, 0, 0, 0)
            tools.setSpacing(4)
            tools.addWidget(knock)
            tools.addWidget(just)
            tools.addWidget(turn)
            tools.addWidget(reset)
            tools.addStretch(1)
            grid.addLayout(tools, 1, 2, 1, 2)
            grid.setColumnStretch(1, 1)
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
            # Name the row level with its first line, not halfway down.
            name_label = QLabel(name)
            name_label.setAlignment(Qt.AlignmentFlag.AlignLeft
                                    | Qt.AlignmentFlag.AlignTop)
            name_label.setContentsMargins(0, 4, 0, 0)
            self._form.addRow(name_label, row)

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
            group = self._add_wire_style_rows(conns)
            self._add_line_row(group, conns)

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
            group.addRow("Width:", width_spin)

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
            group.addRow("Corner radius:", radius_spin)

            color_btn = self._make_color_button(
                conns[0].line_color,
                lambda c: self._set_all_color(conns, c),
            )
            group.addRow("Color:", color_btn)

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
            btn.setStyleSheet(swatch_css(color))

        def pick():
            opts = QColorDialog.ColorDialogOption.ShowAlphaChannel if alpha else QColorDialog.ColorDialogOption(0)
            c = get_color(color, self, "Choose Color", opts)
            if c.isValid():
                btn.setStyleSheet(swatch_css(c))
                callback(c)

        btn.clicked.connect(pick)
        return btn
