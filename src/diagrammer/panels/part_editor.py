"""Edit Part: restyle the elements of one placed part, in a window of its own.

Double-click a part on the canvas and this window opens on *that* instance.
It replaces the old canvas "isolation mode", which picked elements by their
bounding boxes at canvas zoom, among the wires, and identified them by
flashing a colour into the part's real style overrides.

**What is shown.** The part's own drawing, large, with this instance's
overrides applied: the library symbol as the file has it, unrotated and
unstretched. That is also the frame in which an override is addressed (an
element path counts children in the file as written, see
``models/overrides`` and issue #49), and since #49 an override on a tiled
element reaches every tile, so the stretched instance needs no special case.

**Picking.** Each element gets a hit mask: the element alone, redrawn by
``items.selection_halo.halo_svg_bytes`` with its stroke widened by a few
points, rasterised once. A click tests the masks, so a thin line is hit
along its length, a filled shape anywhere inside, and an outline only near
its stroke. Every element under the cursor is found, not just the top one,
so a second click on the same spot steps to the one beneath.

**Editing.** The controls are the ones the Properties panel used to show in
isolation mode, moved here. Every change is a ``ChangeSvgStyleCommand`` on the
document's undo stack, so Undo works from the main window as before, and the
window listens to that stack to redraw after an undo.

**Lifetime.** One window per placed part; opening it again raises it. It
stays on its part when the canvas selection moves, and the part keeps its
selection halo while the window is open so it is clear which copy is being
edited. The window closes when its part leaves the scene (deleted, swapped
for a twin) or its document closes.
"""

from __future__ import annotations

