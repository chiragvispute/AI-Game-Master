# Hearthlight — project brief

## The experience

Hearthlight is a family-friendly, local-first text adventure. The player
explores an eight-room house, solves a key-and-trade puzzle with Marlo, and
relights a beacon. The warm-toned browser interface is served by FastAPI and
uses plain HTML, CSS, and JavaScript.

## How it works

The deterministic Python engine owns all game state and enforces movement,
inventory, health, item, and trade rules. A configured local model may propose
actions and narration, but the engine validates actions before any state
change. With `MOCK_LLM=1`, the complete game works offline without a model.
SQLite stores sessions and saves; JSONL records turn diagnostics. World
content is in YAML so compatible worlds can change without rewriting rules.

## Scope and fairness

The player sees room contents, exits, and state in the interface and can ask
to look, move, take or use items, trade, talk, and inspect inventory. The
beacon path requires selling the coin purse before buying the iron key and
matches. Invalid actions do not partially change state. Accounts, multiplayer,
and cloud-hosted services are outside this take-home project's scope.

## Validation snapshot

- Full mock evaluation: action accuracy **1.00**, state match **1.00**, **0**
  invariant violations, and walkthrough won. This is not a real-model score.
- Local Qwen3:1.7B sample: **10 turns**, action exact match **6/10 (60%)**,
  state match **6/10 (60%)**, **0** invariant violations, p50 **14.55s**,
  p90 **20.28s**. This is a small diagnostic sample; a full model evaluation
  was not completed.
- Hardware: Windows local machine; Ollama reported CPU inference. GPU
  acceleration was not verified.
- See [FINDINGS.md](./FINDINGS.md) for historical runs, the
  recalculated baseline subset, and remaining model limitations.

## Candidate details to complete

- Author name and personal reflection: **[fill in yourself]**
- Screenshots: **[add before submission]**
- Demo video: **[add link before submission]**
