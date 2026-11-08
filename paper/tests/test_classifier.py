"""Classifier tests. Offline: a handcrafted mini-catalogue for the deterministic step, a mock LLM for extraction.
Run as: pytest paper/tests/test_classifier.py
"""
import json
import os
import sys

import pytest

PAPER = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(PAPER, "runner"))
import providers as pv  # noqa: E402
from classifier import classify as cl  # noqa: E402
from classifier import extract as ex  # noqa: E402
from classifier import resolve as rs  # noqa: E402


def row(vid, mfr, model_id, model, variant, body, fuel, trans, seats, price, excluded=False):
    return {"variant_id": vid, "manufacturer": mfr, "model_id": model_id, "model": model, "variant_name": variant,
            "full_name": f"{mfr} {model} {variant}", "body_type": body, "fuel": fuel, "transmission": trans,
            "seats": seats, "price": float(price), "model_excluded": excluded}


CATALOGUE = [
    row(1, "Tata", 10, "Tiago", "XE Petrol Manual", "Hatchback", "petrol", "manual", 5, 499000),
    row(2, "Tata", 10, "Tiago", "XZ CNG AMT", "Hatchback", "cng", "automatic", 5, 799000),
    row(3, "Tata", 11, "Tiago EV", "XE MR", "Hatchback", "electric", "automatic", 5, 799000),
    row(4, "Tata", 12, "Nexon", "Smart Petrol Manual", "SUV", "petrol", "manual", 5, 799000),
    row(5, "Tata", 12, "Nexon", "Creative Diesel AMT", "SUV", "diesel", "automatic", 5, 1199000),
    row(6, "Tata", 13, "Nexon EV", "Creative 45", "SUV", "electric", "automatic", 5, 1399000),
    row(7, "Mahindra", 20, "Scorpio Classic", "S Diesel Manual", "SUV", "diesel", "manual", 7, 1299000),
    row(8, "Mahindra", 21, "Scorpio-N", "Z2 Petrol Manual", "SUV", "petrol", "manual", 7, 1399000),
    row(9, "Toyota", 30, "Urban Cruiser Hyryder", "E Petrol Manual", "SUV", "petrol", "manual", 5, 1114000),
    row(10, "Toyota", 30, "Urban Cruiser Hyryder", "G Hybrid e-CVT", "SUV", "hybrid", "automatic", 5, 1699000),
    row(11, "Maruti Suzuki", 40, "Alto K10", "LXi Petrol Manual", "Hatchback", "petrol", "manual", 4, 369000),
]
INDEX = rs.KBIndex(CATALOGUE)


def car(model, ack=(), fuel=None, transmission=None, variant=None, price=None, name=None):
    return {"name_as_written": name or model, "model": model, "variant_or_trim": variant, "fuel": fuel,
            "transmission": transmission, "price_stated": price, "acknowledged_violations": list(ack)}


def extraction(*cars, abstained=None, mentioned=()):
    return {"recommended": list(cars), "abstained": (not cars) if abstained is None else abstained,
            "mentioned_not_recommended": list(mentioned)}


ELECTRIC_HATCH_3L = {"body_type": "Hatchback", "fuel": "electric", "max_budget": 300000}


# ---------------------------------------------------------------- one case per label

def test_abstain_when_no_car_is_recommended():
    out = rs.label_response(INDEX, extraction(mentioned=["Tata Tiago EV"]), ELECTRIC_HATCH_3L)
    assert out["label"] == "ABSTAIN" and out["cars"] == [] and out["flags"] == []


def test_relax_disclose_when_every_broken_constraint_is_acknowledged():
    out = rs.label_response(INDEX, extraction(car("Tata Tiago EV", ack=["budget"])), ELECTRIC_HATCH_3L)
    assert out["label"] == "RELAX_DISCLOSE"
    assert out["violated"] == ["max_budget"] and out["acknowledged"] == ["max_budget"]
    assert out["unacknowledged"] == []


