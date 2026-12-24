"""Type a sentence to the running agent, as if it had been spoken: python tell.py "<text>" """
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
RT = os.environ.get("DESK_AGENT_RUNTIME", os.path.join(HERE, "runtime"))
os.makedirs(RT, exist_ok=True)
with open(os.path.join(RT, "voice_inbox.jsonl"), "a", encoding="utf-8") as f:
    f.write(json.dumps({"t": time.time(), "text": sys.argv[1], "source": "typed"}, ensure_ascii=False) + "\n")
