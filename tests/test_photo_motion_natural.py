import unittest

import photo_motion_fx as fx


class NaturalPhotoMotionTests(unittest.TestCase):
    def test_auto_motion_never_uses_back_and_forth_zoom(self):
        for frames in range(60, 361, 30):
            expr = fx.build_motion_zoompan(None, frames, 1080, 1920, 30)
            self.assertNotIn("sin(", expr)
            self.assertNotIn("1.015+0.015", expr)

    def test_legacy_breathing_setting_degrades_to_one_way_push(self):
        expr = fx.build_motion_zoompan("breathing", 150, 1080, 1920, 30)
        self.assertNotIn("sin(", expr)
        self.assertIn("1+0.05*on/149", expr)

    def test_default_insert_photo_style_is_natural_kenburns_only(self):
        self.assertEqual(fx.DEFAULT_PHOTO_FX_STYLES, ("kenburns",))
        self.assertNotIn("breathing", fx.DEFAULT_PHOTO_FX_STYLES)
        self.assertNotIn("parallax", fx.DEFAULT_PHOTO_FX_STYLES)


if __name__ == "__main__":
    unittest.main()
