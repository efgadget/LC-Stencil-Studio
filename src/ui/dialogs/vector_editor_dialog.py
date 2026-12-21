"""Dedicated modal node editor: edits are transactional until Apply."""
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (
    QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFormLayout,
    QGraphicsItem, QGraphicsScene, QGraphicsView, QHBoxLayout, QLabel,
    QPushButton, QSpinBox, QVBoxLayout, QWidget,
)

from core.vector_editing import VectorEditSession
from core.vector_tracing import signed_area2


def _path(rings):
    path = QPainterPath()
    for ring in rings:
        path.moveTo(*ring[0])
        for point in ring[1:]:
            path.lineTo(*point)
        path.closeSubpath()
    return path


def _pen(color, width):
    pen = QPen(QColor(color))
    pen.setCosmetic(True)
    pen.setWidthF(width)
    return pen


class NodeView(QGraphicsView):
    def __init__(self, editor):
        super().__init__()
        self.editor = editor
        self.drag_node = None
        self.drag_moved = False
        self.drag_start = None
        self.drag_offset = QPointF()
        self.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.setDragMode(QGraphicsView.DragMode.ScrollHandDrag)
        self.setBackgroundBrush(QBrush(QColor("#e5e9ef")))

    def wheelEvent(self, event):
        factor = 1.2 if event.angleDelta().y() > 0 else 1/1.2
        scale = self.transform().m11()
        if 0.0001 < scale*factor < 1000:
            self.scale(factor,factor)
        event.accept()

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            pos = event.position().toPoint()
            ring = self.editor.ring
            distances = [(self.mapFromScene(QPointF(*p))-pos).manhattanLength() for p in ring]
            index = min(range(len(distances)), key=distances.__getitem__)
            if distances[index] <= 12:
                self.editor.select_node(index)
                self.drag_node = index
                self.drag_moved = False
                self.drag_start = pos
                self.drag_offset = self.mapToScene(pos) - QPointF(*ring[index])
                event.accept()
                return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self.drag_node is not None:
            pixel = event.position().toPoint()
            self.drag_moved = self.drag_moved or (pixel-self.drag_start).manhattanLength()>3
            if self.drag_moved:
                pos = self.mapToScene(pixel) - self.drag_offset
                self.editor.preview_drag(self.drag_node,pos)
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if self.drag_node is not None and event.button() == Qt.MouseButton.LeftButton:
            index = self.drag_node
            self.drag_node = None
            if self.drag_moved:
                pos = self.mapToScene(event.position().toPoint()) - self.drag_offset
                self.editor.commit_drag(index,pos)
            event.accept()
            return
        super().mouseReleaseEvent(event)


