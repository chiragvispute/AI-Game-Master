import json

import pytest
from fastapi.testclient import TestClient

from app import main
from app.llm import ModelTimeoutError


@pytest.fixture
def api(tmp_path):
    application = main.create_app(
        db_path=tmp_path / "game.sqlite",
        log_path=tmp_path / "turns.jsonl",
        mock_mode=True,
    )
    return TestClient(application), application


def _new(client, session_id="test"):
    response = client.post("/api/new", json={"session_id": session_id})
    assert response.status_code == 200
    return response.json()["state"]


def test_health_and_new_game_match_contract(api):
    client, _ = api
    assert client.get("/api/health").json() == {"ok": True}
    assert client.get("/api/world").json()["rooms"]["cellar"]["name"] == "Sooty Cellar"
    assert client.get("/api/world").json()["inventory_limit"] == 5
    assert "Hearthlight" in client.get("/").text
    assert client.get("/static/app.js").status_code == 200
    assert client.get("/static/style.css").status_code == 200
    assert _new(client) == {
        "room": "cellar",
        "inventory": [],
        "health": 10,
        "coins": 5,
        "flags": {},
        "status": "playing",
    }


def test_scene_lists_current_items_exits_and_shop_stock(api):
    client, _ = api
    _new(client)
    cellar = client.get("/api/scene/test").json()
    assert [item["name"] for item in cellar["items"]] == [
        "oil lamp",
        "coil of rope",
        "old coin purse",
    ]
    assert cellar["exits"] == [
        {"direction": "up", "destination": "Hearth Kitchen", "locked": False, "key": None}
    ]

    client.post("/api/turn", json={"session_id": "test", "input": "take the old coin purse"})
    assert "old coin purse" not in [
        item["name"] for item in client.get("/api/scene/test").json()["items"]
    ]
    for command in ("go up", "go north"):
        client.post("/api/turn", json={"session_id": "test", "input": command})
    hall = client.get("/api/scene/test").json()
    upstairs = next(exit for exit in hall["exits"] if exit["direction"] == "up")
    assert upstairs["locked"] is True
    assert upstairs["key"] == "iron key"

    client.post("/api/turn", json={"session_id": "test", "input": "go east"})
    shop = client.get("/api/scene/test").json()
    assert shop["shopkeeper"]["name"] == "Marlo"
    assert shop["shopkeeper"]["stock"] == [
        {"name": "iron key", "price": 4},
        {"name": "box of matches", "price": 2},
    ]


@pytest.mark.parametrize(
    ("body", "content"),
    [
        (None, b"{"),
        (None, b"[]"),
        ({"input": "look"}, None),
        ({"session_id": "x"}, None),
        ({"session_id": "", "input": "look"}, None),
    ],
)
def test_turn_bad_body_or_fields_returns_400(api, body, content):
    client, _ = api
    if content is None:
        response = client.post("/api/turn", json=body)
    else:
        response = client.post("/api/turn", content=content, headers={"content-type": "application/json"})
    assert response.status_code == 400
    assert "error" in response.json()


def test_unknown_session_returns_404(api):
    client, _ = api
    response = client.post("/api/turn", json={"session_id": "missing", "input": "look"})
    assert response.status_code == 404


def test_invalid_action_is_200_and_does_not_change_state(api):
    client, _ = api
    original = _new(client)
    response = client.post("/api/turn", json={"session_id": "test", "input": "go north"})
    assert response.status_code == 200
    body = response.json()
    assert body["actions"] == [
        {"type": "move", "args": {"direction": "north"}, "valid": False, "reason": "no_exit"}
    ]
    assert body["state"] == original
    assert "passage" in body["narration"]


def test_multi_action_turn_stops_after_first_rejection(api):
    client, _ = api
    _new(client)
    response = client.post(
        "/api/turn",
        json={"session_id": "test", "input": "take the oil lamp and go north and take rope"},
    )
    body = response.json()
    assert [action["valid"] for action in body["actions"]] == [True, False]
    assert [action["type"] for action in body["actions"]] == ["take", "move"]
    assert body["state"]["inventory"] == ["oil_lamp"]


def test_clarification_and_non_game_input_leave_state_unchanged(api):
    client, _ = api
    start = _new(client)
    first = client.post("/api/turn", json={"session_id": "test", "input": "What is the meaning of life?"}).json()
    assert first["actions"] == []
    assert first["needs_clarification"] is False
    assert first["state"] == start


def test_save_and_load_restore_session_state(api):
    client, _ = api
    _new(client)
    client.post("/api/turn", json={"session_id": "test", "input": "take the oil lamp"})
    assert client.post("/api/save", json={"session_id": "test"}).json() == {"saved": True}
    client.post("/api/turn", json={"session_id": "test", "input": "take the rope"})
    loaded = client.post("/api/load", json={"session_id": "test"}).json()["state"]
    assert loaded["inventory"] == ["oil_lamp"]
    assert loaded["room"] == "cellar"


