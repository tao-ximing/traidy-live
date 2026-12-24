"""take: print the sentences heard since the last take (one line) and advance the cursor.
wait: block until a new sentence arrives, print it, advance."""
import json, os, sys, time
HERE = os.path.dirname(os.path.abspath(__file__))
RT = os.environ.get("DESK_AGENT_RUNTIME", os.path.join(HERE, "runtime")); os.makedirs(RT, exist_ok=True)
INBOX, CUR = os.path.join(RT, "voice_inbox.jsonl"), os.path.join(RT, "voice_inbox.cursor")

def take():
    pos = int(open(CUR).read()) if os.path.exists(CUR) else 0
    if not os.path.exists(INBOX):
        return ""
    with open(INBOX, encoding="utf-8") as f:
        f.seek(pos); data = f.read(); new = f.tell()
    open(CUR, "w").write(str(new))
    return " ".join(json.loads(l)["text"] for l in data.splitlines() if l.strip())

if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    if sys.argv[1] == "take":
        print(take())
    elif sys.argv[1] == "skip":  # ignore everything said so far
        open(CUR, "w").write(str(os.path.getsize(INBOX) if os.path.exists(INBOX) else 0))
    else:
        while True:
            t = take()
            if t:
                print(t); break
            time.sleep(0.2)
