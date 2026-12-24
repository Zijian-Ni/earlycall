import json
import zipfile
from pathlib import Path

import pytest

from earlycall.io import LoadError, load

DATA = Path(__file__).parent / "data"


def write(tmp_path, name, text):
    p = tmp_path / name
    p.write_text(text, encoding="utf-8")
    return p


def test_inspect_log_averages_epochs():
    raw = json.loads((DATA / "inspect-log.json").read_text())
    got = load(DATA / "inspect-log.json")["inspect-log"]
    assert len(got) == 12 and len(raw["samples"]) == 24
    for t, v in got.items():
        vals = [s["scores"]["match"]["value"] == "C" for s in raw["samples"] if str(s["id"]) == t]
        assert v == sum(vals) / 2
    assert load(DATA / "inspect-log.json", scorer="includes")
    with pytest.raises(LoadError, match="match, includes"):
        load(DATA / "inspect-log.json", scorer="nope")


def test_inspect_eval_archive(tmp_path):
    p = tmp_path / "run.eval"
    with zipfile.ZipFile(p, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("header.json", "{}")
        z.writestr("samples/a_epoch_1.json", json.dumps({"id": "a", "epoch": 1, "scores": {"m": {"value": "C"}}}))
        z.writestr("samples/b_epoch_1.json", json.dumps({"id": "b", "epoch": 1, "scores": None}))
    assert load(p) == {"run": {"a": 1.0, "b": 0.0}}


def test_promptfoo_splits_providers():
    assert load(DATA / "promptfoo.json") == {"base": {"0": 0.0, "1": 1.0, "2": 1.0}, "new": {"0": 1.0, "1": 1.0, "2": 0.0}}


def test_swebench_report_and_submission(tmp_path):
    p = write(tmp_path, "r.json", json.dumps({"total_instances": 3, "resolved_ids": ["x"], "unresolved_ids": ["y"], "error_ids": ["z"], "resolved_instances": 1}))
    assert load(p) == {"r": {"x": 1.0, "y": 0.0, "z": 0.0}}
    p = write(tmp_path, "s.json", json.dumps({"no_generation": [], "no_logs": ["q"], "resolved": ["x"]}))
    assert load(p) == {"s": {"x": 1.0, "q": 0.0}}


def test_generic_formats_agree(tmp_path):
    want = {"m": {"1": 1.0, "2": 0.0}}
    assert load(write(tmp_path, "m.jsonl", '{"task": 1, "passed": true}\n{"task": 2, "passed": false}\n')) == want
    assert load(write(tmp_path, "m.csv", "task,score\n1,1\n2,0\n")) == want
    assert load(write(tmp_path, "m.json", '[{"task": "1", "score": 1}, {"task": "2", "score": "fail"}]')) == want
    assert load(write(tmp_path, "m.json", '{"1": true, "2": 0}')) == want


def test_one_file_with_a_system_column(tmp_path):
    p = write(tmp_path, "all.jsonl", "\n".join(json.dumps({"doc_id": i, "model": m, "acc": i % 2}) for i in range(3) for m in "ab"))
    assert load(p) == {m: {"0": 0.0, "1": 1.0, "2": 0.0} for m in "ab"}


@pytest.mark.parametrize("text,msg", [('{"foo": "bar"}', "not recognised"), ('[{"task": 1}]', "score field"), ('[{"score": 1}]', "task field"), ('[{"task": 1, "score": 7}]', "outside")])
def test_clear_errors(tmp_path, text, msg):
    with pytest.raises(LoadError, match=msg):
        load(write(tmp_path, "x.json", text))
