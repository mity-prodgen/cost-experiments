"""Phase 3: the results tables. Offline, reads results/items.csv, split.csv and router_scores.csv.

    python experiments/routing/outputs.py

Writes to results/:
    strategies.csv   every strategy x workload x half
    mistakes.csv     what each router got wrong
    gap.csv          where each router falls short of the perfect one, in dollars (sums exactly)
    calibration.csv  each router score against how often Haiku was right
    variance.csv     each router's three runs, and their spread
    uncertainty.csv  TEST differences in loss from all STRONG_LOW and all CHEAP, with 95% bootstrap intervals
    break_even.csv   the best strategy at different costs per wrong answer

Router thresholds are always the headline ones, picked on the whole TUNE half at $0.10 per wrong
answer, except in break_even.csv, which picks them again on TUNE at each cost. "Loss" means API cost
at standard prices plus $0.10 per wrong answer.
"""
import random
import statistics
import sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))

import analysis as an  # noqa: E402
import routers as rt  # noqa: E402

WRONG = rt.WRONG_USD[0]
HEADLINE = rt.RULES[f"${WRONG:.2f} per wrong answer"]
BOOTSTRAPS, BOOTSTRAP_SEED = 10_000, 107
WRONG_GRID = (0, 0.005, 0.01, 0.02, 0.03, 0.05, 0.07, 0.10, 0.20, 0.30, 0.50, 0.70, 1.00, 2.00)


def calls(item: dict, router: str, n: int) -> tuple[int, int]:
    return item[f"{router}_{n}_in"], item[f"{router}_{n}_out"]


def is_up(item: dict, name: str, n: int, t: int) -> bool:
    router = rt.ROUTERS[name][0]
    return rt.escalates(router, item[f"{router}_{n}_score"], t)


def relabel(item: dict, keep: str, strong: str) -> str:
    """EASY/HARD/UNWINNABLE for the two options a router chooses between. For a Haiku router these are
    the Phase 1 labels; for the effort-only router, HARD means only STRONG_HIGH is right."""
    if keep == "cheap":
        return item["label"]
    return "EASY" if item[f"{keep}_correct"] else "HARD" if item[f"{strong}_correct"] else "UNWINNABLE"


def mistakes(items: list[dict], name: str, t: int) -> dict:
    """Means over the three runs. The mistake rate leaves out UNWINNABLE items, where no choice is right."""
    _, keep, strong, _ = rt.ROUTERS[name]
    labels = [relabel(i, keep, strong) for i in items]
    out = {"easy": labels.count("EASY"), "hard": labels.count("HARD"), "unwinnable": labels.count("UNWINNABLE"),
           "hard_kept": 0, "easy_escalated": 0, "easy_escalated_wasted_usd": 0.0, "easy_escalated_now_wrong": 0,
           "hard_escalated_still_wrong": 0, "unwinnable_escalated": 0, "unwinnable_escalated_wasted_usd": 0.0}
    for n in rt.RUNS:
        for i, lab in zip(items, labels):
            up = is_up(i, name, n, t)
            extra = rt.route_cost(i, name, True, None) - rt.route_cost(i, name, False, None)
            wrong = not i[f"{strong}_correct"]
            if lab == "HARD":
                out["hard_kept"] += not up
                out["hard_escalated_still_wrong"] += up and wrong
            elif up and lab == "EASY":
                out["easy_escalated"] += 1
                out["easy_escalated_wasted_usd"] += extra
                out["easy_escalated_now_wrong"] += wrong
            elif up:
                out["unwinnable_escalated"] += 1
                out["unwinnable_escalated_wasted_usd"] += extra
    out = {k: v if k in ("easy", "hard", "unwinnable") else v / len(rt.RUNS) for k, v in out.items()}
    return out | {"hard_kept_rate": out["hard_kept"] / out["hard"] if out["hard"] else "",
                  "easy_escalated_rate": out["easy_escalated"] / out["easy"],
                  "mistake_rate": (out["hard_kept"] + out["easy_escalated"]) / (out["easy"] + out["hard"])}


