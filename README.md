# AI cost experiments

A series of experiments that test claims about AI costs with real API runs.

This repo was renamed from `batch-processing-test`.

| Experiment | Question tested | Folder | Post |
|---|---|---|---|
| Batch | What does a workload cost through the batch APIs versus standard calls? | repo root (`run.py`, [`results/`](results/)) | _link to come_ |
| Thinking | Does more thinking buy accuracy? | [`experiments/thinking/`](experiments/thinking/) | _link to come_ |
| Cost per right answer | Is the cheapest model per token also the cheapest per correct answer? | [`experiments/thinking/`](experiments/thinking/) (same runs) | _link to come_ |
| Fable vs Opus token use | Does Fable 5.2 spend more tokens than Opus 5.5? | [`experiments/fable-probe/`](experiments/fable-probe/) | _link to come_ |
| Caching | Does prompt caching stack with the batch discount? | [`experiments/caching/`](experiments/caching/) | _link to come_ |
| Routing | What do mistakes cost when a router picks the model and effort level? | [`experiments/routing/`](experiments/routing/) | _link to come_ |

## Experiment 1: what does the batch API save?

Sends the same 1,000 short support-ticket classification prompts through the batch
APIs of Anthropic, OpenAI and Google Gemini, runs 20 of them synchronously for
comparison, and reports what the workload cost at batch prices versus standard prices.

| Provider | Model (set in `prices.yaml`) | Batch mechanism |
|---|---|---|
| Anthropic | `claude-haiku-4-5` | Message Batches API |
| OpenAI | `gpt-5.4-mini` | Batch API, JSONL file upload, `/v1/chat/completions` |
| Gemini | `gemini-3.8-flash` | Batch Mode, inline requests |

### Results (run of 2026-11-11)

1,000 requests per provider, one run each. Full tables and the prices used are in
[`results/summary.md`](results/summary.md); raw per-request data is alongside it.

| Provider (model) | Requests (ok / total) | Tokens (in / out) | Sync cost | Batch cost | $ saved | % saved | Batch turnaround |
|---|---|---|---|---|---|---|---|
| Anthropic (`claude-haiku-4-5`) | 1,000 / 1,000 | 71,906 / 4,000 | $0.0919 | $0.0460 | $0.0460 | 50.0% | 3m 03s |
| OpenAI (`gpt-5.4-mini`) | 1,000 / 1,000 | 71,162 / 4,018 | $0.0715 | $0.0357 | $0.0357 | 50.0% | 3m 39s |
| Gemini (`gemini-3.8-flash`) | 1,000 / 1,000 | 65,980 / 40,247 | $0.2004 | $0.1002 | $0.1002 | 50.0% | 2m 50s |

| Provider | Failed / expired | Sync latency (median / max, 20 requests) | Sync vs batch label agreement | Cost per 1M requests (sync → batch) |
|---|---|---|---|---|
| Anthropic | 0 | 0.52s / 0.70s | 19 / 20 | $92 → $46 |
| OpenAI | 0 | 0.89s / 2.31s | 19 / 20 | $71 → $36 |
| Gemini | 0 | 1.65s / 3.68s | 20 / 20 | $200 → $100 |

Notes on this run:

- The 50% saving is each provider's published batch discount applied to the measured
  token counts. The measured parts are tokens, absolute cost, turnaround and failures.
- Turnaround is a single run per provider, and not simultaneous: OpenAI and Gemini
  were submitted around 21:44 UTC on 2026-11-11, Anthropic around 04:21 UTC on
  2026-11-12. All three providers allow up to 24 hours.
- 39,265 of Gemini's 40,247 output tokens are thinking tokens, which is why it costs
  more than twice the others. Its price is the promotional rate valid through
  2026-12-31.
- Total spend was about $0.19 at list prices, including the three sync samples.

### Setup

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

API keys are read from environment variables and never written to disk:

```bash
export ANTHROPIC_API_KEY=...
export OPENAI_API_KEY=...
export GEMINI_API_KEY=...      # GOOGLE_API_KEY also works
```

A provider without a key is skipped, so you can run them one at a time.
Gemini batch needs a paid-tier key.

### Run

```bash
.venv/bin/python run.py --dry-run     # cost estimates only, no API calls
.venv/bin/python run.py               # the real thing
```

For each provider the script prints an estimated cost and a worst-case cost, then
asks before spending anything. On `y` it runs the 20 sync requests, then submits the
batch. Once all batches are submitted it polls every 30 seconds until they end,
downloads the results and writes the report.

