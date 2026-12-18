# Experiment 3: does Fable 5.2 spend more tokens than Opus 5.5?

Part of [AI cost experiments](../../README.md). Run the commands from the repo's main folder, after the [setup](../../README.md#setup).

**Post:** [Fable 5.2 vs Opus 5.5 token use](https://mitys.substack.com/p/does-fable-spend-more-tokens-than).

Code and outputs live in [`experiments/fable-probe/`](./). It reuses
experiment 2's batch harness and the root `prices.yaml`.

- **v1** ([below](#v1-the-20-prompt-pilot)): a 20-prompt pilot at three effort
  levels. Every setting got every prompt right, so it couldn't separate the models.
- **v2** ([README](v2/README.md), [PLAN.md](v2/PLAN.md)):
  - Models: `claude-fable-5-2` and `claude-opus-5-5` at `output_config.effort` low, medium,
    high and xhigh.
  - Prompts: 45 (30 reasoning problems with keys checked two ways, 15 Python tasks graded by
    hidden tests), each run 3 times.
  - 1,080 batch requests in all.
  - The design and the rule for reading the results were fixed before the run.

## Results (v2, run of 2026-12-02)

Fable ÷ Opus output tokens per prompt (thinking included): the geometric mean of per-prompt
ratios, with a 95% bootstrap interval. Full tables are in
[`experiments/fable-probe/v2/results/summary.md`](v2/results/summary.md).

| Comparison | All 45 prompts | Coding (15) | Reasoning (30) |
|---|---|---|---|
| Both at low | 0.88× (0.78–1.00) | 1.20× (1.01–1.45) | 0.76× (0.66–0.86) |
| Both at medium | 0.78× (0.72–0.85) | 0.97× (0.84–1.12) | 0.70× (0.65–0.76) |
| Both at high | 0.96× (0.89–1.05) | 1.27× (1.09–1.47) | 0.84× (0.79–0.89) |
| Both at xhigh | 1.12× (0.99–1.27) | 1.76× (1.46–2.20) | 0.89× (0.83–0.95) |
| **Defaults: Fable high ÷ Opus medium** | **1.06× (0.97–1.17)** | **1.49× (1.29–1.73)** | 0.89× (0.84–0.94) |

- **Overall and on reasoning, Fable used about the same or fewer tokens.** On coding it used
  more, and the gap grew with effort. At the defaults that's about 3× the cost per coding
  prompt, since Fable's price per token is double.
- **Accuracy was at the ceiling:** 1,079 of 1,080 runs were correct. So this measures token
  use and cost, not which model is better on harder work.
- **Spend:** $16.61 in batches plus $1.20 for the sync sample. Each batch finished in 1–2.5
  minutes, and every request succeeded.
- **One coding test assertion was wrong.** It was removed after the run and every reply was
  regraded. The disclosure and a sensitivity table are in the summary.
- **Checks:** before submitting, an offline dry run checked the pipeline against synthetic
  data. After the run, all totals were recomputed from the raw API responses and matched.
  The scripts are in [`experiments/fable-probe/v2/checks/`](v2/checks/).

## v1: the 20-prompt pilot

Does Claude Fable 5.2 use many more tokens than Claude Opus 5.5 on the same prompts, does
lowering effort cut Fable's tokens, and how far apart are the two at their default settings?

- **Configs (6):** `claude-fable-5-2` and `claude-opus-5-5`, each at `output_config.effort`
  `low`, `medium` and `high`. No `thinking` parameter: neither model can turn thinking off
  (`{type: "disabled"}` and `budget_tokens` both return 400), so effort is the only control.
  Defaults: Fable `high`, Opus 5.5 `medium`.
- **Prompts (20, the same for every config):** 5 from each task set of
  [experiments/thinking](../thinking/): support tickets, one-step traps, multi-step traps and
  compute, each from a different family (tickets: a different label), seeded. The ids are in
  [data/items.json](data/items.json).
- **Requests:** 120 through the Message Batches API, one batch per config, `max_tokens`
  32,000. Truncated (`max_tokens`) and refused (`refusal`) responses are flagged and counted
  wrong. No refusal `fallbacks`: Batches rejects them, and they would mix two models' tokens.
- **Prices:** batch $4 / $20 (Fable) and $2 / $10 (Opus 5.5) per million input / output
  tokens, in `prices.yaml` (`anthropic-fable`, `anthropic-opus`). Thinking is billed as output.
- **Thinking tokens:** `usage.output_tokens_details.thinking_tokens` on each response.

### Run

```bash
python experiments/fable-probe/probe.py items      # already done; writes data/items.json
python experiments/fable-probe/probe.py sample     # 2 sync requests per config + estimate
python experiments/fable-probe/probe.py submit     # asks; refuses if the estimate is over $10
python experiments/fable-probe/probe.py poll       # waits, downloads, writes results/
```

Fable 5.2 needs 30-day data retention; an organization on zero data retention gets a 400.

### Output

| File | Contents |
|---|---|
| `results/summary.md` | thinking tokens per request (median, p90, max; overall and per task set), Fable ÷ Opus ratios at each effort and at the defaults, the cut from each step down in effort, accuracy, cost, cost per right answer, batch turnaround and failures, totals check |
| `results/results.csv` | one row per config |
| `results/requests.csv` | one row per request |
| `results/state.json`, `estimate.json` | batch ids and times; the pre-submit estimate |
| `results/raw/` | full API responses (not in git) |

### Checks

| Script | What it checks |
|---|---|
| `checks/offline_dryrun.py` | no API calls: builds all 120 batch requests and checks them; runs synthetic responses (with a refusal, a truncation, an error and a missing thinking count) through parsing, the report and the totals check |
| `checks/verify_totals.py` | recomputes token and cost totals per config from the raw API `usage` blocks and compares them with the report; also row counts, duplicate ids, the item list and batch counts. `probe_report.py` runs it and writes the verdict into the summary |

### Limits

20 short single-turn prompts per config can show a large gap between the models, not a small
one, and say nothing about long agent or coding sessions. One run per config, no repeats.
