"""Sequential comparison of two (or more) systems on the same tasks.

Two questions are easy to confuse, so callers pick one explicitly:

``benchmark``
    "If I finished all n tasks, who would be ahead?"  The benchmark is a fixed, finite list and we
    reveal it in random order. Evidence grows quickly near the end and the answer is exact at n.

``population``
    "Is A better on tasks *like* these?"  The tasks are a sample from something larger. This is the
    question behind "should we ship it", and it can stay open even after every task has run.

The guarantee is the same for both: under a random task order, the chance of *ever* announcing a
wrong winner is at most ``alpha``, no matter how often you look or when you stop.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from math import exp, inf, log
from typing import Iterable, Literal, Sequence

from ._math import log_beta, log_dirichlet_mixture, log_upper_half, max_log_lik

Target = Literal["benchmark", "population"]
Call = Literal["A", "B", "close", "open"]

LOG2 = log(2.0)


class Verdict:
    """State of the race after ``seen`` tasks. Cheap to create; the interval is computed on first use."""

    __slots__ = ("alpha", "call", "log_e_a", "log_e_b", "losses", "n", "seen", "target", "total", "wins", "_iv", "_test")

    def __init__(self, race: "Race", call: Call, test: "_Discrete | _Bounded", log_e_a: float, log_e_b: float) -> None:
        self.call: Call = call
        self.seen: int = race.seen
        self.n: int | None = race.n
        self.wins: int = race._pos
        self.losses: int = race._neg
        self.total: float = race._sum
        self.alpha: float = race.alpha
        self.target: Target = race.target
        self.log_e_a = log_e_a
        self.log_e_b = log_e_b
        self._test = test
        self._iv: tuple[float, float] | None = None

    @property
    def decided(self) -> bool:
        return self.call != "open"

    @property
    def ties(self) -> int:
        return self.seen - self.wins - self.losses

    @property
    def lead(self) -> float:
        """Observed margin so far, A minus B, per task seen."""
        return self.total / self.seen if self.seen else 0.0

    @property
    def interval(self) -> tuple[float, float]:
        """Where the final margin (benchmark) or the true margin (population) can still land.
        Valid at every look simultaneously, with probability at least 1 - alpha."""
        if self._iv is None:
            self._iv = self._test.interval()
        return self._iv

    @property
    def low(self) -> float:
        return self.interval[0]

    @property
    def high(self) -> float:
        return self.interval[1]

    @property
    def p_value(self) -> float:
        """Anytime-valid two-sided p-value."""
        return min(1.0, 2.0 * exp(-max(self.log_e_a, self.log_e_b, 0.0)))

    def __repr__(self) -> str:
        of = f"/{self.n}" if self.n else ""
        return f"Verdict(call={self.call!r}, seen={self.seen}{of}, wins={self.wins}, losses={self.losses}, ties={self.ties})"


@dataclass
class Race:
    """Paired race between A and B.

    >>> r = Race(n=500)
    >>> r.update(1, 0).call          # A solved the task, B did not
    'open'

    Scores must lie in [0, 1]. As long as every task is a clean win, loss or tie the exact discrete
    test is used. The first fractional difference switches the race to a betting test for bounded
    differences, which replays everything seen so far.
    """

    n: int | None = None
    alpha: float = 0.05
    target: Target = "benchmark"
    margin: float = 0.0
    """If positive, also call the race "close" once |final margin| < margin is established."""
    binary: bool | None = None
    """True insists on clean outcomes, False uses the betting test from the start, None adapts."""
    _diffs: list[float] = field(default_factory=list, repr=False)
    _pos: int = field(default=0, repr=False)
    _neg: int = field(default=0, repr=False)
    _sum: float = field(default=0.0, repr=False)
    _called: Call | None = field(default=None, repr=False)

    def __post_init__(self) -> None:
        if not 0.0 < self.alpha < 1.0:
            raise ValueError("alpha must be between 0 and 1")
        if self.target not in ("benchmark", "population"):
            raise ValueError("target must be 'benchmark' or 'population'")
        if self.target == "benchmark" and (self.n is None or self.n < 1):
            raise ValueError("target='benchmark' needs n, the total number of tasks")
        if not 0.0 <= self.margin < 1.0:
            raise ValueError("margin must be in [0, 1)")

    def update(self, a: float, b: float) -> Verdict:
        """Record one task. Feed tasks in the order they were *scheduled*, not the order they
        finished: fast tasks finish first and are rarely a random sample."""
        for v in (a, b):
            if not 0.0 <= v <= 1.0:
                raise ValueError(f"scores must be in [0, 1], got {v!r}")
        if self.n is not None and len(self._diffs) >= self.n:
            raise ValueError(f"already saw all {self.n} tasks")
        d = float(a) - float(b)
        if d not in (-1.0, 0.0, 1.0):
            if self.binary:
                raise ValueError("binary=True but got a fractional difference")
            self.binary = False
        self._diffs.append(d)
        self._pos += d > 0
        self._neg += d < 0
        self._sum += d
        return self.verdict()

    def extend(self, pairs: Iterable[tuple[float, float]], *, stop: bool = True) -> Verdict:
        """Feed many tasks; by default stop at the first call."""
        v = None
        for a, b in pairs:
            v = self.update(a, b)
            if stop and v.decided:
                break
        return v if v is not None else self.verdict()

    @property
    def seen(self) -> int:
        return len(self._diffs)

    def verdict(self) -> Verdict:
        n = self.n if self.target == "benchmark" else None
        test: _Discrete | _Bounded
        if self.binary is False:
            test = _Bounded(n, self.alpha, self._diffs, self.seen)
        else:
            test = _Discrete(n, self.alpha, self._pos, self._neg, self.seen - self._pos - self._neg, self._diffs)
        ea, eb = test.log_e(+1), test.log_e(-1)
        bar = log(2.0 / self.alpha)
        # An announced call stands: later noise cannot revoke a guarantee that already held.
        call: Call = self._called or ("A" if ea >= bar else "B" if eb >= bar else "open")
        if call == "open":
            if n is not None and self.seen == n:
                # Everything has run, so the benchmark question is answered by counting.
                call = "A" if self._sum > 1e-9 else "B" if self._sum < -1e-9 else "close"
            elif self.margin > 0:
                low, high = test.interval()
                if -self.margin < low and high < self.margin:
                    call = "close"
        if call != "open":
            self._called = call
        return Verdict(self, call, test, ea, eb)


class _Discrete:
    """Exact test when every task is a win, a loss or a tie."""

    # Dirichlet(1, 1, 8): no opinion about who wins, and an expectation that two serious systems agree
    # on about 80% of tasks. This only affects how fast a race is called, never the error guarantee.
    AW = 1.0
    AS = 8.0

    def __init__(self, n: int | None, alpha: float, w: int, l: int, s: int, diffs: list[float]) -> None:
        self.n, self.alpha, self.w, self.l, self.s = n, alpha, w, l, s
        self.diffs = diffs

    def log_e(self, sign: int) -> float:
        w, l, s = (self.w, self.l, self.s) if sign > 0 else (self.l, self.w, self.s)
        if w <= l:
            return -inf  # no evidence for the side that is not ahead
        # Bets are placed only on the hypothesis being argued for (theta > 1/2), hence log 2 + tail.
        tilt = LOG2 + log_upper_half(w, l, self.AW)
        if self.n is None:
            # Ties say nothing about direction, and under the null discordant tasks are at best fair
            # coin flips, so this is a likelihood ratio against 1/2.
            return tilt + log_beta(self.AW + w, self.AW + l) - log_beta(self.AW, self.AW) + (w + l) * LOG2
        # Null: the final margin is <= 0. The likelihood is M-concave in the benchmark's composition
        # and peaks outside the null (w > l), so its maximum over the null sits at margin 0 or -1.
        null = max(max_log_lik(self.n, w, l, s, 0), max_log_lik(self.n, w, l, s, -1))
        if null == -inf:
            return inf  # the other side can no longer catch up
        return tilt + log_dirichlet_mixture(w, l, s, self.AW, self.AS) - null

    def interval(self) -> tuple[float, float]:
        n, w, l, s = self.n, self.w, self.l, self.s
        if n is None:
            return _Bounded(None, self.alpha, self.diffs, w + l + s).interval()
        if w + l + s == 0:
            return -1.0, 1.0
        rest = n - (w + l + s)
        first, last = w - l - rest, w - l + rest
        if rest == 0:
            return first / n, last / n
        bar = log_dirichlet_mixture(w, l, s, self.AW, self.AS) - log(1.0 / self.alpha)

        def fits(d: int) -> bool:
            return max_log_lik(n, w, l, s, d) > bar

        def alive(d: int) -> bool:
            # Neighbouring margins differ in parity, which can make the likelihood zigzag. Pairs of
            # them do not, so search on pairs and settle the last task below.
            return fits(d) or fits(d + 1)

        mid = min(max(round((w - l) * n / (w + l + s)), first), last)
        lo, hi = first, mid
        while lo < hi:
            m = (lo + hi) // 2
            if alive(m):
                hi = m
            else:
                lo = m + 1
        low = lo if fits(lo) or lo == last else lo + 1
        lo, hi = mid, last
        while lo < hi:
            m = (lo + hi + 1) // 2
            if alive(m - 1):
                lo = m
            else:
                hi = m - 1
        high = lo if fits(lo) or lo == first else lo - 1
        return low / n, high / n


class _Bounded:
    """Betting test for differences in [-1, 1], after Waudby-Smith & Ramdas.

    Wealth starts at 1 and is multiplied by 1 + lam * (d - m) at each task, where m is the largest
    mean the next difference can have under the null. For a finite benchmark, m is updated for what
    has already been drawn.
    """

    def __init__(self, n: int | None, alpha: float, diffs: list[float], k: int) -> None:
        self.n, self.alpha, self.diffs, self.k = n, alpha, diffs, k

    def _wealth(self, xs: Sequence[float], mu: float) -> float:
        """log wealth against 'the mean is <= mu', betting that it is larger."""
        n = self.n
        total = 0.0
        logk = 0.0
        # Predictable plug-in bet: running mean and variance, each with one weak pseudo-observation.
        mean, sq = 0.0, 0.25
        for i, x in enumerate(xs):
            m = mu if n is None else (n * mu - total) / (n - i)
            if m < -1.0 - 1e-12:
                return inf  # the null would need an impossible remainder
            if m < 1.0:
                edge = mean - m
                if edge > 0:
                    lam = min(edge / (sq / (i + 1) + edge * edge), 0.5 / max(1.0 + m, 1e-9))
                    logk += log(1.0 + lam * (x - m))
            total += x
            mean = total / (i + 2)
            sq += (x - mean) ** 2
        if n is not None and total - (n - len(xs)) > n * mu + 1e-9:
            return inf  # even losing every remaining task leaves the mean above mu
        return logk

    def _xs(self, sign: int) -> list[float]:
        return [sign * x for x in self.diffs[: self.k]]

    def log_e(self, sign: int) -> float:
        return self._wealth(self._xs(sign), 0.0)

    def interval(self) -> tuple[float, float]:
        if not self.k:
            return -1.0, 1.0
        if self.n == self.k:
            m = sum(self._xs(1)) / self.k
            return m, m
        bar = log(2.0 / self.alpha)
        lo = self._edge(self._xs(1), bar)
        hi = -self._edge(self._xs(-1), bar)
        return lo, hi

    def _edge(self, xs: list[float], bar: float) -> float:
        """Smallest mean not yet ruled out. Wealth falls as mu rises, up to the observed mean."""
        lo, hi = -1.0, sum(xs) / len(xs)
        if self._wealth(xs, lo) < bar:
            return lo
        for _ in range(20):
            mid = (lo + hi) / 2
            if self._wealth(xs, mid) < bar:
                hi = mid
            else:
                lo = mid
        return lo
