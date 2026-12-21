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
