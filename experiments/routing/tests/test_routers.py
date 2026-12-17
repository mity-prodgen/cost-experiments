"""Router requests, scoring and threshold choice: a fake Batches API, no network."""
import contextlib
import csv
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import analysis as an  # noqa: E402
import answers  # noqa: E402
import anthropic  # noqa: E402
import outputs as ot  # noqa: E402
import key_review as kr  # noqa: E402
import routers as rt  # noqa: E402
from anthropic.types import Message  # noqa: E402
from anthropic.types.messages import MessageBatchIndividualResponse  # noqa: E402
from test_analysis import CHEAP, FIXTURE, HIGH, LOW  # noqa: E402
from test_answers import FakeBatches  # noqa: E402

A_HIGH, A_LOW, A_EFFORT, B_HIGH, B_LOW = rt.ROUTERS
CALL = 1000 * 0.10e-6 + 100 * 0.50e-6               # 1,000 in and 100 out on Haiku


class FakeRouter(FakeBatches):
    """Scores each request with `score(custom_id)`; a string is returned as the raw reply."""

    def __init__(self, score, error=()):
        self.score, self.error, self.fail, self.batches = score, error, None, {}

    def results(self, bid):
        for q in reversed(self.batches[bid]):
            cid = q["custom_id"]
            if cid in self.error:
                yield MessageBatchIndividualResponse.model_validate({"custom_id": cid, "result": {
                    "type": "errored", "error": {"type": "error", "request_id": None, "error": {
                        "type": "invalid_request_error", "message": "credit balance is too low"}}}})
                continue
            field = q["params"]["output_config"]["format"]["schema"]["required"][0]
            value = self.score(cid, field)
            msg = Message.model_validate({
                "id": "m", "type": "message", "role": "assistant", "model": q["params"]["model"],
                "content": [{"type": "text", "text": value if isinstance(value, str) else json.dumps({field: value})}],
                "stop_reason": "end_turn", "stop_sequence": None,
                "usage": {"input_tokens": 1000, "output_tokens": 100}})
            yield MessageBatchIndividualResponse.model_validate(
                {"custom_id": cid, "result": {"type": "succeeded", "message": msg.model_dump()}})


def scored(items, router, scores):
    return [i | {f"{router}_{n}_{k}": v for n in rt.RUNS for k, v in
                 (("score", s), ("in", 1000), ("out", 100))} for i, s in zip(items, scores)]


