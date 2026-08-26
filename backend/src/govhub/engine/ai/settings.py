"""
Which model provider is live, and the credentials for it.

Separate from `app/config.py` because these are the only settings a USER can
change while the app is running. Everything in config is read once at import
and fixed for the process; provider credentials have to be settable from the
UI, take effect on the next call, and survive a restart.

Two layers, in priority order:

  1. Runtime — set through the settings API, held in memory, written through
     to `backend/.env` so a restart keeps them.
  2. Environment — `backend/.env` or the real environment, read at import.

Secrets never leave this module in readable form. `public_state()` returns a
masked tail and a boolean; there is no endpoint, log line or response
anywhere that echoes a key back. That is the whole reason keys live here
rather than in a settings row the ORM would happily serialise.
"""
from __future__ import annotations

import os
import re
import threading
from pathlib import Path
from typing import Literal, Optional

from govhub.engine import config

Provider = Literal["stub", "azure_openai", "gemini", "ehap"]

# ``ehap`` is deliberately not offered by the settings panel — it is selected
# by setting ``AI_PROVIDER=ehap`` in the environment (see ADR-0001). It is
# still in this vocabulary so ``is_configured`` and the ``llm.py`` dispatch
# can name it; it is deliberately absent from ``public_state()["providers"]``
# and from ``ProviderSettingsRequest``.
PROVIDERS: tuple[Provider, ...] = ("stub", "azure_openai", "gemini", "ehap")

# Written through so a key set in the UI survives a restart. Gitignored.
#
# Overridable so the test suite can point it somewhere disposable. It is a
# WRITE path to a file holding live credentials, and the suite exercises it —
# without the override, running the tests rewrites the developer's real .env.
ENV_PATH = Path(os.environ.get("SUBMITTER_ENV_FILE", str(Path(config.BASE_DIR) / ".env")))

_lock = threading.Lock()


class _Settings:
    """The live values. One instance, guarded by `_lock`."""

    def __init__(self) -> None:
        self.provider: Provider = _coerce(os.environ.get("AI_PROVIDER", "stub"))
        self.azure_api_key: str = os.environ.get("AZURE_OPENAI_API_KEY", "").strip()
        self.azure_endpoint: str = os.environ.get("AZURE_OPENAI_ENDPOINT", "").strip()
        self.azure_deployment: str = os.environ.get("AZURE_OPENAI_DEPLOYMENT", "gpt-4o-mini").strip()
        self.azure_api_version: str = os.environ.get(
            "AZURE_OPENAI_API_VERSION", "2024-12-01-preview"
        ).strip()
        self.gemini_api_key: str = os.environ.get("GEMINI_API_KEY", "").strip()
        self.gemini_model: str = os.environ.get("GEMINI_MODEL", "gemini-2.0-flash").strip()


def _coerce(value: str) -> Provider:
    v = (value or "").strip().lower()
    return v if v in PROVIDERS else "stub"  # type: ignore[return-value]


_state = _Settings()

# Sampled at import — the environment as the process saw it at startup, before
# ``update()`` could have written a different value back through to ``.env``.
# When this is ``ehap`` the settings panel's ``provider`` field is refused
# (ADR-0001): EHAP is deliberately not offered by the UI, so a user selecting
# any of the other cards and publishing would silently move both services off
# the sanctioned gateway. The rest of the update still applies — an operator
# saving a Gemini or Azure key from the panel keeps working exactly as today.
_startup_raw = os.environ.get("AI_PROVIDER", "").strip().lower()
_ENVIRONMENT_PROVIDER_AT_STARTUP: Optional[Provider] = (
    _startup_raw if _startup_raw in PROVIDERS else None  # type: ignore[assignment]
)


def current() -> _Settings:
    return _state


def is_configured(provider: Provider) -> bool:
    """Whether this provider has everything it needs to make a call."""
    if provider == "stub":
        return True
    if provider == "azure_openai":
        return bool(_state.azure_api_key and _state.azure_endpoint and _state.azure_deployment)
    if provider == "gemini":
        return bool(_state.gemini_api_key and _state.gemini_model)
    if provider == "ehap":
        from govhub.core import ehap

        return ehap.is_configured()
    return False


def _mask(secret: str) -> Optional[str]:
    """The last four characters, and nothing else.

    Enough to tell two keys apart when you are looking at the screen wondering
    which one you pasted; useless to anyone who intercepts it.
    """
    if not secret:
        return None
    return f"…{secret[-4:]}" if len(secret) > 4 else "…"


