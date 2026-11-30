"""Launch the game server with an offline-friendly default."""

import os

import uvicorn


def main() -> None:
    os.environ.setdefault("MOCK_LLM", "1")
    uvicorn.run(
        "app.main:app",
        host="127.0.0.1",
        port=int(os.getenv("PORT", "8000")),
    )


if __name__ == "__main__":
    main()
