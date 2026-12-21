"""Transactional bridge editor, with exact raster and disconnected-island preview."""
import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QImage, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QComboBox,QDialog,QDialogButtonBox,QDoubleSpinBox,QFormLayout,QGraphicsScene,
    QGraphicsView,QHBoxLayout,QLabel,QPushButton,QSpinBox,QVBoxLayout,QWidget,
)

from core.bridge_editing import Bridge,BridgeEditSession,pixels_for_mm


def _pen(color,width=1.5):
    pen=QPen(QColor(color))
    pen.setCosmetic(True)
    pen.setWidthF(width)
    return pen


class BridgeView(QGraphicsView):
    def __init__(self,editor):
        super().__init__()
        self.editor=editor
        self.drag_index=None
        self.drag_origin=None
        self.drag_moved=False
        self.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.setDragMode(QGraphicsView.DragMode.ScrollHandDrag)
        self.setBackgroundBrush(QBrush(QColor("#e5e9ef")))

    def wheelEvent(self,event):
        factor=1.2 if event.angleDelta().y()>0 else 1/1.2
        if 0.0001<self.transform().m11()*factor<1000:
            self.scale(factor,factor)
        event.accept()

    def mousePressEvent(self,event):
        if event.button()==Qt.MouseButton.LeftButton:
            p=self.mapToScene(event.position().toPoint())
            if self.editor.mode.currentIndex():
                self.editor.draw_click(p)
                event.accept()
                return
            index=self.editor.hit_bridge(p)
            if index is not None:
                self.editor.select_bridge(index)
                self.drag_index=index
                self.drag_origin=p
                self.drag_moved=False
                event.accept()
                return
        super().mousePressEvent(event)

    def mouseMoveEvent(self,event):
        if self.drag_index is not None:
            pos=self.mapToScene(event.position().toPoint())
            dx=round(pos.x()-self.drag_origin.x())
            dy=round(pos.y()-self.drag_origin.y())
            self.drag_moved=self.drag_moved or bool(dx or dy)
            self.editor.preview_move(self.drag_index,dx,dy)
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self,event):
        if self.drag_index is not None and event.button()==Qt.MouseButton.LeftButton:
            index=self.drag_index
            self.drag_index=None
            if self.drag_moved:
                pos=self.mapToScene(event.position().toPoint())
                self.editor.move_bridge(index,round(pos.x()-self.drag_origin.x()),
                                        round(pos.y()-self.drag_origin.y()))
            event.accept()
            return
        super().mouseReleaseEvent(event)


