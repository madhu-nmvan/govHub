"""
Choosing and configuring the AI provider from the app.

The only settings surface in the build, and the only one that handles
secrets. Three rules it holds to:

  * A key goes in and never comes back. `GET` returns a configured flag and a
    four-character tail; there is no shape of request that returns a key.
  * `null` means "leave alone", `""` means "clear". The UI never resends a
    key it cannot read, so a save that only changes the model must not blank
    the credential already stored.
  * The test call is real. "Saved" tells you the string reached the server;
    only a round trip to the provider tells you it works, and a settings panel
    that cannot distinguish those is a settings panel that wastes an hour.
"""
from __future__ import annotations

from typing import Optional

from fastapi import APIRouter
from pydantic import BaseModel, Field

from govhub.engine.ai import settings as ai_settings

router = APIRouter(tags=["Settings"])


class ProviderSettingsRequest(BaseModel):
    """Every field optional and defaulting to None — see the `null` vs `""`
    rule above. Pydantic cannot express that distinction for us, so callers
    must be explicit and this module must respect it."""

    provider: Optional[str] = Field(default=None, description="stub | azure_openai | gemini")
    azureApiKey: Optional[str] = None
    azureEndpoint: Optional[str] = None
    azureDeployment: Optional[str] = None
    azureApiVersion: Optional[str] = None
    geminiApiKey: Optional[str] = None
    geminiModel: Optional[str] = None


@router.get("/settings/ai")
def get_ai_settings():
    """What is configured — never what it is configured WITH."""
    return ai_settings.public_state()


@router.put("/settings/ai")
def put_ai_settings(body: ProviderSettingsRequest):
    """Apply a partial update and write through to backend/.env.

    Takes effect on the next model call: `get_ai_provider()` resolves per
    call, so there is no restart and no stale provider.
    """
    return ai_settings.update(
        provider=body.provider,
        azure_api_key=body.azureApiKey,
        azure_endpoint=body.azureEndpoint,
        azure_deployment=body.azureDeployment,
        azure_api_version=body.azureApiVersion,
        gemini_api_key=body.geminiApiKey,
        gemini_model=body.geminiModel,
    )


class TestRequest(BaseModel):
    provider: Optional[str] = None


@router.post("/settings/ai/test")
def test_ai_settings(body: TestRequest | None = None):
    """Make one real round trip and report what happened.

    Never raises. A failed credential is an expected outcome here — this
    endpoint exists to find out — so it comes back as `ok: false` with the
    provider's own message rather than a 500 the UI has to unpick.

    The error is truncated: provider errors sometimes echo request content,
    and this response goes straight to a screen.
    """
    target = (body.provider if body and body.provider else ai_settings.current().provider) or "stub"

    if target == "stub":
        return {
            "ok": True,
            "provider": "stub",
            "message": "Built-in provider — no credentials needed and no calls made.",
        }

    if not ai_settings.is_configured(target):  # type: ignore[arg-type]
        return {
            "ok": False,
            "provider": target,
            "message": "Not configured yet — add the key and endpoint above, then test.",
        }

    previous = ai_settings.current().provider
    try:
        # Point the shared seam at the provider under test, so this exercises
        # exactly the path a real call takes rather than a parallel one that
        # could pass while the real one fails.
        if target != previous:
            ai_settings.current().provider = target  # type: ignore[assignment]

        from govhub.engine.ai.llm import chat_completion

        reply = chat_completion(
            "You are a connectivity check. Reply with the single word: ready.",
            "Reply with one word.",
            json_mode=False,
            max_tokens=256,
        )
        text = (reply or "").strip()
        return {
            "ok": True,
            "provider": target,
            "message": f"Connected. The model replied: “{text[:60] or '(empty)'}”",
        }
    except Exception as exc:  # noqa: BLE001 — reporting the failure IS the job
        return {
            "ok": False,
            "provider": target,
            "message": f"{type(exc).__name__}: {str(exc)[:240]}",
        }
    finally:
        if target != previous:
            ai_settings.current().provider = previous  # type: ignore[assignment]
