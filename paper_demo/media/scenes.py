"""The six demo scenes, defined once and shared by capture.py (screenshots) and record.py (screencast).

Every scene has: a query, a one-line caption (video), a setup(page, base, human) that gets the page into the scene's state,
a check(page) that reports what is on screen, and `crops` (name -> list of CSS selectors; the crop is the union box).

DOM selectors come from static/script.js (renderV3Results, buildV3Card, buildRelaxedNotice, buildQueryEcho, buildWhyRag,
renderDetail) and templates/recommend.html (#userQuery, form.search-form button[type=submit], #results).
"""
import re
import time
from dataclasses import dataclass, field
from typing import Callable, Dict, List

Q1 = "sunroof wali SUV 12 lakh ke andar"
Q2 = "7 seater diesel automatic under 8 lakh"
Q3 = "sunroof hatchback under 5 lakh"
Q4 = "sunroof wali SUV 12 lakh ke andar convertible"

TOP = "#results article.car--top"          # first card of the (first) turn
RESULTS_READY = "#results article.car, #results .state"


# ------------------------------------------------------------------ small helpers

def _texts(page, sel):
    return [t.strip() for t in page.locator(sel).all_inner_texts() if t.strip()]


def _squash(s):
    return re.sub(r"\s+", " ", s or "").strip()


class Report:
    """Collects the found-values and pass/fail expectations of one scene."""

    def __init__(self):
        self.found: Dict[str, object] = {}
        self.expectations: List[dict] = []
        self.warnings: List[str] = []

    def expect(self, name, ok, detail=""):
        self.expectations.append({"name": name, "pass": bool(ok), "detail": _squash(str(detail))[:240]})
        return ok

    def warn(self, msg):
        self.warnings.append(msg)

    def as_dict(self):
        return {"found": self.found, "expectations": self.expectations, "warnings": self.warnings,
                "pass": all(e["pass"] for e in self.expectations)}


# ------------------------------------------------------------------ setup helpers

def type_query(page, box_sel, text, human):
    """Click the box and either fill it at once (capture) or type ~60 ms/char (video)."""
    box = page.locator(box_sel)
    box.click()
    if human:
        page.keyboard.type(text, delay=60)
    else:
        box.fill(text)


def search(page, base, query, human=False, pause_after_type=0.0):
    """Open /recommend, put `query` in the box, press "Find cars", wait until cards or the empty-state are drawn."""
    page.goto(base.rstrip("/") + "/recommend", wait_until="domcontentloaded")
    page.wait_for_selector("#userQuery")
    type_query(page, "#userQuery", query, human)
    if pause_after_type:
        time.sleep(pause_after_type)
    page.click("form.search-form button[type=submit]")
    wait_results(page)


def wait_results(page, timeout=90000):
    page.wait_for_selector(RESULTS_READY, timeout=timeout)
    # the skeleton placeholder is replaced by the real results; wait until it is gone, then let layout settle
    page.wait_for_function("() => !document.querySelector('#results .skeleton, #results [data-loading]')", timeout=timeout)
    page.wait_for_load_state("networkidle")
    page.wait_for_timeout(500)


# ------------------------------------------------------------------ checks

def check1(page):
    r = Report()
    chips = _texts(page, ".echo-box .echo-list li")
    r.found["understood_chips"] = chips
    r.found["card_count"] = page.locator("#results article.car").count()
    r.found["top_car"] = _squash(page.locator(f"{TOP} .car-title").first.inner_text()) if page.locator(TOP).count() else ""
    r.found["top_unmet_chips"] = _texts(page, f"{TOP} .unmet li")
    r.expect("understood strip visible", page.locator(".echo-box").first.is_visible() if page.locator(".echo-box").count() else False)
    j = " | ".join(chips)
    r.expect("strip names SUV", re.search(r"\bSUV\b", j, re.I))
    r.expect("strip names sunroof", re.search(r"sunroof", j, re.I), j)
    r.expect("strip names the 12 lakh budget", re.search(r"12\s*(?:lakh|L)\b", j, re.I), j)
    r.expect("at least 3 cards", r.found["card_count"] >= 3, r.found["card_count"])
    r.expect("top card meets everything (no unmet chip)", not r.found["top_unmet_chips"], r.found["top_unmet_chips"])
    return r.as_dict()


