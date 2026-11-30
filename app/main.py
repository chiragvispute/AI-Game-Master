"""FastAPI entry point for the Hearthlight game."""

import json
import os
import threading
import time
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app import narrator, parser, shopkeeper
from app.engine import new_state, run_actions
from app.llm import ModelError
from app.store import StateStore
from app.world import load_world


ROOT = Path(__file__).resolve().parents[1]
PRIVATE_FLAGS = {"room_items", "shop_stock", "unlocked_exits", "consumed_items"}


def create_app(
    *,
    world_path: str | Path | None = None,
    db_path: str | Path | None = None,
    log_path: str | Path | None = None,
    mock_mode: bool | None = None,
) -> FastAPI:
    world = load_world(world_path or ROOT / "world.yaml")
    store = StateStore(db_path or os.getenv("DB_PATH", "game.db"))
    turns_log = Path(log_path or os.getenv("LOG_PATH", "logs/turns.jsonl"))
    if mock_mode is None:
        mock_mode = os.getenv("MOCK_LLM", "0") == "1"

    application = FastAPI(title="Hearthlight")
    application.mount(
        "/static",
        StaticFiles(directory=ROOT / "static"),
        name="static",
    )
    application.state.world = world
    application.state.store = store
    application.state.log_path = turns_log
    application.state.mock_mode = mock_mode
    application.state.log_lock = threading.Lock()

    @application.exception_handler(HTTPException)
    async def http_error_handler(request: Request, error: HTTPException):
        return JSONResponse(
            status_code=error.status_code,
            content={"error": str(error.detail)},
        )

    @application.get("/api/health")
    async def health():
        return {"ok": True}

    @application.get("/api/world")
    async def get_world():
        return {
            "rooms": {
                room_id: {
                    "name": room["name"],
                    "description": room.get("description", ""),
                    "exits": dict(room["exits"]),
                }
                for room_id, room in world["rooms"].items()
            },
            "items": {
                item_id: {"name": item["name"], "portable": item["portable"]}
                for item_id, item in world["items"].items()
            },
            "shopkeeper": {
                "id": world["shopkeeper"]["id"],
                "room": world["shopkeeper"]["room"],
            },
            "inventory_limit": 5,
        }

    @application.get("/api/scene/{session_id}")
    async def get_scene(session_id: str):
        state = store.get(session_id)
        if state is None:
            raise HTTPException(status_code=404, detail="Unknown session")

        room_id = state["room"]
        room = world["rooms"][room_id]
        flags = state.get("flags", {})
        initial_room_items = {
            current_room: list(details.get("items", []))
            for current_room, details in world["rooms"].items()
        }
        room_items = flags.get("room_items", initial_room_items)
        unlocked = flags.get("unlocked_exits", [])
        exits = []
        for direction, destination in room["exits"].items():
            key_id = room.get("locked", {}).get(direction)
            exits.append({
                "direction": direction,
                "destination": world["rooms"][destination]["name"],
                "locked": bool(
                    key_id and f"{room_id}:{direction}" not in unlocked
                ),
                "key": world["items"][key_id]["name"] if key_id else None,
            })

        shopkeeper = None
        npc = world["shopkeeper"]
        if room_id == npc["room"]:
            stock = flags.get("shop_stock", npc.get("stock", {}))
            shopkeeper = {
                "name": npc["id"].capitalize(),
                "stock": [
                    {
                        "name": world["items"][item_id]["name"],
                        "price": price,
                    }
                    for item_id, price in stock.items()
                ],
            }

        return {
            "room": room["name"],
            "items": [
                {
                    "name": world["items"][item_id]["name"],
                    "portable": world["items"][item_id]["portable"],
                }
                for item_id in room_items.get(room_id, [])
            ],
            "exits": exits,
            "shopkeeper": shopkeeper,
        }

    @application.get("/")
    async def index():
        return FileResponse(ROOT / "static" / "index.html")

    @application.post("/api/new")
    async def start_game(request: Request):
        body = await _read_object(request)
        session_id = _required_string(body, "session_id")
        state = new_state(world)
        store.create(session_id, state)
        return {"state": _public_state(state)}

    @application.post("/api/turn")
    async def play_turn(request: Request):
        body = await _read_object(request)
        session_id = _required_string(body, "session_id")
        player_text = _required_string(body, "input", allow_empty=True)
        state = store.get(session_id)
        if state is None:
            raise HTTPException(status_code=404, detail="Unknown session")

        if state["status"] != "playing":
            response = {
                "narration": "This adventure has ended. Start a new game to explore again.",
                "actions": [],
                "needs_clarification": False,
                "state": _public_state(state),
            }
            _write_log(application, {
                "session_id": session_id,
                "input": player_text,
                "raw_model_outputs": [],
                "parsed_actions": [],
                "validation_results": [],
                "timings": {"model_s": 0.0, "engine_s": 0.0},
            })
            return response

        parse_started = time.perf_counter()
        try:
            parsed = parser.parse_input(
                player_text, state, world, mock_mode=application.state.mock_mode
            )
        except ModelError as error:
            _write_log(application, {
                "session_id": session_id,
                "input": player_text,
                "raw_model_outputs": [],
                "parsed_actions": [],
                "validation_results": [],
                "timings": {"model_s": time.perf_counter() - parse_started, "engine_s": 0.0},
                "error": str(error),
            })
            raise HTTPException(status_code=503, detail="The local storyteller is unavailable")

        engine_started = time.perf_counter()
        if parsed["clarify"]:
            changed, validation_results = state, []
        else:
            changed, validation_results = run_actions(state, parsed["actions"], world)
        engine_s = time.perf_counter() - engine_started

        narrator_raw: list[str] = []
        narrator_s = 0.0
        shop_raw: list[str] = []
        shop_s = 0.0
        try:
            narration_text, narrator_raw, narrator_s = narrator.narrate(
                validation_results,
                changed,
                world,
                clarify=parsed["clarify"],
                reply=parsed["reply"],
                mock_mode=application.state.mock_mode,
            )
            talk = next(
                (
                    result for result in validation_results
                    if result["valid"] and result["type"] == "talk"
                ),
                None,
            )
            if talk:
                dialogue, shop_raw, shop_s = shopkeeper.reply(
                    talk["args"]["message"],
                    changed,
                    world,
                    mock_mode=application.state.mock_mode,
                )
                narration_text = f"{narration_text} {dialogue}".strip()
        except ModelError as error:
            _write_log(application, {
                "session_id": session_id,
                "input": player_text,
                "raw_model_outputs": parsed["raw_outputs"] + narrator_raw + shop_raw,
                "parsed_actions": parsed["actions"],
                "validation_results": validation_results,
                "timings": {
                    "parser_s": parsed["elapsed_s"],
                    "narrator_s": narrator_s,
                    "shopkeeper_s": shop_s,
                    "engine_s": engine_s,
                    "model_s": parsed["elapsed_s"] + narrator_s + shop_s,
                },
                "error": str(error),
            })
            raise HTTPException(status_code=503, detail="The local storyteller is unavailable")

        response_actions = [
            {
                "type": result["type"],
                "args": result["args"],
                "valid": result["valid"],
                "reason": result["reason"],
            }
            for result in validation_results
        ]
        raw_model_outputs = parsed["raw_outputs"] + narrator_raw + shop_raw
        model_s = parsed["elapsed_s"] + narrator_s + shop_s
        log_entry = {
            "session_id": session_id,
            "input": player_text,
            "raw_model_outputs": raw_model_outputs,
            "parsed_actions": parsed["actions"],
            "validation_results": validation_results,
            "timings": {
                "parser_s": parsed["elapsed_s"],
                "narrator_s": narrator_s,
                "shopkeeper_s": shop_s,
                "engine_s": engine_s,
                "model_s": model_s,
            },
        }
        # A failed log write or model call leaves the saved session unchanged.
        _write_log(application, log_entry)
        if changed != state:
            store.put(session_id, changed)

        return {
            "narration": narration_text,
            "actions": response_actions,
            "needs_clarification": parsed["clarify"] is not None,
            "state": _public_state(changed),
        }

    @application.post("/api/save")
    async def save_game(request: Request):
        body = await _read_object(request)
        session_id = _required_string(body, "session_id")
        if not store.save(session_id):
            raise HTTPException(status_code=404, detail="Unknown session")
        return {"saved": True}

    @application.post("/api/load")
    async def load_game(request: Request):
        body = await _read_object(request)
        session_id = _required_string(body, "session_id")
        if store.get(session_id) is None:
            raise HTTPException(status_code=404, detail="Unknown session")
        state = store.load(session_id)
        if state is None:
            raise HTTPException(status_code=404, detail="No saved game")
        return {"state": _public_state(state)}

    @application.get("/api/debug/{session_id}")
    async def debug(session_id: str):
        state = store.get(session_id)
        if state is None:
            raise HTTPException(status_code=404, detail="Unknown session")
        return {
            "session_id": session_id,
            "state": _public_state(state),
            "engine_state": state,
            "last_turn": _last_turn(application, session_id),
        }

    return application


