"""One place that actually talks to Azure OpenAI over HTTP. Every other
module in app/ai/ calls through here rather than building its own request —
one URL-building rule, one auth header, one timeout policy."""
from __future__ import annotations

import atexit
import threading

import httpx

from govhub.engine.ai import settings

# One pooled client for the process, instead of `httpx.post`'s
# connect-then-throw-away.
#
# A single chat turn makes three to five calls to the same host in sequence
# (understand -> compose -> reflect, plus a bounded retry), and the module-level
# `httpx.post` helper builds and tears down a connection for every one of them,
# paying the TCP and TLS handshake each time. Measured at ~0.07s per call
# against this deployment — modest per call, but it is pure overhead repeated
# five times a turn for nothing.
#
# Lazily built and lock-guarded because the provider is chosen at CALL time
# (see llm.py): a client created at import would pin whatever was configured at
# startup, and FastAPI serves these turns from a threadpool.
_client: httpx.Client | None = None
_client_lock = threading.Lock()


def _http() -> httpx.Client:
    global _client
    if _client is None:
        with _client_lock:
            if _client is None:
                _client = httpx.Client(
                    timeout=60,
                    # One host, a handful of concurrent turns. Keepalives are
                    # the entire point, so let them outlive a slow turn.
                    limits=httpx.Limits(max_keepalive_connections=8, max_connections=16),
                )
    return _client


@atexit.register
def _close_client() -> None:
    if _client is not None:
        _client.close()


def chat_completion(system_prompt: str, user_prompt: str, *, json_mode: bool, temperature: float = 0.0, max_tokens: int = 800, thinking: str = "low") -> str:
    # `thinking` is accepted for signature parity with the Gemini client and
    # deliberately unused: Chat Completions deployments have no reasoning knob.
    cfg = settings.current()
    url = (
        f"{cfg.azure_endpoint.rstrip('/')}/openai/deployments/"
        f"{cfg.azure_deployment}/chat/completions"
        f"?api-version={cfg.azure_api_version}"
    )
    headers = {"api-key": cfg.azure_api_key, "Content-Type": "application/json"}
    body = {
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        "temperature": temperature,
        "max_tokens": max_tokens,
    }
    if json_mode:
        body["response_format"] = {"type": "json_object"}
    resp = _http().post(url, headers=headers, json=body)
    resp.raise_for_status()
    return resp.json()["choices"][0]["message"]["content"]
