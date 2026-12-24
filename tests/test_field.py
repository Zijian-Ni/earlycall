import random

import pytest

from earlycall import Field


def test_drops_losers_and_finds_the_winner():
    rnd = random.Random(1)
    f = Field(["s", "m", "l"], n=300)
    rate = {"s": 0.3, "m": 0.5, "l": 0.8}
    for _ in range(300):
        s = f.update({a: float(rnd.random() < rate[a]) for a in f.active})
        if s.decided:
            break
    assert s.winner == "l" and s.seen < 150 and {d[0] for d in s.dropped} == {"s", "m"}


def test_family_wide_error_rate_when_all_systems_are_equal():
    """Four systems with the same final score: dropping any of them is a mistake."""
    rnd = random.Random(7)
    n, k, reps, bad = 60, 4, 400, 0
    for _ in range(reps):
        cols = [[1.0] * 30 + [0.0] * 30 for _ in range(k)]
        for c in cols:
            rnd.shuffle(c)
        f = Field(list("abcd"), n=n, alpha=0.2)
        for i in range(n - 1):  # at n the finite benchmark is counted exactly
            if f.update({a: cols[j][i] for j, a in enumerate("abcd") if a in f.active}).dropped:
                bad += 1
                break
    assert bad / reps <= 0.2 + 0.04


def test_input_checks():
    with pytest.raises(ValueError):
        Field(["a"], n=5)
    with pytest.raises(ValueError):
        Field(["a", "a"], n=5)
    with pytest.raises(ValueError):
        Field(["a", "b"], n=5).update({"a": 1})
