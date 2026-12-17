"""Cost recomputation, labels, the perfect router and the split, on a small made-up fixture."""
import sys
import unittest
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import analysis as an  # noqa: E402


def item(id, source, cheap, low, high):
    """cheap/low/high = (correct, input tokens, output tokens)"""
    row = {"id": id, "source": source}
    for o, (ok, i, t) in zip(an.MENU, (cheap, low, high)):
        row |= {f"{o}_correct": ok, f"{o}_in": i, f"{o}_out": t}
    return row | {"label": an.label(row)}


# Standard prices per 1M: Haiku 5.5 $0.10 / $0.50, Opus 5.5 $4 / $20.
FIXTURE = [
    item("easy", "tickets", (True, 1000, 1000), (True, 1000, 100), (True, 1000, 200)),
    item("easy, opus wrong", "tickets", (True, 1000, 1000), (False, 1000, 100), (False, 1000, 200)),
    item("hard", "mmlu", (False, 1000, 1000), (True, 1000, 100), (True, 1000, 200)),
    item("hard, high only", "mmlu", (False, 1000, 1000), (False, 1000, 100), (True, 1000, 200)),
    item("hard, high cheaper", "mmlu", (False, 1000, 1000), (True, 1000, 300), (True, 1000, 200)),
    item("hard, tie", "mmlu", (False, 1000, 1000), (True, 1000, 100), (True, 1000, 100)),
    item("unwinnable", "mmlu", (False, 1000, 1000), (False, 1000, 100), (False, 1000, 200)),
]
CHEAP, LOW, HIGH = 0.0006, 0.006, 0.008     # dollars per item above


class AnalysisTest(unittest.TestCase):
    def test_cost_from_tokens(self):
        i = item("x", "mmlu", (True, 1_000_000, 2_000_000), (True, 500_000, 100_000), (True, 0, 1))
        self.assertAlmostEqual(an.item_cost(i, "cheap"), 0.10 + 2 * 0.50)
        self.assertAlmostEqual(an.item_cost(i, "strong_low"), 2.00 + 2.00)
        self.assertAlmostEqual(an.item_cost(i, "strong_high"), 20e-6)
        for o in an.MENU:
            self.assertAlmostEqual(an.item_cost(i, o, "batch"), an.item_cost(i, o) / 2)

    def test_labels(self):
        self.assertEqual([i["label"] for i in FIXTURE], ["EASY"] * 2 + ["HARD"] * 4 + ["UNWINNABLE"])

    def test_perfect_router(self):
        self.assertEqual([an.best(i, an.MENU) for i in FIXTURE], [
            "cheap", "cheap", "strong_low", "strong_high", "strong_high", "strong_low", "cheap"])
        self.assertEqual([an.best(i, an.STRONG) for i in FIXTURE], [
            "strong_low", "strong_low", "strong_low", "strong_high", "strong_high", "strong_low", "strong_low"])

    def test_strategy_totals(self):
        got = {name: an.evaluate(FIXTURE, choose) for name, choose in an.CHOICES.items()}
        s4 = got["S4 perfect router"]
        self.assertEqual(s4["right"], 6)
        self.assertAlmostEqual(s4["cost_usd"], 3 * CHEAP + 2 * LOW + 2 * HIGH)
        self.assertAlmostEqual(s4["cost_per_right_usd"], (3 * CHEAP + 2 * LOW + 2 * HIGH) / 6)
        self.assertAlmostEqual(s4["escalation_rate"], 4 / 7)
        s3 = got["S3 all CHEAP"]
        self.assertEqual((s3["right"], s3["escalation_rate"]), (2, 0))
        self.assertAlmostEqual(s3["cost_usd"], 7 * CHEAP)
        self.assertEqual(got["S1 all STRONG_HIGH"]["right"], 5)
        self.assertEqual(got["S2 all STRONG_LOW"]["right"], 4)

    def test_split_halves_every_group(self):
        items = [dict(id=f"{s}{lab}{k}", source=s, label=lab) for s in an.SOURCES for lab in an.LABELS
                 for k in range(7)]
        halves = an.split(items)
        self.assertEqual(halves, an.split(items))
        counts = Counter((i["source"], i["label"], halves[i["id"]]) for i in items)
        self.assertEqual(set(counts.values()), {3, 4})
        self.assertLessEqual(abs(Counter(halves.values())["tune"] - Counter(halves.values())["test"]), 1)

    def test_mix(self):
        items = [dict(id=f"t{k}", source="tickets") for k in range(100)] + \
            [dict(id=f"c{k}", source="computation") for k in range(25)]
        for share, want in {90: (99, 11), 70: (56, 24), 50: (25, 25)}.items():
            drawn = an.mix(items, "computation", share)
            got = Counter(i["source"] for i in drawn)
            self.assertEqual((got["tickets"], got["computation"]), want)
            self.assertEqual(len({i["id"] for i in drawn}), sum(want))
            self.assertEqual(drawn, an.mix(items, "computation", share))


if __name__ == "__main__":
    unittest.main()
