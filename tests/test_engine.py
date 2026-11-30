import copy
import random
from pathlib import Path

import pytest

from app.engine import apply_action, check_invariants, new_state, run_actions
from app.world import load_world, validate_world


ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def world():
    return load_world(ROOT / "world.yaml")


def action(state, game_world, action_type, **args):
    return apply_action(state, {"type": action_type, "args": args}, game_world)


def state_with_items(world, room, inventory=(), coins=5, health=10):
    state = new_state(world)
    room_items = {
        room_id: list(data.get("items", []))
        for room_id, data in world["rooms"].items()
    }
    stock = dict(world["shopkeeper"]["stock"])
    for item_id in inventory:
        for items_here in room_items.values():
            if item_id in items_here:
                items_here.remove(item_id)
                break
        else:
            stock.pop(item_id)
    state.update(room=room, inventory=list(inventory), coins=coins, health=health)
    state["flags"] = {
        "room_items": room_items,
        "shop_stock": stock,
        "unlocked_exits": [],
        "consumed_items": [],
    }
    return state


def test_world_loads_and_all_items_have_one_starting_location(world):
    state = new_state(world)
    assert check_invariants(state, world) == []
    assert len(world["items"]) == 12


def test_world_validation_rejects_unknown_exit(world):
    broken = copy.deepcopy(world)
    broken["rooms"]["cellar"]["exits"]["east"] = "missing"
    with pytest.raises(ValueError, match="unknown room"):
        validate_world(broken)


@pytest.mark.parametrize(
    ("room", "direction", "expected"),
    [
        ("cellar", "up", "kitchen"),
        ("kitchen", "north", "hall"),
        ("hall", "east", "shop"),
        ("hall", "west", "greenhouse"),
        ("tower_stairs", "up", "lantern_room"),
    ],
)
def test_valid_movement(world, room, direction, expected):
    state = new_state(world)
    state["room"] = room
    result_state, result = action(state, world, "move", direction=direction)
    assert result["valid"] is True
    assert result_state["room"] == expected


def test_move_to_unknown_exit_is_rejected_without_state_change(world):
    state = new_state(world)
    changed, result = action(state, world, "move", direction="north")
    assert result["reason"] == "no_exit"
    assert changed == state


@pytest.mark.parametrize("room,direction", [("hall", "up"), ("greenhouse", "north")])
def test_locked_exits_reject_without_key(world, room, direction):
    state = new_state(world)
    state["room"] = room
    changed, result = action(state, world, "move", direction=direction)
    assert result["reason"] == "locked"
    assert changed == state


@pytest.mark.parametrize(
    ("room", "key", "direction", "destination"),
    [
        ("hall", "iron_key", "up", "tower_stairs"),
        ("greenhouse", "brass_key", "north", "library"),
    ],
)
def test_key_unlocks_both_directions_permanently(world, room, key, direction, destination):
    state = state_with_items(world, room, [key])
    state, result = action(state, world, "use", item=key, target=direction)
    assert result["valid"] is True
    state, result = action(state, world, "move", direction=direction)
    assert result["valid"] is True
    assert state["room"] == destination
    reverse = next(
        direction
        for direction, room_id in world["rooms"][destination]["exits"].items()
        if room_id == room
    )
    state, result = action(state, world, "move", direction=reverse)
    assert result["valid"] is True
    assert state["room"] == room


def test_reverse_side_of_locked_door_requires_unlock_too(world):
    state = state_with_items(world, "library", ["brass_key"])
    state, _ = action(state, world, "use", item="brass_key", target="south")
    state, result = action(state, world, "move", direction="south")
    assert result["valid"] is True
    assert state["room"] == "greenhouse"


def test_use_key_requires_it_to_be_held(world):
    state = new_state(world)
    state["room"] = "hall"
    _, result = action(state, world, "use", item="iron_key", target="up")
    assert result["reason"] == "not_held"


def test_take_removes_item_from_room_and_adds_to_inventory(world):
    state = new_state(world)
    changed, result = action(state, world, "take", item="oil_lamp")
    assert result["valid"] is True
    assert changed["inventory"] == ["oil_lamp"]
    assert "oil_lamp" not in changed["flags"]["room_items"]["cellar"]
    assert check_invariants(changed, world) == []


def test_take_nonportable_item_is_rejected(world):
    state = new_state(world)
    state["room"] = "hall"
    changed, result = action(state, world, "take", item="old_clock")
    assert result["reason"] == "not_portable"
    assert changed == state


