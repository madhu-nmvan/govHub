"""
Provider selection and credential handling.

The security property is the one worth pinning: a key goes in and never comes
back. Everything else here is about the `null` vs `""` distinction, which is
the difference between "leave my key alone" and "delete my key" and is easy to
get backwards.
"""
from __future__ import annotations

from govhub.engine.ai import settings as ai_settings


def test_a_key_never_comes_back(client):
    """No shape of request to this API returns a credential."""
    client.put("/settings/ai", json={"geminiApiKey": "super-secret-value-1234"})

    body = client.get("/settings/ai").json()
    blob = str(body)
    assert "super-secret-value-1234" not in blob
    # Only the tail, and only enough to tell two keys apart on screen.
    assert body["gemini"]["apiKeySet"] is True
    assert body["gemini"]["apiKeyHint"] == "…1234"

    # The PUT response is the same masked shape, not an echo of the input.
    echoed = client.put("/settings/ai", json={"geminiModel": "gemini-2.0-flash"}).json()
    assert "super-secret-value-1234" not in str(echoed)


def test_null_keeps_a_key_and_empty_string_clears_it(client):
    """The distinction the settings panel depends on.

    The UI cannot read the stored key, so it sends null for "unchanged". If
    null cleared the key, every unrelated save would silently disconnect the
    provider.
    """
    client.put("/settings/ai", json={"azureApiKey": "keep-me-abcd"})
    assert client.get("/settings/ai").json()["azure"]["apiKeySet"] is True

    # A save that touches only the deployment must not disturb the key.
    client.put("/settings/ai", json={"azureDeployment": "gpt-4o-mini"})
    after = client.get("/settings/ai").json()
    assert after["azure"]["apiKeySet"] is True
    assert after["azure"]["deployment"] == "gpt-4o-mini"

    # An explicit empty string is a deliberate clear.
    client.put("/settings/ai", json={"azureApiKey": ""})
    assert client.get("/settings/ai").json()["azure"]["apiKeySet"] is False


def test_an_unconfigured_provider_falls_back_rather_than_breaking(client):
    """Selecting a provider with no key must degrade, not 500.

    Losing extraction is a degraded interview; a 500 on every request is a
    dead app — and the settings panel that would fix it is unreachable.
    """
    from govhub.engine.ai_provider import StubAIProvider, get_ai_provider

    client.put("/settings/ai", json={"provider": "gemini", "geminiApiKey": ""})
    assert isinstance(get_ai_provider(), StubAIProvider)

    # The session still works with no provider.
    r = client.post("/sessions", json={})
    assert r.status_code in (200, 201)
    assert r.json()["state"]["currentQuestion"] is not None


def test_testing_a_provider_reports_failure_rather_than_raising(client):
    """A bad credential is the expected finding here — that is what the button
    is for — so it comes back as ok:false, never a 500 the UI has to unpick."""
    client.put("/settings/ai", json={"provider": "gemini", "geminiApiKey": ""})
    body = client.post("/settings/ai/test", json={"provider": "gemini"}).json()
    assert body["ok"] is False
    assert "configured" in body["message"].lower()

    # The built-in provider is always "ready" and makes no call.
    stub = client.post("/settings/ai/test", json={"provider": "stub"}).json()
    assert stub["ok"] is True


def test_the_gemini_transport_sends_a_correct_request():
    """Offline check of the one place a typo would hide.

    Also pins the key OUT of the query string: a URL lands in proxy and server
    logs, and this one is a credential.
    """
    import io
    import json
    from unittest.mock import patch

    ai_settings.update(provider="gemini", gemini_api_key="k-abcd", gemini_model="gemini-2.0-flash")
    seen: dict = {}

    def fake_urlopen(request, timeout=None, context=None):
        seen.update(
            url=request.full_url,
            headers={key.lower(): value for key, value in request.header_items()},
            body=json.loads(request.data),
        )
        return io.BytesIO(b'{"candidates":[{"content":{"parts":[{"text":"ready"}]}}]}')

    with patch("urllib.request.urlopen", fake_urlopen):
        from govhub.engine.ai.llm import chat_completion

        out = chat_completion("SYS", "USER", json_mode=True, max_tokens=16)

    assert out == "ready"
    assert "gemini-2.0-flash:generateContent" in seen["url"]
    assert "k-abcd" not in seen["url"], "the key must not travel in the URL"
    assert seen["headers"]["x-goog-api-key"] == "k-abcd"
    # The system prompt goes in its own field, not as a user turn.
    assert seen["body"]["systemInstruction"]["parts"][0]["text"] == "SYS"
    assert seen["body"]["generationConfig"]["responseMimeType"] == "application/json"

    ai_settings.update(provider="stub", gemini_api_key="")
