"""Before a command runs, the files it can reach are kept; afterwards the model and the user learn what it changed.

A command can change a file without anything on the screen showing it. So every file named in the command (also in a script it
runs), the files of every named folder and the documents open in Office are copied to `originals/<time>/` first, once for each
version of a file. This is done by code, whatever the model intends.

What it cannot see: a file whose path is only put together while the command runs.
"""
from __future__ import annotations

import filecmp
import os
import re
import shutil
import subprocess
import sys
import time
import zipfile
from pathlib import Path
from typing import Callable, Iterable, NamedTuple

_DRIVE = re.compile(r"(?<![A-Za-z])[A-Za-z]:(?=[\\/])")
_QUOTES = {'"': '"', "'": "'"}
_ENDS = re.compile(r"[\"'<>|*?\n\r]")
_SCRIPTS = (".py", ".ps1", ".bat", ".cmd", ".js", ".vbs")
_PROGRAMS = (".exe", ".dll", ".msi", ".sys", ".com", ".pyd")
_SKIP_FOLDERS = {".git", ".venv", "venv", "node_modules", "__pycache__", ".mypy_cache", ".pytest_cache"}
_TEMPORARY = re.compile(r"^~\$|\.(tmp|pyc|lnk)$", re.IGNORECASE)
_HOME_BY_CODE = re.compile(r"expanduser|Path\.home|USERPROFILE|GetFolderPath", re.IGNORECASE)
_HOME_FOLDERS = re.compile(r"\b(Desktop|Documents|Downloads|Pictures|Music|Videos)\b")
_LOOKS = {"dir", "type", "findstr", "find", "where", "tree", "more", "echo", "ver", "whoami", "tasklist", "fc", "cd", "chdir", "hostname", "systeminfo"}
_CHINESE = re.compile(r"[\u4e00-\u9fff]")

_SHOWN = 8  # names in one line
_SECONDS = 1.5  # for looking through one named folder
_MEASURED_BYTES = 30_000_000
_OFFICE_WINDOWS = ("OpusApp", "XLMAIN", "PPTFrameClass")
_OFFICE_PATHS = (
    "[Console]::OutputEncoding=[Text.Encoding]::UTF8;"
    "foreach($a in @(@('Word','Documents'),@('Excel','Workbooks'),@('PowerPoint','Presentations'))){"
    "try{$o=[Runtime.InteropServices.Marshal]::GetActiveObject($a[0]+'.Application');foreach($d in $o.($a[1])){$d.FullName}}catch{}}"
)


class State(NamedTuple):
    size: int
    changed_ns: int


def _state(path: Path) -> State | None:
    try:
        s = path.stat()
        return State(s.st_size, s.st_mtime_ns)
    except OSError:
        return None


def _is_file(path: Path) -> bool:
    try:
        return path.is_file()
    except OSError:
        return False


def _is_dir(path: Path) -> bool:
    try:
        return path.is_dir()
    except OSError:
        return False


def _guesses(text: str, start: int) -> Iterable[str]:
    """What the path that starts here may be, the longest first: names have spaces, brackets and commas in them."""
    quote = _QUOTES.get(text[start - 1]) if start else None
    if quote and (end := text.find(quote, start)) > 0:
        yield text[start:end]
    end = _ENDS.search(text, start)
    rest = text[start : end.start() if end else len(text)].rstrip()
    yield rest
    for cut in reversed([m.start() for m in re.finditer(r"[\s&;,()\[\]{}]", rest)]):
        yield rest[:cut].rstrip(" &;,([{")


def _absolute(text: str) -> list[Path]:
    """Every path with a drive: the one that exists, otherwise (a file still to be made) the first guess."""
    out = []
    for m in _DRIVE.finditer(text):
        guesses = [Path(re.sub(r"[\\/]+", r"\\", g)) for g in _guesses(text, m.start()) if len(g) > 3]
        if guesses:
            out.append(next((p for p in guesses if _is_file(p) or _is_dir(p)), guesses[0]))
    return out


