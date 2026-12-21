"""Edit the current project's sheet without replacing the canvas or artwork."""
from PySide6.QtWidgets import (
    QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFormLayout,
    QLabel, QLineEdit, QVBoxLayout,
)

from core.material import Material
from core.material_library import MaterialLibrary


class MaterialDialog(QDialog):
    def __init__(self, material, kerf_mm=0.0, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Materiali — Impostazioni del foglio")
        self.setMinimumWidth(420)
        self.library = MaterialLibrary()
        self.original = material
        layout = QVBoxLayout(self)
        intro = QLabel("Scegli un formato predefinito o personalizza il foglio del progetto. "
                       "Disegni, livelli e misure CAD resteranno invariati.")
        intro.setWordWrap(True)
        layout.addWidget(intro)
        form = QFormLayout()
        self.preset = QComboBox()
        self.preset.addItem("Materiale attuale / personalizzato")
        for item in self.library.materials:
            self.preset.addItem(item.name)
        self.name = QLineEdit(material.name)
        self.width = self._spin(material.width, 0.001, 6000)
        self.height = self._spin(material.height, 0.001, 6000)
        self.thickness = self._spin(material.thickness, 0, 1000)
        form.addRow("Formato predefinito", self.preset)
        form.addRow("Nome materiale", self.name)
        form.addRow("Larghezza", self.width)
        form.addRow("Altezza", self.height)
        form.addRow("Spessore", self.thickness)
        layout.addLayout(form)

        hint = QLabel("Il foglio resta centrato. Dopo aver modificato le dimensioni, "
                      "controlla che tutti i tracciati rientrino nel nuovo formato. "
                      "I formati predefiniti non certificano la compatibilità con il laser.")
        hint.setWordWrap(True)
        layout.addWidget(hint)
        if kerf_mm:
            warning = QLabel("Cambiando il materiale, la compensazione kerf viene azzerata. "
                             "Verifica nuovamente la larghezza di taglio prima di esportare.")
            warning.setWordWrap(True)
            layout.addWidget(warning)
        self.buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        self.apply_button = self.buttons.button(QDialogButtonBox.StandardButton.Ok)
        self.apply_button.setText("Applica materiale")
        self.buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("Annulla")
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        self.name.textChanged.connect(self._validate_name)
        self.preset.currentIndexChanged.connect(self._choose_preset)
        self._validate_name()
        layout.addWidget(self.buttons)

    @staticmethod
    def _spin(value, minimum, maximum):
        spin = QDoubleSpinBox()
        spin.setDecimals(3)
        spin.setRange(minimum, max(maximum, value))
        spin.setSuffix(" mm")
        spin.setSingleStep(1.0)
        spin.setValue(value)
        return spin

    def _validate_name(self):
        self.apply_button.setEnabled(bool(self.name.text().strip()))

    def _choose_preset(self, index):
        material = self.original if index == 0 else self.library.materials[index - 1]
        self.name.setText(material.name)
        self.width.setValue(material.width)
        self.height.setValue(material.height)
        self.thickness.setValue(material.thickness)

    def get_material(self):
        return Material(self.name.text().strip(), self.width.value(), self.height.value(),
                        self.thickness.value(), self.original.color)
