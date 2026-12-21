"""
LC Stencil Studio
Main Window
Release 0.9.9-dev
"""

from pathlib import Path

from PySide6.QtWidgets import (
    QMainWindow, QWidget, QListWidget, QHBoxLayout, QVBoxLayout, QFormLayout,
    QToolBar, QStatusBar, QFileDialog, QDoubleSpinBox, QCheckBox, QPushButton,
    QGroupBox, QMessageBox, QInputDialog, QListWidgetItem, QLabel, QTabWidget, QScrollArea, QComboBox, QMenu
)
from PySide6.QtGui import QAction
from PySide6.QtCore import Qt

from ui.widgets.canvas import Canvas
from ui.widgets.processing_panel import ProcessingPanel
from ui.widgets.vector_panel import VectorPanel
from ui.dialogs.bridge_editor_dialog import BridgeEditorDialog
from core.bridge_editing import parse_bridges
from ui.dialogs.new_project_dialog import NewProjectDialog
from ui.dialogs.group_dialog import GroupDialog
from ui.dialogs.kerf_dialog import KerfDialog
from ui.dialogs.help_dialog import HelpDialog
from ui.dialogs.material_dialog import MaterialDialog
from ui.dialogs.preflight_dialog import PreflightDialog
from core.preflight import PreflightOptions, write_verified_export
from core.kerf import compensate_design
from core.layers import OPERATIONS
from engine.document_engine import DocumentEngine
from engine.export_engine import collect_design
from core.vector_export import export_path
from core.version import APP_VERSION
from engine.image_engine import ImageEngine


