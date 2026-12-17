"""Offline tests for answers.py: a fake Batches API, no network, files in a temp folder.

    python -m unittest discover experiments/routing/tests
"""
import contextlib
import io
import json
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import anthropic  # noqa: E402
import httpx2  # noqa: E402
from anthropic.types import Message  # noqa: E402
from anthropic.types.messages import MessageBatchIndividualResponse  # noqa: E402

import answers  # noqa: E402

T0 = datetime(2026, 12, 15, tzinfo=timezone.utc)


class FakeBatches:
    """Answers every item correctly except those in `wrong`; custom ids in `error` come back errored."""

    def __init__(self, wrong=(), error=(), fail=None):
        self.keys = {it["id"]: it["key"] for it in
                     answers.all_items() + answers.items_for("calibrate") + answers.items_for("mmlu")}
        self.wrong, self.error, self.fail, self.batches = wrong, error, fail, {}

    def other(self, cid):
        if cid.startswith("mmlu"):
            return "B" if self.keys[cid] == "A" else "A"
        return "nonsense" if cid.startswith("easy") else -999

    def create(self, requests):
        if self.fail:
            raise self.fail
        bid = f"msgbatch_{len(self.batches)}"
        self.batches[bid] = requests
        return SimpleNamespace(id=bid, created_at=T0)

    def retrieve(self, bid):
        return SimpleNamespace(processing_status="ended", ended_at=T0,
                               request_counts=SimpleNamespace(model_dump=lambda: {"succeeded": 1}))

    def results(self, bid):
        for q in reversed(self.batches[bid]):       # results can arrive in any order
            cid = q["custom_id"]
            if cid in self.error:
                result = {"type": "errored", "error": {"type": "error", "request_id": None, "error": {
                    "type": "invalid_request_error", "message": "bad parameter"}}}
            else:
                key = self.other(cid) if cid in self.wrong else self.keys[cid]
                text = str(key) if cid.startswith("easy") else f"ANSWER: {key}"
                msg = Message.model_validate({
                    "id": "m", "type": "message", "role": "assistant", "model": q["params"]["model"],
                    "content": [{"type": "thinking", "thinking": "", "signature": "s"},
                                {"type": "text", "text": text}],
                    "stop_reason": "end_turn", "stop_sequence": None,
                    "usage": {"input_tokens": 100, "output_tokens": 50,
                              "output_tokens_details": {"thinking_tokens": 40}}})
                result = {"type": "succeeded", "message": msg.model_dump()}
            yield MessageBatchIndividualResponse.model_validate({"custom_id": cid, "result": result})


class AnswersTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        for target, name, value in ((answers, "RAW", self.dir / "raw"),
                                    (answers, "STATE", self.dir / "state.json")):
            p = mock.patch.object(target, name, value)
            p.start()
            self.addCleanup(p.stop)

    def go(self, fake, budget=6.0, command=answers.cmd_go):
        client = SimpleNamespace(messages=SimpleNamespace(batches=fake))
        client.with_options = lambda **kw: client
        out = io.StringIO()
        with mock.patch.dict("os.environ", {"ANTHROPIC_API_KEY": "fake"}), \
                mock.patch.object(anthropic, "Anthropic", lambda **kw: client), \
                mock.patch("builtins.input", lambda _: "y"), contextlib.redirect_stdout(out):
            code = command(SimpleNamespace(budget=budget, poll_interval=0))
        return code, out.getvalue()

    def test_full_run(self):
        wrong = {"easy__t-0500", "compute__c-010", "hard__h-020"}
        fake = FakeBatches(wrong=wrong)
        code, out = self.go(fake)
        self.assertEqual(code, 0)
        self.assertEqual([len(b) for b in fake.batches.values()], [5, 1400])
        rows = answers.read_jsonl(answers.raw_path("cheap", "full", "batch"))
        self.assertEqual(len({r["id"] for r in rows}), 1400)
        self.assertEqual({r["id"] for r in rows if not r["correct"]}, wrong)
        # 1,405 requests x (100 in + 50 out) at $0.05 / $0.25 per 1M
        self.assertAlmostEqual(answers.committed(answers.load_state()), 1405 * 17.5e-6, places=9)
        self.assertEqual(len(answers.read_jsonl(answers.raw_path("cheap", "full", "requests"))), 1400)
        # a rerun submits nothing new
        self.go(fake)
        self.assertEqual(len(fake.batches), 2)

    def test_request_parameters(self):
        fake = FakeBatches()
        self.go(fake)
        for q in fake.batches["msgbatch_1"]:
            self.assertRegex(q["custom_id"], r"^[a-zA-Z0-9_-]{1,64}$")
            self.assertEqual(set(q["params"]), {"model", "max_tokens", "system", "messages",
                                                "output_config"})
            self.assertEqual(q["params"]["model"], "claude-haiku-5-5")
            self.assertEqual(q["params"]["output_config"], {"effort": "medium"})

    def test_same_prompts_as_thinking(self):
        params = {q["custom_id"]: q["params"] for q in
                  [{"custom_id": it["id"], "params": it} for it in answers.all_items()]}
        for task in answers.TASKS:
            for it in answers.load(task):
                self.assertEqual((params[f"{task}__{it['id']}"]["system"],
                                  params[f"{task}__{it['id']}"]["user"]), (it["system"], it["user"]))

    def test_calibrate(self):
        wrong = {"long__cal-001", "long__cal-024", "long__cal-240"}
        fake = FakeBatches(wrong=wrong)
        code, out = self.go(fake, budget=3.0, command=answers.cmd_calibrate)
        self.assertEqual(code, 0)
        self.assertEqual([len(b) for b in fake.batches.values()], [240])
        rows = answers.read_jsonl(answers.raw_path("cheap", "calibrate", "batch"))
        self.assertEqual({r["id"] for r in rows if not r["correct"]}, wrong)
        self.assertEqual({r["level"] for r in rows}, {1, 2, 3})
        self.assertRegex(out, r"power_digit_sum +7/8 .* 8/8 .* 7/8 ")

    def test_mmlu(self):
        ids = [it["id"] for it in answers.items_for("mmlu")]
        fake = FakeBatches(wrong=set(ids[:30]), error={ids[40]})
        code, out = self.go(fake, budget=5.0, command=answers.cmd_mmlu)
        self.assertEqual(code, 0)
        rows = answers.read_jsonl(answers.raw_path("cheap", "mmlu", "batch"))
        self.assertEqual({r["id"] for r in rows if not r["correct"]}, {*ids[:30], ids[40]})
        self.assertIn("31 wrong: 30 chose another letter, 0 cut off, 0 refused, 1 failed, 0 gave", out)

    def seed_haiku_misses(self, n=77):
        items = answers.items_for("mmlu")
        answers.write_jsonl(answers.raw_path("cheap", "mmlu", "batch"),
                            [{"id": it["id"], "correct": i >= n} for i, it in enumerate(items)])
        return {it["id"] for it in items[:n]}

    def test_opus_sample(self):
        missed = self.seed_haiku_misses()
        items = answers.items_for("sample")
        self.assertEqual(items, answers.items_for("sample"))        # same draw every time
        self.assertEqual(len({i["id"] for i in items}), 40)
        groups = {g: [i for i in items if i["group"] == g] for g in ("random", "miss")}
        self.assertEqual([len(g) for g in groups.values()], [20, 20])
        self.assertTrue({i["id"] for i in groups["miss"]} <= missed)
        self.assertEqual(sum(i["task"] == "mmlu" for i in groups["random"]), 10)

        wrong = {groups["miss"][0]["id"], groups["random"][0]["id"]}
        fake = FakeBatches(wrong=wrong)
        code, out = self.go(fake, budget=12.0, command=answers.cmd_opus_sample)
        self.assertEqual(code, 0)
        self.assertEqual([len(b) for b in fake.batches.values()], [40, 40])
        self.assertEqual([{q["params"]["output_config"]["effort"] for q in b}
                          for b in fake.batches.values()], [{"low"}, {"high"}])
        self.assertEqual({q["params"]["model"] for b in fake.batches.values() for q in b},
                         {"claude-opus-5-5"})
        self.assertEqual(out.count("19/20        19/20"), 2)
        # 80 requests x (100 in + 50 out) at Opus's $2 / $10 per 1M
        self.assertAlmostEqual(answers.committed(answers.load_state()), 80 * 700e-6, places=9)

    def test_opus_sample_counts_both_batches_against_budget(self):
        self.seed_haiku_misses()
        fake = FakeBatches()
        with self.assertRaisesRegex(SystemExit, "strong_high/sample. not submitted"):
            self.go(fake, budget=7.0, command=answers.cmd_opus_sample)
        self.assertEqual(len(fake.batches), 1)

    def test_opus_full(self):
        fake = FakeBatches(wrong={"mmlu__" + q["id"] for q in answers.mmlu.load()[:80]})
        self.go(fake)                                                       # Haiku on the 1,400
        self.go(fake, command=answers.cmd_mmlu)                             # 80 misses
        fake.wrong = {"mmlu__" + q["id"] for q in answers.mmlu.load()[:10]}
        self.go(fake, budget=12.0, command=answers.cmd_opus_sample)
        before = len(fake.batches)

        # interrupted after the first group is submitted: the rerun picks it up, nothing is sent twice
        with mock.patch.object(answers, "wait", side_effect=KeyboardInterrupt), \
                self.assertRaises(KeyboardInterrupt):
            self.go(fake, budget=30.0, command=answers.cmd_opus_full)
        code, out = self.go(fake, budget=30.0, command=answers.cmd_opus_full)
        self.assertEqual(code, 0)
        for effort in ("low", "high"):
            sent = [q["custom_id"] for b in fake.batches.values() for q in b
                    if q["params"]["output_config"]["effort"] == effort]
            self.assertEqual((len(sent), len(set(sent))), (1900, 1900))
        for requests in list(fake.batches.values())[before:]:               # each group's worst case fits
            self.assertLess(sum(q["params"]["max_tokens"] for q in requests) * 10 / 1e6, 30.0)
        self.assertRegex(out, r"all +1900 +1820 +1890 +1890 +1820 +70 +10\n")

    def test_opus_full_resends_failed_requests(self):
        fake = FakeBatches(wrong={"mmlu__" + q["id"] for q in answers.mmlu.load()[:80]})
        for budget, command in ((6.0, answers.cmd_go), (6.0, answers.cmd_mmlu), (12.0, answers.cmd_opus_sample)):
            self.go(fake, budget=budget, command=command)
        fake.error = set(fake.keys)                                         # e.g. the account has no credit
        with self.assertRaisesRegex(SystemExit, "every request in the group failed"):
            self.go(fake, budget=30.0, command=answers.cmd_opus_full)
        fake.error = ()
        code, _ = self.go(fake, budget=30.0, command=answers.cmd_opus_full)
        self.assertEqual(code, 0)
        self.assertEqual([len(answers.answers_for(c)) for c in answers.CONFIGS], [1900] * 3)

    def test_next_group_respects_room(self):
        items = [answers.opus_cap(it) for it in answers.mmlu_items()]
        group = answers.next_group("strong_low", items, 1.0)
        self.assertEqual(len(group), 6)                                     # $0.16 each at worst
        self.assertEqual(answers.next_group("strong_low", items, 0.1), [])

    def test_budget_counts_earlier_spend(self):
        answers.save_state({"full": {"status": "submitted", "worst_case_usd": 2.0, "batch_id": "b"}})
        fake = FakeBatches()
        with self.assertRaisesRegex(SystemExit, "over the"):
            self.go(fake, budget=3.0, command=answers.cmd_calibrate)
        self.assertEqual(fake.batches, {})

    def test_budget_stops_full_batch(self):
        fake = FakeBatches()
        with self.assertRaisesRegex(SystemExit, "over the"):
            self.go(fake, budget=1.0)
        self.assertEqual(len(fake.batches), 1)      # the test batch fits, the full one doesn't

    def test_budget_cannot_exceed_total_cap(self):
        fake = FakeBatches()
        with self.assertRaisesRegex(SystemExit, "over the experiment's"):
            self.go(fake, budget=30.01)
        self.assertEqual(fake.batches, {})

    def test_failed_test_batch_stops_run(self):
        fake = FakeBatches(error={"hard__h-001"})
        code, out = self.go(fake)
        self.assertEqual(code, 1)
        self.assertIn("bad parameter", out)
        self.assertEqual(len(fake.batches), 1)

    def test_rejected_submit_can_be_retried(self):
        resp = httpx2.Response(400, request=httpx2.Request("POST", "https://example.test"))
        with self.assertRaisesRegex(SystemExit, "HTTP 400"):
            self.go(FakeBatches(fail=anthropic.BadRequestError("nope", response=resp, body=None)))
        self.assertEqual(answers.load_state(), {})

    def test_lost_submit_is_not_repeated(self):
        lost = anthropic.APIConnectionError(request=httpx2.Request("POST", "https://example.test"))
        with self.assertRaises(anthropic.APIConnectionError):
            self.go(FakeBatches(fail=lost))
        fake = FakeBatches()
        with self.assertRaisesRegex(SystemExit, "may exist"):
            self.go(fake)
        self.assertEqual(fake.batches, {})

    def test_missing_result_counts_as_wrong(self):
        items = answers.items_for("test")
        rows = answers.enrich([], items, answers.CONFIGS["cheap"])
        self.assertEqual([r["status"] for r in rows], ["missing"] * 5)
        self.assertFalse(any(r["correct"] for r in rows))
        self.assertEqual(len(answers.problems(rows)), 5)


if __name__ == "__main__":
    unittest.main()
