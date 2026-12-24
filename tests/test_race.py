import math
import random

import pytest

from earlycall import Race
from earlycall.race import _Discrete


def replay(diffs, **kw):
    r = Race(**kw)
    for d in diffs:
        v = r.update(max(d, 0), max(-d, 0))
        if v.decided:
            return v
    return r.verdict()


def exact_ville(n, a, b, alpha):
    """Exact probability of ever calling 'A' on a benchmark with a A-only and b B-only tasks,
    summed over all random orders by dynamic programming. No simulation involved."""
    bar = math.log(2 / alpha)
    c = n - a - b
    here = {(0, 0, 0): 1.0}
    called = 0.0
    for t in range(n):
        nxt = {}
        for (w, l, s), p in here.items():
            for left, dw, dl, ds in ((a - w, 1, 0, 0), (b - l, 0, 1, 0), (c - s, 0, 0, 1)):
                if left:
                    k = (w + dw, l + dl, s + ds)
                    nxt[k] = nxt.get(k, 0.0) + p * left / (n - t)
        here = {}
        for (w, l, s), p in nxt.items():
            if _Discrete(n, alpha, w, l, s, []).log_e(+1) >= bar:
                called += p
            else:
                here[w, l, s] = p
    return called


@pytest.mark.parametrize("alpha", [0.05, 0.2, 0.5])
@pytest.mark.parametrize("n,a,b", [(12, 4, 4), (12, 3, 4), (20, 8, 8), (20, 10, 10), (30, 5, 5), (30, 12, 12), (31, 9, 10)])
def test_wrong_call_probability_is_bounded_exactly(n, a, b, alpha):
    """No simulation: every possible order is accounted for. A never leads, so any 'A' call is wrong."""
    assert exact_ville(n, a, b, alpha) <= alpha / 2 + 1e-12


def test_benchmark_answer_is_exact_once_everything_has_run():
    rnd = random.Random(3)
    for _ in range(60):
        n = rnd.randint(1, 40)
        d = [rnd.choice([-1, 0, 0, 1]) for _ in range(n)]
        r = Race(n=n, alpha=1e-9)
        for x in d:
            v = r.update(max(x, 0), max(-x, 0))
        want = "A" if sum(d) > 0 else "B" if sum(d) < 0 else "close"
        assert v.call == want
        assert v.low == v.high == pytest.approx(sum(d) / n)


def test_impossible_comeback_is_called_at_any_alpha():
    r = Race(n=10, alpha=1e-9)
    for _ in range(6):
        v = r.update(1, 0)
    assert v.call == "A"


def test_symmetry():
    rnd = random.Random(5)
    for target in ("benchmark", "population"):
        d = [rnd.choice([-1, 0, 1, 1]) for _ in range(80)]
        x, y = Race(n=100, target=target), Race(n=100, target=target)
        for v in d:
            p = x.update(max(v, 0), max(-v, 0))
            q = y.update(max(-v, 0), max(v, 0))
        assert p.log_e_a == pytest.approx(q.log_e_b)
        assert p.low == pytest.approx(-q.high)


@pytest.mark.parametrize("target", ["benchmark", "population"])
def test_interval_covers_final_margin_at_every_step(target):
    """Coverage must hold simultaneously over the whole run, not just at one look."""
    rnd = random.Random(11)
    n, misses, reps = 90, 0, 150
    for _ in range(reps):
        pop = [1] * 18 + [-1] * 11 + [0] * (n - 29)
        truth = sum(pop) / n
        order = pop[:] if target == "benchmark" else [rnd.choice(pop) for _ in range(n)]
        rnd.shuffle(order)
        r = Race(n=n, alpha=0.1, target=target)
        for i, d in enumerate(order):
            v = r.update(max(d, 0), max(-d, 0))
            if i % 10 == 9:
                lo, hi = v.interval
                if not lo - 1e-9 <= truth <= hi + 1e-9:
                    misses += 1
                    break
    assert misses / reps <= 0.1 + 0.05


