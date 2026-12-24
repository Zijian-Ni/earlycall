# earlycall

**Stop paying for evals that are already decided.**

English | [简体中文](README.zh-CN.md) | [Live demo](https://zijian-ni.github.io/earlycall/)

An election desk does not wait for the last ballot, and it does not guess either. earlycall does the same for A/B evals of models, prompts and agents. It watches results come in and names the winner once the remaining tasks cannot plausibly change it.

![Two SWE-bench Verified submissions, called after 181 of 500 tasks](docs/assets/race.png)

The band is where the final margin can still land. When it clears zero, stop.

- **Guaranteed.** The chance of ever naming a wrong winner is at most 5% (or whatever you set), however often you look. Checking `p < 0.05` after every task does not give you that: with two *identical* systems it announced a winner 23% of the time in our simulation. earlycall: 2.9%.
- **Works with what you have.** Point it at a results file that is still being written. No SDK, no rewrite, no dependencies.
- **Honest when it is close.** If two systems are two tasks apart, it says "open" and keeps going.

## Install

```bash
pip install git+https://github.com/Zijian-Ni/earlycall
```

Python 3.10 or newer. Standard library only.

## Use

### Follow an eval that is already running

Your harness appends one line per finished task:

```json
{"task": "django-11099", "arm": "old", "score": 1}
{"task": "django-11099", "arm": "new", "score": 0}
```

```console
$ earlycall watch results.jsonl --n 500 --order order.txt --exec "pkill -f my-eval"
181/500 tasks   old ahead by 8.8 points so far
final margin will land between +0.2 and +18.2 points (old minus new)
-18.2 ────────────────────┼████████████████████ +18.2
CALLED  old beats new. 319 of 500 tasks not needed.
```

`order.txt` lists the task ids in the order they were launched, which must be random: `earlycall shuffle tasks.txt > order.txt`. [Why this matters](#the-one-rule).

### Let it launch the tasks

```bash
earlycall run --tasks tasks.txt --jobs 8 \
  --arm small="./solve.sh small {task}" \
  --arm medium="./solve.sh medium {task}" \
  --arm large="./solve.sh large {task}"
```

Any command works. Exit status 0 means solved, or use `--score last-line` to print a score from 0 to 1. Losers are dropped as soon as they are beaten, running jobs that no longer matter are stopped, and an interrupted run resumes from its log.

### Compare two finished runs

```console
$ earlycall compare trae.json sonar.json --n 500
500 paired tasks
  trae    78.8%   only it solved 31
  sonar   79.2%   only it solved 33
  difference +0.4 points, 95% interval -2.7 to +3.5, p = 0.9
These 500 tasks do not separate them. If the true gap is 0.4 points, about 62,789 tasks would.
```

In CI, `--gate` fails the build only when the second run is clearly worse, and `--format markdown` is ready for a pull request comment:

```yaml
- run: earlycall compare baseline.json candidate.json --gate --format markdown >> "$GITHUB_STEP_SUMMARY"
```

### Plan before you spend

```console
$ earlycall plan --gap 3 --n 500 --cost 0.8
True gap 3 points, systems disagree on 20% of tasks
  one fixed run, no peeking: 1,742 tasks for 80% power
  benchmark of 500 tasks with early calling: 419 on average, 465 in a slow case
  at 0.8 per run: 800 for everything, 670 on average with early calling
```

### From Python

```python
from earlycall import Race

race = Race(n=500)
for task in shuffled_tasks:
    verdict = race.update(run(old, task), run(new, task))
    if verdict.decided:
        break
print(verdict.call, verdict.seen, verdict.interval)   # 'A', 181, (0.002, 0.182)
```

`Field(["a", "b", "c"], n=500)` races more than two.

## Reads

| Source | Notes |
| --- | --- |
| [Inspect](https://inspect.aisi.org.uk) logs | `.json`, and `.eval` archives. Archives compressed with zstd need Python 3.14, or `inspect log dump` first. Epochs are averaged |
| [promptfoo](https://www.promptfoo.dev) | `promptfoo eval -o out.json`; each provider is one system |
| SWE-bench | evaluation reports and leaderboard `results.json`; pass `--n`, they list solved tasks only |
| Anything else | JSONL, JSON or CSV with a task and a score. Unusual column names: `--task-field`, `--score-field`, `--arm-field` |

## What it saves, on real results

We replayed all pairs among the top 50 of [SWE-bench Verified](https://github.com/SWE-bench/experiments) from their published per-task results, 4,816 races in random order.

| Final gap | Tasks needed (median of 500) | Average saving |
| --- | ---: | ---: |
| 1 to 4 tasks | 498 | 1% |
| 5 to 9 | 489 | 4% |
| 10 to 19 | 429 | 20% |
| 20 to 39 | 266 | 49% |
| 40 or more | 123 | 73% |
| **All pairs** | **301** | **40%** |

One of the 4,816 calls named the wrong side. Stopping at the first `p < 0.05` on the same races named the wrong side 25 times.

The same data has a second lesson. In the top 40, **none of the 39 neighbouring pairs can be told apart** (exact McNemar, 5%), and first place cannot be told apart from ranks 2 to 8. Neighbours are close by construction, so this is no flaw in the benchmark. It is a reason not to read one rank as "better". [See every submission's range](https://zijian-ni.github.io/earlycall/#ranks-h).

Reproduce: `python studies/swebench/replay.py` and `python studies/aa_test.py`.

## The one rule

**Tasks must be in random order, and counted in the order they were launched.**

With parallel workers, quick tasks finish first, and quick tasks tend to be easy. If one system shines on easy tasks, counting by completion hands it an early win it does not deserve. `earlycall run` handles this. For `watch`, pass `--order`.

Two more things to know:

- By default the question is "who wins *these* n tasks?". For "who is better on tasks *like* these?", use `--target population`. It needs more evidence, and it is the right question before shipping.
- `compare` is for finished runs. Running it again and again on a growing file is the peeking problem all over.

[METHOD.md](METHOD.md) has the maths, the assumptions, what was checked and how, and related work.

## Development

```bash
pip install -e ".[dev]" && pytest          # error rates are verified exactly, not only by simulation
node --test docs/test/stats.test.mjs       # the website's port must match Python
```

Loaders for other harnesses are welcome. Please include a real output file as a test fixture.

## Licence

MIT. SWE-bench results belong to their authors; this repository stores only which tasks each submission solved. The project is independent and not affiliated with SWE-bench or any listed team.
