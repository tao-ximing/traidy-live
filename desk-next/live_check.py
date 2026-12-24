"""The open stream end to end: spoken words and a changing screen go in while clicks come out, with the real model.

Everything on the screen is drawn (live_tasks.py) and nothing real is clicked. The speech is synthetic, so this says how
the stream behaves, not how well a real voice is heard.

  python live_check.py LABEL --tasks Moving Moles Change Asked --seeds 0 1 [--context 65536] [--edge 1056] [--late]

--late sends only finished sentences: what hearing the words early is worth.
"""

import argparse
import io
import json
import os
import statistics
import subprocess
import threading
import time
from contextlib import contextmanager
from pathlib import Path

from PIL import Image, ImageDraw

import live_tasks
import run
from live_client import Live
from live_shell import CLICKS, SYSTEM, Shell

HERE = Path(__file__).resolve().parent
EARS_PY = os.environ.get("DESK_AGENT_PY", "C:/Python313/python.exe")
def speak(text, path):
    """Offline Windows voice, 16 kHz."""
    if path.exists():
        return
    script = ("Add-Type -AssemblyName System.Speech; $s=New-Object System.Speech.Synthesis.SpeechSynthesizer; "
              "$f=New-Object System.Speech.AudioFormat.SpeechAudioFormatInfo(16000,[System.Speech.AudioFormat.AudioBitsPerSample]::Sixteen,"
              "[System.Speech.AudioFormat.AudioChannel]::Mono); $s.SetOutputToWaveFile($env:SAY_WAV,$f); $s.Speak($env:SAY_TEXT); $s.Dispose()")
    subprocess.run(["powershell", "-NoProfile", "-Command", script], check=True, timeout=60,
                   env={**os.environ, "SAY_WAV": str(path), "SAY_TEXT": text})


class Ears:
    """live_ears.py as a child process. `on_words(text, final)` is called from its own thread."""

    def __init__(self, log, mic=False, lang="en", keep=None, card=True):
        self.proc = subprocess.Popen([EARS_PY, "-X", "utf8", str(HERE / "live_ears.py"), *([] if mic else ["--play"]), "--lang", lang, *(["--keep", str(keep)] if keep else []), *([] if card else ["--no-card"])],
                                     stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=log, text=True, encoding="utf-8",
                                     creationflags=subprocess.CREATE_NO_WINDOW)
        self.on_words = lambda text, final: None
        self.on_state = lambda text: None
        self.ends_at = None
        self.ready = threading.Event()
        threading.Thread(target=self._read, daemon=True).start()
        if not self.ready.wait(100):
            raise RuntimeError("the ears did not start, see ears.log")

    def _read(self):
        for line in self.proc.stdout:
            m = json.loads(line)
            if "ready" in m:
                self.ready.set()
            elif "playing" in m:
                self.ends_at = time.monotonic() + m["seconds"]
            elif "state" in m:
                self.on_state(m["state"])
            else:
                self.on_words(m["text"], m["final"])

    def play(self, path):
        """Returns when the last sound of the sentence is over."""
        self.ends_at = None
        self.proc.stdin.write(f"{path}\n")
        self.proc.stdin.flush()
        while self.ends_at is None:
            time.sleep(0.01)
        time.sleep(max(0, self.ends_at - time.monotonic()))


def with_pointer(im, at):
    """The mouse pointer where the last click went, as on a real screen: the only way to see that a click was off."""
    if at is None:
        return im
    x, y = at[0] * im.width / 1000, at[1] * im.height / 1000
    k = im.width / 1056
    arrow = [(0, 0), (0, 22), (5, 17), (9, 26), (13, 24), (9, 16), (16, 16)]
    out = im.copy()
    ImageDraw.Draw(out).polygon([(x + a * k, y + b * k) for a, b in arrow], fill="white", outline="black")
    return out


