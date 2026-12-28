import unittest
from unittest.mock import patch

from panel import media_level


class MediaLevelTest(unittest.TestCase):
    @patch("panel.subprocess.check_output", return_value="Volume: 0.65 [MUTED]\n")
    def test_muted_volume_preserves_saved_level(self, _read):
        self.assertEqual(media_level("volume"), (65, True))

    @patch("panel.subprocess.check_output", return_value="amdgpu_bl1,backlight,20728,75%,65535\n")
    def test_brightness_uses_reported_percentage_not_raw_ratio(self, _read):
        self.assertEqual(media_level("brightness"), (75, False))
