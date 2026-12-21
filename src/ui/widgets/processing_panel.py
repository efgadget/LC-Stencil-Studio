"""Live, non-destructive raster controls with a coalescing worker queue."""
from collections import OrderedDict
from dataclasses import dataclass

from PySide6.QtCore import QObject, QRunnable, QThreadPool, QTimer, Qt, Signal, Slot
from PySide6.QtWidgets import (
    QCheckBox, QFormLayout, QHBoxLayout, QLabel, QPushButton, QSlider, QSpinBox,
    QVBoxLayout, QWidget,
)

from core.raster_processing import DEFAULT_SETTINGS, normalize_settings, process_rgba


@dataclass(eq=False)
class PreviewRequest:
    record: object
    threshold: int
    settings: dict
    revision: int


class WorkerSignals(QObject):
    finished = Signal(object, object, object)


class PreviewWorker(QRunnable):
    """Only plain bytes, dimensions and settings are processed off the GUI thread."""
    def __init__(self, request, rgba, width, height):
        super().__init__()
        self.request = request
        self.rgba, self.width, self.height = rgba, width, height
        self.signals = WorkerSignals()

    def run(self):
        try:
            mask = process_rgba(self.rgba, self.width, self.height,
                                self.request.threshold, self.request.settings)
            self.signals.finished.emit(self.request, (mask, self.width, self.height), None)
        except Exception as exc:
            self.signals.finished.emit(self.request, None, str(exc))


