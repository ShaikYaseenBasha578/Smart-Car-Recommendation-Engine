"""Per-sentence gating (RAG_SENTENCE_GATING). Off = the old all-or-nothing rule. Fake clients only: no network, no key."""
import contextlib
import io
import json

import pytest

from services.recsys import llm_parse as L
from services.recsys import rag_explain as R
from tests.test_rag_explain import CARD, NAMES, ctx, facts, fid
from tests.test_deferred_explain import QUERY, post, shown_ids  # noqa: F401


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    for k in ("GEMINI_API_KEY", "LLM_PARSER", "LLM_PARSER_CACHE_FILE", "RAG_EXPLAIN", "RAG_EXPLAIN_MODE",
              "RAG_EXPLAIN_DEFERRED_TIMEOUT", "LLM_PARSER_DAILY_CAP", "RAG_SENTENCE_GATING"):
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


def good_two(fs):
    return [f"The price is 12.5 lakh. [{fid(fs, 'Ex-showroom price')}]", f"It has 6 airbags. [{fid(fs, 'Airbags')}]"]


BAD = "It has 9 airbags. [f1]"           # number not in cited fact
BAD_LINK = "However it has 7 airbags. [f1]"


def test_off_is_all_or_nothing(monkeypatch):
    fs = facts()
    good = good_two(fs)
    out, why = R.check_car(good, ctx(fs), NAMES)
    assert out and why == []
    out, why = R.check_car([good[0], BAD], ctx(fs), NAMES)
    assert out is None and why
    monkeypatch.setenv("RAG_SENTENCE_GATING", "off")
    assert R.check_car([good[0], BAD], ctx(fs), NAMES) == (None, why)


def test_on_partial_pass_keeps_order(monkeypatch):
    monkeypatch.setenv("RAG_SENTENCE_GATING", "on")
    fs = facts()
    g = good_two(fs)
    third = f"Airbags: 6 airbags. [{fid(fs, 'Airbags')}]"
    out, why, dropped = R._check_car_detail([g[0], BAD, third], ctx(fs), NAMES)
    assert [s["text"] for s in out] == ["The price is 12.5 lakh.", "Airbags: 6 airbags."]
    assert [d["index"] for d in dropped] == [1] and dropped[0]["reasons"] == why and why
    # all-pass: nothing dropped
    out, why, dropped = R._check_car_detail(g, ctx(fs), NAMES)
    assert len(out) == 2 and why == [] and dropped == []


def test_on_all_failing_still_fails(monkeypatch):
    monkeypatch.setenv("RAG_SENTENCE_GATING", "on")
    out, why = R.check_car([BAD, "It has 8 airbags. [f1]"], ctx(), NAMES)
    assert out is None and why


def test_orphaned_connective_after_dropped_and_after_kept(monkeypatch):
    monkeypatch.setenv("RAG_SENTENCE_GATING", "on")
    fs = facts()
    g = good_two(fs)
    # after a dropped sentence: a true connective is dropped although it is correct
    also = f"Also it has 6 airbags. [{fid(fs, 'Airbags')}]"
    out, why, dropped = R._check_car_detail([BAD, also, g[0]], ctx(fs), NAMES)
    assert [s["text"] for s in out] == ["The price is 12.5 lakh."]
    assert dropped[1] == {"index": 1, "reasons": ["orphaned_connective"]}
    assert "orphaned_connective" in why
    # after a kept sentence: pronoun-led sentence stays
    out, why, dropped = R._check_car_detail([g[0], g[1], BAD], ctx(fs), NAMES)
    assert len(out) == 2 and [d["index"] for d in dropped] == [2]
    # first sentence is never dropped by the rule
    out, _, dropped = R._check_car_detail([g[1]], ctx(fs), NAMES)
    assert out and dropped == []
    # leading punctuation ignored, cascades
    out, _, dropped = R._check_car_detail([BAD, '"Also" ' + g[1], g[0]], ctx(fs), NAMES)
    assert [d["index"] for d in dropped] == [0, 1] and len(out) == 1
    out, why, dropped = R._check_car_detail([BAD, also, also], ctx(fs), NAMES)
    assert out is None and why.count("orphaned_connective") == 1


