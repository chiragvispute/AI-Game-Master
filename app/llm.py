"""Small OpenAI-compatible client used only for local model calls."""

import os
import re
from typing import Any
from urllib.parse import urlsplit

import httpx


class ModelError(RuntimeError):
    """Base error for a model request that cannot be completed."""


class ModelTimeoutError(ModelError):
    """The configured model did not respond before the timeout."""


class ModelUnavailableError(ModelError):
    """The local model endpoint or response was unavailable."""


def chat(messages: list[dict[str, str]]) -> str:
    timeout_s = float(os.getenv("LLM_TIMEOUT_S", "25"))
    base_url = os.getenv("LLM_BASE_URL", "http://localhost:11434/v1").rstrip("/")
    model = os.getenv("LLM_MODEL", "qwen3:4b")
    native_ollama_url = _ollama_native_url(base_url)
    if native_ollama_url:
        request_url = native_ollama_url
        headers = {}
        payload: dict[str, Any] = {
            "model": model,
            "messages": _with_no_think_hint(messages),
            "stream": False,
            "think": False,
            "options": {"temperature": 0.2},
        }
    else:
        request_url = f"{base_url}/chat/completions"
        headers = {"Authorization": f"Bearer {os.getenv('LLM_API_KEY', 'none')}"}
        payload = {
            "model": model,
            "messages": _with_no_think_hint(messages),
            "temperature": 0.2,
        }

    try:
        response = httpx.post(
            request_url,
            headers=headers,
            json=payload,
            timeout=timeout_s,
        )
        if not 200 <= response.status_code < 300:
            raise ModelUnavailableError("The local model endpoint returned an error")
        response_data = response.json()
        if native_ollama_url:
            content = response_data["message"]["content"]
        else:
            content = response_data["choices"][0]["message"]["content"]
    except httpx.TimeoutException as error:
        raise ModelTimeoutError("The local model timed out") from error
    except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError) as error:
        raise ModelUnavailableError("The local model endpoint returned an invalid response") from error

    if not isinstance(content, str):
        raise ModelUnavailableError("The local model response did not contain text")
    return strip_thinking(content)


def _ollama_native_url(base_url: str) -> str | None:
    try:
        parsed = urlsplit(base_url)
        if parsed.port == 11434 and parsed.path.rstrip("/") in {"", "/v1"}:
            return f"{parsed.scheme}://{parsed.netloc}/api/chat"
    except ValueError:
        return None
    return None


def strip_thinking(text: str) -> str:
    """Remove Qwen's private reasoning blocks before parsing or display."""
    return re.sub(r"<think>.*?</think>", "", text, flags=re.DOTALL | re.IGNORECASE).strip()


def _with_no_think_hint(messages: list[dict[str, str]]) -> list[dict[str, str]]:
    result = [dict(message) for message in messages]
    if result and result[0].get("role") == "system":
        result[0]["content"] += "\nUse no-think mode; do not show chain-of-thought. Return only the requested answer."
    else:
        result.insert(0, {
            "role": "system",
            "content": "Use no-think mode; do not show chain-of-thought. Return only the requested answer.",
        })
    return result