def test_take_item_from_another_room_is_rejected(world):
    state = new_state(world)
    changed, result = action(state, world, "take", item="bread")
    assert result["reason"] == "not_here"
    assert changed == state


def test_inventory_limit_applies_when_taking(world):
    state = state_with_items(world, "hall", ["oil_lamp", "rope", "coinpurse", "bread", "brass_key"])
    changed, result = action(state, world, "take", item="brass_lantern")
    assert result["reason"] == "inventory_full"
    assert changed == state


def test_drop_moves_item_to_current_room(world):
    state = state_with_items(world, "kitchen", ["rope"])
    changed, result = action(state, world, "drop", item="rope")
    assert result["valid"] is True
    assert changed["inventory"] == []
    assert "rope" in changed["flags"]["room_items"]["kitchen"]
    assert check_invariants(changed, world) == []


def test_drop_unheld_item_is_rejected(world):
    state = new_state(world)
    changed, result = action(state, world, "drop", item="rope")
    assert result["reason"] == "not_held"
    assert changed == state


def test_bread_heals_and_is_consumed(world):
    state = state_with_items(world, "cellar", ["bread"], health=4)
    changed, result = action(state, world, "use", item="bread")
    assert result["valid"] is True
    assert changed["health"] == 6
    assert changed["inventory"] == []
    assert changed["flags"]["consumed_items"] == ["bread"]
    assert check_invariants(changed, world) == []


def test_health_does_not_exceed_ten(world):
    state = state_with_items(world, "cellar", ["bread"], health=9)
    changed, result = action(state, world, "use", item="bread")
    assert result["valid"] is True
    assert changed["health"] == 10


def test_entering_danger_room_drains_health(world):
    state = new_state(world)
    state["room"] = "hall"
    state, result = action(state, world, "use", item="iron_key", target="up")
    assert result["reason"] == "not_held"
    state = state_with_items(world, "hall", ["iron_key"])
    state, _ = action(state, world, "use", item="iron_key", target="up")
    state, result = action(state, world, "move", direction="up")
    assert result["valid"] is True
    assert state["health"] == 9


def test_health_zero_causes_loss(world):
    state = state_with_items(world, "hall", ["iron_key"], health=1)
    state, _ = action(state, world, "use", item="iron_key", target="up")
    state, result = action(state, world, "move", direction="up")
    assert result["valid"] is True
    assert state["health"] == 0
    assert state["status"] == "lost"
    assert check_invariants(state, world) == []


def test_actions_after_loss_are_rejected(world):
    state = state_with_items(world, "hall", ["iron_key"], health=1)
    state, _ = action(state, world, "use", item="iron_key", target="up")
    state, _ = action(state, world, "move", direction="up")
    unchanged, result = action(state, world, "move", direction="down")
    assert result["reason"] == "game_over"
    assert unchanged == state


def test_buy_uses_listed_price_and_removes_stock(world):
    state = state_with_items(world, "shop", coins=5)
    changed, result = action(state, world, "trade", npc="marlo", item="iron_key", mode="buy")
    assert result["valid"] is True
    assert changed["coins"] == 1
    assert changed["inventory"] == ["iron_key"]
    assert "iron_key" not in changed["flags"]["shop_stock"]
    assert check_invariants(changed, world) == []


def test_buy_rejects_when_item_is_not_in_stock(world):
    state = state_with_items(world, "shop")
    changed, result = action(state, world, "trade", npc="marlo", item="bread", mode="buy")
    assert result["reason"] == "not_in_stock"
    assert changed == state


def test_buy_rejects_when_unaffordable(world):
    state = state_with_items(world, "shop", coins=1)
    changed, result = action(state, world, "trade", npc="marlo", item="matches", mode="buy")
    assert result["reason"] == "cant_afford"
    assert changed == state


def test_buy_rejects_when_inventory_is_full(world):
    state = state_with_items(world, "shop", ["oil_lamp", "rope", "coinpurse", "bread", "brass_key"])
    changed, result = action(state, world, "trade", npc="marlo", item="iron_key", mode="buy")
    assert result["reason"] == "inventory_full"
    assert changed == state


