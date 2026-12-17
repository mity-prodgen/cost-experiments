"""Does the result survive without the questionable answer keys? Offline.

    python experiments/routing/key_review.py      # writes results/key_review.csv

data/key_review.csv holds a verdict on every calculation and MMLU-Pro question that at least one of
the three settings got wrong (94 questions), whoever it counted against. The verdicts were written
before this script was first run. They were made by Claude Opus 5.5, which could see the models'
answers.

data/key_review_gemini.csv is a second, blind review by Gemini 4 Hydrogen (high effort): the same questions, the other
HARD ones and 20 controls that every setting got right, shuffled and unlabelled, with no sight of
these verdicts or of any answer. It answered every question before it was given the keys
(data/blind_review/). Results are worked out for each review, and for a key doubted by either or both.

    flawed      the key is wrong, or another option is just as right
    debatable   a reasonable expert could pick another option, or facts needed to answer are missing
    ok          the key holds up

Tickets come from templates, so they are judged by template: every ticket from four templates keyed
`general` that also fit `billing` or `technical` is debatable, including those the models got right.
Gemini saw at least one ticket from each of the four and called them all debatable too.
"""
import csv
import sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))

import analysis as an  # noqa: E402
import answers  # noqa: E402
import outputs as ot  # noqa: E402
import routers as rt  # noqa: E402

VERDICTS = answers.HERE / "data" / "key_review.csv"
GEMINI = answers.HERE / "data" / "key_review_gemini.csv"
LEVELS = ("ok", "debatable", "flawed")
TICKETS = ("offer a discount", "What's the difference between the", "compatible with",
           "Where can I find documentation")
S2, S3 = "S2 all STRONG_LOW", "S3 all CHEAP"
STRATEGIES = ("S1 all STRONG_HIGH", S2, S3, "S4 perfect router", *(n for n in rt.ROUTERS if "Opus low or high" not in n))
BEST = "S7 router B, Haiku then Opus low"


def verdicts(path: Path = VERDICTS) -> dict[str, str]:
    out = {r["id"]: r["verdict"] for r in csv.DictReader(path.read_text().splitlines())}
    return out | {i["id"]: "debatable" for i in answers.all_items()
                  if i["task"] == "easy" and i["key"] == "general" and any(t in i["user"] for t in TICKETS)}


def combine(a: dict[str, str], b: dict[str, str], rule) -> dict[str, str]:
    """The stricter verdict on each question with rule=max, the milder one with rule=min."""
    return {i: rule(a.get(i, "ok"), b.get(i, "ok"), key=LEVELS.index) for i in a.keys() | b.keys()}


def reviews() -> dict[str, dict[str, str]]:
    claude, gemini = verdicts(), verdicts(GEMINI)
    return {"claude": claude, "gemini": gemini, "either": combine(claude, gemini, max),
            "both": combine(claude, gemini, min)}


def scenarios(items: list[dict], v: dict[str, str]) -> dict[str, list[dict]]:
    bad = {i["id"] for i in items if v.get(i["id"], "ok") != "ok"}
    return {
        "as reported": items,
        "without flawed": [i for i in items if v.get(i["id"]) != "flawed"],
        "without flawed or debatable": [i for i in items if i["id"] not in bad],
        "worst case: only doubtful HARD removed": [i for i in items if i["id"] not in bad or i["label"] != "HARD"],
    }


def break_even(items: list[dict], pick: dict[str, int]) -> float:
    """USD per wrong answer above which the best router beats all Haiku, at fixed thresholds."""
    cost, at_one = ot.losses(items, pick, 0), ot.losses(items, pick, 1)
    wrong = {s: sum(at_one[s]) - sum(cost[s]) for s in (BEST, S3)}
    return (sum(cost[BEST]) - sum(cost[S3])) / (wrong[S3] - wrong[BEST])


def main() -> None:
    rows, items = [], rt.joined()
    full_tune = [i for i in items if i["half"] == "tune"]
    for review, v in reviews().items():
        for name, kept in scenarios(items, v).items():
            tune, test = ([i for i in kept if i["half"] == h] for h in ("tune", "test"))
            for how, source in (("original thresholds", full_tune), ("thresholds picked again", tune)):
                pick = {n: rt.pick(rt.sweep(source, n), ot.HEADLINE) for n in rt.ROUTERS}
                loss = ot.losses(test, pick)
                row = {"review": review, "questions": name, "thresholds": how, "n_test": len(test),
                       "hard_tune": sum(i["label"] == "HARD" for i in tune),
                       "hard_test": sum(i["label"] == "HARD" for i in test), "router_b_threshold": pick[BEST]}
                row |= {s: sum(loss[s]) for s in STRATEGIES}
                for base in (S2, S3):
                    d = [a - b for a, b in zip(loss[BEST], loss[base])]
                    lo, hi = ot.bootstrap(d, [i["source"] for i in test])
                    row |= {f"best_minus_{base}": sum(d), f"low_95_{base}": lo, f"high_95_{base}": hi}
                row["beats_haiku_from_usd_per_wrong"] = break_even(test, pick)
                rows.append(row)
    an.write_csv(an.RESULTS / "key_review.csv", rows)
    for r in rows:
        print("\n" + " | ".join(f"{k}: {v:.2f}" if isinstance(v, float) else f"{k}: {v}" for k, v in r.items()))


if __name__ == "__main__":
    main()
