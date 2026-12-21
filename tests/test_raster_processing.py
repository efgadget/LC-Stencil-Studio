"""Pure raster tests, independent of a display or Qt."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from core.raster_processing import DEFAULT_SETTINGS, normalize_settings, process_rgba


def gray(values):
    return bytes(c for v in values for c in (v, v, v, 255))


class RasterTests(unittest.TestCase):
    def test_threshold_brightness_contrast(self):
        raw = gray([0, 100, 140, 255])
        self.assertEqual(process_rgba(raw, 4, 1, 128), bytes([0, 0, 255, 255]))
        self.assertEqual(process_rgba(raw, 4, 1, 128, {"brightness": 40}), bytes([0, 255, 255, 255]))
        self.assertEqual(process_rgba(raw, 4, 1, 110, {"contrast": 100}), bytes([0, 0, 255, 255]))
        self.assertEqual(process_rgba(raw, 4, 1, 110, {"contrast": -100}), bytes([255] * 4))
        self.assertEqual(process_rgba(raw, 4, 1, 0), bytes([255] * 4))
        self.assertEqual(process_rgba(raw, 4, 1, 255), bytes([0, 0, 0, 255]))

    def test_inversion_keeps_transparent_pixels_white(self):
        raw = bytes([0, 0, 0, 0, 0, 0, 0, 255, 255, 255, 255, 255])
        self.assertEqual(process_rgba(raw, 3, 1, 128, {"invert": True}), bytes([255, 255, 0]))
        self.assertEqual(process_rgba(raw, 3, 1, 128), bytes([255, 0, 255]))

    def test_background_removal_only_border_connected(self):
        # Dark border and isolated same-color center must not both disappear.
        raw = gray([60 if x in (0, 4) or y in (0, 4) or (x, y) == (2, 2)
                    else 200 for y in range(5) for x in range(5)])
        mask = process_rgba(raw, 5, 5, 128, {"remove_background": True, "background_tolerance": 10})
        self.assertEqual(mask[0], 255)
        self.assertEqual(mask[12], 0)
        self.assertEqual(mask.count(0), 1)

    def test_background_tolerance(self):
        values = [60] * 25
        values[6] = 90
        values[12] = 10
        raw = gray(values)
        low = process_rgba(raw, 5, 5, 128, {"remove_background": True, "background_tolerance": 5})
        high = process_rgba(raw, 5, 5, 128, {"remove_background": True, "background_tolerance": 35})
        self.assertEqual(low[6], 0)
        self.assertEqual(high[6], 255)
        self.assertEqual(high[12], 0)

    def test_small_cut_and_enclosed_hole_cleanup(self):
        values = [255] * 49
        for y in range(2, 5):
            for x in range(2, 5):
                values[y * 7 + x] = 0
        values[3 * 7 + 3] = 255
        values[0] = 0
        raw = gray(values)
        cleaned = process_rgba(raw, 7, 7, 128, {"min_black_area": 2, "min_white_area": 2})
        self.assertEqual(cleaned[0], 255)
        self.assertEqual(cleaned[24], 0)
        self.assertEqual(cleaned.count(0), 9)

    def test_hole_fill_does_not_fill_exterior_or_transparency(self):
        raw = bytearray(gray([255, 0, 0, 0, 0, 255, 0, 0, 0]))
        raw[4 * 4 + 3] = 0
        mask = process_rgba(raw, 3, 3, 128, {"min_white_area": 100})
        self.assertEqual(mask[0], 255)
        self.assertEqual(mask[4], 255)
        self.assertEqual(mask[5], 255)

    def test_validation_defaults_and_reproducibility(self):
        self.assertEqual(normalize_settings(), DEFAULT_SETTINGS)
        for settings in ({"brightness": 101}, {"invert": 1}, {"min_black_area": -1}, []):
            with self.assertRaises(ValueError):
                normalize_settings(settings)
        with self.assertRaises(ValueError):
            process_rgba(b"", 10000, 10000)
        with self.assertRaises(ValueError):
            process_rgba(b"", 1, 1)
        raw = gray([70, 180])
        self.assertEqual(process_rgba(raw, 2, 1), process_rgba(raw, 2, 1))
        self.assertEqual(raw, gray([70, 180]))