class MainWindow(QMainWindow):

    def __init__(self, project):
        super().__init__()
        self.document = DocumentEngine()
        self.document.set_project(project)
        self.project = project
        self.preflight_options = PreflightOptions()
        self._updating_properties = False
        self._element_signature = None
        self.setWindowTitle(f"LC Stencil Studio {APP_VERSION} - {project.name}")
        self.resize(1600, 900)
        self.create_menu()
        self.create_toolbar()
        self.create_statusbar()
        self.create_ui()

    def create_menu(self):
        menubar = self.menuBar()
        file_menu = menubar.addMenu("File")
        for text, slot, shortcut in [
            ("Nuovo Progetto", self.new_project, "Ctrl+N"),
            ("Apri Progetto...", self.open_project, "Ctrl+O"),
            ("Salva", self.save_project, "Ctrl+S"),
            ("Salva con nome...", self.save_project_as, "Ctrl+Shift+S"),
        ]:
            action = QAction(text, self)
            action.setShortcut(shortcut)
            action.triggered.connect(slot)
            file_menu.addAction(action)
        file_menu.addSeparator()
        action_import = QAction("Importa immagine...", self)
        action_import.triggered.connect(self.import_image)
        file_menu.addAction(action_import)
        export_menu = file_menu.addMenu("Esporta tracciati")
        self.kerf_action = export_menu.addAction("Compensazione kerf…")
        self.kerf_action.triggered.connect(self.edit_kerf)
        self.preflight_action = export_menu.addAction("Verifica file laser…")
        self.preflight_action.triggered.connect(self.verify_laser)
        export_menu.addSeparator()
        self.export_svg_action = export_menu.addAction("SVG (.svg)")
        self.export_svg_action.triggered.connect(self.export_svg)
        self.export_dxf_action = export_menu.addAction("DXF (.dxf)")
        self.export_dxf_action.triggered.connect(self.export_dxf)
        file_menu.addSeparator()
        action_exit = QAction("Esci", self)
        action_exit.triggered.connect(self.close)
        file_menu.addAction(action_exit)

        edit_menu = menubar.addMenu("Modifica")
        for text, slot, shortcut in [
            ("Duplica", self.duplicate_selected, "Ctrl+D"),
            ("Elimina", self.delete_selected, "Delete"),
            ("Reset trasformazioni", self.reset_selected, None),
        ]:
            action = QAction(text, self)
            if shortcut:
                action.setShortcut(shortcut)
            action.triggered.connect(slot)
            edit_menu.addAction(action)

        view_menu = menubar.addMenu("Visualizza")
        fit_action = QAction("Adatta vista al materiale", self)
        fit_action.triggered.connect(lambda: self.canvas.fit_material())
        view_menu.addAction(fit_action)
        stencil_menu = menubar.addMenu("Stencil")
        for text, slot in [
            ("Elaborazione immagine", self.show_processing_panel),
            ("Vettorizzazione automatica", self.show_vector_panel),
            ("Editor ponticelli avanzati", self.open_bridge_editor),
            ("Converti in bianco e nero...", self.convert_to_stencil_preview),
            ("Ripristina immagine originale", self.restore_original_image),
            ("Anteprima ponticelli automatici...", self.preview_auto_bridges),
        ]:
            action = QAction(text, self)
            action.triggered.connect(slot)
            stencil_menu.addAction(action)
        self.material_menu = menubar.addMenu("Materiali")
        self.material_action = self.material_menu.addAction("Imposta materiale…")
        self.material_action.setToolTip("Scegli il materiale e modifica le dimensioni del foglio")
        self.material_action.triggered.connect(self.edit_material)
        tools_menu = menubar.addMenu("Strumenti")
        center_action = QAction("Centra selezione", self)
        center_action.triggered.connect(self.center_selected)
        tools_menu.addAction(center_action)
        fit_sel_action = QAction("Adatta selezione al materiale", self)
        fit_sel_action.triggered.connect(self.fit_selected)
        tools_menu.addAction(fit_sel_action)
        self.help_menu = menubar.addMenu("Aiuto")
        self.help_action = QAction("Guida rapida", self)
        self.help_action.setShortcut("F1")
        self.help_action.setToolTip("Aiuto: dall’immagine al file per il laser (F1)")
        self.help_action.triggered.connect(self.show_help)
        self.help_menu.addAction(self.help_action)

    def edit_material(self):
        dialog = MaterialDialog(self.project.material, self.project.kerf_mm, self)
        if dialog.exec() != dialog.DialogCode.Accepted:
            return False
        material = dialog.get_material()
        if material == self.project.material:
            return False
        # The sheet alone changes; never clear the scene or rebuild artwork.
        if not self.canvas.change_material(material):
            return False
        self.preflight_options = PreflightOptions()
        self.refresh_properties()
        self.canvas.fit_material()
        bounds = self.canvas.material_rect()
        outside = any(
            record.layer.visible and not bounds.contains(
                record.item.mapRectToScene(record.item.artwork_rect()))
            for record in self.canvas.image_engine.records
        )
        message = f"Materiale: {material.name} — {material.size}"
        if outside:
            message += " | Alcuni disegni escono dal foglio: controlla le posizioni."
        self.statusBar().showMessage(message, 10000)
        return True

    def show_help(self):
        HelpDialog(self).exec()

    def _confirm_discard_changes(self):
        if not self.project or not self.project.modified:
            return True
        box = QMessageBox(self)
        box.setWindowTitle("LC Stencil Studio")
        box.setIcon(QMessageBox.Icon.Warning)
        box.setText("Il progetto contiene modifiche non salvate.")
        box.setInformativeText("Vuoi salvare le modifiche prima di continuare?")
        box.setStandardButtons(
            QMessageBox.StandardButton.Save |
            QMessageBox.StandardButton.Discard |
            QMessageBox.StandardButton.Cancel
        )
        box.setDefaultButton(QMessageBox.StandardButton.Save)
        result = box.exec()
        if result == QMessageBox.StandardButton.Save:
            return bool(self.save_project())
        if result == QMessageBox.StandardButton.Discard:
            return True
        return False

    def new_project(self):
        if not self._confirm_discard_changes():
            return
        dialog = NewProjectDialog()
        if dialog.exec() != dialog.DialogCode.Accepted:
            return
        self.project = dialog.get_project()
        self.preflight_options = PreflightOptions()
        self.document.set_project(self.project)
        self.canvas.reset_for_project(self.project)
        self.setWindowTitle(f"LC Stencil Studio {APP_VERSION} - {self.project.name}")
        self.refresh_properties()
        self.statusBar().showMessage("Nuovo progetto creato", 3000)

    def open_project(self):
        if not self._confirm_discard_changes():
            return
        filename, _ = QFileDialog.getOpenFileName(self, "Apri progetto", "", "LC Stencil Studio (*.lcs)")
        if not filename:
            return
        project = self.document.load_project(filename, commit=False)
        if project is None:
            QMessageBox.warning(self, "LC Stencil Studio", "Progetto non valido o danneggiato.")
            return
        legacy = project.format_version == 1
        legacy_filename = None
        if legacy and project.image_path:
            candidate = Path(project.image_path)
            if not candidate.is_absolute():
                candidate = Path(filename).parent / candidate
            if candidate.is_file():
                legacy_filename = str(candidate)
            else:
                QMessageBox.information(
                    self, "Progetto precedente",
                    "Il progetto precedente contiene un collegamento esterno non disponibile. "
                    "Scegli l'immagine originale per recuperarlo; annullando non verrà cambiato il progetto corrente.")
                legacy_filename, _ = QFileDialog.getOpenFileName(
                    self, "Ritrova immagine originale", "", "Immagini (*.png *.jpg *.jpeg *.bmp)")
                if not legacy_filename:
                    return
        try:
            prepared = ImageEngine.prepare_project(
                project, self.canvas.apply_item_geometry, legacy_filename)
        except (ValueError, KeyError, TypeError, AttributeError, OSError, OverflowError) as exc:
            QMessageBox.warning(self, "LC Stencil Studio", f"Impossibile aprire il progetto: {exc}")
            return
        # Only commit after every asset and preview has been decoded successfully.
        self.project = project
        self.preflight_options = PreflightOptions()
        self.document.set_project(project)
        self.canvas.restore_project(project, prepared)
        project.modified = False
        if legacy:
            # First Save prompts for a destination (v2 is not readable by older builds).
            project.file_path = ""
        self.setWindowTitle(f"LC Stencil Studio {APP_VERSION} - {project.name}")
        self.refresh_properties()
        message = ("Progetto precedente aperto: salva in un nuovo file LCS con immagini incorporate"
                   if legacy else "Progetto aperto")
        self.statusBar().showMessage(message, 5000)

    def save_project(self):
        if not self.project.file_path:
            return self.save_project_as()
        return self._save_to(self.project.file_path)

    def save_project_as(self):
        filename, _ = QFileDialog.getSaveFileName(self, "Salva progetto", self.project.name, "LC Stencil Studio (*.lcs)")
        if not filename:
            return False
        return self._save_to(filename)

    def _save_to(self, filename):
        if self.processing_panel.has_pending() or self.vector_panel.has_pending():
            self.statusBar().showMessage("Attendi il completamento delle anteprime prima di salvare.", 5000)
            return False
        elements, assets, selected_id = self.canvas.image_engine.snapshot(
            self.canvas.get_item_geometry)
        ok = self.document.save_scene_project(filename, elements, assets, selected_id)
        if ok:
            # DocumentEngine may normalize the filename (for example adding .lcs).
            # Keep MainWindow bound to the exact same Project instance/path so that
            # subsequent Ctrl+S and Save-on-close overwrite instead of opening Save As.
            self.project = self.document.get_project()
            self.setWindowTitle(f"LC Stencil Studio {APP_VERSION} - {self.project.name}")
            self.statusBar().showMessage("Progetto salvato", 3000)
            return True
        QMessageBox.warning(self, "LC Stencil Studio", "Impossibile salvare il progetto.")
        return False

    def edit_kerf(self):
        design, error = None, ""
        try:
            if self.processing_panel.has_pending() or self.vector_panel.has_pending():
                raise ValueError("Attendi il completamento delle anteprime e dei tracciati.")
            design = collect_design(self.canvas)
        except ValueError as exc:
            error=str(exc)
        dialog=KerfDialog(design,self.project.kerf_mm,error,self)
        if dialog.exec()!=dialog.DialogCode.Accepted:
            return False
        value=dialog.kerf.value()
        if value and (dialog.preview is None or dialog.preview_value!=value):
            return False
        if self.project.kerf_mm!=value:
            self.project.kerf_mm=value
            self.document.set_modified(True)
        self.statusBar().showMessage(f"Kerf impostato: {value:g} mm",5000)
        return True

    def export_svg(self):
        return self._export_vectors("svg")

    def export_dxf(self):
        return self._export_vectors("dxf")

    def _verified_snapshot(self, title, *, exporting=False):
        if self.processing_panel.has_pending() or self.vector_panel.has_pending():
            QMessageBox.information(self, title, "Attendi il completamento delle anteprime e dei tracciati.")
            return None
        try:
            design = collect_design(self.canvas)
            # Report a failed compensation immediately, before the save dialogue.
            if self.project.kerf_mm:
                compensate_design(design, self.project.kerf_mm)
        except (ValueError, OverflowError) as exc:
            QMessageBox.warning(self, title, str(exc))
            return None
        dialog = PreflightDialog(design, self.project.material, self.project.kerf_mm,
                                 self, exporting=exporting, options=self.preflight_options)
        if dialog.exec() != dialog.DialogCode.Accepted:
            return None
        result = dialog.result_snapshot
        if result is None or not result.passed:
            return None
        # Reuse thresholds for this open project, never the material confirmation.
        values = dialog.options()
        self.preflight_options = PreflightOptions(values.mode, values.margin_mm, values.detail_mm)
        return result

    def verify_laser(self):
        return self._verified_snapshot("Verifica file laser") is not None

    def _export_vectors(self, format):
        title = f"Esporta {format.upper()}"
        result = self._verified_snapshot(title, exporting=True)
        if result is None:
            return False
        design = result.design
        try:
            filename, _ = QFileDialog.getSaveFileName(
                self, title, self.project.name+"."+format,
                f"Tracciati {format.upper()} (*.{format})")
            if not filename:
                return False
            destination = export_path(filename, format)
            # If we added the suffix ourselves, the dialog may not have
            # checked whether the normalized destination already exists.
            if destination != Path(filename) and destination.exists():
                if QMessageBox.question(
                        self, title, f"Sovrascrivere {destination.name}?",
                        QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                        QMessageBox.StandardButton.No) != QMessageBox.StandardButton.Yes:
                    return False
            write_verified_export(destination, result, format)
        except (ValueError, OSError, OverflowError) as exc:
            QMessageBox.warning(self, title, str(exc))
            return False
        self.statusBar().showMessage(
            f"{format.upper()} esportato: {design.contour_count} contorni, {len(design.layers)} livelli.", 7000)
        return True

    def closeEvent(self, event):
        if self._confirm_discard_changes():
            event.accept()
        else:
            event.ignore()

    def import_image(self):
        filename, _ = QFileDialog.getOpenFileName(self, "Importa immagine", "", "Immagini (*.png *.jpg *.jpeg *.bmp)")
        if not filename:
            return
        result = self.canvas.import_image(filename)
        if result:
            self.refresh_properties()
            self.statusBar().showMessage("Immagine importata", 3000)
        else:
            self.statusBar().showMessage("Errore importazione immagine", 3000)

    def _mark_preview_changed(self):
        self.document.set_modified(True)

    def show_processing_panel(self):
        self.right_tabs.setCurrentIndex(1)

    def show_vector_panel(self):
        self.right_tabs.setCurrentIndex(2)

    def _preview_busy(self):
        record = self.canvas.image_engine.active
        if record is not None and self.processing_panel.has_pending(record):
            self.statusBar().showMessage("Attendi il completamento dell’anteprima.", 5000)
            return True
        return False

    def _layer_restricted(self):
        record = self.canvas.image_engine.active
        if record is not None and not record.editable:
            self.statusBar().showMessage("Livello nascosto o bloccato: rendilo visibile e sbloccalo.", 5000)
            return True
        return False

    def _manual_vector_locked(self):
        record = self.canvas.image_engine.active
        if record is not None and record.vector_result is not None and record.vector_result.edited:
            self.statusBar().showMessage("Tracciati modificati: rimuovili o rigenerali dalla scheda Vettori.", 6000)
            return True
        return False

    def _advanced_bridge_locked(self):
        record = self.canvas.image_engine.active
        if record is not None and record.bridge_settings.get("algorithm") == 2 and record.bridge_settings.get("bridges"):
            self.statusBar().showMessage("Rimuovi i ponticelli modificabili nell’editor prima di cambiare la maschera.", 6000)
            return True
        return False

    def open_bridge_editor(self):
        if self._layer_restricted() or self._manual_vector_locked() or self._preview_busy():
            return
        engine = self.canvas.image_engine
        record = engine.active
        if record is None:
            QMessageBox.information(self, "Ponticelli", "Seleziona o importa un'immagine.")
            return
        revision = record.raster_revision
        try:
            base = engine.advanced_bridge_source(record)
            geometry = self.canvas.get_artwork_geometry(record.item)
            saved = record.bridge_settings
            advanced = saved.get("algorithm") == 2
            bridges = parse_bridges(saved["bridges"]) if advanced else ()
            dialog = BridgeEditorDialog(*base, geometry["width"], geometry["height"], bridges,
                                        legacy=record.preview_mode == "bridges" and not advanced, parent=self)
            if dialog.exec() != dialog.DialogCode.Accepted:
                return
            if advanced and dialog.bridges == bridges:
                return
            if engine.commit_advanced_bridges(record, dialog.bridges, revision, base=base):
                self._mark_preview_changed()
                self.processing_panel.refresh()
                self.statusBar().showMessage(f"Ponticelli: {len(dialog.bridges)}; isole residue: {dialog.session.info.islands}.", 7000)
        except (ValueError,TypeError,KeyError) as exc:
            QMessageBox.warning(self,"Ponticelli",str(exc))

    def convert_to_stencil_preview(self):
        if self._layer_restricted() or self._manual_vector_locked() or self._advanced_bridge_locked():
            return
        if self._preview_busy():
            return
        engine = self.canvas.image_engine
        if not engine.has_image():
            QMessageBox.information(self, "Stencil", "Seleziona o importa un'immagine.")
            return
        value, accepted = QInputDialog.getInt(
            self, "Conversione bianco e nero",
            "Soglia (0-255): valori più alti includono più grigi nel nero.",
            engine.threshold, 0, 255, 1)
        if not accepted:
            return
        try:
            if engine.apply_threshold(value):
                self._mark_preview_changed()
                self.processing_panel.refresh()
                self.statusBar().showMessage(f"Anteprima bianco/nero - soglia {value}", 5000)
        except ValueError as exc:
            QMessageBox.warning(self, "Stencil", str(exc))

    def restore_original_image(self):
        if self._layer_restricted() or self._manual_vector_locked() or self._advanced_bridge_locked():
            return
        self.processing_panel.cancel_record(self.canvas.image_engine.active)
        if self.canvas.image_engine.restore_original():
            self.processing_panel.refresh()
            self._mark_preview_changed()
            self.statusBar().showMessage("Immagine originale ripristinata", 3000)
        else:
            QMessageBox.information(self, "Stencil", "Nessuna immagine da ripristinare.")

    def preview_auto_bridges(self):
        if self._layer_restricted() or self._manual_vector_locked() or self._advanced_bridge_locked():
            return
        if self._preview_busy():
            return
        engine = self.canvas.image_engine
        if not engine.has_image():
            QMessageBox.information(self, "Ponticelli", "Seleziona o importa un'immagine.")
            return
        # The existing raster bridge engine uses a single pixel width.
        # Reject non-uniform image scaling instead of misrepresenting mm.
        item = engine.image_item
        transform = item.transform()
        if abs(abs(transform.m11()) - abs(transform.m22())) > 0.0001:
            QMessageBox.warning(self, "Ponticelli",
                                "Ripristina le proporzioni dell'immagine per calcolare i ponticelli in mm.")
            return
        geometry = self.canvas.get_artwork_geometry(item)
        width_mm = geometry["width"]
        previous_width = engine.bridge_settings.get("bridge_width_mm", 1.5)
        bridge_mm, ok = QInputDialog.getDouble(
            self, "Ponticelli automatici",
            f"Larghezza immagine: {width_mm:.2f} mm. Larghezza ponticello (mm):",
            previous_width, 0.1, 50.0, 2)
        if not ok:
            return
        directions = {"Orizzontale (consigliato per scritte)": "horizontal",
                      "Verticale": "vertical", "Percorso più corto": "shortest"}
        options = list(directions)
        previous = engine.bridge_settings.get("orientation", "horizontal")
        index = list(directions.values()).index(previous) if previous in directions.values() else 0
        direction, ok = QInputDialog.getItem(
            self, "Posizionamento ponticelli", "Preferenza di posizionamento:",
            options, index, False)
        if not ok:
            return
        try:
            count = engine.preview_bridges(width_mm, bridge_mm, directions[direction])
        except ValueError as exc:
            QMessageBox.warning(self, "Ponticelli", str(exc))
            return
        self._mark_preview_changed()
        self.processing_panel.refresh()
        self.statusBar().showMessage(f"Anteprima: {count} ponticelli automatici", 8000)
        QMessageBox.information(
            self, "Anteprima ponticelli",
            f"Creati {count} ponticelli. Anteprima raster, NON un file pronto per il laser. "
            "Controlla ogni isola e rigenera l'anteprima dopo un ridimensionamento.")
    
    def create_toolbar(self):
        toolbar = QToolBar("CAD")
        self.addToolBar(toolbar)
        for text, slot in [
            ("Importa", self.import_image), ("Centra", self.center_selected),
            ("Duplica", self.duplicate_selected), ("Elimina", self.delete_selected),
            ("Reset", self.reset_selected), ("Adatta materiale", self.fit_selected),
            ("Stencil", self.show_processing_panel), ("Ponticelli", self.open_bridge_editor), ("Vettori", self.show_vector_panel),
        ]:
            action = QAction(text, self)
            action.triggered.connect(slot)
            toolbar.addAction(action)
        toolbar.addSeparator()
        self.material_toolbar_action = QAction("Materiali", self)
        self.material_toolbar_action.setToolTip("Imposta il materiale del progetto")
        self.material_toolbar_action.triggered.connect(self.edit_material)
        toolbar.addAction(self.material_toolbar_action)
        toolbar.addAction(self.preflight_action)
        self.help_toolbar_action = QAction("Aiuto", self)
        self.help_toolbar_action.setToolTip("Apri la guida rapida (F1)")
        self.help_toolbar_action.triggered.connect(self.show_help)
        toolbar.addAction(self.help_toolbar_action)

    def create_statusbar(self):
        status = QStatusBar()
        status.showMessage(f"Pronto - {APP_VERSION}")
        self.setStatusBar(status)

    def _spin(self, minimum=-100000.0, maximum=100000.0, decimals=2):
        spin = QDoubleSpinBox()
        spin.setRange(minimum, maximum); spin.setDecimals(decimals); spin.setSuffix(" mm"); spin.setSingleStep(1.0)
        return spin

    def create_ui(self):
        central = QWidget(); self.setCentralWidget(central); layout = QHBoxLayout(central)
        left_container = QWidget(); left_container.setMinimumWidth(230); left_container.setMaximumWidth(270)
        left_layout = QVBoxLayout(left_container)
        self.elements_label = QLabel("Livelli (0)")
        left_layout.addWidget(self.elements_label)
        left_layout.addWidget(QLabel("Dal fondo al primo piano"))
        self.elements_list = QListWidget()
        self.elements_list.currentItemChanged.connect(self.select_list_element)
        left_layout.addWidget(self.elements_list, 1)
        self.rename_layer_button = QPushButton("Rinomina livello")
        self.rename_layer_button.clicked.connect(self.rename_layer)
        left_layout.addWidget(self.rename_layer_button)
        visibility_row = QHBoxLayout()
        self.visibility_button = QPushButton("Nascondi")
        self.visibility_button.clicked.connect(self.toggle_layer_visibility)
        visibility_row.addWidget(self.visibility_button)
        self.lock_layer_button = QPushButton("Blocca")
        self.lock_layer_button.clicked.connect(self.toggle_layer_lock)
        visibility_row.addWidget(self.lock_layer_button)
        left_layout.addLayout(visibility_row)
        order_row = QHBoxLayout()
        self.back_layer_button = QPushButton("Indietro")
        self.back_layer_button.clicked.connect(lambda: self.move_active_layer(-1))
        order_row.addWidget(self.back_layer_button)
        self.forward_layer_button = QPushButton("Avanti")
        self.forward_layer_button.clicked.connect(lambda: self.move_active_layer(1))
        order_row.addWidget(self.forward_layer_button)
        left_layout.addLayout(order_row)
        extreme_row = QHBoxLayout()
        self.bottom_layer_button = QPushButton("In fondo")
        self.bottom_layer_button.clicked.connect(lambda: self.move_active_layer(0, extreme=True))
        extreme_row.addWidget(self.bottom_layer_button)
        self.top_layer_button = QPushButton("In cima")
        self.top_layer_button.clicked.connect(lambda: self.move_active_layer(1, extreme=True))
        extreme_row.addWidget(self.top_layer_button)
        left_layout.addLayout(extreme_row)
        self.elements_list.itemDoubleClicked.connect(lambda *_: self.rename_layer())
        organization = QGroupBox("Gruppi e lavorazioni")
        org_layout = QVBoxLayout(organization)
        self.operation_combo = QComboBox()
        for key,label in OPERATIONS.items():
            self.operation_combo.addItem(label,key)
        self.operation_combo.currentIndexChanged.connect(self.change_operation)
        org_layout.addWidget(QLabel("Lavorazione del livello"))
        org_layout.addWidget(self.operation_combo)
        self.group_label = QLabel("Nessun gruppo")
        self.group_label.setWordWrap(True)
        org_layout.addWidget(self.group_label)
        self.group_button = QPushButton("Gestisci gruppo…")
        self.group_button.clicked.connect(self.configure_group)
        org_layout.addWidget(self.group_button)
        self.group_actions_button = QPushButton("Azioni gruppo")
        group_menu = QMenu(self.group_actions_button)
        for text, action in [
            ("Mostra tutti", lambda: self.change_group_state(visible=True)),
            ("Nascondi tutti", lambda: self.change_group_state(visible=False)),
            ("Blocca tutti", lambda: self.change_group_state(locked=True)),
            ("Sblocca tutti", lambda: self.change_group_state(locked=False)),
            ("Centra gruppo", self.center_group),
            ("Sposta gruppo…", self.move_group),
            ("Gruppo in fondo", lambda: self.canvas.order_active_group(False)),
            ("Gruppo in cima", lambda: self.canvas.order_active_group(True)),
            ("Sciogli gruppo", self.dissolve_group),
        ]:
            group_menu.addAction(text, action)
        self.group_actions_button.setMenu(group_menu)
        org_layout.addWidget(self.group_actions_button)
        left_layout.addWidget(organization)
        self.canvas = Canvas(self.project)
        self.canvas.scene.selectionChanged.connect(self.refresh_properties)
        self.canvas.geometryChanged.connect(self.refresh_properties)
        right_container = QWidget(); right_layout = QVBoxLayout(right_container)
        properties = QGroupBox("Proprietà CAD"); self.cad_properties = properties; form = QFormLayout(properties)
        self.x_spin = self._spin(); self.y_spin = self._spin(); self.w_spin = self._spin(0.01, 100000.0); self.h_spin = self._spin(0.01, 100000.0)
        self.rotation_spin = QDoubleSpinBox(); self.rotation_spin.setRange(-360.0, 360.0); self.rotation_spin.setDecimals(1); self.rotation_spin.setSuffix("°")
        self.aspect_lock = QCheckBox("Mantieni proporzioni"); self.aspect_lock.setChecked(True)
        form.addRow("X", self.x_spin); form.addRow("Y", self.y_spin); form.addRow("Larghezza", self.w_spin); form.addRow("Altezza", self.h_spin); form.addRow("Rotazione", self.rotation_spin); form.addRow(self.aspect_lock)
        apply_btn = QPushButton("APPLICA MISURE"); apply_btn.clicked.connect(self.apply_properties); form.addRow(apply_btn); right_layout.addWidget(properties)
        actions = QGroupBox("Azioni"); self.cad_actions = actions; actions_layout = QVBoxLayout(actions)
        for text, slot in [("Centra sul materiale", self.center_selected), ("Adatta al materiale", self.fit_selected), ("Duplica", self.duplicate_selected), ("Reset trasformazioni", self.reset_selected), ("Elimina", self.delete_selected)]:
            btn = QPushButton(text); btn.clicked.connect(slot); actions_layout.addWidget(btn)
        right_layout.addWidget(actions); right_layout.addStretch()
        self.right_tabs = QTabWidget()
        self.right_tabs.setMinimumWidth(300)
        self.right_tabs.setMaximumWidth(360)
        self.right_tabs.addTab(right_container, "CAD")
        self.processing_panel = ProcessingPanel(self.canvas.image_engine, self._mark_preview_changed)
        bridge_button = QPushButton("EDITOR PONTICELLI")
        self.bridge_editor_button = bridge_button
        bridge_button.clicked.connect(self.open_bridge_editor)
        self.processing_panel.layout().insertWidget(self.processing_panel.layout().count()-1,bridge_button)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(self.processing_panel)
        self.right_tabs.addTab(scroll, "Stencil")
        self.vector_panel = VectorPanel(self.canvas.image_engine, self.processing_panel.has_pending,
                                        self._mark_preview_changed)
        vector_scroll = QScrollArea()
        vector_scroll.setWidgetResizable(True)
        vector_scroll.setWidget(self.vector_panel)
        self.right_tabs.addTab(vector_scroll, "Vettori")
        self.processing_panel.state_changed.connect(self.vector_panel.refresh)
        self.vector_panel.vector_changed.connect(self.processing_panel.refresh)
        layout.addWidget(left_container)
        layout.addWidget(self.canvas, 1)
        layout.addWidget(self.right_tabs)
        self.refresh_properties()

    def refresh_elements(self):
        records = self.canvas.image_engine.records
        active = self.canvas.image_engine.active
        signature = tuple((record.id, record.layer) for record in records)
        self.elements_list.blockSignals(True)
        try:
            if signature != self._element_signature:
                self.elements_list.clear()
                for index, record in enumerate(records, start=1):
                    tags = (" [nascosto]" if not record.layer.visible else "") + (" [bloccato]" if record.layer.locked else "")
                    group = f" — {record.layer.group}" if record.layer.group else ""
                    item = QListWidgetItem(f"{index}. {record.layer.name} · {OPERATIONS[record.layer.operation]}{group}{tags}")
                    item.setToolTip(f"{record.layer.name}\nSorgente: {record.source_name}\n"
                                    f"Lavorazione: {OPERATIONS[record.layer.operation]}\n"
                                    f"Gruppo: {record.layer.group or 'Nessuno'}{tags}")
                    item.setData(Qt.ItemDataRole.UserRole, record.id)
                    self.elements_list.addItem(item)
                self._element_signature = signature
            row = next((i for i, record in enumerate(records) if record is active), -1)
            self.elements_list.setCurrentRow(row)
            self.elements_label.setText(f"Livelli ({len(records)})")
        finally:
            self.elements_list.blockSignals(False)
        self.refresh_layer_controls()

    def refresh_layer_controls(self):
        record = self.canvas.image_engine.active
        records = self.canvas.image_engine.records
        index = next((i for i, candidate in enumerate(records) if candidate is record), -1)
        has_layer = index >= 0
        self.rename_layer_button.setEnabled(has_layer)
        self.visibility_button.setEnabled(has_layer)
        self.lock_layer_button.setEnabled(has_layer)
        self.visibility_button.setText("Mostra" if has_layer and not record.layer.visible else "Nascondi")
        self.lock_layer_button.setText("Sblocca" if has_layer and record.layer.locked else "Blocca")
        self.back_layer_button.setEnabled(index > 0)
        self.bottom_layer_button.setEnabled(index > 0)
        self.forward_layer_button.setEnabled(has_layer and index < len(records)-1)
        self.top_layer_button.setEnabled(has_layer and index < len(records)-1)
        self.operation_combo.blockSignals(True)
        try:
            self.operation_combo.setCurrentIndex(self.operation_combo.findData(record.layer.operation) if has_layer else -1)
        finally:
            self.operation_combo.blockSignals(False)
        self.operation_combo.setEnabled(bool(has_layer and not record.layer.locked))
        self.group_button.setEnabled(has_layer)
        group = record.layer.group if has_layer else ""
        self.group_actions_button.setEnabled(bool(group))
        members = self.canvas.image_engine.group_records(group)
        self.group_label.setText(f"{group} ({len(members)} livelli)" if group else "Nessun gruppo")
        editable = bool(has_layer and record.editable)
        if hasattr(self, "cad_properties"):
            self.cad_properties.setEnabled(editable)
            self.cad_actions.setEnabled(editable)
        if hasattr(self, "bridge_editor_button"):
            self.bridge_editor_button.setEnabled(editable)

    def change_operation(self, index):
        operation = self.operation_combo.itemData(index)
        if operation is None:
            return
        try:
            self.canvas.change_active_layer(operation=operation)
        except ValueError as exc:
            QMessageBox.warning(self, "Lavorazioni", str(exc))
            self.refresh_layer_controls()

    def configure_group(self):
        record = self.canvas.image_engine.active
        if record is None:
            return
        dialog = GroupDialog(self.canvas.image_engine.records, record, self)
        if dialog.exec() != dialog.DialogCode.Accepted:
            return
        name, members = dialog.selection()
        try:
            self.canvas.configure_group(dialog.old_group, name, members)
        except ValueError as exc:
            QMessageBox.warning(self, "Gruppi", str(exc))

    def change_group_state(self, **changes):
        record = self.canvas.image_engine.active
        if record is None or not record.layer.group:
            return False
        members = self.canvas.image_engine.group_records(record.layer.group)
        if any(self._layer_change_busy(r) for r in members):
            return False
        return self.canvas.change_active_group(**changes)

    def dissolve_group(self):
        # Dissolving only removes membership; no artwork is deleted.
        return self.canvas.change_active_group(group="")

    def center_group(self):
        try:
            return self.canvas.center_group()
        except ValueError as exc:
            QMessageBox.warning(self, "Gruppi", str(exc))
            return False

    def move_group(self):
        try:
            self.canvas._editable_group()
            dx, ok = QInputDialog.getDouble(self, "Sposta gruppo", "Spostamento X (mm):",
                                           0, -100000, 100000, 2)
            if not ok:
                return False
            dy, ok = QInputDialog.getDouble(self, "Sposta gruppo", "Spostamento Y (mm):",
                                           0, -100000, 100000, 2)
            if not ok:
                return False
            return self.canvas.translate_group(dx, dy)
        except ValueError as exc:
            QMessageBox.warning(self, "Gruppi", str(exc))
            return False

    def rename_layer(self):
        record = self.canvas.image_engine.active
        if record is None:
            return
        name, ok = QInputDialog.getText(self, "Rinomina livello", "Nome livello:", text=record.layer.name)
        if ok:
            try:
                self.canvas.change_active_layer(name=name)
            except ValueError as exc:
                QMessageBox.warning(self, "Livelli", str(exc))

    def _layer_change_busy(self, record):
        if self.processing_panel.has_pending(record) or self.vector_panel.has_pending(record):
            self.statusBar().showMessage("Attendi il completamento dell'elaborazione prima di bloccare o nascondere.", 5000)
            return True
        return False

    def toggle_layer_visibility(self):
        record = self.canvas.image_engine.active
        if record is not None and not self._layer_change_busy(record):
            self.canvas.change_active_layer(visible=not record.layer.visible)

    def toggle_layer_lock(self):
        record = self.canvas.image_engine.active
        if record is not None and not self._layer_change_busy(record):
            self.canvas.change_active_layer(locked=not record.layer.locked)

    def move_active_layer(self, step, extreme=False):
        records = self.canvas.image_engine.records
        record = self.canvas.image_engine.active
        index = next((i for i, candidate in enumerate(records) if candidate is record), -1)
        if index < 0:
            return
        target = (0 if step == 0 else len(records)-1) if extreme else index + step
        self.canvas.reorder_active_layer(target)

    def select_list_element(self, current, previous):
        if current is None:
            self.canvas.select_item(None)
            return
        identity = current.data(Qt.ItemDataRole.UserRole)
        record = next((r for r in self.canvas.image_engine.records if r.id == identity), None)
        if record is not None:
            self.canvas.select_item(record.item)

    def clear_properties(self):
        self._updating_properties = True
        for spin in (self.x_spin, self.y_spin, self.w_spin, self.h_spin, self.rotation_spin): spin.setValue(0)
        self._updating_properties = False

    def refresh_properties(self):
        self.refresh_elements()
        if hasattr(self, "processing_panel"):
            self.processing_panel.refresh()
        geometry = self.canvas.get_selected_geometry()
        if not geometry: self.clear_properties(); return
        self._updating_properties = True
        self.x_spin.setValue(geometry["x"]); self.y_spin.setValue(geometry["y"]); self.w_spin.setValue(geometry["width"]); self.h_spin.setValue(geometry["height"]); self.rotation_spin.setValue(geometry["rotation"])
        self._updating_properties = False

    def apply_properties(self):
        if self._updating_properties: return
        ok = self.canvas.set_selected_geometry(x=self.x_spin.value(), y=self.y_spin.value(), width=self.w_spin.value(), height=self.h_spin.value(), rotation=self.rotation_spin.value(), lock_aspect=self.aspect_lock.isChecked())
        if ok: self.refresh_properties(); self.statusBar().showMessage("Misure CAD applicate", 2000)

    def center_selected(self):
        if self._layer_restricted():
            return
        if self.canvas.center_selected(): self.refresh_properties(); self.statusBar().showMessage("Selezione centrata", 2000)

    def duplicate_selected(self):
        if self._layer_restricted() or self._preview_busy():
            return
        if self.canvas.image_engine.active is not None and self.vector_panel.has_pending(self.canvas.image_engine.active):
            self.statusBar().showMessage("Attendi il completamento della vettorizzazione.", 5000)
            return
        if self.canvas.duplicate_selected(): self.refresh_properties(); self.statusBar().showMessage("Elemento duplicato", 2000)

    def delete_selected(self):
        if self._layer_restricted():
            return
        if self.canvas.delete_selected(): self.refresh_properties(); self.statusBar().showMessage("Elemento eliminato", 2000)

    def reset_selected(self):
        if self._layer_restricted():
            return
        if self.canvas.reset_selected_transform(): self.refresh_properties(); self.statusBar().showMessage("Trasformazioni ripristinate", 2000)

    def fit_selected(self):
        if self._layer_restricted():
            return
        if self.canvas.fit_selected_to_material(): self.refresh_properties(); self.statusBar().showMessage("Selezione adattata al materiale", 2000)
