"""Results-page wording: the standard-summary note on mixed cited/template turns, "Prefers:" chips, the nothing-found headline.
Runs the real static/script.js in Node (vm), like tests/test_search_errors.py."""

import json

import pytest
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]

from test_search_errors import client, needs_node, run_js  # noqa: F401
from test_v3_frontend import car, expert, owner  # noqa: F401  (same card fixture as the v3 tests)

CITED = {"sentences": [{"text": "Rides well.", "cites": ["f1"]}], "facts": {"f1": {"label": "Ride", "source": "Autocar India"}}}


def js(expr, **data):
    return run_js(f"(function(){{ const D = {json.dumps(data)}; return {expr}; }})()")


@needs_node
def test_mark_rag_text_notes_the_uncited_cars_only_when_some_car_is_cited():
    out = js("(() => { const r = [{variant_id: 1}, {variant_id: 2}, {variant_id: 3}];"
             "const idx = markRagText(r, D.ex, D.cars); return [idx, r.map(x => x.rag_fallback || null)]; })()",
             ex={"1": CITED}, cars={"2": {"passed": False, "reasons": ["bad_cite"]}})
    assert out == [[0, 1, 2], [None, "failed", "none"]]


@needs_node
def test_mark_rag_text_does_nothing_when_no_card_is_cited():
    out = js("(() => { const r = [{variant_id: 1}, {variant_id: 2}]; const idx = markRagText(r, D.ex, D.cars);"
             "return [idx, r.map(x => x.rag_fallback || null)]; })()", ex={}, cars={"1": {"passed": False, "reasons": ["x"]}})
    assert out == [[], [None, None]]


@needs_node
def test_card_shows_the_note_copy_and_not_on_a_cited_card():
    base = car()
    failed = js("buildV3Card(D.c, 0, 0, true, {}, false)", c={**base, "rag_fallback": "failed"})
    none = js("buildV3Card(D.c, 0, 0, true, {}, false)", c={**base, "rag_fallback": "none"})
    plain = js("buildV3Card(D.c, 0, 0, true, {}, false)", c=base)
    cited = js("buildV3Card(D.c, 0, 0, true, {}, false)", c={**base, "rag_fallback": "failed", "explanation_rag": CITED})
    assert "Standard summary: the AI text for this car didn&#39;t pass the source check." in failed or "didn't pass the source check" in failed
    assert "Standard summary: no checked AI text for this car." in none
    assert "Standard summary" not in plain and "Standard summary" not in cited
    assert 'class="why-rag-note"' in failed


@needs_node
def test_note_is_kept_when_the_card_has_no_reasons():
    html = js("buildV3Card(D.c, 0, 0, true, {}, false)", c={**car(), "reasons": [], "rag_fallback": "none"})
    assert "Standard summary: no checked AI text for this car." in html


INTENT = {"budget": {"min": None, "max": None}, "body_types": [], "fuel_types": [], "transmission": {}, "required_features": [],
          "soft_preferences": [], "use_case": None}


@needs_node
def test_soft_chips_say_prefers_in_words():
    it = {**INTENT, "budget": {"min": None, "max": 2000000}, "soft_preferences": ["safety"], "use_case": "family"}
    chips = js("understoodChips({intent: D.it}).chips", it=it)
    assert {"text": "Under ₹20 lakh", "kind": "ask"} in chips or chips[0]["kind"] == "ask"
    soft = [c["text"] for c in chips if c["kind"] == "soft"]
    assert soft == ["Prefers: family use", "Prefers: safety"]
    html = js("buildQueryEcho({intent: D.it})", it=it)
    assert "Prefers: safety" in html and "echo--soft" in html


@needs_node
def test_vague_panel_headline_only_when_nothing_was_found():
    empty = js("buildRelaxedNotice({personalised: false, recommendations: [{}], intent: D.it})", it=INTENT)
    assert "We didn't find a budget, body type or feature in that." in empty
    assert "Tap one to narrow it down" in empty and "general shortlist, not personalised" in empty
    soft_only = js("buildRelaxedNotice({personalised: false, recommendations: [{}], intent: D.it})", it={**INTENT, "soft_preferences": ["safety"]})
    assert "We didn't find" not in soft_only and "<strong>This is a general shortlist, not personalised</strong>" in soft_only
    personalised = js("buildRelaxedNotice({personalised: true, recommendations: [{}], intent: D.it})", it=INTENT)
    assert "We didn't find" not in personalised


@needs_node
def test_inline_mode_marks_template_cards_from_predicts_own_rag_block():
    cited = {**car(variant_id=1), "explanation_rag": CITED}
    other = car(variant_id=2)
    data = {"engine": "v3", "recommendations": [cited, other], "intent": INTENT, "personalised": True,
            "rag": {"status": "ok", "cars": {"1": {"passed": True}, "2": {"passed": False, "reasons": ["bad_cite"]}}}}
    html = js("(() => { const box = {innerHTML: ''}; renderResults(box, D.d, true, ''); return box.innerHTML; })()", d=data)
    assert html.count("Standard summary:") == 1 and "didn't pass the source check" in html.replace("&#39;", "'")
    no_rag = {**data, "rag": None}
    html = js("(() => { const box = {innerHTML: ''}; renderResults(box, D.d, true, ''); return box.innerHTML; })()", d=no_rag)
    assert "Standard summary" not in html


@needs_node
def test_a_failed_note_is_not_overwritten_when_a_cached_answer_is_drawn_again():
    r = [{"variant_id": 1, "explanation_rag": CITED}, {"variant_id": 2, "rag_fallback": "failed"}]
    out = js("(() => { const r = D.r; markRagText(r, {}, {}); return r[1].rag_fallback; })()", r=r)
    assert out == "failed"


# ---- UI polish batch: relaxed items, citation markers, favicon, stats note
@needs_node
def test_relaxed_items_are_plain_and_alternatives_say_drop():
    data = {"personalised": True, "recommendations": [{}], "intent": INTENT, "message": "x",
            "relaxation": {"moves": [{"label": "drop ventilated seats"}, {"label": "any fuel type"}],
                           "alternatives": [{"key": "budget", "label": "budget", "models": 1}]}}
    html = js("buildRelaxedNotice(D.d)", d=data)
    assert html.count('class="relax-pill"') == 2
    assert ">Drop budget <" in html and "Without budget" not in html


def test_css_polish_rules():
    css = (ROOT_DIR / "static" / "style.css").read_text()
    import re
    assert set(re.findall(r"font-weight: *(\d+)", css)) <= {"400", "600", "700"}
    assert ".cite + .cite { margin-left: 9px; }" in css and "inset: -4px" in css
    assert "font-size: 0.6875rem" not in css
    for d in re.findall(r"transition:[^;]*", css):
        assert not re.search(r"\b0\.(25|35|6)s\b", d), d
    assert "grid-template-rows 0.3s" in css


def test_favicon_is_served_and_linked(client):
    r = client.get("/favicon.ico")
    assert r.status_code == 200 and r.mimetype == "image/svg+xml" and b"<svg" in r.data
    assert client.get("/static/favicon.svg").status_code == 200
    for url in ("/", "/recommend", "/project", "/stats"):
        assert 'rel="icon"' in client.get(url).get_data(as_text=True), url


def test_stats_explains_fell_back():
    # the table only renders once the checker has run, so the template itself is checked
    html = (ROOT_DIR / "templates" / "stats.html").read_text()
    assert "Fell back = the car showed its standard summary instead of AI text." in html and 'href="/stats.json"' in html
