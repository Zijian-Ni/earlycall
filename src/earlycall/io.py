"""Read results from the places people already have them.

Every loader returns ``{arm: {task: score}}`` with scores in [0, 1]. Repeated runs of one task are
averaged, because the task is the independent unit, not the run.
"""

from __future__ import annotations

import csv
import json
import zipfile
from collections import defaultdict
from pathlib import Path
from typing import Any, Iterable, Iterator

__all__ = ["LoadError", "Results", "load", "parse_row"]

Results = dict[str, dict[str, float]]

TASK_FIELDS = ("task", "task_id", "instance_id", "sample_id", "doc_id", "id", "name", "question_id")
SCORE_FIELDS = ("score", "passed", "resolved", "correct", "success", "reward", "acc", "exact_match", "value", "is_correct", "pass")
ARM_FIELDS = ("arm", "model", "system", "agent", "variant", "provider")
WORDS = {"c": 1.0, "correct": 1.0, "pass": 1.0, "passed": 1.0, "true": 1.0, "yes": 1.0, "resolved": 1.0, "p": 0.5, "partial": 0.5,
         "i": 0.0, "incorrect": 0.0, "fail": 0.0, "failed": 0.0, "false": 0.0, "no": 0.0, "n": 0.0, "unresolved": 0.0, "error": 0.0}


class LoadError(ValueError):
    """The file was readable but not something we know how to interpret."""


def to_score(v: Any) -> float:
    if isinstance(v, bool):
        return float(v)
    if isinstance(v, (int, float)):
        x = float(v)
    elif isinstance(v, str) and v.strip().lower() in WORDS:
        return WORDS[v.strip().lower()]
    else:
        try:
            x = float(v)
        except (TypeError, ValueError):
            raise LoadError(f"cannot read {v!r} as a score") from None
    if not 0.0 <= x <= 1.0:
        raise LoadError(f"score {x:g} is outside [0, 1]; rescale it first")
    return x


def _pick(row: dict[str, Any], names: Iterable[str]) -> str | None:
    return next((n for n in names if row.get(n) not in (None, "")), None)


def parse_row(row: dict[str, Any], *, task: str | None = None, score: str | None = None, arm: str | None = None) -> tuple[str | None, str, float]:
    """(arm, task, score) from one JSONL or CSV record."""
    t = task or _pick(row, TASK_FIELDS)
    s = score or _pick(row, SCORE_FIELDS)
    a = arm or _pick(row, ARM_FIELDS)
    if t is None or t not in row:
        raise LoadError(f"no task field in {sorted(row)}; name it with --task-field")
    if s is None or s not in row:
        raise LoadError(f"no score field in {sorted(row)}; name it with --score-field")
    who = row.get(a) if a else None
    return (None if who is None else str(who)), str(row[t]), to_score(row[s])


def _collect(rows: Iterable[tuple[str | None, str, float]], default: str) -> Results:
    acc: dict[str, dict[str, list[float]]] = defaultdict(lambda: defaultdict(list))
    for a, t, s in rows:
        acc[a or default][t].append(s)
    return {a: {t: sum(v) / len(v) for t, v in ts.items()} for a, ts in acc.items()}


def _inspect_samples(samples: Iterable[dict[str, Any]], scorer: str | None) -> Iterator[tuple[None, str, float]]:
    for s in samples:
        scores = s.get("scores") or {}
        if not scores:
            yield None, str(s["id"]), 0.0  # errored before scoring counts as unsolved
            continue
        key = scorer or next(iter(scores))
        if key not in scores:
            raise LoadError(f"no scorer {key!r}; this log has {', '.join(scores)}")
        yield None, str(s["id"]), to_score(scores[key]["value"])


def _promptfoo(d: dict[str, Any]) -> Iterator[tuple[str, str, float]]:
    for r in d["results"]["results"]:
        p = r.get("provider")
        p = (p.get("label") or p.get("id")) if isinstance(p, dict) else p
        yield str(p), str(r["testIdx"]), to_score(bool(r["success"]))


def _swebench(d: dict[str, Any]) -> tuple[dict[str, float], int | None]:
    solved = d.get("resolved_ids", d.get("resolved"))
    out = {str(t): 1.0 for t in solved}
    for k in ("unresolved_ids", "error_ids", "empty_patch_ids", "incomplete_ids", "no_generation", "no_logs"):
        v = d.get(k)
        for t in v if isinstance(v, list) else ():
            out.setdefault(str(t), 0.0)
    total = d.get("total_instances")
    return out, total if isinstance(total, int) else None


def load(path: str | Path, *, task: str | None = None, score: str | None = None, arm: str | None = None, scorer: str | None = None) -> Results:
    """Read one results file. Understands Inspect logs (.eval, .json), SWE-bench reports, promptfoo
    output, and any JSONL, JSON list or CSV with a task and a score column."""
    p = Path(path)
    if not p.exists():
        raise LoadError(f"{p} does not exist")
    default = p.stem
    fields = {"task": task, "score": score, "arm": arm}

    if zipfile.is_zipfile(p):
        with zipfile.ZipFile(p) as z:
            names = [n for n in z.namelist() if n.startswith("samples/") and n.endswith(".json")]
            if not names:
                raise LoadError(f"{p.name} is a zip but not an Inspect log")
            try:
                samples = [json.loads(z.read(n)) for n in names]
            except NotImplementedError:
                raise LoadError(
                    f"{p.name} is zstd-compressed, which Python reads from 3.14 on. Convert it first: inspect log dump {p.name} > {p.stem}.json"
                ) from None
            return _collect(_inspect_samples(samples, scorer), default)

    text = p.read_text(encoding="utf-8-sig")
    if p.suffix.lower() in (".csv", ".tsv"):
        rows = csv.DictReader(text.splitlines(), delimiter="\t" if p.suffix.lower() == ".tsv" else ",")
        return _collect((parse_row(r, **fields) for r in rows), default)

    try:
        d = json.loads(text)
    except json.JSONDecodeError:
        d = None
    if d is None:
        try:
            lines = [json.loads(x) for x in text.splitlines() if x.strip()]
        except json.JSONDecodeError as e:
            raise LoadError(f"{p.name}: line {e.lineno} is not JSON") from None
        return _collect((parse_row(r, **fields) for r in lines), default)
    if isinstance(d, list):
        return _collect((parse_row(r, **fields) for r in d), default)
    if isinstance(d, dict):
        if isinstance(d.get("samples"), list) and "eval" in d:
            return _collect(_inspect_samples(d["samples"], scorer), default)
        if isinstance(d.get("results"), dict) and isinstance(d["results"].get("results"), list):
            return _collect(_promptfoo(d), default)
        if isinstance(d.get("resolved_ids", d.get("resolved")), list):
            return {default: _swebench(d)[0]}
        if "task" in d or "instance_id" in d:
            return _collect([parse_row(d, **fields)], default)  # a JSONL file with a single line
        if d and all(isinstance(v, (bool, int, float)) for v in d.values()):
            return {default: {str(k): to_score(v) for k, v in d.items()}}
    raise LoadError(f"{p.name}: format not recognised. Use JSONL with 'task' and 'score' fields")
