"""Explicit material confirmation and final SVG/DXF geometry check."""
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDoubleSpinBox, QFormLayout, QLabel,
    QPlainTextEdit, QPushButton, QHBoxLayout, QVBoxLayout,
)
from core.preflight import PreflightOptions, verify_design


class PreflightDialog(QDialog):
    def __init__(self, design, material, kerf_mm, parent=None, *, exporting=False, options=None):
        super().__init__(parent)
        self.setWindowTitle("Verifica file laser — prima del taglio")
        self.resize(690, 565)
        self.design, self.material, self.kerf_mm = design, material, kerf_mm
        self.result_snapshot = None
        self.exporting = exporting
        options = options or PreflightOptions()
        layout = QVBoxLayout(self)
        intro = QLabel(f"{material.name} · {material.size} · spessore {material.thickness:g} mm · kerf {kerf_mm:g} mm\n"
                       "Imposta le misure minime verificate con una prova sul tuo materiale. "
                       "Nessun valore è universalmente sicuro.")
        intro.setWordWrap(True)
        layout.addWidget(intro)
        form = QFormLayout()
        self.mode = QComboBox()
        self.mode.addItem("Stencil — foglio unico, senza isole libere", "stencil")
        self.mode.addItem("Ritaglio generico — pezzi separati ammessi", "cut")
        self.mode.setCurrentIndex(self.mode.findData(options.mode))
        self.margin = self._spin(options.margin_mm)
        self.detail = self._spin(options.detail_mm)
        form.addRow("Tipo di lavoro", self.mode)
        form.addRow("Margine residuo minimo", self.margin)
        form.addRow("Spazio / dettaglio minimo", self.detail)
        layout.addLayout(form)
        self.confirm = QCheckBox("Ho verificato la scheda del materiale e la sua compatibilità con il mio laser.")
        layout.addWidget(self.confirm)
        self.report = QPlainTextEdit()
        self.report.setReadOnly(True)
        layout.addWidget(self.report, 1)
        note = QLabel("La verifica non certifica la lavorazione fisica. Controlla scala, anteprima, "
                      "ordine, parametri macchina e prova su uno scarto prima del taglio.")
        note.setWordWrap(True)
        layout.addWidget(note)
        row = QHBoxLayout()
        self.check_button = QPushButton("Calcola verifica")
        self.apply_button = QPushButton("Continua esportazione" if exporting else "Conferma verifica")
        self.cancel_button = QPushButton("Annulla" if exporting else "Chiudi")
        for button in (self.check_button, self.apply_button, self.cancel_button):
            row.addWidget(button)
        layout.addLayout(row)
        self.check_button.clicked.connect(self.calculate)
        self.apply_button.clicked.connect(self.accept)
        self.cancel_button.clicked.connect(self.reject)
        self.mode.currentIndexChanged.connect(self.invalidate)
        self.margin.valueChanged.connect(self.invalidate)
        self.detail.valueChanged.connect(self.invalidate)
        self.confirm.toggled.connect(self.invalidate)
        self.invalidate()

    @staticmethod
    def _spin(value):
        spin = QDoubleSpinBox()
        spin.setDecimals(3)
        spin.setRange(0, 6000)
        spin.setSuffix(" mm")
        spin.setValue(value)
        return spin

    def options(self):
        return PreflightOptions(self.mode.currentData(), self.margin.value(), self.detail.value(), self.confirm.isChecked())

    def invalidate(self, *_):
        self.result_snapshot = None
        self.apply_button.setEnabled(False)
        self.report.setPlainText("Imposta i dati e calcola la verifica. Qualsiasi modifica richiede un nuovo controllo.")

    def calculate(self):
        result = verify_design(self.design, self.material, self.kerf_mm, self.options())
        self.result_snapshot = result
        lines = ["VERIFICA SUPERATA" if result.passed else "ESPORTAZIONE BLOCCATA"]
        if result.design:
            lines.append(f"{result.design.contour_count} contorni · {len(result.design.layers)} livelli")
        if result.retained_parts is not None:
            lines.append(f"Parti di foglio residuo: {result.retained_parts}")
        lines.extend("ERRORE — " + s for s in result.errors)
        lines.extend("ATTENZIONE — " + s for s in result.warnings)
        self.report.setPlainText("\n\n".join(lines))
        self.apply_button.setEnabled(result.passed)
        return result.passed

    def accept(self):
        if self.result_snapshot is not None and self.result_snapshot.passed:
            super().accept()