def test_it_and_this_model_stand_alone_but_this_makes_leans(monkeypatch):
    monkeypatch.setenv("RAG_SENTENCE_GATING", "on")
    fs = facts()
    cite = f"[{fid(fs, 'Airbags')}]"
    out, _, dropped = R._check_car_detail([BAD, f"It has 6 airbags. {cite}"], ctx(fs), NAMES)
    assert [s["text"] for s in out] == ["It has 6 airbags."] and [d["index"] for d in dropped] == [0]
    out, _, dropped = R._check_car_detail([BAD, f"This model has 6 airbags. {cite}"], ctx(fs), NAMES)
    assert len(out) == 1 and [d["index"] for d in dropped] == [0]
    out, _, dropped = R._check_car_detail([BAD, f"This makes 6 airbags standard. {cite}"], ctx(fs), NAMES)
    assert out is None
    for lean in ("This.", "That means 6 airbags.", "These help with 6 airbags.", "Also 6 airbags."):
        assert R._leans_on_previous(lean)
    for alone in ("It has 6 airbags.", "This model has 6 airbags.", "That SUV has 6 airbags.", "These cars have 6 airbags."):
        assert not R._leans_on_previous(alone)


def test_shape_count_and_whole_response_unchanged(monkeypatch):
    fs = facts()
    g = good_two(fs)[0]
    cases = [None, "text", [], [g, g, g, g], [{"nope": 1}]]
    off = [R.check_car(c, ctx(fs), NAMES) for c in cases]
    monkeypatch.setenv("RAG_SENTENCE_GATING", "on")
    assert [R.check_car(c, ctx(fs), NAMES) for c in cases] == off
    assert all(o[0] is None for o in off)
    contexts = {"7": ctx(fs)}
    for raw in ({"cars": "x"}, {"cars": [{"id": "7", "sentences": [g]}, {"id": "7", "sentences": [g]}]},
                {"cars": [{"id": "99", "sentences": [g]}]}):
        monkeypatch.setenv("RAG_SENTENCE_GATING", "off")
        a = R.check_response(raw, contexts, NAMES)
        monkeypatch.setenv("RAG_SENTENCE_GATING", "on")
        assert R.check_response(raw, contexts, NAMES) == a and a[1]


class Partial:
    """Per car: a correct price sentence, then a wrong-number sentence."""

    def __init__(self):
        self.calls = 0

    def complete(self, system, user, timeout):
        self.calls += 1
        cars = []
        for c in json.loads(user)["cars"]:
            price = next(f for f in c["facts"] if f["text"].startswith("Ex-showroom price"))
            text = price["text"].split(" (")[0].replace("Ex-showroom price", "It is priced")
            cars.append({"id": c["id"], "sentences": [f"{text}. [{price['id']}]", f"It has 999 airbags. [{price['id']}]"]})
        return L.ClientResult(json.dumps({"cars": cars}), 10, 10, "fake")


def test_inline_and_explain_carry_partial_to_card(client, monkeypatch):
    monkeypatch.setenv("RAG_EXPLAIN", "on")
    # off: every car fails
    R.CLIENT_OVERRIDE = Partial()
    data = post(client, "/predict", {"query": QUERY}).get_json()
    assert not any("explanation_rag" in c for c in data["recommendations"])
    L.clear_cache(), R.reset_stats()
    monkeypatch.setenv("RAG_SENTENCE_GATING", "on")
    data = post(client, "/predict", {"query": QUERY}).get_json()   # cached raw answer re-judged under the new setting
    cards = [c for c in data["recommendations"] if "explanation_rag" in c]
    assert cards and all(c["explanation_rag"]["partial"] and len(c["explanation_rag"]["sentences"]) == 1 for c in cards)
    assert R.stats()["cars_partial"] == len(cards)
    cid = str(cards[0]["variant_id"])
    assert data["rag"]["cars"][cid]["partial"] and data["rag"]["cars"][cid]["dropped"][0]["index"] == 1
    # deferred /explain path
    ids = [c["variant_id"] for c in data["recommendations"]]
    monkeypatch.setenv("RAG_EXPLAIN_MODE", "deferred")
    L.clear_cache()
    out = post(client, "/explain", {"query": QUERY, "ids": ids}).get_json()
    assert out["explanations"] and all(e["partial"] for e in out["explanations"].values())


