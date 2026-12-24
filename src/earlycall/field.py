"""Racing more than two systems: drop each one as soon as something else has clearly beaten it."""

from __future__ import annotations

from dataclasses import dataclass, field
from itertools import combinations
from typing import Mapping

from .race import Race, Target, Verdict

__all__ = ["Field", "FieldState"]


@dataclass(frozen=True)
class FieldState:
    active: tuple[str, ...]
    dropped: tuple[tuple[str, str, int], ...]
    """(loser, beaten by, tasks seen) in the order they were dropped."""
    seen: int
    winner: str | None

    @property
    def decided(self) -> bool:
        return self.winner is not None


@dataclass
class Field:
    """Race K systems on the same randomly ordered tasks.

    Every pair gets its own :class:`Race` at level alpha / (number of pairs), so the chance that
    *any* pairwise statement made along the way is wrong is at most ``alpha``.

    >>> f = Field(["small", "medium", "large"], n=300)
    >>> f.update({"small": 0, "medium": 1, "large": 1}).active
    ('small', 'medium', 'large')
    """

    arms: list[str]
    n: int | None = None
    alpha: float = 0.05
    target: Target = "benchmark"
    _races: dict[tuple[str, str], Race] = field(default_factory=dict, repr=False)
    _dropped: list[tuple[str, str, int]] = field(default_factory=list, repr=False)
    _seen: int = 0

    def __post_init__(self) -> None:
        if len(self.arms) < 2 or len(set(self.arms)) != len(self.arms):
            raise ValueError("need at least two systems with distinct names")
        pairs = list(combinations(self.arms, 2))
        self._races = {p: Race(n=self.n, alpha=self.alpha / len(pairs), target=self.target) for p in pairs}

    @property
    def active(self) -> tuple[str, ...]:
        out = {a for a, _, _ in self._dropped}
        return tuple(a for a in self.arms if a not in out)

    def update(self, scores: Mapping[str, float]) -> FieldState:
        """Record one task. Only systems still in the race need a score."""
        alive = self.active
        missing = [a for a in alive if a not in scores]
        if missing:
            raise ValueError(f"no score for {', '.join(missing)}")
        self._seen += 1
        losers: dict[str, str] = {}
        for a, b in combinations(alive, 2):
            v = self._races[a, b].update(scores[a], scores[b])
            if v.call == "A":
                losers.setdefault(b, a)
            elif v.call == "B":
                losers.setdefault(a, b)
        for loser, by in losers.items():
            self._dropped.append((loser, by, self._seen))
        return self.state()

    def pair(self, a: str, b: str) -> Verdict:
        """Verdict for one pair, from ``a``'s point of view if it was listed first."""
        if (a, b) not in self._races:
            raise KeyError(f"no race {a!r} vs {b!r}; pairs follow the order of the arms")
        return self._races[a, b].verdict()

    def state(self) -> FieldState:
        alive = self.active
        return FieldState(alive, tuple(self._dropped), self._seen, alive[0] if len(alive) == 1 else None)
