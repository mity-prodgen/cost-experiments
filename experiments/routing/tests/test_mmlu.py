"""Letter parsing and the fixed MMLU-Pro sample. Offline."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import mmlu  # noqa: E402


class MmluTest(unittest.TestCase):
    def test_parse_letter(self):
        for text, want in {
            "ANSWER: C": "C", "answer: c": "C", "**ANSWER: D**": "D", "ANSWER: **D**": "D",
            "ANSWER: (E)": "E", "ANSWER: F. 48": "F", "ANSWER: J.": "J", "G": "G", "(h)": "H",
            "ANSWER: A\nWait, no.\nANSWER: B": "B",
            "": None, None: None, "ANSWER: Because": None, "ANSWER: K": None, "ANSWER: I don't know": None, "I think so": None,
            "ANSWER: 4": None, "A 115-volt motor": None,
        }.items():
            self.assertEqual(mmlu.parse_letter(text), want, text)

    def test_sample(self):
        qs = mmlu.load()
        self.assertEqual(len({q["id"] for q in qs}), mmlu.SAMPLE)
        for q in qs:
            self.assertIn(q["answer"], mmlu.LETTERS[:len(q["options"])])
            self.assertTrue(mmlu.grade({"key": q["answer"]}, f"ANSWER: {q['answer']}")["correct"])


if __name__ == "__main__":
    unittest.main()
