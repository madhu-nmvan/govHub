"""One place that actually talks to Google's Generative Language API.

Mirrors azure_client: one URL rule, one auth header, one timeout policy.
Kept as a sibling rather than folded into a single client with branches,
because the two APIs disagree about almost everything — where the system
prompt goes, what a response looks like, how JSON mode is requested — and a
function full of `if provider ==` is how those differences get blurred.
"""
from __future__ import annotations

import json
import os
import ssl
import subprocess
import tempfile
import urllib.error
import urllib.request
from pathlib import Path

from govhub.engine.ai import settings

BASE_URL = "https://generativelanguage.googleapis.com/v1beta/models"


def _curl_post(url: str, api_key: str, body: dict) -> dict:
    """Fallback for the bundled Python 3.13 runtime's EBADF socket failure.

    The credential lives in a 0600 temporary header file, never argv. Curl's
    ``--header @file`` support keeps it out of process listings and errors.
    """
    header_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile("w", prefix="govhub-gemini-", delete=False) as header_file:
            header_file.write(f"x-goog-api-key: {api_key}\nContent-Type: application/json\n")
            header_path = Path(header_file.name)
        header_path.chmod(0o600)

        result = subprocess.run(
            [
                "/usr/bin/curl",
                "--silent",
                "--show-error",
                "--fail-with-body",
                "--max-time",
                "60",
                "--request",
                "POST",
                url,
                "--header",
                f"@{header_path}",
                "--data-binary",
                "@-",
            ],
            input=json.dumps(body),
            text=True,
            capture_output=True,
            timeout=65,
            check=False,
        )
        if result.returncode != 0:
            detail = (result.stderr or result.stdout or "request failed").strip()[:240]
            raise RuntimeError(f"Gemini request failed: {detail}")
        return json.loads(result.stdout)
    finally:
        if header_path is not None:
            header_path.unlink(missing_ok=True)


# Gemini 3 models spend "thinking" tokens from the SAME maxOutputTokens
# budget as the visible reply. Without headroom the thoughts crowd out the
# answer and the JSON arrives truncated mid-array — which is exactly how the
# relevance judge's 60-token budgets and the extractor's 2000-token budget
# were failing silently against gemini-3.1-pro. The headroom is added here,
# once, so every caller's max_tokens keeps meaning what it always meant:
# the budget for the VISIBLE answer.
_THINKING_HEADROOM = {"low": 1024, "high": 8192}


def chat_completion(
    system_prompt: str,
    user_prompt: str,
    *,
    json_mode: bool,
    temperature: float = 0.0,
    max_tokens: int = 800,
    thinking: str = "low",
) -> str:
    cfg = settings.current()
    url = f"{BASE_URL}/{cfg.gemini_model}:generateContent"

    level = thinking if thinking in _THINKING_HEADROOM else "low"
    body: dict = {
        # Gemini takes the system prompt as its own field rather than a role
        # in the message list — passing it as a user turn works but measurably
        # weakens instruction-following on the JSON-mode prompts this app runs.
        "systemInstruction": {"parts": [{"text": system_prompt}]},
        "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
        "generationConfig": {
            "temperature": temperature,
            "maxOutputTokens": max_tokens + _THINKING_HEADROOM[level],
            "thinkingConfig": {"thinkingLevel": level},
        },
    }
    if json_mode:
        body["generationConfig"]["responseMimeType"] = "application/json"

    tls_context = ssl.create_default_context()
    default_paths = ssl.get_default_verify_paths()
    macos_ca_bundle = "/etc/ssl/cert.pem"
    if not default_paths.cafile and os.path.isfile(macos_ca_bundle):
        tls_context.load_verify_locations(cafile=macos_ca_bundle)

    def _send(request_body: dict) -> dict:
        request = urllib.request.Request(
            url,
            data=json.dumps(request_body).encode("utf-8"),
            # Header rather than ?key= — a query string lands in proxy and
            # server logs, and this one is a credential.
            headers={"x-goog-api-key": cfg.gemini_api_key, "Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=120, context=tls_context) as response:
                return json.load(response)
        except urllib.error.URLError as exc:
            # The project-local Python 3.13 build on macOS can fail before DNS
            # or TLS with EBADF. The same request through the system TLS client
            # works. Only that runtime failure uses the fallback; provider HTTP
            # errors continue to surface normally (HTTPError has no .reason
            # errno, so it re-raises here).
            if getattr(exc.reason, "errno", None) != 9:
                raise
            return _curl_post(url, cfg.gemini_api_key, request_body)

    try:
        payload = _send(body)
    except urllib.error.HTTPError as exc:
        # Older Gemini families (2.x) configure thinking as thinkingBudget and
        # reject thinkingLevel with a 400. Strip the config and try once more
        # rather than failing a user's model choice on a request knob.
        if exc.code != 400:
            raise
        body["generationConfig"].pop("thinkingConfig", None)
        payload = _send(body)

    candidates = payload.get("candidates") or []
    if not candidates:
        # A safety block or a token ceiling returns 200 with no candidate.
        # Raising is right: every caller already treats an exception as
        # "fall back to the deterministic answer", and returning "" would be
        # taken as a real, empty result.
        reason = (payload.get("promptFeedback") or {}).get("blockReason", "no candidates")
        raise RuntimeError(f"Gemini returned no content ({reason})")

    parts = (candidates[0].get("content") or {}).get("parts") or []
    text = "".join(p.get("text", "") for p in parts)
    if not text.strip():
        # A candidate whose entire budget went to thinking carries a
        # finishReason (MAX_TOKENS) and no text. Same contract as above:
        # an exception, never an empty string a caller would trust.
        reason = candidates[0].get("finishReason") or "empty response"
        raise RuntimeError(f"Gemini returned no content ({reason})")
    return text
