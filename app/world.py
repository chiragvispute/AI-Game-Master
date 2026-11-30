"""Loading and structural validation for data-driven game worlds."""

from pathlib import Path
from typing import Any

import yaml


World = dict[str, Any]


def load_world(path: str | Path) -> World:
    """Load a YAML world and reject broken references before the app starts."""
    with Path(path).open(encoding="utf-8") as world_file:
        world = yaml.safe_load(world_file)
    validate_world(world)
    return world


def validate_world(world: World) -> None:
    if not isinstance(world, dict):
        raise ValueError("World must be a mapping")

    required = {"start", "rooms", "items", "shopkeeper", "win"}
    if not required.issubset(world):
        raise ValueError(f"World is missing keys: {sorted(required - world.keys())}")

    rooms = world["rooms"]
    items = world["items"]
    shopkeeper = world["shopkeeper"]
    start = world["start"]
    if not all(isinstance(value, dict) for value in (rooms, items, shopkeeper, start)):
        raise ValueError("start, rooms, items, and shopkeeper must be mappings")
    if not rooms or not items:
        raise ValueError("World must define at least one room and one item")

    room_ids = set(rooms)
    item_ids = set(items)
    if start.get("room") not in room_ids:
        raise ValueError("Starting room does not exist")
    if not isinstance(start.get("inventory", []), list):
        raise ValueError("Starting inventory must be a list")
    if not _is_nonnegative_int(start.get("health")) or start["health"] > 10:
        raise ValueError("Starting health must be between 0 and 10")
    if not _is_nonnegative_int(start.get("coins")):
        raise ValueError("Starting coins must be a nonnegative integer")

    for item_id, item in items.items():
        if not isinstance(item, dict) or not isinstance(item.get("name"), str):
            raise ValueError(f"Item {item_id!r} must have a name")
        if not isinstance(item.get("portable"), bool):
            raise ValueError(f"Item {item_id!r} must define portable as a boolean")
        if not _is_nonnegative_int(item.get("value")):
            raise ValueError(f"Item {item_id!r} must have a nonnegative value")
        effect = item.get("use")
        if effect is not None:
            if not isinstance(effect, dict) or effect.get("type") not in {"heal", "set_flag"}:
                raise ValueError(f"Item {item_id!r} has an invalid use effect")
            if effect["type"] == "heal" and not _is_nonnegative_int(effect.get("amount")):
                raise ValueError(f"Item {item_id!r} has an invalid healing amount")
            if effect["type"] == "set_flag" and (
                not isinstance(effect.get("flag"), str) or effect.get("room") not in room_ids
            ):
                raise ValueError(f"Item {item_id!r} has an invalid flag effect")

    placements: list[str] = []
    for room_id, room in rooms.items():
        if not isinstance(room, dict) or not isinstance(room.get("exits", {}), dict):
            raise ValueError(f"Room {room_id!r} must define exits as a mapping")
        if not isinstance(room.get("items", []), list):
            raise ValueError(f"Room {room_id!r} items must be a list")
        if not _is_nonnegative_int(room.get("health_drain", 0)):
            raise ValueError(f"Room {room_id!r} health_drain must be nonnegative")
        for destination in room.get("exits", {}).values():
            if destination not in room_ids:
                raise ValueError(f"Room {room_id!r} has an exit to unknown room {destination!r}")
        for direction, key_id in room.get("locked", {}).items():
            if direction not in room.get("exits", {}):
                raise ValueError(f"Locked exit {room_id}:{direction} does not exist")
            if key_id not in item_ids or not items[key_id]["portable"]:
                raise ValueError(f"Locked exit {room_id}:{direction} has an invalid key")
        for item_id in room.get("items", []):
            if item_id not in item_ids:
                raise ValueError(f"Room {room_id!r} contains unknown item {item_id!r}")
            placements.append(item_id)

    for item_id in start.get("inventory", []):
        if item_id not in item_ids:
            raise ValueError(f"Starting inventory contains unknown item {item_id!r}")
        if not items[item_id]["portable"]:
            raise ValueError(f"Starting inventory contains non-portable item {item_id!r}")
        placements.append(item_id)

    if shopkeeper.get("room") not in room_ids or not isinstance(shopkeeper.get("stock", {}), dict):
        raise ValueError("Shopkeeper must have a valid room and stock mapping")
    for item_id, price in shopkeeper.get("stock", {}).items():
        if item_id not in item_ids or not items[item_id]["portable"]:
            raise ValueError(f"Shop stock contains invalid item {item_id!r}")
        if not _is_nonnegative_int(price):
            raise ValueError(f"Shop price for {item_id!r} must be nonnegative")
        placements.append(item_id)

    if sorted(placements) != sorted(item_ids):
        raise ValueError("Every item must have exactly one starting location")

    win = world["win"]
    if not isinstance(win, dict) or win.get("room") not in room_ids:
        raise ValueError("Win condition must name a valid room")
    if not isinstance(win.get("requires"), dict) or not isinstance(win["requires"].get("flag"), str):
        raise ValueError("Win condition must require a flag")

    if shopkeeper.get("id") is None:
        raise ValueError("Shopkeeper must define an id")


def _is_nonnegative_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0
