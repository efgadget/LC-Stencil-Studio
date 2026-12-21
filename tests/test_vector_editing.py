"""Transactional vector editing and geometry validation."""
import itertools
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"src"))
from core.vector_tracing import trace_mask, VectorResult
from core.vector_editing import VectorEditSession, validate_edited


def rectangle():
    return VectorResult(20,20,(((2,2),(18,2),(18,18),(2,18)),))


class VectorEditingTests(unittest.TestCase):
    def test_move_insert_delete_undo_redo_and_immutable_base(self):
        original=rectangle()
        s=VectorEditSession(original)
        self.assertTrue(s.insert(0,0))
        self.assertEqual(s.current.contours[0][1],(10,2))
        self.assertTrue(s.move(0,1,10.1234,3))
        self.assertEqual(s.current.contours[0][1],(10.123,3))
        self.assertTrue(s.delete(0,1))
        self.assertEqual(s.current.contours,original.contours)
        self.assertTrue(s.undo())
        self.assertEqual(s.current.contours[0][1],(10.123,3))
        self.assertTrue(s.redo())
        self.assertEqual(s.current.contours,original.contours)
        self.assertTrue(original.edited is False)
        self.assertTrue(s.current.edited)
        s.undo()
        s.move(0,1,10,4)
        self.assertFalse(s.can_redo)

    def test_triangle_guard_and_invalid_edit_atomic(self):
        s=VectorEditSession(rectangle())
        for x,y in ((-1,8),(2,18),(5,19),(float("nan"),1)):
            with self.assertRaises(ValueError):
                s.move(0,1,x,y)
            self.assertEqual(s.current,rectangle())
        self.assertFalse(s.can_undo)
        s.delete(0,1)
        with self.assertRaises(ValueError):
            s.delete(0,1)
        self.assertEqual(len(s.current.contours[0]),3)

    def test_bevel_and_reopen_coordinates(self):
        s=VectorEditSession(rectangle())
        s.bevel(0)
        self.assertEqual(s.current.vertices,8)
        self.assertEqual(s.current.contours[0][:2],((2,4.4),(4.4,2)))
        self.assertEqual(validate_edited(s.current.contours,20,20),s.current)
        s.undo()
        self.assertEqual(s.current,rectangle())

    def test_reject_crossings_overlaps_and_invalid_nesting(self):
        cases=[
            (((0,0),(10,10),(0,10),(10,0)),),
            (((0,0),(10,0),(10,10),(0,10)),((5,0),(15,0),(15,10),(5,10))),
            (((0,0),(10,0),(10,10),(0,10)),((13,13),(13,17),(17,17),(17,13))),
            (((0,0),(10,0),(10,10),(0,10)),((2,2),(8,2),(8,8),(2,8))),
        ]
        for contours in cases:
            with self.subTest(contours=contours),self.assertRaises(ValueError):
                validate_edited(contours,20,20)

    def test_auto_topologies_accepted_and_shared_endpoint_flagged(self):
        for pixels in itertools.product((0,255),repeat=9):
            original=trace_mask(bytes(pixels),3,3)
            if original.contours:
                checked=validate_edited(original.contours,3,3)
                self.assertEqual(checked.contours,original.contours)
                self.assertEqual(checked.point_contacts,original.point_contacts)

    def test_malformed_persisted_data_and_limits(self):
        for contours in (None,[],["bad"],(((0,0),(True,1),(2,3)),),
                         (((0,0),(1,0),(0,10**500)),),(((0,0),(0,0),(2,2)),)):
            with self.assertRaises(ValueError):
                validate_edited(contours,20,20)
        with patch("core.vector_editing.MAX_EDIT_VERTICES",3):
            with self.assertRaises(ValueError):
                VectorEditSession(rectangle())
            with self.assertRaises(ValueError):
                validate_edited(rectangle().contours,20,20)
