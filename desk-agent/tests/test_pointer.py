"""Ported from Opensky test/pointer.test.js and test/input-guard.test.js (MIT). One fake pointer, moved by the
agent and by a hand. No desktop: user32 is replaced, nothing real moves."""
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import input_guard as ig  # noqa: E402

TARGET = (500, 300)


class Desk:
    def __init__(self, hand=None, pressing=None):
        self.at = (10, 20); self.log = []; self.waits = 0
        self.hand = hand or (lambda d, n: None)
        self.pressing_fn = pressing or (lambda d: False)
        u = mock.Mock()
        u.SetCursorPos.side_effect = self.move
        u.ClipCursor.side_effect = lambda area: self.log.append(("unpin",) if area is None else ("pin",))
        self.patches = [mock.patch.object(ig, "user32", u), mock.patch.object(ig, "cursor", lambda: self.at),
                        mock.patch.object(ig, "pressing", lambda: self.pressing_fn(self))]

    def move(self, x, y):
        self.at = (x, y); self.log.append(("move", x, y))

    def delay(self, s):
        self.waits += 1; self.hand(self, self.waits)

    def borrow(self, check, act):
        for p in self.patches:
            p.start()
        try:
            return ig.borrow(*TARGET, check, act, delay=self.delay)
        finally:
            for p in self.patches:
                p.stop()


fine = lambda: None  # noqa: E731


class Pointer(unittest.TestCase):
    def test_a_click_borrows_the_mouse_and_puts_it_back(self):
        d = Desk()
        d.borrow(fine, lambda: d.log.append(("click",) + d.at))
        self.assertEqual(d.log, [("move", 500, 300), ("pin",), ("click", 500, 300), ("unpin",), ("move", 10, 20)])

    def test_a_moving_hand_does_not_stop_the_click_and_keeps_its_movement(self):
        def hand(d, n):
            d.at = (d.at[0] + 40, d.at[1] - 5)
        d = Desk(hand=hand)
        clicks = []
        d.borrow(fine, lambda: clicks.append(d.at))
        self.assertEqual(clicks, [TARGET])            # back on target first, one click
        self.assertEqual(d.at, (50, 15))               # the hand's later movement is kept

    def test_stop_while_borrowed_sends_no_click_and_gives_it_back(self):
        d = Desk(); n = [0]

        def check():
            n[0] += 1
            if n[0] == 2:
                raise RuntimeError("Cancelled")
        with self.assertRaises(RuntimeError):
            d.borrow(check, lambda: self.fail("clicked"))
        self.assertEqual(d.at, (10, 20))

    def test_a_failed_click_is_not_repeated_and_always_lets_go(self):
        d = Desk(); clicks = [0]

        def act():
            clicks[0] += 1; raise OSError("blocked")
        with self.assertRaises(OSError):
            d.borrow(fine, act)
        self.assertEqual(clicks[0], 1)
        self.assertEqual(d.at, (10, 20))
        self.assertEqual([e[0] for e in d.log], ["move", "pin", "unpin", "move"])

    def test_a_late_position_never_throws_the_mouse_across_the_screen(self):
        d = Desk()
        d.patches[1] = mock.patch.object(ig, "cursor", lambda: (10, 20) if d.log and d.log[-1][0] == "unpin" else d.at)
        d.borrow(fine, lambda: None)
        self.assertEqual(d.log[-1], ("move", 10, 20))

    def test_it_waits_for_a_drag_to_end_and_gives_up_without_touching_the_mouse(self):
        d = Desk(pressing=lambda d: d.waits < 3)
        d.borrow(fine, lambda: d.log.append(("click",)))
        self.assertIn(("click",), d.log)
        stuck = Desk(pressing=lambda d: True)
        with self.assertRaises(ig.TookControl):
            stuck.borrow(fine, lambda: self.fail("clicked"))
        self.assertEqual(stuck.log, [])


class Keys(unittest.TestCase):
    def test_gamepad_state_cannot_masquerade_as_typing_or_mask_real_keys(self):
        held = set(range(0xC3, 0xDB))
        with mock.patch.object(ig, "_held", lambda vk: vk in held):
            self.assertFalse(ig.typing())
            for key in (8, 13, 16, 27, 65, 0xC0, 0xDB, 0xDE):
                held.add(key); self.assertTrue(ig.typing()); held.discard(key)

    def test_own_input_is_not_a_takeover_but_a_held_key_after_it_is(self):
        m = ig._Monitor()
        with mock.patch.object(ig, "typing", return_value=True), mock.patch.object(ig, "pressing", return_value=False):
            with ig.own():
                pass
            ig._m, saved = m, ig._m
            try:
                m.own_until = ig.time.monotonic() + 10; m.poll(); self.assertEqual(m.touches, 0)
                m.own_until = 0; m.poll(); self.assertEqual(m.touches, 1)
            finally:
                ig._m = saved


if __name__ == "__main__":
    unittest.main()