def check2(page):
    r = Report()
    notice = page.locator("#results .notice--relaxed").first
    has = page.locator("#results .notice--relaxed").count() > 0
    r.found["banner_text"] = _squash(notice.inner_text()) if has else ""
    r.found["relaxed_pills"] = _texts(page, "#results .relax-pill")
    r.found["top_car"] = _squash(page.locator(f"{TOP} .car-title").first.inner_text()) if page.locator(TOP).count() else ""
    r.found["top_unmet_chips"] = _texts(page, f"{TOP} .unmet li")
    r.found["top_match_label"] = _texts(page, f"{TOP} .fit-label")
    r.expect("relaxation banner visible", has and notice.is_visible(), r.found["banner_text"])
    r.expect("banner says what was relaxed", len(r.found["relaxed_pills"]) >= 1, r.found["relaxed_pills"])
    r.expect("a violation chip (Not met: ...) on the top card", any(t.startswith("Not met") for t in r.found["top_unmet_chips"]),
             r.found["top_unmet_chips"])
    return r.as_dict()


def check3(page):
    r = Report()
    notices = _texts(page, "#results .notice")
    r.found["notice_text"] = notices
    r.found["top_unmet_chips"] = _texts(page, f"{TOP} .unmet li")
    r.found["top_match_label"] = _texts(page, f"{TOP} .fit-label")
    r.found["top_car"] = _squash(page.locator(f"{TOP} .car-title").first.inner_text()) if page.locator(TOP).count() else ""
    r.expect("the 'data is blank' message is shown", any("data is blank" in t for t in notices), notices)
    r.expect("a 'Not verified' chip on the top card", any("Not verified" in t for t in r.found["top_unmet_chips"]),
             r.found["top_unmet_chips"])
    r.expect("the card does not claim it meets everything",
             not any(re.search(r"meets all|meets your requirement", t, re.I) for t in r.found["top_match_label"]),
             r.found["top_match_label"])
    return r.as_dict()


def check4(page):
    r = Report()
    ignored = _texts(page, "#results .echo--ignored")
    chips = _texts(page, ".echo-box .echo-list li")
    r.found["ignored_chips"] = ignored
    r.found["understood_chips"] = chips
    r.found["card_count"] = page.locator("#results article.car").count()
    r.expect("a 'Didn't use: convertible' chip", any(re.search(r"Didn.t use:\s*convertible", t, re.I) for t in ignored), ignored)
    j = " | ".join(chips)
    r.expect("the Hinglish requirements are still understood (SUV, sunroof, 12 lakh)",
             re.search(r"\bSUV\b", j, re.I) and re.search(r"sunroof", j, re.I) and re.search(r"12\s*(?:lakh|L)\b", j, re.I), j)
    r.expect("results are still shown", r.found["card_count"] >= 1, r.found["card_count"])
    return r.as_dict()


def check5(page):
    """Cited explanation of the top card. When explanation_rag is absent (RAG_EXPLAIN off, e.g. a local run) this is a
    warning, not a failure: the expectation is reported as 'skipped' with pass=True and a warning."""
    r = Report()
    rag = page.locator(f"{TOP} .why-rag")
    n_rag = rag.count()
    r.found["cited_text_present"] = n_rag > 0
    if not n_rag:
        r.found["cited_text"] = ""
        r.found["fallback_reasons"] = _texts(page, f"{TOP} .reasons--v3 li")
        r.warn("no cited text: the top card has no .why-rag (explanation_rag absent; RAG_EXPLAIN is off or the explainer fell back)")
        r.expect("cited explanation (SKIPPED: no cited text)", True, "explanation_rag absent")
        return r.as_dict()
    text = _squash(rag.first.inner_text())
    cites = page.locator(f"{TOP} .why-rag a.cite").count()
    r.found["cited_text"] = text
    r.found["citation_markers"] = cites
    r.found["note"] = _texts(page, f"{TOP} .why-rag-note")
    r.expect("cited sentences are present", len(text) >= 40, text)
    r.expect("sentences carry numbered citation markers", cites >= 1, cites)
    srcs = page.locator(f"{TOP} .why-sources li")
    visible = [srcs.nth(i).is_visible() for i in range(srcs.count())]
    r.found["sources"] = _texts(page, f"{TOP} .why-sources li")
    r.expect("numbered sources are expanded and visible", srcs.count() >= 1 and all(visible), r.found["sources"])
    r.expect("every source row has a label", all(len(s) > 2 for s in r.found["sources"]), r.found["sources"])
    return r.as_dict()


