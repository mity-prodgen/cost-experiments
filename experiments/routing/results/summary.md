# Routing results

Can a cheap model decide which questions need an expensive one, and what do its mistakes cost?

**Short answer:** one of the two routers was worth using. It let Haiku answer everything, had Haiku rate its confidence in each answer, and sent the doubtful ones to Opus at low effort. That came within two right answers of using Opus low for everything, at about half the API cost. It kept 37% of the gain a perfect router would have made over all Opus low. Most of the rest went on sending Opus questions that Haiku had already got right.

Many answer keys turned out to be questionable, according to two separate reviews. Without those questions, the router still clearly beats using Opus low for everything. Its lead over using Haiku for everything is less certain (see "Do the answer keys hold up?").

## Setup

- **Questions:** 1,900 in total: 1,000 support tickets to classify, 400 calculations and 500 MMLU-Pro exam questions. Half (TUNE) chose the routers' thresholds. All results below are from the other half (TEST, 950 questions).
- **Models:** Haiku 5.5 at medium effort, and Opus 5.5 at low and high effort.
- **Router A** reads only the question and rates its difficulty from 1 to 10. Hard questions go to Opus.
- **Router B** reads the question and Haiku's answer, and rates its confidence in the answer from 1 to 10. Doubtful questions go to Opus, so Haiku is paid for every time.
- Both routers are Haiku 5.5. Each ran three times, and results are averages of the three.
- **Total loss** is API cost at standard prices plus $0.10 for every wrong answer. The $0.10 is an assumption, set before any router ran. Cost per right answer can't be used to choose thresholds, because it treats a wrong answer as free, so sending everything to Haiku always wins.

## Main result

| Strategy (TEST, 950 questions) | Right | API cost | Sent to Opus | Total loss |
|---|---|---|---|---|
| All Opus high | 910 | $2.29 | 100% | $6.29 |
| All Haiku | 892 | $0.08 | 0% | $5.88 |
| Router B, Haiku then Opus high | 908.3 | $1.29 | 36% | $5.46 |
| Router A, Haiku or Opus low | 911.7 | $1.23 | 28% | $5.06 |
| All Opus low | 920 | $1.82 | 100% | $4.82 |
| **Router B, Haiku then Opus low** | **918.3** | **$0.87** | **36%** | **$4.04** |
| Perfect router | 925 | $0.22 | 3% | $2.72 |

- **Router B with Opus low beat all Opus low by $0.79** (95% interval $0.54 to $1.00) and all Haiku by $1.85 ($0.73 to $2.98).
- **Router A did not beat all Opus low.** It was $0.24 worse, which is within the margin of error (from $0.32 better to $0.87 worse).
- **Opus low was the better fallback.** With Opus high, which was the original plan, neither router beat all Opus low. Opus high cost 25% more than Opus low and got 10 fewer questions right, though that accuracy gap comes from questionable answer keys (see below).
- **Both routers did better than chance.** Sending the same share of questions to Opus low at random gave a loss of $5.58 at Router A's rate and $5.51 at Router B's.
- **Choosing only between Opus low and high wasn't worth it.** On the TEST half, high effort never fixed a question that low effort got wrong, so Router A's effort-only version could only add cost ($5.24).

## Where the gap goes

A perfect router's loss would be $2.72. This is what each router lost on top of that:

| Cause | Router A to Opus low | Router B to Opus low |
|---|---|---|
| Hard questions left with Haiku | $0.91 | $0.16 |
| Easy questions sent to Opus: extra API cost | $0.88 | $0.45 |
| Easy questions sent to Opus: right answers turned wrong | $0.40 | $0.50 |
| Router calls | $0.11 | $0.13 |
| Unwinnable questions sent to Opus | $0.04 | $0.07 |
| Hard questions sent to Opus, above the perfect cost | $0.00 | $0.02 |
| **Total gap** | **$2.35** | **$1.32** |

An easy question is one Haiku got right. A hard one is one Haiku got wrong and Opus got right at either setting. An unwinnable one was wrong at every setting.

- **Router B missed 1.7 of the 33 hard questions; Router A missed 9.3.** Seeing the answer made hard questions much easier to spot, even though most of Haiku's calculation and exam answers had no working to check.
- **Router B's main mistake was caution.** It sent 294 of 892 easy questions to Opus. That cost $0.45 in extra calls, and 5 right answers became wrong.
- **The router calls themselves were cheap**, at about $0.13 per 1,000 questions.

