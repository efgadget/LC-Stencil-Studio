"""Read-only, zoomable comparison of the original and compensated cutting paths."""
from PySide6.QtCore import Qt
from PySide6.QtGui import QPen,QColor,QPainterPath,QPainter
from PySide6.QtWidgets import (QDialog,QVBoxLayout,QHBoxLayout,QLabel,QDoubleSpinBox,
                               QPushButton,QDialogButtonBox,QGraphicsView,QGraphicsScene)

from core.kerf import MAX_KERF_MM, compensate_design


class KerfDialog(QDialog):
    def __init__(self, design, kerf_mm, error="", parent=None):
        super().__init__(parent)
        self.setWindowTitle("Compensazione kerf — stencil")
        self.resize(860,640)
        if design is not None and sum(len(ring) for layer in design.layers for ring in layer.contours)>250_000:
            design=None
            error="Troppi nodi per l'anteprima; semplifica i tracciati prima di impostare il kerf."
        self.design=design
        self.error=error
        self.preview=None
        self.preview_value=None
        layout=QVBoxLayout(self)
        label=QLabel("Inserisci la larghezza totale del taglio misurata sul materiale. "
                     "Lo spostamento è metà del valore, verso le aree da rimuovere. "
                     "0 disattiva la compensazione.")
        label.setWordWrap(True)
        layout.addWidget(label)
        row=QHBoxLayout()
        row.addWidget(QLabel("Kerf"))
        self.kerf=QDoubleSpinBox()
        self.kerf.setDecimals(3)
        self.kerf.setRange(0,MAX_KERF_MM)
        self.kerf.setSingleStep(.01)
        self.kerf.setSuffix(" mm")
        self.kerf.setValue(kerf_mm)
        row.addWidget(self.kerf)
        self.calculate=QPushButton("Calcola anteprima")
        self.calculate.clicked.connect(self.calculate_preview)
        row.addWidget(self.calculate)
        layout.addLayout(row)
        legend=QLabel("Grigio tratteggiato: originale   •   Rosso: taglio compensato   •   Blu: incisione invariata")
        legend.setWordWrap(True)
        layout.addWidget(legend)
        self.scene=QGraphicsScene(self)
        self.view=QGraphicsView(self.scene)
        self.view.setBackgroundBrush(QColor("white"))
        self.view.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.view.setDragMode(QGraphicsView.DragMode.ScrollHandDrag)
        layout.addWidget(self.view,1)
        zoom=QHBoxLayout()
        for text,action in (("−",lambda:self.view.scale(.5,.5)),
                            ("+",lambda:self.view.scale(2,2)),("Adatta",self.fit)):
            button=QPushButton(text)
            button.clicked.connect(action)
            zoom.addWidget(button)
        layout.addLayout(zoom)
        self.status=QLabel()
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        self.buttons=QDialogButtonBox(QDialogButtonBox.StandardButton.Ok|QDialogButtonBox.StandardButton.Cancel)
        self.apply_button=self.buttons.button(QDialogButtonBox.StandardButton.Ok)
        self.apply_button.setText("Applica al progetto")
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        layout.addWidget(self.buttons)
        self.kerf.valueChanged.connect(self.invalidate)
        self.invalidate()

    def invalidate(self,*_):
        self.preview=None
        self.preview_value=None
        self.apply_button.setEnabled(self.kerf.value()==0)
        self.calculate.setEnabled(self.design is not None)
        self.status.setText(self.error or ("Compensazione disattivata" if not self.kerf.value()
                             else "Calcola l'anteprima prima di applicare."))
        if self.design is not None:
            self.render_design(None)

    def _draw(self, design, compensated):
        for layer in design.layers:
            if compensated and layer.operation!="cut":
                continue
            path=QPainterPath()
            for ring in layer.contours:
                path.moveTo(*ring[0])
                for x,y in ring[1:]:
                    path.lineTo(x,y)
                path.closeSubpath()
            color="#ff0000" if compensated else ("#0000ff" if layer.operation=="engrave" else "#777777")
            pen=QPen(QColor(color))
            pen.setCosmetic(True)
            pen.setWidthF(1.3)
            if not compensated and layer.operation=="cut":
                pen.setStyle(Qt.PenStyle.DashLine)
            self.scene.addPath(path,pen)

    def render_design(self, corrected):
        self.scene.clear()
        if self.design is None:
            return
        self.scene.setSceneRect(0,0,self.design.width,self.design.height)
        border=QPen(QColor("#c5cad1"))
        border.setCosmetic(True)
        self.scene.addRect(self.scene.sceneRect(),border)
        self._draw(self.design,False)
        if corrected is not None and corrected.kerf_mm:
            self._draw(corrected,True)

    def fit(self):
        if self.design is not None:
            self.view.fitInView(self.scene.sceneRect(),Qt.AspectRatioMode.KeepAspectRatio)

    def showEvent(self,event):
        super().showEvent(event)
        self.fit()

    def calculate_preview(self):
        self.invalidate()
        if self.design is None:
            return False
        try:
            self.preview=compensate_design(self.design,self.kerf.value())
        except ValueError as exc:
            self.status.setText(str(exc))
            return False
        self.preview_value=self.kerf.value()
        self.render_design(self.preview)
        self.apply_button.setEnabled(True)
        if self.preview.kerf_mm:
            self.status.setText(f"Offset {self.preview.kerf_mm/2:g} mm verso il vuoto. "
                                "Controlla dettagli sottili e angoli: la topologia è verificata, "
                                "ma non vengono garantite tolleranze fisiche.")
        else:
            self.status.setText("Nessuna compensazione applicata ai contorni.")
        return True

    def accept(self):
        if self.kerf.value()==0 or self.preview_value==self.kerf.value():
            super().accept()
