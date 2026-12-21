"""
LC Stencil Studio
Canvas Widget
Release 0.9.8-dev
"""

import math

from PySide6.QtWidgets import QGraphicsView, QGraphicsScene
from PySide6.QtGui import QPainter, QBrush, QColor, QTransform
from PySide6.QtCore import Qt, QPoint, QPointF, Signal

from core.viewport import Viewport
from engine.canvas_engine import CanvasEngine
from engine.image_engine import ImageEngine
from ui.widgets.selection_overlay import SelectionOverlay


class Canvas(QGraphicsView):

    geometryChanged = Signal()

    def __init__(self, project):
        super().__init__()
        self.setViewportUpdateMode(QGraphicsView.ViewportUpdateMode.FullViewportUpdate)
        self.project = project
        self.viewport_state = Viewport()
        self.scene = QGraphicsScene(self)
        self.setScene(self.scene)
        self.canvas_engine = CanvasEngine(self.scene)
        self.image_engine = ImageEngine(self.scene)
        self.selection_overlay = None
        self.current_selected_item = None
        self.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.setBackgroundBrush(QBrush(QColor(70, 70, 70)))
        self.setSceneRect(-3000, -3000, 6000, 6000)
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.setResizeAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self._panning = False
        self._last_pos = QPoint()
        self.canvas_engine.draw_project(project)
        self.scene.selectionChanged.connect(self.update_selection)

    def reset_for_project(self, project):
        self.selection_overlay = None
        self.current_selected_item = None
        self.image_engine.reset_state()
        self.project = project
        self.resetTransform()
        self.viewport_state.reset()
        self._panning = False
        self.setCursor(Qt.CursorShape.ArrowCursor)
        self.canvas_engine.draw_project(project)

    def _remove_selection_overlay(self):
        overlay = self.selection_overlay
        self.selection_overlay = None
        if overlay is not None:
            overlay.setParentItem(None)
            if overlay.scene() is self.scene:
                self.scene.removeItem(overlay)

    def selected_item(self):
        return next((item for item in self.scene.selectedItems()
                     if self.image_engine.record_for(item) is not None), None)

    def update_selection(self):
        item = self.selected_item()
        self.image_engine.set_active(item)
        editable = self.image_engine.can_edit(self.image_engine.active)
        if item is self.current_selected_item and (self.selection_overlay is not None) == editable:
            return
        self._remove_selection_overlay()
        self.current_selected_item = item
        if editable:
            self.selection_overlay = SelectionOverlay(item)
            self.selection_overlay.setVisible(True)
            self.selection_overlay.update()

    def select_item(self, item):
        record = self.image_engine.record_for(item)
        self.scene.clearSelection()
        if record is not None and record.layer.visible:
            item.setSelected(True)
        self.update_selection()
        # A hidden layer remains selected in the layer list for inspection
        # and re-showing, but is never selected on the QGraphicsScene.
        if record is not None and not record.layer.visible:
            self.image_engine.set_active(item)
        self.geometryChanged.emit()

    def editable_item(self):
        item = self.selected_item()
        return item if self.image_engine.can_edit(self.image_engine.record_for(item)) else None

    def change_active_layer(self, **changes):
        record = self.image_engine.active
        if not self.image_engine.set_layer(record, **changes):
            return False
        self.project.modified = True
        self.select_item(record.item)
        return True

    def reorder_active_layer(self, destination):
        if not self.image_engine.reorder_layer(self.image_engine.active, destination):
            return False
        self.project.modified = True
        self.geometryChanged.emit()
        return True

    def _finish_group_change(self, active, changed):
        if changed:
            self.project.modified = True
            self.select_item(active.item if active else None)
        return changed

    def configure_group(self, old_group, name, member_ids):
        active = self.image_engine.active
        return self._finish_group_change(active, self.image_engine.configure_group(old_group, name, member_ids))

    def change_active_group(self, **changes):
        active = self.image_engine.active
        return self._finish_group_change(active, self.image_engine.change_group(active.layer.group, **changes)) if active else False

    def order_active_group(self, top):
        active = self.image_engine.active
        return self._finish_group_change(active, self.image_engine.order_group(active.layer.group, top)) if active else False

    def _editable_group(self):
        active = self.image_engine.active
        members = self.image_engine.group_records(active.layer.group) if active else []
        if not members or not all(r.editable for r in members):
            raise ValueError("Tutti i membri del gruppo devono essere visibili e sbloccati")
        return members

    def translate_group(self, dx, dy):
        members = self._editable_group()
        if not all(math.isfinite(v) for v in (dx,dy)):
            raise ValueError("Spostamento non valido")
        if dx == dy == 0:
            return False
        positions = [r.item.pos()+QPointF(dx,dy) for r in members]
        if not all(math.isfinite(p.x()) and math.isfinite(p.y()) for p in positions):
            raise ValueError("Spostamento non valido")
        for r,pos in zip(members,positions):
            r.item.setPos(pos)
        self.project.modified = True
        self.geometryChanged.emit()
        return True

    def center_group(self):
        members = self._editable_group()
        material = self.material_rect()
        if material is None:
            return False
        bounds = members[0].item.mapRectToScene(members[0].item.artwork_rect())
        for record in members[1:]:
            bounds = bounds.united(record.item.mapRectToScene(record.item.artwork_rect()))
        delta = material.center()-bounds.center()
        return self.translate_group(delta.x(),delta.y())

    @staticmethod
    def apply_item_geometry(item, geometry, *, physical=False):
        """Legacy LCS dimensions include Qt paint padding; live CAD does not."""
        if not geometry:
            return
        rect = item.artwork_rect() if physical else item.boundingRect()
        current_transform = item.transform()
        width = geometry.get("width", rect.width() * abs(current_transform.m11()))
        height = geometry.get("height", rect.height() * abs(current_transform.m22()))
        x = geometry.get("x", item.pos().x())
        y = geometry.get("y", item.pos().y())
        rotation = geometry.get("rotation", item.rotation())
        values = [float(v) for v in (width, height, x, y, rotation)]
        width, height, x, y, rotation = values
        if not all(math.isfinite(v) for v in values) or min(width, height, rect.width(), rect.height()) <= 0:
            raise ValueError("Geometria dell'immagine non valida")
        transform = QTransform()
        transform.scale(width / rect.width(), height / rect.height())
        item.setTransform(transform)
        item.setTransformOriginPoint(rect.center())
        item.setRotation(rotation)
        item.setPos(x, y)

    def restore_project(self, project, prepared):
        """Use only previously decoded records; the engine instance stays stable."""
        self.reset_for_project(project)
        selected = prepared.image_item
        self.image_engine.adopt(prepared)
        self.select_item(selected)
        self.geometryChanged.emit()

    def change_material(self, material):
        """Resize only the sheet; keep every artwork record and transform."""
        item = self.canvas_engine.material_item
        if item is None or material == self.project.material:
            return False
        if (not material.name.strip()
                or not all(math.isfinite(v) for v in (material.width, material.height, material.thickness))
                or min(material.width, material.height) <= 0 or material.thickness < 0):
            return False
        item.setRect(0, 0, material.width, material.height)
        item.setPos(-material.width / 2, -material.height / 2)
        self.project.material = material
        self.project.kerf_mm = 0.0
        self.project.modified = True
        self.geometryChanged.emit()
        return True

    def material_rect(self):
        item = self.canvas_engine.material_item
        return item.mapRectToScene(item.rect()) if item is not None else None

    def get_selected_geometry(self):
        return self.get_artwork_geometry(self.image_engine.image_item)

    def get_artwork_geometry(self, item):
        return self._item_geometry(item, physical=True)

    def get_item_geometry(self, item):
        # Keep the original LCS v1/v2 serialization contract. Changing these
        # saved dimensions would silently resize drawings in earlier builds.
        return self._item_geometry(item, physical=False)

    def _item_geometry(self, item, *, physical):
        if item is None:
            return None
        rect = item.artwork_rect() if physical else item.boundingRect()
        transform = item.transform()
        return {
            "x": item.pos().x(),
            "y": item.pos().y(),
            "width": abs(rect.width() * transform.m11()),
            "height": abs(rect.height() * transform.m22()),
            "rotation": item.rotation(),
        }

    def set_selected_geometry(self, x=None, y=None, width=None, height=None,
                              rotation=None, lock_aspect=True):
        item = self.editable_item()
        if item is None:
            return False
        rect = item.artwork_rect()
        current = self.get_selected_geometry()
        if width is None:
            width = current["width"]
        if height is None:
            height = current["height"]
        if lock_aspect and rect.width() > 0 and rect.height() > 0:
            ratio = rect.width() / rect.height()
            if abs(width - current["width"]) >= abs(height - current["height"]):
                height = width / ratio
            else:
                width = height * ratio
        try:
            self.apply_item_geometry(
                item, {"width": width, "height": height,
                       "x": current["x"] if x is None else x,
                       "y": current["y"] if y is None else y,
                       "rotation": current["rotation"] if rotation is None else rotation}, physical=True)
        except (ValueError, TypeError):
            return False
        if self.selection_overlay:
            self.selection_overlay.update()
        self.project.modified = True
        self.geometryChanged.emit()
        return True

    def center_selected(self):
        item = self.editable_item()
        if item is None:
            return False
        material_rect = self.material_rect()
        if material_rect is None:
            return False
        item_rect = item.mapRectToScene(item.artwork_rect())
        delta = material_rect.center() - item_rect.center()
        item.setPos(item.pos() + delta)
        self.project.modified = True
        self.geometryChanged.emit()
        return True

    def reset_selected_transform(self):
        item = self.editable_item()
        if item is None:
            return False
        item.setTransform(QTransform())
        item.setRotation(0)
        item.setPos(0, 0)
        if self.selection_overlay:
            self.selection_overlay.update()
        self.project.modified = True
        self.geometryChanged.emit()
        return True

    def delete_selected(self):
        item = self.editable_item()
        if item is None:
            return False
        self._remove_selection_overlay()
        self.current_selected_item = None
        if not self.image_engine.remove(item):
            return False
        self.update_selection()
        self.project.modified = True
        self.geometryChanged.emit()
        return True

    def duplicate_selected(self):
        item = self.editable_item()
        if item is None:
            return False
        clone = self.image_engine.duplicate(item)
        if clone is None:
            return False
        self.select_item(clone.item)
        self.project.modified = True
        self.geometryChanged.emit()
        return True

    def fit_selected_to_material(self):
        item = self.editable_item()
        material_rect = self.material_rect()
        if item is None or material_rect is None:
            return False
        bounds = item.mapRectToScene(item.artwork_rect())
        if min(bounds.width(), bounds.height(), material_rect.width(), material_rect.height()) <= 0:
            return False
        # Fit the rotated bounding rectangle while keeping the current aspect
        # and rotation. An oversized grid or another artwork cannot affect it.
        ratio = min(material_rect.width() / bounds.width(),
                    material_rect.height() / bounds.height())
        current = item.transform()
        transform = QTransform()
        transform.scale(abs(current.m11()) * ratio, abs(current.m22()) * ratio)
        item.setTransform(transform)
        self.center_selected()
        if self.selection_overlay:
            self.selection_overlay.update()
        return True

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.MiddleButton:
            self._panning = True
            self._last_pos = event.pos()
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
            event.accept()
            return
        previous = self.image_engine.active
        super().mousePressEvent(event)
        self.update_selection()
        if self.image_engine.active is not previous:
            self.geometryChanged.emit()

    def mouseMoveEvent(self, event):
        if self._panning:
            delta = event.pos() - self._last_pos
            self._last_pos = event.pos()
            self.horizontalScrollBar().setValue(self.horizontalScrollBar().value() - delta.x())
            self.verticalScrollBar().setValue(self.verticalScrollBar().value() - delta.y())
            event.accept()
            return
        super().mouseMoveEvent(event)
        if self.editable_item() is not None and event.buttons() & Qt.MouseButton.LeftButton:
            self.project.modified = True
            self.geometryChanged.emit()

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.MiddleButton:
            self._panning = False
            self.setCursor(Qt.CursorShape.ArrowCursor)
            event.accept()
            return
        super().mouseReleaseEvent(event)
        if self.selected_item() is not None:
            self.geometryChanged.emit()

    def wheelEvent(self, event):
        old_zoom = self.viewport_state.zoom
        if event.angleDelta().y() > 0:
            self.viewport_state.zoom_in()
        else:
            self.viewport_state.zoom_out()
        factor = self.viewport_state.zoom / old_zoom
        self.scale(factor, factor)

    def fit_material(self):
        material_rect = self.material_rect()
        if material_rect is None:
            return False
        self.resetTransform()
        self.viewport_state.reset()
        self.fitInView(material_rect, Qt.AspectRatioMode.KeepAspectRatio)
        self.centerOn(material_rect.center())
        return True

    def import_image(self, filename):
        result = self.image_engine.load_image(filename)
        if result:
            item = self.image_engine.image_item
            self.select_item(item)
            self.project.modified = True
            self.geometryChanged.emit()
        return result
