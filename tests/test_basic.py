import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import deepseek_nassim_studio as app   # ← نفس اسم الملف


class TestHelpers(unittest.TestCase):
    def test_positive_float_valid(self):
        self.assertEqual(app.positive_float("3.5", "x"), 3.5)
        self.assertEqual(app.positive_float("3,5", "x"), 3.5)
        self.assertEqual(app.positive_float(10,  "x"), 10.0)

    def test_positive_float_invalid(self):
        for bad in ("0", "-1", "abc", ""):
            with self.assertRaises(ValueError):
                app.positive_float(bad, "x")

    def test_to_rgb_grayscale(self):
        from PIL import Image
        img = Image.new("L", (10, 10), 128)
        rgb = app.to_rgb(img)
        self.assertEqual(rgb.mode, "RGB")
        self.assertEqual(rgb.size, (10, 10))

    def test_to_rgb_transparent(self):
        from PIL import Image
        img = Image.new("RGBA", (5, 5), (0, 0, 0, 0))
        rgb = app.to_rgb(img)
        self.assertEqual(rgb.mode, "RGB")
        # الشفافية تُركّب على أبيض
        self.assertEqual(rgb.getpixel((0, 0)), (255, 255, 255))

    def test_presets_have_free_option(self):
        self.assertIn("حر (بدون نسبة)", app.PRESETS)
        self.assertIsNone(app.PRESETS["حر (بدون نسبة)"])

    def test_id_card_preset(self):
        self.assertEqual(app.PRESETS["بطاقة تعريف ID-1 (85.6×54 مم)"], (85.6, 54))


if __name__ == "__main__":
    unittest.main()
