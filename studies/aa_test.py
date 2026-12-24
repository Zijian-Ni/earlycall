"""Two identical systems, compared over and over. How often does each rule announce a winner?

    python studies/aa_test.py
"""

import json
import random
from math import log
from pathlib import Path

from earlycall.fixed import mcnemar_exact
from earlycall.race import _Discrete

N, REPS, DISAGREE, ALPHA, FIRST = 500, 4000, 0.2, 0.05, 20


def main():
    rnd = random.Random(20261224)
    crit = {}
    for m in range(N + 1):  # smallest imbalance that a fixed test calls significant
        crit[m] = next((k for k in range(m // 2, m + 1) if mcnemar_exact(k, m - k) < ALPHA and k > m - k), N + 1)
    bar = log(2 / ALPHA)
    need = {}
    for m in range(N + 1):
        need[m] = next((k for k in range(m // 2 + 1, m + 1) if _Discrete(None, ALPHA, k, m - k, 0, []).log_e(1) >= bar), N + 1)
    out = {"once_at_the_end": 0, "peek_every_task": 0, "peek_every_50": 0, "earlycall_every_task": 0}
    for _ in range(REPS):
        w = l = 0
        hit = dict.fromkeys(out, False)
        for t in range(1, N + 1):
            u = rnd.random()
            if u < DISAGREE / 2:
                w += 1
            elif u < DISAGREE:
                l += 1
            top, m = max(w, l), w + l
            sig = top >= crit[m]
            hit["peek_every_task"] |= sig and t >= FIRST
            hit["peek_every_50"] |= sig and t % 50 == 0
            hit["earlycall_every_task"] |= top >= need[m]
        hit["once_at_the_end"] = sig
        for k in out:
            out[k] += hit[k]
    res = {"tasks": N, "repetitions": REPS, "disagree": DISAGREE, "false_winner_rate": {k: round(v / REPS, 4) for k, v in out.items()}}
    (Path(__file__).parent / "aa_test.json").write_text(json.dumps(res, indent=2) + "\n")
    print(json.dumps(res, indent=2))


if __name__ == "__main__":
    main()
