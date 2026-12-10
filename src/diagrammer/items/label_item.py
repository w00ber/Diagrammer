"""ComponentLabelItem — an optional, editable label on a placed component.

A component SVG declares label *slots* in its ``labels`` layer (see the
component spec, *labels* section). Each slot becomes one of these child
items. They are hidden until the user switches the slot on.

Geometry, all in the parent component's local (viewBox) frame:

* the slot's anchor, moved by stretch the way a port is (``follow``) or
  kept at the middle of the stretched body (``center``);
* plus a per-instance drag offset, also in the local frame, so a nudged
  label travels with the part when it is rotated or flipped;
* the text box is placed so that it grows from that point in the slot's
  direction.

A label may run to several lines (Shift+Return while editing). The lines
line up on the side that faces the part: flush left for a label growing
rightwards, flush right for one growing leftwards, centred otherwise
(see ``line_alignment``), the same for plain text and for math. A label
can override that with its own ``justify``.

How a label turns with its part is the *Component label orientation*
setting (``label_orientation``, see ``label_tilt``):

* ``smart`` (the default): the item's own transform cancels the part's
  mirroring and quarter turns, the same compensation
  ``ComponentItem._apply_upright`` gives baked lettering, but keeps the
  rest of the part's tilt, at most 45 degrees either way. A label on a part
  turned 30 degrees leans 30 degrees with it; one on a part turned 150
  degrees leans 30 degrees too, rather than reading upside down; a part
  at a quarter turn gets level text, as before.
* ``horizontal``: the text is always level on the page, whatever the tilt.
* ``rigid``: the label turns and mirrors with the part.

In the first two the growth direction is taken *after* the part's
transform, so a label still grows away from the body.

The item is not selectable on its own: a click on it selects the part,
and the view drags just the label (see ``DiagramView``). Every change
goes through ``commands.label_command``.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetricsF,
    QPainter,
    QPainterPath,
    QPicture,
    QPen,
    QTextCursor,
    QTextOption,
    QTransform,
)
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QGraphicsItem, QGraphicsTextItem

from diagrammer.models.component_def import LABEL_DIRECTIONS
from diagrammer.utils.polarity import display_color

if TYPE_CHECKING:
    from diagrammer.items.component_item import ComponentItem
    from diagrammer.models.component_def import LabelDef

logger = logging.getLogger(__name__)

#: The explicit choices for ``LabelState.justify`` (None means automatic).
JUSTIFY_CHOICES = ("left", "center", "right")

#: Padding around the text for the knockout box, in scene units.
KNOCKOUT_PAD = 1.5


@dataclass(frozen=True)
class LabelState:
    """Per-instance state of one label slot. ``text`` / ``size`` None = the
    slot's default (the SVG's text and font-size)."""

    shown: bool = False
    text: str | None = None
    offset_x: float = 0.0
    offset_y: float = 0.0
    knockout: bool = False
    size: float | None = None
    #: Degrees, counter-clockwise as read on the page (or in the part's
    #: frame when the label orientation is rigid), on top of the part's
    #: tilt in smart mode. Kept in [0, 360).
    rotation: float = 0.0
    #: How the lines of a multi-line label line up: ``left``, ``center`` or
    #: ``right``. None (the default) lines them up on the side facing the
    #: part, see ``line_alignment``.
    justify: str | None = None
    #: Font family on this part. None (the default) uses the slot's own
    #: font (the SVG's font-family, else the annotation default).
    font: str | None = None

    def is_default(self) -> bool:
        return self == LabelState()

    def to_dict(self) -> dict:
        d: dict = {"shown": self.shown}
        if self.text is not None:
            d["text"] = self.text
        if self.offset_x or self.offset_y:
            d["offset"] = [self.offset_x, self.offset_y]
        if self.knockout:
            d["knockout"] = True
        if self.size is not None:
            d["size"] = self.size
        if self.rotation:
            d["rotation"] = self.rotation
        if self.justify is not None:
            d["justify"] = self.justify
        if self.font is not None:
            d["font"] = self.font
        return d

    @classmethod
    def from_dict(cls, d: dict) -> LabelState:
        off = d.get("offset") or [0.0, 0.0]
        text = d.get("text")
        return cls(
            shown=bool(d.get("shown", False)),
            text=str(text) if text is not None else None,
            offset_x=float(off[0]),
            offset_y=float(off[1]),
            knockout=bool(d.get("knockout", False)),
            size=float(d["size"]) if d.get("size") else None,
            rotation=float(d.get("rotation", 0.0)) % 360.0,
            justify=d.get("justify") if d.get("justify") in JUSTIFY_CHOICES else None,
            font=str(d["font"]) if d.get("font") else None,
        )


def _settings():
    # Imported late: settings_dialog pulls in the whole widget stack.
    from diagrammer.panels.settings_dialog import app_settings
    return app_settings


#: The choices for the ``label_orientation`` setting; the first is the default.
LABEL_ORIENTATIONS = ("smart", "horizontal", "rigid")


def _orientation() -> str:
    mode = getattr(_settings(), "label_orientation", "smart")
    return mode if mode in LABEL_ORIENTATIONS else "smart"


def label_tilt(linear: QTransform, mode: str = "smart") -> float | None:
    """The angle, in degrees clockwise on the page (Qt's sense), at which a
    label's text runs on a part whose transform has linear part *linear*.
    None means rigid: the label simply inherits the part's transform.

    ``smart`` keeps the part's tilt away from the nearest quarter turn, in
    [-45, 45), and drops the quarter turns and any mirroring, so the text
    follows a slanted part without ever reading upside down or backwards.
    The part's axes on the page sit at the angle of its x axis plus
    multiples of 90 degrees whichever way it is mirrored, so that angle mod
    90 is the tilt."""
    if mode == "rigid":
        return None
    if mode == "horizontal":
        return 0.0
    import math
    x_axis = linear.map(QPointF(1.0, 0.0))
    angle = math.degrees(math.atan2(x_axis.y(), x_axis.x()))
    tilt = (angle + 45.0) % 90.0 - 45.0
    # Snap the float noise of a quarter turn (89.9999999) to level.
    return 0.0 if abs(tilt) < 1e-6 else tilt


def _background_color() -> QColor:
    return _settings().current_background_color()


def _default_font() -> tuple[str, float]:
    s = _settings()
    return (str(s.default_annotation_font), float(s.default_annotation_size))


def align_point(direction: tuple[float, float], w: float, h: float) -> QPointF:
    """The point of a ``w`` x ``h`` text box that sits on the anchor when
    the text grows in *direction* (a screen-aligned unit vector, or 0,0)."""
    dx, dy = direction
    if abs(dx) < 0.5 and abs(dy) < 0.5:
        return QPointF(w / 2, h / 2)
    if abs(dx) >= abs(dy):
        return QPointF(0.0, h / 2) if dx > 0 else QPointF(w, h / 2)
    return QPointF(w / 2, 0.0) if dy > 0 else QPointF(w / 2, h)


def line_alignment(direction: tuple[float, float], rotation: float = 0.0) -> str:
    """How the lines of a multi-line label line up: ``left``, ``right`` or
    ``center``. *direction* is the growth direction as drawn (see
    ``align_point``) and *rotation* the label's own turn, so the answer is
    taken along the text's reading direction: the side facing the part
    stays flush."""
    v = QTransform().rotate(rotation).map(QPointF(*direction))
    if v.x() > 0.5:
        return "left"
    if v.x() < -0.5:
        return "right"
    return "center"


_QT_ALIGN = {
    "left": Qt.AlignmentFlag.AlignLeft,
    "right": Qt.AlignmentFlag.AlignRight,
    "center": Qt.AlignmentFlag.AlignHCenter,
}

#: Outline drawn around a label while its text is being edited.
EDIT_OUTLINE = QColor(40, 120, 220)

#: Pause in typing before a math label is rendered again for its live
#: preview (on the canvas or from the Properties panel). Plain text is
#: redrawn on every keystroke; matplotlib is too slow for that.
MATH_PREVIEW_DELAY_MS = 250

#: Gap between the canvas edit box and the rendered math shown below it.
EDIT_PREVIEW_GAP = 3.0


class ComponentLabelItem(QGraphicsTextItem):
    """One label slot of a component. See the module docstring."""

    def __init__(self, label_def: LabelDef, component: ComponentItem) -> None:
        super().__init__(component)
        self._def = label_def
        self._component = component
        self._state = LabelState()
        self._editing = False
        # Text shown while it is typed in the Properties panel, before the
        # edit is committed (None: show the committed text). Never saved and
        # never on the undo stack; see preview_text().
        self._preview: str | None = None
        self._math_renderer: QSvgRenderer | None = None
        self._math_rect = QRectF()
        # While editing on the canvas the source is shown; a math label also
        # gets its rendering drawn just below the edit box, kept up to date
        # as it is typed (debounced, since matplotlib is slow).
        self._edit_renderer: QSvgRenderer | None = None
        self._edit_rect = QRectF()
        self._edit_timer: QTimer | None = None
        # Whether the label shows. A hidden label reports an empty bounding
        # rect: QGraphicsScene.itemsBoundingRect counts hidden items too, so
        # every switched-off slot would otherwise pad exports.
        self._showing = False
        # A first guess from the slot alone (the part's turn is not known
        # yet), so a math default is not rendered twice for nothing.
        self._align = line_alignment(
            LABEL_DIRECTIONS.get(label_def.direction, (0.0, 0.0)))

        family, size = _default_font()
        if label_def.font_family:
            family = label_def.font_family
        if label_def.font_size:
            size = label_def.font_size
        self._default_size = size
        self._default_family = family
        font = QFont(family)
        font.setPointSizeF(size)
        self.setFont(font)
        self.document().setDocumentMargin(0)
        opt = self.document().defaultTextOption()
        opt.setWrapMode(QTextOption.WrapMode.NoWrap)
        opt.setAlignment(_QT_ALIGN[self._align])
        self.document().setDefaultTextOption(opt)
        self.setDefaultTextColor(QColor(0, 0, 0))

        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsSelectable, False)
        self.setTextInteractionFlags(Qt.TextInteractionFlag.NoTextInteraction)
        self.setVisible(False)
        self._set_display_text()

    # -- State --------------------------------------------------------------

    @property
    def component(self) -> ComponentItem:
        return self._component

    @property
    def name(self) -> str:
        return self._def.name

    @property
    def label_def(self) -> LabelDef:
        return self._def

    @property
    def state(self) -> LabelState:
        return self._state

    @property
    def text(self) -> str:
        """The text shown: the instance's own, or the slot default."""
        return self._state.text if self._state.text is not None else self._def.default_text

    @property
    def shown_text(self) -> str:
        """What the label displays now: a live preview, else :attr:`text`."""
        return self._preview if self._preview is not None else self.text

    @property
    def is_editing(self) -> bool:
        return self._editing

    @property
    def is_previewing(self) -> bool:
        return self._preview is not None

    def preview_text(self, text: str | None) -> None:
        """Show *text* in place of the label's own while it is being typed
        elsewhere (the Properties panel), or go back to the committed text
        with None. A preview shows the label even if it is switched off,
        since committing typed text switches it on. Nothing is recorded:
        the caller commits through an undo command and then clears the
        preview with ``preview_text(None)`` *before* pushing it, so the
        command's old state is the real one."""
        if text is not None and text == self.text and self._state.shown:
            text = None
        if text == self._preview:
            return
        self._preview = text
        if not self._editing:
            self._set_display_text()
        self.refresh()

    def redraw(self) -> None:
        """Render the text again and re-place the label."""
        if not self._editing:
            self._set_display_text()
        self.refresh()

    def clear_preview(self) -> bool:
        """Drop a preview without redrawing (the caller is about to set the
        state, which redraws). Returns whether there was one."""
        had = self._preview is not None
        self._preview = None
        return had

    @property
    def default_size(self) -> float:
        """The slot's size: the SVG's font-size, else the annotation default."""
        return self._default_size

    @property
    def size(self) -> float:
        """The size shown: the instance's override, or the default."""
        return self._state.size if self._state.size is not None else self._default_size

    @property
    def default_family(self) -> str:
        """The slot's font: the SVG's font-family, else the annotation default."""
        return self._default_family

    @property
    def font_family(self) -> str:
        """The font shown: the instance's override, or the default."""
        return self._state.font or self._default_family

    def set_state(self, state: LabelState) -> None:
        had_preview = self.clear_preview()
        text_changed = (state.text != self._state.text)
        size_changed = (state.size != self._state.size)
        font_changed = (state.font != self._state.font)
        self._state = state
        if size_changed or font_changed:
            font = self.font()
            font.setPointSizeF(self.size)
            font.setFamily(self.font_family)
            self.setFont(font)
        if (text_changed or size_changed or font_changed or had_preview) \
                and not self._editing:
            self._set_display_text()
        self.refresh()

    def with_changes(self, **kw) -> LabelState:
        return replace(self._state, **kw)

    # -- Geometry -----------------------------------------------------------

    def _anchor_local(self) -> QPointF:
        """The slot's anchor in the parent's local frame, after stretch."""
        comp = self._component
        cdef = comp.component_def
        x, y = self._def.x, self._def.y
        sdx, sdy = comp.stretch_dx, comp.stretch_dy
        if self._def.stretch_mode == "center":
            x += sdx / 2
            y += sdy / 2
        else:
            if cdef.stretch_v_pos is not None and x > cdef.stretch_v_pos or cdef.stretch_v_repeat is not None and x > cdef.stretch_v_repeat[1]:
                x += sdx
            if cdef.stretch_h_pos is not None and y > cdef.stretch_h_pos or cdef.stretch_h_repeat is not None and y > cdef.stretch_h_repeat[1]:
                y += sdy
        return QPointF(x + self._state.offset_x, y + self._state.offset_y)

    @property
    def alignment(self) -> str:
        """``left`` / ``right`` / ``center``: how the lines line up."""
        return self._align

    def _fit_text_width(self) -> None:
        """Size the document to its longest line, so the line alignment has
        a width to work in (with no text width every line sits flush left)."""
        self.setTextWidth(-1)
        self.setTextWidth(self.document().idealWidth())

    def _set_alignment(self, align: str) -> None:
        if align == self._align:
            return
        self._align = align
        doc = self.document()
        opt = doc.defaultTextOption()
        opt.setAlignment(_QT_ALIGN[align])
        doc.setDefaultTextOption(opt)
        # Math is laid out by the renderer, so it has to be drawn again.
        if self._math_renderer is not None and not self._editing:
            self._set_display_text()

    def _text_rect(self) -> QRectF:
        if self._math_renderer is not None and not self._editing:
            return QRectF(self._math_rect)
        return super().boundingRect()

    def _place_rect(self) -> QRectF:
        """The box that is aligned on the anchor: the text box, cut down
        vertically to the ink of plain text, from the cap height of the first
        line to the baseline of the last. The line box also holds the space
        above capitals and below the baseline, so aligning it would leave a
        label visibly off centre in a box, and farther from a part on one
        side than on the other, depending on how the part is turned."""
        r = self._text_rect()
        if self._math_renderer is not None and not self._editing:
            return r
        doc = self.document()
        first, last = doc.firstBlock().layout(), doc.lastBlock().layout()
        if first is None or last is None or not first.lineCount() or not last.lineCount():
            return r
        top_line = first.lineAt(0)
        base_line = last.lineAt(last.lineCount() - 1)
        cap = QFontMetricsF(self.font()).capHeight()
        top = first.position().y() + top_line.y() + top_line.ascent() - cap
        bottom = last.position().y() + base_line.y() + base_line.ascent()
        if not (bottom > top):
            return r
        return QRectF(r.left(), r.top() + top, r.width(), bottom - top)

    def refresh(self) -> None:
        """Re-place the label after any change to the part or the slot."""
        self.prepareGeometryChange()
        comp = self._component
        pt = comp.transform()
        linear = QTransform(pt.m11(), pt.m12(), pt.m21(), pt.m22(), 0.0, 0.0)
        d = LABEL_DIRECTIONS.get(self._def.direction, (0.0, 0.0))
        tilt = label_tilt(linear, _orientation())
        if tilt is not None:
            # The growth direction as seen in the text's own (tilted) frame.
            screen = (QTransform().rotate(-tilt) if tilt else QTransform()) \
                .map(linear.map(QPointF(*d)))
            direction = (screen.x(), screen.y())
        else:
            direction = d
        self._set_alignment(self._state.justify
                            or line_alignment(direction, self._state.rotation))
        self._fit_text_width()
        # Turn the text first, then align the turned box, so a rotated label
        # beside a part still sits clear of it rather than swinging into it.
        rot = QTransform().rotate(-self._state.rotation)
        r = rot.mapRect(self._place_rect())
        a = align_point(direction, r.width(), r.height())
        a += r.topLeft()
        t = rot * QTransform.fromTranslate(-a.x(), -a.y())
        if tilt is not None:
            inv, ok = linear.inverted()
            if ok:
                if tilt:
                    t = t * QTransform().rotate(tilt)
                t = t * inv
        self.setTransform(t)
        self.setPos(self._anchor_local())
        hidden_doc = bool(getattr(comp.scene(), "labels_hidden", False))
        self._showing = (self._state.shown or self._preview is not None) \
            and not hidden_doc
        self.setVisible(self._showing)
        self.update()

    def boundingRect(self) -> QRectF:
        if not self._showing:
            return QRectF()
        r = self._text_rect()
        r = r.adjusted(-KNOCKOUT_PAD, -KNOCKOUT_PAD, KNOCKOUT_PAD, KNOCKOUT_PAD)
        if self._editing and self._edit_renderer is not None:
            r = r.united(self._edit_preview_box())
        return r

    def shape(self) -> QPainterPath:
        p = QPainterPath()
        p.addRect(self.boundingRect())
        return p

    # -- Text and math ------------------------------------------------------

    def _set_display_text(self) -> None:
        from diagrammer.items.annotation_item import _has_any_math
        text = self.shown_text
        self._math_renderer = None
        self._math_rect = QRectF()
        self.setPlainText(text)
        if not _has_any_math(text):
            return
        renderer = self._render_math(text)
        if renderer is None:
            return
        vb = renderer.viewBoxF()
        self._math_renderer = renderer
        self._math_rect = QRectF(0, 0, vb.width(), vb.height())

    def _render_math(self, text: str) -> QSvgRenderer | None:
        from diagrammer.items.annotation_item import _render_latex_svg
        try:
            # Match the live text's size on screen. matplotlib sizes in
            # points of 1/72 in; Qt turns points into pixels at the
            # screen's logical DPI (72 on macOS, 96 elsewhere).
            from PySide6.QtGui import QFontInfo
            px = QFontInfo(self.font()).pixelSize() or self.font().pointSizeF()
            svg = _render_latex_svg(text, float(px),
                                    display_color(self.defaultTextColor()),
                                    font_family=self.font().family(),
                                    align=self._align)
        except Exception:
            logger.debug("Label math render failed", exc_info=True)
            svg = None
        if not svg:
            return None
        renderer = QSvgRenderer(svg)
        return renderer if renderer.isValid() else None

    # -- Live math preview while editing on the canvas ----------------------

    def _edit_preview_box(self) -> QRectF:
        """Where the rendered preview sits: just below the edit box."""
        r = self._text_rect()
        top = r.bottom() + KNOCKOUT_PAD + EDIT_PREVIEW_GAP
        w, h = self._edit_rect.width(), self._edit_rect.height()
        # Line it up with the edit box the way the label's lines line up.
        if self._align == "right":
            left = r.right() - w
        elif self._align == "center":
            left = r.center().x() - w / 2
        else:
            left = r.left()
        return QRectF(left, top, w, h).adjusted(
            -KNOCKOUT_PAD, -KNOCKOUT_PAD, KNOCKOUT_PAD, KNOCKOUT_PAD)

    def _schedule_edit_preview(self) -> None:
        if self._edit_timer is None:
            self._edit_timer = QTimer(self)
            self._edit_timer.setSingleShot(True)
            self._edit_timer.setInterval(MATH_PREVIEW_DELAY_MS)
            self._edit_timer.timeout.connect(self._update_edit_preview)
        self._edit_timer.start()

    def _update_edit_preview(self) -> None:
        # A timer slot Qt calls: never let an exception escape (CLAUDE.md).
        try:
            if not self._editing:
                return
            from diagrammer.items.annotation_item import _has_any_math
            text = self.toPlainText().rstrip("\n")
            renderer = self._render_math(text) if _has_any_math(text) else None
            self.prepareGeometryChange()
            self._edit_renderer = renderer
            if renderer is not None:
                vb = renderer.viewBoxF()
                self._edit_rect = QRectF(0, 0, vb.width(), vb.height())
            else:
                self._edit_rect = QRectF()
            self.update()
        except Exception:
            logger.debug("Label edit preview failed", exc_info=True)

    def _drop_edit_preview(self) -> None:
        if self._edit_timer is not None:
            self._edit_timer.stop()
        if self._edit_renderer is not None:
            self.prepareGeometryChange()
        self._edit_renderer = None
        self._edit_rect = QRectF()

    # -- Editing ------------------------------------------------------------

    def start_editing(self) -> None:
        if self._editing:
            return
        self._editing = True
        self._preview = None
        self.setPlainText(self.text)
        self.setTextInteractionFlags(Qt.TextInteractionFlag.TextEditorInteraction)
        self.setFocus(Qt.FocusReason.MouseFocusReason)
        cursor = self.textCursor()
        cursor.select(QTextCursor.SelectionType.Document)
        self.setTextCursor(cursor)
        self.refresh()
        self._update_edit_preview()

    def finish_editing(self, commit: bool = True) -> None:
        if not self._editing:
            return
        self._editing = False
        self._drop_edit_preview()
        self.setTextInteractionFlags(Qt.TextInteractionFlag.NoTextInteraction)
        cursor = self.textCursor()
        cursor.clearSelection()
        self.setTextCursor(cursor)
        # A line break typed with Shift+Return comes back as "\n". Drop a
        # trailing one: it would only pad the label with an empty line.
        new_text = self.toPlainText().rstrip("\n")
        scene = self._component.scene()
        if commit and new_text != self.text and scene is not None \
                and hasattr(scene, "undo_stack"):
            from diagrammer.commands.label_command import SetLabelStateCommand
            scene.undo_stack.push(SetLabelStateCommand(
                self._component, self.name, self._state,
                self.with_changes(text=new_text), "Edit Label"))
        else:
            self._set_display_text()
            self.refresh()

    def keyPressEvent(self, event) -> None:
        # Return or Cmd/Ctrl+Return commits, Shift+Return starts a new line
        # (Qt's own line break, read back as "\n"), Escape cancels.
        if self._editing:
            if event.key() == Qt.Key.Key_Escape:
                self.finish_editing(commit=False)
                event.accept()
                return
            if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and \
                    not event.modifiers() & Qt.KeyboardModifier.ShiftModifier:
                self.finish_editing()
                event.accept()
                return
        super().keyPressEvent(event)
        if self._editing:
            self.refresh()
            self._schedule_edit_preview()

    def focusOutEvent(self, event) -> None:
        super().focusOutEvent(event)
        if self._editing:
            self.finish_editing()

    def mouseDoubleClickEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton and not self._editing:
            self.start_editing()
            event.accept()
            return
        super().mouseDoubleClickEvent(event)

    # -- Painting -----------------------------------------------------------

    def paint(self, painter: QPainter, option, widget=None) -> None:
        # Never let an exception escape into Qt's C++ paint call (see
        # CLAUDE.md, the single-process crash notes).
        try:
            self._paint(painter, option, widget)
        except Exception:
            logger.debug("Label paint failed", exc_info=True)

    def _paint(self, painter: QPainter, option, widget) -> None:
        from diagrammer.items.annotation_item import (
            _outlines_setting_enabled,
            _paint_document_as_outlines,
            _painter_target_is_vector_export,
        )
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        r = self._text_rect()
        box = r.adjusted(-KNOCKOUT_PAD, -KNOCKOUT_PAD, KNOCKOUT_PAD, KNOCKOUT_PAD)
        # While editing, always knock out and outline the box, so the text
        # being typed reads clearly over wires and it is plain that this is
        # an edit (never seen in an export: editing ends before one).
        if self._state.knockout or self._editing:
            painter.fillRect(box, display_color(_background_color()))
        if self._editing:
            pen = QPen(EDIT_OUTLINE, 1.0)
            pen.setCosmetic(True)
            painter.save()
            painter.setPen(pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRect(r.adjusted(-1.0, -1.0, 1.0, 1.0))
            painter.restore()
            if self._edit_renderer is not None:
                pbox = self._edit_preview_box()
                painter.fillRect(pbox, display_color(_background_color()))
                pen = QPen(EDIT_OUTLINE, 1.0, Qt.PenStyle.DotLine)
                pen.setCosmetic(True)
                painter.save()
                painter.setPen(pen)
                painter.drawRect(pbox)
                vs = self._edit_renderer.viewBoxF()
                inner = pbox.adjusted(KNOCKOUT_PAD, KNOCKOUT_PAD,
                                      -KNOCKOUT_PAD, -KNOCKOUT_PAD)
                painter.translate(inner.left() - vs.x(), inner.top() - vs.y())
                painter.setPen(Qt.PenStyle.NoPen)
                self._edit_renderer.render(painter, vs)
                painter.restore()

        if self._math_renderer is not None and not self._editing:
            from PySide6.QtSvg import QSvgGenerator
            vs = self._math_renderer.viewBoxF()
            painter.save()
            painter.translate(-vs.x(), -vs.y())
            if isinstance(painter.device(), QSvgGenerator):
                pic = QPicture()
                pp = QPainter(pic)
                pp.setPen(Qt.PenStyle.NoPen)
                self._math_renderer.render(pp, vs)
                pp.end()
                pic.play(painter)
            else:
                painter.setPen(Qt.PenStyle.NoPen)
                self._math_renderer.render(painter, vs)
            painter.restore()
            return

        if (not self._editing and _painter_target_is_vector_export(painter)
                and _outlines_setting_enabled()):
            _paint_document_as_outlines(painter, self.document(),
                                        display_color(self.defaultTextColor()))
            return

        # Inverted polarity: draw the document with the colour mapped, as
        # AnnotationItem does. Swapping defaultTextColor here would schedule
        # another paint from inside this one.
        shown = display_color(self.defaultTextColor())
        if not self._editing and shown != self.defaultTextColor():
            from PySide6.QtGui import QAbstractTextDocumentLayout, QPalette
            ctx = QAbstractTextDocumentLayout.PaintContext()
            pal = QPalette(ctx.palette)
            pal.setColor(QPalette.ColorRole.Text, shown)
            ctx.palette = pal
            ctx.clip = option.exposedRect
            painter.save()
            self.document().documentLayout().draw(painter, ctx)
            painter.restore()
            return
        super().paint(painter, option, widget)