def gap(items: list[dict], name: str, t: int) -> dict:
    """Loss above the perfect Haiku/Opus router (S4), split by cause. Parts are means over runs and sum
    to the total. Only for routers that start from Haiku."""
    _, keep, strong, _ = rt.ROUTERS[name]
    assert keep == "cheap"
    parts = dict.fromkeys(("router_calls", "hard_kept", "easy_escalated_cost", "easy_escalated_now_wrong",
                           "hard_escalated", "unwinnable_escalated"), 0.0)
    for n in rt.RUNS:
        for i in items:
            up, perfect = is_up(i, name, n, t), an.best(i, an.MENU)
            parts["router_calls"] += an.cost(*calls(i, rt.ROUTERS[name][0], n), an.PRICES[rt.MODEL]["standard"])
            money = rt.route_cost(i, name, up, None) - an.item_cost(i, perfect)
            lost = WRONG * (i[f"{perfect}_correct"] - i[f"{strong if up else keep}_correct"])
            if i["label"] == "EASY":
                parts["easy_escalated_cost"] += money
                parts["easy_escalated_now_wrong"] += lost
            elif i["label"] == "HARD":
                parts["hard_escalated" if up else "hard_kept"] += money + lost
            else:
                parts["unwinnable_escalated"] += money + lost
    parts = {k: v / len(rt.RUNS) for k, v in parts.items()}
    loss = rt.with_wrong(rt.summarize(len(items), rt.router_runs(items, name, t)), WRONG)
    s4, s2, s1 = (rt.with_wrong(an.evaluate(items, an.CHOICES[s]), WRONG)
                  for s in ("S4 perfect router", "S2 all STRONG_LOW", "S1 all STRONG_HIGH"))
    assert abs(sum(parts.values()) - (loss - s4)) < 1e-9
    return {"loss": loss, "perfect_loss": s4, "gap": loss - s4, **parts,
            "share_of_perfect_gain_over_all_strong_high": (s1 - loss) / (s1 - s4),
            "share_of_perfect_gain_over_all_strong_low": (s2 - loss) / (s2 - s4)}


def calibration(items: list[dict]) -> list[dict]:
    out = []
    for router, field in rt.FIELD.items():
        for half in ("tune", "test"):
            for score in (*rt.THRESHOLDS, None):
                hit = [i["cheap_correct"] for i in items if i["half"] == half for n in rt.RUNS
                       if i[f"{router}_{n}_score"] == score]
                if hit:
                    out.append({"router": router, "measure": field, "half": half,
                                "score": score if score is not None else "none", "calls": len(hit),
                                "haiku_right": sum(hit), "haiku_right_rate": sum(hit) / len(hit)})
    return out


def losses(items: list[dict], thresholds: dict[str, int], wrong: float = WRONG) -> dict[str, list[float]]:
    """Per-item loss of every strategy (routers: mean over runs), at `wrong` USD per wrong answer."""
    out = {s: [an.item_cost(i, c(i)) + wrong * (not i[f"{c(i)}_correct"]) for i in items]
           for s, c in an.CHOICES.items()}
    for name, t in thresholds.items():
        router, keep, strong, _ = rt.ROUTERS[name]
        out[name] = [sum(rt.route_cost(i, name, up, calls(i, router, n)) +
                         wrong * (not i[f"{strong if up else keep}_correct"])
                         for n in rt.RUNS for up in [is_up(i, name, n, t)]) / len(rt.RUNS) for i in items]
    return out


def bootstrap(diffs: list[float], groups: list[str]) -> tuple[float, float]:
    """95% interval for a sum of paired per-item differences, resampling items within each source."""
    rng = random.Random(BOOTSTRAP_SEED)
    pools = [[d for d, g in zip(diffs, groups) if g == k] for k in dict.fromkeys(groups)]
    totals = sorted(sum(sum(rng.choices(p, k=len(p))) for p in pools) for _ in range(BOOTSTRAPS))
    return totals[int(0.025 * BOOTSTRAPS)], totals[int(0.975 * BOOTSTRAPS) - 1]


