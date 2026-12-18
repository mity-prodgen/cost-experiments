# Experiment 4: does prompt caching stack with the batch discount?

Part of [AI cost experiments](../../README.md). Run the commands from the repo's main folder, after the [setup](../../README.md#setup).

**Post:** [Batch plus prompt caching](https://mitys.substack.com/p/does-prompt-caching-stack-with-batch).

Code and outputs live in [`experiments/caching/`](./). It reuses the root
provider clients (batch submit, poll and fetch), `prices.yaml` (now with cache rates, and
Gemini's 2027 rates next to its promotional ones) and the verify-totals approach of the
earlier experiments.

- **Workload:** the same 1,000 tickets and models as the first run, each request preceded by
  a ~5,000-token labeling guide with 46 worked examples
  ([`data/guidelines.md`](data/guidelines.md)). Measured prefix: 5,651
  tokens on Haiku, ~5,160 on `gpt-5.4-mini`, ~5,450 on Gemini. Haiku 4.5 and Gemini 3.8 Flash
  need at least 4,096 to cache; OpenAI publishes no minimum for this model, so the run
  checked that the sync sample got cached tokens.
- **Isolation:** every prompt starts with an 8-character reference code. Controls get a
  different code per request, so no prefix can match; every other arm shares one code within
  the arm but not across arms or runs. Token counts are the same in every arm.
- **Arms**, 1,000 requests each, all through the batch API:

| Provider | Control (no cache) | Cached | Pre-warmed |
|---|---|---|---|
| Anthropic | `control` | `cache-5m`, `cache-1h` (`cache_control` TTL) | `prewarm-1h`: one sync request writes the cache just before the batch |
| OpenAI | `control` | `cache` (automatic, with `prompt_cache_key`) | `prewarm` |
| Gemini | `control` | `implicit`; `explicit` (`cached_content`) planned | — |

Plus 20 sequential sync requests per provider with the prefix cached, as a standard-price
baseline.

## Results (run of 2026-12-10 UTC)

Nine of the ten batches ran; every request succeeded. Costs are **computed from
provider-reported usage** at list batch prices; the billing check below compares them with
the dashboards. Full tables, batch ids and times are in
[`experiments/caching/results/summary.md`](results/summary.md).

| Provider | Arm | Requests reading from cache | Prefix tokens from cache | Batch cost | vs standard, no cache |
|---|---|---|---|---|---|
| Anthropic | control | 0 / 1,000 | 0% | $2.85 | 50.0% off |
| Anthropic | cache-5m | 999 / 1,000 | 99.9% | $0.31 | 94.6% off |
| Anthropic | cache-1h | 999 / 1,000 | 99.9% | $0.31 | 94.5% off |
| Anthropic | prewarm-1h | 999 / 1,000 | 99.9% | $0.32 | 94.3% off |
| OpenAI | control | 0 / 1,000 | 0% | $1.95 | 50.0% off |
| OpenAI | cache | 997 / 1,000 | 94.9% | $0.30 | 92.3% off |
| OpenAI | prewarm | 997 / 1,000 | 94.9% | $0.30 | 92.2% off |
| Gemini | control | 0 / 1,000 | 0% | $2.15 | 50.0% off |
| Gemini | implicit | 133 / 1,000 | 8.4% | $2.02 | 53.5% off |

Pre-warmed arms include their warm-up request. Gemini is at the promotional rate with cache
reads at the Batch-tab rate, which is what Google billed; the summary also shows it at 2027
rates and at the standard cache rate, because Google's batch page and pricing page disagree
on which applies.

- **Anthropic and OpenAI: the cache discount does show up on top of batch** in usage. Cached
  arms paid 85-89% less for input than their controls. Anthropic hit 999 of 1,000, above the
  "30 to 98 percent" its batch docs quote. Anthropic's docs say the discounts combine; OpenAI's
  only imply it through a batch cached-input price.
- **Gemini: only marginally.** Implicit caching hit 133 of 1,000 requests, and each hit covered
  only about 3,400 of ~5,450 prefix tokens, so input cost fell 7%. The same happened at
  standard price (2 of 20 sync requests hit). The hits that did happen were billed at the
  batch cache rate, so the discounts do stack; they just applied to few tokens.
- **Gemini explicit caching could not be tested.** Creating the cache for `gemini-3.8-flash`
  returned `404 Not Found` every time (during the run, in a separate probe, and on two retries
  two hours later), although the API lists the
  model as supporting it. `checks/gemini_cache_probe.py` retries it.
- **Pre-warming made no difference.** In every cached Anthropic arm exactly one batch request
  wrote the cache, including the pre-warmed one, which suggests batch requests don't see a
  cache written by a sync call. One run per arm.
- **5-minute and 1-hour caches tied,** because every batch finished in 2-4 minutes.
- **Accuracy** was 98.1-99.1% in every arm, against 94.4-98.1% in the first run without the guide.
- **Spend:** $10.51 in batches plus $0.13 for the sync samples and pre-warm requests, about
  $10.64 (computed from usage). The same nine batches at Gemini's 2027 rates: $14.68.

**Billing check** (dashboard figures in
[`results/billing.yaml`](results/billing.yaml)):

| Provider | Billed | Computed from usage | Dashboard tokens vs our usage | Verdict |
|---|---|---|---|---|
| Anthropic | $3.81 | $3.81 | every token type matches | cache rate billed on top of batch |
| OpenAI | $1.66 | $2.57 | every request and token matches | cache rate billed on top of batch; the gap is 481 requests in the free "Data sharing incentive tier" |
| Gemini | $4.25 | $4.25 | every SKU matches | cache rate billed on top of batch, at the Batch-tab rate |

- **Anthropic:** without the batch discount on cache reads the day would have cost about
  $4.66; without any cache discount, about $11.43.
- **OpenAI:** 481 of 3,021 requests (2.49M input tokens, just under the free daily
  allowance for mini models) ran in the incentive tier; counting those as free gives
  $1.63-1.66. Without the cache discount the bill would have been about $5.00 even with the
  allowance. No dashboard view splits cached from uncached input, so the exact cached rate
  isn't visible.
- **Gemini:** batch input ($3.93) and output ($0.22) were billed at batch rates, not the
  $8.34 standard rates would give, so the responses' `SERVICE_TIER_STANDARD` label is just a
  label. The 455,105 batch cache reads have their own "batch caching" SKU, billed $0.02: the
  Batch-tab rate ($0.017), not the standard cache rate ($0.034). The batch charges posted
  about a day after the sync sample's.

## Verification

`checks/verify_totals.py` re-reads every raw batch file, takes tokens from each provider's
own usage block (not the harness's parsed fields), prices them from `prices.yaml` and
compares with `results.csv`. It also checks each arm holds the 1,000 ticket ids once, controls
have no cache reads, Anthropic's cache writes used the TTL the arm asked for, and batch ids are
distinct. It passes. `checks/offline_dryrun.py` builds every request with the network stubbed
out and runs synthetic responses through the whole pipeline; it was run before submitting.

## Rerun

```bash
.venv/bin/python experiments/caching/run.py estimate          # offline estimate, no API calls
.venv/bin/python experiments/caching/run.py go --budget 45    # sync samples, prefix checks, estimate, ask, submit all
.venv/bin/python experiments/caching/run.py poll              # wait, download, delete the Gemini cache, write the report
.venv/bin/python experiments/caching/run.py report            # rebuild summary.md offline
.venv/bin/python experiments/caching/checks/verify_totals.py  # recompute totals from raw JSONL
```

`go` refuses if the worst case is over `--budget` (default $30); `--yes` skips its question.
It skips batches already in `results/state.json`, so rerunning it after a failure submits only
what is missing. `go` and `poll` can run at the same time: both merge with the state file
before saving. Delete `experiments/caching/results/` to start over (a new run gets a new
reference-code salt, so it can't hit an old run's cache).

## Output (`experiments/caching/results/`)

| File | Contents |
|---|---|
| `summary.md` | findings, per-arm hit rates, tokens and costs, Gemini four ways, sync baseline, batch ids and times, billed amounts vs dashboards, and the doc lines quoted |
| `billing.yaml` | figures copied by hand from each provider's billing dashboard; `summary.md` compares them with usage |
| `results.csv` | one row per arm, for charting and for `verify_totals.py` |
| `raw/<provider>/<arm>_batch.jsonl` | one line per request: reply, label, token split (uncached, cache read, cache write by TTL, output) and the raw provider response. **Not in git** (about 10 MB) |
| `raw/<provider>/sync.jsonl`, `<arm>_prewarm.jsonl` | the sync sample and the warm-up requests, same format |
| `state.json` | run salt, batch ids, provider submit and end times, final counts, pre-warm times |
| `estimate.json` | the pre-submission estimate from the sync samples |
