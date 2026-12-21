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

    def scene_fixture(self):
        import base64
        import hashlib
        # A tiny valid transparent PNG, used without a GUI library.
        png = base64.b64decode(
            "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jRhcAAAAASUVORK5CYII=")
        asset_id = hashlib.sha256(png).hexdigest()
        assets = {asset_id: base64.b64encode(png).decode("ascii")}
        elements = [
            {"id": "original", "asset_id": asset_id, "source_name": "original.png",
             "geometry": dict(self.geometry), "stencil_preview": self.preview},
            {"id": "duplicate", "asset_id": asset_id, "source_name": "original.png",
             "geometry": dict(self.geometry, x=42, rotation=90),
             "stencil_preview": {"mode": "original", "threshold": 128, "bridge": {}}},
        ]
        return elements, assets

    def test_v2_roundtrip_multiple_elements_and_shared_asset(self):
        elements, assets = self.scene_fixture()
        target = self.root / "portable.lcs"
        self.assertTrue(self.engine.save_scene_project(target, elements, assets, "duplicate"))
        pdata = json.loads(target.read_text())
        self.assertEqual(pdata["version"], 2)
        self.assertEqual(len(pdata["project"]["elements"]), 2)
        self.assertEqual(len(pdata["project"]["assets"]), 1)
        self.assertNotIn("image_path", pdata["project"])
        loaded = self.engine.load_project(target)
        self.assertEqual(loaded.elements, elements)
        self.assertEqual(loaded.assets, assets)
        self.assertEqual(loaded.selected_element_id, "duplicate")
        self.assertTrue(self.engine.save_project(target))

    def test_v2_rejects_bad_hash_without_switching_current_document(self):
        elements, assets = self.scene_fixture()
        target = self.root / "corrupt.lcs"
        self.assertTrue(self.engine.save_scene_project(target, elements, assets))
        data = json.loads(target.read_text())
        key = next(iter(assets))
        data["project"]["assets"][key] = "AAAA"
        target.write_text(json.dumps(data))
        self.assertIsNone(self.engine.load_project(target))
        self.assertIs(self.engine.get_project(), self.project)

    def test_v2_rejects_missing_asset_and_duplicate_id(self):
        elements, assets = self.scene_fixture()
        target = self.root / "invalid.lcs"
        self.assertFalse(self.engine.save_scene_project(target, elements, {}))
        self.assertFalse(target.exists())
        self.assertFalse(self.engine.save_scene_project(target, [elements[0], elements[0]], assets))
        self.assertFalse(target.exists())

    def test_v2_deleted_elements_remove_unreferenced_asset(self):
        elements, assets = self.scene_fixture()
        target = self.root / "empty.lcs"
        self.assertTrue(self.engine.save_scene_project(target, elements, assets, "original"))
        self.assertTrue(self.engine.save_scene_project(target, [], {}, None))
        loaded = self.engine.load_project(target)
        self.assertEqual(loaded.elements, [])
        self.assertEqual(loaded.assets, {})
        self.assertIsNone(loaded.selected_element_id)

    def test_v2_atomic_save_and_legacy_api_cannot_drop_elements(self):
        elements, assets = self.scene_fixture()
        target = self.root / "safe.lcs"
        self.assertTrue(self.engine.save_scene_project(target, elements, assets, "duplicate"))
        original = target.read_bytes()
        self.project.modified = True
        self.assertFalse(self.engine.save_scene_project(self.root / "missing" / "bad.lcs", [], {}))
        self.assertFalse(self.engine.save_project(target, image_path="external.png"))
        self.assertEqual(self.project.file_path, str(target))
        self.assertEqual(self.project.elements, elements)
        self.assertTrue(self.project.modified)
        self.assertEqual(target.read_bytes(), original)

    def test_layer_data_roundtrip_and_reject_invalid_metadata(self):
        elements,assets=self.scene_fixture()
        elements[0]["layer"]={"name":"Scritte","visible":False,"locked":True}
        elements[1]["layer"]={"name":"Disegno","visible":True,"locked":False}
        target=self.root / "layer.lcs"
        self.assertTrue(self.engine.save_scene_project(target,elements,assets,"original"))
        self.assertEqual(self.engine.load_project(target).elements,elements)
        saved=target.read_bytes()
        elements[0]["layer"]["visible"]="false"
        self.assertFalse(self.engine.save_scene_project(target,elements,assets,"original"))
        self.assertEqual(target.read_bytes(),saved)

    def test_group_and_operation_metadata_persistence(self):
        elements,assets=self.scene_fixture()
        elements[0]["layer"]={"name":"Logo","visible":True,"locked":False,
                              "operation":"engrave","group":"Design"}
        elements[1]["layer"]={"name":"Sfondo","visible":True,"locked":True,
                              "operation":"reference","group":"Design"}
        target=self.root/"operations.lcs"
        self.assertTrue(self.engine.save_scene_project(target,elements,assets,"original"))
        self.assertEqual(self.engine.load_project(target).elements,elements)
        saved=target.read_bytes()
        elements[1]["layer"]["operation"]="unknown"
        self.assertFalse(self.engine.save_scene_project(target,elements,assets,"original"))
        self.assertEqual(target.read_bytes(),saved)

    def test_kerf_schema_roundtrip_and_downgrade_only_when_disabled(self):
        import json
        elements,assets=self.scene_fixture()
        target=self.root/"kerf.lcs"
        self.engine.project.kerf_mm=.125
        self.assertTrue(self.engine.save_scene_project(target,elements,assets,"original"))
        data=json.loads(target.read_text())
        self.assertEqual(data["version"],3)
        self.assertEqual(data["project"]["kerf_mm"],.125)
        loaded=self.engine.load_project(target)
        self.assertEqual(loaded.kerf_mm,.125)
        self.assertEqual(loaded.elements,elements)
        saved=target.read_bytes()
        loaded.kerf_mm=-.1
        self.assertFalse(self.engine.save_scene_project(target,elements,assets,"original"))
        self.assertEqual(target.read_bytes(),saved)
        loaded.kerf_mm=0
        self.assertTrue(self.engine.save_project(target))
        data=json.loads(target.read_text())
        self.assertEqual(data["version"],2)
        self.assertNotIn("kerf_mm",data["project"])
        self.assertEqual(self.engine.load_project(target).kerf_mm,0)
        data["version"]=3
        target.write_text(json.dumps(data))
        self.assertIsNone(self.engine.load_project(target))
