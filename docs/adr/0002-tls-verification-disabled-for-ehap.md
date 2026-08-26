# TLS certificate verification is disabled for EHAP calls

EHAP requests are made with certificate verification off, matching the working spike in `ehap_call.py`. This is a deliberate, accepted decision — the alternative was chasing internal-CA distribution across every developer machine and runtime, and the team chose not to carry that.

## Consequences

- Verification is disabled **only** on the EHAP client. `urllib3.disable_warnings()` is deliberately *not* called, because it is process-global and would silently suppress TLS warnings for Gemini and every other library too.
- Azure and Gemini keep full certificate verification. Do not "fix" the EHAP client by removing the flag without replacing it with a working `EHAP_CA_BUNDLE` path.
- This is the one place in the codebase where a credentialed request skips verification. It is recorded here so it reads as a decision rather than an oversight.
