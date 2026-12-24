# Method

This page states what is guaranteed, under which assumptions, and how it is computed. The code follows it closely: `src/earlycall/_math.py` and `src/earlycall/race.py` are about 400 lines together.

## Setup

Two systems, A and B, run on the same tasks. Each task gives a difference `d = score(A) - score(B)`. With pass/fail scoring `d` is a win (+1), a loss (-1) or a tie (0). Tasks are processed in a uniformly random order that was fixed before any result was seen.

## Two questions

**Benchmark** (default). There are `n` tasks and we want to know who leads after all of them. The benchmark is a finite urn with `a` wins, `b` losses and `c = n - a - b` ties, and we draw without replacement. A wins if `a > b`.

**Population**. The tasks are a sample from a larger source, and we want to know who is better on that source. Ties carry no information about direction, so under "A is not better" each discordant task is a win with probability at most 1/2.

The first question gets easier as the run nears its end and is answered exactly at `n`. The second may stay open forever.

## The test

For the claim "A leads", compare two explanations of the results so far.

- *Alternative*: win, loss and tie rates drawn from Dirichlet(1, 1, 8), restricted to win rate > loss rate. Averaging over them gives the sequence a probability `m`.
- *Null*: any benchmark with `a <= b`. Give it its best shot: `L = max over a <= b of [a]_w [b]_l [c]_s / [n]_t`, with falling factorials and `w`, `l`, `s` wins, losses and ties among `t` tasks.

The evidence is `e = m / L`. For the true benchmark, `m / L(truth)` is a non-negative martingale with mean 1, and `L >= L(truth)` whenever the null holds, so by Ville's inequality

> P(e ever reaches 1/δ) ≤ δ.

Both directions are tested, each at `δ = alpha / 2`. The chance of *ever* naming a wrong winner is therefore at most `alpha`, whenever and however often you look.

**Finding the maximum.** For a fixed final margin `a - b`, the likelihood is log-concave in `b`, so an integer ternary search is exact. Over the whole null, the log-likelihood is a separable concave function on the lattice simplex (M-concave). When A is ahead its peak lies outside the null, and moving one task between categories changes the margin by at most 2, so the constrained maximum sits at margin 0 or -1. `tests/test_math.py` checks both facts against full enumeration.

**The prior** affects speed, never validity. Dirichlet(1, 1, 8) expects two serious systems to agree on about 80% of tasks.

**Projected final margin.** The interval contains every final margin whose best explanation is not yet rejected at level `alpha`. It is valid at all looks simultaneously. Its two-sided mixture is the average of the two one-sided ones, so whenever A or B is called, a margin of zero is already outside the interval.

**Population.** The same construction with a Beta(1, 1) prior on the discordant win rate, restricted to above 1/2, against a fair coin. Its interval comes from the betting test below, so near the threshold the call and the interval can differ slightly.

## Fractional scores

If any difference is not -1, 0 or 1, the race switches to a betting test for bounded means (Waudby-Smith and Ramdas). Wealth starts at 1 and is multiplied by `1 + λ(d - m)` per task, where `λ` depends only on earlier tasks and `m` is the largest mean the next difference can have under the null. For a finite benchmark, `m` is updated for what has been drawn. Average repeated runs of a task before feeding them in: the task is the independent unit.

## More than two systems

Every pair gets its own race at level `alpha / pairs`. A system is dropped as soon as any other still in the race has beaten it. By the union bound, all pairwise statements hold together with probability at least `1 - alpha`.

## Assumptions that matter

1. **Random order.** A sorted, grouped or curated order voids the guarantee.
2. **Counted as scheduled.** With parallel workers, quick tasks finish first, and quick tasks are not a random sample. `earlycall run` holds finished results back until every task scheduled earlier is in. `earlycall watch` does the same when given `--order`.
3. **One result per task and system.** Retrying only the failures of one side is a different comparison.
4. **For the population question**, tasks should be close to independent draws. Many tasks from one repository are not. Prefer the benchmark question there.

## What was checked

| Claim | How |
| --- | --- |
| Wrong-call probability ≤ alpha / 2 per side | Exact, by dynamic programming over all orders, for several small benchmarks and levels |
| Null maximum, mixture, beta tail | Against brute force |
| Interval endpoints | Against a scan of every margin, for every state of a small benchmark |
| Interval coverage at every look | Simulation |
| Family-wise error with four equal systems | Simulation |
| JavaScript port | 320 golden vectors from Python |

## Known limits

- The bound is conservative. In 4,816 replays between top-50 SWE-bench Verified submissions, one call was wrong. Part of that slack is the price of allowing unlimited looks.
- In exact ties (740 replays of 37 tied pairs) a winner was named early 3 times. That is the error the guarantee is about.
- `compare` is a one-shot test. Do not run it repeatedly on a growing file; that is what `watch` is for.

## Related work

Sequential testing goes back to Wald (1945), and the anytime-valid view to Robbins, Ville and, recently, Ramdas, Grünwald, Vovk and Shafer. Confidence sequences for sampling without replacement are due to Waudby-Smith and Ramdas (2020). Work on evals from 2026 includes [Stop Guessing When to Stop Testing](https://arxiv.org/abs/2607.08522), [Resolution Diagnostics for Paired LLM Evaluation](https://arxiv.org/abs/2605.30315), [Rank Confidence Sequences](https://arxiv.org/abs/2609.32211) and [Anytime-Valid LLM Evaluation with Cost-Aware Adaptive Generation Depth](https://arxiv.org/abs/2612.17256).

Other open tools close to this one, worth a look: [wald](https://docs.rs/crate/wald) (anytime-valid early stopping for evals and drift monitors, in Rust and Python) and [evalsig](https://github.com/vtensor/evalsig) (release gates, power analysis and sequential testing on common eval formats). earlycall concentrates on one case: a paired race on a fixed benchmark, where running out of tasks is itself evidence, with results counted in launch order.
