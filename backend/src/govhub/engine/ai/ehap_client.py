"""Engine adapter for the shared EHAP transport.

The seam every AI module calls (``app/ai/llm.py``) takes a
``(system_prompt, user_prompt, json_mode, ...)`` shape and expects a plain
string back. EHAP's ``chats`` endpoint speaks in message lists and returns
answers as content blocks. This module is the only place that translation
lives, so the seam's signature stays exactly what every existing caller was
written against.

Two provider-agnostic pieces of hygiene are done here rather than in
``core/ehap``:

* the JSON caller asked for JSON back — a Claude answer can arrive as clean
  JSON, wrapped in a triple-backtick ``json`` fence, or with a paragraph of
  prose in front. When ``json_mode=True`` this module returns the recovered JSON
  string; parsing is still the caller's job (the seam contract is a string).
* an empty or missing answer raises rather than returning ``""``. Every
  existing caller treats an exception as ``fall back to the deterministic
  answer``; a silent empty string would look like a real, empty result and
  would trip through the normal answer path.
"""
from __future__ import annotations

import re
from typing import Any

from govhub.core import ehap

# Fenced ``` blocks the model sometimes wraps JSON in. Handles ```json …```
# and bare ``` … ```, tolerant of leading/trailing whitespace.
_FENCE_RE = re.compile(r"^```(?:json)?\s*|\s*```$", flags=re.IGNORECASE)


def _unwrap_content(content: Any) -> str:
    """Content arrives as either a plain string or a list of blocks.

    Anthropic-style content blocks are ``[{"type": "text", "text": "…"}, …]``
    but the gateway may also return a raw string; both are treated as one
    answer. Non-text blocks (tool_use, thinking) are ignored — the seam
    only surfaces the visible reply.
    """
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for block in content:
            if isinstance(block, dict):
                # Anthropic shape
                text = block.get("text")
                if isinstance(text, str):
                    parts.append(text)
                    continue
                # Fallback: some gateways nest under {"content": "..."}
                inner = block.get("content")
                if isinstance(inner, str):
                    parts.append(inner)
            elif isinstance(block, str):
                parts.append(block)
        return "".join(parts)
    return ""


def _extract_answer_text(payload: dict[str, Any]) -> str:
    """Pull the assistant message text out of a ``chats`` response.

    The gateway follows the OpenAI-style ``choices[0].message.content`` shape,
    though ``content`` itself may be a string or a list of blocks (see
    ``_unwrap_content``). Missing fields raise: the seam contract is
    ``string or exception``, never a silent empty answer.
    """
    choices = payload.get("choices")
    if not isinstance(choices, list) or not choices:
        raise RuntimeError("EHAP returned no choices")
    message = choices[0].get("message") if isinstance(choices[0], dict) else None
    if not isinstance(message, dict):
        raise RuntimeError("EHAP returned no message in the first choice")
    return _unwrap_content(message.get("content"))


def _recover_json(text: str) -> str:
    """Return cleaned JSON as a STRING.

    Strips a surrounding ``` fence if present, then — if the result still
    isn't a JSON value at position 0 — scans for the first ``{`` or ``[`` and
    takes everything from there to the last matching close. The seam contract
    is "returns a string, never a parsed object", so this never calls
    ``json.loads``; the caller is what validates.
    """
    stripped = text.strip()
    unfenced = _FENCE_RE.sub("", stripped).strip()
    if unfenced.startswith("{") or unfenced.startswith("["):
        return unfenced

    # Prose wrapper: find the outermost JSON object or array.
    for open_ch, close_ch in (("{", "}"), ("[", "]")):
        start = unfenced.find(open_ch)
        if start == -1:
            continue
        end = unfenced.rfind(close_ch)
        if end > start:
            return unfenced[start : end + 1]

    # Nothing that looks like JSON — hand back the cleaned text and let the
    # caller's strict validator raise. A silent empty string would be worse.
    return unfenced


def chat_completion(
    system_prompt: str,
    user_prompt: str,
    *,
    json_mode: bool,
    temperature: float = 0.0,
    max_tokens: int = 800,
    thinking: str = "low",
) -> str:
    """The engine's model call, routed through EHAP.

    ``thinking`` is accepted for signature parity with the other clients and
    deliberately unused: EHAP's ``chats`` endpoint has no reasoning knob the
    caller can reach. ``max_tokens`` is honoured — the gateway accepts it as
    the visible-answer budget, the same meaning every other client gives it.
    """
    del thinking  # signature parity only; see docstring.

    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_prompt},
    ]
    payload = ehap.chat(
        messages,
        temperature=temperature,
        max_output_tokens=max_tokens,
        stream=False,
    )
    text = _extract_answer_text(payload)

    if not text or not text.strip():
        # Same contract as every other client: never a silent empty string.
        raise RuntimeError("EHAP returned an empty answer")

    if json_mode:
        return _recover_json(text)
    return text
