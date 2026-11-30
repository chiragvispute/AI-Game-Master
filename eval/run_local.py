"""Start the local game server, run the eval suite, and stop the server."""

import os
import subprocess
import sys
import time
from pathlib import Path

import httpx


ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    environment = os.environ.copy()
    environment.setdefault("MOCK_LLM", "1")
    port = environment.get("PORT", "8000")
    server = subprocess.Popen(
        [sys.executable, "-m", "app.run"],
        cwd=ROOT,
        env=environment,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            if server.poll() is not None:
                raise RuntimeError("The game server stopped before becoming ready.")
            try:
                response = httpx.get(f"http://127.0.0.1:{port}/api/health", timeout=1)
                if response.status_code == 200:
                    return subprocess.call(
                        [sys.executable, "-m", "eval.run_eval"],
                        cwd=ROOT,
                        env=environment,
                    )
            except httpx.HTTPError:
                time.sleep(0.25)
        raise RuntimeError("Timed out waiting for the game server.")
    finally:
        server.terminate()
        try:
            server.wait(timeout=5)
        except subprocess.TimeoutExpired:
            server.kill()
            server.wait()


if __name__ == "__main__":
    raise SystemExit(main())