def test_dropped_caveat_fails_the_car(monkeypatch):
    monkeypatch.setenv("RAG_SENTENCE_GATING", "on")
    fs = facts()
    g = good_two(fs)[0]
    for caveat in ("A pickup body type is not confirmed. [f1]", "Diesel is unavailable here. [f1]",
                   "It doesn't have a sunroof. [f1]"):
        out, why, dropped = R._check_car_detail([g, caveat], ctx(fs), NAMES)
        assert out is None and "dropped_caveat" in why and dropped == []
        assert R.check_car([g, caveat], ctx(fs), NAMES)[0] is None
    # off: also fails (all-or-nothing), without the extra reason
    monkeypatch.setenv("RAG_SENTENCE_GATING", "off")
    out, why = R.check_car([g, "A pickup body type is not confirmed. [f1]"], ctx(fs), NAMES)
    assert out is None and "dropped_caveat" not in why


def test_dropped_non_caveat_filler_is_still_partial(monkeypatch):
    monkeypatch.setenv("RAG_SENTENCE_GATING", "on")
    fs = facts()
    g = good_two(fs)[0]
    out, why, dropped = R._check_car_detail([g, "Your query asked for: 4-star crash rating. [f1]"], ctx(fs), NAMES)
    assert out and len(out) == 1 and len(dropped) == 1 and "dropped_caveat" not in why


def test_kept_caveat_is_fine(monkeypatch):
    monkeypatch.setenv("RAG_SENTENCE_GATING", "on")
    fs = facts()
    unk = next(f for f in fs if f.text.startswith("Unknown:"))
    kept_caveat = f"Ground clearance is not verified. [{unk.id}]"
    out, why, dropped = R._check_car_detail([good_two(fs)[0], kept_caveat], ctx(fs), NAMES)
    assert len(out) == 2 and dropped == [] and why == []


def test_cached_answer_is_rejudged_after_flipping_the_setting(client, monkeypatch):
    monkeypatch.setenv("RAG_EXPLAIN", "on")
    fake = Partial()
    R.CLIENT_OVERRIDE = fake
    off = post(client, "/predict", {"query": QUERY}).get_json()
    assert fake.calls == 1 and not any("explanation_rag" in c for c in off["recommendations"])
    monkeypatch.setenv("RAG_SENTENCE_GATING", "on")           # no clear_cache between the runs
    on = post(client, "/predict", {"query": QUERY}).get_json()
    assert fake.calls == 1 and on["rag"]["cached"] is True
    assert any(c.get("explanation_rag", {}).get("partial") for c in on["recommendations"])


def test_rag_eval_off_output_unchanged_and_partials_separated():
    from eval.rag_eval import summarise

    def row(cars):
        return {"q": {"id": "q"}, "error": None, "trace": None,
                "rag": {"status": "ok", "reason": None, "cached": True, "latency_ms": None, "cars": cars}}
    off = summarise([row({"1": {"passed": True, "reasons": []}, "2": {"passed": False, "reasons": ["absence_claim:is not"]}})])
    assert "partial_dropped_reasons" not in off and off["car_failure_reasons"] == {"absence_claim": 1}
    on = summarise([row({"1": {"passed": True, "reasons": ["query_only_citation"]},
                         "2": {"passed": False, "reasons": ["absence_claim:is not"]}})])
    assert on["car_failure_reasons"] == {"absence_claim": 1} and on["partial_dropped_reasons"] == {"query_only_citation": 1}