class ProcessingPanel(QWidget):
    """One pending request per artwork; stale worker results are ignored."""

    state_changed = Signal()

    def __init__(self, engine, mark_modified, parent=None):
        super().__init__(parent)
        self.engine = engine
        self.mark_modified = mark_modified
        self._updating = False
        self._pending = {}
        self._queue = OrderedDict()
        self._running = None
        self._worker = None
        self._worker_signals = None
        self._error = None
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(140)
        self._timer.timeout.connect(self._start_next)

        layout = QVBoxLayout(self)
        self.selected_label = QLabel("Seleziona un elemento")
        self.selected_label.setWordWrap(True)
        layout.addWidget(self.selected_label)
        controls = QWidget()
        self.controls = controls
        form = QFormLayout(controls)
        self.threshold = self._slider_row(form, "Soglia", 0, 255, 128)
        self.brightness = self._slider_row(form, "Luminosità", -100, 100, 0)
        self.contrast = self._slider_row(form, "Contrasto", -100, 100, 0)
        self.invert = QCheckBox("Inverti positivo / negativo")
        self.invert.toggled.connect(self._settings_changed)
        form.addRow(self.invert)
        self.remove_background = QCheckBox("Rimuovi sfondo uniforme")
        self.remove_background.setToolTip("Rimuove il colore dominante collegato ai bordi; non è uno scontorno AI.")
        self.remove_background.toggled.connect(self._settings_changed)
        form.addRow(self.remove_background)
        self.background_tolerance = self._slider_row(form, "Tolleranza", 0, 100, 35)
        self.min_black_area = self._area_spin()
        self.min_black_area.setToolTip("Elimina ritagli neri più piccoli dell'area indicata, in pixel sorgente.")
        form.addRow("Area min. ritagli", self.min_black_area)
        self.min_white_area = self._area_spin()
        self.min_white_area.setToolTip("Riempie soltanto fori bianchi interni più piccoli dell'area indicata.")
        form.addRow("Area min. fori", self.min_white_area)
        layout.addWidget(controls)

        self.generate_button = QPushButton("GENERA ANTEPRIMA")
        self.generate_button.clicked.connect(self._settings_changed)
        layout.addWidget(self.generate_button)
        self.original_button = QPushButton("Mostra originale")
        self.original_button.clicked.connect(self.show_original)
        layout.addWidget(self.original_button)
        self.reset_button = QPushButton("Azzera regolazioni")
        self.reset_button.clicked.connect(self.reset_settings)
        layout.addWidget(self.reset_button)
        self.status_label = QLabel()
        self.status_label.setWordWrap(True)
        layout.addWidget(self.status_label)
        layout.addStretch()
        self.refresh()

    def _slider_row(self, form, label, low, high, value):
        row = QWidget()
        layout = QHBoxLayout(row)
        layout.setContentsMargins(0, 0, 0, 0)
        slider = QSlider(Qt.Orientation.Horizontal)
        slider.setRange(low, high)
        box = QSpinBox()
        box.setRange(low, high)
        box.setValue(value)
        slider.setValue(value)
        slider.valueChanged.connect(box.setValue)
        box.valueChanged.connect(slider.setValue)
        box.valueChanged.connect(self._settings_changed)
        layout.addWidget(slider, 1)
        layout.addWidget(box)
        form.addRow(label, row)
        # Disabling the spinbox alone is insufficient: keep the full row.
        box.slider_control = slider
        return box

    def _area_spin(self):
        box = QSpinBox()
        box.setRange(0, 10_000)
        box.setSuffix(" px²")
        box.setSingleStep(5)
        box.valueChanged.connect(self._settings_changed)
        return box

    def _read_settings(self):
        return normalize_settings({
            "brightness": self.brightness.value(),
            "contrast": self.contrast.value(),
            "invert": self.invert.isChecked(),
            "remove_background": self.remove_background.isChecked(),
            "background_tolerance": self.background_tolerance.value(),
            "min_black_area": self.min_black_area.value(),
            "min_white_area": self.min_white_area.value(),
        })

    def _set_controls(self, threshold, settings):
        self._updating = True
        try:
            self.threshold.setValue(threshold)
            self.brightness.setValue(settings["brightness"])
            self.contrast.setValue(settings["contrast"])
            self.invert.setChecked(settings["invert"])
            self.remove_background.setChecked(settings["remove_background"])
            self.background_tolerance.setValue(settings["background_tolerance"])
            self.min_black_area.setValue(settings["min_black_area"])
            self.min_white_area.setValue(settings["min_white_area"])
        finally:
            self._updating = False

    @staticmethod
    def _manual_locked(record):
        return bool(record is not None and record.vector_result is not None and record.vector_result.edited)

    @staticmethod
    def _bridge_locked(record):
        return bool(record is not None and record.bridge_settings.get("algorithm") == 2 and record.bridge_settings.get("bridges"))

    def _available(self, record):
        return (record is not None and record.editable and not self._manual_locked(record) and not self._bridge_locked(record)
                and record.original.width() * record.original.height() <= self.engine.MAX_PREVIEW_PIXELS)

    def _drop_stale(self):
        for key, request in list(self._pending.items()):
            if not self.engine.can_edit(request.record) or request.record.raster_revision != request.revision:
                self._pending.pop(key, None)
                self._queue.pop(key, None)

    def has_pending(self, record=None):
        self._drop_stale()
        if record is None:
            return bool(self._pending)
        request = self._pending.get(record.id)
        return request is not None and request.record is record

    def cancel_record(self, record):
        if record is not None and self.has_pending(record):
            self._pending.pop(record.id, None)
            self._queue.pop(record.id, None)
        self.refresh()

    def refresh(self):
        self._drop_stale()
        record = self.engine.active
        available = self._available(record)
        self.controls.setEnabled(available)
        self.generate_button.setEnabled(available)
        self.reset_button.setEnabled(available)
        self.original_button.setEnabled(record is not None and record.editable and not self._manual_locked(record) and not self._bridge_locked(record))
        if record is None:
            self.selected_label.setText("Seleziona un elemento")
            self.status_label.setText("Le modifiche si applicano all'immagine selezionata.")
            self.state_changed.emit()
            return
        self.selected_label.setText(record.layer.name)
        pending = self._pending.get(record.id)
        if pending is not None and pending.record is record:
            threshold, settings = pending.threshold, pending.settings
        else:
            pending = None
            threshold, settings = record.threshold, record.processing
        self._set_controls(threshold, settings)
        bg_enabled = available and settings["remove_background"]
        self.background_tolerance.setEnabled(bg_enabled)
        self.background_tolerance.slider_control.setEnabled(bg_enabled)
        if not record.editable:
            self.status_label.setText("Livello nascosto o bloccato: rendilo visibile e sbloccalo per elaborarlo.")
        elif self._manual_locked(record):
            self.status_label.setText("Tracciati modificati: rimuovili o rigenerali dalla scheda Vettori prima di cambiare la maschera.")
        elif self._bridge_locked(record):
            self.status_label.setText("Ponticelli modificabili presenti: rimuovili nell’editor ponticelli prima di cambiare la maschera.")
        elif not available:
            self.status_label.setText("Limite anteprima: 2 milioni di pixel. Riduci l'immagine sorgente prima dell'importazione.")
        elif pending is not None:
            self.status_label.setText("Aggiornamento anteprima…")
        elif self._error is not None and self._error[0] is record:
            self.status_label.setText(f"Anteprima non applicata: {self._error[1]}")
        else:
            modes = {"original": "Originale", "threshold": "Anteprima bianco e nero",
                     "bridges": "Anteprima con ponticelli"}
            self.status_label.setText(modes.get(record.preview_mode, "Anteprima"))
        self.state_changed.emit()

    def _settings_changed(self, *_):
        if self._updating:
            return
        record = self.engine.active
        if not self._available(record):
            return
        request = PreviewRequest(record, self.threshold.value(), self._read_settings(), record.raster_revision)
        self._pending[record.id] = request
        self._queue[record.id] = request
        self._error = None
        self.mark_modified()
        self._timer.start()
        self.refresh()

    def _start_next(self):
        if self._running is not None or self._timer.isActive():
            return
        self._drop_stale()
        if not self._queue:
            return
        _, request = self._queue.popitem(last=False)
        self._running = request
        try:
            raw, width, height = self.engine.source_rgba(request.record)
            worker = PreviewWorker(request, raw, width, height)
            worker.signals.finished.connect(self._finished, Qt.ConnectionType.QueuedConnection)
            self._worker = worker
            self._worker_signals = worker.signals
            QThreadPool.globalInstance().start(worker)
        except Exception as exc:
            self._finished(request, None, str(exc))

    @Slot(object, object, object)
    def _finished(self, request, result, error):
        self._running = None
        self._worker = None
        self._worker_signals = None
        if (self._pending.get(request.record.id) is request
                and self.engine.can_edit(request.record) and request.record.raster_revision == request.revision):
            self._pending.pop(request.record.id, None)
            if error is None:
                try:
                    mask, width, height = result
                    if self.engine.apply_processed_mask(
                            request.record, mask, width, height,
                            request.threshold, request.settings):
                        # Mark again because a successful callback changes project content.
                        self.mark_modified()
                except Exception as exc:
                    error = str(exc)
            if error is not None:
                self._error = (request.record, error)
        self.refresh()
        self._start_next()

    def reset_settings(self):
        if self._available(self.engine.active):
            self._set_controls(128, DEFAULT_SETTINGS)
            self._settings_changed()

    def show_original(self):
        record = self.engine.active
        if record is None or not record.editable or self._manual_locked(record) or self._bridge_locked(record):
            return
        self.cancel_record(record)
        self._error = None
        if self.engine.restore_original():
            self.mark_modified()
        self.refresh()
