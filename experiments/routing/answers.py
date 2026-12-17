"""Generate model answers for the routing experiment.

    python experiments/routing/answers.py estimate        # offline: request counts and worst-case cost
    python experiments/routing/answers.py go --budget 6   # 5-item test batch, then the full batch
    python experiments/routing/answers.py report          # offline: rebuild the miss count
    python experiments/routing/answers.py calibrate --budget 3   # 240 long-calculation questions
    python experiments/routing/answers.py mmlu --budget 5        # 500 MMLU-Pro questions
    python experiments/routing/answers.py opus-sample --budget 12   # 40 questions, low and high
    python experiments/routing/answers.py opus-full --budget 30     # the other 1,860 of the 1,900

Router menu: CHEAP = Haiku 5.5 at medium (its default), STRONG_LOW and STRONG_HIGH = Opus 5.5 at
low and high. experiments/thinking has no answers from either model, so they are generated here,
on the same items and prompts and with the same grader (imported from
experiments/thinking/tasks.py). Haiku goes first because the experiment needs items it gets
wrong; Opus is only worth paying for if there are enough of them. There weren't (about five real
mistakes in 1,400), so `calibrate` runs Haiku on long_dataset.py's three difficulty levels to
find the one it gets about half right. None was: nearly all its misses there were empty or cut-off
replies, not wrong answers. `mmlu` tries a random sample of public multiple-choice questions, and
77 of 500 came back with a wrong letter. `opus-sample` then asks whether Opus fixes such misses
and what it costs. `opus-full` answers the rest of the item set (the 1,400 thinking items plus the
500 MMLU-Pro questions) with the same settings, in groups small enough that even a group's worst
case fits under the cap; the sample's answers are kept.

--budget is a hard cap, at most TOTAL_CAP ($30 for the whole routing experiment). It covers all
spend recorded in results/state.json. A batch is submitted only if money already spent, plus the
worst case (every request hitting max_tokens) of anything in flight and of the new batch, fits.
Both runs can be interrupted and rerun: batch ids are in results/state.json.
"""
import argparse
import json
import random
import sys
import time
from pathlib import Path

sys.dont_write_bytecode = True      # leave nothing behind in experiments/thinking
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
THINKING = ROOT / "experiments" / "thinking"
for p in (ROOT / "experiments" / "fable-probe" / "v2", THINKING, ROOT):
    sys.path.insert(0, str(p))

import anthropic  # noqa: E402

from probe2 import V2Provider, message_of, read_jsonl, write_jsonl  # noqa: E402
from providers import iso, now, record  # noqa: E402
from report import cost  # noqa: E402
from tasks import HARD_SYSTEM, TASKS, grade, load, truncated  # noqa: E402

import long_dataset  # noqa: E402
import mmlu  # noqa: E402

RAW = HERE / "raw"
STATE = HERE / "results" / "state.json"
PRICES = json.loads((HERE / "prices.json").read_text())["models"]

# `medium` is Haiku 5.5's default effort; it is sent explicitly so the run can't drift.
CONFIGS = {
    "cheap": dict(name="cheap", model="claude-haiku-5-5", effort="medium"),
    "strong_low": dict(name="strong_low", model="claude-opus-5-5", effort="low"),
    "strong_high": dict(name="strong_high", model="claude-opus-5-5", effort="high"),
}
MAX_TOKENS = {"easy": 8_000, "hard": 32_000, "harder": 32_000, "compute": 32_000, "long": 32_000, "mmlu": 32_000}
OPUS_MAX_TOKENS = {"easy": 2_000}       # every other task gets OPUS_MAX_DEFAULT
OPUS_MAX_DEFAULT = 16_000
SAMPLE_SEED = 104
TEST_IDS = ("easy__t-0001", "easy__t-0002", "hard__h-001", "harder__x-001", "compute__c-001")
STORED_CONFIGS = ("haiku-off", "haiku-think4k", "gemini-low", "gemini-medium", "gemini-high",
                  "gpt-low", "gpt-high")
