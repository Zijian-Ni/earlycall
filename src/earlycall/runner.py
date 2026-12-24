"""Run two or more commands over a task list and stop once the race is called."""

from __future__ import annotations

import json
import os
import queue
import random
import shlex
import signal
import subprocess
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from .field import Field, FieldState
from .io import LoadError, parse_row, to_score
from .race import Target

__all__ = ["Job", "run"]


@dataclass(frozen=True)
class Job:
    index: int
    task: str
    arm: str


class _Procs:
    """Running children, so that a call can stop work that no longer matters."""

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.live: dict[Job, subprocess.Popen[str]] = {}

    def add(self, job: Job, p: subprocess.Popen[str]) -> None:
        with self.lock:
            self.live[job] = p

    def drop(self, job: Job) -> None:
        with self.lock:
            self.live.pop(job, None)

    def stop(self, want: Callable[[Job], bool]) -> None:
        with self.lock:
            victims = [p for j, p in self.live.items() if want(j)]
        for p in victims:
            _kill(p)


def _kill(p: subprocess.Popen[str]) -> None:
    try:
        if os.name == "posix":
            os.killpg(p.pid, signal.SIGTERM)  # the whole group: agents love to spawn children
        else:
            p.terminate()
    except (ProcessLookupError, PermissionError):
        pass


def _command(template: str, task: str) -> str:
    if "{task}" not in template:
        raise ValueError(f"the command needs a {{task}} placeholder: {template!r}")
    return template.replace("{task}", shlex.quote(task) if os.name == "posix" else f'"{task}"')


def _execute(cmd: str, job: Job, procs: _Procs, timeout: float | None, score: str) -> tuple[float | None, str, float]:
    t0 = time.monotonic()
    p = subprocess.Popen(cmd, shell=True, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, start_new_session=os.name == "posix")
    procs.add(job, p)
    try:
        out, _ = p.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        _kill(p)
        p.communicate()
        return 0.0, "timeout", time.monotonic() - t0
    finally:
        procs.drop(job)
    took = time.monotonic() - t0
    if p.returncode < 0:
        return None, "killed", took
    if score == "exit":
        return float(p.returncode == 0), "ok", took
    last = next((x for x in reversed(out.splitlines()) if x.strip()), "")
    try:
        return to_score(last.strip()), "ok", took
    except LoadError:
        return None, f"last output line is not a score: {last.strip()[:80]!r}", took


def run(
    tasks: list[str],
    arms: dict[str, str],
    *,
    out: str | Path,
    alpha: float = 0.05,
    target: Target = "benchmark",
    jobs: int = 4,
    timeout: float | None = None,
    score: str = "exit",
    seed: int = 0,
    on_state: Callable[[Field, FieldState], None] | None = None,
) -> tuple[Field, FieldState]:
    """Race shell commands. Results are appended to ``out``; an interrupted run resumes from it.

    Tasks start in one seeded random order. Results are *counted* in that same order: a finished task
    waits until every task scheduled before it is in. Counting in completion order would let quick,
    easy tasks vote first and void the guarantee.
    """
    if len(set(tasks)) != len(tasks):
        raise ValueError("task names must be unique")
    order = tasks[:]
    random.Random(seed).shuffle(order)
    path = Path(out)
    done: dict[tuple[str, str], float] = {}
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                a, t, s = parse_row(json.loads(line))
                done[t, a or ""] = s

    fld = Field(list(arms), n=len(order), alpha=alpha, target=target)
    state = fld.state()
    commands = {a: {t: _command(c, t) for t in order} for a, c in arms.items()}
    procs = _Procs()
    results: queue.Queue[tuple[Job, float | None, str, float] | BaseException] = queue.Queue()
    counted = 0  # tasks fed to the statistics
    started: set[tuple[str, str]] = set(done)
    running = 0
    path.parent.mkdir(parents=True, exist_ok=True)

    def work(job: Job) -> None:
        try:
            results.put((job, *_execute(commands[job.arm][job.task], job, procs, timeout, score)))
        except BaseException as e:  # surfaced in the main thread
            results.put(e)

    def drain() -> None:
        nonlocal counted, state
        while counted < len(order) and not state.decided:
            t = order[counted]
            if any((t, a) not in done for a in state.active):
                return
            before = state.active
            state = fld.update({a: done[t, a] for a in state.active})
            counted += 1
            if state.active != before:
                procs.stop(lambda j: j.arm not in state.active)
            if on_state:
                on_state(fld, state)

    with path.open("a", encoding="utf-8") as log:
        drain()
        try:
            while not state.decided and counted < len(order):
                for i in range(counted, len(order)):
                    if running >= jobs:
                        break
                    for a in state.active:
                        if running < jobs and (order[i], a) not in started:
                            started.add((order[i], a))
                            running += 1
                            threading.Thread(target=work, args=(Job(i, order[i], a),), daemon=True).start()
                got = results.get()
                if isinstance(got, BaseException):
                    raise got
                job, value, note, took = got
                running -= 1
                if value is None:
                    if job.arm not in state.active:
                        continue  # we stopped it ourselves
                    raise RuntimeError(f"{job.arm} on {job.task}: {note}")
                done[job.task, job.arm] = value
                log.write(json.dumps({"task": job.task, "arm": job.arm, "score": value, "order": job.index, "seconds": round(took, 3), "note": note}, ensure_ascii=False) + "\n")
                log.flush()
                drain()
        finally:
            procs.stop(lambda j: True)
    return fld, state