class BridgeEditorDialog(QDialog):
    def __init__(self,base,width,height,width_mm,height_mm,bridges=(),legacy=False,parent=None):
        super().__init__(parent)
        if not math.isfinite(width_mm) or not math.isfinite(height_mm) or min(width_mm,height_mm)<=0:
            raise ValueError("Dimensioni CAD non valide")
        self.sx,self.sy=width_mm/width,height_mm/height
        self.session=BridgeEditSession(base,width,height,bridges)
        self.setWindowTitle("Editor ponticelli — LC Stencil Studio")
        self.resize(1100,760)
        self._selected=None
        self._draw_start=None
        self._updating=False
        self._width_cache=None
        self._rendered_mask=None
        self._rendered_pixmap=None
        root=QHBoxLayout(self)
        self.view=BridgeView(self)
        self.scene=QGraphicsScene(self)
        self.view.setScene(self.scene)
        root.addWidget(self.view,1)
        sidebar=QWidget()
        sidebar.setMinimumWidth(310)
        side=QVBoxLayout(sidebar)
        root.addWidget(sidebar)
        self.mode=QComboBox()
        self.mode.addItems(["Seleziona / sposta","Disegna orizzontale","Disegna verticale"])
        self.mode.currentIndexChanged.connect(self._mode_changed)
        side.addWidget(self.mode)
        self.bridge_list=QComboBox()
        self.bridge_list.currentIndexChanged.connect(self._selection_changed)
        side.addWidget(self.bridge_list)
        form=QFormLayout()
        self.coords=[]
        for label,limit in zip(("X1","Y1","X2","Y2"),(width-1,height-1,width-1,height-1)):
            spin=QSpinBox()
            spin.setRange(0,limit)
            spin.setSuffix(" px")
            self.coords.append(spin)
            form.addRow(label,spin)
        self.width_spin=QDoubleSpinBox()
        self.width_spin.setDecimals(6)
        self.width_spin.setRange(0.000001,100000)
        self.width_spin.setValue(1.5)
        self.width_spin.setSuffix(" mm")
        form.addRow("Larghezza",self.width_spin)
        side.addLayout(form)
        self.add_button=QPushButton("Aggiungi ponticello")
        self.add_button.clicked.connect(self.add_bridge)
        side.addWidget(self.add_button)
        self.change_button=QPushButton("Modifica selezionato")
        self.change_button.clicked.connect(self.change_bridge)
        side.addWidget(self.change_button)
        self.remove_button=QPushButton("Elimina selezionato")
        self.remove_button.clicked.connect(self.remove_bridge)
        side.addWidget(self.remove_button)
        self.orientation=QComboBox()
        self.orientation.addItem("Percorso più breve","shortest")
        self.orientation.addItem("Preferisci orizzontale","horizontal")
        self.orientation.addItem("Preferisci verticale","vertical")
        side.addWidget(self.orientation)
        self.auto_button=QPushButton("Rigenera automatici")
        self.auto_button.clicked.connect(self.auto)
        side.addWidget(self.auto_button)
        row=QHBoxLayout()
        self.undo_button=QPushButton("Annulla")
        self.undo_button.clicked.connect(self.undo)
        row.addWidget(self.undo_button)
        self.redo_button=QPushButton("Ripeti")
        self.redo_button.clicked.connect(self.redo)
        row.addWidget(self.redo_button)
        side.addLayout(row)
        clear=QPushButton("Rimuovi tutti")
        clear.clicked.connect(self.clear)
        side.addWidget(clear)
        fit=QPushButton("Adatta vista")
        fit.clicked.connect(self.fit)
        side.addWidget(fit)
        self.summary=QLabel()
        self.summary.setWordWrap(True)
        side.addWidget(self.summary)
        self.status=QLabel("Seleziona o disegna un ponticello. Arancione = isole scollegate. Blu = ponticelli.")
        self.status.setWordWrap(True)
        if legacy:
            self.status.setText("Anteprima precedente raster: rigenera i ponticelli modificabili. Solo Applica sostituisce quelli precedenti.")
        side.addWidget(self.status)
        side.addStretch()
        buttons=QDialogButtonBox(QDialogButtonBox.StandardButton.Save|QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Save).setText("Applica ponticelli")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        side.addWidget(buttons)
        self._draw()
        self.fit()

    @property
    def bridges(self):
        return self.session.bridges

    def showEvent(self,event):
        super().showEvent(event)
        if not getattr(self,"_shown",False):
            self._shown=True
            self.fit()

    def fit(self):
        self.view.fitInView(self.scene.sceneRect(),Qt.AspectRatioMode.KeepAspectRatio)

    def _effective_width(self,b):
        return b.width_px*(self.sy if b.horizontal else self.sx)

    def _pixmap(self):
        mask=self.session.mask
        if self._rendered_mask is mask:
            return self._rendered_pixmap
        disconnected=self.session.info.disconnected_mask()
        n=len(mask)
        data=bytearray(n*4)
        data[0::4]=mask
        data[1::4]=bytes(170 if v else m for v,m in zip(disconnected,mask))
        data[2::4]=bytes(75 if v else m for v,m in zip(disconnected,mask))
        data[3::4]=b"\xff"*n
        image=QImage(bytes(data),self.session.width,self.session.height,self.session.width*4,QImage.Format.Format_RGBA8888).copy()
        self._rendered_mask=mask
        self._rendered_pixmap=QPixmap.fromImage(image)
        return self._rendered_pixmap

    def _draw(self,keep_fields=False):
        if self._selected is not None and self._selected>=len(self.bridges):
            self._selected=None
        self._updating=True
        try:
            self.bridge_list.clear()
            self.bridge_list.addItem("Nuovo / nessuna selezione")
            for i,b in enumerate(self.bridges):
                self.bridge_list.addItem(f"{i+1} · {'H' if b.horizontal else 'V'} · {self._effective_width(b):.3f} mm")
            self.bridge_list.setCurrentIndex(0 if self._selected is None else self._selected+1)
            self.scene.clear()
            w,h=self.session.width,self.session.height
            pad=max(1,max(w,h)*0.07)
            self.scene.setSceneRect(QRectF(-pad,-pad,w+2*pad,h+2*pad))
            raster=self.scene.addPixmap(self._pixmap())
            raster.setTransformationMode(Qt.TransformationMode.FastTransformation)
            self.scene.addRect(0,0,w,h,_pen("#8994a2",1))
            self._rects=[]
            for i,b in enumerate(self.bridges):
                l,t,r,bot=b.rect()
                item=self.scene.addRect(l,t,r-l,bot-t,_pen("#0a9873" if i==self._selected else "#2479db",2))
                item.setZValue(3)
                self._rects.append(item)
            if self._draw_start is not None:
                x,y=self._draw_start
                self.scene.addRect(x,y,1,1,_pen("#d12b45",2))
            if not keep_fields and self._selected is not None:
                b=self.bridges[self._selected]
                for spin,value in zip(self.coords,(b.x1,b.y1,b.x2,b.y2)):
                    spin.setValue(value)
                self.width_spin.setValue(self._effective_width(b))
                self._width_cache=(b.horizontal,b.width_px,self.width_spin.value())
            elif self._selected is None:
                self._width_cache=None
            self.change_button.setEnabled(self._selected is not None)
            self.remove_button.setEnabled(self._selected is not None)
            self.undo_button.setEnabled(bool(self.session._undo))
            self.redo_button.setEnabled(bool(self.session._redo))
            info=self.session.info
            warning="Nessun ancoraggio bianco al bordo." if not info.exterior else (
                "Restano isole scollegate." if info.islands else "Tutte le regioni bianche raggiungono il bordo.")
            self.summary.setText(f"Ponticelli: {len(self.bridges)}\nIsole iniziali: {self.session.before.islands}\n"
                                 f"Isole residue: {info.islands}\n{warning} Verifica fisica ancora necessaria.")
        finally:
            self._updating=False

    def _mode_changed(self,index):
        self._draw_start=None
        if index:
            self.status.setText("Clicca due punti bianchi; il secondo viene allineato al primo.")
        else:
            self.status.setText("Seleziona un ponticello e trascinalo, oppure modifica le coordinate.")
        self._draw(keep_fields=True)

    def _selection_changed(self,index):
        if not self._updating:
            self._selected=index-1 if index>0 else None
            self._draw()

    def select_bridge(self,index):
        self._selected=index
        self._draw()

    def hit_bridge(self,pos):
        for i in reversed(range(len(self.bridges))):
            l,t,r,b=self.bridges[i].rect()
            if l<=pos.x()<r and t<=pos.y()<b:
                return i
        return None

    def _from_values(self,values,use_cache=False):
        x1,y1,x2,y2=values
        horizontal=y1==y2
        mm=self.width_spin.value()
        if use_cache and self._width_cache and self._width_cache[0]==horizontal and self._width_cache[2]==mm:
            px=self._width_cache[1]
        else:
            px=pixels_for_mm(mm,self.sy if horizontal else self.sx)
        return Bridge(x1,y1,x2,y2,px)

    def _operation(self,action,selection=None):
        try:
            changed=action()
            if changed:
                self._selected=selection
                self.status.setText("Anteprima aggiornata. Applica per salvare nel progetto.")
            else:
                self.status.setText("Nessuna modifica.")
        except (ValueError,TypeError) as exc:
            self.status.setText(f"Non applicato: {exc}")
        self._draw()

    def add_bridge(self):
        self._operation(lambda:self.session.add(self._from_values([s.value() for s in self.coords])),len(self.bridges))

    def change_bridge(self):
        index=self._selected
        if index is not None:
            self._operation(lambda:self.session.change(index,self._from_values([s.value() for s in self.coords],True)),index)

    def remove_bridge(self):
        index=self._selected
        if index is not None:
            self._operation(lambda:self.session.remove(index))

    def preview_move(self,index,dx,dy):
        self._rects[index].setPos(dx,dy)

    def move_bridge(self,index,dx,dy):
        self._operation(lambda:self.session.change(index,self.bridges[index].moved(dx,dy)),index)

    def draw_click(self,pos):
        x,y=math.floor(pos.x()),math.floor(pos.y())
        if not (0<=x<self.session.width and 0<=y<self.session.height):
            self.status.setText("Scegli un punto dentro l'immagine.")
            return
        if self._draw_start is None:
            self._draw_start=(x,y)
            self.status.setText("Clicca il secondo estremo.")
            self._draw(keep_fields=True)
            return
        x1,y1=self._draw_start
        self._draw_start=None
        values=(x1,y1,x,y1) if self.mode.currentIndex()==1 else (x1,y1,x1,y)
        self._operation(lambda:self.session.add(self._from_values(values)),len(self.bridges))

    def auto(self):
        self._draw_start=None
        self._operation(lambda:self.session.auto(self.width_spin.value(),self.sx,self.sy,self.orientation.currentData()))

    def clear(self):
        self._draw_start=None
        self._operation(self.session.clear)

    def undo(self): self._operation(self.session.undo,self._selected)
    def redo(self): self._operation(self.session.redo,self._selected)