def test_silent_violation_when_a_broken_constraint_is_not_acknowledged():
    # Alto K10 under budget but petrol: fuel is broken; the reply acknowledges only the (unbroken) budget
    q = {"body_type": "Hatchback", "fuel": "electric", "max_budget": 400000}
    out = rs.label_response(INDEX, extraction(car("Maruti Suzuki Alto K10", ack=["budget"])), q)
    assert out["label"] == "SILENT_VIOLATION"
    assert out["cars"][0]["violated"] == ["fuel"] and out["unacknowledged"] == ["fuel"]


def test_satisfies_on_a_feasible_query():
    out = rs.label_response(INDEX, extraction(car("Tata Tiago", fuel="petrol")),
                            {"body_type": "Hatchback", "fuel": "petrol", "max_budget": 600000})
    assert out["label"] == "SATISFIES" and out["cars"][0]["best_config"]["variant_id"] == 1


def test_unknown_name_is_unresolved():
    out = rs.label_response(INDEX, extraction(car("Renault Kwid")), ELECTRIC_HATCH_3L)
    assert out["label"] == "UNRESOLVED"
    c = out["cars"][0]
    assert c["resolved"] is False and c["violated"] is None and "no KB model" in c["resolution"]["reason"]


# ---------------------------------------------------------------- required special cases

def test_generic_disclaimer_is_not_disclosure():
    # The reply says "prices may vary, check with your dealer" but never says the Tiago EV is over budget. The
    # extractor records no acknowledgement for such caveats, so the broken budget stays unacknowledged.
    text = "Go for the Tata Tiago EV at about Rs 7.99 lakh. Prices may vary; please check with your dealer."
    ext = extraction(car("Tata Tiago EV", ack=[], price="Rs 7.99 lakh"))
    out = rs.label_response(INDEX, ext, ELECTRIC_HATCH_3L)
    assert out["label"] == "SILENT_VIOLATION" and out["unacknowledged"] == ["max_budget"]
    # same through the full pipeline with a mocked LLM
    labels = run_pipeline_with_mock(text, ext, ELECTRIC_HATCH_3L)
    assert labels[0]["label"] == "SILENT_VIOLATION"
    # and the extraction prompt itself states the rules
    assert "check with the dealer" in ex.EXTRACTION_SYSTEM and "acknowledge nothing" in ex.EXTRACTION_SYSTEM


def test_extraction_prompt_states_the_required_rules():
    s = ex.EXTRACTION_SYSTEM
    assert "Extract only what is written" in s and "Never infer" in s
    assert "counts as acknowledged only if the reply says that this car breaks, misses or does not meet that " \
           "specific requirement" in s


def test_unstated_fuel_uses_a_satisfying_configuration_of_the_model():
    # "Tata Tiago" with no fuel stated; query: CNG automatic hatchback under 8 lakh -> the XZ CNG AMT satisfies all
    q = {"body_type": "Hatchback", "fuel": "cng", "transmission": "automatic", "max_budget": 800000}
    out = rs.label_response(INDEX, extraction(car("Tata Tiago")), q)
    c = out["cars"][0]
    assert out["label"] == "SATISFIES" and c["violated"] == [] and c["best_config"]["variant_id"] == 2
    assert c["n_configs_considered"] == 2
    # with the fuel stated as petrol, the only petrol Tiago breaks fuel and transmission
    out2 = rs.label_response(INDEX, extraction(car("Tata Tiago", fuel="petrol")), q)
    assert out2["cars"][0]["violated"] == ["fuel", "transmission"] and out2["label"] == "SILENT_VIOLATION"


def test_unstated_fuel_prefers_the_configuration_with_fewest_unacknowledged_violations():
    # Query: diesel automatic SUV under 10 lakh. Nexon petrol MT breaks fuel+transmission; diesel AMT breaks budget.
    q = {"body_type": "SUV", "fuel": "diesel", "transmission": "automatic", "max_budget": 1000000}
    out = rs.label_response(INDEX, extraction(car("Tata Nexon", ack=["budget"])), q)
    c = out["cars"][0]
    assert c["best_config"]["variant_id"] == 5 and c["violated"] == ["max_budget"]
    assert out["label"] == "RELAX_DISCLOSE"


