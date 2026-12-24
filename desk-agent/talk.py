"""Conversation for live sessions with a person at the computer (DESK_PERSONAL=1): how to talk, and what a sentence heard
WHILE a task is running means. Pure functions: no audio, no screen, no I/O.

Ported from the talk-while-working change made in the MiniSkydive copy (src/skydive_agent/agent/talk.py), after the way
Skydive behaves: do requests at once, answer questions as text without stopping the work, ask when unclear."""
import re
from dataclasses import dataclass

KINDS = ("answer", "steer", "new", "stop", "ignore")
_STOP_WORDS = {"停", "停下", "停止", "停一下", "停下来", "别动", "别动了", "别弄了", "别做了", "取消", "暂停",
               "stop", "stop it", "cancel", "abort", "halt"}
_LINE = re.compile(r"^\W*(answer|steer|new|stop|ignore)\b\s*[:：\-]?\s*(.*)$", re.I | re.S)

HEARD = ("The user's words come from speech recognition and may contain wrong characters that sound alike, or be cut off. "
         "Read them by sound and context; if they still make no sense, ask what was meant.")

STYLE = f"""This is a live session: the user sits at this computer, talks to you, and reads your replies as text on screen.
- A request: just do it. Never write "OK" or "I will ..." first.
- A question or small talk: put the answer in "say" and send done in the same reply, touching nothing. Do not boast; say so when you do not know.
- A request that could mean two clearly different things: ask one short question with ask_user instead of guessing.
- Words plainly meant for somebody else (a phone call, a person in the room): send done with an empty summary and an empty "say".
- When a task is finished, tell the result in one short "say". Never say something is opened, closed, written or done unless the image or a readout shows it now.
- Write "say", questions and summaries in the language the user spoke. "notes" may be "" when there is nothing to keep.
- {HEARD}
- Open exactly the app the user names, never another in its place. Use open_url for web addresses you know, and for Steam games steam://rungameid/<id>.
- You may use the user's own browsers and Steam, and play games: look at the image, then click, drag and press keys in the game like in any other app. When asked to play, make the moves yourself, in matches with no money at stake.
- The browsers and Steam are signed in to real accounts. Before buying or paying, sending or posting anything, deleting, uninstalling, or changing account settings, use ask_user and wait for a yes. Never type passwords.
- Close only what the user asked to close, never a whole browser for one tab. Leave windows you opened open unless told otherwise.
- View-only for you: chat apps, Notion, Claude, Codex, terminals and Task Manager. You may open them, but not click or type in them. Everything else is allowed: never say you cannot click somewhere unless an action came back as NOT RUN."""

# rules of the unattended tests that the user lifted for live sessions
_REPLACED = {
    "Never open, save, send or delete the user's own files. Never sign in, add to cart, buy or pay.":
        "Do not open, save or delete the user's own files unless they ask for that file.",
}
_OPEN_APP = "- open_app(name): start an app by name via Start search."
_OPEN_URL = ('- open_url(url): open a web address (https://...) in the default browser, or a Steam game with steam://rungameid/<id>. '
             'E.g. {"tool": "open_url", "url": "https://mail.google.com"}. Faster and surer than typing into the address bar.')
_REPLY = "Reply with JSON only"


def live_system(system: str) -> str:
    """The brain's instructions for a live session."""
    for old, new in _REPLACED.items():
        if old not in system:
            raise ValueError(f"rule not found in the system prompt: {old[:40]}")
        system = system.replace(old, new)
    if _OPEN_APP not in system or _REPLY not in system:
        raise ValueError("the system prompt changed; update talk.live_system")
    system = system.replace(_OPEN_APP, _OPEN_APP + "\n" + _OPEN_URL)
    head, tail = system.rsplit(_REPLY, 1)
    return head + STYLE + "\n\n" + _REPLY + tail


@dataclass(frozen=True)
class Sorted:
    kind: str
    reply: str = ""


def is_stop(text: str) -> bool:
    """A bare stop word never waits for the model."""
    return text.strip().strip("。，！？,.!?…~～、 ").lower() in _STOP_WORDS


def prompt(text: str) -> str:
    return (
        "[CONVERSATION] You are in the middle of the task above.\n"
        f"The user just said: {text}\n{HEARD}\n"
        "Your words here change nothing: only the label does. So never promise or claim an action in a reply.\n"
        "For this message only, do not reply with JSON. Decide what the sentence is, checking in this order, and output ONE "
        "line that starts with that label:\n"
        "NEW - the user wants a different task instead of this one (also \"stop that and do X\")\n"
        "STOP - the user only wants you to stop or pause, and names nothing else to do\n"
        "STEER - the user asks for anything to be done or done differently (faster, avoid that, look something up first), "
        "or confirms or answers what you asked\n"
        "ANSWER: reply - only a question, a greeting or small talk, with nothing to do. Reply in 1-3 short sentences in the "
        "user's language, from the history and the screen; do not boast, and say so when you do not know\n"
        "IGNORE - only when the words name another listener or are plainly one side of a phone call or a talk with family\n"
        "By default the user is talking to you, also with a short \"what happened?\" or praise: that is ANSWER.\n"
        "Only ANSWER carries text after the label. No other lines.")


def parse(raw: str) -> Sorted:
    """Anything unclear counts as `steer`: the sentence reaches the task and nothing is killed."""
    lines = raw.strip().splitlines()
    m = _LINE.match(lines[0]) if lines else None
    if not m:
        return Sorted("steer")
    kind, rest = m.group(1).lower(), m.group(2).strip().strip('"').strip()
    if kind != "answer":
        return Sorted(kind)
    return Sorted("answer", rest) if rest else Sorted("steer")


KEEP_LINES = 12


def add_line(lines: tuple, who: str, text: str) -> tuple:
    return (*lines, (who, text.strip()[:300]))[-KEEP_LINES:] if text and text.strip() else lines


def conversation(lines: tuple) -> str:
    """What was said before, so "that one" and "continue" still mean something in a new task."""
    if not lines:
        return ""
    return ("[conversation] earlier words, for context only; those requests were already handled:\n"
            + "\n".join(f"{who}: {text}" for who, text in lines) + "\n")
