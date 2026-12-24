"""A check names its command in a field of its own, so an explanation can never be run with it; pages are not opened by command."""
import json

import pytest

from skydive_agent.actions.bash_tool import check_bash_safety
from skydive_agent.actions.parser import parse_action_line
from skydive_agent.agent.reflector import parse_reflection_json
from skydive_agent.llm.client import _CHECK_SCHEMA
from skydive_agent.types import unescape
from tests_command import answer, run


DONE = answer(done=True)


def test_only_the_command_runs_and_the_explanation_stays_out(tmp_path):
    result, ran, asked = run(tmp_path, answer("List the files, then the executor should `wait 2000`.", "echo one"), DONE)
    assert ran == ["echo one"] and "one" in asked[1] and result["status"] == "completed"


def test_a_command_that_still_names_the_tool_runs_without_it(tmp_path):
    assert run(tmp_path, answer("", "run_bash echo one"), DONE)[1] == ["echo one"]


def test_a_command_in_the_explanation_is_not_run_but_asked_for_again(tmp_path):
    _, ran, asked = run(tmp_path, answer("run_bash echo one and then look at it"), answer("", "echo one"), DONE)
    assert ran == ["echo one"] and "`command`" in asked[1] and "nothing was run" in asked[1].lower()


def test_a_command_counts_as_going_on_whatever_the_other_fields_say(tmp_path):
    assert run(tmp_path, answer("", "echo one", done=False, go_on=False), DONE)[1] == ["echo one"]
    assert run(tmp_path, answer("", "echo one", done=True), DONE)[1] == ["echo one"]


def test_repeating_the_last_command_beside_completed_ends_the_task(tmp_path):
    result, ran, _ = run(tmp_path, answer("", "echo one"), answer("", "echo one", done=True))
    assert ran == ["echo one"] and result["status"] == "completed"


def test_an_answer_without_the_field_keeps_the_old_way(tmp_path):
    old = {k: v for k, v in answer("run_bash echo one").items() if k != "command"}
    assert run(tmp_path, old, DONE)[1] == ["echo one"]
    assert parse_reflection_json(json.dumps(old)).command is None


def test_the_schema_asks_for_the_command_last():
    assert list(_CHECK_SCHEMA["properties"]) == _CHECK_SCHEMA["required"] == ["task_completed", "should_continue", "next_action_plan", "command"]


@pytest.mark.parametrize("command", [
    'start msedge --new-window "file:///C:/x/index.html"', 'start "" "C:\\x\\index.html"', "start https://example.com", "explorer C:\\x\\index.html",
    '"C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe" https://example.com', 'powershell -Command "Start-Process chrome \'https://example.com\'"',
    'powershell -c "start msedge"', "python -c \"import webbrowser; webbrowser.open('x')\"", "python -c \"import os; os.startfile(r'C:\\x\\a.html')\"",
    "python -c \"import subprocess; subprocess.Popen(['msedge', 'x'])\"", 'cd /d C:\\x && start index.html',
])
def test_pages_are_not_opened_by_command(command):
    assert "browser" in (check_bash_safety(command, platform="win32") or "")


@pytest.mark.parametrize("command", [
    'tasklist | findstr /i "excel chrome msedge"', "dir *.html", "python build.py --out index.html", 'type "C:\\x\\index.html"', "curl https://example.com",
    "msedge --headless --print-to-pdf=C:\\x\\a.pdf C:\\x\\index.html", "python -c \"open('a.html','w').write('start chrome')\"", "npm start", 'copy start.html chrome.html',
    "python -c \"import requests; requests.get('https://example.com')\"",
])
def test_working_with_pages_by_command_is_allowed(command):
    assert check_bash_safety(command, platform="win32") is None


@pytest.mark.parametrize("said", ['say "All 5\nare in"', "say 'All 5\nare in'\ndone \"counted\""])
def test_words_for_the_user_in_the_command_field_are_told_and_not_run(tmp_path, said):
    result, ran, asked = run(tmp_path, answer("", said, done=True))
    assert not ran and len(asked) == 1 and result["status"] == "completed"
    assert '"All 5\\nare in"' in next(tmp_path.rglob("journal.jsonl")).read_text(encoding="utf-8")


def test_a_program_whose_name_begins_like_a_word_for_the_user_is_still_run(tmp_path):
    _, ran, _ = run(tmp_path, answer("", "sayhello.exe --quiet"), answer(done=True))
    assert ran == ["sayhello.exe --quiet"]


