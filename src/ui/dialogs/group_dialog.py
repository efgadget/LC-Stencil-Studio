"""Transactional flat-group membership editor."""
from PySide6.QtWidgets import (QDialog,QVBoxLayout,QLabel,QLineEdit,QListWidget,
                               QListWidgetItem,QDialogButtonBox)
from PySide6.QtCore import Qt


class GroupDialog(QDialog):
    def __init__(self, records, active, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Gestione gruppo")
        self.resize(450,480)
        self.old_group = active.layer.group
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("Nome gruppo"))
        self.name = QLineEdit(self.old_group)
        self.name.setMaxLength(128)
        layout.addWidget(self.name)
        existing = sorted({r.layer.group for r in records if r.layer.group})
        if existing:
            label = QLabel("Gruppi esistenti: "+", ".join(existing))
            label.setWordWrap(True)
            layout.addWidget(label)
        hint = QLabel("Seleziona i membri. Un livello può appartenere a un solo gruppo; "
                      "l'ordine sul piano di lavoro non cambia.")
        hint.setWordWrap(True)
        layout.addWidget(hint)
        self.members = QListWidget()
        for r in records:
            text = r.layer.name + (f" — {r.layer.group}" if r.layer.group else "")
            item = QListWidgetItem(text)
            item.setData(Qt.ItemDataRole.UserRole,r.id)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            chosen = r.layer.group == self.old_group if self.old_group else r is active
            item.setCheckState(Qt.CheckState.Checked if chosen else Qt.CheckState.Unchecked)
            self.members.addItem(item)
        layout.addWidget(self.members)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def selection(self):
        return self.name.text(), {self.members.item(i).data(Qt.ItemDataRole.UserRole)
                                  for i in range(self.members.count())
                                  if self.members.item(i).checkState()==Qt.CheckState.Checked}
