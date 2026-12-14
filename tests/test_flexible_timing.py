import unittest
from unittest.mock import patch

import api_video


class FlexibleTimingTests(unittest.TestCase):
    def test_one_image_two_ten_second_videos_fill_35_second_voiceover(self):
        materials = [
            {"type": "image", "path": "/tmp/a.jpg"},
            {"type": "video", "path": "/tmp/a.mp4"},
            {"type": "video", "path": "/tmp/b.mp4"},
        ]

        with patch("api_video.get_duration", side_effect=lambda path: 10.0 if str(path).endswith(".mp4") else 0.0):
            rows = api_video._allocate_flexible_scene_durations(materials, 35.0)

        self.assertAlmostEqual(sum(row["duration"] for row in rows), 35.0, places=4)
        self.assertGreater(rows[0]["duration"], 8.0)
        self.assertGreater(rows[1]["duration"], 10.0)
        self.assertGreaterEqual(rows[1]["playback_rate"], 0.85)
        self.assertGreaterEqual(rows[2]["playback_rate"], 0.85)
        self.assertNotIn("loop", {row["timing_mode"] for row in rows})

    def test_all_video_shortage_uses_slow_then_hold_without_loop(self):
        materials = [
            {"type": "video", "path": "/tmp/a.mp4"},
            {"type": "video", "path": "/tmp/b.mp4"},
        ]

        with patch("api_video.get_duration", return_value=10.0):
            rows = api_video._allocate_flexible_scene_durations(materials, 30.0)

        self.assertAlmostEqual(sum(row["duration"] for row in rows), 30.0, places=4)
        self.assertEqual(rows[-1]["timing_mode"], "slow_then_hold")
        self.assertTrue(all(row["playback_rate"] >= 0.85 for row in rows))

    def test_duration_allocator_follows_each_actual_voiceover_length(self):
        materials = [
            {"type": "image", "path": "/tmp/a.jpg"},
            {"type": "video", "path": "/tmp/a.mp4"},
            {"type": "video", "path": "/tmp/b.mp4"},
        ]

        with patch("api_video.get_duration", side_effect=lambda path: 10.0 if str(path).endswith(".mp4") else 0.0):
            for target in (18.4, 27.8, 42.6, 63.2):
                with self.subTest(target=target):
                    rows = api_video._allocate_flexible_scene_durations(materials, target)
                    self.assertAlmostEqual(
                        sum(row["duration"] for row in rows),
                        target,
                        places=4,
                    )
                    self.assertTrue(all(row["duration"] >= 0.5 for row in rows))
                    self.assertTrue(all(row["playback_rate"] >= 0.85 for row in rows))


if __name__ == "__main__":
    unittest.main()