class RoutingTest(unittest.TestCase):
    def test_escalation_direction(self):
        self.assertEqual([rt.escalates("router_a", 5, t) for t in (4, 5, 6)], [True, False, False])
        self.assertEqual([rt.escalates("router_b", 5, t) for t in (4, 5, 6)], [False, False, True])
        self.assertFalse(any(rt.escalates("router_a", s, 10) for s in rt.THRESHOLDS))
        self.assertFalse(any(rt.escalates("router_b", s, 1) for s in rt.THRESHOLDS))
        self.assertTrue(rt.escalates("router_a", None, 10) and rt.escalates("router_b", None, 1))

    def test_route_cost(self):
        item, call = FIXTURE[0], (1000, 100)
        for name, up, want in ((A_HIGH, False, CHEAP), (A_HIGH, True, HIGH), (A_LOW, True, LOW),
                               (A_EFFORT, False, LOW), (A_EFFORT, True, HIGH),
                               (B_HIGH, False, CHEAP), (B_HIGH, True, CHEAP + HIGH), (B_LOW, True, CHEAP + LOW)):
            with self.subTest(name=name, up=up):
                self.assertAlmostEqual(rt.route_cost(item, name, up, call), want + CALL)
                self.assertAlmostEqual(rt.route_cost(item, name, up, None), want)
                self.assertAlmostEqual(rt.route_cost(item, name, up, call, "batch"), (want + CALL) / 2)

    def test_router_totals(self):
        items = scored(FIXTURE, "router_a", [1, 1, 9, 9, 9, 9, 1])      # escalates the four HARD items
        got = rt.sweep(items, A_HIGH)[5]
        self.assertAlmostEqual(got["right"], 6)
        self.assertAlmostEqual(got["cost_usd"], 3 * CHEAP + 3 * HIGH + LOW + 7 * CALL)  # the tie item costs LOW
        self.assertAlmostEqual(got["escalation_rate"], 4 / 7)
        self.assertAlmostEqual(rt.sweep(items, A_HIGH)[10]["cost_usd"], 7 * (CHEAP + CALL))

    def test_pick(self):
        items = scored(FIXTURE, "router_a", [1, 1, 9, 9, 9, 9, 1])
        by_t = rt.sweep(items, A_HIGH)
        self.assertEqual(rt.pick(by_t, rt.RULES["$0.10 per wrong answer"]), 1)  # 1 to 8 tie: all escalate four
        self.assertEqual(rt.pick(by_t, rt.RULES["cost per right answer"]), 9)   # never escalates
        self.assertAlmostEqual(rt.with_wrong(by_t[1], 0.10), by_t[1]["cost_usd"] + 0.10)

    def test_random_router(self):
        got = rt.random_router(FIXTURE, A_HIGH, [7, 7, 7])
        self.assertAlmostEqual(got["right"], 5)
        self.assertAlmostEqual(got["escalation_rate"], 1)
        half = rt.random_router(FIXTURE, B_HIGH, [3])
        self.assertAlmostEqual(half["escalation_rate"], 3 / 7)
        self.assertGreater(half["cost_usd"], 7 * CHEAP)                 # the cascade always pays for Haiku

    def test_unusable_scores(self):
        row = {"status": "succeeded", "stop_reason": "end_turn"}
        for text, want in (('{"difficulty": 7}', 7), ('{"difficulty": 11}', None), ('{"difficulty": true}', None),
                           ('{"confidence": 7}', None), ("", None), ("7", None)):
            self.assertEqual(rt.score_of(row | {"output_text": text}, "difficulty"), want, text)
        cut = {"status": "succeeded", "stop_reason": "max_tokens", "output_text": '{"difficulty": 7}'}
        self.assertIsNone(rt.score_of(cut, "difficulty"))


class MistakeTest(unittest.TestCase):
    """FIXTURE is EASY, EASY (both Opus settings wrong), HARD x4 (the 2nd is right only at high), UNWINNABLE."""

    def test_labels_match_phase_1(self):
        self.assertEqual([ot.relabel(i, "cheap", "strong_low") for i in FIXTURE], [i["label"] for i in FIXTURE])
        self.assertEqual([ot.relabel(i, "strong_low", "strong_high") for i in FIXTURE],
                         ["EASY", "UNWINNABLE", "EASY", "HARD", "EASY", "EASY", "UNWINNABLE"])

    def test_classification(self):
        # Up: the 2nd EASY, HARD 1 and 2, and the UNWINNABLE one. Kept: the 1st EASY, HARD 3 and 4.
        items = scored(FIXTURE, "router_a", [1, 9, 9, 9, 1, 1, 9])
        got = ot.mistakes(items, A_LOW, 5)
        self.assertEqual((got["easy"], got["hard"], got["unwinnable"]), (2, 4, 1))
        self.assertEqual((got["hard_kept"], got["easy_escalated"], got["unwinnable_escalated"]), (2, 1, 1))
        self.assertEqual((got["easy_escalated_now_wrong"], got["hard_escalated_still_wrong"]), (1, 1))
        self.assertAlmostEqual(got["easy_escalated_wasted_usd"], LOW - CHEAP)
        self.assertAlmostEqual(got["mistake_rate"], 3 / 6)              # UNWINNABLE is left out
        cascade = ot.mistakes(scored(FIXTURE, "router_b", [9, 1, 1, 1, 9, 9, 1]), B_LOW, 5)
        self.assertEqual((cascade["hard_kept"], cascade["easy_escalated"]), (2, 1))
        self.assertAlmostEqual(cascade["easy_escalated_wasted_usd"], LOW)   # Haiku is paid for either way

    def test_gap_adds_up(self):
        items = scored(FIXTURE, "router_b", [9, 1, 1, 1, 9, 9, 1])
        got = ot.gap(items, B_LOW, 5)
        parts = sum(got[k] for k in ("router_calls", "hard_kept", "easy_escalated_cost",
                                     "easy_escalated_now_wrong", "hard_escalated", "unwinnable_escalated"))
        self.assertAlmostEqual(parts, got["gap"])
        self.assertAlmostEqual(got["easy_escalated_now_wrong"], 0.10)
        self.assertAlmostEqual(got["router_calls"], 7 * CALL)
        self.assertAlmostEqual(got["hard_kept"], 2 * (0.10 + CHEAP) - HIGH - LOW)
        self.assertAlmostEqual(sum(ot.losses(items, {B_LOW: 5})[B_LOW]), got["loss"])

    def test_bootstrap(self):
        self.assertEqual(ot.bootstrap([1.0] * 10, ["a"] * 5 + ["b"] * 5), (10.0, 10.0))


