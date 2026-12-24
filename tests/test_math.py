"""Check every closed form against brute force."""

import itertools
import math
import random

import pytest

from earlycall._math import log_beta_tail, log_dirichlet_mixture, log_falling, max_log_lik


def seq_lik(n, a, b, w, l, s):
    """Probability of one ordered sequence from an urn with a wins, b losses, n-a-b ties."""
    p, left = 1.0, [a, b, n - a - b]
    if min(left) < 0:
        return 0.0
    t = 0
    for kind, k in enumerate((w, l, s)):
        for _ in range(k):
            if left[kind] <= 0:
                return 0.0
            p *= left[kind] / (n - t)
            left[kind] -= 1
            t += 1
    return p


@pytest.mark.parametrize("n", [1, 2, 5, 11])
def test_max_log_lik_matches_enumeration(n):
    for w, l, s in itertools.product(range(n + 1), repeat=3):
        if w + l + s > n:
            continue
        for d in range(-n, n + 1):
            best = max((seq_lik(n, b + d, b, w, l, s) for b in range(n + 1) if 0 <= b + d and 2 * b + d <= n), default=0.0)
            got = max_log_lik(n, w, l, s, d)
            assert (math.exp(got) if got > -math.inf else 0.0) == pytest.approx(best, rel=1e-9, abs=1e-15), (n, w, l, s, d)


@pytest.mark.parametrize("n", [3, 8, 11])
def test_null_maximum_sits_on_the_boundary(n):
    """The composite null 'final margin <= 0' may be reduced to margins 0 and -1 when w > l."""
    for w, l, s in itertools.product(range(n + 1), repeat=3):
        if w + l + s > n or w <= l:
            continue
        everything = max(seq_lik(n, a, b, w, l, s) for a in range(n + 1) for b in range(a, n + 1 - a))
        edge = max(max_log_lik(n, w, l, s, 0), max_log_lik(n, w, l, s, -1))
        assert (math.exp(edge) if edge > -math.inf else 0.0) == pytest.approx(everything, rel=1e-9, abs=1e-15)


def test_mixture_is_a_probability_distribution_over_sequences():
    for t in range(0, 8):
        total = sum(
            math.exp(log_dirichlet_mixture(seq.count(0), seq.count(1), seq.count(2), 0.5, 1.0))
            for seq in itertools.product(range(3), repeat=t)
        )
        assert total == pytest.approx(1.0, rel=1e-12)


def test_beta_tail_against_binomial_identity():
    # For integers, P(Beta(a, b) > x) = P(Binomial(a+b-1, x) <= a-1)
    rnd = random.Random(1)
    for _ in range(400):
        a, b, x = rnd.randint(1, 60), rnd.randint(1, 60), rnd.uniform(0.02, 0.98)
        m = a + b - 1
        exact = math.fsum(math.comb(m, k) * x**k * (1 - x) ** (m - k) for k in range(a))
        assert math.exp(log_beta_tail(a, b, x)) == pytest.approx(exact, rel=1e-9)


def test_beta_tail_extreme_values_stay_finite():
    v = log_beta_tail(3, 900, 0.5)
    assert v < -500 and math.isfinite(v)
    assert log_beta_tail(900, 3, 0.5) == pytest.approx(0.0, abs=1e-12)


def test_log_falling():
    assert log_falling(5, 0) == 0
    assert log_falling(3, 4) == -math.inf
    assert math.exp(log_falling(10, 3)) == pytest.approx(720)