def public_state() -> dict:
    """What the settings screen is allowed to know.

    Never the keys. A configured/not-configured flag and a four-character tail
    is everything the UI needs to render, and the most that can be leaked by a
    screenshot, a browser cache or a proxy log.
    """
    return {
        "provider": _state.provider,
        "providers": [
            {
                "id": "stub",
                "label": "Built-in (no AI)",
                "configured": True,
                "description": (
                    "Deterministic fallbacks, zero network calls. Document extraction "
                    "and free-text chat are unavailable; every other part of the flow works."
                ),
            },
            {
                "id": "azure_openai",
                "label": "Azure OpenAI",
                "configured": is_configured("azure_openai"),
                "description": "Chat Completions on an Azure OpenAI deployment.",
            },
            {
                "id": "gemini",
                "label": "Google Gemini",
                "configured": is_configured("gemini"),
                "description": "Generative Language API — generateContent.",
            },
        ],
        "azure": {
            "apiKeySet": bool(_state.azure_api_key),
            "apiKeyHint": _mask(_state.azure_api_key),
            "endpoint": _state.azure_endpoint,
            "deployment": _state.azure_deployment,
            "apiVersion": _state.azure_api_version,
        },
        "gemini": {
            "apiKeySet": bool(_state.gemini_api_key),
            "apiKeyHint": _mask(_state.gemini_api_key),
            "model": _state.gemini_model,
        },
    }


# ---------------------------------------------------------------------------
# Updating
# ---------------------------------------------------------------------------

_ENV_LINE = re.compile(r"^\s*([A-Z0-9_]+)\s*=")


def _persist(values: dict[str, str]) -> None:
    """Write through to backend/.env, preserving everything else in it.

    Rewrites matching keys in place rather than appending, so setting a key
    twice does not leave two lines where the loser silently wins on the next
    read — `load_dotenv` takes the first occurrence.
    """
    lines: list[str] = []
    if ENV_PATH.exists():
        lines = ENV_PATH.read_text().splitlines()

    remaining = dict(values)
    out: list[str] = []
    for line in lines:
        m = _ENV_LINE.match(line)
        if m and m.group(1) in remaining:
            key = m.group(1)
            out.append(f"{key}={remaining.pop(key)}")
        else:
            out.append(line)

    if remaining:
        # Only the keys that were not already present get appended, and the
        # banner is written once. Re-adding it per save produced a file with a
        # comment above every line.
        if out and out[-1].strip():
            out.append("")
        if not any("in-app settings panel" in line for line in out):
            out.append("# Set from the in-app settings panel.")
        out.extend(f"{k}={v}" for k, v in remaining.items())

    ENV_PATH.write_text("\n".join(out).rstrip() + "\n")
    # 0600: this file now holds live credentials.
    try:
        ENV_PATH.chmod(0o600)
    except OSError:
        pass


def update(
    *,
    provider: Optional[str] = None,
    azure_api_key: Optional[str] = None,
    azure_endpoint: Optional[str] = None,
    azure_deployment: Optional[str] = None,
    azure_api_version: Optional[str] = None,
    gemini_api_key: Optional[str] = None,
    gemini_model: Optional[str] = None,
) -> dict:
    """Apply a partial update.

    `None` means "leave alone" — the UI never sends a key back, so a save that
    only changes the model must not blank the credential the user already set.
    An empty STRING is a deliberate clear.
    """
    with _lock:
        persist: dict[str, str] = {}

        if provider is not None and _ENVIRONMENT_PROVIDER_AT_STARTUP != "ehap":
            _state.provider = _coerce(provider)
            persist["AI_PROVIDER"] = _state.provider
        if azure_api_key is not None:
            _state.azure_api_key = azure_api_key.strip()
            persist["AZURE_OPENAI_API_KEY"] = _state.azure_api_key
        if azure_endpoint is not None:
            _state.azure_endpoint = azure_endpoint.strip().rstrip("/")
            persist["AZURE_OPENAI_ENDPOINT"] = _state.azure_endpoint
        if azure_deployment is not None:
            _state.azure_deployment = azure_deployment.strip()
            persist["AZURE_OPENAI_DEPLOYMENT"] = _state.azure_deployment
        if azure_api_version is not None:
            _state.azure_api_version = azure_api_version.strip()
            persist["AZURE_OPENAI_API_VERSION"] = _state.azure_api_version
        if gemini_api_key is not None:
            _state.gemini_api_key = gemini_api_key.strip()
            persist["GEMINI_API_KEY"] = _state.gemini_api_key
        if gemini_model is not None:
            _state.gemini_model = gemini_model.strip()
            persist["GEMINI_MODEL"] = _state.gemini_model

        # Keep the process environment in step so anything reading os.environ
        # later (a subprocess, a reload) sees the same values.
        for key, value in persist.items():
            os.environ[key] = value

        _persist(persist)

    return public_state()