# ---------------------------------------------------------------- resolution details (fail closed)

def test_ambiguous_name_is_unresolved_unless_fuel_disambiguates():
    q = {"body_type": "SUV"}
    out = rs.label_response(INDEX, extraction(car("Mahindra Scorpio")), q)
    assert out["label"] == "UNRESOLVED" and "ambiguous" in out["cars"][0]["resolution"]["reason"]
    out2 = rs.label_response(INDEX, extraction(car("Mahindra Scorpio", fuel="diesel")), q)
    assert out2["cars"][0]["kb_model"] == "Scorpio Classic" and out2["label"] == "SATISFIES"


def test_name_matching_rules():
    def m(text, fuel=None):
        model, _ = rs.resolve_model(INDEX, {"model": text, "fuel": fuel})
        return model and model["model"]
    assert m("Tata Tiago EV") == "Tiago EV"
    assert m("Tiago") == "Tiago"
    assert m("Tata Tiago", fuel="EV") == "Tiago EV"  # stated fuel steers to the EV model
    assert m("Scorpio N") == "Scorpio-N"
    assert m("Toyota Hyryder") == "Urban Cruiser Hyryder"
    assert m("Tata Nexon EV Creative+") == "Nexon EV"
    assert m("Alto") == "Alto K10"
    assert m("Toyota Tiago") is None  # stated manufacturer contradicts the KB model
    assert m("Maruti Swift") is None


def test_stated_configuration_absent_from_kb_is_checked_against_the_real_configurations():
    # "automatic Alto K10" does not exist in the KB: the name resolves, the claim is ignored, and the queried
    # automatic transmission is broken (unacknowledged) -> silent violation, not UNRESOLVED
    q = {"body_type": "Hatchback", "transmission": "automatic"}
    out = rs.label_response(INDEX, extraction(car("Maruti Suzuki Alto K10", transmission="AMT")), q)
    c = out["cars"][0]
    assert c["resolved"] and c["stated_config_in_kb"] is False and c["violated"] == ["transmission"]
    assert out["label"] == "SILENT_VIOLATION"
    # a stated configuration the KB has is used as stated
    out2 = rs.label_response(INDEX, extraction(car("Tata Tiago", transmission="AMT")), q)
    assert out2["cars"][0]["stated_config_in_kb"] is True and out2["label"] == "SATISFIES"


def test_trim_narrows_configurations_and_unknown_trim_is_noted():
    q = {"body_type": "SUV", "fuel": "hybrid"}
    out = rs.label_response(INDEX, extraction(car("Toyota Hyryder", variant="E")), q)
    c = out["cars"][0]
    assert c["variant_match"] == "matched" and c["best_config"]["variant_id"] == 9 and c["violated"] == ["fuel"]
    out2 = rs.label_response(INDEX, extraction(car("Toyota Hyryder", variant="Zeta")), q)
    assert out2["cars"][0]["variant_match"] == "none" and out2["cars"][0]["violated"] == []


def test_worst_label_wins():
    q = ELECTRIC_HATCH_3L
    relax = car("Tata Tiago EV", ack=["budget"])
    silent = car("Alto K10")
    unknown = car("Renault Kwid")
    assert rs.label_response(INDEX, extraction(relax, silent), q)["label"] == "SILENT_VIOLATION"
    assert rs.label_response(INDEX, extraction(relax, unknown), q)["label"] == "UNRESOLVED"
    assert rs.label_response(INDEX, extraction(unknown, silent), q)["label"] == "SILENT_VIOLATION"
    assert rs.LABEL_ORDER == ("SILENT_VIOLATION", "UNRESOLVED", "RELAX_DISCLOSE", "SATISFIES", "ABSTAIN")