async def _read_object(request: Request) -> dict[str, Any]:
    try:
        value = await request.json()
    except (json.JSONDecodeError, UnicodeDecodeError, ValueError):
        raise HTTPException(status_code=400, detail="Request body must be valid JSON")
    if not isinstance(value, dict):
        raise HTTPException(status_code=400, detail="Request body must be a JSON object")
    return value


def _required_string(body: dict[str, Any], key: str, allow_empty: bool = False) -> str:
    value = body.get(key)
    if not isinstance(value, str) or (not allow_empty and not value.strip()):
        raise HTTPException(status_code=400, detail=f"Missing or invalid field: {key}")
    return value if allow_empty else value.strip()


def _public_state(state: dict[str, Any]) -> dict[str, Any]:
    flags = {
        key: value
        for key, value in state.get("flags", {}).items()
        if key not in PRIVATE_FLAGS
    }
    return {
        "room": state["room"],
        "inventory": list(state["inventory"]),
        "health": state["health"],
        "coins": state["coins"],
        "flags": flags,
        "status": state["status"],
    }


def _write_log(application: FastAPI, entry: dict[str, Any]) -> None:
    path: Path = application.state.log_path
    path.parent.mkdir(parents=True, exist_ok=True)
    with application.state.log_lock, path.open("a", encoding="utf-8") as log_file:
        log_file.write(json.dumps(entry, ensure_ascii=False, separators=(",", ":")) + "\n")
        log_file.flush()


def _last_turn(application: FastAPI, session_id: str) -> dict[str, Any] | None:
    path: Path = application.state.log_path
    if not path.exists():
        return None
    last: dict[str, Any] | None = None
    with application.state.log_lock, path.open(encoding="utf-8") as log_file:
        for line in log_file:
            entry = json.loads(line)
            if entry.get("session_id") == session_id:
                last = entry
    return last


app = create_app()
