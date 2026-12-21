"""
LC Stencil Studio
Pixmap Item
Release 0.6.7

The item is responsible only for image display, movement and selection.
Resize is handled exclusively by SelectionOverlay.
"""

from PySide6.QtWidgets import QGraphicsPixmapItem, QGraphicsPathItem
from PySide6.QtCore import Qt, QRectF
from PySide6.QtGui import QPainterPath, QPen, QColor
from core.layers import OPERATION_COLORS


class ResizablePixmapItem(QGraphicsPixmapItem):

    def __init__(self, pixmap):

        super().__init__(pixmap)

        self.setFlags(
            QGraphicsPixmapItem.GraphicsItemFlag.ItemIsMovable |
            QGraphicsPixmapItem.GraphicsItemFlag.ItemIsSelectable |
            QGraphicsPixmapItem.GraphicsItemFlag.ItemSendsGeometryChanges
        )

        self.setTransformationMode(
            Qt.TransformationMode.SmoothTransformation
        )

        self._vector_item = None
        self._vector_only = False
        self._operation = "cut"

    def set_operation_color(self, operation):
        self._operation = operation
        if self._vector_item is not None:
            pen = self._vector_item.pen()
            pen.setColor(QColor(OPERATION_COLORS[operation]))
            self._vector_item.setPen(pen)

    def artwork_rect(self):
        """Physical image bounds, excluding Qt's half-pixel paint padding."""
        return QRectF(self.offset(), self.pixmap().deviceIndependentSize())

    def show_vector_path(self, contours, only=False):
        if self._vector_item is None:
            self._vector_item = QGraphicsPathItem(self)
            self._vector_item.setZValue(100)
            self._vector_item.setAcceptedMouseButtons(Qt.MouseButton.NoButton)
            pen = QPen(QColor(OPERATION_COLORS[self._operation]))
            pen.setCosmetic(True)
            pen.setWidthF(1.5)
            self._vector_item.setPen(pen)
        path = QPainterPath()
        for points in contours:
            path.moveTo(*points[0])
            for point in points[1:]:
                path.lineTo(*point)
            path.closeSubpath()
        self._vector_item.setPath(path)
        self._vector_item.show()
        self.set_vector_only(only)

    def set_vector_only(self, only):
        self._vector_only = bool(only and self._vector_item is not None
                                 and self._vector_item.isVisible())
        self.update()

    def clear_vector_path(self):
        if self._vector_item is not None:
            self._vector_item.hide()
            self._vector_item.setPath(QPainterPath())
        self._vector_only = False
        self.update()

    def paint(self, painter, option, widget=None):
        if self._vector_only:
            # Preserve the source pixmap, item geometry and hit-test shape.
            painter.fillRect(self.boundingRect(), QColor("white"))
        else:
            super().paint(painter, option, widget)
