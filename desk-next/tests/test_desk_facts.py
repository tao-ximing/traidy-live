import pytest

import desk_facts as df

OPEN = {1: ("code.exe", "config.js - k_spec - Visual Studio Code"), 2: ("winword.exe", "wishes.docx - Word"),
        3: ("msedge.exe", "Shop - 个人 - Microsoft\u200b Edge"), 4: ("explorer.exe", "Excel"), 5: ("mspaint.exe", "a.png - Paint")}


@pytest.mark.parametrize("name,stem,found", [
    ("Visual Studio Code", "code", [1]), ("VS Code", "code", [1]), ("Word", "", [2]), ("Microsoft Word", "", [2]),
    ("Microsoft Edge", "msedge", [3]), ("画图", "mspaint.exe", [5]), ("Excel", "", []), ("PowerPoint", "", []),
    ("wishes.docx - Word", "", [2])])
def test_the_open_window_is_found(name, stem, found):
    assert df.matching(name, OPEN, stem) == found


def test_of_two_windows_none_is_chosen_but_a_title_is():
    two = {**OPEN, 6: ("winword.exe", "notes.docx - Word")}
    assert df.matching("Word", two) == [2, 6] and df.matching("notes.docx - Word", two) == [6]


def test_an_unnamed_control_is_unknown():
    assert df.called({}) == "unknown" and df.called(dict(type="button", name="Comments")) == 'button "Comments"'


def test_a_page_called_word_is_not_word():
    page = {7: ("chrome.exe", "Word"), 8: ("winword.exe", "a.docx - Word")}
    assert df.matching("Word", page) == [8]
