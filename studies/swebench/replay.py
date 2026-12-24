"""What would early calling have done on real SWE-bench Verified results?

Replays finished submissions in random task order and records when each rule would have stopped and
whether it named the right winner. Everything is seeded; rerunning gives the same numbers.

    python studies/swebench/replay.py
"""

import json
import random
import statistics as st
from math import log
from pathlib import Path

from earlycall.fixed import mcnemar_exact
from earlycall.race import _Discrete

HERE = Path(__file__).resolve().parent
DATA = json.loads((HERE.parents[1] / "docs" / "data" / "swebench-verified.json").read_text())
SUBS, N = DATA["submissions"], DATA["n"]
BITS = [int(s["bits"], 16) for s in SUBS]
ALPHA = 0.05
BAR = log(2 / ALPHA)
TOP = 50
FIRST_LOOK = 20

_p = {}


def p_value(w, l):
    k = (min(w, l), max(w, l))
    if k not in _p:
        _p[k] = mcnemar_exact(*k)
    return _p[k]


def replay(a, b, order):
    """Return (tasks, call) for earlycall and for 'stop when p < 0.05', on one task order."""
    w = l = s = 0
    ours = peek = None
    for t, k in enumerate(order, 1):
        x = (a >> k & 1) - (b >> k & 1)
        if x > 0:
            w += 1
        elif x < 0:
            l += 1
        else:
            s += 1
        if ours is None and w != l and _Discrete(N, ALPHA, w, l, s, []).log_e(1 if w > l else -1) >= BAR:
            ours = (t, 1 if w > l else -1)
        if peek is None and t >= FIRST_LOOK and w != l and p_value(w, l) < ALPHA:
            peek = (t, 1 if w > l else -1)
        if ours and peek:
            break
    final = (w > l) - (w < l)
    return ours or (N, final), peek or (N, 0)


def bucket(rows):
    t = sorted(r["ours"][0] for r in rows)
    return {
        "races": len(rows),
        "median_tasks": st.median(t),
        "p90_tasks": t[int(0.9 * (len(t) - 1))],
        "mean_saved": round(1 - st.mean(t) / N, 4),
        "early": round(sum(x < N for x in t) / len(t), 4),
        "wrong": sum(r["ours"][1] == -r["truth"] for r in rows),
        "peek_wrong": sum(r["peek"][1] == -r["truth"] for r in rows),
    }


def main():
    rnd = random.Random(20261224)
    orders = [rnd.sample(range(N), N) for _ in range(20)]

    rows = []
    for i in range(TOP):
        for j in range(i + 1, TOP):
            gap = SUBS[i]["solved"] - SUBS[j]["solved"]
            if gap == 0:
                continue
            for o in rnd.sample(orders, 4):
                ours, peek = replay(BITS[i], BITS[j], o)
                rows.append({"gap": gap, "truth": 1, "ours": ours, "peek": peek})
    edges = [(1, 4), (5, 9), (10, 19), (20, 39), (40, 500)]
    by_gap = [{"gap": [lo, hi], **bucket([r for r in rows if lo <= r["gap"] <= hi])} for lo, hi in edges if any(lo <= r["gap"] <= hi for r in rows)]

    # Exact ties are the hardest case: any named winner is wrong.
    ties = [(i, j) for i in range(len(SUBS)) for j in range(i + 1, len(SUBS)) if SUBS[i]["solved"] == SUBS[j]["solved"] and BITS[i] != BITS[j]]
    named = {"ours": 0, "peek": 0, "races": 0}
    for i, j in ties:
        for o in orders:
            ours, peek = replay(BITS[i], BITS[j], o)
            named["races"] += 1
            named["ours"] += ours[0] < N
            named["peek"] += peek[1] != 0

    def pair(i, j):
        w, l = (BITS[i] & ~BITS[j]).bit_count(), (BITS[j] & ~BITS[i]).bit_count()
        return w, l, mcnemar_exact(w, l)

    adjacent = [pair(i, i + 1)[2] for i in range(len(SUBS) - 1)]
    reach = []
    for i in range(TOP):
        j = i + 1
        while j < len(SUBS) and pair(i, j)[2] >= ALPHA:
            j += 1
        reach.append(j - i - 1)
    result = {
        "commit": DATA["commit"],
        "submissions": len(SUBS),
        "leaderboard": {
            "adjacent_top40_significant": sum(p < ALPHA for p in adjacent[:39]),
            "adjacent_all": len(adjacent),
            "adjacent_all_significant": sum(p < ALPHA for p in adjacent),
            "first_rank_separable_from_1": reach[0] + 2,
            "median_ranks_below_not_separable_top50": st.median(reach),
        },
        "replay_top50": {"overall": bucket(rows), "by_gap": by_gap},
        "exact_ties": {"pairs": len(ties), **named},
    }
    (HERE / "results.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
