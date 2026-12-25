"""Keeps what happened in the test browser on disk, without any model: no tokens.

  r = Recorder(port, folder); r.start(); ...; r.stop()

folder/web.jsonl   every address, click (what was really under the pointer), typed field and submitted form, with the time
folder/texts.jsonl what a page said, again whenever that changed (search results come without a new address)
folder/pages/      each page as it was, one .mhtml file (opens in Edge or Chrome) and its text, taken when the page has settled
                   and again when the task ends: real sites change, and an answer is graded against what was on the screen
Password fields are never recorded."""

import json
import re
import threading
import time
from pathlib import Path

import requests
import websocket

SETTLED_S, LOOK_S, LARGEST = 2.0, 3.0, 25_000_000
WATCH = """(()=>{if(window.__rec)return;window.__rec=1;
const name=e=>{if(!e||!e.tagName)return'';const l=e.labels&&e.labels[0]&&e.labels[0].innerText;return (e.getAttribute('aria-label')||l||e.innerText||e.value&&e.type!='password'&&e.type=='submit'&&e.value||e.placeholder||e.alt||e.title||e.name||e.id||'').trim().replace(/\\s+/g,' ').slice(0,120)};
const out=(kind,e,x)=>{try{__rec_out(JSON.stringify({kind,tag:e&&e.tagName?e.tagName.toLowerCase():'',name:name(e),...x}))}catch(_){}};
const hit=e=>e.target.closest&&e.target.closest('a,button,input,select,textarea,label,[role],[onclick]')||e.target;
addEventListener('click',e=>{const t=hit(e);out('click',t,{at:[e.clientX,e.clientY],href:t.href||undefined,real:t!==document.body&&t!==document.documentElement})},true);
addEventListener('change',e=>{const t=e.target;out('field',t,{value:t.type=='password'?'(not recorded)':t.type=='checkbox'||t.type=='radio'?t.checked:String(t.value||'').slice(0,500)})},true);
addEventListener('submit',e=>out('submit',e.target,{}),true);
})()"""


class Page:
    """One tab: an open connection that reports what happens in it."""

    def __init__(self, tab, rec):
        self.id, self.rec, self.n, self.waiting = tab["id"], rec, 0, {}
        self.url, self.changed, self.kept, self.alive = "", 0.0, "", True
        self.looked, self.told = 0.0, ""
        self.lock = threading.Lock()
        self.ws = websocket.create_connection(tab["webSocketDebuggerUrl"], timeout=20)
        threading.Thread(target=self.read, daemon=True).start()
        for method, args in (("Page.enable", {}), ("Runtime.enable", {}), ("Runtime.addBinding", dict(name="__rec_out")),
                             ("Page.addScriptToEvaluateOnNewDocument", dict(source=WATCH)), ("Runtime.evaluate", dict(expression=WATCH))):
            self.ask(method, **args)
        self.moved(self.value("location.href") or "")

    def ask(self, method, **args):
        with self.lock:
            self.n += 1
            n, box = self.n, [threading.Event(), None]
            self.waiting[n] = box
            self.ws.send(json.dumps(dict(id=n, method=method, params=args)))
        if not box[0].wait(20):
            raise TimeoutError(method)
        return box[1]

    def value(self, code):
        return self.ask("Runtime.evaluate", expression=code, returnByValue=True).get("result", {}).get("result", {}).get("value")

    def moved(self, url):
        if url and url != "about:blank" and url != self.url:
            self.url, self.changed = url, time.monotonic()
            self.rec.write(kind="page", url=url, tab=self.id[:6])

    def read(self):
        while self.alive:
            try:
                m = json.loads(self.ws.recv())
            except websocket.WebSocketTimeoutException:
                continue
            except (websocket.WebSocketException, OSError, ValueError):
                self.alive = False
                return
            if "id" in m:
                box = self.waiting.pop(m["id"], None)
                if box:
                    box[1] = m
                    box[0].set()
            elif m["method"] == "Runtime.bindingCalled" and m["params"]["name"] == "__rec_out":
                self.rec.write(**json.loads(m["params"]["payload"]), tab=self.id[:6])
            elif m["method"] == "Page.frameNavigated" and not m["params"]["frame"].get("parentId"):
                self.moved(m["params"]["frame"]["url"])
            elif m["method"] == "Page.navigatedWithinDocument":
                self.moved(m["params"]["url"])

    def look(self):
        self.looked = time.monotonic()
        text = (self.value("document.body?document.body.innerText:''") or "")[:200_000]
        if text and text != self.told and self.url:
            self.told = text
            self.rec.texts.append(text)
            with (self.rec.folder / "texts.jsonl").open("a", encoding="utf-8") as f:
                f.write(json.dumps(dict(t=round(time.time(), 1), url=self.url, text=text), ensure_ascii=False) + "\n")

    def keep(self, why):
        """The page as it is now, as one file and as text."""
        text = self.value("document.body?document.body.innerText:''") or ""
        if not text or (self.url, text) == self.kept:
            return
        self.kept = (self.url, text)
        name = self.rec.name(self.url)
        (self.rec.pages / f"{name}.txt").write_text(self.url + "\n" + text, encoding="utf-8")
        data = self.ask("Page.captureSnapshot", format="mhtml").get("result", {}).get("data", "")
        if 0 < len(data) < LARGEST:
            (self.rec.pages / f"{name}.mhtml").write_text(data, encoding="utf-8", newline="")
        self.rec.write(kind="kept", url=self.url, file=name, chars=len(text), why=why)


class Recorder:
    def __init__(self, port, folder):
        self.port, self.folder, self.pages = port, Path(folder), Path(folder) / "pages"
        self.pages.mkdir(parents=True, exist_ok=True)
        self.open, self.count, self.texts, self.guard, self.over = {}, 0, [], threading.Lock(), threading.Event()
        self.thread = threading.Thread(target=self.run, daemon=True)

    def write(self, **k):
        with self.guard, (self.folder / "web.jsonl").open("a", encoding="utf-8") as f:
            f.write(json.dumps(dict(t=round(time.time(), 3), **k), ensure_ascii=False) + "\n")

    def name(self, url):
        with self.guard:
            self.count += 1
            return f"{self.count:03d}_" + re.sub(r"[^\w.-]+", "_", re.sub(r"^\w+://", "", url))[:70]

    def run(self):
        while not self.over.wait(0.3):
            try:
                tabs = {t["id"]: t for t in requests.get(f"http://127.0.0.1:{self.port}/json", timeout=3).json() if t["type"] == "page"}
            except (requests.RequestException, ValueError):
                continue  # the browser is starting or closing
            for i in tabs.keys() - self.open.keys():
                self.each("open", lambda t=tabs[i]: self.open.update({t["id"]: Page(t, self)}))
            self.open = {i: p for i, p in self.open.items() if i in tabs and p.alive}
            for p in list(self.open.values()):
                if p.changed and time.monotonic() - p.changed > SETTLED_S:
                    p.changed = 0.0
                    self.each("keep", lambda p=p: p.keep("settled"))
                if time.monotonic() - p.looked > LOOK_S:
                    self.each("look", p.look)

    def each(self, what, work):
        try:
            work()
        except (websocket.WebSocketException, OSError, TimeoutError, KeyError) as err:
            self.write(kind="missed", what=what, error=repr(err)[:200])  # a gap in the record is visible, not silent

    def start(self):
        self.thread.start()
        return self

    def stop(self):
        self.over.set()
        self.thread.join(25)
        for p in self.open.values():
            self.each("look", p.look)
            self.each("keep", lambda p=p: p.keep("end"))
            p.alive = False
            p.ws.close()