Batches can take minutes to hours (all three providers allow up to 24h). You can
Ctrl-C while it polls: batch ids are stored in `results/state.json`, and running
`python run.py` again resumes polling rather than resubmitting.

Useful flags:

| Flag | Meaning |
|---|---|
| `--providers anthropic,openai` | run a subset |
| `--fresh` | ignore saved state and submit new batches (spends again) |
| `--max-spend 5` | skip a provider if the run's worst-case spend would exceed this |
| `--n 1000`, `--sync-n 20` | workload size |
| `--poll-interval 30` | seconds between status checks |

To rerun from scratch, delete `results/` (or pass `--fresh`).

### Output

| File | Contents |
|---|---|
| `results/summary.md` | the comparison table, a detail table, and the prices used |
| `results/<provider>_batch.jsonl` | one line per batch request: status, output, parsed label, token counts, and the provider's raw response under `raw` |
| `results/<provider>_sync.jsonl` | same for the sync sample, plus `latency_s` |
| `results/state.json` | batch ids, submission and completion timestamps, final request counts |
| `data/tickets.jsonl` | the generated dataset (`id`, `text`, `label`) |

### How costs are computed

Token counts come from each provider's own usage fields on every successful batch
result. They are multiplied by the list prices in [`prices.yaml`](prices.yaml):
once at the standard rate (what the workload would have cost synchronously) and
once at the batch rate. Edit `prices.yaml` and run `python report.py` to recompute
without calling any API.

Things to know before quoting the numbers:

- All three providers publish a flat 50% batch discount, so "% saved" will be 50%
  by construction. The measured results are token counts, absolute cost per
  provider, turnaround time, and failed/expired requests.
- Billed output includes reasoning tokens. OpenAI runs with `reasoning_effort: none`.
  Gemini runs at `thinking_level: LOW`, the lowest level Google documents for
  `gemini-3.8-flash` (the docs list low, medium and high, with no off setting), and
  its output count is mostly thinking tokens; the detail table shows how many.
  `gemini_thinking_probe.py` tests lower settings on 20 tickets
  (`results/gemini_thinking_probe.json`): `MINIMAL` is rejected with a 400, and
  `thinking_budget: 0` is accepted but the model still thinks (about 38 billed
  output tokens per request versus 43 at LOW). The model default (medium) used
  about 198 per request.
- Gemini's price is a promotional rate valid through 2026-12-31 (see `prices.yaml`).
- Prices were last checked on 2026-11-11. Re-check the source URLs before publishing.
- Sampling is left at each provider's default (current models and SDKs reject or
  discourage setting temperature), so sync-vs-batch label agreement is a spot
  check, not a determinism test.

### Dataset

`dataset.py` generates 1,000 unique synthetic tickets from templates with a fixed
seed (42) across five categories: billing, technical, account, shipping, general.
The prompt is identical for every provider: a one-sentence system instruction plus
`Ticket: <text>`; the model replies with the category name.

## Layout

```
experiments/thinking/   experiment 2 (see below): run.py, configs.py, tasks.py, analyze.py, *_dataset.py, checks/
experiments/fable-probe/ experiment 3 (see below): v1 pilot (probe.py) and v2 (v2/probe2.py, PLAN.md, checks/)
experiments/caching/    experiment 4 (see below): run.py, arms.py, costing.py, summarize.py, data/guidelines.md, checks/
experiments/routing/    experiment 5 (see below): answers.py, analysis.py, routers.py, outputs.py, key_review.py, prompts/, tests/
run.py         orchestration: estimate, confirm, sync sample, submit, poll, save
providers.py   the three provider clients and the shared prompt
report.py      summary.md from recorded results + prices.yaml
dataset.py     synthetic ticket generator
prices.yaml    models and per-token prices (and cache rates), with sources
```

## Experiment 2: does more thinking buy accuracy?

Code and outputs live in [`experiments/thinking/`](experiments/thinking/); the original
experiment above is untouched (the new code subclasses its provider clients and reuses
its batch submit/poll/fetch, `prices.yaml` and cost helpers).

Seven configs, each run on four tasks through the batch APIs:

| Config | Model | Setting |
|---|---|---|
| `gemini-low` / `gemini-medium` / `gemini-high` | `gemini-3.8-flash` | `thinking_config.thinking_level` LOW / MEDIUM / HIGH |
| `haiku-off` / `haiku-think4k` | `claude-haiku-4-5` | no `thinking` / `thinking: {type: enabled, budget_tokens: 4000}` |
| `gpt-low` / `gpt-high` | `gpt-5.4-mini` | `reasoning_effort` low / high |

- **easy**: the same 1,000 tickets, prompt and labels as the first run.
- **hard**: 200 templated "intuitive trap" questions in ten families (bat-and-ball,
  lily-pad doubling, machines/widgets, successive percentages, round-trip average speed,
  snail in a well, fenceposts/pills, potato drying, age gaps, log cutting), generated by
  `experiments/thinking/hard_dataset.py` (seed 7) with answers and the tempting wrong
  answer computed in code. The famous textbook numbers are excluded. The model must reply
  with only `ANSWER: <number>`. Models don't always comply (in the sync sample Haiku wrote
  out its working in about half its replies, with or without thinking), so the report
  shows each config's visible-working rate and its accuracy on answer-only replies.
  `haiku-off` therefore means "no extended thinking", not "no reasoning".
- **harder**: 100 multi-step trap questions in ten families (base-rate probability,
  three chained percentage changes, taps and a drain, a delayed second train, three
  overlapping sets, clock-hand angles, river current, worst-case sock draws, handshakes
  with exclusions, required second-half speed), generated by
  `experiments/thinking/harder_dataset.py` (seed 11), same answer format and grading.
  Added because in the sync sample every config except `haiku-off` scored 20/20 on `hard`.
- **compute**: 100 questions that need long exact computation rather than insight, in ten
  families (integers with a given digit sum, divisibility counts, a 16-20 step running
  total, days between dates, last three digits of a power, Collatz step counts, lattice
  paths around a blocked point, coin-change counts, digit sums of large powers, recurrence
  terms), generated by `experiments/thinking/compute_dataset.py` (seed 13) with answers by
  brute force. No trap answer, so no trap rate. Added because every config also scored
  20/20 on `harder` in the sync sample.

### Results (run of 2026-11-19 UTC)

All 28 batches (7 configs x 4 tasks, 9,800 requests) were submitted within about a minute
of each other, around 04:26 UTC on 2026-11-19. One run each. Every request succeeded and
none hit its output cap. Full tables are in
[`experiments/thinking/results/summary.md`](experiments/thinking/results/summary.md).

| Config | easy (1,000) | hard (200) | harder (100) | compute (100) | Thinking tok / req on compute | Batch cost, all 4 tasks |
|---|---|---|---|---|---|---|
| `gemini-low` | 94.6% | 100% | 100% | 96% | 768 | $0.33 |
| `gemini-medium` | 94.3% | 100% | 100% | 99% | 1,513 | $0.75 |
| `gemini-high` | 94.7% | 100% | 100% | 100% | 3,643 | $1.44 |
| `haiku-off` | 94.8% | 92.5% | 98% | 75% | 0 | $0.38 |
| `haiku-think4k` | 93.8% | 100% | 100% | 84% | 1,466 | $1.25 |
| `gpt-low` | 96.8% | 99% | 100% | 87% | 441 | $0.22 |
| `gpt-high` | 96.1% | 100% | 100% | 95% | 1,210 | $0.49 |

Extra cost per extra correct answer on `compute`, at batch prices:

| Step | Accuracy | Wrong→right / right→wrong | $ per extra correct |
|---|---|---|---|
| `gpt-low` → `gpt-high` | 87% → 95% | +12 / −4 | $0.022 |
| `haiku-off` → `haiku-think4k` | 75% → 84% | +15 / −6 | $0.033 |
| `gemini-low` → `gemini-medium` | 96% → 99% | +3 / −0 | $0.047 |
| `gemini-medium` → `gemini-high` | 99% → 100% | +1 / −0 | $0.40 |

What the run shows:

- **Classification (easy): more thinking buys nothing.** Accuracy stays at 94-97% while
  thinking settings cost 2-8x more. The net change is negative for Haiku (−10 tickets) and
  GPT (−7), and the flipped tickets are mostly ones that could reasonably go either way.
- **Trap questions (hard, harder): at ceiling.** Every config with any hidden reasoning
  scored 99-100%. Only `haiku-off` dropped items, and it wrote out its working on 68% of
  hard and all harder replies anyway; turning thinking on fixed hard for $0.009 per extra
  correct answer. Neither the textbook traps nor the multi-step variants catch these models.