TOTAL_CAP = 30.0    # USD, all new API spend in the routing experiment; --budget can only lower it
MIN_MISSES = 60     # below this, TUNE and TEST would each get fewer than about 30 misses


class Provider(V2Provider):
    """V2Provider (effort only, no `thinking` field) with a per-item output cap. Submits are
    never retried automatically, because a retry after a lost reply could start a second batch."""

    def _params(self, item) -> dict:
        return {**super()._params(item), "max_tokens": item["max_tokens"]}

    def submit(self, items) -> dict:
        batch = self.client.with_options(max_retries=0).messages.batches.create(
            requests=[{"custom_id": it["id"], "params": self._params(it)} for it in items])
        return {"batch_id": batch.id, "submitted_at": iso(batch.created_at)}


def all_items() -> list[dict]:
    """The 1,400 thinking items; ids are prefixed with the task so they are unique."""
    return [{**it, "id": f"{task}__{it['id']}", "task": task, "max_tokens": MAX_TOKENS[task]}
            for task in TASKS for it in load(task)]


def long_items(questions: list[dict]) -> list[dict]:
    """long_dataset questions as request items, with the same system prompt as the numeric tasks."""
    return [{"id": f"long__{q['id']}", "task": "long", "system": HARD_SYSTEM, "user": q["question"],
             "key": q["answer"], "family": q["family"], "level": q["level"],
             "max_tokens": MAX_TOKENS["long"]} for q in questions]


def mmlu_items() -> list[dict]:
    return [{"id": f"mmlu__{q['id']}", "task": "mmlu", "system": mmlu.SYSTEM,
             "user": mmlu.user_prompt(q), "key": q["answer"], "family": q["category"],
             "max_tokens": MAX_TOKENS["mmlu"]} for q in mmlu.load()]


def opus_cap(item: dict) -> dict:
    return {**item, "max_tokens": OPUS_MAX_TOKENS.get(item["task"], OPUS_MAX_DEFAULT)}


def opus_sample_items() -> list[dict]:
    """20 random questions (10 MMLU-Pro, 5 computation, 5 tickets) and 20 of Haiku's other MMLU-Pro
    misses, tagged `random` or `miss`. Nothing is dropped later because of what happens here."""
    rng = random.Random(SAMPLE_SEED)
    questions, base = mmlu_items(), all_items()
    drawn = (rng.sample(questions, 10) + rng.sample([i for i in base if i["task"] != "easy"], 5)
             + rng.sample([i for i in base if i["task"] == "easy"], 5))
    used = {i["id"] for i in drawn}
    missed = {r["id"] for r in read_jsonl(raw_path("cheap", "mmlu", "batch")) if not r["correct"]}
    misses = rng.sample([i for i in questions if i["id"] in missed - used], 20)
    return [{**opus_cap(i), "group": group}
            for group, items in (("random", drawn), ("miss", misses)) for i in items]


def items_for(label: str) -> list[dict]:
    if label == "sample":
        return opus_sample_items()
    if label == "calibrate":
        return long_items(long_dataset.calibration())
    if label == "mmlu":
        return mmlu_items()
    items = all_items()
    return [it for it in items if it["id"] in TEST_IDS] if label == "test" else items


def grade_item(item: dict, text: str | None) -> dict:
    """The thinking experiment's grader, except for answer letters, which it doesn't handle."""
    return mmlu.grade(item, text) if item["task"] == "mmlu" else grade(item["task"], item, text)


# --------------------------------------------------------------------------- files and money
def raw_path(config: str, label: str, what: str) -> Path:
    return RAW / config / f"{label}_{what}.jsonl"


def state_key(config: str, label: str) -> str:
    return label if config == "cheap" else f"{config}/{label}"


def load_state() -> dict:
    return json.loads(STATE.read_text()) if STATE.exists() else {}


def save_state(state: dict) -> None:
    STATE.parent.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps(state, indent=2) + "\n")


