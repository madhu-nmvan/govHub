# EHAP is an environment-only provider

EHAP is selected with `AI_PROVIDER=ehap` and is deliberately **absent** from the in-app settings panel: it is registered in `PROVIDERS`, `is_configured()` and the `llm.py` dispatch, but never appears in `public_state()['providers']` and has no fields on `ProviderSettingsRequest`. EHAP credentials are org-issued and only work inside the Elevance network, so they are a deployment concern rather than something a user pastes into a browser — and keeping EHAP out of the panel means the integration ships without touching a single React file.

## Consequences

- Opening the settings panel while EHAP is live shows the Azure and Gemini cards with none highlighted and no credential fields. This is expected, not a bug. "Test connection" still works: `routers/settings.py` resolves the provider generically and makes a real EHAP round trip.
- The panel's "Publish" would otherwise write a different `AI_PROVIDER` to `.env` and silently move **both** services off EHAP. To prevent that, `ai_settings.update()` ignores the `provider` field when `AI_PROVIDER=ehap` was set in the environment at startup. Every other field still updates.
- `evals/judge.py` sets provider state directly rather than through `update()` (deliberately, see its `using_deployment` docstring), so the eval harness is unaffected by that guard.
