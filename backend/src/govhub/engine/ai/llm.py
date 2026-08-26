"""The one call every AI module makes.

`app/ai/*` used to import `azure_client.chat_completion` directly, which made
Azure the implicit default of the whole layer — adding a second provider would
have meant editing four call sites and hoping none were missed. They all call
through here now, and this is the only place that knows which provider is
live.

Chosen at CALL time, not import time: the settings panel can switch provider
mid-session, and a seam resolved once at startup would keep serving the old
one until a restart.
"""
from __future__ import annotations

from govhub.engine.ai import settings


def chat_completion(
    system_prompt: str,
    user_prompt: str,
    *,
    json_mode: bool,
    temperature: float = 0.0,
    max_tokens: int = 800,
    thinking: str = "low",
) -> str:
    """`thinking` is how hard a reasoning-capable model may deliberate before
    answering: "high" for the analysis-heavy calls (document extraction,
    coverage verification, rubric scoring), "low" (the default) for direct
    judgments and interactive turns where latency matters more than depth.
    `max_tokens` budgets the VISIBLE answer only — the provider client adds
    its own thinking headroom on top. Providers without the knob ignore it."""
    provider = settings.current().provider

    if provider == "gemini":
        from govhub.engine.ai.gemini_client import chat_completion as call
    elif provider == "azure_openai":
        from govhub.engine.ai.azure_client import chat_completion as call
    elif provider == "ehap":
        from govhub.engine.ai.ehap_client import chat_completion as call
    else:
        # Reached only if a caller runs a model path while the stub provider is
        # selected. Every caller catches this and falls back deterministically.
        raise RuntimeError(
            "No AI provider is configured. Add an Azure OpenAI or Gemini key in Settings."
        )

    return call(
        system_prompt,
        user_prompt,
        json_mode=json_mode,
        temperature=temperature,
        max_tokens=max_tokens,
        thinking=thinking,
    )
