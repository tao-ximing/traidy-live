import threading

import pytest

import live_shell as ls


class Wire:
    def __init__(self): self.sent = []
    def push(self, text="", image=None, **more): self.sent.append((text, image, more))


class World:
    def __init__(self): self.did = []
    def do(self, a): self.did.append(a)


@pytest.fixture
def shell():
    s = ls.Shell(World(), Wire())
    s.said = []
    s.speak = s.said.append
    return s


def click(target): return '{"action": "left_click", "coordinate": [10, 20], "target": "%s"}' % target


def test_lines():
    assert ls.parse(click("OK")) == ls.Action("left_click", (10, 20), text="OK")
    assert ls.parse('{"action": "key", "keys": ["Ctrl", "S"]}').keys == ("ctrl", "s")
    assert ls.parse('{"action": "left_click", "coordinate": [1056, 20]}') is None
    assert ls.parse("I will open Steam for you.") is None


def test_a_growing_sentence_says_what_is_already_done(shell):
    shell.hear("Click filter", False)
    shell.send(b"1", 1, changed=True)
    shell.take(click("Filter"))
    shell.hear("Click filterr", False)  # only respelled
    assert not shell.box
    shell.hear("Click filter, then print", False)
    shell.send(b"2", 2, changed=True)
    text = shell.live.sent[-1][0]
    assert "then print" in text and "effect not checked: left_click on Filter" in text
    shell.hear("Click filter, then print.", True)
    shell.send(changed=False)
    text, _, more = shell.live.sent[-1]
    assert "effect not checked" in text and more["pinned"] and more["interrupts"]


def test_an_action_that_changed_nothing_is_not_done(shell):
    shell.hear("Click filter", False)
    shell.take(click("Filter"))
    shell.hear("Click filter, then print", False)
    shell.send(changed=False)
    text = shell.live.sent[-1][0]
    assert "Nothing on the screen has changed" in text and "effect not checked" not in text


def test_a_corrected_sentence_is_passed_on_whole(shell):
    shell.hear("Click the red", False)
    shell.hear("Open a new window", False)
    assert "still speaking" in shell.box[-1][0]


def test_stop_ends_everything_and_nothing_more_is_done(shell):
    shell.hear("Click all of them", True)
    shell.hear("Stop.", False)
    shell.take(click("A"))
    shell.hear("Stop.", True)
    shell.take(click("A"))
    assert not shell.world.did and not shell.busy


def test_stop_that_grows_into_an_order_is_an_order(shell):
    shell.hear("Stop", False)
    shell.hear("Stop with red, click blue", True)
    shell.take(click("Blue"))
    assert len(shell.world.did) == 1


@pytest.mark.parametrize("answer,done", [("Yes, go ahead.", 1), ("好的，发吧", 1), ("No", 0), ("不行", 0), ("What is it?", 0), ("Yes but wait", 0)])
def test_sending_is_asked_first(shell, answer, done):
    shell.hear("Send the mail", True)
    shell.take(click("Send button"))
    assert not shell.world.did and "Shall I" in shell.said[-1]
    shell.take(click("something else"))  # nothing goes on behind the question
    shell.hear(answer, True)
    assert len(shell.world.did) == done and shell.held is None


def test_enter_waits_for_the_end_of_the_sentence(shell):
    shell.hear("Search for cats", False)
    shell.take('{"action": "key", "keys": ["enter"]}')
    assert not shell.world.did
    shell.hear("Search for cats and dogs", True)
    shell.take('{"action": "key", "keys": ["enter"]}')
    assert len(shell.world.did) == 1


def test_done_waits_for_the_next_words(shell):
    shell.hear("Click it once", False)
    shell.take('{"action": "done"}')
    assert shell.busy
    shell.hear("Click it once", True)
    shell.take('{"action": "done"}')
    shell.take(click("X"))
    assert not shell.busy and not shell.world.did


@pytest.mark.parametrize("before,now,new", [
    ("Click save, then print.", "Click saveve, then print.", ""),
    ("The numbers from 1 to 1.", "The numbers from one to 10 in order", "in order"),
    ("Click save.", "Click save, then print", "then print"),
    ("打开记事本", "打开记事本，写一封信", "写一封信"),
    ("Click the red", "Open a new window", None)])
def test_only_what_is_new_counts(before, now, new):
    assert ls.added(before, now) == new