def named_paths(command: str, cwd: Path) -> list[Path]:
    """The paths a command names, in every way of writing them; also those inside a script that it runs."""
    text = os.path.expandvars(re.sub(r"\$env:(\w+)", r"%\1%", command, flags=re.IGNORECASE))
    text = re.sub(r"(?<![\w\\/~])~(?=[\\/])", lambda _: str(Path.home()), text)
    found = _absolute(text)
    if _HOME_BY_CODE.search(command):
        found += [Path.home() / m for m in _HOME_FOLDERS.findall(command)]
    folders = [Path(cwd), *(p for p in found if _is_dir(p))]
    for token in re.findall(r"\"([^\"]+)\"|'([^']+)'|([^\s\"'&|;<>]+)", text):
        name = next(t for t in token if t)
        if len(name) < 200 and "." in name and not _DRIVE.match(name) and not re.search(r"[*?\n<>|:]", name):
            found += [f / name for f in folders if _is_file(f / name)]
    for script in [p for p in found if p.suffix.lower() in _SCRIPTS and _is_file(p) and p.stat().st_size < 200_000]:
        found += _absolute(script.read_text(encoding="utf-8", errors="replace"))
    return list(dict.fromkeys(found))


def only_looks(command: str) -> bool:
    """True for commands that cannot change a file: dir, type, findstr and the like, without a redirection."""
    words = [s.split()[0].lower() for s in re.split(r"&&|\|\||[&|\n]", command) if s.strip()]
    return ">" not in command and bool(words) and all(w.removesuffix(".exe") in _LOOKS for w in words)


def measure(path: Path) -> dict[str, int]:
    """What an Office file holds, to notice that something is missing. ValueError: it cannot be read."""
    kind = path.suffix.lower()
    if kind not in (".pptx", ".docx", ".xlsx", ".xlsm") or path.stat().st_size > _MEASURED_BYTES:
        return {}
    try:
        with zipfile.ZipFile(path) as z:
            if kind == ".pptx":
                return {"slides": len(re.findall(rb"<p:sldId\s", z.read("ppt/presentation.xml")))}
            if kind == ".docx":
                return {"paragraphs": len(re.findall(rb"<w:p[\s>]", z.read("word/document.xml")))}
            sheets = [n for n in z.namelist() if n.startswith("xl/worksheets/sheet")]
            return {
                "sheets": len(re.findall(rb"<sheet\s", z.read("xl/workbook.xml"))),
                "filled cells": sum(len(re.findall(rb"<v>|<is>", z.read(n))) for n in sheets),
            }
    except (zipfile.BadZipFile, KeyError, OSError, EOFError) as e:
        raise ValueError(f"{path.name} cannot be read") from e


def office_documents() -> list[str]:
    """Paths of the documents open in Word, Excel and PowerPoint. Asks them only when one of them has a window."""
    if sys.platform != "win32":
        return []
    import ctypes

    if not any(ctypes.windll.user32.FindWindowW(name, None) for name in _OFFICE_WINDOWS):
        return []
    shell = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    try:
        done = subprocess.run([str(shell), "-NoProfile", "-NonInteractive", "-Command", _OFFICE_PATHS],
                              capture_output=True, timeout=5, creationflags=subprocess.CREATE_NO_WINDOW)
    except (OSError, subprocess.SubprocessError):  # an Office dialog is open and it does not answer
        return []
    return [s.strip() for s in done.stdout.decode("utf-8", errors="replace").splitlines() if s.strip()]


def _list(names: list[str]) -> str:
    more = f" and {len(names) - _SHOWN} more" if len(names) > _SHOWN else ""
    return ", ".join(names[:_SHOWN]) + more


def _moves(moved: dict[Path, Path]) -> list[str]:
    return [old.name if old.name == new.name else f"{old.name} -> {new.name}" for old, new in moved.items()]


