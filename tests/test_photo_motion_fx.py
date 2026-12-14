import unittest

import photo_motion_fx


class PhotoMotionFxTests(unittest.TestCase):
    def test_auto_motion_uses_scene_seed_instead_of_duration_only(self):
        motions = {
            photo_motion_fx.select_motion(
                None, 90, 1080, seed=f"/tmp/material_{index}.jpg"
            )
            for index in range(12)
        }
        self.assertGreater(len(motions), 1)

    def test_inline_filter_uses_two_x_overscan_for_smooth_motion(self):
        motion_filter = photo_motion_fx.build_inline_photo_filter(
            None, 90, 1080, 1920, 30, seed="/tmp/material.jpg"
        )
        self.assertIn("scale=2160:3840", motion_filter)
        self.assertIn("crop=2160:3840", motion_filter)
        self.assertIn("s=1080x1920", motion_filter)

    def test_legacy_breathing_is_one_way_zoom(self):
        motion = photo_motion_fx.select_motion(
            "breathing", 90, 1080, seed="/tmp/material.jpg"
        )
        self.assertEqual("zoom_in", motion)


if __name__ == "__main__":
    unittest.main()