def test_words_and_the_screen_go_together(shell):
    shell.hear("Click the save", False)
    shell.send(b"picture", 1)
    text, image, more = shell.live.sent[-1]
    assert "Click the save" in text and image == b"picture" and not shell.box


def test_the_same_action_on_the_same_screen_is_an_echo(shell):
    shell.hear("Click it often", True)
    shell.take(click("X"), 1)
    shell.take(click("X"), 1)
    assert len(shell.world.did) == 1
    shell.take(click("X"), 2)
    assert len(shell.world.did) == 2


def test_a_tool_tag_before_the_action_does_not_hide_it():
    assert ls.parse('<tool_call>\n{"action": "done"}\n</tool_call>').kind == "done"


def test_an_answer_is_given_once_and_then_it_rests(shell):
    shell.hear("What is this?", True)
    shell.said.clear()
    for _ in range(3):
        shell.take('{"action": "say", "text": "A window."}')
    assert shell.said == ["A window."] and not shell.busy
    shell.hear("And that?", True)
    shell.take('{"action": "say", "text": "A door."}')
    assert shell.said[-1] == "A door."


def test_no_old_screen_is_sent_while_an_answer_is_owed(shell):
    import threading, time
    from PIL import Image
    shades = iter(range(0, 255, 40))
    shell.world.shot = lambda: Image.new("L", (40, 40), next(shades, 250)).convert("RGB")
    shell.world.with_pointer = lambda im: im
    shell.hear("Click it", True)
    t = threading.Thread(target=shell.look, daemon=True)
    t.start()
    time.sleep(0.45)
    assert len(shell.live.sent) == 1  # nobody has answered yet
    shell.asked_at = None
    shell.wake.set()
    time.sleep(0.2)
    assert len(shell.live.sent) == 2
    shell.hear("No, the other one", True)  # a finished sentence never waits
    time.sleep(0.2)
    assert len(shell.live.sent) == 3
    shell.over.set()


def test_an_app_is_not_started_twice(shell):
    shell.hear("Open the calculator", True)
    shell.take('{"action": "open_app", "name": "Calculator"}', 1)
    shell.take('{"action": "open_app", "name": "calculator"}', 2)
    assert len(shell.world.did) == 1 and "a moment ago" in shell.box[-1][0]


def test_reading_gives_the_cells_and_writing_waits_for_the_end_of_the_sentence(shell):
    shell.world.got = "row\tA"
    shell.hear("Add up the", False)
    shell.take('{"action": "write", "sheet": "S", "cell": "A1", "rows": [["a", 1]]}', 1)
    assert not shell.world.did and "until the user has finished" in shell.box[-1][0]
    shell.take('{"action": "read", "sheet": "S", "range": "all"}', 1)
    assert shell.box[-1][0] == "(read S all: row\tA)" and shell.sent is None
    shell.hear("Add up the numbers.", True)
    shell.take('{"action": "write", "sheet": "S", "cell": "A1", "rows": [["a", 1]]}', 2)
    assert shell.world.did[-1].rows == (("a", 1),)


def test_the_two_table_actions_are_only_offered_where_there_are_tables():
    assert '"read"' not in ls.SYSTEM and '"read"' in ls.SYSTEM_TABLES and len(ls.SCHEMA_TABLES["oneOf"]) == len(ls.SCHEMA["oneOf"]) + 2


@pytest.mark.parametrize("line", [click("Close button of the Calculator window"), '{"action": "key", "keys": ["ctrl", "s"]}',
                                  '{"action": "key", "keys": ["alt", "f4"]}', click("保存"), '{"action": "type", "text": "-1000="}'])
def test_what_is_hard_to_undo_waits_for_the_end_of_the_sentence(shell, line):
    shell.hear("Then close or save", False)
    shell.take(line)
    assert not shell.world.did
    shell.hear("Then close or save it.", True)
    shell.take(line)
    assert len(shell.world.did) == 1


def test_waiting_in_between_does_not_let_it_chatter_on(shell):
    shell.hear("Hello.", True)
    for _ in range(5):
        shell.take('{"action": "say", "text": "Hi, what can I do?"}')
        shell.take('{"action": "wait"}')
    assert len(shell.said) == 2 and shell.said[0] is None and not shell.busy


@pytest.mark.parametrize("text, passed", [("Open the", False), ("Open the calculator", True), ("打开", False), ("打开计算器", False), ("打开计算器算", True)])
def test_the_first_words_must_be_enough_to_act_on(shell, text, passed):
    shell.hear(text, False)
    assert bool(shell.box) == passed
    shell.hear(text, True)
    assert shell.box