def worst_case(model: str, items: list[dict]) -> float:
    """Batch cost if every request hit its cap. UTF-8 bytes + 200 is a safe ceiling on input tokens."""
    inp = sum(len((it["system"] + it["user"]).encode()) + 200 for it in items)
    return cost(inp, sum(it["max_tokens"] for it in items),
                PRICES[model]["batch"])


def row_cost(rows: list[dict], rate: str = "batch") -> float:
    return sum(cost(r["input_tokens"], r["output_tokens"], PRICES[r["model"]][rate]) for r in rows)


def committed(state: dict) -> float:
    """Actual cost of finished batches plus the worst case of unfinished ones."""
    return sum(row_cost(read_jsonl(raw_path(*split_key(key), "batch"))) if st["status"] == "done"
               else st["worst_case_usd"] for key, st in state.items())


def split_key(key: str) -> tuple[str, str]:
    config, _, label = key.rpartition("/")
    return config or "cheap", label


def batch_items(config: str, label: str) -> list[dict]:
    """The items of a batch. Groups of the full Opus run ("part-01", ...) are defined by the request
    file written when they were submitted."""
    if not label.startswith("part-"):
        return items_for(label)
    by_id = {it["id"]: opus_cap(it) for it in all_items() + mmlu_items()}
    return [by_id[q["custom_id"]] for q in read_jsonl(raw_path(config, label, "requests"))]


def answers_for(config: str) -> dict[str, dict]:
    """Every successful answer of one config on the 1,900-question item set, by item id. Requests that
    failed (an API error, not a wrong answer) are left out, so `opus-full` sends them again."""
    labels = ["full", "mmlu"] if config == "cheap" else \
        [label for c, label in map(split_key, load_state()) if c == config]
    rows = [r for label in labels for r in read_jsonl(raw_path(config, label, "batch"))
            if r["status"] == "succeeded"]
    out = {r["id"]: r for r in rows}
    assert len(out) == len(rows), f"{config}: an item was answered twice"
    return out


# --------------------------------------------------------------------------- submit and poll
def make(config: str) -> Provider:
    return Provider(CONFIGS[config]["model"], CONFIGS[config]["effort"])


def submit_batch(key: str, meta: dict, provider: Provider, items: list[dict], budget: float) -> None:
    """Submit one batch under the cap. `key` names it in state.json and under raw/."""
    state = load_state()
    worst, used = worst_case(provider.model, items), committed(state)
    if used + worst > budget:
        raise SystemExit(f"[{key}] not submitted: ${used:.4f} used + ${worst:.2f} worst case "
                         f"is over the ${budget:.2f} budget.")
    write_jsonl(raw_path(*split_key(key), "requests"),
                [{"custom_id": it["id"], "params": provider._params(it)} for it in items])
    # Recorded before the call: if the reply is lost, a rerun must not submit again blindly.
    state[key] = {**meta, "status": "submitting", "n": len(items), "worst_case_usd": worst,
                  "started_at": now()}
    save_state(state)
    try:
        sub = provider.submit(items)
    except anthropic.APIStatusError as e:
        if e.status_code < 500:         # definitely rejected, so nothing was started
            del state[key]
            save_state(state)
        raise SystemExit(f"[{key}] submit failed: HTTP {e.status_code}: {e.message}")
    state[key].update(status="submitted", **sub)
    save_state(state)
    print(f"[{key}] submitted {len(items)} requests as {sub['batch_id']}", flush=True)


def wait_batch(key: str, provider: Provider, interval: int, finish) -> None:
    """Poll a submitted batch, then save finish(rows, how it ended) as its results."""
    state = load_state()
    st = state[key]
    while True:
        try:
            status = provider.poll(st["batch_id"])
            if status["done"]:
                rows = provider.fetch(st["batch_id"], None)
                break
            print(f"[{time.strftime('%H:%M:%S')}] {key}: {status['counts']}", flush=True)
        except (anthropic.APIConnectionError, anthropic.RateLimitError,
                anthropic.InternalServerError) as e:
            print(f"[{time.strftime('%H:%M:%S')}] {key}: {type(e).__name__}, will retry")
        time.sleep(interval)
    rows = finish(rows, status["status"])
    write_jsonl(raw_path(*split_key(key), "batch"), rows)
    st.update(status="done", counts=status["counts"], completed_at=status["completed_at"],
              cost_usd=row_cost(rows))
    save_state(state)
    print(f"[{key}] {sum(r['status'] == 'succeeded' for r in rows)}/{len(rows)} succeeded, "
          f"${st['cost_usd']:.4f}", flush=True)


