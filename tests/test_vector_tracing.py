"""Exact topology tests for binary polygon tracing."""
import itertools
import random
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from core.vector_tracing import trace_mask, signed_area2


def mask(rows):
    return bytes(0 if c == "#" else 255 for row in rows for c in row)


def check_edges(result, source):
    """Reconstruct directed unit edges of every polygon; compare to pixel edges."""
    w, h = result.width, result.height
    expected = set()
    for y in range(h):
        for x in range(w):
            p = y * w + x
            if source[p] != 0:
                continue
            if y == 0 or source[p - w]:
                expected.add(((x,y),(x+1,y)))
            if x == w - 1 or source[p+1]:
                expected.add(((x+1,y),(x+1,y+1)))
            if y == h - 1 or source[p+w]:
                expected.add(((x+1,y+1),(x,y+1)))
            if x == 0 or source[p-1]:
                expected.add(((x,y+1),(x,y)))
    actual = []
    for ring in result.contours:
        assert len(ring) == len(set(ring))
        for (x,y),(xx,yy) in zip(ring, ring[1:]+ring[:1]):
            dx,dy = (xx>x)-(xx<x),(yy>y)-(yy<y)
            assert bool(dx) != bool(dy)
            while (x,y) != (xx,yy):
                actual.append(((x,y),(x+dx,y+dy)))
                x,y = x+dx,y+dy
    return len(actual)==len(set(actual)) and set(actual)==expected


class VectorTests(unittest.TestCase):
    def test_rectangle_and_empty(self):
        r = trace_mask(mask([".##.",".##."]), 4, 2)
        self.assertEqual(r.contours, (((1,0),(3,0),(3,2),(1,2)),))
        self.assertEqual(r.vertices, 4)
        self.assertEqual((r.outer_count,r.hole_count), (1,0))
        self.assertEqual(trace_mask(bytes([255]*4),2,2).contours, ())
        self.assertEqual(trace_mask(bytes([0]),1,1).vertices,4)

    def test_holes_nested_regions_and_bridged_ring(self):
        rows = ["#######","#.....#","#.###.#","#.#.#.#","#.###.#","#.....#","#######"]
        raw = mask(rows)
        r = trace_mask(raw,7,7)
        self.assertEqual((r.outer_count,r.hole_count),(2,2))
        self.assertEqual(sum(signed_area2(c) for c in r.contours),2*raw.count(0))
        self.assertTrue(check_edges(r,raw))
        raw = mask(["#####","#...#","....#","#...#","#####"])
        r = trace_mask(raw,5,5)
        self.assertEqual(r.hole_count,0)
        self.assertTrue(check_edges(r,raw))

    def test_diagonal_contacts(self):
        r = trace_mask(mask(["#.",".#"]),2,2)
        self.assertEqual(r.point_contacts,1)
        self.assertEqual(r.outer_count,2)
        self.assertTrue(check_edges(r,mask(["#.",".#"])))

    def test_exhaustive_3_by_3_and_random_masks(self):
        masks = (bytes(255*i for i in data) for data in itertools.product((0,1), repeat=9))
        for raw in masks:
            r = trace_mask(raw,3,3)
            self.assertTrue(check_edges(r,raw),raw)
            self.assertEqual(sum(signed_area2(c) for c in r.contours),2*raw.count(0),raw)
        rng = random.Random(42)
        for _ in range(150):
            raw = bytes(rng.choice((0,255)) for _ in range(35))
            r = trace_mask(raw,7,5)
            self.assertTrue(check_edges(r,raw))
            self.assertEqual(sum(signed_area2(c) for c in r.contours),2*raw.count(0))

    def test_reject_invalid_or_too_complex(self):
        for raw,w,h in ((b'',3,3),(b'\x80',1,1),(b'',2000,2000),(b'',0,1)):
            with self.assertRaises(ValueError):
                trace_mask(raw,w,h)
        with patch("core.vector_tracing.MAX_BOUNDARY_EDGES", 3):
            with self.assertRaises(ValueError):
                trace_mask(b'\x00',1,1)
        with patch("core.vector_tracing.MAX_CONTOURS", 1):
            with self.assertRaises(ValueError):
                trace_mask(mask(["#.#"]),3,1)
