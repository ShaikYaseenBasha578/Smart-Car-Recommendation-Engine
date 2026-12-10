"""/stats, /stats.json, the extra counters and the rag_outcome log line. Fake clients only: no network, no key."""
import logging

import pytest

from services.recsys import llm_parse as L
from services.recsys import rag_explain as R
from services.recsys.api import recommend
from tests.test_rag_explain import NO_EVIDENCE, Echo, Failing
from tests.test_sentence_gating import Partial

SECRET_QUERY = "zebra-quartz family suv under 15 lakh with sunroof"


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    monkeypatch.delenv("LLM_PARSER_CACHE_FILE", raising=False)
    monkeypatch.delenv("RAG_EXPLAIN", raising=False)
    monkeypatch.setattr(L, "_sleep", lambda s: None)
    L.clear_cache(), L.reset_cap(), L.reset_pacing(), L.clear_eval(), R.reset_stats()
    R.CLIENT_OVERRIDE = None
    yield
    R.CLIENT_OVERRIDE = None
    L.clear_cache(), L.reset_cap(), L.reset_pacing(), L.clear_eval(), R.reset_stats()


@pytest.fixture
def client():
    from app import app
    app.config["TESTING"] = True
    return app.test_client()


def run(fake, monkeypatch, query=SECRET_QUERY, gating=False):
    monkeypatch.setenv("RAG_EXPLAIN", "on")
    monkeypatch.setenv("RAG_SENTENCE_GATING", "on" if gating else "off")
    R.CLIENT_OVERRIDE = fake
    return recommend(query, evidence=NO_EVIDENCE)


def test_existing_stats_keys_unchanged(monkeypatch):
    run(Echo(), monkeypatch)
    s = R.stats()
    for k in ("cars_seen", "cars_passed", "called", "tokens_in", "tokens_out"):
        assert k in s
    assert s["cars_seen"] == s["cars_passed"] > 0 and s["called"] == 1


def test_counters_requests_latency_and_start_time(monkeypatch):
    assert R.stats()["started_at"] and R.stats()["latency_median_ms"] is None
    run(Echo(), monkeypatch)
    run(Echo(), monkeypatch)                      # same query: cache hit, no new latency sample
    s = R.stats()
    assert s["requests"] == 2 and s["called"] == 1 and s["cache_hits"] == 1
    assert s["latency_n"] == 1 and s["latency_median_ms"] is not None and s["latency_p95_ms"] is not None


def test_latency_keeps_last_200_and_percentiles():
    for i in range(1, 251):
        R._note_latency(i / 1000.0)
    s = R.stats()
    assert s["latency_n"] == 200                  # samples 51..250 ms remain
    assert s["latency_median_ms"] == 150.0 and s["latency_p95_ms"] == 240.0


def test_dropped_and_fail_counters(monkeypatch):
    run(Partial(), monkeypatch, gating=True)
    s = R.stats()
    assert s["cars_partial"] > 0 and s["dropped_number_not_in_cited"] == s["cars_partial"]
    L.clear_cache()
    run(Failing(L.LLMError("timeout")), monkeypatch)
    assert R.stats()["fallback_timeout"] == 1 and R.stats()["fail_timeout"] > 0


def test_blocked_counts_only_judged_cars_and_fallback_label(client, monkeypatch):
    run(Failing(L.LLMError("timeout")), monkeypatch)
    assert R.stats()["fail_timeout"] > 0 and not any(k.startswith("blocked_") for k in R.stats())
    L.clear_cache()
    run(Partial(), monkeypatch)                       # gating off: every car judged and blocked
    s = R.stats()
    assert s["blocked_number_not_in_cited"] == s["cars_seen"] - s.get("cars_passed", 0) - s["fail_timeout"]
    v = R.stats_view()
    assert [r["code"] for r in v["car_fallback_reasons"]] == ["number_not_in_cited"]
    R._inc("fallback_shape:no_cars_list")
    assert any(r["code"] == "shape" and r["label"] == "Answer in the wrong format" for r in R.stats_view()["whole_answer_failures"])


def test_rag_logger_emits_only_rag_outcome_without_detail(monkeypatch):
    import io
    from app import app  # noqa: F401  (installs the handler)
    lg = logging.getLogger("carrec.rag_explain")
    buf = io.StringIO()
    h = logging.StreamHandler(buf)
    lg.addHandler(h)
    try:
        run(Failing(L.LLMError("http_error", detail="403 SECRETDETAIL zebra")), monkeypatch)
    finally:
        lg.removeHandler(h)
    out = buf.getvalue()
    assert lg.level == logging.INFO and lg.propagate is False
    assert "SECRETDETAIL" not in out and "zebra" not in out
    assert all(line.startswith("rag_outcome") or line.startswith("rag explain fallback: http_error")
               for line in out.splitlines() if line)
    assert "rag_outcome status=fallback reason=http_error" in out


def test_log_line_has_no_query_or_names(monkeypatch):
    import io
    from app import app  # noqa: F401  (installs the handler)
    lg = logging.getLogger("carrec.rag_explain")
    buf = io.StringIO()
    h = logging.StreamHandler(buf)
    lg.addHandler(h)
    try:
        run(Partial(), monkeypatch, gating=True)
    finally:
        lg.removeHandler(h)
    text = buf.getvalue()
    lines = [l for l in text.splitlines() if l.startswith("rag_outcome")]
    assert len(lines) == 1
    assert "status=ok" in lines[0] and "dropped=number_not_in_cited:" in lines[0] and "latency_ms=" in lines[0]
    for needle in ("zebra", "quartz", "Creta", "Nexon", "Hyundai", "airbags"):
        assert needle not in text


def test_stats_pages_empty(client):
    page = client.get("/stats")
    html = page.get_data(as_text=True)
    assert page.status_code == 200 and 'name="robots" content="noindex"' in html
    assert "Explanation checker stats" in html and "reset on every restart or deploy" in html
    assert "No explanations yet since the last restart." in html
    data = client.get("/stats.json").get_json()
    assert data["requests"] == 0 and data["cars"]["seen"] == 0 and data["car_fallback_reasons"] == []


def test_stats_pages_with_data_and_no_query_text(client, monkeypatch):
    run(Partial(), monkeypatch, gating=True)
    L.clear_cache()
    run(Failing(L.LLMError("timeout")), monkeypatch)
    html = client.get("/stats").get_data(as_text=True)
    assert "No explanations yet" not in html
    assert "A number not in the cited facts" in html and "<code>number_not_in_cited</code>" in html
    assert "The model took too long" in html and "Passed with a dropped sentence" in html
    assert "zebra" not in html and "Creta" not in html
    raw = client.get("/stats.json").get_data(as_text=True)
    assert "zebra" not in raw and "Creta" not in raw
    data = client.get("/stats.json").get_json()
    assert data["requests"] == 2 and data["whole_answer_failures"][0]["code"] == "timeout"
    assert data["dropped_sentences"][0]["code"] == "number_not_in_cited"


def test_stats_routes_make_no_model_call(client, monkeypatch):
    fake = Echo()
    run(fake, monkeypatch)
    calls = fake.calls
    client.get("/stats"), client.get("/stats.json")
    assert fake.calls == calls
