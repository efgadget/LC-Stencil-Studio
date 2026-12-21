"""Physical inward offset, topology and output provenance."""
import sys
import tempfile
from pathlib import Path
import unittest
import xml.etree.ElementTree as ET

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"src"))
from core.kerf import normalize_kerf, compensate_design
from core.vector_export import ExportLayer, prepare_design, export_bytes, write_export, SVG_NS


def box(x1,y1,x2,y2,positive=True):
    points=((x1,y1),(x2,y1),(x2,y2),(x1,y2))
    return points if positive else points[::-1]


def bounds(ring):
    xs,ys=zip(*ring)
    return min(xs),min(ys),max(xs),max(ys)


class KerfTests(unittest.TestCase):
    def design(self,*rings,contacts=0):
        return prepare_design(100,100,[ExportLayer("Stencil",rings,contacts)])

    def test_validate_width_and_zero_identity(self):
        for value in (True,None,"0.2",-0.1,5.01,0.0001,float("inf"),float("nan")):
            with self.subTest(value=value),self.assertRaises(ValueError):
                normalize_kerf(value)
        self.assertEqual(normalize_kerf(.125),.125)
        design=self.design(box(10,10,40,40))
        self.assertIs(compensate_design(design,0),design)

    def test_outer_contracts_and_retained_island_expands(self):
        outer=box(10,10,40,40)
        island=box(20,20,30,30,False)
        source=self.design(outer,island)
        result=compensate_design(source,.8)
        self.assertEqual(result.kerf_mm,.8)
        self.assertEqual(bounds(result.layers[0].contours[0]),(10.4,10.4,39.6,39.6))
        self.assertEqual(bounds(result.layers[0].contours[1]),(19.6,19.6,30.4,30.4))
        self.assertEqual(source.layers[0].contours,(outer,island))
        self.assertEqual(compensate_design(source,.8),result)
        with self.assertRaises(ValueError):
            compensate_design(result,.8)

    def test_nested_island_and_separate_components(self):
        source=self.design(box(5,5,50,50),box(10,10,40,40,False),
                           box(20,20,30,30),box(60,60,70,70))
        result=compensate_design(source,1)
        self.assertEqual(result.contour_count,4)
        self.assertEqual([bounds(r) for r in result.layers[0].contours],[
            (5.5,5.5,49.5,49.5),(9.5,9.5,40.5,40.5),
            (20.5,20.5,29.5,29.5),(60.5,60.5,69.5,69.5)])

    def test_reject_collapse_split_and_hole_merger(self):
        # A dumbbell with a 0.6 mm passage splits under a 1 mm kerf.
        dumbbell=((10,10),(20,10),(20,14.7),(30,14.7),(30,10),(40,10),
                  (40,20),(30,20),(30,15.3),(20,15.3),(20,20),(10,20))
        for rings in ((box(10,10,10.7,20),),(dumbbell,),
                      (box(10,10,50,50),box(20,20,25,30,False),box(25.5,20,30,30,False)),
                      (box(10,10,40,40),box(10.5,20,20,30,False))):
            with self.subTest(rings=rings),self.assertRaisesRegex(ValueError,"kerf"):
                compensate_design(self.design(*rings),1)

    def test_reject_contacts_crossings_and_invalid_winding(self):
        for design in (self.design(box(10,10,20,20),contacts=1),
                       self.design(box(10,10,20,20),box(20,20,30,30)),
                       self.design(box(10,10,20,20),box(15,15,30,30)),
                       self.design(box(10,10,20,20,False))):
            with self.assertRaises(ValueError):
                compensate_design(design,.2)

    def test_engrave_unchanged_and_metadata_in_output(self):
        cut=ExportLayer("A",(box(10,10,30,30),),group="Marchio")
        engrave=ExportLayer("B",(box(40,40,50,50),),group="Marchio",operation="engrave")
        source=prepare_design(100,100,[cut,engrave])
        result=compensate_design(source,.5)
        self.assertEqual(result.layers[1],source.layers[1])
        self.assertEqual(result.layers[0].group,"Marchio")
        self.assertIn("Kerf già applicato"," ".join(result.warnings))
        root=ET.fromstring(export_bytes(result,"svg"))
        self.assertEqual(root.attrib["data-kerf-mm"],"0.5")
        paths=root.findall(f".//{{{SVG_NS}}}path")
        self.assertEqual(paths[0].attrib["d"],"M 10.25 10.25 L 29.75 10.25 L 29.75 29.75 L 10.25 29.75 Z")
        self.assertEqual(paths[1].attrib["d"],"M 40 40 L 50 40 L 50 50 L 40 50 Z")
        only=prepare_design(100,100,[engrave])
        self.assertIs(compensate_design(only,.5),only)
        with tempfile.TemporaryDirectory() as root:
            target=write_export(Path(root)/"test",result,"dxf")
            self.assertIn("kerf compensated 0.5 mm",target.read_text())
            try:
                import ezdxf
            except ImportError:
                return
            doc=ezdxf.readfile(target)
            self.assertFalse(doc.audit().errors)
            entities=list(doc.modelspace())
            self.assertEqual(len(entities),2)
            self.assertTrue(all(e.closed for e in entities))
            self.assertEqual(bounds(tuple(tuple(p) for p in entities[0].get_points("xy"))),
                             (10.25,70.25,29.75,89.75))
