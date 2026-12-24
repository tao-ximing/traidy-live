import json
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import pytest

from desktop_pages import Fixture, serve


def get(url):
    with urlopen(url, timeout=5) as r:
        return r.status, r.read()


def post(url, data):
    req = Request(url, json.dumps(data).encode(), {"Content-Type": "application/json"})
    with urlopen(req, timeout=5) as r:
        return r.status


def test_sources_record_visits_and_hide_unknown_pages():
    fx = Fixture(2)
    server, url = serve(fx)
    try:
        assert url.startswith("http://127.0.0.1:")
        status, body = get(url)
        assert status == 200 and b"/source/Friday" in body
        status, body = get(url + "source/Friday")
        assert b"F11" in body
        with pytest.raises(HTTPError):
            get(url + "source/Elsewhere")
        assert fx.result()["seen"] == ["Friday"]
    finally:
        server.shutdown()


def test_board_turns_real_clicks_into_frozen_events():
    fx = Fixture(19)
    server, url = serve(fx)
    try:
        status, png = get(url + "frame.png")
        assert status == 200 and png[:4] == b"\x89PNG"
        tx, ty = fx.board.targets[0]
        assert post(url + "event", {"op": "click", "x": round(tx / 1.28), "y": round(ty / 0.72)}) == 204
        assert fx.result()["score"]["hits"] == 1
        for bad in ({"op": "type", "x": 1, "y": 1}, {"op": "click", "x": 2000, "y": 1}, {"op": "click"}):
            with pytest.raises(HTTPError):
                post(url + "event", bad)
        assert len(fx.result()["events"]) == 1
    finally:
        server.shutdown()


def test_board_page_is_not_served_for_document_tasks():
    fx = Fixture(5)
    assert fx.board is None and not fx.sources
