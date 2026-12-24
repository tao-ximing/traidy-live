"""Spoken tasks end to end on the real desktop: synthesized speech -> voice_stream -> stream_agent.

  python voice_trial.py LABEL [--only V1,V3] [--modes final,partial]

Each case is spoken once with finished sentences only ("final") and once with partial words too
("partial"), so the two can be compared: seconds from the start of speech to the first action and to
done, and whether the answer is right. Speech comes from the Windows synthesizer (an offline English
voice); it is fed to the recognizer at real-time pace, as a microphone would. The brain is whatever
BRAIN_URL / BRAIN_MODEL point at (desk-next/desktop_bench.py voice sets the local model).
Output: runtime/voice_<LABEL>/ with one log per run (each line stamped with seconds since speech began),
results.json and results.md.
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import wave

import bench
import voice_stream as vs

HERE = os.path.dirname(os.path.abspath(__file__))
RT = os.path.join(HERE, "runtime")
CALC = "calculatorapp.exe|applicationframehost.exe"
CASES = [
    {"id": "V1", "allow": CALC, "expect": r"68,?315",
     "say": "Open Calculator and work out 1234 times 56, minus 789. Tell me the result, then close Calculator."},
    {"id": "V2", "allow": "msedge.exe", "web": True, "expect": r"5,?\d{3},?\d{3}|5\.\d+ ?million",
     "say": "In the browser, find the population of Melbourne on English Wikipedia, and tell me the number."},
    {"id": "V3", "allow": CALC, "expect": r"\b200\b", "reject": r"\b100\b",
     "say": "Open Calculator and work out 25 times 4. No, wait, make that 25 times 8. "
            "Tell me the result, then close Calculator."},
]
LINE = re.compile(r"^\d\d:\d\d:\d\d (\w+)\s+(.*)$")


def synth(text, path):
    """Offline English speech, 16 kHz mono 16-bit, from the Windows synthesizer."""
    if os.path.exists(path):
        return path
    script = ("Add-Type -AssemblyName System.Speech; $s=New-Object System.Speech.Synthesis.SpeechSynthesizer; "
              "$s.SelectVoice('Microsoft Zira Desktop'); "
              "$f=New-Object System.Speech.AudioFormat.SpeechAudioFormatInfo(16000,"
              "[System.Speech.AudioFormat.AudioBitsPerSample]::Sixteen,[System.Speech.AudioFormat.AudioChannel]::Mono); "
              "$s.SetOutputToWaveFile($env:TRIAL_WAV,$f); $s.Speak($env:TRIAL_TEXT); $s.SetOutputToNull()")
    subprocess.run(["powershell", "-NoProfile", "-Command", script], check=True, timeout=60,
                   env={**os.environ, "TRIAL_WAV": path, "TRIAL_TEXT": text})
    return path


def seconds(path):
    with wave.open(path) as w:
        return w.getnframes() / w.getframerate()


class Stamped(threading.Thread):
    """Reads the agent's output and stamps each line with seconds since t0 (set when speech starts)."""

    def __init__(self, proc):
        super().__init__(daemon=True)
        self.proc, self.lines, self.t0, self.ready = proc, [], None, threading.Event()

    def run(self):
        for raw in self.proc.stdout:
            line = raw.rstrip("\n")
            t = None if self.t0 is None else round(time.perf_counter() - self.t0, 2)
            self.lines.append((t, line))
            if " READY " in line or line.split()[1:2] == ["READY"]:
                self.ready.set()