def submit(config: str, label: str, budget: float, items: list[dict] | None = None) -> None:
    submit_batch(state_key(config, label), CONFIGS[config], make(config), items or items_for(label), budget)


def wait(config: str, label: str, interval: int) -> None:
    wait_batch(state_key(config, label), make(config), interval,
               lambda rows, ended: enrich(rows, batch_items(config, label), CONFIGS[config], ended))


def enrich(rows: list[dict], items: list[dict], config: dict, ended: str = "ended") -> list[dict]:
    """One graded row per item, in item order; items without a result are kept as `missing`."""
    by_id = {r["id"]: r for r in rows}
    out = []
    for it in items:
        r = by_id.get(it["id"]) or record("anthropic", config["model"], "batch", it["id"], "missing",
                                          error=f"no result; batch {ended}")
        ok = r["status"] == "succeeded"
        r.pop("label", None)
        r.update(config=config["name"], effort=config["effort"], task=it["task"], group=it.get("group"),
                 expected=it["key"], family=it.get("family"), level=it.get("level"),
                 **(grade_item(it, r["output_text"]) if ok else
                    {"parsed": None, "correct": False, "fell_for_trap": None}),
                 stop_reason=message_of(r["raw"]).get("stop_reason") if ok else None,
                 truncated=ok and truncated("anthropic", r["raw"]),
                 thinking_tokens=r["reasoning_tokens"])
        out.append(r)
    return out


def problems(rows: list[dict]) -> list[str]:
    """Reasons the test batch shows the request settings don't work."""
    out = [f"{r['id']}: {r['status']} {str(r['error'])[:300]}" for r in rows
           if r["status"] != "succeeded"]
    return out + [f"{r['id']}: stop_reason {r['stop_reason']}, parsed {r['parsed']!r}" for r in rows
                  if r["status"] == "succeeded"
                  and (r["stop_reason"] != "end_turn" or r["parsed"] is None)]


# --------------------------------------------------------------------------- commands
def cmd_estimate(args) -> int:
    total = 0.0
    for config, label in getattr(args, "jobs", [("cheap", b) for b in ("test", "full", "calibrate", "mmlu")]
                                 + [("strong_low", "sample"), ("strong_high", "sample")]):
        items = items_for(label)
        total += worst_case(CONFIGS[config]["model"], items)
        print(f"{state_key(config, label):<19} {len(items):>5} requests, "
              f"worst case ${worst_case(CONFIGS[config]['model'], items):.2f}")
    print(f"Worst case ${total:.2f} at batch prices, if every request hit its output cap.")
    return 0


def check_ready(args) -> dict:
    """The saved state, or exit if the run can't safely start."""
    if args.budget > TOTAL_CAP:
        raise SystemExit(f"--budget ${args.budget:.2f} is over the experiment's ${TOTAL_CAP:.2f} cap.")
    if not Provider.api_key():
        raise SystemExit("ANTHROPIC_API_KEY is not set.")
    state = load_state()
    stuck = [key for key, st in state.items() if st["status"] == "submitting"]
    if stuck:
        raise SystemExit(f"The {stuck[0]} batch was being submitted when the last run stopped, so it may "
                         "exist. Look for it in the Anthropic Console, then either put its batch_id in "
                         f"{STATE} with status \"submitted\", or delete that entry to submit again.")
    return state


