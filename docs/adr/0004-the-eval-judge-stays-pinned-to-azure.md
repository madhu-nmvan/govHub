# The eval judge stays pinned to Azure OpenAI

`evals/judge.py` imports `azure_client.chat_completion` directly instead of going through the `llm.py` seam, and stays that way when EHAP is added. An eval judge that changes model whenever the app changes provider makes scores incomparable across runs — you would no longer know whether a delta came from the change under measurement or from the ruler.

## Consequences

- This is a deliberate deviation from the rule that every model call goes through `llm.py`. Do not "fix" it.
- The two content-generation scripts that had the same direct import — `scripts/enrich_intake_questions.py` and `scripts/enrich_team_questions.py` — were **not** exempt and now route through the seam.
- `docs/PRD.md` requires every model call to go through EHAP. That requirement is about the request-serving flow; this is offline measurement tooling. If it is ever read as covering offline tooling too, this ADR should be superseded rather than quietly ignored.