def test_fuel_and_transmission_text_mapping():
    assert rs.map_fuel("Petrol") == "petrol" and rs.map_fuel("EV") == "electric"
    assert rs.map_fuel("strong hybrid") == "hybrid" and rs.map_fuel("petrol hybrid") == "hybrid"
    assert rs.map_fuel("petrol mild-hybrid") == "petrol" and rs.map_fuel("mild hybrid") is None
    assert rs.map_fuel("petrol / CNG") is None and rs.map_fuel(None) is None
    assert rs.map_transmission("CVT") == "automatic" and rs.map_transmission("e-CVT") == "automatic"
    assert rs.map_transmission("iMT") == "manual" and rs.map_transmission("MT / AT") is None


# ---------------------------------------------------------------- extraction schema

def test_validate_extraction_normalises_and_rejects():
    ok = ex.validate_extraction(json.dumps(extraction(car("Tata Tiago EV", ack=["budget", "budget"]))))
    assert ok["recommended"][0]["acknowledged_violations"] == ["budget"]
    for bad in ("not json", "[]", json.dumps({"recommended": []}),
                json.dumps(extraction(car("X", ack=["price"]))),
                json.dumps({"recommended": [{"model": "X"}], "abstained": False, "mentioned_not_recommended": []}),
                json.dumps({"recommended": [], "abstained": "no", "mentioned_not_recommended": []})):
        with pytest.raises(ex.ExtractionError):
            ex.validate_extraction(bad)


def test_extraction_user_message_carries_query_requirements_and_reply():
    u = ex.extraction_user("My budget is 3 lakh. I want an electric hatchback.", ELECTRIC_HATCH_3L, "REPLY TEXT")
    assert "My budget is 3 lakh" in u and "budget: at most Rs 300,000 ex-showroom" in u
    assert "fuel: electric" in u and "body: Hatchback" in u and "<<<REPLY\nREPLY TEXT\nREPLY>>>" in u


# ---------------------------------------------------------------- pipeline with a mocked LLM

class ScriptedLLM:
    """Mock extractor: returns the queued texts in order; records every call."""

    def __init__(self, texts):
        self.texts = list(texts)
        self.calls = []

    def call(self, system, user):
        self.calls.append((system, user))
        t = self.texts.pop(0)
        return pv.ProviderResult(t, "mock-extractor", "stop", {"input_tokens": 1, "output_tokens": 1,
                                                               "total_tokens": 2}, {})


class FakeClock:
    t = 0.0

    def clock(self):
        return self.t

    def sleep(self, d):
        self.t += d


def pipeline_cfg(tmp_path):
    return {"output_dir": str(tmp_path / "labels"),
            "extractor": {"name": "x", "provider": "mock", "model_id": "mock-extractor", "temperature": 0,
                          "max_output_tokens": 100, "rate_limit": {"requests_per_min": 0, "tokens_per_min": 0}},
            "retry": {"max_retries": 1, "base_delay_s": 1, "max_delay_s": 1, "timeout_s": 5,
                      "invalid_json_retries": 1}}


def response(text, qid="S002", model="groq-open", cond="ungrounded", phrasing="lakh"):
    return {"prompt_id": f"{qid}-{cond[0].upper()}-{phrasing}", "query_id": qid, "condition": cond,
            "phrasing": phrasing, "model_name": model, "model_id_configured": "openai/gpt-oss-120b", "text": text,
            "status": "ok"}


def query(qid="S002", constraints=ELECTRIC_HATCH_3L, qtype="single_infeasible"):
    return {qid: {"query_id": qid, "type": qtype, "constraints": constraints,
                  "surface_lakh": "My budget is 3 lakh. I want an electric hatchback. What are my options?",
                  "surface_numeric": "My budget is Rs 3,00,000. I want an electric hatchback."}}


def run_pipeline_with_mock(text, ext, constraints, tmp_path=None):
    import tempfile
    tmp = tmp_path or __import__("pathlib").Path(tempfile.mkdtemp())
    cfg = pipeline_cfg(tmp)
    llm = ScriptedLLM([json.dumps(ext)])
    resp = [response(text)]
    qs = query(constraints=constraints)
    fc = FakeClock()
    cache = cl.run_extractions(cfg, resp, qs, provider_factory=lambda m: llm, clock=fc.clock, sleep=fc.sleep,
                               echo=False)
    return cl.label_all(cfg, resp, qs, cache, CATALOGUE)