## When routing pays

The best choice depends on what a wrong answer costs you. Thresholds were chosen again on TUNE for each value:

| Cost of a wrong answer | Lowest loss on TEST |
|---|---|
| Up to $0.02 | All Haiku |
| $0.03 to $0.50 | Router B, Haiku then Opus low |
| $0.70 and up | All Opus low |

These are the tested values, so the switch happens somewhere between them.

It also depends on the workload. Total loss on TEST, at $0.10 per wrong answer:

| Workload | Questions | All Haiku | All Opus low | Router B to Opus low | Perfect |
|---|---|---|---|---|---|
| Tickets only | 500 | $1.71 | $1.78 | $1.67 | $1.41 |
| Calculations only | 200 | $0.22 | $0.64 | $0.18 | $0.04 |
| MMLU-Pro only | 250 | $3.95 | $2.40 | $2.19 | $1.27 |
| 90/10 tickets/calculations | 550 | $1.81 | $1.96 | $1.75 | $1.42 |
| 70/30 tickets/calculations | 660 | $1.83 | $2.29 | $1.73 | $1.35 |
| 50/50 tickets/calculations | 400 | $0.63 | $1.05 | $0.54 | $0.34 |
| 90/10 tickets/MMLU-Pro | 550 | $2.52 | $2.18 | $2.02 | $1.64 |
| 70/30 tickets/MMLU-Pro | 710 | $4.65 | $3.52 | $3.26 | $2.35 |
| 50/50 tickets/MMLU-Pro | 500 | $4.46 | $3.14 | $2.87 | $1.77 |

On tickets and calculations there was almost nothing to route: only 5 hard questions among 700. There, Router B's advantage over all Haiku is too small to rely on.

## Do the answer keys hold up?

Many don't. Two AI reviews checked them after the runs:

- **Claude Opus 5.5** checked every calculation and MMLU-Pro question that at least one setting got wrong (94 questions), including those where only Opus was marked wrong. It judged tickets by template. It is also one of the models tested, and it could see the models' answers.
- **Gemini 4 Hydrogen** (high effort) checked those 94, the other 6 hard questions and 20 controls that every setting got right. The 120 questions were shuffled and unlabelled. It was told to answer each one before opening the keys, and it was not given Claude's verdicts or the models' answers.

| Verdict on the 65 hard questions | Claude | Gemini | Both agree |
|---|---|---|---|
| The key holds up | 29 | 36 | 25 |
| Debatable: another answer is reasonable, or facts are missing | 26 | 17 | 12 |
| Flawed: the key is wrong, or another option is just as right | 10 | 12 | 9 |

The two gave the same verdict on 91 of the 120 questions. Gemini cleared none of the 25 keys Claude called flawed: it called 24 flawed and one debatable. It questioned one of the 20 controls. Most disagreements were over keys Claude called debatable and Gemini accepted, often calculations that rely on an unstated value.

Flawed keys also explain many of the 22 MMLU-Pro questions that every setting "missed": 12 according to Claude and 15 according to Gemini. For example, one key says halving a wire's diameter and doubling its length gives 4 times the resistance. It gives 8 times, which is what all three settings answered.

This is the TEST result with the doubtful questions removed, using the original thresholds. "Either" removes a question if at least one review doubted its key:

| Questions kept | Review | Number | Hard | All Haiku | All Opus low | Router B to Opus low |
|---|---|---|---|---|---|---|
| As reported | | 950 | 33 | $5.88 | $4.82 | **$4.04** |
| Without flawed keys | Either | 935 | 25 | $4.48 | $4.06 | **$3.21** |
| Without flawed or debatable keys | Claude | 887 | 16 | $1.67 | $1.75 | **$0.89** |
| | Gemini | 889 | 15 | $1.87 | $2.06 | **$1.20** |
| | Either | 883 | 12 | $1.27 | $1.73 | **$0.86** |
| Worst case for routing: only doubtful hard questions removed | Claude | 933 | 16 | $4.18 | $4.76 | **$3.90** |
| | Gemini | 932 | 15 | $4.08 | $4.75 | **$3.90** |
| | Either | 929 | 12 | **$3.78** | $4.74 | $3.88 |

