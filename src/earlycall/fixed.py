"""One-shot statistics for finished runs: the numbers to report when nobody peeked."""

from __future__ import annotations

from math import comb, sqrt
from statistics import NormalDist

__all__ = ["mcnemar_exact", "paired_interval", "paired_mean", "tasks_needed"]


def mcnemar_exact(wins: int, losses: int) -> float:
    """Two-sided exact McNemar p-value from the tasks only one side solved."""
    n = wins + losses
    if n == 0:
        return 1.0
    k = min(wins, losses)
    return min(1.0, 2 * sum(comb(n, i) for i in range(k + 1)) / 2**n)


def paired_interval(wins: int, losses: int, n: int, level: float = 0.95) -> tuple[float, float]:
    """Interval for the difference of two paired proportions (Agresti-Min adjusted Wald)."""
    if n <= 0:
        raise ValueError("n must be positive")
    z = NormalDist().inv_cdf(0.5 + level / 2)
    w, l, m = wins + 0.5, losses + 0.5, n + 2.0
    d = (w - l) / m
    half = z * sqrt(max(w + l - (w - l) ** 2 / m, 0.0)) / m
    return max(-1.0, d - half), min(1.0, d + half)


def tasks_needed(gap: float, disagree: float, power: float = 0.8, alpha: float = 0.05) -> int:
    """Tasks for a one-shot paired test to detect a true gap of ``gap`` when the two systems differ
    on a fraction ``disagree`` of tasks (Connor 1987)."""
    if not 0 < gap <= 1:
        raise ValueError("gap must be in (0, 1]")
    if disagree < gap:
        raise ValueError("two systems cannot differ by more than the share of tasks they disagree on")
    nd = NormalDist()
    za, zb = nd.inv_cdf(1 - alpha / 2), nd.inv_cdf(power)
    n = (za * sqrt(disagree) + zb * sqrt(max(disagree - gap * gap, 0.0))) ** 2 / gap**2
    return int(n) + 1


def paired_mean(diffs: list[float], level: float = 0.95, draws: int = 20_000, seed: int = 0) -> tuple[float, float, float]:
    """(p, low, high) for the mean of fractional differences: a sign-flip test and a normal interval."""
    import random

    n = len(diffs)
    mean = sum(diffs) / n
    if n < 2:
        return 1.0, -1.0, 1.0
    se = sqrt(sum((d - mean) ** 2 for d in diffs) / (n - 1) / n)
    z = NormalDist().inv_cdf(0.5 + level / 2)
    rnd = random.Random(seed)
    moving = [abs(d) for d in diffs if d]
    seen = abs(sum(diffs)) - 1e-12
    hits = 0
    for _ in range(draws):
        bits = rnd.getrandbits(max(len(moving), 1))
        t = 0.0
        for d in moving:
            t += d if bits & 1 else -d
            bits >>= 1
        hits += abs(t) >= seen
    return (hits + 1) / (draws + 1), max(-1.0, mean - z * se), min(1.0, mean + z * se)
