"""Pure game rules: actions either commit completely or leave state unchanged."""

from copy import deepcopy
from typing import Any, Iterable


State = dict[str, Any]
World = dict[str, Any]
_BOOKKEEPING = ("room_items", "shop_stock", "unlocked_exits", "consumed_items")


def new_state(world: World) -> State:
    start = world["start"]
    return {
        "room": start["room"],
        "inventory": list(start.get("inventory", [])),
        "health": start["health"],
        "coins": start["coins"],
        "flags": {},
        "status": "playing",
    }


def apply_action(state: State, action: Any, world: World) -> tuple[State, dict[str, Any]]:
    """Return a new state and a result; invalid actions never mutate the input."""
    if state.get("status") != "playing":
        return _rejected(state, "game_over")
    if not isinstance(action, dict) or not isinstance(action.get("args"), dict):
        return _rejected(state, "invalid_args")

    action_type = action.get("type")
    args = action["args"]
    next_state = deepcopy(state)
    room_id = state.get("room")
    room = world["rooms"].get(room_id)
    if room is None:
        return _rejected(state, "invalid_args")

    if action_type == "move":
        if not _only_keys(args, {"direction", "room"}):
            return _rejected(state, "invalid_args")
        direction = _move_direction(args, room, world)
        if direction is None:
            return _rejected(state, "invalid_args")
        destination = room["exits"].get(direction)
        if destination is None:
            return _rejected(state, "no_exit")
        unlocked = _unlocked_exits(state, world)
        if direction in room.get("locked", {}) and f"{room_id}:{direction}" not in unlocked:
            return _rejected(state, "locked")
        next_state["room"] = destination
        next_state["health"] -= world["rooms"][destination].get("health_drain", 0)
        event = f"Moved from {room_id} to {destination}."
        return _finish(next_state, world, [event])

    if action_type == "take":
        if not _exact_keys(args, {"item"}) or not _known_item(args["item"], world):
            return _rejected(state, "invalid_args")
        item_id = args["item"]
        if item_id not in _room_items(state, world).get(room_id, []):
            return _rejected(state, "not_here")
        if not world["items"][item_id]["portable"]:
            return _rejected(state, "not_portable")
        if len(state.get("inventory", [])) >= 5:
            return _rejected(state, "inventory_full")
        _ensure_bookkeeping(next_state, world)
        next_state["flags"]["room_items"][room_id].remove(item_id)
        next_state["inventory"].append(item_id)
        return _finish(next_state, world, [f"Took {item_id}."])

    if action_type == "drop":
        if not _exact_keys(args, {"item"}) or not _known_item(args["item"], world):
            return _rejected(state, "invalid_args")
        item_id = args["item"]
        if item_id not in state.get("inventory", []):
            return _rejected(state, "not_held")
        _ensure_bookkeeping(next_state, world)
        next_state["inventory"].remove(item_id)
        next_state["flags"]["room_items"][room_id].append(item_id)
        return _finish(next_state, world, [f"Dropped {item_id} in {room_id}."])

    if action_type == "use":
        if not _only_keys(args, {"item", "target"}) or "item" not in args:
            return _rejected(state, "invalid_args")
        item_id = args["item"]
        if not _known_item(item_id, world):
            return _rejected(state, "invalid_args")
        if item_id not in state.get("inventory", []):
            return _rejected(state, "not_held")

        effect = world["items"][item_id].get("use")
        if effect and effect["type"] == "heal":
            _ensure_bookkeeping(next_state, world)
            next_state["inventory"].remove(item_id)
            next_state["flags"]["consumed_items"].append(item_id)
            next_state["health"] = min(10, next_state["health"] + effect["amount"])
            return _finish(next_state, world, [f"Used {item_id} and recovered health."])

        if effect and effect["type"] == "set_flag":
            if room_id != effect["room"]:
                return _rejected(state, "invalid_args")
            _ensure_bookkeeping(next_state, world)
            next_state["inventory"].remove(item_id)
            next_state["flags"]["consumed_items"].append(item_id)
            next_state["flags"][effect["flag"]] = True
            return _finish(next_state, world, [f"Used {item_id}; {effect['flag']} is set."])

        lock = _matching_lock(state, args.get("target"), item_id, world)
        if lock is None:
            return _rejected(state, "invalid_args")
        _ensure_bookkeeping(next_state, world)
        current_room, direction = lock
        unlocked = next_state["flags"]["unlocked_exits"]
        if f"{current_room}:{direction}" not in unlocked:
            _unlock_pair(unlocked, current_room, direction, world)
        return _finish(next_state, world, [f"Unlocked {current_room}:{direction}."])

    if action_type == "talk":
        if not _exact_keys(args, {"npc", "message"}) or not isinstance(args["message"], str):
            return _rejected(state, "invalid_args")
        npc = world["shopkeeper"]
        if args["npc"] != npc["id"]:
            return _rejected(state, "invalid_args")
        if room_id != npc["room"]:
            return _rejected(state, "not_here")
        return _finish(next_state, world, [f"Talked to {npc['id']}."])

    if action_type == "trade":
        if not _exact_keys(args, {"npc", "item", "mode"}) or not _known_item(args["item"], world):
            return _rejected(state, "invalid_args")
        npc = world["shopkeeper"]
        if (
            args["npc"] != npc["id"]
            or not isinstance(args["mode"], str)
            or args["mode"] not in {"buy", "sell"}
        ):
            return _rejected(state, "invalid_args")
        if room_id != npc["room"]:
            return _rejected(state, "not_here")
        item_id = args["item"]
        stock = _shop_stock(state, world)
        if args["mode"] == "buy":
            if item_id not in stock:
                return _rejected(state, "not_in_stock")
            if state["coins"] < stock[item_id]:
                return _rejected(state, "cant_afford")
            if len(state.get("inventory", [])) >= 5:
                return _rejected(state, "inventory_full")
            _ensure_bookkeeping(next_state, world)
            price = next_state["flags"]["shop_stock"].pop(item_id)
            next_state["coins"] -= price
            next_state["inventory"].append(item_id)
            return _finish(next_state, world, [f"Bought {item_id} for {price} coins."])

        if item_id not in state.get("inventory", []):
            return _rejected(state, "not_held")
        _ensure_bookkeeping(next_state, world)
        next_state["inventory"].remove(item_id)
        proceeds = world["items"][item_id]["value"] // 2
        next_state["coins"] += proceeds
        next_state["flags"]["shop_stock"][item_id] = world["items"][item_id]["value"]
        return _finish(next_state, world, [f"Sold {item_id} for {proceeds} coins."])

    if action_type == "look":
        if not _only_keys(args, {"target"}):
            return _rejected(state, "invalid_args")
        target = args.get("target")
        if target is not None and not _look_target_exists(target, state, world):
            return _rejected(state, "not_here")
        return _finish(next_state, world, [f"Looked around {room_id}."])

    if action_type == "inventory":
        if args:
            return _rejected(state, "invalid_args")
        return _finish(next_state, world, ["Checked inventory."])

    return _rejected(state, "invalid_args")


