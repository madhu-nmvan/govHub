# The EHAP transport lives in `govhub.core`, shared by both services

The engine and the workspace are separate packages with separate AI configuration, and `core/config.py` says so explicitly: *"the engine's AI provider and upload directory are not the workspace's business."* EHAP breaks that assumption — it is a single org-wide gateway with one token lifecycle — so the transport (token cache, refresh, TLS policy, mock mode) lives in `govhub/core/ehap.py`, with a thin adapter in each service.

## Considered options

Duplicating the client in both packages, the way the Gemini client already is duplicated (`engine/ai/gemini_client.py` and `workspace/services/agentic_reporting.py`). Rejected: that duplication is exactly why the two Gemini paths drifted apart on timeouts, env-var precedence and error handling. Two copies of an OAuth token cache would drift the same way, and the failure would be intermittent 401s rather than anything obvious.

## Consequences

- `core/config.py`'s "service-specific settings stay with their service" still holds for Azure and Gemini. EHAP is the documented exception, on the grounds that `core` exists for *"things that genuinely describe the deployment rather than one half of it."*
- Both services resolve `AI_PROVIDER` at call time, so they cannot diverge mid-process.