def test_sell_pays_half_value_rounded_down_and_adds_stock(world):
    state = state_with_items(world, "shop", ["coinpurse"], coins=0)
    changed, result = action(state, world, "trade", npc="marlo", item="coinpurse", mode="sell")
    assert result["valid"] is True
    assert changed["coins"] == 3
    assert changed["inventory"] == []
    assert changed["flags"]["shop_stock"]["coinpurse"] == 6
    assert check_invariants(changed, world) == []


def test_sell_odd_value_rounds_down(world):
    state = state_with_items(world, "shop", ["oil_lamp"], coins=0)
    changed, _ = action(state, world, "trade", npc="marlo", item="oil_lamp", mode="sell")
    assert changed["coins"] == 1


def test_sell_unheld_item_is_rejected(world):
    state = state_with_items(world, "shop")
    changed, result = action(state, world, "trade", npc="marlo", item="rope", mode="sell")
    assert result["reason"] == "not_held"
    assert changed == state


def test_trade_is_only_available_in_the_shop(world):
    state = new_state(world)
    changed, result = action(state, world, "trade", npc="marlo", item="iron_key", mode="buy")
    assert result["reason"] == "not_here"
    assert changed == state


def test_talk_requires_shopkeeper_to_be_present(world):
    state = new_state(world)
    changed, result = action(state, world, "talk", npc="marlo", message="hello")
    assert result["reason"] == "not_here"
    assert changed == state


def test_look_and_inventory_are_valid_without_mutating_state(world):
    state = new_state(world)
    for action_type in ("look", "inventory"):
        changed, result = action(state, world, action_type)
        assert result["valid"] is True
        assert changed == state


def test_win_requires_lighting_beacon_in_goal_room(world):
    state = state_with_items(world, "lantern_room", ["matches"])
    changed, result = action(state, world, "use", item="matches")
    assert result["valid"] is True
    assert changed["flags"]["beacon_lit"] is True
    assert changed["status"] == "won"
    assert check_invariants(changed, world) == []


def test_matches_cannot_light_beacon_from_wrong_room(world):
    state = state_with_items(world, "cellar", ["matches"])
    changed, result = action(state, world, "use", item="matches")
    assert result["reason"] == "invalid_args"
    assert changed == state


def test_actions_after_win_are_rejected(world):
    state = state_with_items(world, "lantern_room", ["matches"])
    state, _ = action(state, world, "use", item="matches")
    unchanged, result = action(state, world, "look")
    assert result["reason"] == "game_over"
    assert unchanged == state


def test_multi_action_run_stops_after_first_failure(world):
    state = new_state(world)
    changed, attempted = run_actions(
        state,
        [
            {"type": "take", "args": {"item": "oil_lamp"}},
            {"type": "move", "args": {"direction": "north"}},
            {"type": "take", "args": {"item": "rope"}},
        ],
        world,
    )
    assert [entry["valid"] for entry in attempted] == [True, False]
    assert [entry["reason"] for entry in attempted] == [None, "no_exit"]
    assert changed["inventory"] == ["oil_lamp"]


@pytest.mark.parametrize(
    "bad_action",
    [
        None,
        {},
        {"type": "move"},
        {"type": "take", "args": {"item": "unknown"}},
        {"type": "move", "args": {"direction": []}},
        {"type": "look", "args": {"target": []}},
        {"type": "trade", "args": {"npc": "marlo", "item": "iron_key", "mode": []}},
    ],
)
def test_malformed_actions_do_not_crash_or_change_state(world, bad_action):
    state = new_state(world)
    changed, result = apply_action(state, bad_action, world)
    assert result["valid"] is False
    assert changed == state


def test_random_action_sequences_preserve_invariants(world):
    rng = random.Random(1837)
    actions = [
        {"type": "move", "args": {"direction": direction}}
        for direction in ("up", "down", "north", "south", "east", "west")
    ] + [
        {"type": "take", "args": {"item": item_id}}
        for item_id in world["items"]
    ] + [
        {"type": "drop", "args": {"item": item_id}}
        for item_id in world["items"]
    ] + [
        {"type": "use", "args": {"item": item_id}}
        for item_id in world["items"]
    ] + [
        {"type": "trade", "args": {"npc": "marlo", "item": item_id, "mode": mode}}
        for item_id in world["items"]
        for mode in ("buy", "sell")
    ]

    for _ in range(25):
        state = new_state(world)
        for _ in range(40):
            state, _ = apply_action(state, rng.choice(actions), world)
            assert check_invariants(state, world) == []
