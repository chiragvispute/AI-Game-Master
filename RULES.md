# Hearthlight rules

## World and movement

- `world.yaml` is the source of truth for rooms, exits, items, the shop, and the
  goal. Room and item IDs are stable identifiers; names are for display.
- A player may move only along an exit listed in the current room. Moving to a
  room ID is allowed only when it identifies one unambiguous exit.
- A locked exit cannot be crossed until its key is held and the player uses
  that key on the exit. Unlocking is permanent. When the reverse exit is also
  marked with the same key and leads back to the current room, it is unlocked
  at the same time.
- Entering a room applies its `health_drain`, if any. Health cannot exceed 10.
  At 0 health the player loses immediately.

## Items and inventory

- The inventory limit is five items. Only portable items can be taken.
- An item must be in the current room to take it, and must be held to use, drop,
  or sell it. Dropping an item puts it in the current room.
- Each item ID exists exactly once in a room, the player's inventory, shop
  stock, or the consumed-item list. `matches` are consumed when they light the
  beacon; bread is consumed when eaten. No other action creates or destroys an
  item.
- Bread heals 2 health, up to the maximum of 10. Eating it consumes it.
- The beacon can be lit only by using matches in `lantern_room`. This consumes
  the matches and sets `beacon_lit`.

## Trading and coins

- Coins start at 5, can never be negative, and change only through a completed
  purchase or sale.
- Buying requires Marlo to be present, the item to be in stock, enough coins,
  and a free inventory slot. The price is the listed stock price; prices are
  not negotiable.
- Selling requires Marlo to be present and the item to be held. Marlo pays
  `floor(item.value / 2)` coins and adds the item to stock at its listed value.
- A failed action changes nothing. A command containing multiple actions runs
  them in order and stops at the first failure.

## Health, status, and winning

- Health begins at 10 and stays in the range 0–10. Entering the windy stair
  drains 1 health. Health reaching 0 changes status to `lost`.
- The player wins in `lantern_room` once the `beacon_lit` flag is true.
- Status is `playing`, `won`, or `lost`. Win or loss ends the game. Later
  actions are rejected with `game_over` and cannot change state.

## State and validation

- The model proposes actions only. The rule engine validates and applies every
  state change.
- A state has `room`, `inventory`, `health`, `coins`, `flags`, and `status`.
  The engine may keep reserved world bookkeeping in `flags`: `room_items`,
  `shop_stock`, `unlocked_exits`, and `consumed_items`. These are initialized
  from the world as needed; `beacon_lit` is the game goal flag.
- Invalid actions return a machine-readable reason and leave the state
  unchanged. `check_invariants` verifies room/status validity, bounds, and
  item conservation.
