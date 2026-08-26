"""Shared EHAP (Elevance Horizon / sanctioned model gateway) transport.

Owned by ``govhub.core`` rather than either service, deliberately. The engine
and the workspace have separate AI configuration for Azure and Gemini —
``core/config.py`` says as much — but EHAP is one org-wide gateway with one
token lifecycle. Duplicating the OAuth client-credentials cache the way the
two Gemini clients were duplicated would drift, and the failure mode is
intermittent 401s rather than anything obvious (see ADR-0003).

Three responsibilities live here and nowhere else:

* the OAuth ``client_credentials`` token — minted once, cached until shortly
  before it expires, force-refreshed exactly once on a rejected call before
  giving up;
* the ``chats`` POST — one URL rule, one auth header, one TLS policy; and
* mock mode — ``EHAP_MOCK_MODE=1`` short-circuits ``chat()`` to a canned
  response and reports ``is_configured()`` True without credentials, so a
  developer outside the Elevance network can drive the whole app end to end.
  Off by default; every mocked response is logged at WARNING level.

TLS certificate verification is DELIBERATELY off, scoped to this client only
(ADR-0002). ``urllib3.disable_warnings`` is not called — that would silently
suppress warnings for every other library in the process too.

Each service supplies its own thin adapter that maps the seam's
``(system_prompt, user_prompt)`` onto EHAP's message list and unwraps the
answer back. This module never sees a prompt or a schema; it moves bytes.
"""
from __future__ import annotations

import json
import logging
import os
import ssl
import threading
import time
import urllib.error
import urllib.request
from typing import Any


DEFAULT_TOKEN_URL = "https://api.horizon.elevancehealth.com/v2/oauth2/token"
DEFAULT_CHAT_URL = "https://api.horizon.elevancehealth.com/v2/text/chats?qos=accurate&preview=true"
DEFAULT_MODEL = "anthropic:claude-sonnet-4-6"

_logger = logging.getLogger(__name__)

# The truthy spellings a person would expect to work for a flag.
# Deliberately narrow: an unrecognised value (including a bare "0" or
# "false") is treated as OFF, not as an accidental yes.
_TRUTHY = {"1", "true", "yes", "on"}

# The token endpoint returns an ``expires_in`` in seconds; refresh a little
# early so a call started right before expiry does not race the clock and
# come back with a 401 that then has to be retried.
_REFRESH_MARGIN_SECONDS = 60

# Generous default for the answer call — per the product decision the app
# prefers a slow real answer to a fast deterministic one under EHAP. Token
# minting is short and pinned separately.
_DEFAULT_CHAT_TIMEOUT = 120.0
_TOKEN_TIMEOUT = 30.0


class EHAPError(RuntimeError):
    """Anything the transport itself surfaces (config, HTTP, auth, JSON)."""


def token_url() -> str:
    return os.environ.get("EHAP_TOKEN_URL", "").strip() or DEFAULT_TOKEN_URL


def chat_url() -> str:
    return os.environ.get("EHAP_CHAT_URL", "").strip() or DEFAULT_CHAT_URL


def model() -> str:
    return os.environ.get("EHAP_MODEL", "").strip() or DEFAULT_MODEL


def _credentials() -> tuple[str, str]:
    client_id = os.environ.get("EHAP_CLIENT_ID", "").strip()
    client_secret = os.environ.get("EHAP_CLIENT_SECRET", "").strip()
    return client_id, client_secret


def mock_mode_enabled() -> bool:
    """Whether ``EHAP_MOCK_MODE`` is set to a truthy value.

    Off-network development switch. When on, ``chat()`` short-circuits to a
    canned response before opening a socket, and ``is_configured()`` reports
    ready even with no credential — so a developer outside the Elevance
    network can start the app and click through every AI feature.

    Read at call time so a suite that sets the env var in a fixture gets
    the same behaviour whether it sets it before or after import.
    """
    return os.environ.get("EHAP_MOCK_MODE", "").strip().lower() in _TRUTHY


def is_configured() -> bool:
    """Whether EHAP has everything it needs to make a call.

    The panel's ``is_configured`` check calls through here so the engine's
    provider selector can report ready under EHAP the same way it reports
    ready under Azure or Gemini.

    Mock mode counts as configured: the caller only reads this flag to
    decide whether to attempt a call at all, and with the mock in place
    the call always succeeds without touching the network.
    """
    if mock_mode_enabled():
        return True
    client_id, client_secret = _credentials()
    return bool(client_id and client_secret)


def _tls_context() -> ssl.SSLContext:
    """A context with verification off, for this client only.

    Scoped: never touches the default context Azure / Gemini use, and never
    calls ``urllib3.disable_warnings`` (see the module docstring).
    """
    context = ssl.create_default_context()
    context.check_hostname = False
    context.verify_mode = ssl.CERT_NONE
    return context


# ---------------------------------------------------------------------------
# Token cache
# ---------------------------------------------------------------------------


