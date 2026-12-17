"""Phase 1: label every item and cost the routing strategies. Offline, no API calls.

    python experiments/routing/analysis.py items    # raw answers -> results/items.csv and results/split.csv
    python experiments/routing/analysis.py report   # print S1-S5 from results/items.csv (outputs.py saves them)

Costs are recomputed from each answer's token counts with prices.json: standard prices are the main
figures, batch prices a separate column. Labels:

    EASY        CHEAP is right
    HARD        CHEAP is wrong and STRONG_LOW or STRONG_HIGH is right
    UNWINNABLE  all three are wrong

Strategies: S1 all STRONG_HIGH, S2 all STRONG_LOW, S3 all CHEAP, S4 perfect router (the cheapest
option that is right on each item, or the cheapest option if none is), S5 the same but choosing only
between STRONG_LOW and STRONG_HIGH. S4 and S5 know the answers in advance and pay nothing for routing.
"""
import argparse
import csv
import random
import sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))

from answers import CONFIGS, HERE, PRICES, all_items, answers_for, cost, label_of, mmlu_items  # noqa: E402

RESULTS = HERE / "results"
ITEMS, SPLIT, STRATEGIES = (RESULTS / f"{n}.csv" for n in ("items", "split", "strategies"))
MENU = tuple(CONFIGS)                       # cheap, strong_low, strong_high: also the tie-break order
STRONG = MENU[1:]
SOURCE = {"easy": "tickets", "hard": "computation", "harder": "computation", "compute": "computation",
          "mmlu": "mmlu"}
SOURCES = ("tickets", "computation", "mmlu")
LABELS = ("EASY", "HARD", "UNWINNABLE")
SPLIT_SEED, MIX_SEED = 105, 106
SHARES = (90, 70, 50)                       # per cent tickets; the rest comes from the other source


# --------------------------------------------------------------------------- items
def item_cost(item: dict, option: str, rate: str = "standard") -> float:
    return cost(item[f"{option}_in"], item[f"{option}_out"], PRICES[CONFIGS[option]["model"]][rate])


def label(item: dict) -> str:
    return label_of(*(item[f"{o}_correct"] for o in MENU))


def build_items() -> list[dict]:
    got = {o: answers_for(o) for o in MENU}
    out = []
    for it in all_items() + mmlu_items():
        row = {"id": it["id"], "source": SOURCE[it["task"]], "task": it["task"]}
        for o in MENU:
            r = got[o][it["id"]]
            row |= {f"{o}_correct": r["correct"], f"{o}_in": r["input_tokens"], f"{o}_out": r["output_tokens"]}
        out.append(row | {"label": label(row)})
    return out