def run(args, jobs: list[tuple[str, str]]) -> bool:
    """Submit the (config, label) batches and wait for them; a test batch must pass before anything
    after it is submitted. False if the user declined or the test batch failed."""
    state = check_ready(args)
    todo = [job for job in jobs if state_key(*job) not in state]
    if todo:
        cmd_estimate(argparse.Namespace(jobs=todo))
        print(f"Already spent or in flight: ${committed(state):.4f}")
        if input(f"\nRun {' then '.join(state_key(*j) for j in todo)} (hard cap ${args.budget:.2f})? [y/N] "
                 ).strip().lower() not in ("y", "yes"):
            print("Nothing submitted.")
            return False
    for config, label in jobs:
        if state_key(config, label) not in load_state():
            submit(config, label, args.budget)
        if label != "test":
            continue
        if load_state()[state_key(config, label)]["status"] != "done":
            wait(config, label, args.poll_interval)
        bad = problems(read_jsonl(raw_path(config, "test", "batch")))
        if bad:
            print("The test batch found problems, so the full batch was not submitted:")
            print("\n".join(f"  {b}" for b in bad))
            return False
    for config, label in jobs:
        if load_state()[state_key(config, label)]["status"] != "done":
            wait(config, label, args.poll_interval)
    return True


def cmd_go(args) -> int:
    return cmd_report(args) if run(args, [("cheap", "test"), ("cheap", "full")]) else 1


def cmd_calibrate(args) -> int:
    if not run(args, [("cheap", "calibrate")]):
        return 1
    rows = read_jsonl(raw_path("cheap", "calibrate", "batch"))
    levels = sorted({r["level"] for r in rows})
    print("\nHaiku 5.5: right / asked, and mean output tokens, by difficulty level")
    for family in (*dict.fromkeys(r["family"] for r in rows), "all"):
        cells = []
        for lv in levels:
            rs = [r for r in rows if r["level"] == lv and family in (r["family"], "all")]
            cells.append(f"{sum(r['correct'] for r in rs):>3}/{len(rs):<3} "
                         f"{sum(r['output_tokens'] for r in rs) / len(rs):>7,.0f}")
        print(f"{family:<16} " + "   ".join(cells))
    print(f"cut off at the {MAX_TOKENS['long']:,}-token cap: {sum(r['truncated'] for r in rows)}, "
          f"failed: {sum(r['status'] != 'succeeded' for r in rows)}, "
          f"refused: {sum(r['stop_reason'] == 'refusal' for r in rows)}")
    print(f"Calibration: ${row_cost(rows):.4f}. All spend so far: ${committed(load_state()):.4f}")
    return 0


def cmd_mmlu(args) -> int:
    if not run(args, [("cheap", "mmlu")]):
        return 1
    rows = read_jsonl(raw_path("cheap", "mmlu", "batch"))
    print(f"\n{'subject':<18} {'asked':>5} {'right':>5} {'out/req':>8}")
    for family in (*sorted({r["family"] for r in rows}), "all"):
        rs = [r for r in rows if family in (r["family"], "all")]
        print(f"{family:<18} {len(rs):>5} {sum(r['correct'] for r in rs):>5} "
              f"{sum(r['output_tokens'] for r in rs) / len(rs):>8,.0f}")
    wrong = [r for r in rows if not r["correct"]]
    print(f"{len(wrong)} wrong: {sum(r['parsed'] is not None for r in wrong)} chose another letter, "
          f"{sum(r['truncated'] for r in wrong)} cut off, "
          f"{sum(r['stop_reason'] == 'refusal' for r in wrong)} refused, "
          f"{sum(r['status'] != 'succeeded' for r in wrong)} failed, "
          f"{sum(r['stop_reason'] == 'end_turn' and r['parsed'] is None for r in wrong)} gave no letter")
    print(f"MMLU-Pro: ${row_cost(rows):.4f}. All spend so far: ${committed(load_state()):.4f}")
    return 0


