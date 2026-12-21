"""Regression tests for the LCS document format (no Qt dependency)."""
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import unittest

SRC = Path(__file__).resolve().parents[1] / "src"
sys.path.insert(0, str(SRC))
from core.material import Material
from core.project import Project

# The legacy engine package imports the Qt image engine eagerly.
spec = importlib.util.spec_from_file_location("document_engine_standalone", SRC / "engine/document_engine.py")
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
DocumentEngine = module.DocumentEngine


class DocumentTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.engine = DocumentEngine()
        self.project = Project("Test", Material("Mylar", 300, 300, 0.19))
        self.engine.set_project(self.project)
        self.geometry = {"x": 12, "y": -3, "width": 100, "height": 50, "rotation": 32}
        self.preview = {"mode": "bridges", "threshold": 110,
                        "bridge": {"image_width_mm": 100.0,
                                   "bridge_width_mm": 1.5, "orientation": "horizontal"}}

    def test_roundtrip_geometry_and_preview(self):
        path = self.root / "sample"
        self.assertTrue(self.engine.save_project(path, "source.png", self.geometry, self.preview))
        actual = path.with_suffix(".lcs")
        self.assertEqual(self.project.file_path, str(actual))
        loaded = self.engine.load_project(actual)
        self.assertEqual(loaded.image_path, "source.png")
        self.assertEqual(loaded.image_geometry, self.geometry)
        self.assertEqual(loaded.stencil_preview, self.preview)
        self.assertFalse(loaded.modified)

    def test_legacy_08_without_preview_field(self):
        path = self.root / "legacy.lcs"
        self.assertTrue(self.engine.save_project(path, "source.png", self.geometry))
        data = json.loads(path.read_text())
        data["project"].pop("stencil_preview")
        path.write_text(json.dumps(data))
        loaded = self.engine.load_project(path)
        self.assertEqual(loaded.stencil_preview, {})
        self.assertEqual(loaded.image_geometry, self.geometry)

    def test_deleted_image_clears_all_processing(self):
        path = self.root / "deleted.lcs"
        self.assertTrue(self.engine.save_project(path, "source.png", self.geometry, self.preview))
        self.assertTrue(self.engine.save_project(path, ""))
        result = self.engine.load_project(path)
        self.assertEqual(result.image_path, "")
        self.assertEqual(result.image_geometry, {})
        self.assertEqual(result.stencil_preview, {})

    def test_save_failure_does_not_change_open_project(self):
        path = self.root / "good.lcs"
        self.assertTrue(self.engine.save_project(path, "source.png", self.geometry, self.preview))
        old = path.read_bytes()
        self.project.modified = True
        self.assertFalse(self.engine.save_project(self.root / "missing" / "bad.lcs"))
        self.assertEqual(self.project.file_path, str(path))
        self.assertTrue(self.project.modified)
        self.assertEqual(path.read_bytes(), old)

    def test_unsupported_version_rejected(self):
        path = self.root / "future.lcs"
        self.assertTrue(self.engine.save_project(path))
        data = json.loads(path.read_text())
        data["version"] = 999
        path.write_text(json.dumps(data))
        self.assertIsNone(self.engine.load_project(path))
        self.assertIs(self.engine.get_project(), self.project)
