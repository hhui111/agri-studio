import unittest
from unittest import mock

import api_sfx


class SfxSelectionTests(unittest.TestCase):
    def test_large_request_stops_when_unique_pool_is_exhausted(self):
        available = {
            "whoosh_fast": "/tmp/whoosh_fast.wav",
            "whoosh_soft": "/tmp/whoosh_soft.wav",
        }

        with (
            mock.patch.object(api_sfx, "list_disk_sfx", return_value=[]),
            mock.patch.object(
                api_sfx,
                "get_or_generate_sfx",
                side_effect=lambda sfx_type, emotion="neutral": available.get(sfx_type),
            ),
        ):
            result = api_sfx.pick_sfx_by_emotion("neutral", count=12)

        self.assertEqual(set(result), set(available.values()))
        self.assertEqual(len(result), 2)


if __name__ == "__main__":
    unittest.main()