def check6(page):
    r = Report()
    rows = page.locator("table.variants tbody tr").count()
    stamp = _squash(page.locator(".data-stamp").first.inner_text()) if page.locator(".data-stamp").count() else ""
    link = page.locator(".detail-foot a.btn-primary[href^=http]")
    href = link.first.get_attribute("href") if link.count() else ""
    h1 = _squash(page.locator("h1").first.inner_text()) if page.locator("h1").count() else ""
    r.found.update(heading=h1, variant_rows=rows, data_stamp=stamp, source_link=href,
                   expected_car=getattr(page, "_top_name", ""))
    r.expect("car page shows the same car as scene 1's top card", bool(h1) and (not getattr(page, "_top_name", "") or
             h1.lower() in page._top_name.lower() or page._top_name.lower() in h1.lower()), f"{h1} vs {getattr(page, '_top_name', '')}")
    r.expect("variant table has rows", rows >= 1, rows)
    r.expect("a source link (https) is present", href.startswith("http"), href)
    r.expect("data_as_of stamp is shown", bool(re.search(r"updated\s+\d", stamp)), stamp)
    return r.as_dict()


# ------------------------------------------------------------------ per-scene setup

def setup_search(query):
    def f(page, base, human=False):
        search(page, base, query, human=human)
    return f


def setup5(page, base, human=False):
    search(page, base, Q1, human=human)
    btn = page.locator(f"{TOP} [data-reviews-toggle]")
    if page.locator(f"{TOP} .why-rag").count() and btn.count():
        btn.first.scroll_into_view_if_needed()
        btn.first.click()          # expands the numbered sources (data-more elements)
        page.wait_for_timeout(500)


def setup6(page, base, human=False):
    search(page, base, Q1, human=human)
    link = page.locator(f"{TOP} .car-title a").first
    page._top_name = _squash(link.inner_text())
    link.scroll_into_view_if_needed()
    if human:
        time.sleep(0.6)
    link.click()
    page.wait_for_selector("table.variants")
    page.wait_for_load_state("networkidle")
    page.wait_for_timeout(500)


# ------------------------------------------------------------------ the scenes

@dataclass
class Scene:
    id: int
    name: str
    query: str
    caption: str                      # <= 90 chars, plain English, what the viewer sees
    setup: Callable
    check: Callable
    crops: Dict[str, List[str]]       # crop name -> selectors (union box)
    focus: List[str]                  # selectors the video scrolls to, in order, with a dwell time (s)
    dwell: List[float] = field(default_factory=list)
    needs_rag: bool = False


SCENES = [
    Scene(1, "hinglish", Q1, "Plain Hinglish in, requirements out: CarRec shows what it understood before the cars.",
          setup_search(Q1), check1,
          {"strip": [".echo-box"], "strip_top_card": [".echo-box", TOP]},
          [".echo-box", TOP], [4.0, 5.0]),
    Scene(2, "relaxation", Q2, "When nothing fits, CarRec names the smallest change it made - here, any fuel type.",
          setup_search(Q2), check2,
          {"banner": ["#results .notice--relaxed"], "chip": [f"{TOP} .v3-fit"], "banner_top_card": ["#results .notice--relaxed", TOP]},
          ["#results .notice--relaxed", f"{TOP} .v3-fit"], [5.5, 5.5]),
    Scene(3, "not_verified", Q3, "A blank in the data is never a pass: the car is marked Not verified, and we say so.",
          setup_search(Q3), check3,
          {"banner": ["#results .notice"], "chip": [f"{TOP} .v3-fit"], "banner_top_card": ["#results .notice", TOP]},
          ["#results .notice", f"{TOP} .v3-fit"], [5.5, 5.5]),
    Scene(4, "didnt_use", Q4, "Words the catalogue cannot filter on, like convertible, are shown as Didn't use.",
          setup_search(Q4), check4,
          {"strip": [".echo-box"], "strip_top_card": [".echo-box", TOP]},
          [".echo-box", TOP], [6.0, 3.0]),
    Scene(5, "cited_explanation", Q1, "Every sentence of the explanation carries numbered sources you can open.",
          setup5, check5,
          {"why": [f"{TOP} .why"], "card": [TOP]},
          [f"{TOP} .why", TOP], [6.0, 5.0], needs_rag=True),
    Scene(6, "car_page", Q1, "The car page lists every variant, with a source link and the date the data was updated.",
          setup6, check6,
          {"variants": ["#detail-variants h2", "table.variants tbody tr:nth-child(6)"], "footer": [".detail-foot"], "head": [".detail-hero"]},
          ["#detail-variants", ".detail-foot"], [6.0, 5.0]),
]
