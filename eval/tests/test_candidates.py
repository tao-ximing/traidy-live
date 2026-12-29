from candidates import finds, middle, once, pieces, share


def word(text, left, right, top=0, bottom=20):
    return {"text": text, "box": [left, top, right, bottom]}


def test_the_click_goes_to_the_middle():
    assert middle((10, 20, 30, 60)) == (20, 40)


def test_a_box_finds_a_target_when_its_middle_lies_in_it():
    target = (100, 100, 140, 140)
    assert finds((105, 105, 135, 135), target)
    assert not finds((141, 100, 181, 140), target)


def test_a_box_that_holds_half_the_screen_finds_nothing():
    assert not finds((0, 0, 240, 240), (100, 100, 140, 140))


def test_buttons_side_by_side_are_two_pieces_and_a_sentence_is_one():
    assert [p["text"] for p in pieces([word("Add", 0, 40), word("to", 46, 60), word("Cancel", 200, 260)])] == ["Add to", "Cancel"]
    assert pieces([word("b", 50, 60), word("a", 30, 45)])[0]["box"] == [30, 0, 60, 20]
    assert pieces([]) == []


def test_a_text_in_its_button_is_not_a_second_place():
    button, inside, beside = (0, 0, 100, 40), (20, 10, 80, 30), (200, 10, 260, 30)
    assert once([button], [inside, beside]) == [button, beside]
    assert len(once([(0, 0, 1000, 1000)], [inside])) == 2  # a whole panel does not take the names of what stands in it


def test_share_of_nothing():
    assert share([]) == "0/0" and share([True, False]) == "1/2 = 50%"