import logging
import re
import xml.etree.ElementTree as ET
from weakref import WeakValueDictionary

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QImage, QKeySequence, QPainter, QShortcut
from PySide6.QtWidgets import (
    QAbstractItemView,
    QColorDialog,
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QGraphicsItem,
    QGraphicsScene,
    QGraphicsView,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

logger = logging.getLogger(__name__)

#: Attribute carrying each element's override path through the render
#: pipeline into the preview bytes. Distinct from ComponentItem._PATH_ATTR,
#: which ``_apply_style_overrides`` consumes.
PICK_ATTR = "data-dgm-pick"

#: How far outside an element's own stroke a click still hits it, in symbol
#: units (≈ points). The preview is drawn several times larger than 1:1, so
#: this is a comfortable margin on screen without swallowing neighbours.
HIT_TOLERANCE = 2.5
#: Mask resolution, pixels per symbol unit.
MASK_SCALE = 3.0
#: Hover is a fainter version of the selection halo.
HOVER_ALPHA = 0.22

_LEAF_TAGS = {"line", "path", "rect", "circle", "ellipse", "polyline",
              "polygon", "text", "use"}

_open_editors: WeakValueDictionary = WeakValueDictionary()


def _local(tag: str) -> str:
    return tag.split("}", 1)[1] if "}" in tag else tag


# ---------------------------------------------------------------------------
# Bytes: the instance preview and single-element extracts (no Qt)
# ---------------------------------------------------------------------------

def instance_preview_bytes(svg_path, style_overrides) -> bytes:
    """The part as drawn on the canvas, unrotated and unstretched, with
    *style_overrides* applied and each element tagged with its path."""
    from diagrammer.io.svg_parse import parse_svg
    from diagrammer.items.component_item import ComponentItem, prepare_svg_bytes_from_root

    root = parse_svg(svg_path).getroot()
    for elem, path in ComponentItem._iter_layer_leaves(root):
        if elem.get(PICK_ATTR) is None:
            elem.set(PICK_ATTR, path)
    return prepare_svg_bytes_from_root(root, style_overrides=style_overrides)


def elements_only_bytes(preview: bytes, paths) -> bytes:
    """*preview* with every drawable leaf hidden except those in *paths*."""
    keep = set(paths)
    root = ET.fromstring(preview)
    for elem in root.iter():
        if _local(elem.tag) in _LEAF_TAGS and elem.get(PICK_ATTR) not in keep:
            elem.set("display", "none")
    return ET.tostring(root, encoding="unicode").encode("utf-8")


def preview_paths(preview: bytes) -> list[str]:
    """Element paths present in *preview*, in document (paint) order."""
    root = ET.fromstring(preview)
    out: list[str] = []
    for elem in root.iter():
        p = elem.get(PICK_ATTR)
        if p and p not in out:
            out.append(p)
    return out


# ---------------------------------------------------------------------------
# Hit testing
# ---------------------------------------------------------------------------

def _color_options():
    # Qt's own dialog, not the macOS colour panel: the native panel's modal
    # session ends by re-activating windows on its own terms, and from the
    # Edit Part window that was seen to take the window (and the canvas zoom)
    # with it.
    return (QColorDialog.ColorDialogOption.ShowAlphaChannel
            | QColorDialog.ColorDialogOption.DontUseNativeDialog)


def _is_drawn(halo: bytes, path: str) -> bool:
    """Whether the element tagged *path* survives in *halo* (see
    ``selection_halo.halo_svg_bytes``, which hides what draws nothing)."""
    root = ET.fromstring(halo)
    parents = {c: p for p in root.iter() for c in p}
    for elem in root.iter():
        if elem.get(PICK_ATTR) == path:
            node = elem
            while node is not None:
                if node.get("display") == "none":
                    return False
                node = parents.get(node)
            return True
    return False


class ElementPicker:
    """Answers "which elements are under this point?" for one preview."""

    def __init__(self, preview: bytes) -> None:
        from PySide6.QtSvg import QSvgRenderer

        from diagrammer.items.selection_halo import halo_svg_bytes

        self.order = preview_paths(preview)
        base = QSvgRenderer(preview)
        vb = base.viewBoxF()
        self._vb = vb
        self._pad = HIT_TOLERANCE * 2
        w = max(1, int((vb.width() + 2 * self._pad) * MASK_SCALE))
        h = max(1, int((vb.height() + 2 * self._pad) * MASK_SCALE))
        self._masks: dict[str, QImage] = {}
        #: Elements that actually draw something. One hidden by a class rule
        #: (a guide rect left in the artwork) or fully transparent cannot be
        #: clicked, so the window does not list it either.
        self.drawn: set[str] = set()
        for path in self.order:
            data = halo_svg_bytes(elements_only_bytes(preview, {path}),
                                  extra=2 * HIT_TOLERANCE, pad=self._pad)
            if not _is_drawn(data, path):
                continue
            self.drawn.add(path)
            r = QSvgRenderer(data)
            # One byte per pixel: only coverage matters here.
            img = QImage(w, h, QImage.Format.Format_Alpha8)
            img.fill(0)
            p = QPainter(img)
            r.render(p, QRectF(0, 0, w, h))
            p.end()
            self._masks[path] = img

    def hits(self, pt: QPointF) -> list[str]:
        """Elements under *pt* (viewBox units), topmost first."""
        x = int((pt.x() - self._vb.x() + self._pad) * MASK_SCALE)
        y = int((pt.y() - self._vb.y() + self._pad) * MASK_SCALE)
        out = []
        for path in reversed(self.order):
            img = self._masks.get(path)
            if img is None:
                continue
            if 0 <= x < img.width() and 0 <= y < img.height() and img.pixelColor(x, y).alpha() > 0:
                out.append(path)
        return out


# ---------------------------------------------------------------------------
# Preview
# ---------------------------------------------------------------------------

class _PreviewItem(QGraphicsItem):
    """The part, with halos under the selected and hovered elements."""

    def __init__(self) -> None:
        super().__init__()
        from diagrammer.items.selection_halo import SvgHalo
        self._renderer = None
        self._rect = QRectF()
        self._sel_renderer = None
        self._hover_renderer = None
        self._sel_halo = SvgHalo()
        self._hover_halo = SvgHalo()

    def set_preview(self, preview: bytes) -> None:
        from diagrammer.utils.polarity import svg_renderer
        self.prepareGeometryChange()
        self._preview = preview
        self._renderer = svg_renderer(preview)
        self._rect = self._renderer.viewBoxF()
        self.update()

    def set_highlights(self, selected, hovered) -> None:
        from diagrammer.utils.polarity import svg_renderer
        self._sel_renderer = (svg_renderer(elements_only_bytes(self._preview, selected))
                              if selected else None)
        hovered = set(hovered) - set(selected)
        self._hover_renderer = (svg_renderer(elements_only_bytes(self._preview, hovered))
                                if hovered else None)
        self.update()

    def boundingRect(self) -> QRectF:
        m = 12.0
        return self._rect.adjusted(-m, -m, m, m)

    def paint(self, painter, option, widget=None) -> None:
        if self._renderer is None:
            return
        from diagrammer.items.selection_halo import HALO_ALPHA
        if self._hover_renderer is not None:
            self._hover_halo.paint(painter, self._hover_renderer, self._rect,
                                   alpha=HOVER_ALPHA)
        if self._sel_renderer is not None:
            self._sel_halo.paint(painter, self._sel_renderer, self._rect,
                                 alpha=min(1.0, HALO_ALPHA * 1.6))
        self._renderer.render(painter, self._rect)


class PartPreviewView(QGraphicsView):
    """Shows the part fitted to the view; click to pick, hover to preview."""

    picked = Signal(list, bool)       # hits (topmost first), shift held
    hovered = Signal(list)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        from diagrammer.utils.polarity import display_color
        self.setScene(QGraphicsScene(self))
        self.item = _PreviewItem()
        self.scene().addItem(self.item)
        self.setRenderHints(QPainter.RenderHint.Antialiasing
                            | QPainter.RenderHint.SmoothPixmapTransform)
        self.setBackgroundBrush(display_color(QColor("white")))
        self.setMouseTracking(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.picker: ElementPicker | None = None
        #: Builds the picker on first use; masks cost a render per element.
        self.picker_factory = None

    def fit(self) -> None:
        r = self.item.boundingRect()
        if not r.isEmpty():
            self.setSceneRect(r)
            self.fitInView(r, Qt.AspectRatioMode.KeepAspectRatio)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self.fit()

    def _hits_at(self, pos) -> list[str]:
        if self.picker is None and self.picker_factory is not None:
            self.picker = self.picker_factory()
        if self.picker is None:
            return []
        return self.picker.hits(self.item.mapFromScene(self.mapToScene(pos)))

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        self.hovered.emit(self._hits_at(event.position().toPoint()))
        super().mouseMoveEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        self.hovered.emit([])
        super().leaveEvent(event)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            shift = bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier)
            self.picked.emit(self._hits_at(event.position().toPoint()), shift)
            event.accept()
            return
        super().mousePressEvent(event)


# ---------------------------------------------------------------------------
# Style controls (moved from the Properties panel's isolation form)
# ---------------------------------------------------------------------------

_NONE_SWATCH_STYLE = (
    "background: qlineargradient(x1:0,y1:0,x2:1,y2:1,"
    "stop:0 white,stop:0.42 white,stop:0.43 red,"
    "stop:0.57 red,stop:0.58 white,stop:1 white);"
    "border: 1px solid #888;"
)
_MIXED_SWATCH_STYLE = (
    "background: qlineargradient(x1:0,y1:0,x2:1,y2:0,"
    "stop:0 #ff0000,stop:0.5 #00ff00,stop:1 #0000ff);"
    "border:1px solid #888; color:white; font-weight:bold;"
)

_STYLE_PROPS = ('stroke_color', 'fill_color', 'stroke_width',
                'stroke_dasharray', 'stroke_linecap', 'opacity')


def _css_value(color: QColor) -> str:
    if color.alpha() == 255:
        return color.name()
    return f"rgba({color.red()},{color.green()},{color.blue()},{color.alphaF():.2f})"


def original_element_css(svg_path, element_path: str) -> dict[str, str]:
    """The presentation an element has in the component file, before any
    per-instance override: class rules, then attributes, then inline style."""
    from diagrammer.io.svg_parse import parse_svg
    from diagrammer.items.component_item import ComponentItem

    try:
        root = parse_svg(svg_path).getroot()
    except (OSError, ET.ParseError) as exc:
        logger.debug("Failed to parse SVG for style extraction: %s", exc)
        return {}
    classes: dict[str, dict[str, str]] = {}
    for elem in root.iter():
        if _local(elem.tag) == "style" and elem.text:
            for m in re.finditer(r'([^{}]+)\{([^}]+)\}', elem.text):
                props = {pm.group(1).strip(): pm.group(2).strip()
                         for pm in re.finditer(r'([\w-]+)\s*:\s*([^;]+)', m.group(2))}
                for cm in re.finditer(r'\.([\w-]+)', m.group(1)):
                    classes.setdefault(cm.group(1), {}).update(props)
    for elem, path in ComponentItem._iter_layer_leaves(root):
        if path != element_path:
            continue
        props: dict[str, str] = {}
        for cls in (elem.get("class") or "").split():
            props.update(classes.get(cls, {}))
        for attr in ("stroke", "fill", "stroke-width", "stroke-linecap",
                     "stroke-linejoin", "opacity"):
            if elem.get(attr):
                props[attr] = elem.get(attr)
        for pm in re.finditer(r'([\w-]+)\s*:\s*([^;]+)', elem.get("style") or ""):
            props[pm.group(1).strip()] = pm.group(2).strip()
        return props
    return {}


class ElementStyleForm(QWidget):
    """Stroke, fill, width, caps, opacity and Reset for a set of elements.

    Every change goes through ``ChangeSvgStyleCommand`` on *undo_stack*, one
    macro per user action. ``editing`` is True while this form is pushing,
    so the window can tell its own edits from an Undo in the main window.
    """

    def __init__(self, item, undo_stack, parent=None) -> None:
        super().__init__(parent)
        self._item = item
        self._stack = undo_stack
        self._paths: set[str] = set()
        self.editing = False
        self._layout = QFormLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)

    @property
    def paths(self) -> set[str]:
        return set(self._paths)

    # -- commands --

    def _push(self, text: str, changes) -> None:
        from diagrammer.commands.svg_style_command import ChangeSvgStyleCommand
        changes = [(p, prop, old, new) for p, prop, old, new in changes if old != new]
        if not changes:
            return
        self.editing = True
        try:
            if self._stack is None:
                for p, prop, _old, new in changes:
                    self._item.set_element_style(p, prop, new)
                return
            self._stack.beginMacro(text)
            for p, prop, old, new in changes:
                self._stack.push(ChangeSvgStyleCommand(self._item, p, prop, old, new))
            self._stack.endMacro()
        finally:
            self.editing = False

    def set_style(self, prop: str, value) -> None:
        self._push(f"Set {prop}", [(p, prop, self._item.get_element_style(p, prop), value)
                                   for p in self._paths])

    def reset(self) -> None:
        changes = []
        for p in self._paths:
            ovr = self._item.style_overrides.get(p)
            if ovr and not ovr.is_empty():
                changes += [(p, prop, getattr(ovr, prop), None) for prop in _STYLE_PROPS
                            if getattr(ovr, prop, None) is not None]
        self._push("Reset element styles", changes)
        self.set_paths(self._paths)

    # -- building --

    def _effective(self, path: str, prop: str, css_prop: str):
        ovr = self._item.style_overrides.get(path)
        val = getattr(ovr, prop, None) if ovr else None
        if val is None:
            val = original_element_css(self._item.component_def.svg_path, path).get(css_prop)
        return val

    def _color_button(self, color: QColor, prop: str, *, is_none: bool) -> QPushButton:
        btn = QPushButton()
        btn.setFixedSize(60, 24)
        btn.setStyleSheet(_NONE_SWATCH_STYLE if is_none
                          else f"background-color: {color.name()}; border: 1px solid #888;")

        def pick():
            c = QColorDialog.getColor(color, self, "Choose Color",
                                      _color_options())
            if c.isValid():
                btn.setStyleSheet(f"background-color: {c.name()}; border: 1px solid #888;")
                self.set_style(prop, _css_value(c) if prop == 'fill_color' else c.name())

        btn.clicked.connect(pick)
        return btn

    def _mixed_button(self, prop: str, initial: QColor) -> QPushButton:
        btn = QPushButton("Mixed")
        btn.setFixedSize(60, 24)
        btn.setStyleSheet(_MIXED_SWATCH_STYLE)

        def pick():
            c = QColorDialog.getColor(initial, self, "Choose Color",
                                      _color_options())
            if c.isValid():
                self.set_style(prop, _css_value(c) if prop == 'fill_color' else c.name())
                self.set_paths(self._paths)

        btn.clicked.connect(pick)
        return btn

    def _color_row(self, prop: str, values: set, default_color: QColor) -> QWidget:
        row = QWidget()
        lay = QHBoxLayout(row)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(4)
        if len(values) > 1:
            btn = self._mixed_button(prop, default_color)
        else:
            val = next(iter(values))
            is_none = (not val) or val == "none"
            btn = self._color_button(QColor(val) if not is_none else default_color, prop,
                                     is_none=is_none)
        lay.addWidget(btn)
        none_btn = QPushButton("None")
        none_btn.setFixedSize(44, 24)

        def to_none(_checked=False, b=btn):
            self.set_style(prop, 'none')
            b.setText("")
            b.setStyleSheet(_NONE_SWATCH_STYLE)

        none_btn.clicked.connect(to_none)
        lay.addWidget(none_btn)
        lay.addStretch()
        return row

    def set_paths(self, paths) -> None:
        """Show controls for *paths* (empty: a hint)."""
        from diagrammer.models.svg_style_override import SvgElementStyleOverride

        self._paths = set(paths)
        while self._layout.rowCount() > 0:
            self._layout.removeRow(0)
        if not self._paths:
            hint = QLabel("<small>Click an element in the drawing, or pick one "
                          "from the list. Shift+click adds to the selection.</small>")
            hint.setWordWrap(True)
            self._layout.addRow(hint)
            return
        paths = self._paths
        if len(paths) > 1:
            self._layout.addRow(QLabel(f"<b>{len(paths)} elements selected</b>"))

        stroke_vals = {self._effective(p, 'stroke_color', 'stroke') or 'none' for p in paths}
        fill_vals = {self._effective(p, 'fill_color', 'fill') or '#000000' for p in paths}
        widths = set()
        for p in paths:
            w = self._effective(p, 'stroke_width', 'stroke-width')
            try:
                widths.add(float(str(w).replace('px', '').replace('pt', '').strip())
                           if w else 1.0)
            except ValueError:
                pass
        caps = {self._effective(p, 'stroke_linecap', 'stroke-linecap') for p in paths}
        first = self._item.style_overrides.get(next(iter(paths))) or SvgElementStyleOverride()

        self._layout.addRow("Stroke:", self._color_row('stroke_color', stroke_vals, QColor(0, 0, 0)))
        self._layout.addRow("Fill:", self._color_row('fill_color', fill_vals,
                                                     QColor(255, 255, 255, 0)))

        width_spin = QDoubleSpinBox()
        width_spin.setRange(0.0, 20.0)
        width_spin.setSingleStep(0.5)
        width_spin.setSuffix(" pt")
        width_spin.setValue(next(iter(widths)) if len(widths) == 1 else 1.0)
        if len(widths) > 1:
            width_spin.setSpecialValueText("")
            width_spin.setToolTip("Widths differ; a new value applies to all")
        width_spin.valueChanged.connect(lambda v: self.set_style('stroke_width', v))
        self._layout.addRow("Width:", width_spin)

        cap_combo = QComboBox()
        cap_combo.addItems(["(default)", "round", "butt", "square"])
        if len(caps) == 1 and next(iter(caps)):
            cap_combo.setCurrentText(next(iter(caps)))
        cap_combo.currentTextChanged.connect(
            lambda v: self.set_style('stroke_linecap', None if v == "(default)" else v))
        self._layout.addRow("End caps:", cap_combo)

        opacity_spin = QDoubleSpinBox()
        opacity_spin.setRange(0.0, 1.0)
        opacity_spin.setDecimals(2)
        opacity_spin.setSingleStep(0.1)
        opacity_spin.setValue(first.opacity if first.opacity is not None else 1.0)
        opacity_spin.valueChanged.connect(
            lambda v: self.set_style('opacity', v if v < 1.0 else None))
        self._layout.addRow("Opacity:", opacity_spin)

        reset_btn = QPushButton("Reset to Default")
        reset_btn.setToolTip("Remove this part's overrides from the selected elements")
        reset_btn.clicked.connect(lambda _c=False: self.reset())
        self._layout.addRow("", reset_btn)