class Originals:
    """`begin` at the start of a task, `before` and `after` around each command, `summary` at the end."""

    def __init__(
        self,
        session_dir: Path,
        *,
        open_documents: Callable[[], list[str]] = office_documents,
        most_files: int = 2000,
        most_bytes: int = 300_000_000,
    ):
        self.session_dir = Path(session_dir).resolve()
        self.folder = self.session_dir / "originals"
        self.most_files, self.most_bytes = most_files, most_bytes
        self._open_documents = open_documents
        self._copies: dict[tuple[str, State], Path] = {}  # of all tasks: an unchanged file is copied only once
        self._system = [Path(v).resolve() for k in ("SystemRoot", "ProgramFiles", "ProgramFiles(x86)", "ProgramData") if (v := os.environ.get(k))]
        self.last_note = ""
        self.begin()

    def begin(self) -> None:
        self._first: dict[Path, Path] = {}  # the version that this task found
        self._made: set[Path] = set()
        self._not_kept: dict[str, bool] = {}  # what -> has the model been told
        self._too_many: set[Path] = set()
        self._bytes = 0
        self._seen: dict[Path, State] = {}
        self._folders: list[Path] = []
        self._expected: list[Path] = []
        self._stamp = time.strftime("%Y%m%d-%H%M%S")
        self.changed: dict[str, Path] = {}

    # -- keeping -------------------------------------------------------------------------------------------------------

    def _ours(self, path: Path) -> bool:
        """Files of the user, not of Windows, of a program or of this session."""
        if path.suffix.lower() in _PROGRAMS or _TEMPORARY.search(path.name):
            return False
        return not any(path.is_relative_to(p) for p in (self.session_dir, *self._system))

    def _inside(self, folder: Path) -> list[Path] | None:
        """The files in a folder and below. None: too many to keep."""
        out: list[Path] = []
        if folder in self._too_many:
            return None
        end = time.monotonic() + _SECONDS
        for at, folders, files in os.walk(folder):
            folders[:] = [d for d in folders if d not in _SKIP_FOLDERS]
            out += [p for f in files if self._ours(p := Path(at) / f)]
            if len(out) > self.most_files or time.monotonic() > end:
                self._too_many.add(folder)
                return None
        return out

    def _place(self, path: Path, root: Path | None) -> Path:
        inner = Path(root.name) / path.relative_to(root) if root else Path(path.name)
        base, n = self.folder / self._stamp, 1
        while (base / inner).exists():
            n += 1
            base = self.folder / self._stamp / str(n)
        return base / inner

    def _keep(self, path: Path, root: Path | None = None) -> None:
        state = _state(path)
        if state is None:
            return
        self._seen[path] = state
        copy = self._copies.get((str(path), state))
        if copy is None or not copy.exists():
            first = path not in self._first
            if self._bytes + state.size > (self.most_bytes if first else self.most_bytes / 2):
                self._not_kept.setdefault(f"{path} (too large)", False)
                return
            copy = self._place(path, root)
            try:
                copy.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(path, copy)
            except OSError as e:
                self._not_kept.setdefault(f"{path} ({e.strerror or type(e).__name__})", False)
                return
            self._bytes += state.size
            self._copies[(str(path), state)] = copy
        if path not in self._made:
            self._first.setdefault(path, copy)

    def look(self) -> None:
        """Keep what is open in Office; at the start of a task, while the model reads the screen."""
        for name in self._open_documents():
            path = Path(name)
            if "://" not in name and _is_file(path) and self._ours(path):
                self._keep(path)

    def before(self, command: str, cwd: Path | None = None) -> None:
        self._seen, self._folders, self._expected = {}, [], []
        if only_looks(command):
            return
        self.look()
        for path in named_paths(command, cwd or self.session_dir):
            if not self._ours(path):
                continue
            if not _is_dir(path):
                self._keep(path) if _is_file(path) else self._expected.append(path)
                continue
            files = self._inside(path)
            if files is None:
                self._not_kept.setdefault(f"{path} (too many files)", False)
                continue
            self._folders.append(path)
            for f in sorted(files, key=lambda f: _state(f) or State(0, 0)):  # small ones first, should there be too much
                self._keep(f, root=path)

    # -- comparing -----------------------------------------------------------------------------------------------------

    def _differs(self, path: Path, copy: Path) -> bool:
        try:
            return not filecmp.cmp(path, copy, shallow=False)
        except OSError:
            return True

    def _describe(self, path: Path, copy: Path) -> str:
        """`deck.pptx (6 -> 4 slides)`"""
        try:
            old = measure(copy)
        except (ValueError, OSError):
            return path.name
        try:
            new = measure(path)
        except (ValueError, OSError):
            return f"{path.name} (damaged: it cannot be read any more)"
        moved = [f"{n} -> {new.get(k, 0)} {k}" for k, n in old.items() if new.get(k, 0) != n]
        return f"{path.name} ({', '.join(moved)})" if moved else path.name

    def _moved(self, gone: dict[Path, Path | None], new: list[Path]) -> dict[Path, Path]:
        """Files that only have another place or name now: {old: new}. The same name goes before the same contents alone."""
        sizes: dict[int, list[Path]] = {}
        for p in new:
            if state := _state(p):
                sizes.setdefault(state.size, []).append(p)
        found: dict[Path, Path] = {}
        for same_name in (True, False):
            for old, copy in gone.items():
                state = _state(copy) if copy is not None and old not in found else None
                left = sizes.get(state.size, []) if state is not None else []
                hit = next((p for p in left if (p.name == old.name or not same_name) and not self._differs(p, copy)), None)
                if hit is not None:
                    found[old] = hit
                    left.remove(hit)
        return found

    @property
    def watched(self) -> int:
        """How many files the last `before` found."""
        return len(self._seen)

    def after(self) -> str:
        """What the command changed, for the model. Empty when nothing."""
        now = {f for folder in self._folders for f in self._inside(folder) or []} | {p for p in self._expected if _is_file(p)}
        new = sorted(now - self._seen.keys())
        gone = sorted(p for p in self._seen if not _is_file(p))
        other = sorted(p for p, s in self._seen.items() if p not in gone and _state(p) != s
                       and ((c := self._copies.get((str(p), s))) is None or self._differs(p, c)))
        self._made.update(p for p in new if p not in self._first)
        moved = self._moved({p: self._copies.get((str(p), self._seen[p])) for p in gone}, new)
        for p in [*gone, *other]:
            if p in self._first:
                self.changed[str(p)] = self._first[p]
        rows = []
        if other:
            rows.append("changed: " + _list([self._describe(p, self._copies.get((str(p), self._seen[p]), p)) for p in other]))
        if moved:
            rows.append("moved or renamed: " + _list(_moves(moved)))
        if lost := [p.name for p in gone if p not in moved]:
            rows.append("deleted: " + _list(lost))
        if made := [p.name for p in new if p not in moved.values()]:
            rows.append("new: " + _list(made))
        places = sorted({str(self._first[p].parent) for p in [*gone, *other] if p in self._first and p not in moved})
        if places:
            rows.append("As they were at the start of the task: " + _list(places) + ". If something is missing now that should not be, copy it back from there and tell the user.")
        if untold := [k for k, told in self._not_kept.items() if not told]:
            rows.append("not kept, there is no original of: " + _list(untold))
            self._not_kept = dict.fromkeys(self._not_kept, True)
        self.last_note = "[FILES CHANGED BY THIS COMMAND]\n" + "\n".join(rows) if rows else ""
        return self.last_note

    def summary(self, goal: str) -> str:
        """One line for the user at the end of a task, in the language of the request. Empty when no file was changed."""
        changed = {p: c for p, c in self._first.items() if _is_file(p) and self._differs(p, c)}
        new = sorted(p for p in self._made if _is_file(p))
        moved = self._moved({p: c for p, c in self._first.items() if not _is_file(p)}, new)
        gone = [p for p in self._first if not _is_file(p) and p not in moved]
        words, between, end = ((("改了：", "移动或改名：", "删了：", "新建："), "；", "。原件已留。") if _CHINESE.search(goal) else
                               (("Changed: ", "Moved or renamed: ", "Deleted: ", "New: "), "; ", ". The originals are kept."))
        parts = [word + _list(names) for word, names in zip(words, (
            [self._describe(p, c) for p, c in changed.items()], _moves(moved), [p.name for p in gone], [p.name for p in new if p not in moved.values()])) if names]
        kept = any(_is_file(self._first[p]) for p in [*changed, *gone])
        return between.join(parts) + (end if kept else "")
