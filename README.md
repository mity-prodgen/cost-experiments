# AI cost experiments

A series of experiments that test claims about AI costs with real API runs. Each one has its own
README with the setup, results, checks and rerun commands.

This repo was renamed from `batch-processing-test`.

| Experiment | Question tested | Short answer | Post |
|---|---|---|---|
| 1. [Batch](experiments/batch/README.md) | What does a workload cost through the batch APIs versus standard calls? | Half as much at Anthropic, OpenAI and Google. Each batch of 1,000 finished in under 4 minutes. | [Batch APIs at half price](https://mitys.substack.com/p/batch-apis-same-1000-requests-half) |
| 2. [Thinking](experiments/thinking/README.md) | Does more thinking buy accuracy? | On long calculations, yes, for 2 to 5 cents per extra right answer until accuracy nears 100%. On simple tickets, no. | [Does thinking buy accuracy?](https://mitys.substack.com/p/does-more-thinking-buy-accuracy) |
| 2. [Cost per right answer](experiments/thinking/README.md) (same runs) | Is the cheapest model per token also the cheapest per correct answer? | No. Gemini had the lowest token prices but wasn't cheapest per right answer on any of the four tasks. | [Does thinking buy accuracy?](https://mitys.substack.com/p/does-more-thinking-buy-accuracy) |
| 3. [Fable vs Opus token use](experiments/fable-probe/README.md) | Does Fable 5.2 spend more tokens than Opus 5.5? | About the same overall at default settings, but about 1.5 times as many on coding. | [Fable 5.2 vs Opus 5.5 token use](https://mitys.substack.com/p/does-fable-spend-more-tokens-than) |
| 4. [Caching](experiments/caching/README.md) | Does prompt caching stack with the batch discount? | Yes. Together they cut costs 92 to 95% at Anthropic and OpenAI. At Gemini, few requests hit the cache. | [Batch plus prompt caching](https://mitys.substack.com/p/does-prompt-caching-stack-with-batch) |
| 5. [Routing](experiments/routing/README.md) | What do mistakes cost when a router picks the model and effort level? | Letting Haiku answer first and sending its unsure answers to Opus had the lowest total cost, counting 10 cents per wrong answer. | [Let the cheap model answer first](https://mitys.substack.com/p/let-the-cheap-model-answer-first) |

These are the results of single runs on specific workloads. The experiment READMEs give the limits.

## Setup

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

API keys are read from environment variables and never written to disk:

```bash
export ANTHROPIC_API_KEY=...
export OPENAI_API_KEY=...
export GEMINI_API_KEY=...      # GOOGLE_API_KEY also works
```

You only need keys for the providers an experiment uses. The batch experiment skips a provider
without a key, so you can run them one at a time. Gemini batch needs a paid-tier key.

## Layout

The batch experiment's code is in the main folder because later experiments reuse it.

```
run.py         experiment 1: estimate, confirm, sync sample, submit, poll, save
providers.py   the three provider clients and the shared prompt
report.py      summary.md from recorded results + prices.yaml
dataset.py     synthetic ticket generator
prices.yaml    models and per-token prices (and cache rates), with sources
data/, results/          experiment 1's tickets and outputs
experiments/batch/       experiment 1's README
experiments/thinking/    experiment 2: run.py, configs.py, tasks.py, analyze.py, *_dataset.py, checks/
experiments/fable-probe/ experiment 3: v1 pilot (probe.py) and v2 (v2/probe2.py, PLAN.md, checks/)
experiments/caching/     experiment 4: run.py, arms.py, costing.py, summarize.py, data/guidelines.md, checks/
experiments/routing/     experiment 5: answers.py, analysis.py, routers.py, outputs.py, key_review.py, prompts/, tests/
```

## License

MIT. See [LICENSE](LICENSE).
