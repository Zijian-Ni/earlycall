import json
import os
import random
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from earlycall.cli import main
from earlycall.runner import run

posix = pytest.mark.skipif(os.name != "posix", reason="uses a POSIX shell")


def jsonl(path, rows):
    path.write_text("".join(json.dumps(r) + "\n" for r in rows))


def make_pair(tmp_path, a, b):
    for name, xs in (("base", a), ("new", b)):
        jsonl(tmp_path / f"{name}.jsonl", [{"task": i, "score": x} for i, x in enumerate(xs)])
    return [str(tmp_path / "base.jsonl"), str(tmp_path / "new.jsonl")]


def test_compare_json_and_gate(tmp_path, capsys):
    files = make_pair(tmp_path, [1] * 60 + [0] * 40, [1] * 40 + [0] * 60)
    assert main(["compare", *files, "--format", "json"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["verdict"] == "a" and out["only_a"] == 20 and out["only_b"] == 0
    assert out["difference"] == pytest.approx(-0.2)
    assert main(["compare", *files, "--gate"]) == 1
    assert main(["compare", *reversed(files), "--gate"]) == 0


def test_gate_ignores_noise(tmp_path, capsys):
    files = make_pair(tmp_path, [1, 1, 1] + [0, 1] * 30, [0, 0, 1] + [0, 1] * 30)
    assert main(["compare", *files, "--gate"]) == 0
    assert "do not separate" in capsys.readouterr().out


def test_compare_fractional(tmp_path, capsys):
    rnd = random.Random(0)
    xs = [rnd.random() * 0.5 for _ in range(80)]
    files = make_pair(tmp_path, xs, [x + 0.2 for x in xs])
    assert main(["compare", *files, "--format", "json"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["verdict"] == "b" and out["p"] < 0.001


def test_solved_only_reports_need_n(tmp_path, capsys):
    (tmp_path / "a.json").write_text(json.dumps({"resolved": ["1", "2", "3"]}))
    (tmp_path / "b.json").write_text(json.dumps({"resolved": ["2", "3", "4", "5"]}))
    main(["compare", str(tmp_path / "a.json"), str(tmp_path / "b.json"), "--format", "json"])
    out = json.loads(capsys.readouterr().out)
    assert out["tasks"] == 5 and "Pass --n" in out["notes"][0]
    main(["compare", str(tmp_path / "a.json"), str(tmp_path / "b.json"), "--n", "50", "--format", "json"])
    out = json.loads(capsys.readouterr().out)
    assert out["tasks"] == 50 and out["score_b"] == 0.08 and not out["notes"]


def test_errors_are_one_line(tmp_path, capsys):
    assert main(["compare", str(tmp_path / "nope.json"), "x"]) == 2
    err = capsys.readouterr().err
    assert err.startswith("earlycall: ") and err.count("\n") == 1


def test_watch_stops_a_growing_run(tmp_path, capsys):
    f = tmp_path / "live.jsonl"
    f.write_text("")
    flag = tmp_path / "stopped"

    def writer():
        for i in range(60):
            if flag.exists():
                return
            with f.open("a") as h:
                h.write(json.dumps({"task": i, "arm": "old", "score": 0}) + "\n")
                h.write(json.dumps({"task": i, "arm": "new", "score": 1})[:-4])  # half a line on disk
                h.flush()
                time.sleep(0.004)
                h.write(json.dumps({"task": i, "arm": "new", "score": 1})[-4:] + "\n")

    t = threading.Thread(target=writer)
    t.start()
    cmd = f'{sys.executable} -c "open(r\'{flag}\', \'w\')"'
    assert main(["watch", str(f), "--n", "100", "--every", "0.01", "--exec", cmd]) == 0
    t.join()
    assert flag.exists() and "CALLED  new beats old" in capsys.readouterr().out
    assert len(f.read_text().splitlines()) < 120


def test_watch_order_waits_for_the_scheduled_prefix(tmp_path, capsys):
    f = tmp_path / "live.jsonl"
    # Tasks 1..30 finished; task 0 was launched first and is still running.
    jsonl(f, [{"task": i, "arm": a, "score": int(a == "new")} for i in range(1, 31) for a in ("old", "new")])
    (tmp_path / "order.txt").write_text("\n".join(map(str, range(100))))
    args = ["watch", str(f), "--n", "100", "--once"]
    assert main(args) == 0
    assert main([*args, "--order", str(tmp_path / "order.txt")]) == 3
    assert "0/100 tasks" in capsys.readouterr().out


@posix
def test_run_stops_early_and_resumes(tmp_path, capsys):
    tasks = tmp_path / "tasks.txt"
    tasks.write_text("\n".join(f"t {i}" for i in range(80)))  # names with spaces must survive the shell
    log = tmp_path / "out.jsonl"
    args = ["run", "--tasks", str(tasks), "--arm", 'good=test -n {task}', "--arm", "bad=false {task}", "--out", str(log), "--jobs", "4"]
    assert main(args) == 0
    out = capsys.readouterr().out
    assert "CALLED  good" in out
    first = log.read_text()
    assert len(first.splitlines()) < 100
    assert main(args) == 0  # everything needed is on disk, so nothing runs again
    assert log.read_text() == first


@posix
def test_slow_tasks_do_not_let_fast_ones_vote_first(tmp_path):
    """Easy tasks finish instantly and favour 'fast'. Counting by completion would call it at once."""
    tasks = [f"easy{i}" for i in range(20)] + [f"hard{i}" for i in range(20)]
    counted = []
    fld, state = run(
        tasks,
        {"fast": "case {task} in easy*) exit 0;; *) sleep 0.05; exit 1;; esac", "slow": "case {task} in easy*) exit 1;; *) sleep 0.05; exit 0;; esac"},
        out=tmp_path / "o.jsonl",
        jobs=16,
        on_state=lambda f, s: counted.append(s.seen),
    )
    v = fld.pair("fast", "slow")
    assert not state.decided and v.wins == v.losses == 20
    assert counted == list(range(1, 41))


@posix
def test_timeout_counts_as_unsolved_and_last_line_scores(tmp_path):
    fld, _ = run(["a", "b"], {"x": "echo noise; echo 0.5 # {task}", "y": "sleep 5; echo 1 # {task}"}, out=tmp_path / "o", score="last-line", timeout=0.3)
    v = fld.pair("x", "y")
    assert v.total == pytest.approx(1.0)


@posix
def test_a_broken_scorer_fails_loudly(tmp_path):
    with pytest.raises(RuntimeError, match="not a score"):
        run(["a", "b"], {"x": "echo oops # {task}", "y": "echo 1 # {task}"}, out=tmp_path / "o", score="last-line")


def test_command_needs_a_placeholder(tmp_path):
    with pytest.raises(ValueError, match="placeholder"):
        run(["a"], {"x": "true", "y": "true {task}"}, out=tmp_path / "o")


def test_plan_and_shuffle(tmp_path, capsys):
    assert main(["plan", "--gap", "6", "--n", "300", "--sims", "20", "--cost", "1"]) == 0
    assert "300 tasks with early calling" in capsys.readouterr().out
    (tmp_path / "t").write_text("a\nb\nc\nd\n")
    main(["shuffle", str(tmp_path / "t"), "--seed", "1"])
    one = capsys.readouterr().out
    main(["shuffle", str(tmp_path / "t"), "--seed", "1"])
    assert capsys.readouterr().out == one and sorted(one.split()) == list("abcd")


def test_legacy_console_gets_an_ascii_chart(tmp_path):
    """Old Windows code pages cannot print box characters or every task name; neither may crash a run."""
    log = tmp_path / "r.jsonl"
    log.write_text("".join(json.dumps({"task": f"t{i}", "arm": m, "score": int(m == "\u65b0")}) + "\n" for i in range(30) for m in ("\u65b0", "old")), encoding="utf-8")
    src = Path(__file__).resolve().parents[1] / "src"
    env = {**os.environ, "PYTHONIOENCODING": "cp1252", "PYTHONUTF8": "0"}
    if src.is_dir():
        env["PYTHONPATH"] = str(src)
    r = subprocess.run([sys.executable, "-m", "earlycall", "watch", str(log), "--n", "40", "--once"], env=env, capture_output=True)
    out = r.stdout.decode("cp1252")
    assert r.returncode == 0, r.stderr
    assert "CALLED" in out and "#####" in out
