"""How partial and final words of a sentence enter the brain's history."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import voice_turns as vt  # noqa: E402

ACT = {"action": {"tool": "open_app", "name": "Calculator"}, "result": "opened"}


class Merge(unittest.TestCase):
    def test_newer_words_replace_older_when_nothing_ran(self):
        s = vt.merge_message([], vt.Heard("open calculator", final=False, utt=0))
        s = vt.merge_message(s, vt.Heard("open calculator and work out", final=False, utt=0))
        self.assertEqual([x["action"]["text"] for x in s], ["open calculator and work out"])

    def test_words_that_led_to_an_action_stay(self):
        s = vt.merge_message([], vt.Heard("open calculator", final=False, utt=0)) + [ACT]
        s = vt.merge_message(s, vt.Heard("open calculator and work out 2 times 3", final=True, utt=0))
        self.assertEqual([x["action"]["tool"] for x in s], ["user_message", "open_app", "user_message"])
        self.assertEqual(s[-1]["result"], vt.NEW_INSTRUCTION)
        self.assertNotIn("partial", s[-1]["action"])

    def test_final_replaces_its_own_partial_only(self):
        s = vt.merge_message([], vt.Heard("first sentence words", final=False, utt=0))
        s = vt.merge_message(s, vt.Heard("other sentence", final=True, utt=1))
        self.assertEqual(len(s), 2)

    def test_typed_message_without_sentence_id(self):
        s = vt.merge_message([], vt.Heard("typed"))
        self.assertEqual(s[-1]["result"], vt.NEW_INSTRUCTION)

    def test_input_list_is_not_changed(self):
        steps = [ACT]
        vt.merge_message(steps, vt.Heard("x y z", final=False, utt=3))
        self.assertEqual(steps, [ACT])


class Irreversible(unittest.TestCase):
    def test_enter_newline_and_close_wait(self):
        self.assertTrue(vt.irreversible({"tool": "key", "keys": "Enter"}, False))
        self.assertTrue(vt.irreversible({"tool": "type", "text": "query\n"}, False))
        self.assertTrue(vt.irreversible({"tool": "click", "ref": "e1"}, True))

    def test_typing_and_clicking_go_ahead(self):
        self.assertFalse(vt.irreversible({"tool": "type", "text": "1234*56"}, False))
        self.assertFalse(vt.irreversible({"tool": "key", "keys": "ctrl+l"}, False))
        self.assertFalse(vt.irreversible({"tool": "open_app", "name": "Calculator"}, False))


class SpeakingState(unittest.TestCase):
    def test_open_until_final(self):
        sp = vt.Speaking().hear(vt.Heard("open calc", final=False, utt=0), now=10.0)
        self.assertTrue(sp.open(11.0))
        sp = sp.hear(vt.Heard("open calc and add", final=True, utt=0), now=12.0)
        self.assertFalse(sp.open(12.0))

    def test_lost_final_closes_after_quiet(self):
        sp = vt.Speaking().hear(vt.Heard("open calc", final=False, utt=0), now=10.0)
        self.assertFalse(sp.open(10.0 + vt.QUIET_S + 0.1))

    def test_task_text_marks_unfinished_words(self):
        self.assertIn("STILL SPEAKING", vt.task_text("open calc", True))
        self.assertEqual(vt.task_text("open calc", False), "open calc")


if __name__ == "__main__":
    unittest.main()


class Instructions(unittest.TestCase):
    def test_one_instruction_is_the_task(self):
        self.assertEqual(vt.instructions_text(("Open Word.",)), "Open Word.")

    def test_several_are_numbered_and_all_stand(self):
        t = vt.instructions_text(("Open Word.", "Put it left.", "Wait, title first."))
        self.assertIn("1. Open Word.\n2. Put it left.\n3. Wait, title first.", t)
        self.assertIn("every instruction", t)

    def test_last_one_still_being_spoken(self):
        t = vt.instructions_text(("Open Word.", "Put it"), still_speaking=True)
        self.assertTrue(t.endswith(vt.STILL_SPEAKING))


class HoldForNewWords(unittest.TestCase):
    def test_reversible_actions_still_run(self):
        self.assertFalse(vt.hold_for_new_words(True, {"tool": "click"}, closes=False))

    def test_done_enter_and_close_wait_for_a_replan(self):
        self.assertTrue(vt.hold_for_new_words(True, {"tool": "done"}, closes=False))
        self.assertTrue(vt.hold_for_new_words(True, {"tool": "key", "keys": "enter"}, closes=False))
        self.assertTrue(vt.hold_for_new_words(True, {"tool": "key", "keys": "alt+f4"}, closes=True))

    def test_nothing_new_nothing_held(self):
        self.assertFalse(vt.hold_for_new_words(False, {"tool": "done"}, closes=False))
