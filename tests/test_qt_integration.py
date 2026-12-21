"""Headless Qt integration smoke tests. Run with QT_QPA_PLATFORM=offscreen."""
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

try:
    from PySide6.QtGui import QImage, QColor
    from PySide6.QtTest import QTest
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox, QDialog, QToolBar
except ImportError as exc:
    raise unittest.SkipTest(f"PySide6 unavailable: {exc}")

from core.material import Material
from core.project import Project
from ui.windows.main_window import MainWindow
from ui.dialogs.vector_editor_dialog import VectorEditorDialog
from ui.dialogs.help_dialog import HelpDialog
from ui.dialogs.material_dialog import MaterialDialog
from ui.dialogs.preflight_dialog import PreflightDialog
from ui.dialogs.bridge_editor_dialog import BridgeEditorDialog
from core.bridge_editing import Bridge, connectivity


class QtIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.image = self.root / "island.png"
        mask = QImage(60, 60, QImage.Format.Format_ARGB32)
        mask.fill(QColor("white"))
        for y in range(12, 48):
            for x in range(12, 48):
                mask.setPixelColor(x, y, QColor("black"))
        for y in range(25, 35):
            for x in range(25, 35):
                mask.setPixelColor(x, y, QColor("white"))
        self.assertTrue(mask.save(str(self.image)))
        self.window = MainWindow(Project("Qt", Material("Mylar", 300, 300, 0.19)))
        self.addCleanup(self.window.deleteLater)

    def _approve_generic_preflight(self, dialog):
        dialog.mode.setCurrentIndex(dialog.mode.findData("cut"))
        dialog.confirm.setChecked(True)
        self.assertTrue(dialog.calculate(), dialog.report.toPlainText())
        dialog.accept()
        return dialog.result()

    def test_preflight_toolbar_and_stencil_blocks_island(self):
        record = self._auto_vector()
        from engine.export_engine import collect_design
        dialog = PreflightDialog(collect_design(self.window.canvas),
                                 self.window.project.material, 0, self.window, exporting=True)
        self.addCleanup(dialog.deleteLater)
        self.assertIn(self.window.preflight_action, self.window.findChild(QToolBar).actions())
        dialog.margin.setValue(1)
        dialog.detail.setValue(1)
        dialog.confirm.setChecked(True)
        self.assertFalse(dialog.calculate())
        self.assertIn("parti separate", dialog.report.toPlainText())
        self.assertFalse(dialog.apply_button.isEnabled())
        dialog.accept()
        self.assertNotEqual(dialog.result(), QDialog.DialogCode.Accepted)
        dialog.mode.setCurrentIndex(dialog.mode.findData("cut"))
        self.assertTrue(dialog.calculate(), dialog.report.toPlainText())
        dialog.margin.setValue(2)
        self.assertFalse(dialog.apply_button.isEnabled())
        self.assertIsNone(dialog.result_snapshot)

    def test_preflight_block_does_not_open_save_or_overwrite(self):
        self._auto_vector()
        path = self.root / "prior.svg"
        path.write_bytes(b"prior")
        def reject_island(dialog):
            dialog.margin.setValue(1)
            dialog.detail.setValue(1)
            dialog.confirm.setChecked(True)
            self.assertFalse(dialog.calculate())
            dialog.accept()
            return dialog.result()
        with patch.object(PreflightDialog, "exec", new=reject_island), patch.object(
                QFileDialog, "getSaveFileName") as save:
            self.assertFalse(self.window.export_svg())
            self.assertFalse(self.window.export_dxf())
            self.assertFalse(save.called)
        self.assertEqual(path.read_bytes(), b"prior")

    def test_help_toolbar_and_menu_open_same_offline_guide(self):
        toolbar = self.window.findChild(QToolBar)
        action = self.window.help_toolbar_action
        self.assertIn(action, toolbar.actions())
        self.assertEqual(action.text(), "Aiuto")
        self.assertEqual(self.window.help_action.shortcut().toString(), "F1")
        self.assertIn(self.window.help_menu.menuAction(), self.window.menuBar().actions())
        self.assertIn(self.window.help_action, self.window.help_menu.actions())
        before = self.window.project.modified
        shown = []
        def inspect(dialog):
            self.assertIsInstance(dialog, HelpDialog)
            text = dialog.guide.toPlainText()
            for label in ("Importa", "APPLICA MISURE", "GENERA ANTEPRIMA",
                          "Rigenera automatici", "Applica ponticelli", "GENERA TRACCIATI",
                          "SVG (.svg)", "DXF (.dxf)", "LightBurn", "PVC"):
                self.assertIn(label, text)
            self.assertFalse(dialog.guide.openExternalLinks())
            shown.append(dialog)
            return QDialog.DialogCode.Rejected
        with patch.object(HelpDialog, "exec", inspect):
            action.trigger()
            self.window.help_action.trigger()
        self.assertEqual(len(shown), 2)
        self.assertEqual(self.window.project.modified, before)


    def test_material_menu_and_toolbar_cancel_preserves_project(self):
        window = self.window
        self.assertIn(window.material_menu.menuAction(), window.menuBar().actions())
        self.assertIn(window.material_action, window.material_menu.actions())
        self.assertIn(window.material_toolbar_action, window.findChild(QToolBar).actions())
        before = window.project.material
        shown = []
        def cancel(dialog):
            self.assertIsInstance(dialog, MaterialDialog)
            dialog.preset.setCurrentIndex(dialog.preset.findText("Mylar A4"))
            self.assertEqual((dialog.width.value(), dialog.height.value()), (210, 297))
            dialog.name.clear()
            self.assertFalse(dialog.apply_button.isEnabled())
            shown.append(True)
            return QDialog.DialogCode.Rejected
        with patch.object(MaterialDialog, "exec", cancel):
            window.material_action.trigger()
            window.material_toolbar_action.trigger()
        self.assertEqual(len(shown), 2)
        self.assertIs(window.project.material, before)
        self.assertFalse(window.project.modified)

    def test_apply_material_preserves_layers_vectors_and_persists(self):
        from engine.export_engine import collect_design
        window = self.window
        canvas = window.canvas
        engine = canvas.image_engine
        self.assertTrue(canvas.import_image(str(self.image)))
        self.assertTrue(canvas.set_selected_geometry(x=0, y=0, width=60, height=60))
        self.assertTrue(engine.apply_threshold())
        window.refresh_properties()
        window.vector_panel.generate()
        self._wait_for_vector()
        record = engine.active
        self.assertIsNotNone(record.vector_result)
        vector = record.vector_result
        snapshot = engine.snapshot(canvas.get_item_geometry)
        sheet = canvas.canvas_engine.material_item
        window.project.kerf_mm = 0.1
        window.project.modified = False

        def apply(dialog):
            dialog.preset.setCurrentIndex(dialog.preset.findText("Mylar A3"))
            self.assertEqual(dialog.thickness.value(), 0.19)
            dialog.name.setText("Foglio personalizzato")
            dialog.width.setValue(320)
            dialog.height.setValue(240)
            dialog.thickness.setValue(0.25)
            dialog.apply_button.click()
            return dialog.result()
        with patch.object(MaterialDialog, "exec", apply):
            window.material_action.trigger()
        expected = Material("Foglio personalizzato", 320, 240, 0.25)
        self.assertEqual(window.project.material, expected)
        self.assertIs(canvas.canvas_engine.material_item, sheet)
        self.assertEqual(canvas.material_rect().width(), 320)
        self.assertEqual(canvas.material_rect().height(), 240)
        self.assertEqual(canvas.material_rect().center(), QPointF(0, 0))
        self.assertIs(engine.active, record)
        self.assertIs(record.vector_result, vector)
        self.assertEqual(engine.snapshot(canvas.get_item_geometry), snapshot)
        self.assertTrue(window.project.modified)
        self.assertEqual(window.project.kerf_mm, 0)
        design = collect_design(canvas)
        self.assertEqual((design.width, design.height), (320, 240))
        target = self.root / "material.lcs"
        self.assertTrue(window._save_to(str(target)))
        with patch.object(QFileDialog, "getOpenFileName", return_value=(str(target), "")):
            window.open_project()
        self.assertEqual(window.project.material, expected)
        self.assertEqual(canvas.material_rect().width(), 320)
        self.assertEqual(canvas.material_rect().height(), 240)
        self.assertEqual(engine.snapshot(canvas.get_item_geometry), snapshot)
        self.assertFalse(window.project.modified)

        # Applying the same material does not invalidate a measured kerf.
        window.project.kerf_mm = 0.1
        with patch.object(MaterialDialog, "exec", return_value=QDialog.DialogCode.Accepted):
            self.assertFalse(window.edit_material())
        self.assertEqual(window.project.kerf_mm, 0.1)
        self.assertFalse(window.project.modified)

    def test_cad_processing_then_save_reopen_delete(self):
        canvas = self.window.canvas
        engine = canvas.image_engine
        self.assertTrue(canvas.import_image(str(self.image)))
        self.assertTrue(canvas.set_selected_geometry(x=10, y=15, width=120, height=120, rotation=20))
        geometry = canvas.get_item_geometry(engine.image_item)
        self.assertTrue(engine.apply_threshold(128))
        self.assertGreaterEqual(engine.preview_bridges(120.0, 3.0, "horizontal"), 1)
        self.assertEqual(canvas.get_item_geometry(engine.image_item), geometry)
        self.window._mark_preview_changed()
        target = self.root / "combined.lcs"
        self.assertTrue(self.window._save_to(str(target)))
        self.assertFalse(self.window.project.modified)
        with patch.object(QFileDialog, "getOpenFileName", return_value=(str(target), "")):
            self.window.open_project()
        self.assertEqual(engine.preview_state()["mode"], "bridges")
        self.assertEqual(canvas.get_item_geometry(engine.image_item), geometry)
        self.assertFalse(self.window.project.modified)
        self.assertTrue(canvas.delete_selected())
        self.assertTrue(self.window._save_to(str(target)))
        self.assertEqual(self.window.project.stencil_preview, {})
        self.assertEqual(self.window.project.image_path, "")

    def test_invalid_import_keeps_original_and_reset_clears_preview(self):
        canvas = self.window.canvas
        engine = canvas.image_engine
        self.assertTrue(canvas.import_image(str(self.image)))
        self.assertTrue(engine.apply_threshold(140))
        self.assertFalse(canvas.import_image(str(self.root / "missing.png")))
        self.assertEqual(engine.image_path, str(self.image))
        self.assertEqual(engine.preview_state()["mode"], "threshold")
        canvas.reset_for_project(Project("New", Material("Mylar", 300, 300, 0.19)))
        self.assertFalse(engine.has_image())
        self.assertEqual(engine.preview_state()["mode"], "original")

    def test_stencil_menu_changes_dirty_state(self):
        with patch.object(QMessageBox, "information"):
            self.window.convert_to_stencil_preview()
        self.assertTrue(self.window.canvas.import_image(str(self.image)))
        self.window.document.set_modified(False)
        with patch("PySide6.QtWidgets.QInputDialog.getInt", return_value=(150, True)):
            self.window.convert_to_stencil_preview()
        self.assertTrue(self.window.document.is_modified())
        self.assertEqual(self.window.canvas.image_engine.threshold, 150)
        self.window.document.set_modified(False)
        self.window.restore_original_image()
        self.assertTrue(self.window.document.is_modified())
        self.assertEqual(self.window.canvas.image_engine.preview_mode, "original")

    def test_multiple_elements_embedded_and_independent_after_source_deleted(self):
        import json
        canvas = self.window.canvas
        engine = canvas.image_engine
        self.assertTrue(canvas.import_image(str(self.image)))
        original_id = engine.active.id
        self.assertTrue(canvas.set_selected_geometry(x=450, y=12, width=100, height=60, rotation=37,
                                                     lock_aspect=False))
        self.assertTrue(engine.apply_threshold(145))
        self.assertTrue(canvas.duplicate_selected())
        duplicate_id = engine.active.id
        self.assertNotEqual(original_id, duplicate_id)
        self.assertEqual(engine.preview_state()["mode"], "threshold")
        self.assertTrue(canvas.set_selected_geometry(x=-55, y=41, width=76, height=83, rotation=-22,
                                                     lock_aspect=False))
        self.assertTrue(engine.restore_original())
        self.window.elements_list.setCurrentRow(0)
        self.assertEqual(engine.active.id, original_id)
        self.assertEqual(engine.preview_state()["mode"], "threshold")
        self.window.elements_list.setCurrentRow(1)
        self.assertEqual(engine.active.id, duplicate_id)
        self.assertEqual(engine.preview_state()["mode"], "original")

        second = self.root / "second.png"
        another = QImage(24, 40, QImage.Format.Format_ARGB32)
        another.fill(QColor(10, 20, 200, 125))
        self.assertTrue(another.save(str(second)))
        self.assertTrue(canvas.import_image(str(second)))
        third_id = engine.active.id
        self.assertEqual(len(engine.records), 3)
        before = engine.snapshot(canvas.get_item_geometry)
        target = self.root / "portable.lcs"
        self.assertTrue(self.window._save_to(str(target)))
        data = json.loads(target.read_text())
        self.assertEqual(data["version"], 2)
        self.assertEqual(len(data["project"]["assets"]), 2)
        self.assertEqual(len(data["project"]["elements"]), 3)
        self.image.unlink()
        second.unlink()
        with patch.object(QFileDialog, "getOpenFileName", return_value=(str(target), "")):
            self.window.open_project()
        after = engine.snapshot(canvas.get_item_geometry)
        self.assertEqual(after, before)
        self.assertEqual(engine.active.id, third_id)
        self.assertEqual(self.window.elements_list.count(), 3)
        # Delete the second independent asset, leaving both same-source instances.
        self.assertTrue(canvas.delete_selected())
        self.assertTrue(self.window._save_to(str(target)))
        self.assertEqual(len(self.window.project.assets), 1)
        self.assertEqual(len(self.window.project.elements), 2)

    def test_material_center_and_fit_ignore_other_artwork_and_keep_rotation(self):
        canvas = self.window.canvas
        engine = canvas.image_engine
        self.assertTrue(canvas.import_image(str(self.image)))
        self.assertTrue(canvas.set_selected_geometry(x=4000, y=3000, width=250, height=250,
                                                     rotation=0))
        self.assertTrue(canvas.duplicate_selected())
        self.assertTrue(canvas.set_selected_geometry(x=-650, y=450, width=560, height=240,
                                                     rotation=33, lock_aspect=False))
        self.assertTrue(canvas.center_selected())
        real = canvas.material_rect()
        center = engine.image_item.mapRectToScene(engine.image_item.artwork_rect()).center()
        self.assertAlmostEqual(real.width(), 300)
        self.assertAlmostEqual(real.height(), 300)
        self.assertAlmostEqual(center.x(), real.center().x(), places=6)
        self.assertAlmostEqual(center.y(), real.center().y(), places=6)
        self.assertTrue(canvas.fit_selected_to_material())
        rect = engine.image_item.mapRectToScene(engine.image_item.artwork_rect())
        self.assertLessEqual(rect.width(), real.width() + 1e-6)
        self.assertLessEqual(rect.height(), real.height() + 1e-6)
        self.assertAlmostEqual(max(rect.width(), rect.height()), 300, places=5)
        self.assertAlmostEqual(engine.image_item.rotation(), 33)
        self.assertAlmostEqual(rect.center().x(), real.center().x(), places=6)
        self.assertAlmostEqual(rect.center().y(), real.center().y(), places=6)
        # Fit the view to the sheet, not the enormous grid or off-sheet artwork.
        self.window.show()
        self.app.processEvents()
        self.assertTrue(canvas.fit_material())
        visible = canvas.mapFromScene(real).boundingRect()
        self.assertGreater(visible.width(), 100)
        self.assertGreater(visible.height(), 100)

    def test_legacy_migration_keeps_original_and_embeds_pixels(self):
        import json
        geometry = {"x": 10, "y": 20, "width": 120, "height": 120, "rotation": 10}
        legacy = self.root / "legacy.lcs"
        self.assertTrue(self.window.document.save_project(
            legacy, str(self.image), geometry, {"mode": "threshold", "threshold": 151}))
        legacy_bytes = legacy.read_bytes()
        self.assertEqual(json.loads(legacy_bytes)["version"], 1)
        with patch.object(QFileDialog, "getOpenFileName", return_value=(str(legacy), "")):
            self.window.open_project()
        engine = self.window.canvas.image_engine
        self.assertEqual(len(engine.records), 1)
        self.assertEqual(engine.threshold, 151)
        self.assertEqual(self.window.project.file_path, "")  # first Save asks for new file
        target = self.root / "migrated.lcs"
        self.assertTrue(self.window._save_to(str(target)))
        self.assertEqual(legacy.read_bytes(), legacy_bytes)
        self.image.unlink()
        with patch.object(QFileDialog, "getOpenFileName", return_value=(str(target), "")):
            self.window.open_project()
        self.assertEqual(engine.threshold, 151)
        self.assertEqual(engine.preview_state()["mode"], "threshold")
        self.assertEqual(self.window.canvas.get_item_geometry(engine.image_item), geometry)

    def test_missing_legacy_cancel_does_not_replace_open_canvas(self):
        from engine.document_engine import DocumentEngine
        canvas = self.window.canvas
        self.assertTrue(canvas.import_image(str(self.image)))
        target = self.root / "saved.lcs"
        self.assertTrue(self.window._save_to(str(target)))
        current = self.window.project
        current_snapshot = canvas.image_engine.snapshot(canvas.get_item_geometry)
        legacy_engine = DocumentEngine()
        legacy_engine.set_project(Project("Legacy", Material("Mylar", 300, 300)))
        legacy = self.root / "missing.lcs"
        self.assertTrue(legacy_engine.save_project(legacy, str(self.root / "absent.png")))
        with patch.object(QFileDialog, "getOpenFileName",
                          side_effect=[(str(legacy), ""), ("", "")]), patch.object(QMessageBox, "information"):
            self.window.open_project()
        self.assertIs(self.window.project, current)
        self.assertIs(self.window.document.get_project(), current)
        self.assertEqual(canvas.image_engine.snapshot(canvas.get_item_geometry), current_snapshot)

    def _wait_for_preview(self):
        panel = self.window.processing_panel
        for _ in range(300):
            if not panel.has_pending() and panel._running is None:
                return
            QTest.qWait(20)
        self.fail("Preview worker timed out")

    def test_live_processing_independent_persisted_and_non_destructive(self):
        canvas = self.window.canvas
        engine = canvas.image_engine
        panel = self.window.processing_panel
        self.assertTrue(canvas.import_image(str(self.image)))
        original = engine.active
        self.window.show_processing_panel()
        self.assertEqual(self.window.right_tabs.currentIndex(), 1)
        panel.threshold.setValue(170)
        panel.brightness.setValue(20)
        panel.contrast.setValue(15)
        panel.invert.setChecked(True)
        self.assertTrue(panel.has_pending())
        self.assertFalse(self.window._save_to(str(self.root / "pending.lcs")))
        self._wait_for_preview()
        self.assertEqual(original.processing["brightness"], 20)
        self.assertEqual(original.threshold, 170)
        self.assertEqual(original.item.pixmap().toImage().pixelColor(0, 0).red(), 0)
        self.assertEqual(original.original.toImage().pixelColor(0, 0).red(), 255)
        self.window.duplicate_selected()
        duplicate = engine.active
        self.assertIsNot(duplicate, original)
        panel.invert.setChecked(False)
        panel.remove_background.setChecked(True)
        panel.min_white_area.setValue(101)
        # Switch selection before the pending duplicate preview finishes.
        self.window.elements_list.setCurrentRow(0)
        self.assertIs(engine.active, original)
        self._wait_for_preview()
        self.assertTrue(original.processing["invert"])
        self.assertFalse(duplicate.processing["invert"])
        self.assertTrue(duplicate.processing["remove_background"])
        self.assertEqual(duplicate.item.pixmap().toImage().pixelColor(30, 30).red(), 0)
        target = self.root / "processed.lcs"
        before = engine.snapshot(canvas.get_item_geometry)
        self.assertTrue(self.window._save_to(str(target)))
        self.image.unlink()
        with patch.object(QFileDialog, "getOpenFileName", return_value=(str(target), "")):
            self.window.open_project()
        self.assertEqual(engine.snapshot(canvas.get_item_geometry), before)
        self.assertEqual(engine.active.item.pixmap().toImage().pixelColor(0, 0).red(), 0)
        self.window.elements_list.setCurrentRow(1)
        self.assertFalse(panel.invert.isChecked())
        self.assertEqual(panel.min_white_area.value(), 101)
        self.assertEqual(engine.active.item.pixmap().toImage().pixelColor(30, 30).red(), 0)

    def test_pending_preview_cancel_and_bridges_use_processed_mask(self):
        canvas = self.window.canvas
        engine = canvas.image_engine
        panel = self.window.processing_panel
        self.assertTrue(canvas.import_image(str(self.image)))
        panel.brightness.setValue(10)
        self._wait_for_preview()
        self.assertGreaterEqual(engine.preview_bridges(60.0, 2.0), 1)
        self.assertEqual(engine.active.processing["brightness"], 10)
        self.window.refresh_properties()
        panel.min_white_area.setValue(101)
        self._wait_for_preview()
        self.assertEqual(engine.preview_mode, "threshold")
        self.assertEqual(engine.active.bridge_settings, {})
        self.assertEqual(engine.preview_bridges(60.0, 2.0), 0)
        self.window.refresh_properties()
        panel.invert.setChecked(True)
        self.assertTrue(panel.has_pending())
        panel.show_original()
        QTest.qWait(200)
        self._wait_for_preview()
        self.assertEqual(engine.preview_mode, "original")
        self.assertFalse(engine.active.processing["invert"])
        panel.contrast.setValue(30)
        self.assertTrue(panel.has_pending())
        self.window.delete_selected()
        QTest.qWait(200)
        self._wait_for_preview()
        self.assertEqual(engine.records, [])

    def _wait_for_vector(self):
        for _ in range(300):
            if self.window.vector_panel._running is None:
                return
            QTest.qWait(20)
        self.fail("Vector worker timed out")

    def test_vectorization_geometry_bridges_duplicate_and_roundtrip(self):
        canvas = self.window.canvas
        engine = canvas.image_engine
        panel = self.window.vector_panel
        self.assertTrue(canvas.import_image(str(self.image)))
        original = engine.active
        self.window.show_vector_panel()
        self.assertEqual(self.window.right_tabs.currentIndex(), 2)
        self.assertFalse(panel.generate_button.isEnabled())
        self.assertTrue(engine.apply_threshold(128))
        self.assertTrue(canvas.set_selected_geometry(x=-32, y=11, width=120, height=75,
                                                    rotation=33, lock_aspect=False))
        self.window.refresh_properties()
        geometry = canvas.get_item_geometry(original.item)
        self.assertTrue(panel.generate_button.isEnabled())
        panel.generate()
        self.assertTrue(panel.has_pending(original))
        self.assertFalse(self.window._save_to(str(self.root / "vector-pending.lcs")))
        self._wait_for_vector()
        result = original.vector_result
        self.assertIsNotNone(result)
        self.assertEqual((result.outer_count, result.hole_count, result.vertices), (1, 1, 8))
        self.assertEqual(canvas.get_item_geometry(original.item), geometry)
        self.assertFalse(original.item._vector_item.path().isEmpty())
        panel.only_checkbox.setChecked(True)
        self.assertTrue(original.vector_only)
        self.assertEqual(original.item.pixmap().toImage().pixelColor(20, 20).red(), 0)
        self.window.duplicate_selected()
        duplicate = engine.active
        self.assertIsNot(original, duplicate)
        self.assertEqual(duplicate.vector_result, result)
        self.assertTrue(duplicate.vector_only)
        self.assertIsNot(duplicate.item._vector_item, original.item._vector_item)
        self.assertGreaterEqual(engine.preview_bridges(120.0, 3.0), 1)
        self.window.refresh_properties()
        self.assertIsNone(duplicate.vector_result)
        self.assertFalse(duplicate.item._vector_item.isVisible())
        self.assertIs(original.vector_result, result)
        panel.generate()
        self._wait_for_vector()
        self.assertEqual(duplicate.vector_result.hole_count, 0)
        self.assertTrue(original.vector_only)
        target = self.root / "vectors.lcs"
        before = engine.snapshot(canvas.get_item_geometry)
        before_polygons = [record.vector_result.contours for record in engine.records]
        self.assertTrue(self.window._save_to(str(target)))
        self.image.unlink()
        with patch.object(QFileDialog, "getOpenFileName", return_value=(str(target), "")):
            self.window.open_project()
        self.assertEqual(engine.snapshot(canvas.get_item_geometry), before)
        self.assertEqual([record.vector_result.contours for record in engine.records], before_polygons)
        self.window.elements_list.setCurrentRow(0)
        self.assertTrue(panel.only_checkbox.isChecked())
        self.assertTrue(engine.active.item._vector_only)
        self.assertEqual(canvas.get_item_geometry(engine.active.item), geometry)
        # Clear only the selected overlay; committed raster, geometry and other
        # element's vector data must remain unchanged.
        panel.clear()
        self.assertIsNone(engine.active.vector_result)
        self.assertEqual(engine.active.preview_mode, "threshold")
        self.assertEqual(canvas.get_item_geometry(engine.active.item), geometry)
        self.assertIsNotNone(engine.records[1].vector_result)

    def test_vector_worker_stale_and_mask_change_not_applied_to_other_item(self):
        canvas = self.window.canvas
        engine = canvas.image_engine
        panel = self.window.vector_panel
        self.assertTrue(canvas.import_image(str(self.image)))
        first = engine.active
        self.assertTrue(engine.apply_threshold())
        self.window.refresh_properties()
        panel.generate()
        self.assertTrue(panel.has_pending(first))
        # Selection may change while a result is queued; apply to first only.
        self.assertTrue(canvas.import_image(str(self.image)))
        second = engine.active
        self._wait_for_vector()
        self.assertIsNotNone(first.vector_result)
        self.assertIsNone(second.vector_result)
        self.assertTrue(engine.apply_threshold())
        self.window.refresh_properties()
        panel.generate()
        self.assertTrue(panel.has_pending(second))
        # A newer mask is committed before the worker callback is dispatched.
        self.assertTrue(engine.apply_threshold(155))
        self.window.refresh_properties()
        self._wait_for_vector()
        self.assertIsNone(second.vector_result)
        panel.generate()
        self.window.restore_original_image()
        self._wait_for_vector()
        self.assertEqual(second.preview_mode, "original")
        self.assertIsNone(second.vector_result)
        self.assertTrue(engine.apply_threshold())
        self.window.refresh_properties()
        panel.generate()
        self.window.delete_selected()
        self._wait_for_vector()
        self.assertEqual(len(engine.records), 1)
        self.assertIs(engine.records[0], first)
        self.assertIsNotNone(first.vector_result)

    def test_vector_empty_mask_reports_error_and_dirty_state_unchanged(self):
        canvas = self.window.canvas
        engine = canvas.image_engine
        panel = self.window.vector_panel
        self.assertTrue(canvas.import_image(str(self.image)))
        self.assertTrue(engine.apply_threshold(0))
        self.window.refresh_properties()
        self.window.document.set_modified(False)
        panel.generate()
        self._wait_for_vector()
        self.assertIsNone(engine.active.vector_result)
        self.assertIn("Nessuna area nera", panel.status_label.text())
        self.assertFalse(self.window.document.is_modified())

    def _auto_vector(self):
        canvas = self.window.canvas
        engine = canvas.image_engine
        self.assertTrue(canvas.import_image(str(self.image)))
        self.assertTrue(engine.apply_threshold())
        self.window.refresh_properties()
        self.window.vector_panel.generate()
        self._wait_for_vector()
        return engine.active

    def test_manual_editor_dialog_drag_fields_history_and_cancel(self):
        record = self._auto_vector()
        previous = record.vector_result
        dialog = VectorEditorDialog(previous,self.window)
        self.addCleanup(dialog.deleteLater)
        dialog.show()
        self.app.processEvents()
        old = dialog.ring[0]
        view = dialog.view
        start = view.mapFromScene(QPointF(*old))
        # Selecting a node does not move it.
        QTest.mouseClick(view.viewport(),Qt.MouseButton.LeftButton,pos=start)
        self.assertEqual(dialog.edited_result,previous)
        target = view.mapFromScene(QPointF(old[0]-2,old[1]-2))
        QTest.mousePress(view.viewport(),Qt.MouseButton.LeftButton,pos=start)
        QTest.mouseMove(view.viewport(),target,delay=30)
        QTest.mouseRelease(view.viewport(),Qt.MouseButton.LeftButton,pos=target)
        self.app.processEvents()
        self.assertTrue(dialog.edited_result.edited)
        self.assertAlmostEqual(dialog.ring[0][0],old[0]-2,delta=0.3)
        dialog.undo_button.click()
        self.assertEqual(dialog.edited_result,previous)
        dialog.redo_button.click()
        self.assertTrue(dialog.edited_result.edited)
        dialog.insert_button.click()
        self.assertEqual(dialog.edited_result.vertices,previous.vertices+1)
        dialog.x_spin.setValue(20)
        dialog.y_spin.setValue(13)
        dialog.move_button.click()
        self.assertEqual(dialog.ring[1],(20,13))
        dialog.delete_button.click()
        self.assertEqual(dialog.edited_result.vertices,previous.vertices)
        dialog.reject()
        self.assertIs(record.vector_result,previous)

    def test_editor_commit_roundtrip_duplicate_and_raster_protection(self):
        record = self._auto_vector()
        canvas = self.window.canvas
        engine = canvas.image_engine
        panel = self.window.vector_panel
        previous = record.vector_result
        geometry = canvas.get_item_geometry(record.item)
        self.window.document.set_modified(False)
        def cancel(dialog):
            dialog.insert_node()
            return QDialog.DialogCode.Rejected
        with patch.object(VectorEditorDialog,"exec",new=cancel):
            panel.open_editor()
        self.assertIs(record.vector_result,previous)
        self.assertFalse(self.window.document.is_modified())
        def apply(dialog):
            dialog.insert_node()
            dialog.x_spin.setValue(30)
            dialog.y_spin.setValue(10)
            dialog.move_from_fields()
            return QDialog.DialogCode.Accepted
        with patch.object(VectorEditorDialog,"exec",new=apply):
            panel.open_editor()
        self.assertTrue(record.vector_result.edited)
        self.assertEqual(record.vector_result.contours[0][1],(30,10))
        self.assertEqual(canvas.get_item_geometry(record.item),geometry)
        self.assertTrue(self.window.document.is_modified())
        edited = record.vector_result
        self.assertFalse(self.window.processing_panel.controls.isEnabled())
        self.window.restore_original_image()
        self.assertIs(record.vector_result,edited)
        with patch.object(QMessageBox,"question",return_value=QMessageBox.StandardButton.No):
            panel.clear()
            panel.generate()
        self.assertIs(record.vector_result,edited)
        self.window.duplicate_selected()
        duplicate = engine.active
        self.assertEqual(duplicate.vector_result,edited)
        self.assertIsNot(duplicate.item._vector_item,record.item._vector_item)
        target = self.root / "manual.lcs"
        before = engine.snapshot(canvas.get_item_geometry)
        self.assertTrue(self.window._save_to(str(target)))
        self.image.unlink()
        with patch.object(QFileDialog,"getOpenFileName",return_value=(str(target),"")):
            self.window.open_project()
        self.assertEqual(engine.snapshot(canvas.get_item_geometry),before)
        self.assertEqual(engine.active.vector_result,edited)
        self.assertFalse(self.window.processing_panel.controls.isEnabled())
        with patch.object(QMessageBox,"question",return_value=QMessageBox.StandardButton.Yes):
            panel.generate()
        self._wait_for_vector()
        self.assertFalse(engine.active.vector_result.edited)
        self.assertTrue(self.window.processing_panel.controls.isEnabled())
        self.assertEqual(engine.records[0].vector_result,edited)

    def test_invalid_manual_data_cannot_replace_open_project(self):
        import json
        record=self._auto_vector()
        engine=self.window.canvas.image_engine
        target=self.root / "valid.lcs"
        self.assertTrue(self.window._save_to(str(target)))
        valid=self.window.project
        snapshot=engine.snapshot(self.window.canvas.get_item_geometry)
        data=json.loads(target.read_text())
        data["project"]["elements"][0]["stencil_preview"]["vector"]["algorithm"]=2
        data["project"]["elements"][0]["stencil_preview"]["vector"]["edited_contours"]=[[[0,0],[20,20],[0,20],[20,0]]]
        bad=self.root / "invalid.lcs"
        bad.write_text(json.dumps(data))
        with patch.object(QFileDialog,"getOpenFileName",return_value=(str(bad),"")),patch.object(QMessageBox,"warning") as warn:
            self.window.open_project()
        self.assertTrue(warn.called)
        self.assertIs(self.window.project,valid)
        self.assertEqual(engine.snapshot(self.window.canvas.get_item_geometry),snapshot)

    def test_bridge_editor_graphical_draw_move_width_and_undo(self):
        canvas=self.window.canvas
        engine=canvas.image_engine
        self.assertTrue(canvas.import_image(str(self.image)))
        record=engine.active
        raw,w,h=engine.advanced_bridge_source(record)
        dialog=BridgeEditorDialog(raw,w,h,60.0,120.0,parent=self.window)
        self.addCleanup(dialog.deleteLater)
        dialog.show()
        self.app.processEvents()
        self.assertEqual(dialog.session.info.islands,1)
        dialog.mode.setCurrentIndex(1)
        dialog.width_spin.setValue(3.0) # 2 mm / pixel across a horizontal strip -> 2 pixels
        view=dialog.view
        start=view.mapFromScene(QPointF(0.5,30.5))
        end=view.mapFromScene(QPointF(30.5,30.5))
        QTest.mouseClick(view.viewport(),Qt.MouseButton.LeftButton,pos=start)
        QTest.mouseClick(view.viewport(),Qt.MouseButton.LeftButton,pos=end)
        self.assertEqual(len(dialog.bridges),1)
        self.assertEqual(dialog.bridges[0],Bridge(0,30,30,30,2))
        self.assertEqual(dialog.session.info.islands,0)
        self.assertAlmostEqual(dialog.width_spin.value(),4.0)
        dialog.mode.setCurrentIndex(0)
        first=view.mapFromScene(QPointF(20.5,30.5))
        second=view.mapFromScene(QPointF(20.5,31.5))
        QTest.mousePress(view.viewport(),Qt.MouseButton.LeftButton,pos=first)
        QTest.mouseMove(view.viewport(),second,delay=30)
        QTest.mouseRelease(view.viewport(),Qt.MouseButton.LeftButton,pos=second)
        self.assertEqual(dialog.bridges[0],Bridge(0,31,30,31,2))
        dialog.width_spin.setValue(6.0)
        dialog.change_button.click()
        self.assertEqual(dialog.bridges[0].width_px,3)
        dialog.undo_button.click()
        self.assertEqual(dialog.bridges[0].width_px,2)
        dialog.redo_button.click()
        self.assertEqual(dialog.bridges[0].width_px,3)
        dialog.remove_button.click()
        self.assertFalse(dialog.bridges)
        self.assertEqual(dialog.session.info.islands,1)
        dialog.undo_button.click()
        self.assertEqual(dialog.session.info.islands,0)
        dialog.reject()
        self.assertEqual(record.preview_mode,"original")
        self.assertEqual(record.bridge_settings,{})

    def test_advanced_bridge_commit_vector_roundtrip_duplicate_and_resize(self):
        canvas=self.window.canvas
        engine=canvas.image_engine
        self.assertTrue(canvas.import_image(str(self.image)))
        self.assertTrue(canvas.set_selected_geometry(x=10,y=20,width=60,height=120,rotation=15,lock_aspect=False))
        record=engine.active
        geometry=canvas.get_item_geometry(record.item)
        self.window.document.set_modified(False)
        def cancel(dialog):
            dialog.session.add(Bridge(0,30,30,30,2))
            return QDialog.DialogCode.Rejected
        with patch.object(BridgeEditorDialog,"exec",new=cancel):
            self.window.open_bridge_editor()
        self.assertFalse(self.window.document.is_modified())
        self.assertEqual(record.preview_mode,"original")
        def apply(dialog):
            dialog.session.add(Bridge(0,30,30,30,2))
            return QDialog.DialogCode.Accepted
        with patch.object(BridgeEditorDialog,"exec",new=apply):
            self.window.open_bridge_editor()
        self.assertTrue(self.window.document.is_modified())
        self.assertEqual(record.bridge_settings["algorithm"],2)
        self.assertEqual(canvas.get_item_geometry(record.item),geometry)
        mask,w,h=engine.mask_pixels(record)
        self.assertEqual(connectivity(mask,w,h).islands,0)
        self.assertFalse(self.window.processing_panel.controls.isEnabled())
        self.window.restore_original_image()
        self.assertEqual(record.preview_mode,"bridges")
        panel=self.window.vector_panel
        panel.generate()
        self._wait_for_vector()
        self.assertEqual(record.vector_result.hole_count,0)
        self.window.duplicate_selected()
        duplicate=engine.active
        self.assertEqual(duplicate.bridge_settings,record.bridge_settings)
        self.assertIsNot(duplicate.bridge_settings["bridges"],record.bridge_settings["bridges"])
        self.assertTrue(canvas.set_selected_geometry(width=120,height=240,lock_aspect=False))
        # Resize scales the existing strips; it never redraws a different mask.
        self.assertEqual(engine.mask_pixels(duplicate)[0],mask)
        def replace(dialog):
            self.assertAlmostEqual(dialog.sy,4)
            self.assertAlmostEqual(dialog._effective_width(dialog.bridges[0]),8)
            dialog.session.change(0,Bridge(0,31,30,31,2))
            return QDialog.DialogCode.Accepted
        with patch.object(BridgeEditorDialog,"exec",new=replace):
            self.window.open_bridge_editor()
        self.assertIsNone(duplicate.vector_result)
        self.assertNotEqual(record.bridge_settings,duplicate.bridge_settings)
        snapshot=engine.snapshot(canvas.get_item_geometry)
        pixels=[engine.mask_pixels(r)[0] for r in engine.records]
        target=self.root / "advanced-bridges.lcs"
        self.assertTrue(self.window._save_to(str(target)))
        self.image.unlink()
        with patch.object(QFileDialog,"getOpenFileName",return_value=(str(target),"")):
            self.window.open_project()
        self.assertEqual(engine.snapshot(canvas.get_item_geometry),snapshot)
        self.assertEqual([engine.mask_pixels(r)[0] for r in engine.records],pixels)
        self.assertIsNotNone(engine.records[0].vector_result)
        def clear(dialog):
            dialog.session.clear()
            return QDialog.DialogCode.Accepted
        with patch.object(BridgeEditorDialog,"exec",new=clear):
            self.window.open_bridge_editor()
        self.assertTrue(self.window.processing_panel.controls.isEnabled())
        self.assertFalse(engine.active.bridge_settings["bridges"])

    def test_invalid_advanced_bridge_file_does_not_replace_project(self):
        import json
        canvas=self.window.canvas
        engine=canvas.image_engine
        self.assertTrue(canvas.import_image(str(self.image)))
        record=engine.active
        self.assertTrue(engine.commit_advanced_bridges(record,(Bridge(0,30,30,30,1),),record.raster_revision))
        target=self.root / "good-bridges.lcs"
        self.assertTrue(self.window._save_to(str(target)))
        active=self.window.project
        snapshot=engine.snapshot(canvas.get_item_geometry)
        data=json.loads(target.read_text())
        data["project"]["elements"][0]["stencil_preview"]["bridge"]["bridges"][0]["width_px"]=100000
        bad=self.root / "bad-bridges.lcs"
        bad.write_text(json.dumps(data))
        with patch.object(QFileDialog,"getOpenFileName",return_value=(str(bad),"")),patch.object(QMessageBox,"warning") as warn:
            self.window.open_project()
        self.assertTrue(warn.called)
        self.assertIs(self.window.project,active)
        self.assertEqual(engine.snapshot(canvas.get_item_geometry),snapshot)

    def test_layer_controls_order_visibility_and_locked_canvas_drag(self):
        canvas=self.window.canvas
        engine=canvas.image_engine
        self.assertTrue(canvas.import_image(str(self.image)))
        original=engine.active
        self.assertEqual(original.layer.name,"island.png")
        with patch("PySide6.QtWidgets.QInputDialog.getText",return_value=("Logo principale",True)):
            self.window.rename_layer_button.click()
        self.assertEqual(original.layer.name,"Logo principale")
        self.window.duplicate_selected()
        second=engine.active
        self.assertEqual(second.layer.name,"Logo principale (copia)")
        self.assertTrue(canvas.import_image(str(self.image)))
        third=engine.active
        self.assertEqual([r.item.zValue() for r in engine.records],[1,2,3])
        self.window.bottom_layer_button.click()
        self.assertEqual([r.id for r in engine.records],[third.id,original.id,second.id])
        self.assertIs(engine.active,third)
        self.window.forward_layer_button.click()
        self.assertEqual([r.id for r in engine.records],[original.id,third.id,second.id])
        self.window.top_layer_button.click()
        self.assertEqual([r.id for r in engine.records],[original.id,second.id,third.id])
        self.assertEqual(self.window.elements_list.currentRow(),2)
        self.window.visibility_button.click()
        self.assertFalse(third.layer.visible)
        self.assertFalse(third.item.isVisible())
        self.assertIs(engine.active,third)
        self.assertIsNone(canvas.selected_item())
        self.assertIsNone(canvas.selection_overlay)
        self.assertFalse(self.window.cad_properties.isEnabled())
        self.assertEqual(self.window.visibility_button.text(),"Mostra")
        self.assertFalse(canvas.delete_selected())
        self.assertFalse(engine.remove(third.item))
        self.assertFalse(engine.apply_threshold())
        self.window.visibility_button.click()
        self.assertTrue(third.item.isVisible())
        self.assertIs(engine.active,third)
        self.assertIsNotNone(canvas.selection_overlay)
        self.window.lock_layer_button.click()
        self.assertTrue(third.layer.locked)
        self.assertIsNone(canvas.selection_overlay)
        self.assertFalse(canvas.set_selected_geometry(x=100))
        self.assertFalse(canvas.center_selected())
        self.assertFalse(canvas.duplicate_selected())
        self.assertFalse(canvas.fit_selected_to_material())
        self.assertFalse(engine.restore_original())
        self.assertFalse(self.window.processing_panel.controls.isEnabled())
        self.assertFalse(self.window.vector_panel.generate_button.isEnabled())
        self.assertFalse(self.window.bridge_editor_button.isEnabled())
        # Mouse movement cannot translate a locked artwork.
        geometry=canvas.get_item_geometry(third.item)
        self.window.show()
        self.app.processEvents()
        canvas.fit_material()
        start=canvas.mapFromScene(third.item.mapToScene(QPointF(30,30)))
        end=canvas.mapFromScene(third.item.mapToScene(QPointF(50,50)))
        QTest.mousePress(canvas.viewport(),Qt.MouseButton.LeftButton,pos=start)
        QTest.mouseMove(canvas.viewport(),end,delay=30)
        QTest.mouseRelease(canvas.viewport(),Qt.MouseButton.LeftButton,pos=end)
        self.assertEqual(canvas.get_item_geometry(third.item),geometry)
        canvas.select_item(third.item)
        self.window.lock_layer_button.click()
        self.assertFalse(third.layer.locked)
        self.assertTrue(canvas.set_selected_geometry(x=100))

    def test_layer_roundtrip_hidden_selected_vector_and_shared_asset(self):
        canvas=self.window.canvas
        engine=canvas.image_engine
        record=self._auto_vector()
        self.window.vector_panel.only_checkbox.setChecked(True)
        self.assertTrue(canvas.change_active_layer(name="Stencil A",locked=True,visible=False))
        self.assertIs(engine.active,record)
        self.assertTrue(canvas.import_image(str(self.image)))
        second=engine.active
        self.assertTrue(canvas.change_active_layer(name="Sfondo"))
        self.window.elements_list.setCurrentRow(0)
        self.assertIs(engine.active,record)
        self.assertTrue(canvas.reorder_active_layer(1))
        self.assertEqual([r.layer.name for r in engine.records],["Sfondo","Stencil A"])
        self.assertFalse(record.editable)
        snapshot=engine.snapshot(canvas.get_item_geometry)
        target=self.root / "layers.lcs"
        self.assertTrue(self.window._save_to(str(target)))
        self.image.unlink()
        with patch.object(QFileDialog,"getOpenFileName",return_value=(str(target),"")):
            self.window.open_project()
        self.assertEqual(engine.snapshot(canvas.get_item_geometry),snapshot)
        self.assertEqual(len(self.window.project.assets),1)
        self.assertEqual(engine.active.layer.name,"Stencil A")
        self.assertFalse(engine.active.layer.visible)
        self.assertTrue(engine.active.layer.locked)
        self.assertIsNone(canvas.selected_item())
        self.assertEqual(self.window.elements_list.currentRow(),1)
        self.assertIsNotNone(engine.active.vector_result)
        self.assertTrue(engine.active.vector_only)
        self.assertFalse(engine.clear_vector(engine.active))
        self.window.visibility_button.click()
        self.assertTrue(engine.active.item.isVisible())
        self.assertTrue(engine.active.item._vector_item.isVisible())
        self.assertTrue(engine.active.item._vector_only)
        self.assertIsNone(canvas.selection_overlay)
        self.window.lock_layer_button.click()
        self.assertTrue(engine.active.editable)
        self.assertIsNotNone(canvas.selection_overlay)

    def test_layer_pending_jobs_and_old_document_defaults(self):
        import json
        canvas=self.window.canvas
        engine=canvas.image_engine
        record=self._auto_vector()
        panel=self.window.processing_panel
        threshold=record.threshold
        panel.threshold.setValue(170)
        self.assertTrue(panel.has_pending(record))
        self.window.lock_layer_button.click()
        self.assertFalse(record.layer.locked) # wait until worker commits
        # A low-level state change also invalidates a queued request, even
        # if the same layer is unlocked again before its callback runs.
        canvas.change_active_layer(locked=True)
        canvas.change_active_layer(locked=False)
        self._wait_for_preview()
        self.assertEqual(record.threshold,threshold)
        # Reordering/renaming while a vector job is running is safe.
        self.window.vector_panel.generate()
        self.assertTrue(self.window.vector_panel.has_pending(record))
        self.window.visibility_button.click()
        self.assertTrue(record.layer.visible)
        canvas.change_active_layer(name="Rinominato")
        self._wait_for_vector()
        self.assertEqual(record.layer.name,"Rinominato")
        self.assertIsNotNone(record.vector_result)
        target=self.root / "layers-current.lcs"
        self.assertTrue(self.window._save_to(str(target)))
        data=json.loads(target.read_text())
        data["project"]["elements"][0].pop("layer")
        old=self.root / "old-layer.lcs"
        old.write_text(json.dumps(data))
        with patch.object(QFileDialog,"getOpenFileName",return_value=(str(old),"")):
            self.window.open_project()
        self.assertEqual(engine.active.layer.name,"island.png")
        self.assertTrue(engine.active.editable)
        self.assertIsNotNone(engine.active.vector_result)

    def test_export_scene_transforms_and_visibility(self):
        from engine.export_engine import collect_design
        from core.vector_export import SVG_NS
        import xml.etree.ElementTree as ET
        canvas=self.window.canvas
        engine=canvas.image_engine
        first=self._auto_vector()
        self.assertTrue(canvas.set_selected_geometry(x=-55,y=20,width=120,height=120,
                                                     rotation=90,lock_aspect=False))
        self.assertTrue(canvas.change_active_layer(name="Taglio & logo",locked=True))
        second=self._auto_vector()
        self.assertTrue(canvas.set_selected_geometry(x=10,y=-70,width=40,height=70,
                                                     rotation=30,lock_aspect=False))
        self.assertTrue(canvas.change_active_layer(name="Secondo"))
        self.assertTrue(canvas.reorder_active_layer(0))
        self.assertTrue(canvas.import_image(str(self.image)))
        self.assertTrue(canvas.change_active_layer(name="Sfondo raster",visible=False))
        saved=engine.snapshot(canvas.get_item_geometry)
        modified=self.window.project.modified
        design=collect_design(canvas)
        self.assertEqual([l.name for l in design.layers],["Secondo","Taglio & logo"])
        self.assertEqual((design.width,design.height),(300,300))
        for layer,record in zip(design.layers,[second,first]):
            for actual,local in zip(layer.contours,record.vector_result.contours):
                for (x,y),(px,py) in zip(actual,local):
                    mapped=record.item.mapToScene(QPointF(px,py))
                    self.assertAlmostEqual(x,mapped.x()+150,places=7)
                    self.assertAlmostEqual(y,mapped.y()+150,places=7)
        # 90-degree rotation around local center (30,30), scale 2, position -55,20.
        expected=tuple((215-2*y,170+2*x) for x,y in first.vector_result.contours[0])
        self.assertEqual(design.layers[1].contours[0],expected)
        canvas.fit_material()
        self.assertEqual(collect_design(canvas),design)
        target=self.root/"output"
        with patch.object(PreflightDialog,"exec",new=lambda d:self._approve_generic_preflight(d)),patch.object(
                QFileDialog,"getSaveFileName",return_value=(str(target),"")):
            self.window.export_svg_action.trigger()
            self.window.export_dxf_action.trigger()
        svg=ET.parse(target.with_suffix(".svg")).getroot()
        self.assertEqual(len(svg.findall(f".//{{{SVG_NS}}}path")),design.contour_count)
        self.assertTrue(target.with_suffix(".dxf").exists())
        self.assertEqual(engine.snapshot(canvas.get_item_geometry),saved)
        self.assertEqual(self.window.project.modified,modified)

    def test_export_block_missing_pending_outside_and_cancel(self):
        canvas=self.window.canvas
        engine=canvas.image_engine
        path=self.root/"invalid.svg"
        with patch.object(QMessageBox,"warning") as warn,patch.object(
                QFileDialog,"getSaveFileName",return_value=(str(path),"")) as dialog:
            self.assertFalse(self.window.export_svg())
            self.assertTrue(warn.called)
            self.assertFalse(dialog.called)
            self.assertTrue(canvas.import_image(str(self.image)))
            self.assertFalse(self.window.export_svg())
            self.assertIn("Vettorizza",warn.call_args.args[-1])
            self.assertTrue(engine.apply_threshold())
            self.window.refresh_properties()
            self.window.vector_panel.generate()
            with patch.object(QMessageBox,"information") as info:
                self.assertFalse(self.window.export_svg())
                self.assertTrue(info.called)
            self._wait_for_vector()
            self.assertTrue(canvas.set_selected_geometry(x=999))
            self.assertFalse(self.window.export_svg())
            self.assertIn("esce dal materiale",warn.call_args.args[-1])
            self.assertFalse(dialog.called)
            self.assertFalse(path.exists())
        self.assertTrue(canvas.center_selected())
        with patch.object(PreflightDialog,"exec",new=lambda d:self._approve_generic_preflight(d)),patch.object(QFileDialog,"getSaveFileName",return_value=("","")):
            self.assertFalse(self.window.export_svg())
        self.assertFalse(path.exists())

    def test_export_advanced_bridges_and_edited_vector_roundtrip(self):
        from engine.export_engine import collect_design
        from core.vector_editing import validate_edited
        canvas=self.window.canvas
        engine=canvas.image_engine
        self.assertTrue(canvas.import_image(str(self.image)))
        record=engine.active
        self.assertTrue(engine.commit_advanced_bridges(record,(Bridge(0,30,30,30,3),),
                                                       record.raster_revision))
        self.window.refresh_properties()
        self.window.vector_panel.generate()
        self._wait_for_vector()
        original=record.vector_result
        self.assertEqual(original.hole_count,0)
        edited=validate_edited(tuple(tuple((x+1,y) for x,y in ring)
                                    for ring in original.contours),original.width,original.height)
        self.assertTrue(engine.commit_vector_edit(record,edited,record.raster_revision,original))
        self.assertTrue(canvas.change_active_layer(name="Ponticello",locked=True))
        before=collect_design(canvas)
        # Export uses the manual, translated contours, not a fresh trace.
        self.assertEqual(before.layers[0].contours[0],
                         tuple((x+120,y+120) for x,y in edited.contours[0]))
        target=self.root/"export-roundtrip.lcs"
        self.assertTrue(self.window._save_to(str(target)))
        self.image.unlink()
        with patch.object(QFileDialog,"getOpenFileName",return_value=(str(target),"")):
            self.window.open_project()
        self.assertEqual(collect_design(canvas),before)

    def test_physical_cad_dimensions_keep_legacy_scene_geometry(self):
        canvas=self.window.canvas
        engine=canvas.image_engine
        self.assertTrue(canvas.import_image(str(self.image)))
        record=engine.active
        self.assertEqual(canvas.get_selected_geometry()["width"],60)
        self.assertEqual(canvas.get_selected_geometry()["height"],60)
        self.assertTrue(canvas.set_selected_geometry(width=120,height=90,lock_aspect=False))
        self.assertEqual(canvas.get_selected_geometry()["width"],120)
        self.assertEqual(canvas.get_selected_geometry()["height"],90)
        # Serialization remains compatible with 0.9.6 and its padded bounds.
        stored=canvas.get_item_geometry(record.item)
        self.assertAlmostEqual(stored["width"],record.item.boundingRect().width()*2)
        self.assertAlmostEqual(stored["height"],record.item.boundingRect().height()*1.5)
        scene_matrix=record.item.sceneTransform()
        target=self.root/"physical.lcs"
        self.assertTrue(self.window._save_to(str(target)))
        with patch.object(QFileDialog,"getOpenFileName",return_value=(str(target),"")):
            self.window.open_project()
        self.assertEqual(engine.active.item.sceneTransform(),scene_matrix)
        self.assertEqual(canvas.get_selected_geometry()["width"],120)
        self.assertEqual(canvas.get_selected_geometry()["height"],90)

    def test_group_dialog_batch_controls_and_translation(self):
        from ui.dialogs.group_dialog import GroupDialog
        canvas=self.window.canvas
        engine=canvas.image_engine
        for name in ("Logo","Sfondo","Testo"):
            self.assertTrue(canvas.import_image(str(self.image)))
            self.assertTrue(canvas.change_active_layer(name=name))
        a,b,c=engine.records
        canvas.select_item(c.item)
        self.assertTrue(canvas.set_selected_geometry(x=55,y=20))
        def configure(dialog):
            dialog.name.setText("Marchio")
            dialog.members.item(0).setCheckState(Qt.CheckState.Checked)
            return QDialog.DialogCode.Accepted
        with patch.object(GroupDialog,"exec",new=configure):
            self.window.group_button.click()
        self.assertEqual([r.layer.group for r in engine.records],["Marchio","","Marchio"])
        self.assertEqual(self.window.group_label.text(),"Marchio (2 livelli)")
        self.assertTrue(self.window.group_actions_button.isEnabled())
        relative=c.item.pos()-a.item.pos()
        before_b=b.item.pos()
        self.assertTrue(canvas.translate_group(10,15))
        self.assertEqual(c.item.pos()-a.item.pos(),relative)
        self.assertEqual(b.item.pos(),before_b)
        self.assertTrue(canvas.center_group())
        rect=a.item.mapRectToScene(a.item.artwork_rect()).united(c.item.mapRectToScene(c.item.artwork_rect()))
        self.assertAlmostEqual(rect.center().x(),0)
        self.assertAlmostEqual(rect.center().y(),0)
        self.assertTrue(canvas.order_active_group(False))
        self.assertEqual([r.id for r in engine.records],[a.id,c.id,b.id])
        self.assertTrue(canvas.order_active_group(True))
        self.assertEqual([r.id for r in engine.records],[b.id,a.id,c.id])
        self.assertTrue(self.window.change_group_state(locked=True))
        self.assertFalse(a.editable)
        self.assertFalse(c.editable)
        self.assertTrue(b.editable)
        self.assertFalse(self.window.operation_combo.isEnabled())
        with self.assertRaises(ValueError):
            canvas.translate_group(1,1)
        self.assertTrue(self.window.change_group_state(visible=False))
        self.assertFalse(a.item.isVisible())
        self.assertFalse(c.item.isVisible())
        self.assertIs(engine.active,c)
        self.assertTrue(self.window.change_group_state(visible=True))
        self.assertTrue(self.window.change_group_state(locked=False))
        self.assertTrue(a.editable)
        self.assertTrue(c.editable)
        def rename(dialog):
            dialog.name.setText("Nuovo nome")
            return QDialog.DialogCode.Accepted
        with patch.object(GroupDialog,"exec",new=rename):
            self.window.group_button.click()
        self.assertEqual([r.layer.group for r in engine.records],["","Nuovo nome","Nuovo nome"])
        self.assertTrue(self.window.dissolve_group())
        self.assertEqual([r.layer.group for r in engine.records],["","",""])
        self.assertEqual(len(engine.records),3)

    def test_group_state_waits_for_pending_member(self):
        canvas=self.window.canvas
        engine=canvas.image_engine
        a=self._auto_vector()
        b=self._auto_vector()
        self.assertTrue(canvas.configure_group("","G",{a.id,b.id}))
        canvas.select_item(a.item)
        self.window.processing_panel.threshold.setValue(170)
        self.assertTrue(self.window.processing_panel.has_pending(a))
        canvas.select_item(b.item)
        self.assertFalse(self.window.change_group_state(locked=True))
        self.assertFalse(a.layer.locked)
        self.assertFalse(b.layer.locked)
        self._wait_for_preview()
        self.assertTrue(self.window.change_group_state(locked=True))

    def test_operations_reference_exclusion_colors_and_lcs_roundtrip(self):
        from engine.export_engine import collect_design
        from core.vector_export import SVG_NS
        import xml.etree.ElementTree as ET
        canvas=self.window.canvas
        engine=canvas.image_engine
        cut=self._auto_vector()
        self.assertTrue(canvas.change_active_layer(name="Taglio"))
        engraving=self._auto_vector()
        self.window.operation_combo.setCurrentIndex(self.window.operation_combo.findData("engrave"))
        self.assertEqual(engraving.layer.operation,"engrave")
        self.assertEqual(engraving.item._vector_item.pen().color().name(),"#0000ff")
        self.assertTrue(canvas.set_selected_geometry(x=100,y=60))
        self.assertTrue(canvas.duplicate_selected())
        clone=engine.active
        self.assertEqual(clone.layer.operation,"engrave")
        self.assertTrue(canvas.delete_selected())
        self.assertTrue(canvas.import_image(str(self.image)))
        reference=engine.active
        self.window.operation_combo.setCurrentIndex(self.window.operation_combo.findData("reference"))
        self.assertEqual(reference.layer.operation,"reference")
        self.assertIsNone(reference.vector_result)
        self.assertTrue(canvas.configure_group("","Progetto",{cut.id,engraving.id,reference.id}))
        self.assertTrue(canvas.change_active_layer(locked=True))
        before=collect_design(canvas)
        self.assertEqual([l.operation for l in before.layers],["cut","engrave"])
        self.assertEqual([l.group for l in before.layers],["Progetto","Progetto"])
        target=self.root/"roles.svg"
        with patch.object(PreflightDialog,"exec",new=lambda d:self._approve_generic_preflight(d)),patch.object(
                QFileDialog,"getSaveFileName",return_value=(str(target),"")):
            self.assertTrue(self.window.export_svg())
        root=ET.parse(target).getroot()
        self.assertEqual([g.attrib["stroke"] for g in root.findall(f"{{{SVG_NS}}}g")],["#ff0000","#0000ff"])
        snapshot=engine.snapshot(canvas.get_item_geometry)
        saved=self.root/"roles.lcs"
        self.assertTrue(self.window._save_to(str(saved)))
        self.image.unlink()
        with patch.object(QFileDialog,"getOpenFileName",return_value=(str(saved),"")):
            self.window.open_project()
        self.assertEqual(engine.snapshot(canvas.get_item_geometry),snapshot)
        self.assertEqual(collect_design(canvas),before)
        self.assertEqual([r.layer.operation for r in engine.records],["cut","engrave","reference"])
        self.assertEqual(engine.records[1].item._vector_item.pen().color().name(),"#0000ff")
        self.assertTrue(engine.active.layer.locked)
        self.assertFalse(self.window.operation_combo.isEnabled())

    def test_kerf_preview_export_persistence_and_no_mutation(self):
        from ui.dialogs.kerf_dialog import KerfDialog
        from engine.export_engine import collect_design
        from core.kerf import compensate_design
        from core.vector_export import SVG_NS
        import xml.etree.ElementTree as ET
        canvas=self.window.canvas
        engine=canvas.image_engine
        record=self._auto_vector()
        self.assertTrue(canvas.set_selected_geometry(width=120,height=90,rotation=90,lock_aspect=False))
        original=collect_design(canvas)
        saved=engine.snapshot(canvas.get_item_geometry)
        def preview(dialog):
            dialog.kerf.setValue(.5)
            self.assertFalse(dialog.apply_button.isEnabled())
            self.assertTrue(dialog.calculate_preview())
            self.assertTrue(dialog.apply_button.isEnabled())
            self.assertEqual(dialog.preview,compensate_design(original,.5))
            dialog.accept()
            return dialog.result()
        with patch.object(KerfDialog,"exec",new=preview):
            self.assertTrue(self.window.edit_kerf())
        self.assertEqual(self.window.project.kerf_mm,.5)
        self.assertTrue(self.window.project.modified)
        self.assertEqual(engine.snapshot(canvas.get_item_geometry),saved)
        target=self.root/"compensated.svg"
        def verify_kerf(dialog):
            result = self._approve_generic_preflight(dialog)
            self.assertIn("Kerf già applicato",dialog.report.toPlainText())
            return result
        with patch.object(PreflightDialog,"exec",new=verify_kerf),patch.object(
                QFileDialog,"getSaveFileName",return_value=(str(target),"")):
            self.assertTrue(self.window.export_svg())
        root=ET.parse(target).getroot()
        self.assertEqual(root.attrib["data-kerf-mm"],"0.5")
        self.assertTrue(root.findall(f".//{{{SVG_NS}}}path"))
        self.assertEqual(engine.snapshot(canvas.get_item_geometry),saved)
        self.assertEqual(collect_design(canvas),original)
        target=self.root/"kerf.lcs"
        self.assertTrue(self.window._save_to(str(target)))
        self.image.unlink()
        with patch.object(QFileDialog,"getOpenFileName",return_value=(str(target),"")):
            self.window.open_project()
        self.assertEqual(self.window.project.kerf_mm,.5)
        self.assertEqual(collect_design(canvas),original)
        self.assertEqual(engine.snapshot(canvas.get_item_geometry),saved)

    def test_kerf_invalid_preview_cancel_and_export_block(self):
        from ui.dialogs.kerf_dialog import KerfDialog
        from engine.export_engine import collect_design
        record=self._auto_vector()
        canvas=self.window.canvas
        self.assertTrue(canvas.set_selected_geometry(width=3,height=3))
        dialog=KerfDialog(collect_design(canvas),0,parent=self.window)
        self.addCleanup(dialog.deleteLater)
        dialog.kerf.setValue(5)
        self.assertFalse(dialog.calculate_preview())
        self.assertFalse(dialog.apply_button.isEnabled())
        self.assertIn("kerf",dialog.status.text())
        dialog.accept()
        self.assertNotEqual(dialog.result(),QDialog.DialogCode.Accepted)
        self.window.project.kerf_mm=5 # from a prior valid design; current scale makes it invalid.
        target=self.root/"must-not-overwrite.svg"
        target.write_bytes(b"prior")
        with patch.object(QMessageBox,"warning") as warn,patch.object(
                QFileDialog,"getSaveFileName",return_value=(str(target),"")) as save:
            self.assertFalse(self.window.export_svg())
            self.assertTrue(warn.called)
            self.assertFalse(save.called)
        self.assertEqual(target.read_bytes(),b"prior")
        def disable(dialog):
            dialog.kerf.setValue(0)
            dialog.accept()
            return dialog.result()
        with patch.object(KerfDialog,"exec",new=disable):
            self.assertTrue(self.window.edit_kerf())
        self.assertEqual(self.window.project.kerf_mm,0)