@pytest.mark.parametrize("target", ["benchmark", "population"])
def test_fractional_scores_keep_the_error_rate(target):
    rnd = random.Random(2)
    n, wrong, reps = 100, 0, 300
    for _ in range(reps):
        xs = [rnd.random() for _ in range(n // 2)]
        pairs = [(x, 0.5) for x in xs] + [(1 - x, 0.5) for x in xs]  # margin exactly zero
        if target == "population":
            pairs = [rnd.choice(pairs) for _ in range(n)]
        rnd.shuffle(pairs)
        v = Race(n=n, alpha=0.1, target=target).extend(pairs[:-1])
        wrong += v.call in ("A", "B")
    assert wrong / reps <= 0.1 + 0.035


def test_fractional_scores_find_a_real_difference():
    rnd = random.Random(4)
    r = Race(n=400, target="benchmark")
    v = r.extend((min(1, rnd.random() * 0.6 + 0.35), rnd.random() * 0.7) for _ in range(400))
    assert v.call == "A" and v.seen < 200


def test_switching_to_fractional_midway_replays_history():
    a, b = Race(n=50, target="population"), Race(n=50, target="population", binary=False)
    seq = [(1, 0), (1, 1), (0, 1), (0.5, 0.25), (1, 0)]
    for s in seq:
        va, vb = a.update(*s), b.update(*s)
    assert (va.log_e_a, va.low) == (vb.log_e_a, vb.low)


def test_a_call_is_never_taken_back():
    r = Race(n=80)
    while not r.update(1, 0).decided:
        assert r.seen < 30
    for _ in range(40):
        v = r.update(0, 1)
    assert v.call == "A"


def test_close_call_needs_a_margin():
    rnd = random.Random(8)
    d = [1] * 10 + [-1] * 10 + [0] * 480
    rnd.shuffle(d)
    v = replay(d, n=500, margin=0.03)
    assert v.call == "close" and v.seen < 500 and max(abs(v.low), abs(v.high)) < 0.03


def test_bad_input_is_rejected():
    with pytest.raises(ValueError):
        Race()
    with pytest.raises(ValueError):
        Race(n=5, alpha=0)
    r = Race(n=1)
    with pytest.raises(ValueError):
        r.update(2, 0)
    r.update(1, 0)
    with pytest.raises(ValueError):
        r.update(1, 0)


def test_interval_is_exactly_the_margins_not_ruled_out():
    """Against a scan of every margin, for every reachable state of a small benchmark."""
    from math import log

    from earlycall._math import log_dirichlet_mixture, max_log_lik

    n = 24
    for w in range(0, 15):
        for l in range(0, 15 - w):
            for s in (0, 1, 4, 9):
                t = w + l + s
                if not 0 < t < n:
                    continue
                race = Race(n=n)
                for a, b in [(1, 0)] * w + [(0, 1)] * l + [(1, 1)] * s:
                    v = race.update(a, b)
                bar = log_dirichlet_mixture(w, l, s, 1.0, 8.0) - log(1 / 0.05)
                fit = [d for d in range(-n, n + 1) if max_log_lik(n, w, l, s, d) > bar]
                assert (round(v.low * n), round(v.high * n)) == (fit[0], fit[-1]), (w, l, s)


@pytest.mark.parametrize("n", [30, 100, 500])
def test_a_call_and_its_interval_never_disagree(n):
    """At the moment A is called, a final margin of zero or less must be outside the interval."""
    rng = random.Random(n)
    calls = 0
    for _ in range(60):
        race = Race(n=n)
        p = rng.uniform(0.1, 0.5)
        for _ in range(n - 1):
            u = rng.random()
            v = race.update(*((1, 0) if u < p else (0, 1) if u < p + 0.08 else (1, 1)))
            if v.decided:
                calls += 1
                assert (v.low > 0) if v.call == "A" else (v.high < 0), v
                break
    assert calls > 20
