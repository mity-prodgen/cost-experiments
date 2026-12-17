You are checking whether the answer keys in a question set are correct. Some keys may be wrong and some may be fine. Don't assume either, and don't aim for any particular number of errors.

Files in this folder:
- questions.jsonl: 120 questions, with fields id, instructions, question
- keys.jsonl: the official answer for each id

Use only these two files. Don't look for other files about this project. You may search the web for facts, laws, formulas or source texts, but don't look up these questions, their dataset (MMLU-Pro) or published answers to them.

STEP 1: Answer without the keys
Don't open keys.jsonl yet. Work through every question yourself. The "instructions" field was written for another model: use it to see what kind of answer is expected and, for support tickets, which categories are allowed, but ignore its limits on showing your work. Use code for anything that can be calculated or counted.

Write my_answers.csv with these columns:
id, my_answer, other_defensible_answers, confidence (high/medium/low), working (one or two sentences)

Finish all 120 rows before step 2. Don't change this file afterwards.

STEP 2: Judge the keys
Now open keys.jsonl. Give each key one verdict:
- ok: the key is correct and clearly the best answer.
- debatable: a reasonable expert could choose another answer, or the question leaves out facts needed to settle it.
- flawed: the key is wrong, or another option is just as correct.

Rules:
- If your answer differs from the key, work the question again from scratch before deciding. You may be the one who is wrong.
- If your answer matches the key, still check whether another option is equally correct.
- Call a key flawed only if you can show why, with a calculation, a source or a clear argument. If you only suspect it, use debatable.
- A badly worded question is still ok if one answer is clearly best.
- Judge each question on its own merits.

Write verdicts.csv with these columns:
id, key, my_answer, verdict, best_answer, confidence (high/medium/low), reason (one or two specific sentences), source (URL or "calculation", if used)

STEP 3: Check and report
Confirm with code that both files have exactly 120 rows, one for each id, and that every verdict is ok, debatable or flawed. Then report:
- how many keys got each verdict
- every flawed key, with the reason
- any question you couldn't settle, and why

Don't guess to fill a gap. If you couldn't work something out, say so in the reason and set confidence to low.
