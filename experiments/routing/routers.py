"""Phase 2: two Haiku 5.5 routers scored against the stored answers.

    python experiments/routing/routers.py estimate          # offline: request counts, worst-case cost
    python experiments/routing/routers.py go --budget 30    # 5-item test of each router, then 3 runs each
    python experiments/routing/routers.py report            # offline: thresholds, results, sweep.csv

Router A (classifier) sees the request and rates its difficulty from 1 to 10. A score above the
threshold is sent to Opus, the rest to Haiku. Router B (cascade) sees the request and Haiku's stored
answer and rates its confidence that the answer is correct. A score below the threshold is sent to
Opus; otherwise Haiku's answer is kept, and Haiku's answer is paid for either way.

Fixed before any router ran:
- Thresholds 1 to 10 are swept on the TUNE half only. For A, 10 means "never escalate"; for B, 1 does.
- The headline rule picks the lowest API cost (standard prices) plus $0.10 per wrong answer, averaged
  over the 3 runs. Ties go to fewer escalations. The same rule at $0.01 and $1, and the original rule
  (lowest cost per right answer), are reported next to it.
- Escalation goes to STRONG_HIGH (the original plan) and, separately, to STRONG_LOW. Router A's scores
  also drive an effort-only router that picks between the two.
- A reply with no usable score (refused, cut off or malformed) is escalated. If any request fails at
  the API, the script stops instead of scoring the run.
- prompts/router_a_v1.md and router_b_v1.md are not edited after TEST results are seen.
"""
import argparse
import hashlib
import json
import random
import sys
from collections.abc import Callable
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))

import analysis as an  # noqa: E402
import answers  # noqa: E402

MODEL, EFFORT = "claude-haiku-5-5", "medium"        # the CHEAP setting
MAX_TOKENS = 8_000
VERSION = "v1"
FIELD = {"router_a": "difficulty", "router_b": "confidence"}
PROMPTS = {r: answers.HERE / "prompts" / f"{r}_{VERSION}.md" for r in FIELD}
RUNS = (1, 2, 3)
SCORES, SWEEP = an.RESULTS / "router_scores.csv", an.RESULTS / "sweep.csv"
THRESHOLDS = range(1, 11)
WRONG_USD = (0.10, 0.01, 1.00)                      # the first is the headline
RANDOM_SEEDS = 100


# --------------------------------------------------------------------------- requests
class RouterProvider(answers.Provider):
    """Haiku with a JSON reply holding one whole number from 1 to 10."""

    def __init__(self, router: str):
        super().__init__(MODEL, EFFORT)
        self.field = FIELD[router]

    def _params(self, item) -> dict:
        p = super()._params(item)
        schema = {"type": "object", "properties": {self.field: {"type": "integer", "enum": [*THRESHOLDS]}},
                  "required": [self.field], "additionalProperties": False}
        return p | {"output_config": p["output_config"] | {"format": {"type": "json_schema", "schema": schema}}}


def router_items(router: str, only: tuple[str, ...] | None = None) -> list[dict]:
    system, cheap = PROMPTS[router].read_text().strip(), answers.answers_for("cheap")
    out = []
    for it in answers.all_items() + answers.mmlu_items():
        if only and it["id"] not in only:
            continue
        user = f"<instructions>\n{it['system']}\n</instructions>\n\n<question>\n{it['user']}\n</question>"
        if router == "router_b":
            user += f"\n\n<answer>\n{cheap[it['id']]['output_text'].strip()}\n</answer>"
        out.append({"id": it["id"], "system": system, "user": user, "max_tokens": MAX_TOKENS})
    return out


def score_of(row: dict, field: str) -> int | None:
    if row["status"] != "succeeded" or row["stop_reason"] != "end_turn":
        return None
    try:
        score = json.loads(row["output_text"])[field]
    except (ValueError, KeyError, TypeError):
        return None
    return score if type(score) is int and 1 <= score <= 10 else None


def finish(router: str, items: list[dict]):
    """Attach a score to each reply, in item order; items without a reply are kept as `missing`."""
    def f(rows, ended):
        by_id, out = {r["id"]: r for r in rows}, []
        for it in items:
            r = by_id.get(it["id"]) or answers.record("anthropic", MODEL, "batch", it["id"], "missing",
                                                      error=f"no result; batch {ended}")
            r.pop("label", None)
            r["stop_reason"] = answers.message_of(r["raw"]).get("stop_reason") \
                if r["status"] == "succeeded" else None
            r["score"] = score_of(r, FIELD[router])
            out.append(r)
        return out
    return f


def test_ids() -> tuple[str, ...]:
    return (*answers.TEST_IDS[:1], *answers.TEST_IDS[2:], f"mmlu__{answers.mmlu.load()[0]['id']}")


def jobs() -> list[tuple[str, str, tuple | None]]:
    return [(r, "test", test_ids()) for r in FIELD] + [(r, f"run-{n}", None) for r in FIELD for n in RUNS]


