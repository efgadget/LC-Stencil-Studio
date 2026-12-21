"""Background tracing of the committed mask, with per-element vector preview."""
from dataclasses import dataclass

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Qt, Signal, Slot
from PySide6.QtWidgets import QCheckBox, QLabel, QPushButton, QVBoxLayout, QWidget, QMessageBox, QDialog

from core.vector_tracing import trace_mask
from core.vector_editing import MAX_EDIT_VERTICES
from ui.dialogs.vector_editor_dialog import VectorEditorDialog


@dataclass(eq=False)
class TraceRequest:
    record: object
    revision: int


class TraceSignals(QObject):
    finished = Signal(object, object, object)


class TraceWorker(QRunnable):
    def __init__(self, request, mask, width, height):
        super().__init__()
        self.request = request
        self.mask, self.width, self.height = mask, width, height
        self.signals = TraceSignals()

    def run(self):
        try:
            result = trace_mask(self.mask, self.width, self.height)
            self.signals.finished.emit(self.request, result, None)
        except Exception as exc:
            self.signals.finished.emit(self.request, None, str(exc))


class VectorPanel(QWidget):
    vector_changed = Signal()

    def __init__(self, engine, processing_pending, mark_modified, parent=None):
        super().__init__(parent)
        self.engine = engine
        self.processing_pending = processing_pending
        self.mark_modified = mark_modified
        self._running = None
        self._worker = None
        self._signals = None
        self._error = None
        self._updating = False
        layout = QVBoxLayout(self)
        self.selected_label = QLabel()
        self.selected_label.setWordWrap(True)
        layout.addWidget(self.selected_label)
        self.generate_button = QPushButton("GENERA TRACCIATI")
        self.generate_button.clicked.connect(self.generate)
        layout.addWidget(self.generate_button)
        self.edit_button = QPushButton("MODIFICA NODI")
        self.edit_button.clicked.connect(self.open_editor)
        layout.addWidget(self.edit_button)
        self.only_checkbox = QCheckBox("Mostra solo i contorni")
        self.only_checkbox.toggled.connect(self.toggle_only)
        layout.addWidget(self.only_checkbox)
        self.clear_button = QPushButton("Rimuovi tracciati")
        self.clear_button.clicked.connect(self.clear)
        layout.addWidget(self.clear_button)
        self.status_label = QLabel()
        self.status_label.setWordWrap(True)
        layout.addWidget(self.status_label)
        self.details_label = QLabel()
        self.details_label.setWordWrap(True)
        layout.addWidget(self.details_label)
        self.warning_label = QLabel()
        self.warning_label.setWordWrap(True)
        layout.addWidget(self.warning_label)
        layout.addStretch()
        self.refresh()

    def _valid_request(self, request):
        return (request is not None
                and self.engine.can_edit(request.record)
                and request.record.raster_revision == request.revision
                and not self.processing_pending(request.record))

    def has_pending(self, record=None):
        return (self._valid_request(self._running)
                and (record is None or self._running.record is record))

    def refresh(self):
        record = self.engine.active
        self._updating = True
        try:
            result = record.vector_result if record else None
            self.selected_label.setText(record.layer.name if record else "Seleziona un elemento")
            self.only_checkbox.setEnabled(result is not None and record.editable)
            self.only_checkbox.setChecked(bool(record and record.vector_only))
            self.clear_button.setEnabled(bool(record and record.editable and (result is not None or self.has_pending(record))))
            can_trace = (record is not None and record.editable and record.preview_mode in ("threshold", "bridges")
                         and not self.processing_pending(record) and self._running is None)
            self.generate_button.setEnabled(can_trace)
            self.edit_button.setEnabled(result is not None and result.vertices <= MAX_EDIT_VERTICES
                                        and can_trace)
            self.edit_button.setToolTip(f"Editor: massimo {MAX_EDIT_VERTICES} nodi complessivi")
            self.details_label.setText("")
            self.warning_label.setText("")
            if record is None:
                self.status_label.setText("Seleziona un'immagine.")
            elif not record.editable:
                self.status_label.setText("Livello nascosto o bloccato: rendilo visibile e sbloccalo per modificarlo.")
            elif self.processing_pending(record):
                self.status_label.setText("Attendi l'aggiornamento della maschera.")
            elif self.has_pending(record):
                self.status_label.setText("Vettorizzazione in corso…")
            elif self._running is not None:
                self.status_label.setText("Attendi il completamento della vettorizzazione in corso.")
            elif self._error and self._error[:2] == (record.id, record.raster_revision):
                self.status_label.setText(self._error[2])
            elif record.preview_mode == "original":
                self.status_label.setText("Genera prima l'anteprima nella scheda Stencil.")
            elif result is None:
                self.status_label.setText("Pronto: verrà vettorizzata la maschera visibile, inclusi i ponticelli.")
            else:
                self.status_label.setText("Tracciati modificati manualmente" if result.edited else "Tracciati generati")
            if result is not None:
                self.details_label.setText(
                    f"Contorni chiusi: {len(result.contours)}\n"
                    f"Bordi esterni: {result.outer_count}\n"
                    f"Isole interne: {result.hole_count}\n"
                    f"Vertici: {result.vertices}")
                notes = []
                if result.point_contacts:
                    notes.append(f"{result.point_contacts} contatti puntuali: correggere i collegamenti a larghezza zero.")
                if result.hole_count:
                    notes.append("Controlla le isole del materiale e l'eventuale necessità di ponticelli.")
                if result.edited:
                    notes.append("Modifiche manuali: controlla ponticelli, dettagli e dimensioni. Le regolazioni raster sono bloccate per proteggere i tracciati.")
                else:
                    notes.append("Polilinee esatte; nessuna compensazione del taglio o verifica fisica.")
                if result.vertices > MAX_EDIT_VERTICES:
                    notes.append(f"Editor disponibile fino a {MAX_EDIT_VERTICES} nodi.")
                self.warning_label.setText(" ".join(notes))
        finally:
            self._updating = False

    def _confirm_discard(self, record):
        if record.vector_result is None or not record.vector_result.edited:
            return True
        return QMessageBox.question(
            self, "Tracciati modificati",
            "Vuoi sostituire o eliminare le modifiche manuali di questo elemento?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No) == QMessageBox.StandardButton.Yes

    def open_editor(self):
        record = self.engine.active
        if (record is None or not record.editable or record.vector_result is None or self._running is not None
                or self.processing_pending(record)):
            return
        previous = record.vector_result
        revision = record.raster_revision
        try:
            dialog = VectorEditorDialog(previous, self)
            if dialog.exec() == QDialog.DialogCode.Accepted and dialog.edited_result != previous:
                if self.engine.commit_vector_edit(record,dialog.edited_result,revision,previous):
                    self.mark_modified()
                    self.vector_changed.emit()
        except (ValueError,TypeError) as exc:
            self._error = (record.id,record.raster_revision,str(exc))
        self.refresh()

    def generate(self):
        record = self.engine.active
        if self._running is not None or record is None or not record.editable or self.processing_pending(record):
            return
        if not self._confirm_discard(record):
            return
        try:
            mask, width, height = self.engine.mask_pixels(record)
            request = TraceRequest(record, record.raster_revision)
            worker = TraceWorker(request, mask, width, height)
            worker.signals.finished.connect(self._finished, Qt.ConnectionType.QueuedConnection)
            self._running = request
            self._worker = worker
            self._signals = worker.signals
            self._error = None
            QThreadPool.globalInstance().start(worker)
        except Exception as exc:
            self._running = None
            self._worker = self._signals = None
            self._error = (record.id, record.raster_revision, str(exc))
        self.refresh()

    @Slot(object, object, object)
    def _finished(self, request, result, error):
        valid = self._running is request and self._valid_request(request)
        self._running = None
        self._worker = self._signals = None
        if valid:
            if error is None:
                try:
                    only = request.record.vector_only
                    if self.engine.apply_vector_result(request.record, result, request.revision, only):
                        self.mark_modified()
                        self.vector_changed.emit()
                except Exception as exc:
                    error = str(exc)
            if error is not None:
                self._error = (request.record.id, request.record.raster_revision, str(error))
        self.refresh()

    def toggle_only(self, checked):
        if not self._updating and self.engine.set_vector_only(self.engine.active, checked):
            self.mark_modified()

    def clear(self):
        record = self.engine.active
        if record is not None and record.editable and self._confirm_discard(record):
            if self.engine.clear_vector(record):
                self.mark_modified()
                self.vector_changed.emit()
            self._error = None
        self.refresh()
