"""Log-space building blocks. Standard library only.

Everything the package decides rests on the functions in this file, so each one is checked against
brute force in ``tests/test_math.py``.
"""

from __future__ import annotations

from math import exp, inf, lgamma, log

__all__ = [
    "log_beta",
    "log_beta_tail",
    "log_dirichlet_mixture",
    "log_falling",
    "log_upper_half",
    "max_log_lik",
]


def log_beta(a: float, b: float) -> float:
    return lgamma(a) + lgamma(b) - lgamma(a + b)


def _betacf(a: float, b: float, x: float) -> float:
    """Continued fraction for the incomplete beta function (modified Lentz)."""
    tiny = 1e-300
    c = 1.0
    d = 1.0 - (a + b) * x / (a + 1.0)
    d = 1.0 / (d if abs(d) > tiny else tiny)
    h = d
    for m in range(1, 1000):
        m2 = 2 * m
        num = m * (b - m) * x / ((a - 1.0 + m2) * (a + m2))
        d = 1.0 + num * d
        d = 1.0 / (d if abs(d) > tiny else tiny)
        c = 1.0 + num / c
        c = c if abs(c) > tiny else tiny
        h *= d * c
        num = -(a + m) * (a + b + m) * x / ((a + m2) * (a + 1.0 + m2))
        d = 1.0 + num * d
        d = 1.0 / (d if abs(d) > tiny else tiny)
        c = 1.0 + num / c
        c = c if abs(c) > tiny else tiny
        step = d * c
        h *= step
        if abs(step - 1.0) < 1e-14:
            break
    return h


def log_beta_tail(a: float, b: float, x: float) -> float:
    """log P(X > x) for X ~ Beta(a, b), accurate far into the tail."""
    if x <= 0.0:
        return 0.0
    if x >= 1.0:
        return -inf
    front = a * log(x) + b * log(1.0 - x) - log_beta(a, b)
    if x > (a + 1.0) / (a + b + 2.0):
        return front + log(_betacf(b, a, 1.0 - x) / b)
    lower = exp(front) * _betacf(a, b, x) / a
    return log(max(1.0 - lower, 1e-300))


def log_upper_half(wins: float, losses: float, prior: float) -> float:
    """log P(theta > 1/2) after ``wins`` and ``losses`` under a symmetric Beta(prior, prior)."""
    return log_beta_tail(prior + wins, prior + losses, 0.5)


def log_falling(n: int, k: int) -> float:
    """log of n (n-1) ... (n-k+1); minus infinity when fewer than k items exist."""
    if k == 0:
        return 0.0
    if n < k:
        return -inf
    return lgamma(n + 1) - lgamma(n - k + 1)


def log_dirichlet_mixture(w: int, l: int, s: int, aw: float, as_: float) -> float:
    """log probability of one particular sequence with w wins, l losses and s ties,
    averaged over win/loss/tie rates drawn from Dirichlet(aw, aw, as_)."""
    a0 = 2 * aw + as_
    t = w + l + s
    return (
        lgamma(a0)
        - lgamma(a0 + t)
        + lgamma(aw + w)
        - lgamma(aw)
        + lgamma(aw + l)
        - lgamma(aw)
        + lgamma(as_ + s)
        - lgamma(as_)
    )


def max_log_lik(n: int, w: int, l: int, s: int, d: int) -> float:
    """Best log-likelihood of the observed sequence among all full benchmarks of ``n`` tasks whose
    final margin (A-only solves minus B-only solves) is exactly ``d``.

    Tasks are revealed without replacement, so a benchmark with ``a`` A-only, ``b`` B-only and ``c``
    tied tasks gives the sequence probability  [a]_w [b]_l [c]_s / [n]_t  (falling factorials).
    With a = b + d and c = n - 2b - d this is log-concave in b, so an integer ternary search is exact.
    """
    lo = max(l, w - d, 0, -d)
    hi = (n - d - s) // 2
    if lo > hi:
        return -inf

    def f(b: int) -> float:
        return log_falling(b + d, w) + log_falling(b, l) + log_falling(n - 2 * b - d, s)

    while hi - lo > 2:
        m = (lo + hi) // 2
        if f(m) < f(m + 1):
            lo = m + 1
        else:
            hi = m
    return max(f(b) for b in range(lo, hi + 1)) - log_falling(n, w + l + s)