def test_without_a_past_the_model_is_told_the_state():
    s = ls.Shell(World(), Wire(), mind="now")
    s.hear("Click filter", True)
    s.send(b"1", 1, changed=True)
    s.take(click("Filter"))
    s.tell("go on")
    s.send(changed=False)
    assert "left_click on Filter, sent. Nothing on the screen has changed" in s.live.sent[-1][0]
    s.world.do = lambda a: "it is not yours"
    s.take(click("Save"))
    s.send(b"2", 2, changed=True)
    assert "left_click on Save, not carried out: it is not yours" in s.live.sent[-1][0]


def test_every_mind_is_one_the_engine_takes():
    from live_session import BasaltCore
    assert BasaltCore.chances(ls.MINDS["quick"]) == {}
    assert BasaltCore.chances(ls.MINDS["think"]) == dict(top_p=0.95, top_k=20)
    with pytest.raises(ValueError):
        BasaltCore.chances(dict(top_p=2))


def test_after_a_click_the_model_is_told_what_was_there_not_that_it_worked():
    s = ls.Shell(World(), Wire())
    s.world.hit, s.world.where = 'button "Comments"', lambda: "Window in front: a.docx"
    s.hear("Turn on track changes", True)
    s.take(click("Track Changes"))
    s.send(b"1", 1, changed=True)
    text = s.live.sent[-1][0]
    assert 'left_click on Track Changes, was sent. At that spot was: button "Comments". The screen has changed since. Window in front: a.docx.' in text
    assert "carried out" not in text and "done" not in text.lower()
    s.send(b"2", 2, changed=True)
    assert "last action" not in s.live.sent[-1][0]  # said once


def test_a_question_said_again_waits_for_the_user_and_is_not_called_done():
    log = []
    s = ls.Shell(World(), Wire(), note=lambda kind, **_: log.append(kind))
    s.hear("Fill in the numbers", True)
    for _ in range(3):
        s.take('{"action": "say", "text": "Where are the numbers?"}')
    assert not s.busy and log[-1] == "waits" and "done" not in log


@pytest.mark.parametrize("target,asked", [("the empty area below the table", False), ("empty line after the last note", False),
                                          ("Empty Recycle Bin", True), ("Empty Deleted Items", True), ("Empty Spam now", True), ("清空回收站", True), ("Delete button", True)])
def test_an_empty_place_is_not_a_danger(shell, target, asked):
    shell.hear("Go on", True)
    shell.take(click(target))
    assert bool(shell.held) == asked and len(shell.world.did) == (not asked)


def test_a_picture_alone_does_not_say_that_the_screen_has_changed(shell):
    shell.hear("Click it", True)
    shell.take(click("X"))
    shell.send(b"same again", 1, changed=False)
    assert "Nothing on the screen has changed" in shell.live.sent[-1][0] and not shell.done


def test_an_action_is_not_told_with_a_screen_from_before_it(shell):
    import time
    shell.hear("Click it", True)
    before = time.monotonic()
    shell.take(click("X"))
    shell.send(b"old", 1, at=before, changed=True)
    assert "last action" not in shell.live.sent[-1][0]
    shell.tell("go on")
    shell.send(b"new", 2, at=time.monotonic() + 1, changed=True)
    assert "left_click on X, was sent" in shell.live.sent[-1][0]


def test_the_next_action_is_not_lost_while_the_last_one_is_told(shell):
    shell.hear("Click both", True)
    shell.take(click("A"))
    shell.world.where = lambda: shell.sent or shell.take(click("B")) or "front"  # B happens while A is being told
    shell.send(b"1", 1, changed=True)
    assert "on A, was sent" in shell.live.sent[-1][0] and shell.sent[0] == "left_click on B"


def test_stopping_forgets_the_last_action(shell):
    shell.hear("Click it", True)
    shell.take(click("X"))
    shell.hear("stop", True)
    shell.send(b"1", 1, changed=True)
    assert "last action" not in shell.live.sent[-1][0]


def test_only_a_real_start_blocks_the_next_one(shell):
    shell.world.started = False  # its window was only brought forward
    shell.hear("Open Word", True)
    for n in (1, 2):
        shell.take('{"action": "open_app", "name": "Word"}', n)
    assert len(shell.world.did) == 2


def test_an_answer_has_room_for_a_long_text():
    assert all(m["max_tokens"] >= 2000 for m in ls.MINDS.values())
