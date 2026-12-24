"""One line per thing the person should see, appended to runtime/ui.jsonl; talk_panel.py shows it.
{"t", "kind": "heard" | "say" | "state", "text", "final"}"""
import json
import os
import time

import protect

PATH = os.path.join(protect.RUNTIME, "ui.jsonl")


def put(kind, text, final=True, path=None):
    with open(path or PATH, "a", encoding="utf-8") as f:
        f.write(json.dumps({"t": round(time.time(), 2), "kind": kind, "text": text, "final": final}, ensure_ascii=False) + "\n")