def test_state_survives_app_restart(api, tmp_path):
    client, _ = api
    _new(client, "persistent")
    client.post("/api/turn", json={"session_id": "persistent", "input": "take the oil lamp"})
    restarted = main.create_app(
        db_path=tmp_path / "game.sqlite",
        log_path=tmp_path / "turns.jsonl",
        mock_mode=True,
    )
    response = TestClient(restarted).post(
        "/api/turn", json={"session_id": "persistent", "input": "what am I carrying?"}
    )
    assert response.json()["state"]["inventory"] == ["oil_lamp"]


def test_debug_returns_parsed_actions_and_timings(api):
    client, _ = api
    _new(client)
    client.post("/api/turn", json={"session_id": "test", "input": "take the oil lamp"})
    debug = client.get("/api/debug/test").json()
    assert debug["last_turn"]["input"] == "take the oil lamp"
    assert debug["last_turn"]["parsed_actions"][0]["args"]["item"] == "oil_lamp"
    assert "engine_s" in debug["last_turn"]["timings"]


def test_debug_returns_only_the_requested_sessions_last_turn(api):
    client, _ = api
    _new(client, "one")
    _new(client, "two")
    client.post("/api/turn", json={"session_id": "one", "input": "look around"})
    client.post("/api/turn", json={"session_id": "two", "input": "take the oil lamp"})
    assert client.get("/api/debug/one").json()["last_turn"]["session_id"] == "one"


def test_model_timeout_returns_503_and_does_not_change_state(api, monkeypatch):
    client, application = api
    _new(client)
    monkeypatch.setattr(
        main.parser,
        "parse_input",
        lambda *args, **kwargs: (_ for _ in ()).throw(ModelTimeoutError("timeout")),
    )
    response = client.post("/api/turn", json={"session_id": "test", "input": "take the oil lamp"})
    assert response.status_code == 503
    assert application.state.store.get("test")["inventory"] == []


def test_narrator_timeout_does_not_commit_engine_changes(api, monkeypatch):
    client, application = api
    _new(client)
    monkeypatch.setattr(
        main.narrator,
        "narrate",
        lambda *args, **kwargs: (_ for _ in ()).throw(ModelTimeoutError("timeout")),
    )
    response = client.post("/api/turn", json={"session_id": "test", "input": "take the oil lamp"})
    assert response.status_code == 503
    assert application.state.store.get("test")["inventory"] == []


def test_shopkeeper_timeout_does_not_commit_an_earlier_action(api, monkeypatch):
    client, application = api
    _new(client)
    for command in ("go up", "go north", "go east"):
        client.post("/api/turn", json={"session_id": "test", "input": command})
    monkeypatch.setattr(
        main.shopkeeper,
        "reply",
        lambda *args, **kwargs: (_ for _ in ()).throw(ModelTimeoutError("timeout")),
    )
    response = client.post(
        "/api/turn",
        json={"session_id": "test", "input": "buy the iron key and talk to Marlo"},
    )
    assert response.status_code == 503
    saved = application.state.store.get("test")
    assert saved["inventory"] == []
    assert saved["coins"] == 5


def test_talk_turn_combines_narrator_and_shopkeeper_reply(api):
    client, _ = api
    _new(client)
    for command in ("go up", "go north", "go east"):
        client.post("/api/turn", json={"session_id": "test", "input": command})
    response = client.post(
        "/api/turn", json={"session_id": "test", "input": "talk to Marlo"}
    ).json()
    assert "welcoming smile" in response["narration"]
    assert "Marlo beams" in response["narration"]


def test_game_over_turn_has_no_actions_and_unchanged_state(api):
    client, _ = api
    _new(client)
    client.post("/api/turn", json={"session_id": "test", "input": "take the coin purse"})
    client.post("/api/turn", json={"session_id": "test", "input": "go up"})
    client.post("/api/turn", json={"session_id": "test", "input": "take the brass key"})
    client.post("/api/turn", json={"session_id": "test", "input": "go north"})
    client.post("/api/turn", json={"session_id": "test", "input": "go west"})
    client.post("/api/turn", json={"session_id": "test", "input": "go east"})
    client.post("/api/turn", json={"session_id": "test", "input": "go east"})
    client.post("/api/turn", json={"session_id": "test", "input": "sell the coin purse"})
    client.post("/api/turn", json={"session_id": "test", "input": "buy the iron key"})
    client.post("/api/turn", json={"session_id": "test", "input": "buy the matches"})
    client.post("/api/turn", json={"session_id": "test", "input": "go west"})
    client.post("/api/turn", json={"session_id": "test", "input": "use the iron key on upstairs door"})
    client.post("/api/turn", json={"session_id": "test", "input": "go up"})
    client.post("/api/turn", json={"session_id": "test", "input": "go up"})
    won = client.post("/api/turn", json={"session_id": "test", "input": "use matches"}).json()["state"]
    assert won["status"] == "won"
    ended = client.post("/api/turn", json={"session_id": "test", "input": "go down"}).json()
    assert ended["actions"] == []
    assert ended["state"] == won