def test_opening_a_page_in_the_command_field_is_left_to_the_screen(tmp_path):
    from skydive_agent.types import ReflectionDecision
    d = ReflectionDecision(**answer("Show it.", 'open_url "https://example.com/a b"', done=True))
    assert not d.command and d.next_action_plan == 'Show it.\nopen_url "https://example.com/a b"' and d.should_continue and not d.task_completed
    _, ran, _ = run(tmp_path, answer("Show it.", 'open_url "https://example.com"'), answer(done=True))
    assert not ran


def test_done_on_the_same_line_is_not_told_to_the_user():
    from skydive_agent.actions.parser import parse_action_line
    from skydive_agent.types import ReflectionDecision
    assert parse_action_line('say "All 5 are in." done "counted"').args["text"] == "All 5 are in."
    assert parse_action_line('say "He said \\"done\\" today"').args["text"] == 'He said "done" today'
    assert ReflectionDecision(**answer("", 'say "All 5." done "x"', done=True)).next_action_plan == 'say "All 5."'


def test_say_and_done_joined_by_and():
    from skydive_agent.actions.parser import parse_action_line
    assert parse_action_line('say "127 × 36 = 4,572" and done "calculated 4572"').args["text"] == "127 × 36 = 4,572"


@pytest.mark.parametrize(("written", "meant"), [
    (r"it is in C:\Users\me\work\traidy-live\new\table.xlsx", r"it is in C:\Users\me\work\traidy-live\new\table.xlsx"), (r"C:\\Users\\me\\new\\table", r"C:\Users\me\new\table"),
    (r"%USERPROFILE%\notes\today", r"%USERPROFILE%\notes\today"), (r"C:\work\n", "C:\\work\n"), (r"saved C:\x\a.txt\nNext: b", "saved C:\\x\\a.txt\nNext: b"), (r"in C:\x\bench\nDone", "in C:\\x\\bench\nDone"),
    (r"C:\\x\\bench\nnew: a", "C:\\x\\bench\nnew: a"), (r"C:\x\a.txt and\nb.txt", "C:\\x\\a.txt and\nb.txt"), (r"one\ntwo\tthree", "one\ntwo\tthree"), (r"a \"b\" c\\n", 'a "b" c\\n'), (r"Note:\nfirst", "Note:\nfirst"),
])
def test_a_path_keeps_its_letters(written, meant):
    r"""`...\work\traidy-live` was told with a tab in it; `type "C:\new..."` would have pressed Enter."""
    assert unescape(written) == meant


@pytest.mark.parametrize("line", [r'type "C:\work\new\table.xlsx"', r'open_app "C:\work\new\table.xlsx"'])
def test_a_path_is_typed_as_it_is_written(line):
    assert parse_action_line(line).args["text"] == r"C:\work\new\table.xlsx"


def test_dots_from_the_instructions_are_no_answer(tmp_path):
    result, _, _ = run(tmp_path, answer('say "..." and done', done=True))
    assert "..." not in str(result.get("answer", "")) and "..." not in told(tmp_path)


@pytest.mark.parametrize(("plan", "heard"), [
    ("There are 86 folders in C:\\Windows, tell the user", "86 folders"), ("The count is done.\nsay \"86 folders\"", "86 folders"), ('say "86 folders"', "86 folders")])
def test_a_task_does_not_end_without_a_word_about_its_result(tmp_path, plan, heard):
    """The check wrote the number into its plan without `say`: the user asked by voice and got no answer."""
    run(tmp_path, answer("count", "echo 86"), answer(plan, done=True))
    assert heard in told(tmp_path) and "The count is done" not in told(tmp_path)


def test_what_was_said_before_a_command_is_not_its_result(tmp_path, monkeypatch):
    """ "Good, only five times then" was said first, and the count itself never."""
    from skydive_agent.agent.runtime import SkyDiveRuntime
    real = SkyDiveRuntime._run_command

    async def after_words(self, command, step):
        await self._emit("assistant.reply", step=step, text="Good, five times")
        return await real(self, command, step)
    monkeypatch.setattr(SkyDiveRuntime, "_run_command", after_words)
    run(tmp_path, answer("count", "echo 86"), answer("All five counts gave 86, to be told with say", done=True))
    assert "gave 86" in told(tmp_path)


def test_a_task_that_waits_for_the_user_says_what_for(tmp_path):
    run(tmp_path, answer("look", "echo x"), answer('say "Which of the two files do you mean?"', go_on=False))
    assert "Which of the two" in told(tmp_path)


def test_what_the_user_can_see_needs_no_words(tmp_path):
    run(tmp_path, answer("open it", "echo x"), DONE)
    assert told(tmp_path) == ""


def told(folder) -> str:
    return " ".join(line for f in folder.rglob("journal.jsonl") for line in f.read_text(encoding="utf-8").splitlines() if '"assistant.reply"' in line)