# ---------------------------------------------------------------------------
# The window
# ---------------------------------------------------------------------------

class PartEditorWindow(QWidget):
    """Non-modal editor for one placed part's element styles.

    A plain window, not a ``QDialog``: a dialog can be dismissed through
    accept/reject (Return reaching an auto-default button, or a colour
    picker's OK), which hides it *without* a ``closeEvent``, so the part's
    halo stayed on and the registry kept a hidden window. Here every way out
    is ``close()``.
    """

    def __init__(self, item, parent=None) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        self.setWindowFlag(Qt.WindowType.Window, True)
        QShortcut(QKeySequence(Qt.Key.Key_Escape), self, self.close)
        self._item = item
        scene = item.scene()
        self._stack = getattr(scene, "undo_stack", None) if scene is not None else None
        self._selected: list[str] = []
        self._hover: list[str] = []
        self._last_click: tuple[tuple, int] | None = None   # (hits, index) for stepping
        self._preview: bytes = b""

        self.setWindowTitle(f"Edit Part — {item.component_def.name}")
        self.resize(860, 520)

        self.view = PartPreviewView(self)
        self.view.picker_factory = lambda: ElementPicker(self._preview)
        self.view.picked.connect(self._on_picked)
        self.view.hovered.connect(self._on_hovered)

        self.list = QListWidget()
        self.list.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.list.itemSelectionChanged.connect(self._on_list_selection)
        self.list.setMouseTracking(True)
        self.list.itemEntered.connect(
            lambda li: self._on_hovered([li.data(Qt.ItemDataRole.UserRole)]))

        self.form = ElementStyleForm(item, self._stack, self)

        caption = QLabel("<small>Shown unrotated and unstretched. Changes apply to "
                         "this placed part only; the library symbol is not changed.</small>")
        caption.setWordWrap(True)

        left = QWidget()
        ll = QVBoxLayout(left)
        ll.setContentsMargins(0, 0, 0, 0)
        ll.addWidget(self.view, 1)
        ll.addWidget(caption)

        right = QWidget()
        rl = QVBoxLayout(right)
        rl.setContentsMargins(0, 0, 0, 0)
        rl.addWidget(QLabel("<b>Elements</b>"))
        rl.addWidget(self.list, 1)
        rl.addWidget(self.form)

        split = QSplitter(Qt.Orientation.Horizontal)
        split.addWidget(left)
        split.addWidget(right)
        split.setStretchFactor(0, 3)
        split.setStretchFactor(1, 2)
        split.setSizes([560, 300])
        lay = QVBoxLayout(self)
        lay.addWidget(split)

        if self._stack is not None:
            self._stack.indexChanged.connect(self._on_stack_changed)
            self._stack.destroyed.connect(self._on_stack_destroyed)

        item._part_editor_open = True
        item.update()
        self._refresh(rebuild_form=True)
        self._reserve_form_height()

    def _reserve_form_height(self) -> None:
        """Give the style form its populated height from the start.

        Empty, it is one line of hint; filled, several rows. Growing on the
        first pick shrank the list above it, so the row just clicked could
        drop out of view.
        """
        drawn = [self.list.item(i).data(Qt.ItemDataRole.UserRole)
                 for i in range(min(2, self.list.count()))]
        if not drawn:
            return
        self.form.set_paths(drawn)       # two: includes the "N selected" row
        height = self.form.sizeHint().height()
        self.form.set_paths(self._selected)
        self.form.setMinimumHeight(height)

    # -- state --

    @property
    def item(self):
        return self._item

    @property
    def selected_paths(self) -> list[str]:
        return list(self._selected)

    def _refresh(self, *, rebuild_form: bool) -> None:
        self._preview = instance_preview_bytes(self._item.component_def.svg_path,
                                               self._item.style_overrides)
        self.view.item.set_preview(self._preview)
        self.view.picker = ElementPicker(self._preview)
        self._rebuild_list()
        self.view.item.set_highlights(self._selected, self._hover)
        self.view.fit()
        if rebuild_form:
            self.form.set_paths(self._selected)

    def _rebuild_list(self) -> None:
        self.list.blockSignals(True)
        # clear() scrolls to the top; an edit far down the list must not.
        scroll = self.list.verticalScrollBar().value()
        self.list.clear()
        drawn = self.view.picker.drawn if self.view.picker is not None else None
        for info in self._item.get_element_infos():
            if drawn is not None and info.element_path not in drawn:
                continue
            has_ovr = self._item.style_overrides.get(info.element_path) is not None
            li = QListWidgetItem(f"{'● ' if has_ovr else ''}{info.label}")
            li.setData(Qt.ItemDataRole.UserRole, info.element_path)
            if has_ovr:
                li.setForeground(QColor(0, 100, 200))
                li.setToolTip("Overridden on this part")
            self.list.addItem(li)
            li.setSelected(info.element_path in self._selected)
        self.list.doItemsLayout()        # or the restore is clamped short
        self.list.verticalScrollBar().setValue(scroll)
        self.list.blockSignals(False)

    def select_paths(self, paths) -> None:
        self._selected = [p for p in dict.fromkeys(paths)]
        self.list.blockSignals(True)
        for i in range(self.list.count()):
            li = self.list.item(i)
            li.setSelected(li.data(Qt.ItemDataRole.UserRole) in self._selected)
        self.list.blockSignals(False)
        self.view.item.set_highlights(self._selected, self._hover)
        self.form.set_paths(self._selected)

    # -- events --

    def _on_picked(self, hits: list, shift: bool) -> None:
        if not hits:
            self._last_click = None
            if not shift:
                self.select_paths([])
            return
        # A second click on the same stack of elements steps to the next one down.
        key = tuple(hits)
        idx = 0
        if self._last_click is not None and self._last_click[0] == key and not shift:
            idx = (self._last_click[1] + 1) % len(hits)
        self._last_click = (key, idx)
        hit = hits[idx]
        if shift:
            sel = list(self._selected)
            if hit in sel:
                sel.remove(hit)
            else:
                sel.append(hit)
            self.select_paths(sel)
        else:
            self.select_paths([hit])

    def _on_hovered(self, hits: list) -> None:
        new = hits[:1]
        if new != self._hover:
            self._hover = new
            self.view.item.set_highlights(self._selected, self._hover)

    def _on_list_selection(self) -> None:
        paths = [li.data(Qt.ItemDataRole.UserRole) for li in self.list.selectedItems()]
        self._selected = paths
        self.view.item.set_highlights(self._selected, self._hover)
        self.form.set_paths(self._selected)

    def _on_stack_changed(self, _index: int) -> None:
        try:
            gone = self._item.scene() is None
        except RuntimeError:        # the part's C++ object is already deleted
            gone = True
        if gone:
            self.close()
            return
        # Our own edits leave the form alone (a spin box being typed into
        # must not be rebuilt under the cursor); an Undo elsewhere rebuilds it.
        self._refresh(rebuild_form=not self.form.editing)

    def _on_stack_destroyed(self, *_args) -> None:
        # The document is closing; its stack is already gone, so there is
        # nothing to disconnect from.
        self._stack = None
        self.close()

    def closeEvent(self, event) -> None:  # noqa: N802
        if self._stack is not None:
            import warnings

            from shiboken6 import Shiboken
            if Shiboken.isValid(self._stack):
                # At application exit the stack can be mid-teardown, where
                # PySide reports the disconnect as a warning, not an error.
                with warnings.catch_warnings():
                    warnings.simplefilter("ignore", RuntimeWarning)
                    try:
                        self._stack.indexChanged.disconnect(self._on_stack_changed)
                    except (RuntimeError, TypeError):
                        pass
            self._stack = None
        if _open_editors.get(self._item.instance_id) is self:
            del _open_editors[self._item.instance_id]
        self._item._part_editor_open = False
        try:
            self._item.update()
        except RuntimeError:
            pass
        super().closeEvent(event)


def open_part_editor(item, parent=None) -> PartEditorWindow:
    """Open (or raise) the Edit Part window for *item*."""
    win = _open_editors.get(item.instance_id)
    if win is not None:
        try:
            win.show()
            win.raise_()
            win.activateWindow()
            return win
        except RuntimeError:
            pass
    win = PartEditorWindow(item, parent)
    _open_editors[item.instance_id] = win
    win.show()
    return win