def cmd_opus_sample(args) -> int:
    strong = ("strong_low", "strong_high")
    if not run(args, [(config, "sample") for config in strong]):
        return 1
    print(f"\n{'':<12} {'misses fixed':>12} {'random right':>12} {'out/req':>8} {'cut off':>7} "
          f"{'refused':>7} {'failed':>6} {'cost':>8}")
    for config in strong:
        rows = read_jsonl(raw_path(config, "sample", "batch"))
        group = {g: [r["correct"] for r in rows if r["group"] == g] for g in ("miss", "random")}
        print(f"{config:<12} {sum(group['miss']):>9}/{len(group['miss'])} "
              f"{sum(group['random']):>9}/{len(group['random'])} "
              f"{sum(r['output_tokens'] for r in rows) / len(rows):>8,.0f} "
              f"{sum(r['truncated'] for r in rows):>7} "
              f"{sum(r['stop_reason'] == 'refusal' for r in rows):>7} "
              f"{sum(r['status'] != 'succeeded' for r in rows):>6} ${row_cost(rows):>7.4f}")
    print(f"All spend so far: ${committed(load_state()):.4f}")
    return 0


def next_group(config: str, items: list[dict], room: float) -> list[dict]:
    """As many items as fit, in order, if every one of them hits its output cap."""
    group, worst = [], 0.0
    for it in items:
        worst += worst_case(CONFIGS[config]["model"], [it])
        if worst > room:
            break
        group.append(it)
    return group


def cmd_opus_full(args) -> int:
    strong = ("strong_low", "strong_high")
    state = check_ready(args)
    if any(state.get(f"{c}/sample", {}).get("status") != "done" for c in strong):
        raise SystemExit("Run `opus-sample` first.")
    everything = [opus_cap(it) for it in all_items() + mmlu_items()]
    print(f"Opus at low and high effort on {len(everything):,} questions, less the ones already answered. "
          f"Spent or in flight: ${committed(state):.4f}")
    if input(f"Run it in groups (hard cap ${args.budget:.2f})? [y/N] ").strip().lower() not in ("y", "yes"):
        print("Nothing submitted.")
        return 1
    for config in strong:
        for label in [lb for c, lb in map(split_key, load_state()) if c == config]:
            if load_state()[state_key(config, label)]["status"] != "done":      # left by an earlier run
                wait(config, label, args.poll_interval)
        while True:
            done = answers_for(config)
            todo = [it for it in everything if it["id"] not in done]
            if not todo:
                break
            group = next_group(config, todo, args.budget - committed(load_state()))
            if not group:
                raise SystemExit(f"Stopped: the next {config} question could pass the ${args.budget:.2f} cap.")
            number = 1 + sum(lb.startswith("part-") for c, lb in map(split_key, load_state()) if c == config)
            submit(config, f"part-{number:02d}", args.budget, group)
            wait(config, f"part-{number:02d}", args.poll_interval)
            failed = [r for r in read_jsonl(raw_path(config, f"part-{number:02d}", "batch"))
                      if r["status"] != "succeeded"]
            if len(failed) == len(group):
                raise SystemExit(f"Stopped: every request in the group failed. First error: "
                                 f"{str(failed[0]['error'])[:300]}")
    return cmd_labels(args)


def label_of(cheap: bool, low: bool, high: bool) -> str:
    return "EASY" if cheap else "HARD" if low or high else "UNWINNABLE"


def cmd_labels(args) -> int:
    """Accuracy and cost of each config, and item labels, by source."""
    got = {c: answers_for(c) for c in CONFIGS}
    ids = list(got["cheap"])
    assert all(set(g) == set(ids) for g in got.values()), "configs cover different items"
    sources = {"tickets": ("easy",), "computation": ("hard", "harder", "compute"), "mmlu": ("mmlu",)}
    print(f"\n{'source':<12} {'items':>5} {'cheap':>6} {'low':>6} {'high':>6}   {'EASY':>5} {'HARD':>5} "
          f"{'UNWINNABLE':>10}")
    for source, tasks in {**sources, "all": sum(sources.values(), ())}.items():
        mine = [i for i in ids if got["cheap"][i]["task"] in tasks]
        right = [sum(got[c][i]["correct"] for i in mine) for c in CONFIGS]
        labels = [label_of(*(got[c][i]["correct"] for c in CONFIGS)) for i in mine]
        print(f"{source:<12} {len(mine):>5} {right[0]:>6} {right[1]:>6} {right[2]:>6}   "
              f"{labels.count('EASY'):>5} {labels.count('HARD'):>5} {labels.count('UNWINNABLE'):>10}")
    for config, rows in got.items():
        rs = list(rows.values())
        print(f"{config:<12} ${row_cost(rs):.4f} batch, ${row_cost(rs, 'standard'):.4f} standard, "
              f"{sum(r['output_tokens'] for r in rs) / len(rs):.0f} out/req; "
              f"{sum(r['truncated'] for r in rs)} cut off, {sum(r['stop_reason'] == 'refusal' for r in rs)} "
              f"refused, {sum(r['status'] != 'succeeded' for r in rs)} failed, "
              f"{sum(r['parsed'] is None for r in rs)} without an answer")
    print(f"All spend so far: ${committed(load_state()):.4f}")
    return 0