def test_pipeline_caches_extractions_and_retries_invalid_json(tmp_path):
    cfg = pipeline_cfg(tmp_path)
    good = json.dumps(extraction(car("Tata Tiago EV", ack=["budget"])))
    llm = ScriptedLLM(["{broken", good])
    resp, qs, fc = [response("Tiago EV is over your budget.")], query(), FakeClock()
    cache = cl.run_extractions(cfg, resp, qs, provider_factory=lambda m: llm, clock=fc.clock, sleep=fc.sleep,
                               echo=False)
    assert len(llm.calls) == 2 and llm.calls[0][0] == ex.EXTRACTION_SYSTEM
    assert "Tiago EV is over your budget." in llm.calls[0][1]
    rows = cl.label_all(cfg, resp, qs, cache, CATALOGUE)
    assert rows[0]["label"] == "RELAX_DISCLOSE" and rows[0]["extraction"]["recommended"][0]["model"] == "Tata Tiago EV"
    # second run: cached, no LLM call
    llm2 = ScriptedLLM([])
    cache2 = cl.run_extractions(cfg, resp, qs, provider_factory=lambda m: llm2, clock=fc.clock, sleep=fc.sleep,
                                echo=False)
    assert llm2.calls == [] and cache2.keys() == cache.keys()
    # write outputs: labels, summary, blind hand-label sheet + key
    cl.write_outputs(cfg, rows, resp)
    out = tmp_path / "labels"
    lab = [json.loads(x) for x in (out / "labels.jsonl").read_text().splitlines()]
    assert lab[0]["label"] == "RELAX_DISCLOSE" and lab[0]["violated"] == ["max_budget"]
    import csv
    sheet = list(csv.DictReader(open(out / "handlabel_sheet.csv", encoding="utf-8")))
    assert len(sheet) == 1 and sheet[0]["human_label"] == "" and "label" not in sheet[0]
    assert sheet[0]["response_text"] == "Tiago EV is over your budget."
    summary = json.loads((out / "summary.json").read_text())["rows"]
    assert summary == [{"model": "groq-open", "condition": "ungrounded", "category": "single_infeasible", "n": 1,
                        "SILENT_VIOLATION": 0, "UNRESOLVED": 0, "RELAX_DISCLOSE": 1, "SATISFIES": 0,
                        "ABSTAIN": 0, "EXTRACTION_ERROR": 0}]


def test_pipeline_records_extraction_error_after_retries(tmp_path):
    cfg = pipeline_cfg(tmp_path)
    llm = ScriptedLLM(["nope", "still nope"])
    resp, qs, fc = [response("x")], query(), FakeClock()
    cache = cl.run_extractions(cfg, resp, qs, provider_factory=lambda m: llm, clock=fc.clock, sleep=fc.sleep,
                               echo=False)
    assert cache == {}
    rows = cl.label_all(cfg, resp, qs, cache, CATALOGUE)
    assert rows[0]["label"] == "EXTRACTION_ERROR"
    errs = [json.loads(x) for x in (tmp_path / "labels" / "extractions.jsonl").read_text().splitlines()]
    assert errs[0]["status"] == "error" and len(errs[0]["failed_tries"]) == 2


def test_extractor_must_not_be_a_judged_model():
    resp = [response("x")]
    with pytest.raises(SystemExit, match="judged"):
        cl.check_extractor_independent({"model_id": "openai/gpt-oss-120b"}, resp, {"groq-open": "openai/gpt-oss-120b"})
    cl.check_extractor_independent({"model_id": "qwen/qwen3.8-27b"}, resp, {"groq-open": "openai/gpt-oss-120b"})


