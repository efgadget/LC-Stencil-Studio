"""Physical preflight regression: separated stock, overlaps, margins and serialization."""
import importlib.util
import sys
import tempfile
from pathlib import Path
import unittest
import xml.etree.ElementTree as ET

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from core.material import Material
from core.preflight import PreflightOptions, verify_design, write_verified_export
from core.vector_export import ExportLayer, prepare_design, SVG_NS


def rect(x, y, w, h):
    return ((x,y),(x+w,y),(x+w,y+h),(x,y+h))


def layer(*rings, name="Test", operation="cut", contacts=0):
    return ExportLayer(name, rings, contacts, "", operation)


@unittest.skipUnless(importlib.util.find_spec("shapely"), "Shapely unavailable")
class PreflightTests(unittest.TestCase):
    def setUp(self):
        self.material = Material("Mylar", 100, 100, .19)
        self.options = PreflightOptions("stencil", 2, 1, True)

    def check(self, *layers, options=None, kerf=0):
        design = prepare_design(100, 100, layers)
        return verify_design(design, self.material, kerf, options or self.options)

    def assert_blocked(self, result, word):
        self.assertFalse(result.passed)
        self.assertIn(word, " ".join(result.errors))

    def test_safe_stencil_and_immutable_output(self):
        # C-shaped cut leaves a 4 mm bridge to the central area.
        ring=((20,20),(70,20),(70,43),(48,43),(48,32),(32,32),(32,68),
              (48,68),(48,47),(70,47),(70,80),(20,80))
        design=prepare_design(100,100,(layer(ring),))
        result=verify_design(design,self.material,.2,self.options)
        self.assertTrue(result.passed,result.errors)
        self.assertEqual(result.retained_parts,1)
        self.assertNotEqual(result.design,design)
        self.assertEqual(design.kerf_mm,0)
        with tempfile.TemporaryDirectory() as tmp:
            path=write_verified_export(Path(tmp)/"test",result,"svg")
            root=ET.parse(path).getroot()
            self.assertEqual(root.attrib["width"],"100mm")
            self.assertEqual(root.attrib["data-kerf-mm"],"0.2")
            self.assertEqual(len(root.findall(f".//{{{SVG_NS}}}path")),1)
            dxf=write_verified_export(Path(tmp)/"test",result,"dxf")
            self.assertIn(b"LWPOLYLINE",dxf.read_bytes())

    def test_unbridged_donut_generic_explicit(self):
        l=layer(rect(20,20,60,60),rect(35,35,30,30)[::-1])
        result=self.check(l)
        self.assert_blocked(result,"parti separate")
        self.assertEqual(result.retained_parts,2)
        generic=self.check(l,options=PreflightOptions("cut",2,1,True))
        self.assertTrue(generic.passed,generic.errors)
        self.assertIn("Ritaglio generico"," ".join(generic.warnings))

    def test_duplicate_touch_cross_and_self_intersection(self):
        a=rect(20,20,20,20)
        for layers in [(layer(a,a),),(layer(a),layer(a,name="B")),
                       (layer(a,rect(39,20,10,10)),),
                       (layer(a),layer(rect(40,40,10,10),name="B"))]:
            with self.subTest(layers=layers):
                self.assert_blocked(self.check(*layers),"contorni coincidenti")
        self.assert_blocked(self.check(layer(((10,10),(40,40),(10,40),(35,10)))),"autointersecante")

    def test_nested_independent_cut_layers(self):
        self.assert_blocked(self.check(layer(rect(20,20,50,50)),layer(rect(35,35,10,10),name="B")),"sovrapposte")

    def test_margin_spacing_and_thin_region(self):
        self.assert_blocked(self.check(layer(rect(0,20,20,20))),"margine")
        self.assert_blocked(self.check(layer(rect(1,20,20,20))),"margine")
        self.assert_blocked(self.check(layer(rect(20,20,20,20),rect(40.2,20,10,10))),"distanza")
        self.assert_blocked(self.check(layer(rect(20,20,.1,10))),"troppo stretta")
        # Narrow retained bridge; cuts do not touch.
        self.assert_blocked(self.check(layer(rect(10,10,80,39.8),rect(10,50.2,80,39.8))),"distanza")

    def test_kerf_and_material_confirmation(self):
        l=layer(rect(20,20,20,20))
        self.assert_blocked(self.check(l,options=PreflightOptions()),"compatibilità")
        self.material.name="PVC 300x300"
        self.assert_blocked(self.check(l),"PVC")
        self.material.name="Materiale ignoto"
        self.assert_blocked(self.check(l,options=PreflightOptions("stencil",2,1,False)),"compatibilità")
        self.material.name="Mylar"
        self.assert_blocked(self.check(layer(rect(20,20,.1,10)),kerf=.5),"kerf")

    def test_point_contact_and_blocked_atomic_write(self):
        bad=self.check(layer(rect(20,20,20,20),contacts=1))
        self.assert_blocked(bad,"contatti puntuali")
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"old.svg"
            path.write_bytes(b"prior")
            with self.assertRaises(ValueError):
                write_verified_export(path,bad,"svg")
            self.assertEqual(path.read_bytes(),b"prior")

    def test_engrave_colors_no_cut_and_crossing_warning(self):
        engraving=layer(rect(30,30,20,20),operation="engrave")
        self.assertTrue(self.check(engraving).passed)
        result=self.check(layer(rect(20,20,20,20)),engraving)
        self.assertTrue(result.passed,result.errors)
        self.assertIn("incisione a contatto"," ".join(result.warnings))
        self.assert_blocked(self.check(layer(rect(20,20,20,20)),layer(rect(20,20,20,20),operation="engrave")),"coincidenti")