def run_actions(state: State, actions: Iterable[Any], world: World) -> tuple[State, list[dict[str, Any]]]:
    """Apply actions in order and omit every action after the first rejection."""
    current = deepcopy(state)
    attempted: list[dict[str, Any]] = []
    for action in actions:
        current, result = apply_action(current, action, world)
        attempted.append({
            "type": action.get("type") if isinstance(action, dict) else None,
            "args": deepcopy(action.get("args", {})) if isinstance(action, dict) else {},
            **result,
        })
        if not result["valid"]:
            break
    return current, attempted


def check_invariants(state: State, world: World) -> list[str]:
    """Return descriptions of every violated rule, or an empty list."""
    errors: list[str] = []
    if state.get("room") not in world["rooms"]:
        errors.append("invalid room")
    if not isinstance(state.get("inventory"), list):
        errors.append("inventory must be a list")
        inventory: list[Any] = []
    else:
        inventory = state["inventory"]
        if len(inventory) > 5:
            errors.append("inventory exceeds five items")
        if len(inventory) != len(set(inventory)):
            errors.append("inventory contains duplicate items")

    health = state.get("health")
    if not isinstance(health, int) or isinstance(health, bool) or not 0 <= health <= 10:
        errors.append("health is outside 0-10")
    coins = state.get("coins")
    if not isinstance(coins, int) or isinstance(coins, bool) or coins < 0:
        errors.append("coins are negative or not an integer")

    flags = state.get("flags")
    if not isinstance(flags, dict):
        errors.append("flags must be a mapping")
        flags = {}
    room_items = flags.get("room_items", _initial_room_items(world))
    stock = flags.get("shop_stock", deepcopy(world["shopkeeper"].get("stock", {})))
    consumed = flags.get("consumed_items", [])
    if not isinstance(room_items, dict) or not isinstance(stock, dict) or not isinstance(consumed, list):
        errors.append("item bookkeeping has an invalid shape")
    else:
        locations = list(inventory) + list(consumed) + list(stock)
        for room_contents in room_items.values():
            if not isinstance(room_contents, list):
                errors.append("room item list is invalid")
                continue
            locations.extend(room_contents)
        counts = {item_id: locations.count(item_id) for item_id in set(locations) | set(world["items"])}
        for item_id in world["items"]:
            if counts[item_id] != 1:
                errors.append(f"item {item_id} exists {counts[item_id]} times")
        for item_id in set(locations) - set(world["items"]):
            errors.append(f"unknown item {item_id}")
        for item_id, price in stock.items():
            if not isinstance(price, int) or isinstance(price, bool) or price < 0:
                errors.append(f"invalid shop price for {item_id}")

    unlocked = flags.get("unlocked_exits", [])
    if not isinstance(unlocked, list):
        errors.append("unlocked_exits must be a list")
    else:
        known_locks = {
            f"{room_id}:{direction}"
            for room_id, room in world["rooms"].items()
            for direction in room.get("locked", {})
        }
        if len(unlocked) != len(set(unlocked)) or set(unlocked) - known_locks:
            errors.append("unlocked_exits contains invalid entries")

    status = state.get("status")
    won = _meets_win_condition(state, world)
    if status not in {"playing", "won", "lost"}:
        errors.append("invalid status")
    elif status == "won" and not won:
        errors.append("won status does not meet the win condition")
    elif status == "lost" and health != 0:
        errors.append("lost status requires zero health")
    elif status == "playing" and (health == 0 or won):
        errors.append("playing status conflicts with health or win condition")
    return errors