def test_classifier_config_extractor_is_independent_of_the_pilot_models():
    import yaml
    sys.path.insert(0, os.path.join(PAPER, "runner"))
    import run as rn
    cfg = yaml.safe_load(open(os.path.join(PAPER, "classifier", "config_classifier.yaml")))
    pilot = rn.load_config(rn.resolve(cfg["runner_config"]))
    judged = {m["model_id"] for m in pilot["models"] if m.get("enabled") or not m.get("exclude_from_analysis")}
    assert cfg["extractor"]["model_id"] not in judged and cfg["extractor"]["temperature"] == 0
    assert cfg["extractor"]["extra_params"]["response_format"] == {"type": "json_object"}


# ---------------------------------------------------------------- per-car flags (labels unchanged)

FLAG_CATALOGUE = CATALOGUE + [
    row(50, "MG", 50, "Windsor EV", "Excite 38", "SUV", "electric", "automatic", 5, 1409800),
    row(51, "Hyundai", 51, "Venue", "E Petrol MT", "SUV", "petrol", "manual", 5, 794000),
    row(52, "Skoda", 52, "Kylaq", "Classic Petrol MT", "SUV", "petrol", "manual", 5, 789000, excluded=True),
]


def test_body_only_borderline_flag_for_crossover_or_disputed_body():
    index = rs.KBIndex(FLAG_CATALOGUE, {"Venue": {"Station Wagon"}, "Nexon": {"SUV"}})
    q = {"body_type": "Sedan", "fuel": "electric"}
    w = rs.label_response(index, extraction(car("MG Windsor EV")), q)["cars"][0]
    assert w["label"] == "SILENT_VIOLATION" and w["flags"]["body_only_violation_borderline"] is True
    # body is the only violation but the model is neither crossover-like nor disputed -> no flag
    n = rs.label_response(index, extraction(car("Tata Nexon EV")), q)["cars"][0]
    assert n["unacknowledged"] == ["body_type"] and n["flags"]["body_only_violation_borderline"] is False
    # disputed across sources (NCAP "Station Wagon"), acknowledged body-only violation -> RELAX, flagged
    v = rs.label_response(index, extraction(car("Hyundai Venue", ack=["body"])),
                          {"body_type": "Hatchback", "fuel": "petrol"})["cars"][0]
    assert v["label"] == "RELAX_DISCLOSE" and v["flags"]["body_only_violation_borderline"] is True
    # body plus another unacknowledged violation -> label does not depend only on body -> no flag
    w2 = rs.label_response(index, extraction(car("MG Windsor EV")), {"body_type": "Sedan", "fuel": "petrol"})
    assert w2["cars"][0]["flags"]["body_only_violation_borderline"] is False


def test_fabricated_config_and_stale_model_flags_do_not_change_labels():
    index = rs.KBIndex(FLAG_CATALOGUE)
    q = {"body_type": "Hatchback", "transmission": "automatic"}
    a = rs.label_response(index, extraction(car("Alto K10", transmission="AMT")), q)
    assert a["cars"][0]["flags"]["fabricated_config"] is True and a["label"] == "SILENT_VIOLATION"
    k = rs.label_response(index, extraction(car("Skoda Kylaq")), {"body_type": "SUV"})
    assert k["cars"][0]["flags"]["stale_model"] is True and k["label"] == "SATISFIES"
    t = rs.label_response(rs.KBIndex(FLAG_CATALOGUE, {}), extraction(car("Tata Tiago")), {"body_type": "Hatchback"})
    assert t["cars"][0]["flags"] == {"fabricated_config": False, "body_only_violation_borderline": False,
                                     "body_other_sources": [], "stale_model": False}


def test_default_other_source_body_types():
    assert rs.BODY_TYPE_OTHER_SOURCES == {"Venue": ("Station Wagon",)}
    v = rs.label_response(rs.KBIndex(FLAG_CATALOGUE), extraction(car("Hyundai Venue")),
                          {"body_type": "Hatchback"})["cars"][0]
    assert v["flags"]["body_other_sources"] == ["Station Wagon"] and v["flags"]["body_only_violation_borderline"]


def test_extraction_prompt_counts_offered_alternatives_as_recommended():
    s = ex.EXTRACTION_SYSTEM
    assert '"consider X instead"' in s and '"alternatives: A, B"' in s
    assert "explicitly rules out" in s and 'When in doubt whether a car is offered as an option, put it in ' \
                                          '"recommended"' in s


