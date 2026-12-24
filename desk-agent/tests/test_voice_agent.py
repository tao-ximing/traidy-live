"""stream_agent's handling of partial and final words, on a stand-in agent (no screen, no brain)."""
import os
import queue
import sys
import unittest
from types import SimpleNamespace

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import stream_agent as sa  # noqa: E402
import voice_turns as vt  # noqa: E402


def agent(task_utt=None):
    import threading
    return SimpleNamespace(msgs=queue.Queue(), steps=[], task="t", task_utt=task_utt, seen=[], save=lambda: None,
                           speaking=vt.Speaking(), instructions=("t",), heard=threading.Event())


class OnText(unittest.TestCase):
    def test_partial_words_queue_without_interrupting(self):
        import threading
        a = agent(); a.heard_at = None; a.interrupt = threading.Event(); a.new_words = threading.Event()
        a.stop_now = threading.Event()
        sa.Agent.on_text(a, "open calculator", "voice", final=False, utt=0)
        self.assertFalse(a.interrupt.is_set()); self.assertTrue(a.new_words.is_set()); self.assertEqual(a.msgs.qsize(), 1)
        sa.Agent.on_text(a, "open calculator and add two", "voice", final=True, utt=0)
        self.assertFalse(a.interrupt.is_set()); self.assertTrue(a.heard.is_set())   # the running call finishes

    def test_stop_interrupts(self):
        import threading
        a = agent(); a.heard_at = None; a.interrupt = threading.Event(); a.new_words = threading.Event()
        a.stop_now = threading.Event()
        sa.Agent.on_text(a, "Stop.", "typed")
        self.assertTrue(a.interrupt.is_set()); self.assertTrue(a.stop_now.is_set())

    def test_words_after_stop_are_kept(self):
        import threading
        a = agent(); a.heard_at = None; a.interrupt = threading.Event(); a.new_words = threading.Event()
        a.stop_now = threading.Event()
        sa.Agent.on_text(a, "Make the answer red.", "typed", utt=1)
        sa.Agent.on_text(a, "Stop.", "typed", utt=2)
        sa.Agent.on_text(a, "Continue.", "typed", utt=3)
        sa.Agent.take_messages(a, until_stop=True)
        self.assertEqual([s["action"]["text"] for s in a.steps], ["Make the answer red."])
        self.assertEqual(str(a.msgs.get()), "Continue.")


class TakeMessages(unittest.TestCase):
    def test_words_of_the_task_sentence_update_the_task(self):
        a = agent(task_utt=0); a.instructions = ("open calculator",)
        a.msgs.put(vt.Heard("open calculator and work out", final=False, utt=0))
        sa.Agent.take_messages(a)
        self.assertIn("STILL SPEAKING", a.task); self.assertEqual(a.steps, [])
        a.msgs.put(vt.Heard("open calculator and work out 2 times 3", final=True, utt=0))
        sa.Agent.take_messages(a)
        self.assertEqual(a.task, "open calculator and work out 2 times 3"); self.assertIsNone(a.task_utt)

    def test_a_later_sentence_becomes_an_instruction(self):
        a = agent()
        a.msgs.put(vt.Heard("no wait make that", final=False, utt=1))
        a.msgs.put(vt.Heard("no wait make that 25 times 8", final=True, utt=1))
        sa.Agent.take_messages(a)
        self.assertEqual([s["result"] for s in a.steps], [vt.NEW_INSTRUCTION])
        self.assertIn("1. t\n2. no wait make that 25 times 8", a.task)   # partial words do not join the list

    def test_typed_text_still_works(self):
        a = agent()
        a.msgs.put("typed words")
        sa.Agent.take_messages(a)
        self.assertEqual(a.steps[0]["action"]["text"], "typed words")

    def test_done_is_held_while_speaking(self):
        a = agent(task_utt=0)
        self.assertTrue(sa.Agent.still_speaking(a))
        a.task_utt = None
        self.assertFalse(sa.Agent.still_speaking(a))


if __name__ == "__main__":
    unittest.main()
