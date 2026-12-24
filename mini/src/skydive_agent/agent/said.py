"""What the user says while a task is running.

It does not stop the work: it becomes part of the task, and every later step and check reads it. Only a whole sentence that
means nothing but "stop" stops, without asking a model.
"""
from __future__ import annotations

import re

_MARKS = re.compile(r"[\s。，！？、,.!?…~～]+")
_STOP = re.compile(
    r"(?:先|快|赶紧|马上|你|我|请|那|好了?|行了?|哎|诶|喂|嗯|呃)*"
    r"(?:停+|停下|停下来|停止|停一下|停一停|暂停|暂停一下|打住|住手|等+|等等|等下|等一下|等一等|等一会儿?|等会儿?|稍等|稍等一下"
    r"|别动|不要动|别弄了?|别做了|别搞了|不要弄了|不要做了|不做了|不弄了|取消|算了)"
    r"(?:吧|啊|呀|哦|了|先|停|嘛|嗯|呃)*"
    r"|(?:please)?(?:stop|stopit|stopnow|wait|waitaminute|waitasecond|holdon|holdonasecond|pause|cancel|cancelthat|halt|nevermind)(?:please)?",
    re.IGNORECASE,
)
_HEARD_FOR_STOP = re.compile(r"你?停[个额]")  # what the recognizer makes of a lone, short 停; as a whole sentence it means nothing else
_GO_ON = re.compile(r"(?:你|请|好|好的|那|可以)*(?:继续|继续吧|继续做|继续弄|接着|接着做|接着弄|接着来)(?:吧|啊|呀|了)*|(?:please)?(?:continue|goon|carryon|resume)(?:please)?", re.IGNORECASE)

MORE = "The user has said something more, see the goal. Do what it asks for, or answer it with `say`."
_SINCE = (
    "While you were working the user has said the following. It belongs to this task; where it conflicts with something earlier, "
    "the later words count. Answer a question with `say` and go on with the work:"
)
_AGAIN = "(The user had stopped this and now says to go on. Look at what is already done and do only the rest.)"
_NOT_STOPPED = "(The work was held for a moment while the user said this. Look at what is already done and do only the rest.)"


def answer_in(goal: str) -> str:
    """Names the language of the user's last words, next to them. Told only once in the system prompt, or not at all, the model
    goes on in the language of what it remembers of earlier sessions."""
    lines = [line for line in goal.splitlines() if line.strip() and not line.startswith("(") and line != _SINCE]
    last = lines[-1] if lines else ""
    signs, words = len(re.findall(r"[\u4e00-\u9fff]", last)), re.findall(r"[^\W\d_]+", re.sub(r"[\u4e00-\u9fff]", " ", last))
    if signs and signs >= len(words):
        language = "Chinese"
    elif words and "".join(words).isascii():
        language = "English"
    else:
        return "Every `say` is in the language of the user's last words, whatever language earlier messages are in."
    return f"The user is speaking {language} now: every `say` is in {language}, whatever language earlier messages are in."


def just_said(text: str) -> str:
    """A sentence for the answer that is being written while it is spoken."""
    return (f"The user has just said, while you were answering:\n- {text.strip()}\nIt belongs to the task; where it conflicts with something "
            f"earlier, the later words count. Now give the whole answer again, in the form asked for above.\n{answer_in(text)}")


def means_stop(text: str) -> bool:
    plain = _MARKS.sub("", text)
    return bool(_STOP.fullmatch(plain) or _HEARD_FOR_STOP.fullmatch(plain))


def means_go_on(text: str) -> bool:
    return bool(_GO_ON.fullmatch(_MARKS.sub("", text)))


def taken_up_again(goal: str) -> str:
    return f"{goal}\n{_AGAIN}"


def stops_at_once(text: str) -> bool:
    """While the sentence is still being spoken. A single 等 begins too many others, and stopping ends a running command."""
    plain = _MARKS.sub("", text)
    return bool(_STOP.fullmatch(plain)) and plain != "等"


def not_stopped(goal: str, text: str) -> str:
    """The stop was only the beginning of a longer sentence: the task goes on, with that sentence."""
    return "\n".join([goal, _SINCE, f"- {text}", _NOT_STOPPED])


class Said:
    """The sentences of one task, and how many of them the model has been given."""

    def __init__(self) -> None:
        self._words: tuple[str, ...] = ()
        self._given = 0

    def __len__(self) -> int:
        return len(self._words)

    @property
    def unheard(self) -> bool:
        return self._given < len(self._words)

    def add(self, text: str) -> None:
        self._words = (*self._words, text.strip())

    def heard(self, count: int) -> None:
        """`count` more sentences went into an answer while it was being written."""
        self._given = min(len(self._words), self._given + count)

    def with_goal(self, goal: str) -> str:
        """The goal as the next question to the model has to state it."""
        self._given = len(self._words)
        return "\n".join([goal, _SINCE, *(f"- {w}" for w in self._words)]) if self._words else goal

    def asked(self, goal: str) -> str:
        """The same with the language to answer in, for a question to the model; what is kept as the goal stays without it."""
        whole = self.with_goal(goal)
        return f"{whole}\n{answer_in(whole)}"
