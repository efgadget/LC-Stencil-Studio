"""Editable bridge geometry, raster and connectivity tests."""
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"src"))
from core.bridge_editing import (Bridge,BridgeEditSession,connectivity,parse_bridges,
                                 pixels_for_mm,render_bridges,suggest_bridges)
from core.vector_tracing import trace_mask


def ring():
    return bytes(0 if 1<=x<=5 and 1<=y<=5 and not (2<=x<=4 and 2<=y<=4) else 255
                 for y in range(7) for x in range(7))


class BridgeEditingTests(unittest.TestCase):
    def test_island_connectivity_and_exact_width(self):
        base=ring()
        self.assertEqual(connectivity(base,7,7).islands,1)
        bridge=Bridge(0,3,3,3,2)
        result=render_bridges(base,7,7,[bridge])
        self.assertEqual(bridge.rect(),(0,3,4,5))
        self.assertEqual(connectivity(result,7,7).islands,0)
        self.assertEqual([i for i,(a,b) in enumerate(zip(base,result)) if a!=b],[22,29])
        self.assertEqual(trace_mask(result,7,7).hole_count,0)
        self.assertEqual(base,ring())

    def test_diagonal_contacts_not_connected_and_no_exterior(self):
        base=bytes([255,0,0,0,255,0,0,0,0])
        info=connectivity(base,3,3)
        self.assertEqual(info.islands,1)
        self.assertEqual(info.disconnected_mask()[4],255)
        base=bytes([0,0,0,0,255,0,0,0,0])
        self.assertEqual(connectivity(base,3,3).exterior,0)
        self.assertEqual(suggest_bridges(base,3,3,1,1,1),())

    def test_width_from_mm_and_orientation(self):
        self.assertEqual(pixels_for_mm(1.1,0.4),3)
        self.assertEqual(pixels_for_mm(1.2,0.4),3)
        self.assertEqual(pixels_for_mm(0.1,1),1)
        base=ring()
        h=suggest_bridges(base,7,7,1.1,1.0,0.4,"horizontal")
        self.assertTrue(h[0].horizontal)
        self.assertEqual(h[0].width_px,3)
        self.assertEqual(connectivity(render_bridges(base,7,7,h),7,7).islands,0)

    def test_auto_connects_nested_islands_deterministically(self):
        size=13
        base=bytes(0 if max(abs(x-6),abs(y-6)) in (2,4) else 255
                   for y in range(size) for x in range(size))
        self.assertEqual(connectivity(base,size,size).islands,2)
        bridges=suggest_bridges(base,size,size,1,1,1)
        self.assertEqual(bridges,suggest_bridges(base,size,size,1,1,1))
        self.assertEqual(len(bridges),2)
        self.assertEqual(connectivity(render_bridges(base,size,size,bridges),size,size).islands,0)

    def test_edit_move_delete_undo_redo_and_validation_atomic(self):
        base=ring()
        s=BridgeEditSession(base,7,7)
        b=Bridge(0,3,3,3,1)
        self.assertTrue(s.add(b))
        self.assertEqual(s.info.islands,0)
        self.assertTrue(s.change(0,b.moved(0,1)))
        self.assertEqual(s.bridges,(b.moved(0,1),))
        with self.assertRaises(ValueError):
            s.change(0,b.moved(0,3))
        self.assertEqual(s.bridges,(b.moved(0,1),))
        s.undo()
        self.assertEqual(s.bridges,(b,))
        s.redo()
        self.assertEqual(s.bridges,(b.moved(0,1),))
        s.remove(0)
        self.assertEqual(s.mask,base)
        self.assertEqual(s.info.islands,1)
        s.undo()
        self.assertEqual(s.info.islands,0)

    def test_invalid_bridge_and_persistence(self):
        b=Bridge(0,3,3,3,1)
        self.assertEqual(parse_bridges([b.state()]),(b,))
        for invalid in (Bridge(-1,3,3,3,1),Bridge(0,0,3,3,1),Bridge(0,3,3,3,20),
                        Bridge(0,3,1,3,1),Bridge(0,0,3,0,1),Bridge(0,3,3,3,True)):
            with self.assertRaises(ValueError):
                render_bridges(ring(),7,7,[invalid])
        with self.assertRaises(ValueError):
            render_bridges(ring(),7,7,[b,b])
        with self.assertRaises(ValueError):
            parse_bridges([dict(b.state(),width_px=1.5)])
        with patch("core.bridge_editing.MAX_BRIDGES",0):
            with self.assertRaises(ValueError):
                render_bridges(ring(),7,7,[b])