def _finish(state: State, world: World, events: list[str]) -> tuple[State, dict[str, Any]]:
    if state["health"] <= 0:
        state["health"] = 0
        state["status"] = "lost"
        events.append("Health reached zero.")
    elif _meets_win_condition(state, world):
        state["status"] = "won"
        events.append("The beacon is lit.")
    return state, {"valid": True, "reason": None, "events": events}


def _rejected(state: State, reason: str) -> tuple[State, dict[str, Any]]:
    return deepcopy(state), {"valid": False, "reason": reason, "events": []}


def _move_direction(args: dict[str, Any], room: dict[str, Any], world: World) -> str | None:
    if len(args) != 1:
        return None
    if "direction" in args:
        return args["direction"] if isinstance(args["direction"], str) else None
    destination = args.get("room")
    if not isinstance(destination, str):
        return None
    matches = [direction for direction, room_id in room["exits"].items() if room_id == destination]
    return matches[0] if len(matches) == 1 else None


def _matching_lock(
    state: State, target: Any, item_id: str, world: World
) -> tuple[str, str] | None:
    if target is not None and not isinstance(target, str):
        return None
    room_id = state["room"]
    room = world["rooms"][room_id]
    matches = [
        direction for direction, key_id in room.get("locked", {}).items()
        if key_id == item_id
        and (target is None or target in {direction, room["exits"][direction]})
    ]
    if len(matches) != 1:
        return None
    return room_id, matches[0]


def _unlock_pair(unlocked: list[str], room_id: str, direction: str, world: World) -> None:
    destination = world["rooms"][room_id]["exits"][direction]
    key_id = world["rooms"][room_id]["locked"][direction]
    unlocked.append(f"{room_id}:{direction}")
    reverse_room = world["rooms"][destination]
    for reverse_direction, reverse_destination in reverse_room["exits"].items():
        if (
            reverse_destination == room_id
            and reverse_room.get("locked", {}).get(reverse_direction) == key_id
        ):
            unlocked.append(f"{destination}:{reverse_direction}")


def _ensure_bookkeeping(state: State, world: World) -> None:
    flags = state.setdefault("flags", {})
    flags.setdefault("room_items", _initial_room_items(world))
    flags.setdefault("shop_stock", deepcopy(world["shopkeeper"].get("stock", {})))
    flags.setdefault("unlocked_exits", [])
    flags.setdefault("consumed_items", [])


def _room_items(state: State, world: World) -> dict[str, list[str]]:
    return state.get("flags", {}).get("room_items", _initial_room_items(world))


def _shop_stock(state: State, world: World) -> dict[str, int]:
    return state.get("flags", {}).get("shop_stock", world["shopkeeper"].get("stock", {}))


def _unlocked_exits(state: State, world: World) -> list[str]:
    return state.get("flags", {}).get("unlocked_exits", [])


def _initial_room_items(world: World) -> dict[str, list[str]]:
    return {room_id: list(room.get("items", [])) for room_id, room in world["rooms"].items()}


def _look_target_exists(target: Any, state: State, world: World) -> bool:
    if not isinstance(target, str):
        return False
    if target in world["rooms"]:
        return target == state["room"] or target in world["rooms"][state["room"]]["exits"].values()
    return target in _room_items(state, world).get(state["room"], []) or target in state["inventory"]


def _known_item(item_id: Any, world: World) -> bool:
    return isinstance(item_id, str) and item_id in world["items"]


def _meets_win_condition(state: State, world: World) -> bool:
    requirement = world["win"]["requires"]
    return state.get("room") == world["win"]["room"] and state.get("flags", {}).get(requirement["flag"]) is True


def _only_keys(value: dict[str, Any], allowed: set[str]) -> bool:
    return set(value).issubset(allowed)


def _exact_keys(value: dict[str, Any], expected: set[str]) -> bool:
    return set(value) == expected
