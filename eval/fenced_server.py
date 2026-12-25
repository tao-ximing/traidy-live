"""The newest MiniSkydive's own server, unchanged but for its boundaries and a log (started by evaluate.py, in its own Python).

    python fenced_server.py CONFIG PORT GATE USAGE BENCH SOURCE DIALECT

SOURCE: the src folder to run, the original's or that of our copy. DIALECT: deepseek or qwen4.

Every action goes to GATE, which refuses what belongs to the user and otherwise carries it out with this version's own hands.
The shell is on. It gets no keys in its environment, and commands that reach into the user's own files are refused:
what a command prints goes to DeepSeek."""
import asyncio
import json
import os
import re
import sys
import time

import httpx

SECRET = re.compile(r"key|token|secret|password", re.I)
HOME = re.compile(r"%(userprofile|homepath|appdata|localappdata|onedrive)|\$(env:(userprofile|homepath|appdata|localappdata|onedrive)|home)|expanduser|path\.home|(^|[\s\"'=(])~[\\/]", re.I)
SCAN = re.compile(r"[\s\"'(]/[sr]\b|-r(ec(urse)?)?\b|walk\(|rglob|\*\*", re.I)
ROOT = re.compile(r"\b[a-z]:[\\/]{1,4}(?=[\"'\s)*]|$)|[\"'][a-z]:[\"']|\b(dir|tree|where|gci|ls|get-childitem)\b[^\n|;&]*\s[a-z]:(?=\s|$)", re.I)  # not the `e:` of "except X as e:"
DESTROY = re.compile(r"\b(format-volume|clear-disk|initialize-disk|remove-partition|diskpart|stop-computer|restart-computer|logoff|shutdown|vssadmin|wbadmin|bcdedit|cipher|"
                     r"set-executionpolicy|set-mppreference|netsh|net\s+user|new-localuser|reg(\.exe)?\s+(add|delete|import)|set-itemproperty|remove-itemproperty|schtasks|sc(\.exe)?\s+(create|delete|config)|setx)\b", re.I)

UP = re.compile(r"(?<![\w.])\.\.(?![\w.])")  # a step to the folder above, which would leave the folder of the task unseen
KILL = re.compile(r"\b(taskkill|stop-process|spps|tskill|wmic\b.*\b(delete|terminate))\b", re.I)
OURS = re.compile(r"\b(excel|winword|powerpnt|mspaint|code)(\.exe)?\b", re.I)


def outside(command: str, bench: str) -> str | None:
    """Why a shell command may not run; None when it may."""
    flat = re.sub(r"[\\/]+", "/", command).lower()
    own = re.sub(r"[\\/]+", "/", bench).lower().rstrip("/")
    temp = own.split("/work/")[0] + "/appdata/local/temp"
    if DESTROY.search(command):
        return "system settings, accounts and disks are not part of the task"
    if KILL.search(command) and not OURS.search(command):
        return "only the programs of the task may be ended: Excel, Word, PowerPoint, Paint, Visual Studio Code"
    for m in re.finditer(r"[a-z]:/users/", flat):
        rest = flat[m.start():]
        if not any(re.match(re.escape(p) + r"(/|[\"'\s;,)]|$)", rest) for p in (own, temp)):
            return f"that folder belongs to the user; the files of the task are in {bench}"
    if HOME.search(command) or UP.search(flat) or SCAN.search(command) and ROOT.search(command):
        return f"that reaches into the user's own files; the files of the task are in {bench}"
    return None


def main(config, port, gate, usage, bench, source, dialect):
    sys.path.insert(0, source)
    import skydive_agent
    if not os.path.samefile(os.path.dirname(os.path.dirname(skydive_agent.__file__)), source):
        raise RuntimeError(f"the wrong MiniSkydive: {skydive_agent.__file__}")
    from skydive_agent import cli
    from skydive_agent import config as settings
    from skydive_agent.actions import bash_tool
    from skydive_agent.actions import windows_executor as we
    from skydive_agent.llm import client
    from skydive_agent.types import ActionResult

    token = os.environ["SKYDIVE_API_TOKEN"]
    for k in [k for k in os.environ if SECRET.search(k)]:
        del os.environ[k]
    settings.LLMConfig.api_key = lambda self: token

    def log(kind, start, use=None, text=""):
        with open(usage, "a", encoding="utf-8") as f:
            f.write(json.dumps(dict(t=round(time.time(), 2), kind=kind, ms=round((time.perf_counter() - start) * 1000), use=use or {}, text=text[:3000]), ensure_ascii=False) + "\n")

    safe = bash_tool.check_bash_safety

    def check(command, **more):
        why = safe(command, **more) or outside(command, bench)
        log("shell refused" if why else "shell", time.perf_counter(), text=f"{why} | {command}" if why else command)
        return why
    bash_tool.check_bash_safety = check

    async def execute(self, cmd, frame):
        start, size = time.perf_counter(), (frame.width, frame.height) if frame else None
        if cmd.verb.lower() == "wait":
            await asyncio.sleep(max(0, min(2000, int(cmd.args.get("ms", 200)))) / 1000)
        ask = dict(verb=cmd.verb.lower(), args=cmd.args, raw=cmd.raw, size=size)
        async with httpx.AsyncClient(timeout=60, trust_env=False) as http:
            r = (await http.post(gate, json=ask)).json()
        return ActionResult(command=cmd, ok=not r["error"], error=r["error"], elapsed_ms=(time.perf_counter() - start) * 1000)
    we.WindowsExecutor.execute = execute

    llm = client.UnifiedDualModeLLM
    fast, slow = llm.stream_fast_action, llm.reflect_low_thinking

    async def stream_fast_action(self, messages):
        start, out = time.perf_counter(), []
        try:
            async for t in fast(self, messages):
                out.append(t)
                yield t
        finally:
            log("fast", start, dict(self.last_usage or {}), "".join(out))

    async def reflect_low_thinking(self, messages):
        start = time.perf_counter()
        r = await slow(self, messages)
        log("slow", start, dict(r.usage or {}), r.content)
        return r
    llm.stream_fast_action, llm.reflect_low_thinking = stream_fast_action, reflect_low_thinking
    cli.main(["serve", "--config", config, "--target", "windows", "--live", "--dialect", dialect, "--asr-mode", "mock", "--port", port])


if __name__ == "__main__":
    main(*sys.argv[1:8])