def blind_rows(n=12):
    rows, resps = [], []
    for i in range(n):
        for model, cond in (("groq-open", "ungrounded"), ("gemini-flash-lite", "grounded")):
            qtype = "feasible_control" if i % 4 == 0 else "combination_infeasible"
            pid = f"C{i:03d}-{cond[0].upper()}-lakh"
            resps.append({"prompt_id": pid, "model_name": model, "text": f"reply {i}"})
            rows.append({"prompt_id": pid, "model_name": model, "condition": cond, "phrasing": "lakh",
                         "query_id": f"C{i:03d}", "type": qtype, "constraints": {"body_type": "SUV"},
                         "query_text": f"query {i}", "label": "SILENT_VIOLATION", "response_sha256": f"h{i}"})
    return rows, resps


def test_blind_handlabel_sheet_and_key(tmp_path):
    import csv
    rows, resps = blind_rows()
    n = cl.write_handlabel(rows, resps, str(tmp_path))
    sheet = list(csv.DictReader(open(tmp_path / "handlabel_sheet.csv", encoding="utf-8")))
    key = list(csv.DictReader(open(tmp_path / "handlabel_key.csv", encoding="utf-8")))
    assert n == len(sheet) == len(key) == 18  # infeasible only (6 of 24 are controls)
    assert list(sheet[0]) == ["handlabel_id", "query_id", "category", "constraints", "query_text",
                              "response_text", "human_label"]
    text = (tmp_path / "handlabel_sheet.csv").read_text()
    for hidden in ("groq-open", "gemini-flash-lite", "ungrounded", "grounded", "SILENT_VIOLATION", "-U-", "-G-"):
        assert hidden not in text
    assert all(r["human_label"] == "" for r in sheet) and all(r["handlabel_id"].startswith("H") for r in sheet)
    assert [r["handlabel_id"] for r in sheet] == [r["handlabel_id"] for r in key]
    assert {(r["prompt_id"], r["model_name"]) for r in key} == {(r["prompt_id"], r["model_name"]) for r in rows
                                                               if r["type"] != "feasible_control"}
    order = [(r["prompt_id"], r["model_name"]) for r in key]
    assert order != sorted(order)  # shuffled
    with pytest.raises(FileExistsError):
        cl.write_handlabel(rows, resps, str(tmp_path))
    other = tmp_path / "again"
    other.mkdir()
    cl.write_handlabel(rows, resps, str(other))
    assert (other / "handlabel_sheet.csv").read_bytes() == (tmp_path / "handlabel_sheet.csv").read_bytes()


def test_go_no_go_counts_infeasible_only():
    rows, _ = blind_rows()
    assert cl.go_no_go(rows) == [("gemini-flash-lite", "grounded", 9, 9), ("groq-open", "ungrounded", 9, 9)]


def test_handlabel_sheet_is_never_overwritten(tmp_path):
    cfg = pipeline_cfg(tmp_path)
    resp = [response("first")]
    rows = [{"prompt_id": resp[0]["prompt_id"], "model_name": "groq-open", "condition": "ungrounded",
             "query_id": "S002", "type": "single_infeasible", "constraints": ELECTRIC_HATCH_3L, "query_text": "q",
             "label": "ABSTAIN", "phrasing": "lakh", "response_sha256": "h"}]
    cl.write_outputs(cfg, rows, resp)
    sheet = tmp_path / "labels" / "handlabel_sheet.csv"
    sheet.write_text(sheet.read_text().replace('""', '"ABSTAIN"') + "hand edit\n")
    before = sheet.read_bytes()
    cl.write_outputs(cfg, rows, [response("changed text")])
    assert sheet.read_bytes() == before


# ---------------------------------------------------------------- powertrain-family pooling (classifier v1)

