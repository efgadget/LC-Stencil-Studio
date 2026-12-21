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
    from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox
except ImportError as exc:
    raise unittest.SkipTest(f"PySide6 unavailable: {exc}")

from core.material import Material
from core.project import Project
from ui.windows.main_window import MainWindow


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
        center = engine.image_item.sceneBoundingRect().center()
        self.assertAlmostEqual(real.width(), 300)
        self.assertAlmostEqual(real.height(), 300)
        self.assertAlmostEqual(center.x(), real.center().x(), places=6)
        self.assertAlmostEqual(center.y(), real.center().y(), places=6)
        self.assertTrue(canvas.fit_selected_to_material())
        rect = engine.image_item.sceneBoundingRect()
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
