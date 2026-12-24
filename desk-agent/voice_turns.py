"""What the brain is told while the person is still speaking. Pure functions: no audio, no screen, no I/O.

A sentence arrives as partial words, then once as final words (voice_stream.py). Following MiniSkydive's
early action on partial speech and OpenDive's early decision: the agent starts on what the words already
make certain, newer words supersede older ones, actions already taken stay in the history as facts, and
the task cannot be finished while the sentence is still open. As in SGLang-Omni's listen-ahead
(sgl-project/sglang-omni#5443), nothing that cannot be undone runs on partial words: no Enter, no
submitting, no closing a window.
"""
from dataclasses import dataclass

STILL_SPEAKING = ("(The user is STILL SPEAKING. These are their words so far; the end of the sentence may still "
                  "change what they want. Do now only what these words already make certain, for example opening "
                  "the app they named or entering a calculation they have fully stated. Never guess the rest and "
                  "never finish the task yet. If nothing is certain, send one wait.)")
NEW_INSTRUCTION = "NEW INSTRUCTION from the user; it overrides the task where they conflict"
PARTIAL_RESULT = "PARTIAL: the user is still speaking; " + STILL_SPEAKING[1:-1]
NOT_FINISHED = ("NOT FINISHED: the user is still speaking, so the task is not complete yet. "
                "Wait for the rest of their words.")
WAIT_FOR_SENTENCE = ("NOT RUN: the user is still speaking. Enter, submitting and closing wait until their sentence "
                     "is finished; do the parts that can be undone first.")
QUIET_S = 6.0   # a sentence with no new words for this long is treated as finished (its final line was lost)


class Heard(str):
    """One line from the inbox: words, whether the sentence is finished, and which sentence it belongs to."""

    def __new__(cls, text, final=True, utt=None):
        obj = super().__new__(cls, text)
        obj.final, obj.utt = bool(final), utt
        return obj


def irreversible(act: dict, closes: bool) -> bool:
    """An action that must wait for the finished sentence: Enter (it submits), or closing a window."""
    keys = str(act.get("keys", "")).lower()
    text = str(act.get("text", ""))
    return closes or "enter" in keys or "return" in keys or "\n" in text or "\r" in text


def task_text(words: str, still_speaking: bool) -> str:
    return f"{words} ...\n{STILL_SPEAKING}" if still_speaking else str(words)


ALL_INSTRUCTIONS = ("Instructions so far, in the order given. Do all of them; a later one can change or replace an "
                    "earlier one. The task is finished only when every instruction that still stands is done:")
HELD_FOR_NEW_WORDS = ("NOT RUN: the user said more while you were planning this (see the latest user_message). "
                      "Re-plan against all instructions before finishing or doing anything that cannot be undone.")


def instructions_text(instructions: tuple, still_speaking: bool = False) -> str:
    """The task the brain works on: one instruction as is; several as a numbered list, all of them standing."""
    if len(instructions) == 1:
        return task_text(instructions[0], still_speaking)
    lines = "\n".join(f"{i}. {t}" for i, t in enumerate(instructions, 1))
    return f"{ALL_INSTRUCTIONS}\n{lines}" + (f" ...\n{STILL_SPEAKING}" if still_speaking else "")


def hold_for_new_words(heard_since_plan: bool, act: dict, closes: bool) -> bool:
    """A batch planned before the newest sentence still runs, except finishing and what cannot be undone."""
    return heard_since_plan and (act.get("tool") == "done" or irreversible(act, closes))


def _is_open_partial(step, utt) -> bool:
    act = step["action"]
    return act.get("tool") == "user_message" and act.get("partial") and act.get("utt") == utt


def merge_message(steps: list, heard: Heard) -> list:
    """steps with heard added. Later words of a sentence replace its earlier words when nothing happened in
    between; once an action ran, the earlier words stay as the record of why it ran."""
    base = steps[:-1] if steps and heard.utt is not None and _is_open_partial(steps[-1], heard.utt) else steps
    if heard.final:
        step = {"action": {"tool": "user_message", "text": str(heard)}, "result": NEW_INSTRUCTION}
    else:
        step = {"action": {"tool": "user_message", "text": str(heard), "partial": True, "utt": heard.utt},
                "result": PARTIAL_RESULT}
    return [*base, step]


@dataclass(frozen=True)
class Speaking:
    """The sentence still being spoken, if any."""
    utt: object = None
    words: str = ""
    at: float = 0.0

    def open(self, now: float) -> bool:
        return self.utt is not None and now - self.at < QUIET_S

    def hear(self, heard: Heard, now: float) -> "Speaking":
        if heard.final:
            return Speaking() if heard.utt == self.utt or heard.utt is None else self
        return Speaking(heard.utt, str(heard), now)
