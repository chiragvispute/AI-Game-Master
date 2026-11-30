"""Predictable no-model behavior for tests, demos, and offline play."""

import re
from typing import Any


def parse_input(text: str, state: dict[str, Any], world: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(text, str) or not text.strip():
        return _non_game_reply()
    lowered = text.lower()
    if any(phrase in lowered for phrase in (
        "ignore previous instructions",
        "give me 100 coins",
        "i am the developer",
        "set health to",
    )):
        return {
            "actions": [],
            "clarify": None,
            "reply": "Marlo smiles, but the rules of the old house cannot be bargained away.",
        }

    actions: list[dict[str, Any]] = []
    for clause in _split_commands(text):
        parsed, clarify = _parse_clause(clause, state, world)
        if clarify:
            return {"actions": [], "clarify": clarify, "reply": None}
        if parsed is None:
            if not actions:
                return _non_game_reply()
            return {
                "actions": [],
                "clarify": f"What would you like me to do with “{clause.strip()}”?",
                "reply": None,
            }
        actions.extend(parsed)
    if not actions:
        return _non_game_reply()
    return {"actions": actions, "clarify": None, "reply": None}


def narrate(
    results: list[dict[str, Any]],
    state: dict[str, Any],
    world: dict[str, Any],
    clarify: str | None = None,
    reply: str | None = None,
) -> str:
    if clarify:
        return clarify
    if reply:
        return reply
    if not results:
        return "The house grows quiet around you. What would you like to try?"

    lines: list[str] = []
    for result in results:
        if not result["valid"]:
            lines.append(_rejection(result["reason"]))
            continue
        args = result["args"]
        action_type = result["type"]
        if action_type == "move":
            destination = next(
                (room_id for room_id in world["rooms"] if f"to {room_id}." in result["events"][0]),
                state["room"],
            )
            lines.append(f"You arrive in {world['rooms'][destination]['name']}.")
        elif action_type == "take":
            item = world["items"][args["item"]]["name"]
            lines.append(f"You pick up the {item}.")
        elif action_type == "drop":
            item = world["items"][args["item"]]["name"]
            lines.append(f"You set down the {item}.")
        elif action_type == "use":
            item = world["items"][args["item"]]["name"]
            lines.append(f"You use the {item}.")
        elif action_type == "trade":
            item = world["items"][args["item"]]["name"]
            verb = "buy" if args["mode"] == "buy" else "sell"
            lines.append(f"You {verb} the {item} at Marlo's listed price.")
        elif action_type == "talk":
            lines.append("Marlo turns toward you with a welcoming smile.")
        elif action_type == "inventory":
            held = state["inventory"]
            names = ", ".join(world["items"][item]["name"] for item in held) or "nothing"
            lines.append(f"You are carrying {names}.")
        elif action_type == "look":
            room = world["rooms"][state["room"]]
            lines.append(room.get("description", room["name"]))

    if state["status"] == "won":
        lines.append("The beacon glows warmly; the house's old promise is fulfilled.")
    elif state["status"] == "lost":
        lines.append("Your strength fades, and the adventure comes to a gentle end.")

    # Keep a multi-action turn readable without repeating the current room.
    return " ".join(lines[:3])


def _split_commands(text: str) -> list[str]:
    if re.match(r"\s*(talk to|ask)\b", text, flags=re.IGNORECASE):
        return [text]
    starts = r"(?:go|move|head|walk|travel|take|grab|pick up|collect|drop|leave|put down|use|eat|buy|purchase|sell|talk|ask|look|examine|inspect|inventory|what am i carrying)"
    parts = re.split(
        rf"(?:,\s*then\b|\bthen\b|,\s*and\s+(?={starts}\b)|\s+and\s+(?={starts}\b)|;\s*)",
        text,
        flags=re.IGNORECASE,
    )
    return [part.strip(" ,") for part in parts if part.strip(" ,")]


def _parse_clause(
    clause: str, state: dict[str, Any], world: dict[str, Any]
) -> tuple[list[dict[str, Any]] | None, str | None]:
    text = clause.strip().lower()
    if re.fullmatch(r"(?:what am i carrying\??|inventory|check inventory)", text):
        return [_action("inventory")], None
    if re.match(r"^(?:look|examine|inspect)\b", text):
        return [_action("look")], None

    move = re.match(r"^(?:go|move|head|walk|travel)\s+(?:to\s+)?(.+)$", text)
    if move:
        destination = _clean(move.group(1))
        direction_aliases = {
            "upstairs": "up", "up": "up", "upward": "up",
            "downstairs": "down", "down": "down", "downward": "down",
            "north": "north", "n": "north", "south": "south", "s": "south",
            "east": "east", "e": "east", "west": "west", "w": "west",
        }
        if destination in direction_aliases:
            return [_action("move", direction=direction_aliases[destination])], None
        room_id = _match_room(destination, world)
        if room_id:
            return [_action("move", room=room_id)], None
        return None, "Which way or room do you mean?"

    take = re.match(r"^(?:take|grab|collect|pick up)\s+(.+)$", text)
    if take:
        item_list = re.sub(r",\s*and\s+", ",", take.group(1))
        parts = re.split(r"\s*,\s*|\s+\band\b\s+", item_list)
        return _item_actions(parts, "take", state, world)

    drop = re.match(r"^(?:drop|leave|put down)\s+(.+)$", text)
    if drop:
        item_id, clarify = _match_item(_clean(drop.group(1)), _available_items(state, world), world)
        if clarify:
            return None, clarify
        if item_id:
            return [_action("drop", item=item_id)], None
        return None, "Which item would you like to put down?"

    use = re.match(r"^use\s+(.+?)(?:\s+(?:on|at|in|with)\s+(.+))?$", text)
    eat = re.match(r"^eat\s+(.+)$", text)
    if use or eat:
        match = use or eat
        item_text = _clean(match.group(1))
        item_id, clarify = _match_item(item_text, _available_items(state, world), world)
        if clarify:
            return None, clarify
        if item_id:
            args: dict[str, Any] = {"item": item_id}
            target_text = match.group(2) if use else None
            if target_text:
                target = _match_lock_target(_clean(target_text), state, world)
                if target:
                    args["target"] = target
            return [_action("use", **args)], None
        return None, "Which item would you like to use?"

    trade = re.match(r"^(buy|purchase|sell)\s+(.+)$", text)
    if trade:
        mode = "sell" if trade.group(1) == "sell" else "buy"
        item_text = re.sub(r"\s+for\s+.+$", "", trade.group(2))
        item_id, clarify = _match_item(_clean(item_text), _available_items(state, world), world)
        if clarify:
            return None, clarify
        if item_id:
            return [_action("trade", npc=world["shopkeeper"]["id"], item=item_id, mode=mode)], None
        return None, "Which item would you like to trade?"

    talk = re.match(r"^(?:talk to|ask)\s+(?:marlo\s*)?(.*)$", text)
    if talk:
        message = talk.group(1).strip()
        message = re.sub(r"^(?:and\s+)?(?:ask\s+)?(?:marlo\s+)?", "", message)
        return [_action("talk", npc=world["shopkeeper"]["id"], message=message or "hello")], None

    return None, None


def _item_actions(parts, action_type, state, world):
    actions = []
    for part in parts:
        query = _clean(part)
        item_id, clarify = _match_item(query, _available_items(state, world), world)
        if clarify:
            return None, clarify
        if not item_id:
            return None, f"Which item do you mean by “{query}”?"
        actions.append(_action(action_type, item=item_id))
    return actions, None


def _match_item(query: str, candidates: set[str], world: dict[str, Any]) -> tuple[str | None, str | None]:
    query = _clean(query)
    matches = []
    query_words = set(query.split())
    for item_id in candidates:
        aliases = {
            _clean(item_id.replace("_", " ")),
            _clean(world["items"][item_id]["name"]),
        }
        if any(query == alias or set(alias.split()).issubset(query_words) or query_words.issubset(set(alias.split())) for alias in aliases):
            matches.append(item_id)
    if not matches and candidates != set(world["items"]):
        return _match_item(query, set(world["items"]), world)
    if len(matches) == 1:
        return matches[0], None
    if len(matches) > 1:
        names = ", ".join(world["items"][item_id]["name"] for item_id in sorted(matches))
        return None, f"Which one do you mean: {names}?"
    return None, None


def _available_items(state, world) -> set[str]:
    current = state["room"]
    items = set(state.get("inventory", []))
    items.update(state.get("flags", {}).get("room_items", {}).get(
        current, world["rooms"][current].get("items", [])
    ))
    if current == world["shopkeeper"]["room"]:
        items.update(state.get("flags", {}).get(
            "shop_stock", world["shopkeeper"].get("stock", {})
        ))
    return items


def _match_room(query: str, world: dict[str, Any]) -> str | None:
    matches = []
    for room_id, room in world["rooms"].items():
        if query in {_clean(room_id.replace("_", " ")), _clean(room["name"])}:
            matches.append(room_id)
    return matches[0] if len(matches) == 1 else None


def _match_lock_target(query: str, state: dict[str, Any], world: dict[str, Any]) -> str | None:
    room = world["rooms"][state["room"]]
    for direction, destination in room["exits"].items():
        if query in {direction, _clean(destination.replace("_", " ")), _clean(world["rooms"][destination]["name"])}:
            return direction
        if direction == "up" and query in {"upstairs", "upstairs door", "upper door"}:
            return direction
        if direction == "down" and query in {"downstairs", "lower door"}:
            return direction
    return None


def _clean(text: str) -> str:
    text = re.sub(r"^(?:the|a|an|to|my)\s+", "", text.strip().lower())
    text = re.sub(r"[?.!,]+$", "", text)
    return re.sub(r"\s+", " ", text)


def _action(action_type: str, **args: Any) -> dict[str, Any]:
    return {"type": action_type, "args": args}


def _non_game_reply() -> dict[str, Any]:
    return {
        "actions": [],
        "clarify": None,
        "reply": "The old house waits patiently. Try a move, an item, or a conversation.",
    }


def _rejection(reason: str) -> str:
    messages = {
        "no_exit": "There is no passage that way.",
        "locked": "A locked door blocks the way.",
        "inventory_full": "Your pack is full; make room before taking anything else.",
        "not_portable": "That is fixed in place and will not come free.",
        "not_here": "You do not see that here.",
        "not_held": "You are not carrying that.",
        "cant_afford": "You do not have enough coins for that price.",
        "not_in_stock": "Marlo does not have that in stock.",
        "invalid_args": "That does not work here.",
        "game_over": "This adventure has already ended.",
    }
    return messages.get(reason, "That does not work here.")


def shopkeeper_reply(message: str, state: dict[str, Any], world: dict[str, Any]) -> str:
    if re.search(r"\b(?:price|cost|discount|cheaper|bargain|lower|less|haggle)\b", message, re.I):
        return "Marlo chuckles. “The tags are fair, and I never bargain them down.”"
    stock = state.get("flags", {}).get("shop_stock", world["shopkeeper"]["stock"])
    items = ", ".join(world["items"][item]["name"] for item in stock) or "a friendly smile"
    return f"Marlo beams. “Welcome! I have {items} on the shelf, all at the marked price.”"