class Drawn:
    """A task of live_tasks.py as the shell's world."""

    def __init__(self, task, edge):
        self.task, self.edge, self.at = task, edge, None

    def shot(self):
        im = Image.open(io.BytesIO(self.task.jpeg())).convert("RGB")
        im.thumbnail((self.edge, self.edge))
        return im

    def with_pointer(self, im):
        return with_pointer(im, self.at)

    def do(self, a):
        if a.kind not in CLICKS:
            return "this screen only takes clicks"
        self.at = a.at
        self.task.click(a.at[0] * self.task.size[0] / 1000, a.at[1] * self.task.size[1] / 1000)
        return None


class Trial:
    def __init__(self, live, task, edge, late):
        self.task, self.late, self.rows = task, late, []
        self.t0 = time.monotonic()
        self.shell = Shell(Drawn(task, edge), live, note=self.note)

    def note(self, kind, **more):
        self.rows.append(dict(t=round(time.monotonic() - self.t0, 3), kind=kind, **more))

    def run(self, ears, sounds):
        task, shell = self.task, self.shell
        ears.on_words = lambda text, final: (final or not self.late) and shell.hear(text, final)
        threads = shell.start()
        ears.play(sounds[0])
        task.start = time.monotonic()
        self.note("speech over")
        later = task.later
        while time.monotonic() - task.start < task.seconds and not task.done() and not shell.over.is_set():
            if later and task.first_click and time.monotonic() - task.first_click > later[0]:
                later = None
                ears.play(sounds[1])
                task.changed_at = time.monotonic()
                self.note("speech over")
            time.sleep(0.02)
        shell.end(threads)
        ears.on_words = lambda *_: None
        turns = [r for r in self.rows if r["kind"] == "turn"]
        first = None if task.first_click is None else round(task.first_click - task.start, 2)
        return dict(**task.score(), first=first, turns=len(turns), screens=len(shell.shown),
                    age=round(statistics.median(r["age"] for r in turns), 2) if turns else None,
                    tokens=turns[-1]["tokens"] if turns else 0, rebuilt=sum(r["rebuilt"] for r in turns),
                    bad=sum(r["kind"] == "bad" for r in self.rows), clicks=[w for _, w in task.log][:14], failed=shell.failed)


@contextmanager
def ears_on(folder, **options):
    with (folder / "ears.log").open("w", encoding="utf-8") as log:
        ears = Ears(log, **options)
        try:
            yield ears
        finally:
            ears.proc.kill()


def main():
    p = argparse.ArgumentParser()
    p.add_argument("label")
    p.add_argument("--tasks", nargs="+", default=["Moving", "Moles", "Filter", "Progress", "Change", "Asked", "Popup"])
    p.add_argument("--seeds", nargs="+", type=int, default=[0])
    p.add_argument("--context", type=int, default=32768)
    p.add_argument("--edge", type=int, default=1056)
    p.add_argument("--late", action="store_true")
    a = p.parse_args()
    out = HERE / "runtime" / "live_check" / a.label
    out.mkdir(parents=True, exist_ok=True)
    os.environ["BASALT_MAX_CONTEXT"] = str(a.context)
    sounds = {}
    for name in a.tasks:
        cls = getattr(live_tasks, name)
        sounds[name] = [out / f"{name}{n}.wav" for n in range(2 if cls.later else 1)]
        for path, text in zip(sounds[name], [cls.speech, *([cls.later[1]] if cls.later else [])]):
            speak(text, path)
    with run.service("q4", out, realtime=True) as endpoint, ears_on(out) as ears:
        warm = Live(endpoint, SYSTEM)
        warm.push(image=live_tasks.Moving(0).jpeg())
        list(warm.act(max_tokens=8))
        warm.close()
        for seed in a.seeds:
            for name in a.tasks:
                live = Live(endpoint, SYSTEM)
                trial = Trial(live, getattr(live_tasks, name)(seed), a.edge, a.late)
                row = dict(task=name, seed=seed, **trial.run(ears, sounds[name]))
                live.close()
                (out / f"{name}-{seed}.jsonl").write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in trial.rows), encoding="utf-8")
                with (out / "results.jsonl").open("a", encoding="utf-8") as f:
                    f.write(json.dumps(row) + "\n")
                print(json.dumps(row), flush=True)
                time.sleep(1.0)  # let the ears close the sentence


if __name__ == "__main__":
    main()
