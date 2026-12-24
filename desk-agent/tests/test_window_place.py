"""Window placement on the monitor the agent sees; no real window is touched."""
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import window_place as wp

W, H = 3440, 1440


class Place(unittest.TestCase):
    def test_share_seen(self):
        self.assertEqual(wp.seen_share((3440, 0, 6000, 1440), W, H), 0.0)      # second monitor
        self.assertEqual(wp.seen_share((-8, -8, 3448, 1408), W, H) > 0.9, True)   # maximized on the main one
        self.assertEqual(wp.seen_share((-32000, -32000, -31840, -31972), W, H), 0.0)
        self.assertEqual(wp.seen_share((5, 5, 5, 5), W, H), 0.0)

    def test_same_size_centred_and_cut_to_screen(self):
        self.assertEqual(wp.placed((3500, 10, 4500, 810), W, H), (1220, 320, 1000, 800))
        self.assertEqual(wp.placed((3440, 0, 8440, 2000), W, H), (0, 0, W, H))

    def _run(self, rects, zoomed):
        u = mock.Mock()
        u.GetSystemMetrics.side_effect = lambda i: (W, H)[i]
        u.IsZoomed.return_value = zoomed
        with mock.patch.object(wp, "user32", u), mock.patch.object(wp, "rect_of", side_effect=rects):
            return wp.bring_to_main_screen(1), u

    def test_window_already_seen_is_left_alone(self):
        moved, u = self._run([(100, 100, 900, 900)], False)
        self.assertFalse(moved)
        u.SetWindowPos.assert_not_called()

    def test_window_on_other_monitor_is_moved_and_stays_maximized(self):
        moved, u = self._run([(3432, -8, 6008, 1408), (3600, 100, 4600, 900), (0, 0, W, H)], True)
        self.assertTrue(moved)
        u.SetWindowPos.assert_called_once()
        self.assertEqual([c.args[1] for c in u.ShowWindow.call_args_list], [wp.SW_RESTORE, wp.SW_MAXIMIZE])


if __name__ == "__main__":
    unittest.main()
