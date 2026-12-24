"""Golden values that keep the JavaScript port in step with the Python package."""

import json
import random
from math import isinf
from pathlib import Path

from earlycall.fixed import mcnemar_exact, paired_interval, tasks_needed
from earlycall.race import _Discrete

rnd = random.Random(5)
cases = []
for _ in range(160):
    n = rnd.choice([20, 100, 300, 500, 2000])
    t = rnd.randint(1, n)
    w = rnd.randint(0, t)
    l = rnd.randint(0, t - w)
    if rnd.random() < 0.6:  # mostly realistic: few discordant tasks
        w, l = w // 6, l // 6
    s = t - w - l
    for target in (n, None):
        d = _Discrete(target, 0.05, w, l, s, [])
        f = lambda x: None if isinf(x) else x  # noqa: E731
        row = {"n": target, "w": w, "l": l, "s": s, "a": f(d.log_e(1)), "b": f(d.log_e(-1)), "aInf": d.log_e(1) == float("inf"), "bInf": d.log_e(-1) == float("inf")}
        if target:
            row["interval"] = d.interval()
        cases.append(row)
fixed = [{"w": w, "l": l, "n": n, "p": mcnemar_exact(w, l), "ci": paired_interval(w, l, n)} for w, l, n in ((41, 19, 500), (3, 3, 50), (0, 0, 10), (12, 2, 80), (200, 150, 900))]
need = [{"gap": g, "dis": d, "n": tasks_needed(g, d)} for g, d in ((0.03, 0.2), (0.01, 0.15), (0.1, 0.3))]
out = Path(__file__).resolve().parents[1] / "docs" / "test" / "vectors.json"
out.parent.mkdir(parents=True, exist_ok=True)
out.write_text(json.dumps({"race": cases, "fixed": fixed, "need": need}) + "\n")
print(len(cases), "vectors")
