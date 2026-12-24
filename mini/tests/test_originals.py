"""Before a command runs, the files it can reach are kept; afterwards what it changed is known."""
import asyncio
import io
import json
import zipfile

import httpx
import pytest

from skydive_agent.actions.bash_tool import check_bash_safety
from skydive_agent.agent.runtime import SkyDiveRuntime
from skydive_agent.config import AppConfig
from skydive_agent.context.originals import Originals, measure, named_paths
from skydive_agent.llm.client import UnifiedDualModeLLM


def office(kind: str, parts: int) -> bytes:
    """The least a deck, document or workbook needs to be counted."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        if kind == "pptx":
            z.writestr("ppt/presentation.xml", "<p:sldIdLst>" + '<p:sldId id="1"/>' * parts + "</p:sldIdLst>")
        if kind == "docx":
            z.writestr("word/document.xml", "<w:p><w:r><w:t>one two</w:t></w:r></w:p>" * parts)
        if kind == "xlsx":
            z.writestr("xl/workbook.xml", "<sheets>" + '<sheet name="a"/>' * parts + "</sheets>")
            z.writestr("xl/worksheets/sheet1.xml", "<c><v>1</v></c>" * 5)
    return buf.getvalue()


@pytest.fixture
def work(tmp_path):
    folder = tmp_path / "my files"
    folder.mkdir()
    return folder


@pytest.fixture
def keep(tmp_path):
    (tmp_path / "session").mkdir()
    return Originals(tmp_path / "session", open_documents=lambda: [])


@pytest.mark.parametrize("form", ['type "{}"', "python -c \"open(r'{}','w')\"", "powershell -Command \"Set-Content -Path '{}' -Value x\"", "copy {} x"])
def test_paths_are_found_in_every_way_of_writing_them(work, form):
    f = work / "bills 2026.xlsx"
    f.write_text("x")
    for path in (str(f), str(f).replace("\\", "/"), str(f).replace("\\", "\\\\")):
        assert f in named_paths(form.format(path), work)


def test_paths_inside_a_script_that_is_run_are_found_too(work, tmp_path):
    f, script = work / "deck.pptx", tmp_path / "fix.py"
    f.write_bytes(b"x")
    script.write_text(f"p = r'{f}'\n", encoding="utf-8")
    assert f in named_paths(f'python "{script}"', tmp_path)


def test_a_changed_file_has_its_original_and_its_counts_reported(work, keep):
    f = work / "garden.pptx"
    f.write_bytes(office("pptx", 6))
    keep.begin()
    keep.before(f'python fix.py "{f}"')
    f.write_bytes(office("pptx", 4))
    note = keep.after()
    assert "garden.pptx" in note and "6 -> 4 slides" in note
    kept = keep.changed[str(f)]
    assert measure(kept) == {"slides": 6} and str(kept.parent) in note


def test_deleted_and_new_files_are_reported(work, keep):
    (work / "a.txt").write_text("1")
    keep.begin()
    keep.before(f'cd /d "{work}" && del a.txt')
    (work / "a.txt").unlink()
    (work / "b.txt").write_text("2")
    note = keep.after()
    assert "deleted: a.txt" in note and "new: b.txt" in note
    assert keep.changed[str(work / "a.txt")].read_text() == "1"
    assert "b.txt" in keep.summary("整理一下") and "a.txt" in keep.summary("整理一下")


def test_the_first_original_of_a_task_stays_the_original(work, keep):
    f = work / "a.txt"
    keep.begin()
    for text in ("first", "second", "third"):
        f.write_text(text) if text == "first" else None
        keep.before(f'edit "{f}"')
        f.write_text(text + " changed")
        keep.after()
    assert keep.changed[str(f)].read_text() == "first"


def test_a_damaged_file_is_called_damaged(work, keep):
    f = work / "a.docx"
    f.write_bytes(office("docx", 3))
    keep.begin()
    keep.before(f'python x.py "{f}"')
    f.write_bytes(b"half a file")
    assert "damaged" in keep.after()


def test_documents_open_in_office_are_kept_although_the_command_does_not_name_them(work, tmp_path):
    f = work / "open.docx"
    f.write_bytes(office("docx", 3))
    keep = Originals(tmp_path / "session", open_documents=lambda: [str(f), "https://example.com/cloud.docx"])
    keep.begin()
    keep.before("python -c \"import win32com.client\"")
    f.write_bytes(office("docx", 2))
    assert "3 -> 2 paragraphs" in keep.after()


def test_commands_that_only_look_cost_nothing_and_change_nothing(work, keep):
    (work / "a.txt").write_text("1")
    keep.begin()
    keep.before(f'dir "{work}"')
    assert keep.after() == ""
    assert not list((keep.folder).rglob("a.txt"))


def test_a_folder_too_large_to_copy_is_said(work, tmp_path):
    for i in range(5):
        (work / f"{i}.txt").write_text("1")
    keep = Originals(tmp_path / "session", open_documents=lambda: [], most_files=3)
    keep.begin()
    keep.before(f'python x.py "{work}"')
    note = keep.after()
    assert "not kept" in note and str(work) in note
    keep.before(f'python x.py "{work}"')
    assert keep.after() == ""  # once is enough


@pytest.mark.parametrize("command", [
    "taskkill /F /IM POWERPNT.EXE", "taskkill /im winword.exe /f", "powershell -Command \"Stop-Process -Name excel\"",
    "powershell \"Get-Process excel | Stop-Process -Force\"", "powershell -c \"(Get-Process excel).Kill()\"", "wmic process where name='excel.exe' delete",
    "python -c \"import os; os.kill(4, 9)\"", "python -c \"import psutil; [p.kill() for p in psutil.process_iter()]\"",
])
def test_no_program_is_ended_by_force(command):
    why = check_bash_safety(command, platform="win32")
    assert why and "force" in why


@pytest.mark.parametrize("command", [
    "taskkill /IM notepad.exe", "powershell -c \"(Get-Process excel).CloseMainWindow()\"", "python -c \"p=subprocess.Popen(['x']); p.kill()\"",
    "python -c \"doc.Save(); doc.Close()\"", "findstr /s /i force *.txt",
])
def test_a_normal_close_is_allowed(command):
    assert check_bash_safety(command, platform="win32") is None


def test_the_model_reads_what_its_command_changed_and_the_user_is_told(tmp_path, work):
    f, asked = work / "deck.pptx", []
    f.write_bytes(office("pptx", 6))
    (work / "new.bin").write_bytes(office("pptx", 5))
    command = f'run_bash copy /y "{work / "new.bin"}" "{f}"'

    def engine(request):
        body = json.loads(request.content)
        if body["stream"]:
            return httpx.Response(200, text='data: {"choices": [{"delta": {"content": "escalate \\"look\\"\\n"}}]}\n\ndata: [DONE]\n\n')
        asked.append(str(body["messages"][-1]["content"]))
        plan = command if len(asked) == 1 else 'say "ready"'
        text = json.dumps({"task_completed": len(asked) > 1, "should_continue": len(asked) == 1, "next_action_plan": plan})
        return httpx.Response(200, json={"choices": [{"message": {"content": text}}]})
    cfg, said = AppConfig(), []
    cfg.context.runs_dir, cfg.agent.reflect_mode = str(tmp_path / "runs"), "always"

    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(engine)) as http:
            rt = SkyDiveRuntime(cfg, llm=UnifiedDualModeLLM(cfg.llm, http_client=http))
            rt.on_event(lambda e: said.append(e.data["text"]) if e.type == "assistant.reply" else None)
            await rt.submit_text("shorten the deck", wait=True)
            await rt.aclose()
    asyncio.run(go())
    assert "6 -> 5 slides" in asked[1]
    assert said[-1].startswith("ready") and "deck.pptx" in said[-1]


COM = "python - <<'EOF'\nimport win32com.client as w\napp = w.GetActiveObject('{}.Application')\n{}\nEOF"


@pytest.mark.parametrize(("app", "lines"), [
    ("Word", "app.ActiveDocument.Close(False)"), ("Word", "d = app.ActiveDocument\nd.Saved = True\nd.Close(0)"), ("Excel", "app.ActiveWorkbook.Close(SaveChanges=False)"),
    ("PowerPoint", "app.ActivePresentation.Close()"), ("PowerPoint", "wb = c.ChartData.Workbook\nwb.Close()\npres.Close()"), ("Excel", "app.Quit()"), ("Word", "app.Documents.Open(r'C:\\a.docx').Close(False)")])
def test_a_document_is_not_closed_without_saving(app, lines):
    assert "not saved" in check_bash_safety(COM.format(app, lines), platform="win32")


@pytest.mark.parametrize(("app", "lines"), [
    ("PowerPoint", "p = app.ActivePresentation\np.Save()\np.Close()"), ("Word", "app.ActiveDocument.Close(SaveChanges=True)"), ("Word", "app.ActiveDocument.Close(-1)"),
    ("Word", "d = app.Documents.Open(r'C:\\a.docx', ReadOnly=True)\nprint(d.Name)\nd.Close(False)"), ("Excel", "app.ActiveWorkbook.Save()"),
    ("PowerPoint", "c = shape.Chart\nc.ChartData.Activate()\nwb = c.ChartData.Workbook\nwb.Worksheets(1).Range('A1').Value = 1\nwb.Close()\npres.Save()"),
    ("PowerPoint", "shape.Chart.ChartData.Workbook.Close()")])
def test_closing_after_saving_is_allowed(app, lines):
    assert check_bash_safety(COM.format(app, lines), platform="win32") is None


def test_closing_files_outside_office_is_no_matter():
    assert check_bash_safety("python - <<'EOF'\nf = open('a.txt')\nf.close()\nEOF", platform="win32") is None


def test_a_file_that_only_moved_is_not_told_as_deleted(tmp_path):
    inbox, keep = tmp_path / "Inbox", Originals(tmp_path / "session", open_documents=list)
    (inbox / "Day 1").mkdir(parents=True)
    for n in range(3):
        (inbox / f"F{n}.txt").write_text(f"text {n}", encoding="utf-8")
    keep.begin()
    keep.before(f'move "{inbox}\\*" "{inbox}\\Day 1"')
    for n in range(2):
        (inbox / f"F{n}.txt").rename(inbox / "Day 1" / f"F{n}.txt")
    (inbox / "F2.txt").rename(inbox / "bridge.txt")
    (inbox / "note.txt").write_text("new", encoding="utf-8")
    note = keep.after()
    assert "moved or renamed: F0.txt, F1.txt, F2.txt -> bridge.txt" in note and "new: note.txt" in note and "deleted" not in note
    said = keep.summary("整理一下")
    assert "移动或改名：F0.txt, F1.txt, F2.txt -> bridge.txt" in said and "新建：note.txt" in said and "删了" not in said


def test_of_two_equal_files_the_one_that_is_gone_is_told_as_deleted(tmp_path):
    folder, keep = tmp_path / "x", Originals(tmp_path / "session", open_documents=list)
    folder.mkdir()
    for name in ("a.txt", "b.txt"):
        (folder / name).write_text("same", encoding="utf-8")
    keep.begin()
    keep.before(f'del "{folder}\\b.txt" "{folder}\\a.txt"')
    (folder / "b.txt").unlink()
    assert "deleted: b.txt" in keep.after() and "删了：b.txt" in keep.summary("删掉重复的")