def score(case, lines, speech_s):
    """First action, done, the answer, and whether it is right."""
    events = [(t, m.group(1), m.group(2)) for t, line in lines if t is not None and (m := LINE.match(line))]
    first = next((t for t, k, _ in events if k == "ACT"), None)
    done = next(((t, x) for t, k, x in events if k == "DONE"), (None, ""))
    said = " ".join(x for _, k, x in events if k in ("SAY", "DONE"))
    answer = done[1] + " " + said
    right = bool(re.search(case["expect"], answer))
    rejected = bool(case.get("reject") and re.search(case["reject"], done[1]))   # for a human to look at, not scored
    return {"first_action_s": first, "done_s": done[0], "speech_s": round(speech_s, 2),
            "done_after_speech_s": None if done[0] is None else round(done[0] - speech_s, 2),
            "partials": sum(1 for _, k, _x in events if k == "HEARING"),
            "actions": sum(1 for _, k, _x in events if k == "ACT"), "answer": done[1][:300], "right": right, "reject_seen": rejected,
            "errors": [x[:120] for _, k, x in events if k in ("ERROR", "BRAKE")]}


def run_case(case, mode, rec, out):
    if case.get("web"):
        bench.test_browser()
    else:
        bench.hide_test_browser()
    wav = synth(case["say"], os.path.join(out, f"{case['id']}.wav"))
    idle = str(round(seconds(wav) + 15))   # the first finished sentence only arrives after the whole recording
    args = [sys.executable, "stream_agent.py", "--allow", case["allow"], "--idle-exit", idle, "--max", "40"]
    if case.get("web"):
        args.append("--shop")
    proc = subprocess.Popen(args, cwd=HERE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                            encoding="utf-8", errors="replace", env={**os.environ, "PYTHONIOENCODING": "utf-8"})
    reader = Stamped(proc); reader.start()
    if not reader.ready.wait(40):
        proc.kill(); raise RuntimeError("agent did not report READY")
    reader.t0 = time.perf_counter()
    vs.listen(vs.wav_chunks(wav), rec, partials=(mode == "partial"))
    try:
        proc.wait(timeout=300)
    except subprocess.TimeoutExpired:
        proc.kill(); reader.lines.append((None, "ERROR  trial timeout after 300 s"))
    reader.join(5)
    with open(os.path.join(out, f"{case['id']}_{mode}.log"), "w", encoding="utf-8") as f:
        f.write("\n".join(f"{'' if t is None else f'{t:7.2f}'} {line}" for t, line in reader.lines))
    shutil.copy(os.path.join(RT, "stream_session.json"), os.path.join(out, f"{case['id']}_{mode}.json"))
    return {"id": case["id"], "mode": mode, **score(case, reader.lines, seconds(wav))}


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser()
    p.add_argument("label")
    p.add_argument("--only")
    p.add_argument("--modes", default="final,partial")
    p.add_argument("--asr", default="sherpa-zipformer-en", help="the synthesized speech is English")
    a = p.parse_args()
    out = os.path.join(RT, f"voice_{a.label}"); os.makedirs(out, exist_ok=True)
    rec = vs.recognizer(a.asr)
    rows = []
    for case in CASES:
        if a.only and case["id"] not in a.only.split(","):
            continue
        for mode in a.modes.split(","):
            r = run_case(case, mode, rec, out); rows.append(r)
            print(json.dumps(r, ensure_ascii=False), flush=True)
            time.sleep(2)
    json.dump(rows, open(os.path.join(out, "results.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    with open(os.path.join(out, "results.md"), "w", encoding="utf-8") as f:
        f.write(f"# voice {a.label}\n\n| case | mode | speech s | first action s | done s | done after speech s | partials | actions | right | answer |\n"
                "|---|---|---:|---:|---:|---:|---:|---:|---|---|\n")
        for r in rows:
            f.write(f"| {r['id']} | {r['mode']} | {r['speech_s']} | {r['first_action_s']} | {r['done_s']} | {r['done_after_speech_s']} | "
                    f"{r['partials']} | {r['actions']} | {'yes' if r['right'] else 'NO'} | {' '.join(r['answer'].replace('|', '/').split())[:160]} |\n")
    print("results:", os.path.join(out, "results.md"))


if __name__ == "__main__":
    main()
