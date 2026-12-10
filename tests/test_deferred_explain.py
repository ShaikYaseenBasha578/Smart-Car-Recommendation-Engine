"""Deferred cited explanations: /predict makes no LLM call, POST /explain rebuilds the cars from the query and ids and
runs the same attach() as inline mode. Fake clients only: no network, no key."""
import contextlib
import io
import json

import pytest

from services.catalogue import get_catalogue
from services.recsys import llm_parse as L
from services.recsys import rag_explain as R

QUERY = "family suv under 15 lakh with sunroof"


class Echo:
    """One correct sentence per car, citing its price fact (same idea as tests/test_rag_explain.py)."""

    def __init__(self):
        self.calls, self.timeouts = 0, []

    def complete(self, system, user, timeout):
        self.calls += 1
        self.timeouts.append(timeout)
        cars = []
        for c in json.loads(user)["cars"]:
            price = next(f for f in c["facts"] if f["text"].startswith("Ex-showroom price"))
            text = price["text"].split(" (")[0].replace("Ex-showroom price", "It is priced")
            cars.append({"id": c["id"], "sentences": [f"{text}. [{price['id']}]"]})
        return L.ClientResult(json.dumps({"cars": cars}), 10, 10, "fake")


class Failing:
    def __init__(self, exc):
        self.exc, self.calls = exc, 0

    def complete(self, system, user, timeout):
        self.calls += 1
        raise self.exc


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    for k in ("GEMINI_API_KEY", "LLM_PARSER", "LLM_PARSER_CACHE_FILE", "RAG_EXPLAIN", "RAG_EXPLAIN_MODE",
              "RAG_EXPLAIN_DEFERRED_TIMEOUT", "LLM_PARSER_DAILY_CAP"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setattr(L, "_sleep", lambda s: None)
    L.clear_cache(), L.reset_cap(), L.reset_pacing(), L.clear_eval(), R.reset_stats()
    R.CLIENT_OVERRIDE = None
    yield
    R.CLIENT_OVERRIDE = None
    L.clear_cache(), L.reset_cap(), L.reset_pacing(), L.clear_eval()


@pytest.fixture(scope="module")
def client():
    from app import app
    app.config["TESTING"] = True
    return app.test_client()


def post(client, path, body):
    with contextlib.redirect_stdout(io.StringIO()):
        return client.post(path, json=body)


def deferred(monkeypatch, fake):
    monkeypatch.setenv("RAG_EXPLAIN", "on")
    monkeypatch.setenv("RAG_EXPLAIN_MODE", "deferred")
    R.CLIENT_OVERRIDE = fake


def shown_ids(client):
    data = post(client, "/predict", {"query": QUERY}).get_json()
    return data, [c["variant_id"] for c in data["recommendations"]]


def test_inline_mode_unchanged(client, monkeypatch):
    fake = Echo()
    monkeypatch.setenv("RAG_EXPLAIN", "on")
    R.CLIENT_OVERRIDE = fake
    data = post(client, "/predict", {"query": QUERY}).get_json()
    assert data["rag"]["status"] == "ok" and fake.calls == 1
    assert any("explanation_rag" in c for c in data["recommendations"])
    assert "ids" not in data["rag"]


def test_deferred_predict_makes_no_llm_call(client, monkeypatch):
    fake = Echo()
    deferred(monkeypatch, fake)
    data = post(client, "/predict", {"query": QUERY}).get_json()
    ids = [str(c["variant_id"]) for c in data["recommendations"]]
    assert fake.calls == 0
    assert data["rag"] == {"status": "deferred", "ids": ids}
    assert not any("explanation_rag" in c for c in data["recommendations"])


def test_explain_returns_passed_explanations(client, monkeypatch):
    fake = Echo()
    deferred(monkeypatch, fake)
    _, ids = shown_ids(client)
    r = post(client, "/explain", {"query": QUERY, "ids": ids})
    body = r.get_json()
    assert r.status_code == 200 and fake.calls == 1
    assert body["rag"]["status"] == "ok" and set(body["explanations"]) == {str(i) for i in ids}
    e = body["explanations"][str(ids[0])]
    assert e["sentences"][0]["cites"] and set(e["facts"]) == {c for s in e["sentences"] for c in s["cites"]}
    assert fake.timeouts == [30.0]


def test_explain_budget_is_configurable_and_does_not_leak(client, monkeypatch):
    fake = Echo()
    deferred(monkeypatch, fake)
    monkeypatch.setenv("RAG_EXPLAIN_DEFERRED_TIMEOUT", "7")
    _, ids = shown_ids(client)
    post(client, "/explain", {"query": QUERY, "ids": ids})
    assert fake.timeouts == [7.0]
    monkeypatch.setenv("RAG_EXPLAIN_TIMEOUT", "3")
    assert R._timeout() == 3.0


def test_explain_equals_inline_output(client, monkeypatch):
    monkeypatch.setenv("RAG_EXPLAIN", "on")
    R.CLIENT_OVERRIDE = Echo()
    inline = post(client, "/predict", {"query": QUERY}).get_json()
    ids = [c["variant_id"] for c in inline["recommendations"]]
    L.clear_cache(), L.reset_cap(), L.reset_pacing()
    monkeypatch.setenv("RAG_EXPLAIN_MODE", "deferred")
    out = post(client, "/explain", {"query": QUERY, "ids": ids}).get_json()
    want = {str(c["variant_id"]): c["explanation_rag"] for c in inline["recommendations"] if "explanation_rag" in c}
    assert want and out["explanations"] == want
    for k in ("status", "reason", "passed", "cars"):
        assert out["rag"][k] == inline["rag"][k]


def test_explain_ignores_extra_client_fields(client, monkeypatch):
    fake = Echo()
    deferred(monkeypatch, fake)
    _, ids = shown_ids(client)
    body = post(client, "/explain", {"query": QUERY, "ids": ids, "cards": [{"variant_id": ids[0], "Make": "Evil"}],
                                     "facts": ["x"], "intent": {"budget": 1}}).get_json()
    assert body["rag"]["status"] == "ok"
    assert "Evil" not in json.dumps(body)


def test_explain_fallback_on_llm_error(client, monkeypatch):
    deferred(monkeypatch, Failing(L.LLMError("timeout")))
    _, ids = shown_ids(client)
    r = post(client, "/explain", {"query": QUERY, "ids": ids})
    assert r.status_code == 200
    assert r.get_json()["rag"]["status"] == "fallback" and r.get_json()["rag"]["reason"] == "timeout"
    assert r.get_json()["explanations"] == {}


def test_explain_503_retry_uses_the_deferred_budget(client, monkeypatch):
    class Flaky(Echo):
        def complete(self, system, user, timeout):
            if self.calls == 0:
                self.calls += 1
                self.timeouts.append(timeout)
                raise L.LLMError("http_error", status_code=503)
            return super().complete(system, user, timeout)
    fake = Flaky()
    deferred(monkeypatch, fake)
    _, ids = shown_ids(client)
    out = post(client, "/explain", {"query": QUERY, "ids": ids}).get_json()
    assert out["rag"]["status"] == "ok" and fake.calls == 2 and fake.timeouts[0] == 30.0


def test_explain_rejects_bad_input(client, monkeypatch):
    deferred(monkeypatch, Echo())
    _, ids = shown_ids(client)
    known = get_catalogue()["variant_id"].tolist()
    bad = [
        {"ids": ids},                                              # no query
        {"query": "", "ids": ids},
        {"query": 5, "ids": ids},
        {"query": "x" * 1001, "ids": ids},
        {"query": QUERY},                                          # no ids
        {"query": QUERY, "ids": []},
        {"query": QUERY, "ids": "7"},
        {"query": QUERY, "ids": known[:11]},                       # too many
        {"query": QUERY, "ids": [10 ** 9]},                        # not in the catalogue
        {"query": QUERY, "ids": [ids[0], ids[0]]},
        {"query": QUERY, "ids": [True]},
        {"query": QUERY, "ids": ["abc"]},
        {"query": QUERY, "ids": ids, "drop": "x"},
    ]
    for body in bad:
        r = post(client, "/explain", body)
        assert r.status_code == 400 and "error" in r.get_json(), body
    r = client.post("/explain", data="nope", content_type="application/json")
    assert r.status_code == 400


def test_explain_off_when_rag_disabled(client, monkeypatch):
    fake = Echo()
    R.CLIENT_OVERRIDE = fake
    _, ids = shown_ids(client)
    r = post(client, "/explain", {"query": QUERY, "ids": ids})
    assert r.status_code == 200 and r.get_json()["rag"] == {"status": "fallback", "reason": "off"}
    assert fake.calls == 0


def test_explain_ids_not_in_the_rebuilt_list_are_stale(client, monkeypatch):
    fake = Echo()
    deferred(monkeypatch, fake)
    _, ids = shown_ids(client)
    others = [v for v in get_catalogue()["variant_id"].tolist() if v not in ids][:1]
    out = post(client, "/explain", {"query": QUERY, "ids": others}).get_json()
    assert out["rag"] == {"status": "fallback", "reason": "stale"} and fake.calls == 0


def test_daily_cap_is_enforced_on_explain(client, monkeypatch):
    fake = Echo()
    deferred(monkeypatch, fake)
    monkeypatch.setenv("LLM_PARSER_DAILY_CAP", "0")
    _, ids = shown_ids(client)
    out = post(client, "/explain", {"query": QUERY, "ids": ids}).get_json()
    assert out["rag"]["status"] == "fallback" and out["rag"]["reason"] == "daily_cap" and fake.calls == 0


def test_subset_or_reordered_ids_are_stale(client, monkeypatch):
    fake = Echo()
    deferred(monkeypatch, fake)
    _, ids = shown_ids(client)
    assert len(ids) >= 2
    for bad in (ids[:1], list(reversed(ids))):
        out = post(client, "/explain", {"query": QUERY, "ids": bad}).get_json()
        assert out["rag"] == {"status": "fallback", "reason": "stale"}
    assert fake.calls == 0


def test_explain_is_404_unless_deferred_and_v3(client, monkeypatch):
    fake = Echo()
    monkeypatch.setenv("RAG_EXPLAIN", "on")           # inline mode
    R.CLIENT_OVERRIDE = fake
    _, ids = shown_ids(client)
    fake.calls = 0
    assert post(client, "/explain", {"query": QUERY, "ids": ids}).status_code == 404
    monkeypatch.setenv("RAG_EXPLAIN_MODE", "deferred")
    monkeypatch.setenv("RANKER", "current")
    assert post(client, "/explain", {"query": QUERY, "ids": ids}).status_code == 404
    assert fake.calls == 0


def test_explain_never_makes_a_parse_call(client, monkeypatch):
    class Parser:
        calls = 0

        def complete(self, system, user, timeout):
            Parser.calls += 1
            return L.ClientResult(json.dumps({"constraints": [], "soft_preferences": []}), 1, 1, "fake")

    fake = Echo()
    deferred(monkeypatch, fake)
    monkeypatch.setenv("LLM_PARSER", "on")
    monkeypatch.setattr(L, "make_client", lambda: Parser())
    odd = QUERY + " zorblax quuxy"       # leftover words so the parser would be consulted
    data = post(client, "/predict", {"query": odd}).get_json()
    ids = [c["variant_id"] for c in data["recommendations"]]
    first = Parser.calls
    assert first >= 1  # /predict did consult the parser, so the check below is not vacuous
    L.clear_cache()                       # a parse-cache miss for /explain
    out = post(client, "/explain", {"query": odd, "ids": ids}).get_json()
    assert Parser.calls == first
    assert out["rag"]["status"] in ("ok", "fallback")


def test_explain_with_drop(client, monkeypatch):
    fake = Echo()
    deferred(monkeypatch, fake)
    drop_keys = ["budget"]
    plain = [c["variant_id"] for c in post(client, "/predict", {"query": QUERY}).get_json()["recommendations"]]
    data = post(client, "/predict", {"query": QUERY, "drop": drop_keys}).get_json()
    ids = [c["variant_id"] for c in data["recommendations"]]
    assert ids != plain                      # the drop changes what is shown, so ids only rebuild with it
    out = post(client, "/explain", {"query": QUERY, "ids": ids, "drop": drop_keys}).get_json()
    assert out["rag"]["status"] == "ok" and set(out["explanations"]) == {str(i) for i in ids}
    assert post(client, "/explain", {"query": QUERY, "ids": ids}).get_json()["rag"]["reason"] == "stale"


def test_cache_hit_explain_makes_no_llm_call(client, monkeypatch):
    fake = Echo()
    deferred(monkeypatch, fake)
    _, ids = shown_ids(client)
    a = post(client, "/explain", {"query": QUERY, "ids": ids}).get_json()
    b = post(client, "/explain", {"query": QUERY, "ids": ids}).get_json()
    assert fake.calls == 1 and b["rag"]["cached"] is True and b["explanations"] == a["explanations"]


def test_budget_override_resets_and_is_thread_local():
    import threading
    seen = {}
    with pytest.raises(RuntimeError):
        with R.budget_override(5.0):
            t = threading.Thread(target=lambda: seen.update(other=R._timeout()))
            t.start(), t.join()
            assert R._timeout() == 5.0
            raise RuntimeError("boom")
    assert seen["other"] != 5.0 and R._timeout() != 5.0
