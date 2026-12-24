"""Experiment: Gemini plans once, streaming Holo does every step.

  python holo_exp.py <label> --only O3,N1,...

For each bench task: one Gemini call splits it into sub-goals; holo_stream runs them in order (every action through
executor.run, so all guards apply). Records the plan time, every Holo step's time and the answers, for grading.
"""
import json
import os
import sys
import time

import requests

import bench
import brain_stream as bs
import holo_stream as hsm
import input_guard as ig
from senses import ScreenWatcher

PLAN = """You plan for a fast GUI "hands" model on Windows 11. The hands see the window in front and can: open_app(name),
click, double-click, type, press keys (shortcuts), scroll, wait, find_text(query) (search the whole page text), and answer. They are good at one concrete step on one
screen, weak at judgement. Split the task into short, concrete sub-goals, in order. Rules:
- Each sub-goal is one thing in one app or page, e.g. "In Excel, click cell A1 and type 7, press enter, ...".
- Give exact URLs, cell names, keys and texts to type; in a browser go to an address with ctrl+l, type it, press enter.
- When a fact is needed, the sub-goal says: "use find_text to find X, then answer with the exact value as written".
- To close a document without saving: ctrl+w, then click Don't save; then close the app if it is still open.
- Never sign in, add to cart or pay.
Reply with JSON only: {"subgoals": ["...", "..."]}"""


def plan(task):
    t0 = time.perf_counter()
    r = bs.HTTP.post(bs.GEMINI_URL, headers={"Authorization": "Bearer " + os.environ["GEMINI_API_KEY"]}, timeout=60, json={
        "model": bs.STRONG_MODEL, "temperature": 0.0, "reasoning_effort": "low",
        "messages": [{"role": "system", "content": PLAN}, {"role": "user", "content": task}]})
    r.raise_for_status()
    text = r.json()["choices"][0]["message"]["content"]
    goals = json.loads(text[text.find("{"):text.rfind("}") + 1])["subgoals"]
    return goals, round(time.perf_counter() - t0, 2)


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    label = sys.argv[1]
    only = set(sys.argv[sys.argv.index("--only") + 1].split(",")) if "--only" in sys.argv else None
    out = os.path.join(bench.RT, f"holo_{label}"); os.makedirs(out, exist_ok=True)
    ig.start()
    watcher = ScreenWatcher(); watcher.start(); time.sleep(0.5)
    rows = []
    for t in bench.TASKS:
        if only and t["id"] not in only:
            continue
        if t.get("web"):
            bench.test_browser()
        else:
            bench.hide_test_browser()
        lines = []
        log = lambda s: (lines.append(s), print(s, flush=True))  # noqa: E731
        t0 = time.perf_counter()
        goals, plan_s = plan(t["task"])
        log(f"{t['id']} plan ({plan_s} s): " + json.dumps(goals, ensure_ascii=False))
        ctx = hsm.make_ctx(watcher, t["allow"], shop=bool(t.get("web")), readonly=bool(t.get("readonly")))
        answers, steps, walls, ok = [], 0, [], True
        for g in goals:
            log(f" goal: {g}")
            ans, n, ts = hsm.run_goal(g, ctx, max_steps=15, log=log)
            steps += n; walls += [x["wall_s"] for x in ts]
            answers.append(ans)
            if ans is None or ans.upper().startswith(("FAILED", "STUCK")):
                ok = False; break
        total = round(time.perf_counter() - t0, 1)
        row = {"id": t["id"], "total_s": total, "plan_s": plan_s, "holo_steps": steps,
               "holo_mean_s": round(sum(walls) / len(walls), 2) if walls else None, "all_goals_done": ok,
               "answers": answers, "expect": t["expect"]}
        rows.append(row)
        log(f"== {t['id']}: {total} s, {steps} Holo steps, mean {row['holo_mean_s']} s/step, goals done: {ok}")
        open(os.path.join(out, f"{t['id']}.log"), "w", encoding="utf-8").write("\n".join(lines))
        time.sleep(2)
    json.dump(rows, open(os.path.join(out, "results.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("results:", os.path.join(out, "results.json"))


if __name__ == "__main__":
    main()
