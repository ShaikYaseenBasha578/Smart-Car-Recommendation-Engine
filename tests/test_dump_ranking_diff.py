import importlib.util
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
_saved_env = os.environ.copy()
_spec = importlib.util.spec_from_file_location("dump_ranking", ROOT / "eval" / "dump_ranking.py")
M = importlib.util.module_from_spec(_spec)
sys.modules["dump_ranking"] = M
_spec.loader.exec_module(M)
os.environ.clear()
os.environ.update(_saved_env)


def test_diff_identical_nested():
    a = {"a": [1, {"b": "x", "c": [True, None]}]}
    b = {"a": [1, {"b": "x", "c": [True, None]}]}
    assert list(M._diff(a, b)) == []


def test_diff_floats_tolerance():
    assert list(M._diff({"x": 1.0}, {"x": 1.0 + 1e-10})) == []
    assert list(M._diff({"x": 1.0}, {"x": 1.001})) == ["/x: 1.0 vs 1.001"]


def test_diff_nan_handling():
    nan = float("nan")
    assert list(M._diff({"x": nan}, {"x": nan})) == []
    assert len(list(M._diff({"x": nan}, {"x": 1.0}))) == 1
    assert len(list(M._diff({"x": 1.0}, {"x": nan}))) == 1


def test_diff_key_only_in_one():
    assert list(M._diff({"x": 1}, {"y": 1})) == ["/x: only in one", "/y: only in one"]


def test_diff_list_length_mismatch():
    assert list(M._diff({"x": [1, 2]}, {"x": [1, 2, 3]})) == ["/x: length 2 vs 3"]


def test_diff_nested_path_format():
    assert list(M._diff({"a": [{"b": 1}]}, {"a": [{"b": 2}]})) == ["/a[0]/b: 1 vs 2"]


def test_diff_int_vs_float_identical():
    assert list(M._diff({"x": 1}, {"x": 1.0})) == []


def test_diff_string_change():
    assert list(M._diff({"x": "a"}, {"x": "b"})) == ["/x: 'a' vs 'b'"]


def test_main_diff_identical(tmp_path, monkeypatch, capsys):
    p1 = tmp_path / "a.json"
    p2 = tmp_path / "b.json"
    p1.write_text(json.dumps({"records": [{"id": 1, "score": 0.5}]}), encoding="utf-8")
    p2.write_text(json.dumps({"records": [{"id": 1, "score": 0.5}]}), encoding="utf-8")
    monkeypatch.setattr(sys, "argv", ["dump_ranking.py", "--diff", str(p1), str(p2)])
    rc = M.main()
    assert rc == 0
    assert "0 differences" in capsys.readouterr().out


def test_main_diff_different(tmp_path, monkeypatch, capsys):
    p1 = tmp_path / "a.json"
    p2 = tmp_path / "b.json"
    p1.write_text(json.dumps({"records": [{"id": 1, "score": 0.5}]}), encoding="utf-8")
    p2.write_text(json.dumps({"records": [{"id": 1, "score": 0.9}]}), encoding="utf-8")
    monkeypatch.setattr(sys, "argv", ["dump_ranking.py", "--diff", str(p1), str(p2)])
    rc = M.main()
    assert rc == 1
    assert "1 differences" in capsys.readouterr().out