def write_csv(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="") as f:
        w = csv.DictWriter(f, rows[0].keys(), lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def read_items() -> list[dict]:
    half = {r["id"]: r["half"] for r in csv.DictReader(SPLIT.read_text().splitlines())}
    out = []
    for r in csv.DictReader(ITEMS.read_text().splitlines()):
        for o in MENU:
            r |= {f"{o}_correct": r[f"{o}_correct"] == "True", f"{o}_in": int(r[f"{o}_in"]),
                  f"{o}_out": int(r[f"{o}_out"])}
        out.append(r | {"half": half[r["id"]]})
    return out


def split(items: list[dict], seed: int = SPLIT_SEED) -> dict[str, str]:
    """id -> tune/test, halving every source x label group. Odd groups give their extra item to the
    two halves in turn, so the halves stay the same size."""
    rng, out, extra_to_tune = random.Random(seed), {}, True
    for source in SOURCES:
        for lab in LABELS:
            ids = [i["id"] for i in items if (i["source"], i["label"]) == (source, lab)]
            rng.shuffle(ids)
            n = len(ids) // 2
            if len(ids) % 2:
                n, extra_to_tune = n + extra_to_tune, not extra_to_tune
            out |= {i: "tune" if k < n else "test" for k, i in enumerate(ids)}
    return out


# --------------------------------------------------------------------------- strategies
def best(item: dict, options: tuple[str, ...]) -> str:
    """The cheapest option that is right, or the cheapest of all if none is. Costs are the item's
    actual standard-price costs; a tie goes to the lower setting."""
    right = [o for o in options if item[f"{o}_correct"]]
    return min(right or options, key=lambda o: item_cost(item, o))


CHOICES = {
    "S1 all STRONG_HIGH": lambda i: "strong_high",
    "S2 all STRONG_LOW": lambda i: "strong_low",
    "S3 all CHEAP": lambda i: "cheap",
    "S4 perfect router": lambda i: best(i, MENU),
    "S5 perfect effort-only": lambda i: best(i, STRONG),
}


def evaluate(items: list[dict], choose) -> dict:
    picks = [choose(i) for i in items]
    right = sum(i[f"{o}_correct"] for i, o in zip(items, picks))
    std, batch = (sum(item_cost(i, o, rate) for i, o in zip(items, picks)) for rate in ("standard", "batch"))
    return {"n": len(items), "right": right, "accuracy": right / len(items), "cost_usd": std,
            "cost_per_right_usd": std / right, "escalation_rate": sum(o != "cheap" for o in picks) / len(items),
            "batch_cost_usd": batch, "batch_cost_per_right_usd": batch / right}


def mix(items: list[dict], other: str, share: int, seed: int = MIX_SEED) -> list[dict]:
    """The largest share/(100 - share) mix of tickets and `other`, drawn without replacement."""
    pools = {s: [i for i in items if i["source"] == s] for s in ("tickets", other)}
    tenths = min(len(pools["tickets"]) // (share // 10), len(pools[other]) // (10 - share // 10))
    rng = random.Random(f"{seed}/{other}/{share}")
    return rng.sample(pools["tickets"], tenths * (share // 10)) + \
        rng.sample(pools[other], tenths * (10 - share // 10))


def workloads(items: list[dict]) -> dict[str, list[dict]]:
    out = {"all": items, "original 1,400": [i for i in items if i["source"] != "mmlu"]}
    out |= {f"{s} only": [i for i in items if i["source"] == s] for s in SOURCES}
    out |= {f"{share}/{100 - share} tickets/{other}": mix(items, other, share)
            for other in SOURCES[1:] for share in SHARES}
    return out


def strategy_rows(items: list[dict]) -> list[dict]:
    """Full set and mixes on all items, then every unmixed workload on each half."""
    loads = {(w, "all"): rows for w, rows in workloads(items).items()}
    loads |= {(w, half): [i for i in rows if i["half"] == half] for half in ("tune", "test")
              for w, rows in workloads(items).items() if "/" not in w}
    return [{"workload": w, "half": half, "strategy": name, **evaluate(rows, choose)}
            for (w, half), rows in loads.items() for name, choose in CHOICES.items()]


# --------------------------------------------------------------------------- commands
def cmd_items() -> None:
    items = build_items()
    write_csv(ITEMS, items)
    if SPLIT.exists():                      # thresholds depend on it, so it is drawn once
        print(f"kept the existing {SPLIT.name}")
    else:
        halves = split(items)
        write_csv(SPLIT, [{"id": i["id"], "half": halves[i["id"]]} for i in items])
    print(f"{len(items)} items in {ITEMS}")


def cmd_report() -> None:
    items = read_items()
    print(f"{'source':<12} {'half':<5} " + " ".join(f"{x:>10}" for x in (*LABELS, "total")))
    for half in ("all", "tune", "test"):
        for source in (*SOURCES, "all"):
            rs = [i for i in items if source in (i["source"], "all") and half in (i["half"], "all")]
            print(f"{source:<12} {half:<5} " + " ".join(
                f"{n:>10}" for n in (*(sum(i["label"] == x for i in rs) for x in LABELS), len(rs))))
    rows = strategy_rows(items)
    last = None
    for r in rows:
        if (r["workload"], r["half"]) != last:
            last = (r["workload"], r["half"])
            print(f"\n{r['workload']} [{r['half']}], n = {r['n']:,}\n  {'':<23} {'right':>6} {'accuracy':>8} "
                  f"{'cost':>8} {'$ per 1k right':>14} {'sent up':>8} {'batch cost':>10}")
        print(f"  {r['strategy']:<23} {r['right']:>6,} {r['accuracy']:>8.1%} {r['cost_usd']:>8.4f} "
              f"{1000 * r['cost_per_right_usd']:>14.4f} {r['escalation_rate']:>8.1%} {r['batch_cost_usd']:>10.4f}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=["items", "report"])
    {"items": cmd_items, "report": cmd_report}[ap.parse_args().command]()