def main() -> None:
    items = rt.joined()
    halves = {h: [i for i in items if i["half"] == h] for h in ("tune", "test")}
    tune, test = halves["tune"], halves["test"]
    sweeps = {name: {h: rt.sweep(rows, name) for h, rows in halves.items()} for name in rt.ROUTERS}
    pick = {name: rt.pick(sweeps[name]["tune"], HEADLINE) for name in rt.ROUTERS}

    rows = []
    for half, subset in (("all", items), *halves.items()):
        for load, its in an.workloads(subset).items():
            base = {"workload": load, "half": half}
            rows += [base | {"strategy": s, "threshold": ""} | an.evaluate(its, c) for s, c in an.CHOICES.items()]
            if half == "all":           # half of these items chose the thresholds
                continue
            for name, t in pick.items():
                runs = rt.router_runs(its, name, t)
                rows.append(base | {"strategy": name, "threshold": t} | rt.summarize(len(its), runs))
                if half == "test":
                    rows.append(base | {"strategy": f"S8 random, rate of {name}", "threshold": ""} |
                                rt.random_router(its, name, [r["escalated"] for r in runs]))
    an.write_csv(an.STRATEGIES, [r | {"cost_plus_0.10_per_wrong": rt.with_wrong(r, WRONG)} for r in rows])

    an.write_csv(an.RESULTS / "mistakes.csv", [
        {"router": name, "half": h, "threshold": t} | mistakes(its, name, t)
        for h, its in halves.items() for name, t in pick.items()])
    an.write_csv(an.RESULTS / "gap.csv", [
        {"router": name, "half": h, "threshold": t} | gap(its, name, t)
        for h, its in halves.items() for name, t in pick.items() if rt.ROUTERS[name][1] == "cheap"])
    an.write_csv(an.RESULTS / "calibration.csv", calibration(items))

    rows = []
    for h, its in halves.items():
        for name, t in pick.items():
            runs = [rt.summarize(len(its), [r]) for r in rt.router_runs(its, name, t)]
            keys = ("right", "accuracy", "cost_usd", "cost_per_right_usd", "escalation_rate")
            table = [{k: r[k] for k in keys} | {"cost_plus_0.10_per_wrong": rt.with_wrong(r, WRONG)} for r in runs]
            base = {"router": name, "half": h, "threshold": t}
            rows += [base | {"run": n} | r for n, r in zip(rt.RUNS, table)]
            rows += [base | {"run": stat} | {k: f([r[k] for r in table]) for k in table[0]}
                     for stat, f in (("mean", statistics.mean), ("sd", statistics.stdev))]
    an.write_csv(an.RESULTS / "variance.csv", rows)

    loss, groups, rows = losses(test, pick), [i["source"] for i in test], []
    for base in ("S2 all STRONG_LOW", "S3 all CHEAP"):
        for s, per_item in loss.items():
            if s != base:
                d = [a - b for a, b in zip(per_item, loss[base])]
                lo, hi = bootstrap(d, groups)
                rows.append({"strategy": s, "compared_with": base, "loss_difference": sum(d),
                             "low_95": lo, "high_95": hi})
    an.write_csv(an.RESULTS / "uncertainty.csv", rows)

    rows = []
    for usd in WRONG_GRID:
        def rule(r, usd=usd):
            return rt.with_wrong(r, usd)
        found = {s: rule(an.evaluate(test, an.CHOICES[s])) for s in list(an.CHOICES)[:3]}
        found |= {name: rule(sweeps[name]["test"][rt.pick(sweeps[name]["tune"], rule)]) for name in rt.ROUTERS}
        rows.append({"usd_per_wrong": usd, "best": min(found, key=found.get), **found})
    an.write_csv(an.RESULTS / "break_even.csv", rows)
    print(f"Tables written to {an.RESULTS}")


if __name__ == "__main__":
    main()