- **The lead over all Opus low holds in every case.** Router B with Opus low was $0.79 to $0.87 better, and the 95% interval never included zero.
- **The lead over all Haiku depends on the keys.** It was $1.85 as reported. Without flawed or debatable keys it was $0.79 (Claude's verdicts), $0.67 (Gemini's, with the interval only just above zero) or $0.41 (either, which could be chance). In the worst case it was $0.28 or $0.18, and with either review's doubts removed all Haiku was $0.10 better. None of those three differences was clear.
- **Routing starts to pay a little later.** With the thresholds fixed, Router B beat all Haiku from about $0.03 per wrong answer as reported. Without flawed or debatable keys that rises to $0.04 (Claude), $0.05 (Gemini) or $0.06 (either). In the harshest worst case it is $0.12.
- **Opus high was not really less accurate than Opus low.** Without flawed or debatable keys, they got 885 and 886 right by Claude's verdicts and 883 and 885 by Gemini's. High effort still cost more for no gain.
- **Opus low was still the better fallback.** Router B with Opus high also beat all Opus low without flawed or debatable keys, by $0.51 on Claude's verdicts ($0.06 to $0.83) and $0.37 on Gemini's, which could be chance.

Claude's verdicts were written down before their effect on the results was worked out. No person has checked either review, and the reviews can be wrong too. Both called the key to `mmlu__m-2146` (the best predictor of job performance) flawed, but a [later paper](https://www.cambridge.org/core/product/A20984B138319E3D432E643978BF026D/core-reader) supports that key, so "debatable" is probably fairer. The verdict was left as written. The question is in the TUNE half, so it doesn't affect the TEST losses above. Both reviews are in `../data/`, with reasons: `key_review.csv` and `key_review_gemini.csv`.

## Is the confidence score meaningful?

Yes. Router B's scores separated Haiku's good answers from its bad ones (TEST, all three runs):

| Confidence | Scores | Haiku was right |
|---|---|---|
| 1 to 5 | 170 | 58% |
| 6 | 188 | 79% |
| 7 | 229 | 90% |
| 8 | 449 | 95% |
| 9 | 1,230 | 98.7% |
| 10 | 583 | 99.5% |

It was too pessimistic at the low end: at a score of 1 to 5, Haiku was still right more often than not. That is part of why so many easy questions went to Opus. The best threshold on TUNE was 9, so anything scored 8 or lower was escalated.

The three runs agreed closely. Router B's total loss with Opus low ranged from $3.99 to $4.07.

## Caveats

- **Few hard questions.** TEST has 33, and 28 of them are MMLU-Pro. The intervals above cover the choice of questions, but not a different threshold choice or new answers from the models. Each model answered each question once.
- **Opus low was added as a fallback after Phase 1** showed it beating Opus high. Those Phase 1 results included the TEST half. The change was fixed before any router ran, and TUNE alone would have led to the same choice.
- **MMLU-Pro was added because Haiku made too few mistakes** on the original 1,400 questions (37) to test a router. Those questions are public, so the models may have seen some of them in training.
- **Many answer keys are questionable**, as described above, and only AI models have reviewed them. Apart from the 20 controls, questions that every setting got right were not reviewed, because they can't favor one setting over another on accuracy.
- **The perfect router is a ceiling, not a target.** It knows every answer in advance, including lucky ones.
- **Two Router B replies had no score** (one was cut off, one refused) out of 5,700. They were sent to Opus, as decided in advance.
- Costs use standard list prices. The runs used the Batch API at half price. Batch totals are in `strategies.csv`.

## Files

| File | Contents |
|---|---|
| `strategies.csv` | Every strategy, workload and half: accuracy, cost, cost per right answer, share sent to Opus |
| `mistakes.csv` | Hard questions kept, easy questions escalated and what that wasted; unwinnable ones counted separately |
| `gap.csv` | The gap to the perfect router, split by cause |
| `sweep.csv` | Every threshold from 1 to 10 on both halves |
| `calibration.csv` | Router scores against how often Haiku was right |
| `variance.csv` | Each of the three runs, with mean and standard deviation |
| `uncertainty.csv` | 95% intervals for the difference from all Opus low and from all Haiku |
| `break_even.csv` | Total loss at each cost per wrong answer |
| `key_review.csv` | The main comparison with questionable answer keys removed, for each review, either and both |
| `items.csv`, `split.csv`, `router_scores.csv` | Per-question results, the TUNE/TEST split and all router scores |
| `state.json` | Batch ids, dates and spend |
