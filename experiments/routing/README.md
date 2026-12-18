# Experiment 5: what do a router's mistakes cost?

Part of [AI cost experiments](../../README.md). Run the commands from the repo's main folder, after the [setup](../../README.md#setup).

**Post:** [Let the cheap model answer first](https://mitys.substack.com/p/let-the-cheap-model-answer-first).

Can a cheap model decide which questions need an expensive one, and what do the router's mistakes
cost? Full results are in [results/summary.md](results/summary.md).

**Main result:** letting Haiku answer first, then sending the answers it wasn't sure of to Opus at low
effort, had the lowest total loss of any real strategy: $4.04 on 950 test questions, against $4.82 for
sending everything to Opus low and $5.88 for sending everything to Haiku. Total loss is API cost plus an
assumed $0.10 per wrong answer. The lead over Opus low held when questions with doubtful answer keys were
removed. The lead over Haiku became uncertain.

## Results (run of 2026-12-16 and 17 UTC)

Total loss is API cost at standard prices plus an assumed $0.10 per wrong answer, on the 950
questions in the other half. Both routers fall back to Opus low. Full tables are in
[`experiments/routing/results/summary.md`](results/summary.md).

| Strategy | Right | API cost | Total loss |
|---|---:|---:|---:|
| Perfect router (knows every answer) | 925 | $0.22 | $2.72 |
| **Router B, checks the answer** | **918.3** | **$0.87** | **$4.04** |
| All Opus low | 920 | $1.82 | $4.82 |
| Router A, reads the question | 911.7 | $1.23 | $5.06 |
| All Haiku | 892 | $0.08 | $5.88 |
| All Opus high | 910 | $2.29 | $6.29 |

- **Router B beat all Opus low by $0.79** (95% interval $0.54 to $1.00). Router A did not beat it.
- **Most of Router B's waste was caution.** It sent a third of the questions Haiku had right to Opus.
- **It depends on what a wrong answer costs.** All Haiku was best up to $0.02, Router B from $0.03 to
  $0.50, and all Opus low from $0.70.
- **Many answer keys are doubtful.** Two AI reviews doubted 40 of the 65 hard questions between them.
  Without doubtful questions, the lead over all Opus low held ($0.79 to $0.87), but the lead over all
  Haiku became uncertain. No person has checked the reviews.
- **Spend:** $5.12 in batches, which matches the billing dashboard to the cent.

## What was tested

- **Options:** Haiku 5.5 at medium effort, Opus 5.5 at low effort, Opus 5.5 at high effort.
- **Questions (1,900):** the 1,000 tickets and 400 calculations from
  [experiments/thinking](../thinking/), plus 500 random MMLU-Pro questions
  ([data/mmlu.jsonl](data/mmlu.jsonl), MIT license, dataset revision
  `b189ec765aa7ed75c8acfea42df31fdae71f97be`).
- **Fixed strategies:** all Opus high (S1), all Opus low (S2), all Haiku (S3), a perfect router
  (S4) and a perfect router limited to the two Opus settings (S5).
- **Real routers,** both Haiku 5.5 at medium effort, run three times each: Router A (S6) rates the
  question's difficulty before anyone answers. Router B (S7) rates its confidence in Haiku's answer.
  The prompts are in [prompts/](prompts/).
- **Random router (S8):** escalates as often as each real router, averaged over 100 seeds.
- **Thresholds** are chosen on one half of the questions (TUNE) and reported on the other (TEST).
  The headline rule minimizes API cost plus $0.10 per wrong answer.

**Source data.** The tickets, calculations and grader come from `experiments/thinking` as of commit
`99640544d1ed52ddca6300899895a79421c8b293`. They are imported, not copied. All model answers here
are new, because that experiment didn't cover these models and effort levels.

**Prices** are in [prices.json](prices.json), taken from Anthropic's pricing page on 2026-12-15:
$0.10 / $0.50 per million input / output tokens for Haiku 5.5 and $4 / $20 for Opus 5.5. Batch
prices are half that. Costs are recomputed from token counts. Standard prices are the main figures,
and batch totals are in separate columns.

**Answer keys.** Many of the hard questions have questionable keys. Two AI models reviewed them, with a
verdict and reason for each question: Claude Opus 5.5 ([data/key_review.csv](data/key_review.csv)) and, blind,
Gemini 4 Hydrogen at high effort ([data/key_review_gemini.csv](data/key_review_gemini.csv)). What Gemini was given, and the answers
it wrote before judging the keys, are in [data/blind_review/](data/blind_review/). No person has checked
either review. [data/spot_check.md](data/spot_check.md) is a blank sheet for a person to check the nine hard
keys both reviews call flawed. The summary shows the main result with and without the doubtful questions.

**Not a live router.** Every model answered every question first, and each router's decisions were then
applied to the saved answers. A live router never sees what the other model would have said, so it can't
show its own mistakes. The answers, router scores and token counts all come from real API calls.

**One call per decision.** Every routing decision is a single, separate API call, with no voting or
retries. For the cascade, that means Haiku answers first and a second Haiku call judges the answer.
A production system might ask for the answer and the confidence in one call. That would save the
router call, but it could change both the answers and the scores, so these results don't cover it. The
cascade also makes an escalated question wait for three calls in a row. Delay wasn't measured.

## Rerun

Everything after the API calls can be rebuilt offline from the files in `results/`:

```bash
.venv/bin/python experiments/routing/analysis.py report    # labels and S1-S5
.venv/bin/python experiments/routing/routers.py report     # thresholds, S6-S8, sweep.csv
.venv/bin/python experiments/routing/outputs.py            # all other tables except key_review.csv
.venv/bin/python experiments/routing/key_review.py         # results without questionable answer keys
.venv/bin/python -m unittest discover experiments/routing/tests
```

To repeat the API runs, set `ANTHROPIC_API_KEY`, move `results/state.json` and `raw/` aside, and run
these in order. Each asks before spending and refuses to go over `--budget`, which can't be more than
$30. `state.json` records every batch, so an interrupted command picks up where it stopped.

```bash
.venv/bin/python experiments/routing/answers.py go --budget 30           # Haiku, 1,400 questions
.venv/bin/python experiments/routing/answers.py mmlu --budget 30         # Haiku, MMLU-Pro
.venv/bin/python experiments/routing/answers.py opus-sample --budget 30  # Opus, 40 questions
.venv/bin/python experiments/routing/answers.py opus-full --budget 30    # Opus, the rest
.venv/bin/python experiments/routing/analysis.py items                   # labels; keeps the saved split
.venv/bin/python experiments/routing/routers.py go --budget 30           # both routers, three runs each
```

The whole experiment cost $5.12 at batch prices. That includes $0.23 for a set of long calculations
([long_dataset.py](long_dataset.py)) that was tried as a source of harder questions and dropped.

**Billing check.** Anthropic's cost dashboard, read by hand on 2026-12-17 (updated 2:06 AM UTC), matches
our figures to the cent. Ours are worked out from the logged token counts at batch prices:

| Day (UTC) | Runs | From token counts | Dashboard |
|---|---|---:|---:|
| Dec 16 | Opus 5.5 answers | $4.09 | $4.09 |
| Dec 16 | Haiku 5.5 answers | $0.31 | $0.31 |
| Dec 17 | Haiku 5.5 routers | $0.72 | $0.72 |
| | **Total** | **$5.12** | **$5.12** |

Every request and response is logged to `raw/`, which is git-ignored, so `analysis.py items` only
works where the runs were made.