# --------------------------------------------------------------------------- commands: run
def cmd_estimate(args) -> int:
    total = 0.0
    for router, label, only in jobs():
        items = router_items(router, only)
        worst = answers.worst_case(MODEL, items)
        total += worst
        print(f"{router}/{label:<6} {len(items):>5} requests, worst case ${worst:.2f}")
    used = answers.committed(answers.load_state())
    print(f"Worst case ${total:.2f}, plus ${used:.4f} already spent or in flight = ${total + used:.2f}")
    return 0


def cmd_go(args) -> int:
    state = answers.check_ready(args)
    if any(f"{r}/{label}" not in state for r, label, _ in jobs()):
        cmd_estimate(args)
        if input(f"\nRun both routers (hard cap ${args.budget:.2f})? [y/N] ").strip().lower() not in ("y", "yes"):
            print("Nothing submitted.")
            return 1
    for stage in ("test", "run"):
        todo = [j for j in jobs() if j[1].startswith(stage)]
        for router, label, only in todo:
            key = f"{router}/{label}"
            if key not in answers.load_state():
                prompt = PROMPTS[router]
                meta = {"name": router, "model": MODEL, "effort": EFFORT, "prompt": prompt.name,
                        "prompt_sha256": hashlib.sha256(prompt.read_bytes()).hexdigest()}
                answers.submit_batch(key, meta, RouterProvider(router), router_items(router, only), args.budget)
        for router, label, only in todo:
            key = f"{router}/{label}"
            if answers.load_state()[key]["status"] != "done":
                answers.wait_batch(key, RouterProvider(router), args.poll_interval,
                                   finish(router, router_items(router, only)))
            bad = [r for r in answers.read_jsonl(answers.raw_path(router, label, "batch")) if r["score"] is None]
            if bad:
                print(f"[{key}] {len(bad)} without a usable score; first: {bad[0]['id']} {bad[0]['status']} "
                      f"{bad[0]['stop_reason']} {str(bad[0]['error'])[:200]}")
            if bad and stage == "test":
                print("The test found problems, so the full runs were not submitted.")
                return 1
            failed = sum(r["status"] != "succeeded" for r in bad)
            if failed:      # an API problem, not a router decision: never score it as one
                print(f"Stopped: {failed} requests in {key} failed at the API, so nothing was scored.")
                return 1
    write_scores()
    return cmd_report(args)


# --------------------------------------------------------------------------- scores
def write_scores() -> None:
    rows = {}
    for router in FIELD:
        for n in RUNS:
            for r in answers.read_jsonl(answers.raw_path(router, f"run-{n}", "batch")):
                key = f"{router}_{n}"
                rows.setdefault(r["id"], {"id": r["id"]}).update({
                    f"{key}_score": r["score"], f"{key}_in": r["input_tokens"], f"{key}_out": r["output_tokens"]})
    an.write_csv(SCORES, list(rows.values()))


def read_scores() -> dict[str, dict]:
    return {r["id"]: {k: (int(v) if v else None) for k, v in r.items() if k != "id"}
            for r in an.csv.DictReader(SCORES.read_text().splitlines())}


def joined() -> list[dict]:
    scores = read_scores()
    return [i | scores[i["id"]] for i in an.read_items()]


# --------------------------------------------------------------------------- routing
# name -> (router, option kept, option escalated to, options always paid for)
ROUTERS = {
    "S6 router A, Haiku or Opus high": ("router_a", "cheap", "strong_high", ()),
    "S6 router A, Haiku or Opus low": ("router_a", "cheap", "strong_low", ()),
    "S6 router A, Opus low or high": ("router_a", "strong_low", "strong_high", ()),
    "S7 router B, Haiku then Opus high": ("router_b", "cheap", "strong_high", ("cheap",)),
    "S7 router B, Haiku then Opus low": ("router_b", "cheap", "strong_low", ("cheap",)),
}


def escalates(router: str, score: int | None, threshold: int) -> bool:
    if score is None:
        return True
    return score > threshold if router == "router_a" else score < threshold


def route_cost(item: dict, name: str, up: bool, call: tuple[int, int] | None, rate: str = "standard") -> float:
    """Cost of one routed item: the router call (None for the random router), the option used, and
    for the cascade the Haiku answer it always starts with."""
    _, keep, strong, always = ROUTERS[name]
    paid = {strong if up else keep, *always}
    total = sum(an.item_cost(item, o, rate) for o in paid)
    return total + (an.cost(*call, an.PRICES[MODEL][rate]) if call else 0.0)


def totals(items: list[dict], name: str, ups: list[bool], calls: list | None) -> dict:
    _, keep, strong, _ = ROUTERS[name]
    calls = calls or [None] * len(items)
    return {"right": sum(i[f"{strong if up else keep}_correct"] for i, up in zip(items, ups)),
            "escalated": sum(ups),
            "cost_usd": sum(route_cost(i, name, up, c) for i, up, c in zip(items, ups, calls)),
            "batch_cost_usd": sum(route_cost(i, name, up, c, "batch") for i, up, c in zip(items, ups, calls))}