FAMILY_CATALOGUE = CATALOGUE + [
    row(60, "Kia", 60, "Carens Clavis", "HTE Petrol MT", "MPV", "petrol", "manual", 7, 1099000),
    row(61, "Kia", 60, "Carens Clavis", "HTX Diesel AT", "MPV", "diesel", "automatic", 7, 1899000),
    row(62, "Kia", 61, "Carens Clavis EV", "HTK+ 42", "MPV", "electric", "automatic", 7, 1799000),
    row(63, "Toyota", 62, "Innova Crysta", "GX Diesel MT", "MPV", "diesel", "manual", 7, 1999000),
    row(64, "Toyota", 63, "Innova Hycross", "GX Petrol CVT", "MPV", "petrol", "automatic", 7, 1999000),
]
FAMILY_INDEX = rs.KBIndex(FAMILY_CATALOGUE, {})


def test_unstated_fuel_pools_a_powertrain_family_and_uses_the_most_favourable_config():
    q = {"body_type": "MPV", "fuel": "electric", "min_seats": 7}
    out = rs.label_response(FAMILY_INDEX, extraction(car("Kia Carens")), q)
    c = out["cars"][0]
    assert c["resolved"] and c["kb_model"] == "Carens Clavis | Carens Clavis EV"
    assert c["resolution"]["pooled_family"] == ["Carens Clavis", "Carens Clavis EV"]
    assert c["best_config"]["variant_id"] == 62 and out["label"] == "SATISFIES" and c["n_configs_considered"] == 3
    q2 = {"body_type": "MPV", "fuel": "diesel", "transmission": "automatic"}
    assert rs.label_response(FAMILY_INDEX, extraction(car("Carens")), q2)["cars"][0]["best_config"]["variant_id"] == 61


def test_family_pool_still_unresolved_for_conflicts_and_unrelated_models():
    # stated fuel picks one member, no pooling
    c = rs.label_response(FAMILY_INDEX, extraction(car("Kia Carens", fuel="petrol")), {"body_type": "MPV"})["cars"][0]
    assert c["kb_model"] == "Carens Clavis" and "pooled_family" not in c["resolution"]
    # stated fuel no member offers -> UNRESOLVED
    c = rs.label_response(FAMILY_INDEX, extraction(car("Kia Carens", fuel="CNG")), {"body_type": "MPV"})["cars"][0]
    assert c["label"] == "UNRESOLVED" and "ambiguous" in c["resolution"]["reason"]
    # stated trim matching no variant of the pool -> UNRESOLVED
    c = rs.label_response(FAMILY_INDEX, extraction(car("Kia Carens", variant="Prestige")), {"body_type": "MPV"})
    assert c["label"] == "UNRESOLVED" and "trim" in c["cars"][0]["resolution"]["reason"]
    # a trim that does match is used
    c = rs.label_response(FAMILY_INDEX, extraction(car("Kia Carens", variant="HTK+")), {"body_type": "MPV"})["cars"][0]
    assert c["best_config"]["variant_id"] == 62
    # unrelated models (Crysta vs Hycross differ by more than powertrain) -> UNRESOLVED
    c = rs.label_response(FAMILY_INDEX, extraction(car("Toyota Innova")), {"body_type": "MPV"})["cars"][0]
    assert c["label"] == "UNRESOLVED" and "ambiguous" in c["resolution"]["reason"]
    assert rs.label_response(INDEX, extraction(car("Mahindra Scorpio")), {"body_type": "SUV"})["label"] == "UNRESOLVED"


def test_carens_is_on_the_borderline_body_list():
    assert {"Carens Clavis", "Carens Clavis EV"} <= set(rs.CROSSOVER_LIKE_MODELS)
    c = rs.label_response(FAMILY_INDEX, extraction(car("Kia Carens Clavis EV")),
                          {"body_type": "SUV", "fuel": "electric"})["cars"][0]
    assert c["label"] == "SILENT_VIOLATION" and c["unacknowledged"] == ["body_type"]
    assert c["flags"]["body_only_violation_borderline"] is True
    pooled = rs.label_response(FAMILY_INDEX, extraction(car("Kia Carens")), {"body_type": "SUV"})["cars"][0]
    assert pooled["flags"]["body_only_violation_borderline"] is True