- **Long exact computation (compute): thinking pays, and cheaply.** Every model gains, at
  2-5 cents per extra correct answer, until accuracy nears 100%, where the next point
  costs about eight times more (Gemini medium → high). `gemini-medium` was the best value: 99% at
  $2.91 per 1,000 correct answers, against $2.96 for `gpt-high` at 95%.
- **Thinking is very uneven per item.** `gemini-high` used a median of about 2,000 thinking
  tokens on compute but up to 35,290 on one item (above its old 32,768 output cap, which was
  raised to the model's 65,536 limit before submitting).
- **Turnaround** was 1-6 minutes per batch, except `gemini-medium`/easy at 21m 49s.
- **Spend:** $4.86 in batches plus $1.31 for the sync samples, about $6.17 in total.

The tasks were extended twice during the run (`harder`, then `compute`) because the
20-item sync samples showed the earlier sets at ceiling; the hard sets were kept so the
report shows where thinking stops mattering as well as where it starts.

### Verification

Before reporting, the numbers were checked three ways, all confirmed with no corrections:
token and cost totals recomputed from the raw provider usage fields; each config x task
holding exactly its dataset's items once, with sync samples kept out; and 20 random graded
replies per task read by eye. Scripts in
[`experiments/thinking/checks/`](experiments/thinking/checks/) repeat these and other
checks without calling any API:

| Script | Checks |
|---|---|
| `check_harder_keys.py`, `check_compute_keys.py` | re-solve every answer key a different way from its generator |
| `verify_totals.py` | recompute totals from `results/raw/`, compare with `results.csv`, check ids and batch ids |
| `offline_payloads.py` | build every batch request with network calls stubbed; check counts, prompts, settings, caps |
| `offline_parse.py` | push fake OpenAI/Gemini thinking responses through parsing, grading and truncation detection |

### Rerun

```bash
.venv/bin/python experiments/thinking/hard_dataset.py --show 10   # look at sample items + keys
.venv/bin/python experiments/thinking/harder_dataset.py --show 10 # same for the harder tier
.venv/bin/python experiments/thinking/compute_dataset.py --show 10 # and the compute tier
.venv/bin/python experiments/thinking/run.py sample               # 20 sync requests per config x task + cost estimate
.venv/bin/python experiments/thinking/run.py estimate             # reprint the full estimate from saved samples (no API calls)
.venv/bin/python experiments/thinking/run.py submit               # prints the estimate, asks, refuses over --budget 25
.venv/bin/python experiments/thinking/run.py poll                 # waits, downloads, writes the report
.venv/bin/python experiments/thinking/run.py report               # rebuild the report offline
```

`--configs gemini-low,gpt-high` and `--tasks harder,compute` restrict any command. Batch ids are
kept in `experiments/thinking/results/state.json`, so `poll` can be interrupted and
rerun; `submit` skips pairs already submitted unless `--fresh`. Delete
`experiments/thinking/results/` to start over. `hard_dataset.py` without flags
regenerates `experiments/thinking/data/hard.jsonl` (likewise `harder_dataset.py` and `compute_dataset.py`).

### Output (`experiments/thinking/results/`)

| File | Contents |
|---|---|
| `summary.md` | main table (accuracy, trap rate, visible-working rate and answer-only accuracy, thinking spread, cost, $ per 1k correct, turnaround, truncation) and low→high flips with marginal cost per extra correct answer |
| `details.md` | self-checks, accuracy by family for each numeric task, top-10 thinking items, sync latency, batch ids |
| `results.csv` | one row per config x task, for charting |
| `spot_check.md` | 20 random graded replies per task to read by eye |
| `raw/<config>/<task>_{batch,sync}.jsonl` | one line per request: reply, parsed answer, key, grade, token split, truncation flag, raw provider response. **Not in git** (about 20 MB); it is recreated by rerunning the experiment, and `report` and `checks/verify_totals.py` need it |
| `estimate.json` | the pre-submission estimate from the sync samples |
| `state.json` | batch ids, submission and completion timestamps, final status per config x task |

## Experiment 3: does Fable 5.2 spend more tokens than Opus 5.5?

Code and outputs live in [`experiments/fable-probe/`](experiments/fable-probe/). It reuses
experiment 2's batch harness and the root `prices.yaml`.

- **v1** ([README](experiments/fable-probe/README.md)): a 20-prompt pilot at three effort
  levels. Every setting got every prompt right, so it couldn't separate the models.
- **v2** ([README](experiments/fable-probe/v2/README.md), [PLAN.md](experiments/fable-probe/v2/PLAN.md)):
  - Models: `claude-fable-5-2` and `claude-opus-5-5` at `output_config.effort` low, medium,
    high and xhigh.
  - Prompts: 45 (30 reasoning problems with keys checked two ways, 15 Python tasks graded by
    hidden tests), each run 3 times.
  - 1,080 batch requests in all.
  - The design and the rule for reading the results were fixed before the run.

### Results (v2, run of 2026-12-02)

Fable ÷ Opus output tokens per prompt (thinking included): the geometric mean of per-prompt
ratios, with a 95% bootstrap interval. Full tables are in
[`experiments/fable-probe/v2/results/summary.md`](experiments/fable-probe/v2/results/summary.md).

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
  The scripts are in [`experiments/fable-probe/v2/checks/`](experiments/fable-probe/v2/checks/).

## Experiment 4: does prompt caching stack with the batch discount?

Code and outputs live in [`experiments/caching/`](experiments/caching/). It reuses the root
provider clients (batch submit, poll and fetch), `prices.yaml` (now with cache rates, and
Gemini's 2027 rates next to its promotional ones) and the verify-totals approach of the
earlier experiments.

- **Workload:** the same 1,000 tickets and models as the first run, each request preceded by
  a ~5,000-token labeling guide with 46 worked examples
  ([`data/guidelines.md`](experiments/caching/data/guidelines.md)). Measured prefix: 5,651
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

### Results (run of 2026-12-10 UTC)

Nine of the ten batches ran; every request succeeded. Costs are **computed from
provider-reported usage** at list batch prices; the billing check below compares them with
the dashboards. Full tables, batch ids and times are in
[`experiments/caching/results/summary.md`](experiments/caching/results/summary.md).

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
[`results/billing.yaml`](experiments/caching/results/billing.yaml)):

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

### Verification

`checks/verify_totals.py` re-reads every raw batch file, takes tokens from each provider's
own usage block (not the harness's parsed fields), prices them from `prices.yaml` and
compares with `results.csv`. It also checks each arm holds the 1,000 ticket ids once, controls
have no cache reads, Anthropic's cache writes used the TTL the arm asked for, and batch ids are
distinct. It passes. `checks/offline_dryrun.py` builds every request with the network stubbed
out and runs synthetic responses through the whole pipeline; it was run before submitting.

### Rerun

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

### Output (`experiments/caching/results/`)

| File | Contents |
|---|---|
| `summary.md` | findings, per-arm hit rates, tokens and costs, Gemini four ways, sync baseline, batch ids and times, billed amounts vs dashboards, and the doc lines quoted |
| `billing.yaml` | figures copied by hand from each provider's billing dashboard; `summary.md` compares them with usage |
| `results.csv` | one row per arm, for charting and for `verify_totals.py` |
| `raw/<provider>/<arm>_batch.jsonl` | one line per request: reply, label, token split (uncached, cache read, cache write by TTL, output) and the raw provider response. **Not in git** (about 10 MB) |
| `raw/<provider>/sync.jsonl`, `<arm>_prewarm.jsonl` | the sync sample and the warm-up requests, same format |
| `state.json` | run salt, batch ids, provider submit and end times, final counts, pre-warm times |
| `estimate.json` | the pre-submission estimate from the sync samples |

## Experiment 5: what do a router's mistakes cost?

Everything is in [`experiments/routing/`](experiments/routing/), with its own
[README](experiments/routing/README.md) for the method and rerun commands. A router sends easy
questions to a cheap model and hard ones to an expensive one. This experiment puts a price on the
times it gets that wrong.

1,900 questions (the 1,000 tickets, 400 calculations and 500 from MMLU-Pro) went to Haiku 5.5 at
medium effort and Opus 5.5 at low and high effort. Two routers, both Haiku, were then applied to the
saved answers, so this was not a live system. Router A rates the question's difficulty. Router B
rates its confidence in Haiku's answer. Half of the questions chose the thresholds.

### Results (run of 2026-12-16 and 17 UTC)

Total loss is API cost at standard prices plus an assumed $0.10 per wrong answer, on the 950
questions in the other half. Both routers fall back to Opus low. Full tables are in
[`experiments/routing/results/summary.md`](experiments/routing/results/summary.md).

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

## License

MIT. See [LICENSE](LICENSE).