def summarize(n: int, runs: list[dict]) -> dict:
    """Mean over runs, with rates computed from the means."""
    m = {k: sum(r[k] for r in runs) / len(runs) for k in runs[0]}
    return {"n": n, "right": m["right"], "accuracy": m["right"] / n, "cost_usd": m["cost_usd"],
            "cost_per_right_usd": m["cost_usd"] / m["right"], "escalation_rate": m["escalated"] / n,
            "batch_cost_usd": m["batch_cost_usd"], "batch_cost_per_right_usd": m["batch_cost_usd"] / m["right"]}


def with_wrong(row: dict, usd: float) -> float:
    return row["cost_usd"] + usd * (row["n"] - row["right"])


def router_runs(items: list[dict], name: str, threshold: int) -> list[dict]:
    router = ROUTERS[name][0]
    return [totals(items, name, [escalates(router, i[f"{router}_{n}_score"], threshold) for i in items],
                   [(i[f"{router}_{n}_in"], i[f"{router}_{n}_out"]) for i in items]) for n in RUNS]


def random_router(items: list[dict], name: str, counts: list[int]) -> dict:
    """S8: escalate as many random items as each run did, averaged over seeds. No router call to pay for."""
    out = []
    for k in counts:
        for seed in range(RANDOM_SEEDS):
            up = set(random.Random(seed).sample(range(len(items)), k))
            out.append(totals(items, name, [j in up for j in range(len(items))], None))
    return summarize(len(items), out)


RULES: dict[str, Callable[[dict], float]] = {
    **{f"${usd:.2f} per wrong answer": (lambda row, usd=usd: with_wrong(row, usd)) for usd in WRONG_USD},
    "cost per right answer": lambda row: row["cost_per_right_usd"],
}


def sweep(items: list[dict], name: str) -> dict[int, dict]:
    return {t: summarize(len(items), router_runs(items, name, t)) for t in THRESHOLDS}


def pick(tune: dict[int, dict], rule: Callable[[dict], float]) -> int:
    return min(tune, key=lambda t: (round(rule(tune[t]), 12), tune[t]["escalation_rate"]))


# --------------------------------------------------------------------------- commands: report
def cmd_report(args) -> int:
    items = joined()
    halves = {h: [i for i in items if i["half"] == h] for h in ("tune", "test")}
    test = halves["test"]
    sweeps = {name: {h: sweep(rows, name) for h, rows in halves.items()} for name in ROUTERS}
    an.write_csv(SWEEP, [
        {"router": name, "half": h, "threshold": t, **row,
         **{f"cost_plus_{usd:.2f}_per_wrong": with_wrong(row, usd) for usd in WRONG_USD}}
        for name, by_half in sweeps.items() for h, by_t in by_half.items() for t, row in by_t.items()])

    for router in FIELD:
        cols = [f"{router}_{n}" for n in RUNS]
        usd = sum(an.cost(i[f"{c}_in"], i[f"{c}_out"], an.PRICES[MODEL]["standard"]) for i in items for c in cols) / 3
        print(f"{router}: mean cost of one run ${usd:.4f} at standard prices; no usable score on "
              f"{sum(i[f'{c}_score'] is None for i in items for c in cols)} of {len(items) * 3:,} calls; same "
              f"score in all runs on {sum(len({i[f'{c}_score'] for c in cols}) == 1 for i in items) / len(items):.0%}")

    head = f"  {'':<36} {'thr':>3} {'right':>6} {'accuracy':>8} {'cost':>8} {'$/1k right':>10} {'sent up':>8} {'+$0.10/wrong':>12}"

    def line(name, t, r):
        print(f"  {name:<36} {t:>3} {r['right']:>6.1f} {r['accuracy']:>8.1%} {r['cost_usd']:>8.4f} "
              f"{1000 * r['cost_per_right_usd']:>10.4f} {r['escalation_rate']:>8.1%} {with_wrong(r, 0.10):>12.4f}")

    print(f"\nTEST half, n = {len(test)}. No routing:\n{head}")
    for name, choose in an.CHOICES.items():
        line(name, "", an.evaluate(test, choose))
    for rule_name, rule in RULES.items():
        print(f"\nTEST half, thresholds picked on TUNE by {rule_name}:\n{head}")
        for name in ROUTERS:
            t = pick(sweeps[name]["tune"], rule)
            line(name, t, sweeps[name]["test"][t])
            counts = [r["escalated"] for r in router_runs(test, name, t)]
            if any(counts):
                line("   S8 random at the same rate", "", random_router(test, name, counts))
    print(f"\nAll spend so far: ${answers.committed(answers.load_state()):.4f}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="command", required=True)
    sub.add_parser("estimate")
    sub.add_parser("report")
    go = sub.add_parser("go")
    go.add_argument("--budget", type=float, required=True, help="hard cap in USD for all spend in state.json")
    go.add_argument("--poll-interval", type=int, default=30)
    args = ap.parse_args()
    return {"estimate": cmd_estimate, "go": cmd_go, "report": cmd_report}[args.command](args)


if __name__ == "__main__":
    sys.exit(main())
