"""Command line: compare, watch, run, plan, shuffle."""

from __future__ import annotations

import argparse
import json
import random
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Sequence

from . import __version__
from .field import Field, FieldState
from .fixed import mcnemar_exact, paired_interval, paired_mean, tasks_needed
from .io import LoadError, Results, load, parse_row
from .race import Race, Verdict

OPEN = 3  # exit code: not decided yet


def pts(x: float) -> str:
    return f"{x * 100:+.1f}"


def bar(v: Verdict, width: int = 41) -> str:
    """The final margin on a line from -100 to +100 points, zoomed to what is still possible."""
    lo, hi = v.interval
    span = max(abs(lo), abs(hi), 0.02)
    at = lambda x: round((x / span + 1) / 2 * (width - 1))  # noqa: E731
    cells = ["\u2500"] * width
    for i in range(at(lo), at(hi) + 1):
        cells[i] = "\u2588"
    cells[width // 2] = "\u253c" if cells[width // 2] == "\u2588" else "\u2502"
    line = "".join(cells)
    try:
        line.encode(sys.stdout.encoding or "utf-8")
    except (UnicodeEncodeError, LookupError):
        line = line.translate({0x2500: "-", 0x2588: "#", 0x253C: "|", 0x2502: "|"})
    return f"{pts(-span)} {line} {pts(span)}"


def describe(v: Verdict, a: str, b: str) -> list[str]:
    lo, hi = v.interval
    lead = a if v.lead > 0 else b
    what = "final margin will land" if v.target == "benchmark" else "true margin lies"
    of = f"/{v.n}" if v.n else ""
    lines = [f"{v.seen}{of} tasks   " + (f"{lead} ahead by {abs(v.lead) * 100:.1f} points so far" if v.lead else "level so far")]
    if v.seen:
        lines.append(f"{what} between {pts(lo)} and {pts(hi)} points ({a} minus {b})")
        lines.append(bar(v))
    left = (v.n - v.seen) if v.n else 0
    saved = f" {left} of {v.n} tasks not needed." if left else ""
    if v.call in ("A", "B"):
        w, l = (a, b) if v.call == "A" else (b, a)
        lines.append(f"CALLED  {w} beats {l}.{saved}")
    elif v.call == "close":
        lines.append(f"CALLED  too close to matter.{saved}")
    else:
        lines.append("OPEN  keep going" if not v.n or left else "OPEN  every task has run and the question is still open")
    return lines


# -- compare ------------------------------------------------------------------------------------


def pick_two(files: list[str], opts: argparse.Namespace) -> tuple[str, dict[str, float], str, dict[str, float]]:
    kw = {"task": opts.task_field, "score": opts.score_field, "arm": opts.arm_field, "scorer": opts.scorer}
    res: Results = {}
    for f in files:
        for name, scores in load(f, **kw).items():
            key = name
            if key in res:
                key = f"{Path(f).parent.name or Path(f).stem}/{name}"
            if key in res:
                raise LoadError(f"two result sets are both called {name!r}")
            res[key] = scores
    if opts.arms:
        want = [x.strip() for x in opts.arms.split(",")]
        for w in want:
            if w not in res:
                raise LoadError(f"no system {w!r}; found {', '.join(res)}")
        res = {w: res[w] for w in want}
    if len(res) != 2:
        raise LoadError(f"need exactly two systems, found {len(res)}: {', '.join(res)}. Choose with --arms a,b")
    (a, x), (b, y) = res.items()
    return a, x, b, y


def align(x: dict[str, float], y: dict[str, float], n: int | None, a: str, b: str) -> tuple[list[float], list[float], list[str]]:
    """Pair the two result sets. Reports that only list solved tasks count the rest as unsolved."""
    notes = []
    only_solved = [all(v == 1.0 for v in s.values()) for s in (x, y)]
    if any(only_solved) and set(x) != set(y):
        tasks = sorted(set(x) | set(y))
        xs, ys = [x.get(t, 0.0) for t in tasks], [y.get(t, 0.0) for t in tasks]
        if n is not None and n > len(tasks):
            pad = n - len(tasks)
            xs += [0.0] * pad
            ys += [0.0] * pad
        elif n is None:
            notes.append(f"Only solved tasks are listed, so tasks neither system solved are missing. Pass --n to set the benchmark size (using {len(tasks)}).")
        return xs, ys, notes
    tasks = sorted(set(x) & set(y))
    if not tasks:
        raise LoadError(f"{a} and {b} have no tasks in common")
    lost = len(set(x) ^ set(y))
    if lost:
        notes.append(f"{lost} tasks appear in only one of the two and were left out.")
    return [x[t] for t in tasks], [y[t] for t in tasks], notes


def compare(opts: argparse.Namespace) -> int:
    a, x, b, y = pick_two(opts.files, opts)
    xs, ys, notes = align(x, y, opts.n, a, b)
    n = len(xs)
    d = [v - u for u, v in zip(xs, ys)]  # second minus first: "what changed"
    gap = sum(d) / n
    wins, losses = sum(v > 0 for v in d), sum(v < 0 for v in d)
    binary = all(v in (-1.0, 0.0, 1.0) for v in d)
    if binary:
        p = mcnemar_exact(wins, losses)
        lo, hi = paired_interval(wins, losses, n, 1 - opts.alpha)
    else:
        p, lo, hi = paired_mean(d, 1 - opts.alpha)
    clear = p < opts.alpha
    need = None
    if not clear and gap and binary:
        need = tasks_needed(abs(gap), max((wins + losses) / n, abs(gap)))
    out: dict[str, Any] = {
        "a": a, "b": b, "tasks": n, "score_a": sum(xs) / n, "score_b": sum(ys) / n, "difference": gap, "interval": [lo, hi],
        "only_a": losses, "only_b": wins, "p": p, "alpha": opts.alpha,
        "verdict": ("b" if gap > 0 else "a") if clear else "open", "tasks_needed": need, "notes": notes,
    }
    if clear:
        verdict = f"{b if gap > 0 else a} is better, beyond what luck explains."
    elif gap == 0:
        verdict = "Exactly level."
    else:
        verdict = f"These {n} tasks do not separate them."
        if need:
            verdict += f" If the true gap is {abs(gap) * 100:.1f} points, about {need:,} tasks would."
    if opts.format == "json":
        print(json.dumps(out, ensure_ascii=False, indent=2))
    elif opts.format == "markdown":
        print(f"**{verdict}**\n")
        print("| | score | solved only here |\n| --- | ---: | ---: |")
        print(f"| {a} | {out['score_a']:.1%} | {losses} |\n| {b} | {out['score_b']:.1%} | {wins} |\n")
        print(f"Difference {pts(gap)} points, {1 - opts.alpha:.0%} interval {pts(lo)} to {pts(hi)}, p = {p:.2g}, {n} paired tasks.")
        for x_ in notes:
            print(f"\n{x_}")
    else:
        w = max(len(a), len(b))
        print(f"{n} paired tasks")
        print(f"  {a:<{w}}  {out['score_a']:6.1%}   {'only it solved' if binary else 'it did better on'} {losses}")
        print(f"  {b:<{w}}  {out['score_b']:6.1%}   {'only it solved' if binary else 'it did better on'} {wins}")
        print(f"  difference {pts(gap)} points, {1 - opts.alpha:.0%} interval {pts(lo)} to {pts(hi)}, p = {p:.2g}")
        print(verdict)
        for x_ in notes:
            print(f"note: {x_}")
    return 1 if opts.gate and clear and gap < 0 else 0


# -- watch --------------------------------------------------------------------------------------


def read_stream(files: list[str], opts: argparse.Namespace) -> list[tuple[str, str, float]]:
    rows = []
    for f in files:
        p = Path(f)
        if not p.exists():
            continue
        lines = p.read_text(encoding="utf-8").split("\n")
        for i, line in enumerate(lines):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                if i == len(lines) - 1:
                    break  # the writer is mid-line; pick it up next time
                raise LoadError(f"{p.name}:{i + 1} is not JSON") from None
            a, t, s = parse_row(row, task=opts.task_field, score=opts.score_field, arm=opts.arm_field)
            # with one file per system the file name is the system, whatever the rows say
            rows.append(((a or p.stem) if len(files) == 1 else p.stem, t, s))
    return rows


def race_from(rows: list[tuple[str, str, float]], opts: argparse.Namespace) -> tuple[Race, Verdict, str, str] | None:
    arms = [x.strip() for x in opts.arms.split(",")] if opts.arms else list(dict.fromkeys(a for a, _, _ in rows))
    if len(arms) < 2:
        return None
    if len(arms) > 2:
        raise LoadError(f"watch compares two systems, found {', '.join(arms)}. Choose with --arms a,b")
    got: dict[str, dict[str, float]] = {a: {} for a in arms}
    for a, t, s in rows:
        if a in got:
            got[a].setdefault(t, s)
    a, b = arms
    race = Race(n=opts.n if opts.target == "benchmark" else None, alpha=opts.alpha, target=opts.target, margin=opts.margin / 100)
    if opts.order:
        order = [x for x in Path(opts.order).read_text(encoding="utf-8").splitlines() if x.strip()]
    else:
        place = {(r[0], r[1]): i for i, r in reversed(list(enumerate(rows)))}
        both = [t for t in got[a] if t in got[b]]
        order = sorted(both, key=lambda t: max(place[a, t], place[b, t]))
    v = race.verdict()
    for t in order:
        if t not in got[a] or t not in got[b]:
            break  # count strictly in schedule order
        v = race.update(got[a][t], got[b][t])
        if v.decided:
            break
    return race, v, a, b


def watch(opts: argparse.Namespace) -> int:
    if opts.target == "benchmark" and not opts.n:
        raise LoadError("pass --n, the number of tasks in the full benchmark (or --target population)")
    if not opts.order:
        print("Reading tasks in file order. If they were not launched in random order, or fast tasks are written first, pass --order FILE.", file=sys.stderr)
    tty = sys.stdout.isatty()
    drawn, last = 0, -1
    while True:
        r = race_from(read_stream(opts.files, opts), opts)
        if r is None:
            lines, v = ["waiting for results from two systems"], None
        else:
            _, v, a, b = r
            lines = describe(v, a, b)
        seen = v.seen if v else 0
        over = bool(v and (v.decided or (v.n and v.seen == v.n)))
        if tty and drawn:
            print(f"\x1b[{drawn}A\x1b[J", end="")
        if tty or seen != last or over or opts.once:
            print("\n".join(lines), flush=True)
            drawn = len(lines)
        last = seen
        if v and v.decided:
            if opts.exec:
                subprocess.run(opts.exec, shell=True, check=False)
            return 0
        if opts.once or over:
            return OPEN
        time.sleep(opts.every)


# -- run ----------------------------------------------------------------------------------------


def read_tasks(path: str) -> list[str]:
    text = sys.stdin.read() if path == "-" else Path(path).read_text(encoding="utf-8")
    tasks = [x.strip() for x in text.splitlines() if x.strip()]
    if not tasks:
        raise LoadError(f"{path} lists no tasks")
    return tasks


def run_cmd(opts: argparse.Namespace) -> int:
    from .runner import run

    arms = {}
    for spec in opts.arm:
        name, eq, cmd = spec.partition("=")
        if not eq or not name.strip():
            raise LoadError(f"--arm needs NAME=COMMAND, got {spec!r}")
        arms[name.strip()] = cmd
    if len(arms) < 2:
        raise LoadError("give at least two --arm NAME=COMMAND")
    tasks = read_tasks(opts.tasks)
    names = list(arms)

    def show(f: Field, s: FieldState) -> None:
        for loser, by, at in s.dropped:
            if at == s.seen:
                print(f"{s.seen}/{len(tasks)}  dropped {loser}, beaten by {by}", flush=True)
        if len(names) == 2 and not s.dropped and (s.seen % 10 == 0 or s.seen == len(tasks)):
            v = f.pair(*names)
            lo, hi = v.interval
            print(f"{s.seen}/{len(tasks)}  margin so far {pts(v.lead)}, final between {pts(lo)} and {pts(hi)}", flush=True)

    fld, state = run(tasks, arms, out=opts.out, alpha=opts.alpha, target=opts.target, jobs=opts.jobs, timeout=opts.timeout, score=opts.score, seed=opts.seed, on_state=show)
    skipped = sum(len(tasks) - next((at for l, _, at in state.dropped if l == a), state.seen) for a in names)
    if state.winner:
        print(f"CALLED  {state.winner} after {state.seen} of {len(tasks)} tasks. Skipped {skipped} of {len(tasks) * len(arms)} runs.")
        return 0
    print(f"OPEN  {', '.join(state.active)} are not separated by these {len(tasks)} tasks.")
    return OPEN


# -- plan and shuffle ---------------------------------------------------------------------------


def plan(opts: argparse.Namespace) -> int:
    gap, dis = opts.gap / 100, opts.disagree / 100
    fixed = tasks_needed(gap, dis, opts.power, opts.alpha)
    n = opts.n or fixed
    w, l = round(n * (dis + gap) / 2), round(n * (dis - gap) / 2)
    if w <= l:
        raise LoadError(f"a gap of {opts.gap:g} points is less than one task out of {n}")
    rnd = random.Random(0)
    pop = [1] * w + [-1] * l + [0] * (n - w - l)
    stops = []
    for _ in range(opts.sims):
        rnd.shuffle(pop)
        r = Race(n=n, alpha=opts.alpha)
        stops.append(r.extend((max(d, 0), max(-d, 0)) for d in pop).seen)
    stops.sort()
    mean = sum(stops) / len(stops)
    print(f"True gap {opts.gap:g} points, systems disagree on {opts.disagree:g}% of tasks")
    print(f"  one fixed run, no peeking: {fixed:,} tasks for {opts.power:.0%} power")
    print(f"  benchmark of {n:,} tasks with early calling: {mean:,.0f} on average, {stops[int(0.9 * (len(stops) - 1))]:,} in a slow case")
    if opts.cost:
        full = 2 * n * opts.cost
        print(f"  at {opts.cost:g} per run: {full:,.0f} for everything, {2 * mean * opts.cost:,.0f} on average with early calling")
    return 0


def shuffle(opts: argparse.Namespace) -> int:
    tasks = read_tasks(opts.tasks)
    random.Random(opts.seed).shuffle(tasks)
    print("\n".join(tasks))
    return 0


# -- wiring -------------------------------------------------------------------------------------


def build() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="earlycall", description="Call an eval race as soon as it is decided.")
    p.add_argument("--version", action="version", version=__version__)
    sub = p.add_subparsers(dest="cmd", required=True, metavar="COMMAND")

    def fields(q: argparse.ArgumentParser) -> None:
        q.add_argument("--task-field", metavar="NAME", help="column holding the task id")
        q.add_argument("--score-field", metavar="NAME", help="column holding the score")
        q.add_argument("--arm-field", metavar="NAME", help="column holding the system name")
        q.add_argument("--arms", metavar="A,B", help="which two systems to compare")

    def common(q: argparse.ArgumentParser) -> None:
        q.add_argument("--alpha", type=float, default=0.05, help="allowed chance of a wrong call (default 0.05)")

    def target(q: argparse.ArgumentParser) -> None:
        q.add_argument("--target", choices=["benchmark", "population"], default="benchmark", help="who wins these n tasks, or who is better on tasks like these")

    q = sub.add_parser("compare", help="compare two finished runs")
    q.add_argument("files", nargs="+", help="result files; the first system is the baseline")
    fields(q)
    common(q)
    q.add_argument("--scorer", help="which scorer to use from an Inspect log")
    q.add_argument("--n", type=int, help="benchmark size, for reports that only list solved tasks")
    q.add_argument("--format", choices=["text", "markdown", "json"], default="text")
    q.add_argument("--gate", action="store_true", help="exit 1 if the second system is clearly worse")
    q.set_defaults(fn=compare)

    q = sub.add_parser("watch", help="follow a running eval and say when it can stop")
    q.add_argument("files", nargs="+", help="JSONL being written: one file with a system column, or one file per system")
    q.add_argument("--n", type=int, help="tasks in the full benchmark")
    fields(q)
    common(q)
    target(q)
    q.add_argument("--margin", type=float, default=0.0, metavar="POINTS", help="also stop once the final margin is sure to be smaller than this")
    q.add_argument("--order", metavar="FILE", help="task ids in the order they were launched")
    q.add_argument("--exec", metavar="CMD", help="run this when the race is called, for example to stop the eval")
    q.add_argument("--every", type=float, default=2.0, metavar="SECONDS")
    q.add_argument("--once", action="store_true", help="check once and exit (0 decided, 3 open)")
    q.set_defaults(fn=watch)

    q = sub.add_parser("run", help="run commands over a task list and stop early")
    q.add_argument("--tasks", required=True, metavar="FILE", help="one task id per line, or - for stdin")
    q.add_argument("--arm", action="append", default=[], metavar="NAME=CMD", help="a system; CMD contains {task}. Repeat for each system")
    q.add_argument("--out", default="earlycall.jsonl", help="results file; rerun to resume (default earlycall.jsonl)")
    q.add_argument("--jobs", type=int, default=4)
    q.add_argument("--timeout", type=float, metavar="SECONDS", help="a task that takes longer counts as unsolved")
    q.add_argument("--score", choices=["exit", "last-line"], default="exit", help="exit: status 0 means solved. last-line: the last line printed is a score in [0, 1]")
    q.add_argument("--seed", type=int, default=0)
    common(q)
    target(q)
    q.set_defaults(fn=run_cmd)

    q = sub.add_parser("plan", help="how many tasks a comparison needs")
    q.add_argument("--gap", type=float, required=True, metavar="POINTS", help="smallest gap worth detecting")
    q.add_argument("--disagree", type=float, default=20.0, metavar="PERCENT", help="share of tasks only one of the two solves (default 20)")
    q.add_argument("--n", type=int, help="size of the benchmark you have")
    q.add_argument("--power", type=float, default=0.8)
    q.add_argument("--cost", type=float, help="cost of one task on one system")
    q.add_argument("--sims", type=int, default=300)
    common(q)
    q.set_defaults(fn=plan)

    q = sub.add_parser("shuffle", help="print a task list in a seeded random order")
    q.add_argument("tasks", help="one task id per line, or - for stdin")
    q.add_argument("--seed", type=int, default=0)
    q.set_defaults(fn=shuffle)
    return p


def main(argv: Sequence[str] | None = None) -> int:
    opts = build().parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        # Task names or the little chart must never crash a run on a legacy console.
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")
    try:
        return opts.fn(opts)
    except (LoadError, ValueError, RuntimeError, OSError) as e:
        print(f"earlycall: {e}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
