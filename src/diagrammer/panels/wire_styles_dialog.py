"""Routing ▸ Wire Styles…: edit this document's version of the wire styles.

The modes' manifests define the presets (``docs/modes.md``); a document may
change any of them, and the change is saved in its ``.dgm`` (the profile's
``wire_styles``), so the same "Dashed" can be red in one diagram and grey in
another. OK applies every change as one undo step and re-styles the wires
that carry an edited style (:func:`edit_document_styles`). Wires made
Custom by a hand edit are left as they are.
"""

from __future__ import annotations

import dataclasses

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from diagrammer.modes import WIRE_ROUTINGS, ManifestError, WireStyle

_WIDTH_LEADS, _WIDTH_SCALE, _WIDTH_FIXED = range(3)


def _dash_text(dash) -> str:
    return ", ".join(f"{v:g}" for v in dash)


def _parse_dash(text: str) -> tuple[float, ...]:
    """"3, 2" -> (3.0, 2.0); "" -> (). Raises ValueError."""
    text = text.strip()
    if not text:
        return ()
    vals = tuple(float(v) for v in text.replace(",", " ").split())
    if any(v < 0 for v in vals) or not any(v > 0 for v in vals):
        raise ValueError("lengths must be >= 0 and not all 0")
    return vals


class WireStylesDialog(QDialog):
    """Edit the wire styles of one document, mode by mode."""

    def __init__(self, scene, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Wire Styles")
        self._scene = scene
        from diagrammer.modes.profile import DocumentProfile, OPEN_MODE
        self._original = scene.profile or DocumentProfile(mode=OPEN_MODE)
        self._profile = self._original
        self._loading = False

        layout = QVBoxLayout(self)
        intro = QLabel(
            "Styles come from the drawing mode. Changes here belong to this "
            "diagram only, and restyle its wires that use the style. A wire "
            "edited by hand is Custom and keeps its look.")
        intro.setWordWrap(True)
        layout.addWidget(intro)

        top = QFormLayout()
        self._mode_combo = QComboBox()
        top.addRow("Mode:", self._mode_combo)
        layout.addLayout(top)

        body = QHBoxLayout()
        self._list = QListWidget()
        self._list.setMinimumWidth(160)
        body.addWidget(self._list)

        form_w = QWidget()
        form = QFormLayout(form_w)
        self._name = QLineEdit()
        form.addRow("Name:", self._name)

        self._width_kind = QComboBox()
        self._width_kind.addItems(["Match leads", "Leads ×", "Fixed"])
        self._width_val = QDoubleSpinBox()
        self._width_val.setRange(0.1, 50.0)
        self._width_val.setSingleStep(0.5)
        wrow = QHBoxLayout()
        wrow.addWidget(self._width_kind)
        wrow.addWidget(self._width_val)
        form.addRow("Width:", wrow)

        self._color_default = QCheckBox("Leads / default")
        self._color_btn = QPushButton()
        self._color_btn.setFixedSize(60, 24)
        self._color = QColor("#000000")
        crow = QHBoxLayout()
        crow.addWidget(self._color_default)
        crow.addWidget(self._color_btn)
        form.addRow("Colour:", crow)

        self._radius_default = QCheckBox("Default")
        self._radius = QDoubleSpinBox()
        self._radius.setRange(0.0, 50.0)
        self._radius.setSuffix(" pt")
        rrow = QHBoxLayout()
        rrow.addWidget(self._radius_default)
        rrow.addWidget(self._radius)
        form.addRow("Corner radius:", rrow)

        self._routing = QComboBox()
        self._routing.addItem("Keep the wire's", None)
        for r in WIRE_ROUTINGS:
            self._routing.addItem(r, r)
        form.addRow("Routing:", self._routing)

        self._dash = QLineEdit()
        self._dash.setPlaceholderText("solid")
        self._dash.setToolTip(
            "Visible dash and gap lengths in wire widths, e.g. 3, 2. "
            "0 makes round dots. Empty is solid.")
        form.addRow("Dash:", self._dash)

        self._error = QLabel()
        self._error.setStyleSheet("color: #b22222;")
        self._error.setWordWrap(True)
        form.addRow(self._error)

        self._revert = QPushButton("Revert to Mode's")
        self._revert.setToolTip("Drop this diagram's changes to this style")
        form.addRow("", self._revert)
        body.addWidget(form_w, 1)
        layout.addLayout(body)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok
                                   | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

        self._fill_modes()
        self._mode_combo.currentIndexChanged.connect(self._fill_styles)
        self._list.currentItemChanged.connect(self._load_style)
        for sig in (self._name.editingFinished, self._dash.editingFinished):
            sig.connect(self._store)
        for sig in (self._width_kind.currentIndexChanged,
                    self._width_val.valueChanged,
                    self._radius.valueChanged,
                    self._routing.currentIndexChanged):
            sig.connect(self._store)
        for box in (self._color_default, self._radius_default):
            box.toggled.connect(self._store)
        self._color_btn.clicked.connect(self._pick_color)
        self._revert.clicked.connect(self._revert_style)
        self._fill_styles()

    # -- what is offered ---------------------------------------------------

    def _fill_modes(self) -> None:
        """The document's mode first, then the modes its wires use, then
        every other selectable mode."""
        from diagrammer.commands.wire_style_command import context_mode_for
        from diagrammer.items.connection_item import ConnectionItem
        from diagrammer.modes.profile import find_mode, selectable_modes
        from diagrammer.modes.wire_styles import document_mode, split_key
        ids = [document_mode(self._profile)]
        for item in self._scene.items():
            if isinstance(item, ConnectionItem):
                parts = split_key(item.wire_style)
                ids.append(parts[0] if parts else context_mode_for(
                    self._scene, item.source_port, item.target_port))
        ids += [m.id for m in selectable_modes()]
        for mid in dict.fromkeys(ids):
            mode = find_mode(mid)
            self._mode_combo.addItem(mode.name if mode else mid, mid)

    def _styles(self) -> list:
        from diagrammer.modes.wire_styles import styles_for
        mid = self._mode_combo.currentData()
        return styles_for(mid, self._profile) if mid else []

    def _fill_styles(self) -> None:
        self._list.blockSignals(True)
        self._list.clear()
        for key, st in self._styles():
            it = QListWidgetItem(st.name)
            it.setData(Qt.ItemDataRole.UserRole, key)
            self._list.addItem(it)
        self._list.blockSignals(False)
        if self._list.count():
            self._list.setCurrentRow(0)
        else:
            self._load_style(None)

    def _current(self) -> tuple[str, WireStyle] | tuple[None, None]:
        it = self._list.currentItem()
        if it is None:
            return None, None
        key = it.data(Qt.ItemDataRole.UserRole)
        return key, dict(self._styles()).get(key)

    # -- form <-> style ----------------------------------------------------

    def _load_style(self, *_args) -> None:
        key, st = self._current()
        self._loading = True
        try:
            enabled = st is not None
            for w in (self._name, self._width_kind, self._width_val,
                      self._color_default, self._color_btn,
                      self._radius_default, self._radius, self._routing,
                      self._dash, self._revert):
                w.setEnabled(enabled)
            self._error.clear()
            if st is None:
                return
            from diagrammer.panels.settings_dialog import app_settings
            self._name.setText(st.name)
            if st.width is not None:
                self._width_kind.setCurrentIndex(_WIDTH_FIXED)
                self._width_val.setValue(st.width)
            elif st.width_scale is not None:
                self._width_kind.setCurrentIndex(_WIDTH_SCALE)
                self._width_val.setValue(st.width_scale)
            else:
                self._width_kind.setCurrentIndex(_WIDTH_LEADS)
                self._width_val.setValue(1.0)
            self._color_default.setChecked(st.color is None)
            self._color = QColor(st.color or app_settings.default_line_color)
            self._radius_default.setChecked(st.corner_radius is None)
            self._radius.setValue(st.corner_radius
                                  if st.corner_radius is not None
                                  else app_settings.default_corner_radius)
            idx = self._routing.findData(st.routing)
            self._routing.setCurrentIndex(max(idx, 0))
            self._dash.setText(_dash_text(st.dash))
            from diagrammer.modes.wire_styles import document_overrides
            self._revert.setEnabled(key in document_overrides(self._profile))
        finally:
            self._sync_enabled()
            self._loading = False

    def _sync_enabled(self) -> None:
        kind = self._width_kind.currentIndex()
        self._width_val.setEnabled(kind != _WIDTH_LEADS
                                   and self._width_kind.isEnabled())
        self._width_val.setSuffix(" pt" if kind == _WIDTH_FIXED else "")
        self._color_btn.setEnabled(not self._color_default.isChecked()
                                   and self._color_default.isEnabled())
        swatch = ("" if self._color_default.isChecked()
                  else f"background-color: {self._color.name()}; ")
        self._color_btn.setStyleSheet(swatch + "border: 1px solid #888;")
        self._radius.setEnabled(not self._radius_default.isChecked()
                                and self._radius_default.isEnabled())

    def _form_style(self, base: WireStyle) -> WireStyle:
        kind = self._width_kind.currentIndex()
        val = self._width_val.value()
        return dataclasses.replace(
            base,
            name=self._name.text().strip() or base.name,
            width=val if kind == _WIDTH_FIXED else None,
            width_scale=val if kind == _WIDTH_SCALE and val != 1.0 else None,
            color=None if self._color_default.isChecked()
            else self._color.name(),
            corner_radius=None if self._radius_default.isChecked()
            else self._radius.value(),
            routing=self._routing.currentData(),
            dash=_parse_dash(self._dash.text()),
        )

    def _store(self, *_args) -> None:
        if self._loading:
            return
        self._sync_enabled()
        key, st = self._current()
        if st is None:
            return
        try:
            new = self._form_style(st)
            new.with_fields(new.to_data())  # the manifest's own validation
        except (ValueError, ManifestError) as exc:
            self._error.setText(f"Dash: {exc}")
            return
        self._error.clear()
        from diagrammer.modes.wire_styles import with_style_edit
        self._profile = with_style_edit(self._profile, key, new)
        self._refresh_names()

    def _refresh_names(self) -> None:
        names = dict(self._styles())
        for i in range(self._list.count()):
            it = self._list.item(i)
            st = names.get(it.data(Qt.ItemDataRole.UserRole))
            if st is not None:
                it.setText(st.name)
        key, _st = self._current()
        from diagrammer.modes.wire_styles import document_overrides
        self._revert.setEnabled(key in document_overrides(self._profile))

    def _pick_color(self) -> None:
        from diagrammer.panels.color_swatches import pick_color

        def chosen(c: QColor) -> None:
            self._color = QColor(c)
            self._store()
        pick_color(self._color_btn, self._color, chosen, scene=self._scene)

    def _revert_style(self) -> None:
        key, _st = self._current()
        if key is None:
            return
        from diagrammer.modes.wire_styles import with_style_edit
        self._profile = with_style_edit(self._profile, key, None)
        self._refresh_names()
        self._load_style()

    # -- result ------------------------------------------------------------

    def edited_profile(self):
        """The document's profile with the edits made here."""
        return self._profile


def edit_wire_styles(scene, parent: QWidget | None = None) -> bool:
    """Run the dialog on *scene*; apply on OK as one undo step."""
    from diagrammer.commands.wire_style_command import edit_document_styles
    dlg = WireStylesDialog(scene, parent)
    if dlg.exec() != QDialog.DialogCode.Accepted:
        return False
    return edit_document_styles(scene, dlg.edited_profile())
