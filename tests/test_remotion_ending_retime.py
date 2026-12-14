import json
import unittest

import api_video
import ending_cache


class RemotionEndingRetimeTests(unittest.TestCase):
    def test_ending_props_compress_full_timeline_and_audio(self):
        props = json.loads(
            ending_cache._build_ending_props_json(
                {"ending_audio_enabled": True},
                duration_frames=45,
                duration_sec=1.5,
                logo_ok=False,
            )
        )

        self.assertEqual(props["durationFrames"], 45)
        self.assertGreater(props["audioPlaybackRate"], 2.2)
        self.assertLess(props["audioPlaybackRate"], 2.3)

    def test_audio_tempo_chain_supports_more_than_double_speed(self):
        chain = api_video._atempo_chain(3.234 / 1.5)

        self.assertEqual(chain, "atempo=2.000000,atempo=1.078000")


if __name__ == "__main__":
    unittest.main()
