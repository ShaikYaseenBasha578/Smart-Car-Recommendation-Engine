"""Results-page wording: the standard-summary note on mixed cited/template turns, "Prefers:" chips, the nothing-found headline.
Runs the real static/script.js in Node (vm), like tests/test_search_errors.py."""

import json

import pytest

from test_search_errors import needs_node, run_js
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