class KeyReviewTest(unittest.TestCase):
    def test_every_disputed_question_has_a_verdict(self):
        v = kr.verdicts()
        self.assertEqual(set(v.values()), {"ok", "debatable", "flawed"})
        missing = {i["id"] for i in an.read_items() if not all(i[f"{o}_correct"] for o in an.MENU)} - set(v)
        self.assertEqual(missing, {"easy__t-0598"})         # a return label keyed `shipping`: the key is fine

    def test_second_review(self):
        blind = {json.loads(row)["id"]: json.loads(row)["key"] for row in
                 (answers.HERE / "data" / "blind_review" / "keys.jsonl").read_text().splitlines()}
        rows = list(csv.DictReader(kr.GEMINI.read_text().splitlines()))
        self.assertEqual({r["id"]: r["key"] for r in rows}, {i: str(k) for i, k in blind.items()})
        self.assertLessEqual({r["id"] for r in csv.DictReader(kr.VERDICTS.read_text().splitlines())}, set(blind))
        self.assertLessEqual({i["id"] for i in an.read_items() if i["label"] == "HARD"}, set(blind))
        a, b = {"x": "flawed", "y": "debatable"}, {"x": "debatable", "z": "flawed"}
        self.assertEqual(kr.combine(a, b, max), {"x": "flawed", "y": "debatable", "z": "flawed"})
        self.assertEqual(kr.combine(a, b, min), {"x": "debatable", "y": "ok", "z": "ok"})

    def test_scenarios(self):
        items = [{"id": k, "label": lab} for k, lab in
                 (("a", "HARD"), ("b", "HARD"), ("c", "EASY"), ("d", "EASY"), ("e", "UNWINNABLE"))]
        got = kr.scenarios(items, {"a": "flawed", "b": "debatable", "c": "debatable", "d": "ok", "e": "flawed"})
        self.assertEqual(["".join(i["id"] for i in rows) for rows in got.values()], ["abcde", "bcd", "d", "cde"])


class RunTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.items = {i["id"]: i for i in an.read_items()}
        cheap = {i: {"output_text": f"stored answer to {i}"} for i in self.items}
        for target, name, value in ((answers, "RAW", self.dir / "raw"), (answers, "STATE", self.dir / "state.json"),
                                    (answers, "answers_for", lambda config: cheap), (rt, "RANDOM_SEEDS", 2),
                                    (rt, "SCORES", self.dir / "scores.csv"), (rt, "SWEEP", self.dir / "sweep.csv")):
            p = mock.patch.object(target, name, value)
            p.start()
            self.addCleanup(p.stop)

    def go(self, fake, budget=30.0):
        client = SimpleNamespace(messages=SimpleNamespace(batches=fake))
        client.with_options = lambda **kw: client
        out = io.StringIO()
        with mock.patch.dict("os.environ", {"ANTHROPIC_API_KEY": "fake"}), \
                mock.patch.object(anthropic, "Anthropic", lambda **kw: client), \
                mock.patch("builtins.input", lambda _: "y"), contextlib.redirect_stdout(out):
            code = rt.cmd_go(SimpleNamespace(budget=budget, poll_interval=0))
        return code, out.getvalue()

    def perfect(self, cid, field):
        wrong = not self.items[cid]["cheap_correct"]
        return (9 if wrong else 2) if field == "difficulty" else (2 if wrong else 9)

    def test_full_run(self):
        fake = FakeRouter(self.perfect)
        code, out = self.go(fake)
        self.assertEqual(code, 0)
        self.assertEqual([len(b) for b in fake.batches.values()], [5, 5] + [1900] * 6)
        self.assertAlmostEqual(answers.committed(answers.load_state()), (10 + 6 * 1900) * CALL / 2)
        test = [i for i in rt.joined() if i["half"] == "test"]
        got = rt.sweep(test, A_HIGH)[5]
        self.assertEqual(got["right"], sum(i["cheap_correct"] or i["strong_high_correct"] for i in test))
        self.go(fake)
        self.assertEqual(len(fake.batches), 8)                          # a rerun submits nothing new

    def test_what_each_router_sees(self):
        fake = FakeRouter(self.perfect)
        self.go(fake)
        a, b = ({q["custom_id"]: q["params"] for q in fake.batches[k]} for k in ("msgbatch_2", "msgbatch_5"))
        keys = {i["id"]: i for i in answers.all_items() + answers.mmlu_items()}
        for cid, item in keys.items():
            ua, ub = a[cid]["messages"][0]["content"], b[cid]["messages"][0]["content"]
            self.assertIn(item["user"], ua)
            self.assertNotIn("stored answer", ua)
            self.assertTrue(ub.startswith(ua) and f"stored answer to {cid}" in ub)
        self.assertEqual(a[cid]["model"], "claude-haiku-5-5")
        self.assertEqual(a[cid]["output_config"]["effort"], "medium")
        self.assertEqual(a[cid]["output_config"]["format"]["schema"]["properties"],
                         {"difficulty": {"type": "integer", "enum": list(range(1, 11))}})

    def test_bad_test_stops_the_run(self):
        fake = FakeRouter(lambda cid, field: "no idea")
        code, out = self.go(fake)
        self.assertEqual((code, len(fake.batches)), (1, 2))

    def test_api_failures_are_never_scored(self):
        fake = FakeRouter(self.perfect, error={"easy__t-0500"})
        code, out = self.go(fake)
        self.assertEqual(code, 1)
        self.assertIn("failed at the API", out)
        self.assertFalse(rt.SCORES.exists())

    def test_over_budget_is_refused(self):
        fake = FakeRouter(self.perfect)
        with self.assertRaisesRegex(SystemExit, "over the"):
            self.go(fake, budget=5.0)
        self.assertEqual(sum(len(b) for b in fake.batches.values()), 10 + 1900)

    def test_thresholds_ignore_the_test_half(self):
        def picks(flip):
            def score(cid, field):
                s = self.perfect(cid, field)
                return 11 - s if flip and self.items[cid]["half"] == "test" else s
            for f in (answers.STATE, rt.SCORES):
                f.unlink(missing_ok=True)
            self.go(FakeRouter(score))
            tune = [i for i in rt.joined() if i["half"] == "tune"]
            return [rt.pick(rt.sweep(tune, n), rule) for n in rt.ROUTERS for rule in rt.RULES.values()]
        self.assertEqual(picks(False), picks(True))


if __name__ == "__main__":
    unittest.main()
