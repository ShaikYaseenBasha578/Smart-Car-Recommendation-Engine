#!/usr/bin/env python3
"""Write numbers.tex (one \\newcommand per number) and numbers.json (audit trail).

Every value is derived from the frozen JSON files in paper_demo/results/, data/catalogue_v3/catalogue_meta.json,
paper_demo/rag/queries_step3.jsonl, and (brand count only) data/catalogue_v3/catalogue.csv. No typed constants.
"""
import csv
import json
import re
import statistics
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
RES = ROOT / "paper_demo" / "results"
MAIN = "paper_demo/results/demo_v1_main.json"
HELD = "paper_demo/results/demo_v1_heldout.json"

OUT = {}  # name -> (value, source, keypath)


def load(p):
    return json.loads(Path(p).read_text())


def q(x, places):
    d = Decimal(str(x)).quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP)
    return f"{d:.{places}f}"


def pct(num, den, places=1):
    return q(Decimal(num) * 100 / Decimal(den), places)


def add(name, value, src, path):
    assert re.fullmatch(r"[A-Za-z]+", name), name
    assert name not in OUT, name
    OUT[name] = (str(value), src, path)


def main():
    meta = load(ROOT / "data/catalogue_v3/catalogue_meta.json")
    mid = "data/catalogue_v3/catalogue_meta.json"
    add("CatVariants", meta["row_count"], mid, "row_count")
    add("CatExcludedNoPrice", meta["excluded_no_price"]["count"], mid, "excluded_no_price.count")
    add("CatExportDate", meta["export_utc"][:10], mid, "export_utc[:10]")
    add("CatExportYear", meta["export_utc"][:4], mid, "export_utc[:4]")
    for fuel, v in meta["fuel_type_distribution"].items():
        add("CatFuel" + fuel.capitalize(), v, mid, f"fuel_type_distribution.{fuel}")
    with open(ROOT / "data/catalogue_v3/catalogue.csv", newline="") as f:
        rows = list(csv.DictReader(f))
    add("CatBrands", len({r["make"] for r in rows}), "data/catalogue_v3/catalogue.csv", "distinct make")
    add("CatModels", len({(r["make"], r["model"]) for r in rows}), "data/catalogue_v3/catalogue.csv", "distinct (make, model)")

    rc = load(RES / "recheck.json")["files"]
    rs = load(RES / "relax_stats.json")["files"]
    sl = load(RES / "slices.json")["files"]
    relaxed_total = one = mx = 0
    for P, F in (("Main", MAIN), ("Held", HELD)):
        d = load(ROOT / F)
        s = d["summary"]
        cs, vs = s["constraint_satisfaction"], s["verified_satisfaction"]
        add(P + "N", d["n_queries"], F, "n_queries")
        add(P + "WithCars", cs["queries_with_cars"], F, "summary.constraint_satisfaction.queries_with_cars")
        add(P + "NoViolation", cs["queries_zero_violations"], F, "summary.constraint_satisfaction.queries_zero_violations")
        add(P + "NoViolationPct", pct(cs["queries_zero_violations"], cs["queries_with_cars"]), F, "queries_zero_violations / queries_with_cars")
        add(P + "Verified", vs["queries_verified"], F, "summary.verified_satisfaction.queries_verified")
        add(P + "VerifiedPct", pct(vs["queries_verified"], vs["queries_with_cars"]), F, "queries_verified / queries_with_cars")
        add(P + "Unverified", vs["queries_with_unverified"], F, "summary.verified_satisfaction.queries_with_unverified")
        add(P + "NoCars", sum(1 for r in d["records"] if not r["n_returned"]), F, "records[].n_returned == 0")
        rr = s["relaxed_responses"]
        add(P + "RelaxedN", rr["n"], F, "summary.relaxed_responses.n")
        add(P + "RelaxedTruthful", rr["truthfully_labelled"], F, "summary.relaxed_responses.truthfully_labelled")
        eh = s["empty_handling"]
        add(P + "OverN", eh["expect_empty_queries"], F, "summary.empty_handling.expect_empty_queries")
        add(P + "OverRelaxed", eh["outcomes"]["relaxed_truthfully_labelled"], F, "summary.empty_handling.outcomes.relaxed_truthfully_labelled")
        add(P + "OverMislabelled", eh["outcomes"]["relaxed_but_mislabelled"], F, "summary.empty_handling.outcomes.relaxed_but_mislabelled")
        add(P + "OverEmpty", eh["outcomes"]["empty"], F, "summary.empty_handling.outcomes.empty")
        add(P + "OverUnmarked", eh["outcomes"]["cars_returned_unmarked"], F, "summary.empty_handling.outcomes.cars_returned_unmarked")
        c = rc[F]["counts"]
        # Over-constrained queries answered with cars but no relaxation ("cars_returned_unmarked") are split by the
        # recheck disclosure test: disclosure_pass = the response says the cars are listed because the data is blank and
        # lists the unverified fields. silent = unmarked - disclosed; disclosure_fail would also be silent, so this
        # subtraction counts both "no disclosure" cases. (In both sets: unmarked == disclosure_pass, so silent = 0.)
        add(P + "OverBlank", c["disclosure_pass"], "paper_demo/results/recheck.json", f"files.{F}.counts.disclosure_pass")
        add(P + "OverSilent", eh["outcomes"]["cars_returned_unmarked"] - c["disclosure_pass"], F + " + recheck.json",
            "empty_handling.outcomes.cars_returned_unmarked - recheck.counts.disclosure_pass")
        add(P + "FalseEmpty", len(eh["false_empty_on_satisfiable_queries"]), F, "len(summary.empty_handling.false_empty_on_satisfiable_queries)")
        add(P + "FilterErr", c["filter_error"], "paper_demo/results/recheck.json", f"files.{F}.counts.filter_error")
        add(P + "ParseErr", c["parse_error"], "paper_demo/results/recheck.json", f"files.{F}.counts.parse_error")
        pa = s["parse_accuracy"]
        tp = sum(v["tp"] for v in pa.values()); fp = sum(v["fp"] for v in pa.values()); fn = sum(v["fn"] for v in pa.values())
        add(P + "ParseP", q(Decimal(tp) / (tp + fp), 3), F, "sum(parse_accuracy.*.tp) / (tp + fp)")
        add(P + "ParseR", q(Decimal(tp) / (tp + fn), 3), F, "sum(parse_accuracy.*.tp) / (tp + fn)")
        pc = s["paraphrase_consistency"]
        add(P + "ParaGroups", pc["groups"], F, "summary.paraphrase_consistency.groups")
        add(P + "ParaJaccard", q(pc["mean_jaccard_top5"], 3), F, "summary.paraphrase_consistency.mean_jaccard_top5")
        vh = s["vague_handling"]
        add(P + "VagueN", vh["n"], F, "summary.vague_handling.n")
        add(P + "VagueFlagged", vh["labelled_not_personalised"], F, "summary.vague_handling.labelled_not_personalised")
        ag = rs[F]["aggregate"]
        add(P + "MedModels", ag["median_models_returned"], "paper_demo/results/relax_stats.json", f"files.{F}.aggregate.median_models_returned")
        add(P + "MedBudgetOnly", ag["median_baseline_budget_only_models"], "paper_demo/results/relax_stats.json", f"files.{F}.aggregate.median_baseline_budget_only_models")
        add(P + "MedDropAll", ag["median_baseline_drop_all_models"], "paper_demo/results/relax_stats.json", f"files.{F}.aggregate.median_baseline_drop_all_models")
        relaxed_total += ag["n_relaxed"]
        one += ag["n_constraints_relaxed_histogram"].get("1", 0)
        mx = max([mx] + [int(k) for k in ag["n_constraints_relaxed_histogram"]])
        h = sl[F]["categories"]["hinglish"]
        sf = "paper_demo/results/slices.json"
        add(P + "HingN", h["n_queries"], sf, f"files.{F}.categories.hinglish.n_queries")
        add(P + "HingNoViolation", h["n_zero_violations"], sf, f"files.{F}.categories.hinglish.n_zero_violations")
        add(P + "HingVerified", h["n_verified"], sf, f"files.{F}.categories.hinglish.n_verified")
        add(P + "HingParseP", q(h["parse"]["micro_precision"], 3), sf, f"files.{F}.categories.hinglish.parse.micro_precision")
        add(P + "HingParseR", q(h["parse"]["micro_recall"], 3), sf, f"files.{F}.categories.hinglish.parse.micro_recall")
    rf = "paper_demo/results/relax_stats.json"
    add("RelaxedTotal", relaxed_total, rf, "sum(files.*.aggregate.n_relaxed)")
    add("RelaxedOne", one, rf, "sum(files.*.aggregate.n_constraints_relaxed_histogram['1'])")
    add("RelaxedMax", mx, rf, "max(keys of files.*.aggregate.n_constraints_relaxed_histogram)")

    lc = load(RES / "live_check.json"); lf = "paper_demo/results/live_check.json"
    add("LiveColdStart", q(lc["cold_start"]["seconds_to_200"], 1), lf, "cold_start.seconds_to_200")
    add("LivePFifty", q(Decimal(str(lc["latency"]["p50_ms"])) / 1000, 2), lf, "latency.p50_ms / 1000")
    add("LivePNinetyFive", q(Decimal(str(lc["latency"]["p95_ms"])) / 1000, 2), lf, "latency.p95_ms / 1000")
    add("LiveMax", q(Decimal(str(lc["latency"]["max_ms"])) / 1000, 2), lf, "latency.max_ms / 1000")
    add("LiveOk", lc["latency"]["n_ok"], lf, "latency.n_ok")
    add("LiveN", lc["n"], lf, "n")
    add("LiveCompareMatch", sum(1 for x in lc["comparisons"] if not x["mismatches"]), lf, "count(comparisons with empty mismatches)")
    add("LiveCompareTotal", len(lc["comparisons"]), lf, "len(comparisons)")

    rg = load(RES / "rag_eval_summary.json"); gf = "paper_demo/results/rag_eval_summary.json"
    add("RagQueries", rg["queries"], gf, "queries")
    add("RagLiveCalls", rg["live_latency_ms"]["calls"], gf, "live_latency_ms.calls")
    add("RagCarsTotal", rg["cars_total"], gf, "cars_total")
    add("RagCarsPassed", rg["cars_passed"], gf, "cars_passed")
    add("RagPassRate", pct(rg["cars_passed"], rg["cars_total"]), gf, "cars_passed / cars_total")
    inv = rg["car_failure_reasons"]["invalid_json"]
    add("RagInvalidJson", inv, gf, "car_failure_reasons.invalid_json")
    add("RagPassRateExclInvalid", pct(rg["cars_passed"], rg["cars_total"] - inv), gf, "cars_passed / (cars_total - invalid_json)")
    strata = {}
    for line in (ROOT / "paper_demo/rag/queries_step3.jsonl").read_text().splitlines():
        if line.strip():
            j = json.loads(line); strata[j["id"]] = j["_stratum"]
    rel = [p for p in rg["per_query"] if strata[p["id"]] == "relaxed"]
    rc_, rp_ = sum(p["cars"] for p in rel), sum(p["passed"] for p in rel)
    sq = "rag_eval_summary.json per_query + paper_demo/rag/queries_step3.jsonl _stratum"
    add("RagRelaxedQueries", len(rel), sq, "count(_stratum == relaxed)")
    add("RagRelaxedCars", rc_, sq, "sum(cars) over relaxed stratum")
    add("RagRelaxedPassed", rp_, sq, "sum(passed) over relaxed stratum")
    add("RagRelaxedRate", pct(rp_, rc_), sq, "sum(passed) / sum(cars) over relaxed stratum")
    lat = rg["live_latency_ms"]
    add("RagLatPFifty", q(Decimal(str(lat["p50"])) / 1000, 2), gf, "live_latency_ms.p50 / 1000")
    add("RagLatPNinetyFive", q(Decimal(str(lat["p95"])) / 1000, 2), gf, "live_latency_ms.p95 / 1000")
    add("RagLatMax", q(Decimal(str(lat["max"])) / 1000, 2), gf, "live_latency_ms.max / 1000")
    bs = load(RES / "rag_blind_score.json"); bf = "paper_demo/results/rag_blind_score.json"
    cp = bs["checker_passed"]
    add("RagPassedN", cp["n"], bf, "checker_passed.n")
    add("RagPassedSupported", cp["supported"], bf, "checker_passed.supported")
    add("RagPassedContradicted", cp["contradicted"], bf, "checker_passed.contradicted")
    add("RagPassedUnsupported", cp["unsupported"], bf, "checker_passed.unsupported")
    add("RagWilsonLow", q(Decimal(str(cp["wilson95_share_supported"][0])) * 100, 1), bf, "checker_passed.wilson95_share_supported[0] * 100")
    add("RagWilsonHigh", q(Decimal(str(cp["wilson95_share_supported"][1])) * 100, 1), bf, "checker_passed.wilson95_share_supported[1] * 100")
    cf = bs["checker_failed"]
    add("RagBlockedN", cf["n"], bf, "checker_failed.n")
    add("RagBlockedSupported", cf["supported"], bf, "checker_failed.supported")

    # per-sentence gating replayed on the same saved answers (paper_demo/rag/replay_gating.py); a later version than the one evaluated
    gr = load(RES / "gating_replay.json"); grf = "paper_demo/results/gating_replay.json"
    add("GateCarsOff", gr["cars_passed_off"], grf, "cars_passed_off")
    add("GateCarsOn", gr["cars_passed_on"], grf, "cars_passed_on")
    add("GateCarsTotal", gr["cars_total"], grf, "cars_total")
    add("GateOnRate", pct(gr["cars_passed_on"], gr["cars_total"]), grf, "cars_passed_on / cars_total")
    add("GatePartial", gr["cars_partial"], grf, "cars_partial")
    add("GateCaveat", gr["cars_caveat_fallback"], grf, "cars_caveat_fallback")
    bo = gr["blind_overlap"]
    add("GateBlindJudged", bo["newly_kept_and_judged"], grf, "blind_overlap.newly_kept_and_judged")
    add("GateBlindSupported", bo["newly_kept_supported"], grf, "blind_overlap.newly_kept_supported")
    add("GateBlindContradicted", bo["newly_kept_contradicted"], grf, "blind_overlap.newly_kept_contradicted")

    # portal-style baselines and ablations (paper_demo/compare/run_compare.py), both query sets together
    cm = load(RES / "compare.json"); cmf = "paper_demo/results/compare.json"
    names = {"P1": "Listed", "P2": "MissNo", "P3": "MissShown", "A1": "NoTri", "A2": "Silent", "C": "Carrec"}
    for sysk, nm in names.items():
        for sub, sfx in (("all", ""), ("nothing_fits", "NF")):
            a = cm["totals"][sysk]["both"][sub]
            kp = f"totals.{sysk}.both.{sub}"
            add(f"Cmp{nm}Empty{sfx}", a["empty_pages"], cmf, kp + ".empty_pages")
            add(f"Cmp{nm}SilentQ{sfx}", a["queries_silent_violation"], cmf, kp + ".queries_silent_violation")
            add(f"Cmp{nm}UnknownQ{sfx}", a["queries_unknown_as_met"], cmf, kp + ".queries_unknown_as_met")
            add(f"Cmp{nm}Relaxed{sfx}", a["queries_relaxed"], cmf, kp + ".queries_relaxed")
            if a["queries_models_hidden_for_blanks"] is not None:
                add(f"Cmp{nm}Hidden{sfx}", a["queries_models_hidden_for_blanks"], cmf, kp + ".queries_models_hidden_for_blanks")
    tot = cm["totals"]
    add("CmpN", tot["C"]["both"]["all"]["n_queries"], cmf, "totals.C.both.all.n_queries")
    add("CmpNF", tot["C"]["both"]["nothing_fits"]["n_queries"], cmf, "totals.C.both.nothing_fits.n_queries")
    add("CmpListedDropped", tot["P1"]["both"]["all"]["queries_dropped_requirement"], cmf,
        "totals.P1.both.all.queries_dropped_requirement")
    add("CmpNoTriUnneeded", tot["A1"]["both"]["all"]["queries_unneeded_relaxation"], cmf,
        "totals.A1.both.all.queries_unneeded_relaxation")
    add("CmpNoTriUnneededNF", tot["A1"]["both"]["nothing_fits"]["queries_unneeded_relaxation"], cmf,
        "totals.A1.both.nothing_fits.queries_unneeded_relaxation")
    add("CmpQTotal", cm["n_queries_total"], cmf, "n_queries_total")
    add("CmpDidntUseQ", cm["didnt_use"]["summary"]["both"]["queries_with_ignored_terms"], cmf,
        "didnt_use.summary.both.queries_with_ignored_terms")
    lines = ["% Generated by make_numbers.py from paper_demo/results/*.json. Do not edit."]
    for k, (v, _, _) in OUT.items():
        lines.append(f"\\newcommand{{\\{k}}}{{{v}}}")
    (HERE / "numbers.tex").write_text("\n".join(lines) + "\n")
    (HERE / "numbers.json").write_text(json.dumps(
        {k: {"value": v, "source": s, "key_path": p} for k, (v, s, p) in OUT.items()}, indent=1) + "\n")
    print(f"wrote {len(OUT)} macros")


if __name__ == "__main__":
    main()
