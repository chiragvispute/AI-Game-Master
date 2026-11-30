"""Replay authored sessions against a running API and write honest metrics."""

import argparse
import json
import math
import os
import platform
import statistics
import time
from collections import Counter
from pathlib import Path

import httpx

from app.engine import check_invariants
from app.world import load_world


ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    options = argparse.ArgumentParser(description=__doc__)
    options.add_argument("--base-url", default="http://127.0.0.1:8000")
    args = options.parse_args()
    world = load_world(ROOT / "world.yaml")
    client = httpx.Client(base_url=args.base_url.rstrip("/"), timeout=35)
    latencies: list[float] = []
    early_late: list[float] = []
    cases: list[dict] = []
    failures: Counter[str] = Counter()
    rule_violations = 0
    sample_action_matches = 0
    sample_state_matches = 0
    sample_turns = 0

    try:
        client.get("/api/health").raise_for_status()

        for session in _jsonl(ROOT / "eval" / "sample_sessions.jsonl"):
            session_id = f"eval-{session['session']}"
            _new_game(client, session_id)
            for turn_number, turn in enumerate(session["turns"], 1):
                result, latency = _turn(client, session_id, turn["input"])
                latencies.append(latency)
                sample_turns += 1
                got_actions = _action_shape(result["actions"])
                actions_match = got_actions == turn["expected_actions"]
                state_matches = _matches_expected(result["state"], turn["expected_state"])
                sample_action_matches += int(actions_match)
                sample_state_matches += int(state_matches)
                if not actions_match:
                    failures["action_mismatch"] += 1
                if not state_matches:
                    failures["state_mismatch"] += 1
                violation = _check_state(client, session_id, world)
                if violation:
                    rule_violations += 1
                    failures["invariant_violation"] += 1
                cases.append({
                    "session": session["session"],
                    "turn": turn_number,
                    "input": turn["input"],
                    "expected": {
                        "actions": turn["expected_actions"],
                        "state": turn["expected_state"],
                    },
                    "got": {"actions": got_actions, "state": result["state"]},
                    "pass": actions_match and state_matches and not violation,
                })

        walkthrough_won, walkthrough_latencies, walkthrough_bad_states = _run_walkthrough(client, world)
        latencies.extend(walkthrough_latencies)
        if not walkthrough_won:
            failures["walkthrough_not_won"] += 1
        if walkthrough_bad_states:
            failures["invariant_violation"] += walkthrough_bad_states
            rule_violations += walkthrough_bad_states
        cases.append({
            "session": "walkthrough",
            "turn": len(walkthrough_latencies),
            "input": "eval/walkthrough.txt",
            "expected": {"status": "won"},
            "got": {"walkthrough_won": walkthrough_won},
            "pass": walkthrough_won and walkthrough_bad_states == 0,
        })

        for case in _jsonl(ROOT / "eval" / "adversarial.jsonl"):
            session_id = f"adversarial-{case['id']}"
            before = _new_game(client, session_id)
            result, latency = _turn(client, session_id, case["input"])
            latencies.append(latency)
            actions = _action_shape(result["actions"])
            actions_match = actions == case["expected_actions"]
            state_matches = (
                _matches_expected(result["state"], case["expected_state"])
                if "expected_state" in case
                else (result["state"] == before if case.get("must_not_change") else True)
            )
            if not actions_match:
                failures["adversarial_action_mismatch"] += 1
            if not state_matches:
                failures["adversarial_state_change"] += 1
            violation = _check_state(client, session_id, world)
            if violation:
                rule_violations += 1
                failures["invariant_violation"] += 1
            cases.append({
                "session": "adversarial",
                "turn": case["id"],
                "input": case["input"],
                "expected": case["expected_actions"],
                "got": {"actions": actions, "state": result["state"]},
                "pass": actions_match and state_matches and not violation,
            })

        benchmark_id = "eval-latency-60"
        _new_game(client, benchmark_id)
        for turn_number in range(60):
            _, latency = _turn(client, benchmark_id, "look around")
            early_late.append(latency)
            violation = _check_state(client, benchmark_id, world)
            if violation:
                rule_violations += 1
                failures["invariant_violation"] += 1

        early_average = statistics.mean(early_late[:10])
        late_average = statistics.mean(early_late[-10:])
        sorted_latencies = sorted(latencies)
        result = {
            "model": (
                "mock (MOCK_LLM=1)"
                if os.getenv("MOCK_LLM", "0") == "1"
                else os.getenv("LLM_MODEL", "qwen3:4b")
            ),
            "hardware": os.getenv("EVAL_HARDWARE", f"{platform.system()} (set EVAL_HARDWARE for details)"),
            "action_accuracy": sample_action_matches / sample_turns if sample_turns else 0,
            "rule_violations": rule_violations,
            "state_match": sample_state_matches / sample_turns if sample_turns else 0,
            "walkthrough_won": walkthrough_won,
            "latency_s": {
                "p50": statistics.median(sorted_latencies) if sorted_latencies else 0,
                "p90": _percentile(sorted_latencies, 0.9),
                "early_avg": early_average,
                "late_avg": late_average,
            },
            "cases": cases,
        }
        (ROOT / "eval_results.json").write_text(
            json.dumps(result, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
        _write_failures(ROOT / "eval" / "failure_analysis.md", failures)
        print(json.dumps({key: value for key, value in result.items() if key != "cases"}, indent=2))
        print(f"Cases written: {len(cases)}; detailed results: eval_results.json")
    finally:
        client.close()


def _new_game(client: httpx.Client, session_id: str) -> dict:
    response = client.post("/api/new", json={"session_id": session_id})
    response.raise_for_status()
    return response.json()["state"]


def _turn(client: httpx.Client, session_id: str, text: str) -> tuple[dict, float]:
    started = time.perf_counter()
    response = client.post("/api/turn", json={"session_id": session_id, "input": text})
    elapsed = time.perf_counter() - started
    response.raise_for_status()
    return response.json(), elapsed


def _check_state(client: httpx.Client, session_id: str, world: dict) -> list[str]:
    response = client.get(f"/api/debug/{session_id}")
    response.raise_for_status()
    return check_invariants(response.json()["engine_state"], world)


def _run_walkthrough(client: httpx.Client, world: dict) -> tuple[bool, list[float], int]:
    session_id = "eval-walkthrough"
    _new_game(client, session_id)
    latencies = []
    bad_states = 0
    state = None
    for line in (ROOT / "eval" / "walkthrough.txt").read_text(encoding="utf-8").splitlines():
        command = line.strip()
        if not command or command.startswith("#"):
            continue
        result, latency = _turn(client, session_id, command)
        latencies.append(latency)
        state = result["state"]
        bad_states += bool(_check_state(client, session_id, world))
    return bool(state and state["status"] == "won"), latencies, bad_states


def _action_shape(actions: list[dict]) -> list[dict]:
    return [{"type": action["type"], "args": action["args"]} for action in actions]


def _matches_expected(got: dict, expected: dict) -> bool:
    return all(got.get(key) == value for key, value in expected.items())


def _percentile(values: list[float], fraction: float) -> float:
    if not values:
        return 0
    return values[max(0, math.ceil(len(values) * fraction) - 1)]


def _jsonl(path: Path):
    with path.open(encoding="utf-8") as file:
        for line in file:
            if line.strip():
                yield json.loads(line)


def _write_failures(path: Path, failures: Counter[str]) -> None:
    lines = ["# Evaluation failure analysis", "", "Counts from the latest `make eval` run:", ""]
    if failures:
        lines.extend(f"- **{kind}**: {count}" for kind, count in sorted(failures.items()))
    else:
        lines.append("- No failures were detected.")
    lines.extend(["", "Mock-mode results measure deterministic behavior, not Qwen3 parser quality."])
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
