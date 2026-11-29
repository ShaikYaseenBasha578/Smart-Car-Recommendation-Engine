import io
import json
from unittest import mock

import live_check


def test_percentile():
    assert live_check.percentile([], 50) is None
    assert live_check.percentile([5], 95) == 5.0
    assert live_check.percentile([1, 2, 3, 4], 50) == 2.5
    assert live_check.percentile([10, 20, 30, 40, 50], 95) == 48.0


def test_draw_is_deterministic():
    a = live_check.draw_queries(10, 1130)
    assert [q["id"] for q in a] == [q["id"] for q in live_check.draw_queries(10, 1130)]
    assert len(a) == 10


def test_dry_run(tmp_path):
    out = tmp_path / "l.json"
    with mock.patch.object(live_check.urllib.request, "urlopen", side_effect=AssertionError("network used")):
        assert live_check.main(["--dry-run", "--n", "4", "--compare", "2", "--out", str(out)]) == 0
    res = json.loads(out.read_text())
    assert res["dry_run"] and len(res["queries"]) == 4 and len(res["comparisons"]) == 2
    assert res["cold_start"] is None and "live" not in res["comparisons"][0]
    assert isinstance(res["comparisons"][0]["offline"]["top8"], list)
    assert res["data_as_of_offline"]["exported"]


class _Resp(io.BytesIO):
    def __init__(self, body, status=200):
        super().__init__(body)
        self.status = status

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def test_live_run_with_mocked_urlopen(tmp_path):
    calls = []
    offline_top = None

    def fake_urlopen(req, timeout=None):
        calls.append((req.get_method(), req.full_url, req.headers.get("User-agent")))
        if req.get_method() == "GET":
            return _Resp(b"<html>")
        body = json.loads(req.data)
        payload = live_check.offline_response(body["query"])
        return _Resp(json.dumps(payload).encode())

    out = tmp_path / "l.json"
    with mock.patch.object(live_check.urllib.request, "urlopen", fake_urlopen), \
            mock.patch.object(live_check.time, "sleep", lambda s: None):
        assert live_check.main(["--n", "3", "--compare", "2", "--pace", "0", "--out", str(out)]) == 0
    res = json.loads(out.read_text())
    assert calls[0][0] == "GET" and all(c[2] == "carrec-demo-paper-check" for c in calls)
    assert res["cold_start"]["ready"] and res["latency"]["n_ok"] == 3 and res["latency"]["n_errors"] == 0
    assert res["n_compared_with_mismatch"] == 0 and res["data_as_of_live"] == res["data_as_of_offline"]


def test_cold_start_503_then_200():
    seq = iter([503, 503, 200])

    def fake(req, timeout=None):
        s = next(seq)
        if s != 200:
            raise live_check.urllib.error.HTTPError(req.full_url, s, "wake", {}, io.BytesIO(b""))
        return _Resp(b"ok")

    with mock.patch.object(live_check.urllib.request, "urlopen", fake), mock.patch.object(live_check.time, "sleep", lambda s: None):
        r = live_check.cold_start_probe("https://x.test")
    assert [a["status"] for a in r["attempts"]] == [503, 503, 200] and r["ready"]


def test_compare_sides_reports_both():
    a = {"top8": [["A", "B"]], "relaxation_message": None, "ignored_terms": []}
    b = {"top8": [["A", "C"]], "relaxation_message": None, "ignored_terms": []}
    m = live_check.compare_sides(a, b)
    assert m == [{"field": "top8", "live": [["A", "B"]], "offline": [["A", "C"]]}]
