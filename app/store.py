"""SQLite persistence for active game states and explicit save snapshots."""

import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator


class StateStore:
    def __init__(self, path: str | Path):
        self.path = str(path)
        if self.path != ":memory:":
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self._initialize()

    def create(self, session_id: str, state: dict[str, Any]) -> None:
        with self._connect() as connection:
            connection.execute(
                "INSERT OR REPLACE INTO sessions (session_id, state) VALUES (?, ?)",
                (session_id, _encode(state)),
            )
            connection.execute("DELETE FROM saves WHERE session_id = ?", (session_id,))

    def get(self, session_id: str) -> dict[str, Any] | None:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT state FROM sessions WHERE session_id = ?", (session_id,)
            ).fetchone()
        return _decode(row["state"]) if row else None

    def put(self, session_id: str, state: dict[str, Any]) -> None:
        with self._connect() as connection:
            cursor = connection.execute(
                "UPDATE sessions SET state = ? WHERE session_id = ?",
                (_encode(state), session_id),
            )
            if cursor.rowcount != 1:
                raise KeyError(f"Unknown session: {session_id}")

    def save(self, session_id: str) -> bool:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT state FROM sessions WHERE session_id = ?", (session_id,)
            ).fetchone()
            if row is None:
                return False
            connection.execute(
                "INSERT OR REPLACE INTO saves (session_id, state) VALUES (?, ?)",
                (session_id, row["state"]),
            )
        return True

    def load(self, session_id: str) -> dict[str, Any] | None:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT state FROM saves WHERE session_id = ?", (session_id,)
            ).fetchone()
            if row is None:
                return None
            connection.execute(
                "UPDATE sessions SET state = ? WHERE session_id = ?",
                (row["state"], session_id),
            )
        return _decode(row["state"])

    def _initialize(self) -> None:
        with self._connect() as connection:
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS sessions (
                    session_id TEXT PRIMARY KEY,
                    state TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS saves (
                    session_id TEXT PRIMARY KEY,
                    state TEXT NOT NULL
                );
                """
            )

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        connection = sqlite3.connect(self.path, timeout=5)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA busy_timeout = 5000")
        try:
            yield connection
            connection.commit()
        finally:
            connection.close()


def _encode(state: dict[str, Any]) -> str:
    return json.dumps(state, separators=(",", ":"), ensure_ascii=False)


def _decode(value: str) -> dict[str, Any]:
    state = json.loads(value)
    if not isinstance(state, dict):
        raise ValueError("Stored game state is not an object")
    return state