class _TokenCache:
    """One live access token, shared by the whole process, guarded by a lock.

    Two callers hitting an empty cache at the same time would otherwise mint
    two tokens, and the gateway would issue two — measured in unnecessary
    round trips per turn. The lock is short: only the mint happens inside it.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._token: str | None = None
        self._expires_at: float = 0.0

    def get(self, *, force_refresh: bool = False) -> str:
        now = time.time()
        if not force_refresh and self._token and now < self._expires_at - _REFRESH_MARGIN_SECONDS:
            return self._token
        with self._lock:
            # A different thread may have already refreshed while we waited.
            now = time.time()
            if not force_refresh and self._token and now < self._expires_at - _REFRESH_MARGIN_SECONDS:
                return self._token
            token, expires_in = _mint_token()
            self._token = token
            self._expires_at = time.time() + max(0, expires_in)
            return token

    def invalidate(self) -> None:
        with self._lock:
            self._token = None
            self._expires_at = 0.0


_token_cache = _TokenCache()


def _reset_token_cache_for_tests() -> None:
    """Test hook — never called from production code."""
    _token_cache.invalidate()


def _mint_token() -> tuple[str, int]:
    client_id, client_secret = _credentials()
    if not (client_id and client_secret):
        raise EHAPError(
            "EHAP is not configured: set EHAP_CLIENT_ID and EHAP_CLIENT_SECRET."
        )
    payload = json.dumps(
        {
            "client_id": client_id,
            "client_secret": client_secret,
            "grant_type": "client_credentials",
        }
    ).encode("utf-8")
    request = urllib.request.Request(
        token_url(),
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=_TOKEN_TIMEOUT, context=_tls_context()) as response:
            body = json.load(response)
    except urllib.error.HTTPError as exc:
        # The token body may echo the client_id — read but do not surface it.
        try:
            detail = exc.read().decode("utf-8", errors="replace")[:240]
        except Exception:  # noqa: BLE001
            detail = ""
        raise EHAPError(f"EHAP token endpoint returned {exc.code}: {detail}") from exc
    except urllib.error.URLError as exc:
        raise EHAPError(f"EHAP token endpoint unreachable: {exc.reason}") from exc

    token = body.get("access_token")
    if not token:
        raise EHAPError("EHAP token endpoint returned no access_token")
    expires_in = int(body.get("expires_in") or 3600)
    return token, expires_in


# ---------------------------------------------------------------------------
# Chat
# ---------------------------------------------------------------------------


def chat(
    messages: list[dict[str, Any]],
    *,
    model_id: str | None = None,
    temperature: float = 0.5,
    max_output_tokens: int | None = None,
    stream: bool = False,
    timeout: float = _DEFAULT_CHAT_TIMEOUT,
) -> dict[str, Any]:
    """Make one non-streaming ``chats`` call and return the parsed payload.

    Handles token minting, caching and exactly-one forced-refresh retry on
    a 401/403. Never streams — the seam is one-shot, and streaming would need
    a second signature every caller must know about.

    The raw response is returned as a dict. The service adapter is what pulls
    the answer text out and applies any provider-agnostic cleaning (fence
    stripping, JSON recovery); this module has no view on either.

    Mock mode short-circuits here — before the token cache, before any
    socket is opened — so an off-network developer can drive the whole app
    with no credentials. The check sits above the body construction because
    building it is wasted work in mock mode, and there is nothing here that
    depends on it.
    """
    if mock_mode_enabled():
        return _mock_response()

    body: dict[str, Any] = {
        "model": model_id or model(),
        "stream": stream,
        "temperature": temperature,
        "messages": messages,
    }
    if max_output_tokens is not None:
        body["max_tokens"] = max_output_tokens

    def _send(token: str) -> dict[str, Any]:
        request = urllib.request.Request(
            chat_url(),
            data=json.dumps(body).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {token}",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=timeout, context=_tls_context()) as response:
                return json.load(response)
        except urllib.error.HTTPError as exc:
            if exc.code in (401, 403):
                # Read the body to close the socket, but the caller decides
                # whether to retry — this branch is re-raised.
                try:
                    exc.read()
                except Exception:  # noqa: BLE001
                    pass
                raise
            try:
                detail = exc.read().decode("utf-8", errors="replace")[:240]
            except Exception:  # noqa: BLE001
                detail = ""
            raise EHAPError(f"EHAP chat endpoint returned {exc.code}: {detail}") from exc
        except urllib.error.URLError as exc:
            raise EHAPError(f"EHAP chat endpoint unreachable: {exc.reason}") from exc

    token = _token_cache.get()
    try:
        return _send(token)
    except urllib.error.HTTPError as exc:
        if exc.code not in (401, 403):
            raise EHAPError(f"EHAP chat endpoint returned {exc.code}") from exc
        # Exactly one forced refresh and retry. If the second call also fails
        # with a 401 the credential itself is wrong; surface it.
        _token_cache.invalidate()
        try:
            token = _token_cache.get(force_refresh=True)
            return _send(token)
        except urllib.error.HTTPError as exc2:
            raise EHAPError(
                f"EHAP chat endpoint returned {exc2.code} after token refresh"
            ) from exc2


# ---------------------------------------------------------------------------
# Mock mode
# ---------------------------------------------------------------------------


# Content is a JSON object so ``json_mode=True`` callers' ``json.loads`` on the
# adapter's cleaned string succeeds. Field-specific validators (e.g. a caller
# looking for ``decision`` or ``claims``) will still fall through their default
# branches — mock mode's promise is that the AI path COMPLETES, not that a
# canned answer satisfies every downstream schema. That is the deliberate
# limit of a transport-layer mock; a richer per-caller fake belongs in tests,
# not in the shipping switch.
_MOCK_CONTENT = json.dumps(
    {
        "mock": True,
        "message": (
            "EHAP mock mode: no gateway call was made. "
            "Set EHAP_MOCK_MODE= (or unset it) to call real EHAP."
        ),
    }
)


def _mock_response() -> dict[str, Any]:
    """Return one canned ``chats`` payload and log at WARNING level.

    Shape matches a real gateway response so the engine adapter's unwrapper
    is unchanged: ``choices[0].message.content`` is a string, which the
    adapter treats the same as a real one.
    """
    _logger.warning(
        "EHAP mock mode active — returning canned response, no gateway call made."
    )
    return {
        "choices": [
            {
                "message": {"role": "assistant", "content": _MOCK_CONTENT},
                "finish_reason": "stop",
            }
        ]
    }