def wrong_everywhere() -> set[str]:
    """Items all seven stored configs got wrong: probably ambiguous labels, not hard items."""
    sets = []
    for config in STORED_CONFIGS:
        sets.append({f"{task}__{r['id']}" for task in TASKS
                     for r in read_jsonl(THINKING / "results" / "raw" / config / f"{task}_batch.jsonl")
                     if not r["correct"]})
    return set.intersection(*sets)


def cmd_report(args) -> int:
    rows = read_jsonl(raw_path("cheap", "full", "batch"))
    if not rows:
        raise SystemExit("No full batch yet: run `go` first.")
    unclear = wrong_everywhere()
    print(f"\n{'task':<8} {'items':>5} {'correct':>7} {'wrong':>5} {'unclear':>7} "
          f"{'failed':>6} {'cut off':>7} {'refused':>7} {'out/req':>7} {'think/req':>9}")
    usable = 0
    for task in (*TASKS, "all"):
        rs = [r for r in rows if task in (r["task"], "all")]
        wrong = [r for r in rs if not r["correct"]]
        known = sum(r["id"] in unclear for r in wrong)
        print(f"{task:<8} {len(rs):>5} {len(rs) - len(wrong):>7} {len(wrong):>5} {known:>7} "
              f"{sum(r['status'] != 'succeeded' for r in rs):>6} {sum(r['truncated'] for r in rs):>7} "
              f"{sum(r['stop_reason'] == 'refusal' for r in rs):>7} "
              f"{sum(r['output_tokens'] for r in rs) / len(rs):>7.0f} "
              f"{sum(r['thinking_tokens'] for r in rs) / len(rs):>9.0f}")
        usable = len(wrong) - known
    print("unclear = wrong here and in all seven stored configs, so probably an ambiguous label")
    print(f"\nFull batch: ${row_cost(rows):.4f} at batch prices, ${row_cost(rows, 'standard'):.4f} at "
          f"standard prices. All spend so far: ${committed(load_state()):.4f}")
    print(f"Misses a stronger model might fix: {usable}. "
          + (f"That is at least {MIN_MISSES}, enough to go on to Opus." if usable >= MIN_MISSES else
             f"That is under {MIN_MISSES}: add harder questions before paying for Opus."))
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="command", required=True)
    sub.add_parser("estimate")
    sub.add_parser("report")
    sub.add_parser("labels")
    for name in ("go", "calibrate", "mmlu", "opus-sample", "opus-full"):
        p = sub.add_parser(name)
        p.add_argument("--budget", type=float, required=True,
                       help=f"hard cap in USD for all spend in state.json, at most {TOTAL_CAP:.0f}")
        p.add_argument("--poll-interval", type=int, default=30)
    args = ap.parse_args()
    return {"estimate": cmd_estimate, "go": cmd_go, "calibrate": cmd_calibrate, "mmlu": cmd_mmlu,
            "opus-sample": cmd_opus_sample, "opus-full": cmd_opus_full,
            "labels": cmd_labels,            "report": cmd_report}[args.command](args)


if __name__ == "__main__":
    sys.exit(main())
