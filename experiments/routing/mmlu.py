"""MMLU-Pro questions for the routing experiment: a seeded random sample, and letter grading.

    python experiments/routing/mmlu.py sample     # write data/mmlu.jsonl (500 questions, seed 103)
    python experiments/routing/mmlu.py show       # print 5 of them

MMLU-Pro (TIGER-Lab, MIT licence, https://huggingface.co/datasets/TIGER-Lab/MMLU-Pro) is a public
set of 12,032 multiple-choice questions with up to 10 options. It is used because Haiku 5.5 makes
almost no real mistakes on the experiments/thinking items or on long_dataset.py's calculations.
The sample is drawn before any model sees it and every sampled question is kept. Rows come from
Hugging Face's dataset viewer API, which must report the pinned revision.
"""
import argparse
import json
import random
import re
import time
from pathlib import Path

import httpx2  # installed with the anthropic SDK

HERE = Path(__file__).resolve().parent
DATA = HERE / "data" / "mmlu.jsonl"
REVISION = "b189ec765aa7ed75c8acfea42df31fdae71f97be"
ROWS_URL = ("https://datasets-server.huggingface.co/rows?dataset=TIGER-Lab%2FMMLU-Pro"
            "&config=default&split=test&offset={}&length=100")
TOTAL = 12_032
SAMPLE, SEED = 500, 103
LETTERS = "ABCDEFGHIJ"
SYSTEM = ("Answer the multiple-choice question. Reply with only one line in the form "
          "ANSWER: <letter> . Give one letter and nothing else.")

_ANSWER_RE = re.compile(r"ANSWER\s*[:：][\s*(]*([A-J])(?![ \t]*[A-Za-z'’])", re.IGNORECASE)


def parse_letter(text: str | None) -> str | None:
    """Letter on the last 'ANSWER:' line, or a reply that is nothing but a letter."""
    text = (text or "").strip()
    hits = _ANSWER_RE.findall(text) or re.findall(r"\A[*(]*([A-Ja-j])[*).]*\Z", text)
    return hits[-1].upper() if hits else None


def grade(item: dict, text: str | None) -> dict:
    """Same fields as experiments/thinking/tasks.grade."""
    letter = parse_letter(text)
    return {"parsed": letter, "correct": letter == item["key"], "fell_for_trap": None}


def user_prompt(q: dict) -> str:
    return q["question"] + "\n\n" + "\n".join(f"{a}. {o}" for a, o in zip(LETTERS, q["options"]))


def load() -> list[dict]:
    return [json.loads(line) for line in DATA.read_text().splitlines()]


def _page(offset: int) -> list[dict]:
    for attempt in range(6):
        try:
            r = httpx2.get(ROWS_URL.format(offset), timeout=30)
            r.raise_for_status()
            break
        except httpx2.HTTPError:
            if attempt == 5:
                raise
            time.sleep(5 * 2 ** attempt)
    if r.headers.get("X-Revision") != REVISION:
        raise SystemExit(f"dataset revision is {r.headers.get('X-Revision')}, not {REVISION}")
    body = r.json()
    if body["num_rows_total"] != TOTAL or body.get("partial"):
        raise SystemExit(f"expected {TOTAL} rows, got {body['num_rows_total']}")
    return body["rows"]


def cmd_sample() -> None:
    if DATA.exists():
        raise SystemExit(f"{DATA} already exists; delete it to draw the sample again.")
    picks = random.Random(SEED).sample(range(TOTAL), SAMPLE)
    rows = {}
    for offset in sorted({i // 100 * 100 for i in picks}):
        for r in _page(offset):
            assert not r["truncated_cells"], r["row_idx"]
            rows[r["row_idx"]] = r["row"]
        time.sleep(0.3)
    out = []
    for i in picks:
        q = rows[i]
        assert q["answer"] == LETTERS[q["answer_index"]] and q["answer_index"] < len(q["options"])
        out.append({"id": f"m-{q['question_id']}", "row": i, "category": q["category"], "src": q["src"],
                    "question": q["question"], "options": q["options"], "answer": q["answer"]})
    DATA.parent.mkdir(parents=True, exist_ok=True)
    DATA.write_text("".join(json.dumps(q) + "\n" for q in out))
    print(f"wrote {len(out)} questions to {DATA}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=["sample", "show"])
    if ap.parse_args().command == "sample":
        cmd_sample()
    else:
        for q in load()[:5]:
            print(f"[{q['id']}] {q['category']}\n{user_prompt(q)}\nkey: {q['answer']}\n")
