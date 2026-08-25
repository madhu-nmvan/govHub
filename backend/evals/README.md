# Conversation harness

Measures how the intake interview actually reads, against a hand-written bar.

```bash
python -m evals.harness                              # single-turn set
python -m evals.harness --conversations              # multi-turn ladder set
python -m evals.harness --model gpt-4o --workers 5 --out run.json
python -m evals.harness --rescore run.json           # re-score, no API calls
python -m evals.harness --no-judge                   # deterministic metrics only
```

## What it measures

| layer | file | gate? |
|---|---|---|
| Robotic phrasing, repetition, verbosity, question-echo, invented team names | `metrics.py` | **yes** — pure functions, unit-tested in `tests/test_eval_metrics.py` |
| Intent / scope / match labels | `cases.py` | **yes** |
| Ladder movement, frame tics (multi-turn) | `metrics.py` | **yes** |
| Naturalness vs gold, answer-fit | `judge.py` | no — model-scored, informational |

Anything that calls a model cannot be a gate: it will not fail the same way
twice. That is the whole reason the two halves are separate files.

## Design decisions worth keeping

**Both orderings, every duel.** An LLM asked "which is better" favours a slot
regardless of content. Each comparison runs twice with the replies swapped;
only a verdict surviving both counts. Disagreement is recorded as a tie —
that is the honest reading, and `order_dependent` reports how often it happened.

**An independent judge.** Defaults to `gpt-4.1`, which is neither candidate,
so no model scores its own prose.

**Gold replies obey the live contract.** They never preview the next question,
because the UI renders it separately underneath. Golds that flowed into the
question would win every duel for a reason the system is forbidden to copy —
that would measure the contract, not the writing.

**Strict and lenient intent, side by side.** A few messages genuinely admit two
readings ("can I just skip this one" says nothing about *why*). Those carry
`also_acceptable_intents`, justified in the case's `note`. Reporting both
numbers means relaxing a label can never quietly inflate a score.

**`using_deployment` never touches `.env`.** `settings.update()` writes through
to the operator's config file; a throwaway benchmark once used it in a loop and
silently reverted a deliberate model change. The harness sets the live value
directly and restores it.

**Two phases, not per-case judging.** The Azure deployment is a process-global,
so flipping to the judge model mid-flight would reroute another thread's call.
Run everything, then judge everything.

## Raising the bar

`cases.py` IS the quality bar. Lower a gold reply and every score rises for
free. Before changing one, check it still scores clean:

```bash
python -c "
import sys; sys.path.insert(0,'.')
from evals.cases import CASES, ALL_TEAM_NAMES
from evals import metrics
print(sum(bool(metrics.robotic_phrases(c.gold_reply)) for c in CASES), 'golds trip the detector (want 0)')
print(metrics.repetition([c.gold_reply for c in CASES]))"
```

## Multi-turn

`--conversations` replays whole exchanges with the history threaded through,
because the failure that makes an assistant feel mechanical is invisible in a
single turn: it answers, the person is still stuck, and it says the same thing
again in different words.

Two checks, and they hide from each other:

* **`ladder_stalled`** — adjacent replies sharing too much content. A ladder is
  supposed to escalate (explain → concrete example → narrow to a one-word
  answer), not re-word itself.
* **`repeated_frame`** — the same opening move returning across the
  conversation. Content overlap cannot see this: "Are you asking… / Are you
  trying… / Are you wondering…" swap enough nouns to score only 0.13 pairwise
  while opening identically every time.

### The threshold is calibrated, not guessed

`STALL_THRESHOLD` was 0.45 and passed a live run that restated one sentence
three times. Measured against the real distribution: hand-written ladders that
genuinely escalate score **0.00–0.06**, that live stall scored **0.33**. It now
sits at **0.25** — between the two with ~4x margin on the gold side, so it
separates on the distribution rather than being tuned onto one sample.

Both live failures are pinned as fixtures in `tests/test_eval_metrics.py`
(`OBSERVED_STALLED_LADDER`, `GOLD_ESCALATING_LADDER`). Changing the threshold
has to keep passing both.
