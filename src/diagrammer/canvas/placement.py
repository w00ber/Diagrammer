"""Click-to-place: a library part that follows the cursor until a click drops it.

Started by double-clicking a part in a library table (the table tab hands the
part to the last diagram and switches to it). The part shows as a translucent
ghost under the pointer; a left click places it through the same undoable path
as a drag-and-drop from the library panel, Shift+click places it and keeps the
ghost for another copy, and Escape or a right click gives up.

The ghost is a plain ``QGraphicsItem``, not a ``ComponentItem``: the scene's
port, wire and save logic look for ``ComponentItem`` and so never see it.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtWidgets import QGraphicsItem

if TYPE_CHECKING:
    from diagrammer.canvas.view import DiagramView
    from diagrammer.models.component_def import ComponentDef

# Above every diagram item and the view's own overlays.
_GHOST_Z = 1e6
_GHOST_OPACITY = 0.55


class _PlacementGhost(QGraphicsItem):
    """The part's artwork, drawn translucent where it would land."""

    def __init__(self, comp_def: ComponentDef) -> None:
        super().__init__()
        from diagrammer.items.component_item import ComponentItem
        # A scratch item, never added to a scene: it gives the ghost the
        # exact size, renderer and grid anchor that the placed part will have.
        self.proxy = ComponentItem(comp_def)
        self._rect = QRectF(0, 0, self.proxy._width, self.proxy._height)
        self.setTransform(self.proxy.transform())
        self.setOpacity(_GHOST_OPACITY)
        self.setZValue(_GHOST_Z)
        self.setAcceptedMouseButtons(Qt.MouseButton.NoButton)
        self.setAcceptHoverEvents(False)

    def boundingRect(self) -> QRectF:
        return self._rect

    def paint(self, painter, option, widget=None) -> None:  # noqa: ANN001
        renderer = getattr(self.proxy, "_renderer", None)
        if renderer is not None:
            renderer.render(painter, self._rect)


class LibraryPlacement:
    """One part waiting under the cursor of one view."""

    def __init__(self, view: DiagramView, comp_def: ComponentDef) -> None:
        self.view = view
        self.comp_def = comp_def
        self.ghost = _PlacementGhost(comp_def)
        # Hold the part by its middle, not its top-left corner.
        self._grip = self.ghost.transform().map(self.ghost.boundingRect().center())
        view.scene().addItem(self.ghost)
        viewport = view.viewport()
        viewport.setCursor(Qt.CursorShape.CrossCursor)
        # The ghost follows a pointer with no button down, which Qt only
        # reports to a widget that tracks the mouse.
        self._previous_tracking = viewport.hasMouseTracking()
        viewport.setMouseTracking(True)
        # And in case moves still go elsewhere (a grab some other widget
        # kept), follow the pointer itself while it is over this canvas.
        from PySide6.QtCore import QTimer
        self._last_global = None
        self._poll = QTimer(viewport)
        self._poll.setInterval(16)
        self._poll.timeout.connect(self._track_pointer)
        self._poll.start()

    # -- where it lands --

    def drop_point(self, view_pos) -> QPointF:  # noqa: ANN001
        """The point handed to ``place_library_component`` for *view_pos*."""
        scene_pos = self.view.mapToScene(view_pos.toPoint())
        return self.view.snap(scene_pos - self._grip)

    def ghost_pos(self, drop: QPointF) -> QPointF:
        """Where ``AddComponentCommand`` will put the part for *drop*."""
        spacing = getattr(self.view, "grid_spacing", None)
        if spacing and getattr(self.view, "_snap_enabled", True):
            return self.ghost.proxy.grid_aligned_pos(drop, spacing)
        return drop

    def follow(self, view_pos) -> None:  # noqa: ANN001
        self.ghost.setPos(self.ghost_pos(self.drop_point(view_pos)))
        self.ghost.setVisible(True)

    def follow_cursor(self) -> None:
        """Put the ghost under the pointer now, if it is over the view."""
        from PySide6.QtGui import QCursor
        local = self.view.viewport().mapFromGlobal(QCursor.pos())
        if self.view.viewport().rect().contains(local):
            self.follow(QPointF(local))
        else:
            # Off the canvas: show it in the middle so the user sees it waiting.
            centre = self.view.viewport().rect().center()
            self.follow(QPointF(centre))

    def _track_pointer(self) -> None:
        from PySide6.QtGui import QCursor
        glob = QCursor.pos()
        if glob == self._last_global:
            return
        self._last_global = glob
        viewport = self.view.viewport()
        local = viewport.mapFromGlobal(glob)
        if viewport.rect().contains(local):
            self.follow(QPointF(local))

    # -- events; each returns True when it consumed the event --

    def press(self, event) -> bool:  # noqa: ANN001
        button = event.button()
        view = self.view
        if button == Qt.MouseButton.RightButton:
            # The release (and the context menu it would open) is ours too.
            view._swallow_placement_release = True
            view._suppress_placement_menu = True
            view.cancel_library_placement()
            return True
        if button != Qt.MouseButton.LeftButton:
            return False  # middle-button pan keeps working
        view._swallow_placement_release = True
        drop = self.drop_point(event.position())
        if not event.modifiers() & Qt.KeyboardModifier.ShiftModifier:
            view.cancel_library_placement()
        view.place_library_component(self.comp_def, drop)
        return True

    def move(self, event) -> bool:  # noqa: ANN001
        self.follow(event.position())
        return False  # let the view keep its hover feedback

    def finish(self) -> None:
        """Take the ghost off the canvas and restore the pointer."""
        self._poll.stop()
        self._poll.deleteLater()
        scene = self.ghost.scene()
        if scene is not None:
            scene.removeItem(self.ghost)
        viewport = self.view.viewport()
        self.view._update_cursor()
        viewport.setMouseTracking(self._previous_tracking)