class VectorEditorDialog(QDialog):
    def __init__(self, result, parent=None):
        super().__init__(parent)
        self.session = VectorEditSession(result)
        self.setWindowTitle("Editor vettoriale — LC Stencil Studio")
        self.resize(1060,730)
        self._updating = False
        self._ring_index = 0
        self._node_index = 0
        root = QHBoxLayout(self)
        self.view = NodeView(self)
        self.scene = QGraphicsScene(self)
        self.view.setScene(self.scene)
        root.addWidget(self.view,1)
        sidebar = QWidget()
        sidebar.setMinimumWidth(270)
        side = QVBoxLayout(sidebar)
        root.addWidget(sidebar)
        form = QFormLayout()
        self.contours = QComboBox()
        self.contours.currentIndexChanged.connect(self.change_ring)
        self.node = QSpinBox()
        self.node.setMinimum(1)
        self.node.valueChanged.connect(self.change_node)
        self.x_spin = QDoubleSpinBox()
        self.y_spin = QDoubleSpinBox()
        for spin, limit in ((self.x_spin,result.width),(self.y_spin,result.height)):
            spin.setDecimals(3)
            spin.setRange(0,limit)
            spin.setSingleStep(0.1)
            spin.setSuffix(" px")
        form.addRow("Contorno",self.contours)
        form.addRow("Nodo",self.node)
        form.addRow("X",self.x_spin)
        form.addRow("Y",self.y_spin)
        side.addLayout(form)

        self.move_button = QPushButton("Applica coordinate")
        self.move_button.clicked.connect(self.move_from_fields)
        side.addWidget(self.move_button)
        self.insert_button = QPushButton("Inserisci nodo dopo")
        self.insert_button.clicked.connect(self.insert_node)
        side.addWidget(self.insert_button)
        self.delete_button = QPushButton("Cancella nodo")
        self.delete_button.clicked.connect(self.delete_node)
        side.addWidget(self.delete_button)
        self.bevel_button = QPushButton("Smussa angoli (15%)")
        self.bevel_button.setToolTip("Sostituisce ogni angolo con un piccolo segmento. Controlla ponticelli e dettagli.")
        self.bevel_button.clicked.connect(self.bevel)
        side.addWidget(self.bevel_button)
        history = QHBoxLayout()
        self.undo_button = QPushButton("Annulla")
        self.undo_button.clicked.connect(self.undo)
        history.addWidget(self.undo_button)
        self.redo_button = QPushButton("Ripeti")
        self.redo_button.clicked.connect(self.redo)
        history.addWidget(self.redo_button)
        side.addLayout(history)
        fit = QPushButton("Adatta vista")
        fit.clicked.connect(self.fit)
        side.addWidget(fit)
        self.info = QLabel()
        self.info.setWordWrap(True)
        side.addWidget(self.info)
        self.status = QLabel("Trascina un nodo blu o inserisci le coordinate. Rotella: zoom.")
        self.status.setWordWrap(True)
        side.addWidget(self.status)
        side.addStretch()
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save|QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Save).setText("Applica modifiche")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        side.addWidget(buttons)
        self._draw()
        self.fit()

    @property
    def edited_result(self):
        return self.session.current

    @property
    def ring(self):
        return self.edited_result.contours[self._ring_index]

    def showEvent(self,event):
        super().showEvent(event)
        if not getattr(self,"_shown",False):
            self._shown = True
            self.fit()

    def fit(self):
        self.view.fitInView(self.scene.sceneRect(), Qt.AspectRatioMode.KeepAspectRatio)

    def _draw(self):
        result = self.edited_result
        self._ring_index = min(self._ring_index,len(result.contours)-1)
        self._node_index = min(self._node_index,len(self.ring)-1)
        self._updating = True
        try:
            self.contours.clear()
            for i,ring in enumerate(result.contours):
                kind = "Esterno" if signed_area2(ring)>0 else "Isola"
                self.contours.addItem(f"{i+1} · {kind} ({len(ring)} nodi)")
            self.contours.setCurrentIndex(self._ring_index)
            self.scene.clear()
            rect = QRectF(0,0,result.width,result.height)
            pad = max(1,max(result.width,result.height)*0.07)
            self.scene.setSceneRect(rect.adjusted(-pad,-pad,pad,pad))
            self.scene.addRect(rect,_pen("#8994a2",1),QBrush(QColor("white")))
            other = tuple(r for i,r in enumerate(result.contours) if i != self._ring_index)
            self.scene.addPath(_path(other),_pen("#bc3444",1.3))
            self._active_path = self.scene.addPath(_path((self.ring,)),_pen("#2468ba",2))
            self._handles = []
            for p in self.ring:
                handle = self.scene.addEllipse(-4,-4,8,8,_pen("#2468ba",1),QBrush(QColor("white")))
                handle.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIgnoresTransformations)
                handle.setPos(*p)
                handle.setZValue(3)
                handle.setAcceptedMouseButtons(Qt.MouseButton.NoButton)
                self._handles.append(handle)
            self._update_fields()
        finally:
            self._updating = False

    def _update_fields(self):
        previous = self._updating
        self._updating = True
        try:
            self.node.setMaximum(len(self.ring))
            self.node.setValue(self._node_index+1)
            x,y = self.ring[self._node_index]
            self.x_spin.setValue(x)
            self.y_spin.setValue(y)
            for i,handle in enumerate(self._handles):
                handle.setBrush(QBrush(QColor("#2468ba" if i==self._node_index else "white")))
            self.delete_button.setEnabled(len(self.ring)>3)
            self.undo_button.setEnabled(self.session.can_undo)
            self.redo_button.setEnabled(self.session.can_redo)
            self.info.setText(f"{len(self.edited_result.contours)} contorni · {self.edited_result.vertices} nodi"
                              f" · {self.edited_result.point_contacts} contatti puntuali")
        finally:
            self._updating = previous

    def change_ring(self,index):
        if not self._updating and index>=0:
            self._ring_index,self._node_index=index,0
            self._draw()

    def change_node(self,index):
        if not self._updating:
            self.select_node(index-1)

    def select_node(self,index):
        self._node_index = min(max(0,index),len(self.ring)-1)
        self._update_fields()

    def preview_drag(self,index,pos):
        x,y = self._bounded(pos)
        points = list(self.ring)
        points[index] = (x,y)
        self._handles[index].setPos(x,y)
        self._active_path.setPath(_path((points,)))

    def _bounded(self,pos):
        return (round(min(max(pos.x(),0),self.edited_result.width),3),
                round(min(max(pos.y(),0),self.edited_result.height),3))

    def commit_drag(self,index,pos):
        self._node_index = index
        self._operate(lambda:self.session.move(self._ring_index,index,*self._bounded(pos)))

    def _operate(self, operation, next_node=None):
        try:
            changed = operation()
            if changed and next_node is not None:
                self._node_index = next_node
            self.status.setText("Modifica valida. Applica per salvarla nel progetto." if changed else "Nessuna modifica.")
        except (ValueError,TypeError) as exc:
            self.status.setText(f"Modifica non applicata: {exc}")
        self._draw()

    def move_from_fields(self):
        self._operate(lambda:self.session.move(self._ring_index,self._node_index,self.x_spin.value(),self.y_spin.value()))

    def insert_node(self):
        self._operate(lambda:self.session.insert(self._ring_index,self._node_index),self._node_index+1)

    def delete_node(self):
        self._operate(lambda:self.session.delete(self._ring_index,self._node_index))

    def bevel(self):
        self._operate(lambda:self.session.bevel(self._ring_index),0)

    def undo(self):
        self._operate(self.session.undo)

    def redo(self):
        self._operate(self.session.redo)
