"""Cross-format physical coordinates, validation and atomic output."""
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import xml.etree.ElementTree as ET

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"src"))
from core.vector_export import (ExportLayer, prepare_design, export_bytes,
                                export_path, write_export, SVG_NS)

OUTER = ((10,20),(70,20),(70,50),(10,50))
HOLE = ((25,30),(25,40),(55,40),(55,30))


def fixture():
    return prepare_design(300,200,[ExportLayer("Logo <A> & Caffè",(OUTER,HOLE)),
                                  ExportLayer("Logo <A> & Caffè",(((100,0),(110,0),(110,10)),),1)])


def dxf_pairs(data):
    lines = data.decode("ascii").splitlines()
    return [(int(code),value) for code,value in zip(lines[::2],lines[1::2])]


class ExportTests(unittest.TestCase):
    def test_svg_mm_and_closed_paths(self):
        design=fixture()
        root=ET.fromstring(export_bytes(design,"svg"))
        self.assertEqual(root.attrib["width"],"300mm")
        self.assertEqual(root.attrib["height"],"200mm")
        self.assertEqual(root.attrib["viewBox"],"0 0 300 200")
        groups=root.findall(f"{{{SVG_NS}}}g")
        self.assertEqual([g.attrib["id"] for g in groups],["layer-1","layer-2"])
        self.assertEqual(groups[0].find(f"{{{SVG_NS}}}title").text,"Logo <A> & Caffè")
        self.assertEqual(groups[0].attrib["fill"],"none")
        paths=root.findall(f".//{{{SVG_NS}}}path")
        self.assertEqual([p.attrib["d"] for p in paths],[
            "M 10 20 L 70 20 L 70 50 L 10 50 Z",
            "M 25 30 L 25 40 L 55 40 L 55 30 Z",
            "M 100 0 L 110 0 L 110 10 Z"])
        self.assertEqual(design.contour_count,3)
        self.assertEqual(len(design.warnings),2)
        self.assertEqual(len(root.findall(f".//{{{SVG_NS}}}image")),0)

    def test_dxf_units_flip_y_closed_distinct_layers(self):
        pairs=dxf_pairs(export_bytes(fixture(),"dxf"))
        self.assertEqual(pairs[pairs.index((9,"$INSUNITS"))+1],(70,"4"))
        starts=[i for i,p in enumerate(pairs) if p==(0,"LWPOLYLINE")]
        entities=[]
        for i in starts:
            end=next(j for j in range(i+1,len(pairs)) if pairs[j][0]==0)
            entities.append(pairs[i:end])
        self.assertEqual(len(entities),3)
        self.assertEqual([dict(e)[90] for e in entities],["4","4","3"])
        self.assertTrue(all(dict(e)[70]=="1" for e in entities))
        self.assertEqual(dict(entities[0])[8],dict(entities[1])[8])
        self.assertNotEqual(dict(entities[0])[8],dict(entities[2])[8])
        self.assertEqual([p[1] for p in entities[0] if p[0]==20],["180","180","150","150"])

    def test_independent_dxf_reader_and_audit(self):
        try:
            import ezdxf
        except ImportError:
            if os.environ.get("REQUIRE_DXF_VALIDATOR"):
                self.fail("ezdxf required in CI")
            self.skipTest("Independent DXF validator not installed")
        with tempfile.TemporaryDirectory() as root:
            target=write_export(Path(root)/"test",fixture(),"dxf")
            doc=ezdxf.readfile(target)
            self.assertEqual(doc.units,4)
            self.assertEqual(doc.dxfversion,"AC1015")
            audit=doc.audit()
            self.assertFalse(audit.errors)
            self.assertFalse(audit.fixes)
            entities=list(doc.modelspace())
            self.assertEqual(len(entities),3)
            self.assertEqual([e.dxftype() for e in entities],["LWPOLYLINE"]*3)
            self.assertTrue(all(e.closed for e in entities))
            self.assertEqual([tuple(p) for p in entities[0].get_points("xy")],
                             [(x,200-y) for x,y in OUTER])
            self.assertEqual([tuple(p) for p in entities[1].get_points("xy")],
                             [(x,200-y) for x,y in HOLE])
            self.assertTrue(all(e.dxf.layer in doc.layers for e in entities))

    def test_preflight_invalid_empty_and_outside(self):
        for width,height,layers in [
                (0,10,[ExportLayer("a",(OUTER,))]),
                (100,float("inf"),[ExportLayer("a",(OUTER,))]),
                (100,100,[]),
                (100,100,[ExportLayer("a",())]),
                (100,100,[ExportLayer("a",(((0,0),(1,0),(2,0)),))]),
                (100,100,[ExportLayer("a",(((0,0),(1,0),(1,0)),))]),
                (30,30,[ExportLayer("a",(OUTER,))]),
                (100,100,[ExportLayer("a",(((0,0),(float("nan"),1),(1,0)),))]),
                (100,100,[ExportLayer("a",(((-0.02,0),(1,0),(1,1)),))])]:
            with self.subTest(width=width,height=height,layers=layers),self.assertRaises(ValueError):
                prepare_design(width,height,layers)
        d=prepare_design(100,100,[ExportLayer("a",(((-1e-12,0),(100+1e-12,0),(100,100)),))])
        self.assertEqual(d.layers[0].contours[0],((0,0),(100,0),(100,100)))

    def test_atomic_save_and_extension(self):
        with tempfile.TemporaryDirectory() as root:
            target=Path(root)/"stencil.svg"
            target.write_bytes(b"old")
            with patch("core.vector_export.os.replace",side_effect=OSError("disk")):
                with self.assertRaises(OSError):
                    write_export(target,fixture(),"svg")
            self.assertEqual(target.read_bytes(),b"old")
            self.assertEqual(list(Path(root).iterdir()),[target])
            with self.assertRaises(ValueError):
                write_export(target,fixture(),"dxf")
            self.assertEqual(write_export(Path(root)/"stencil",fixture(),"svg"),target)
            self.assertEqual(target.read_bytes(),export_bytes(fixture(),"svg"))
            self.assertEqual(export_path("TEST.DXF","dxf"),Path("TEST.DXF"))
            with self.assertRaises(ValueError):
                export_bytes(fixture(),"pdf")

    def test_operation_identity_colors_and_group_in_formats(self):
        design=prepare_design(300,200,[ExportLayer("Logo",(OUTER,),group="Marchio",operation="cut"),
                                      ExportLayer("Testo",(HOLE,),group="Marchio",operation="engrave")])
        self.assertEqual([l.operation for l in design.layers],["cut","engrave"])
        self.assertIn("Incisione lineare"," ".join(design.warnings))
        root=ET.fromstring(export_bytes(design,"svg"))
        groups=root.findall(f"{{{SVG_NS}}}g")
        self.assertEqual([g.attrib["stroke"] for g in groups],["#ff0000","#0000ff"])
        self.assertEqual([g.attrib["data-operation"] for g in groups],["cut","engrave"])
        self.assertEqual([g.attrib["data-group"] for g in groups],["Marchio","Marchio"])
        pairs=dxf_pairs(export_bytes(design,"dxf"))
        starts=[i for i,p in enumerate(pairs) if p==(0,"LAYER")]
        records=[dict(pairs[i:next(j for j in range(i+1,len(pairs)) if pairs[j][0]==0)]) for i in starts]
        self.assertEqual([r[62] for r in records],["7","1","5"])
        self.assertIn("TAGLIO_Marchio",records[1][2])
        self.assertIn("INCISIONE_Marchio",records[2][2])
        with self.assertRaises(ValueError):
            prepare_design(300,200,[ExportLayer("Ref",(OUTER,),operation="reference")])
        try:
            import ezdxf
        except ImportError:
            if os.environ.get("REQUIRE_DXF_VALIDATOR"):
                self.fail("ezdxf required in CI")
            return
        with tempfile.TemporaryDirectory() as root:
            doc=ezdxf.readfile(write_export(Path(root)/"roles",design,"dxf"))
            self.assertFalse(doc.audit().errors)
            self.assertEqual([doc.layers.get(e.dxf.layer).color for e in doc.modelspace()],[1,5])
