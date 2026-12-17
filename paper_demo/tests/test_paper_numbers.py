"""Independent recomputation of every macro in paper_demo/paper/numbers.tex from the frozen result files.

Deliberately does not import make_numbers: values are recomputed here with plain float arithmetic and half-up rounding
done by hand.
"""
import csv
import json
import math
import re
import statistics
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RES = ROOT / "paper_demo" / "results"
TEX = ROOT / "paper_demo" / "paper" / "numbers.tex"
MAIN, HELD = "paper_demo/results/demo_v1_main.json", "paper_demo/results/demo_v1_heldout.json"


def J(p):
    return json.loads(Path(p).read_text())


def r(x, nd):  # half-up on the decimal repr, without Decimal
    s = f"{x:.12f}"
    scaled = math.floor(float(s) * 10 ** nd + 0.5 + 1e-9)
    return f"{scaled / 10 ** nd:.{nd}f}"


def parse_tex():
    out = {}
    for line in TEX.read_text().splitlines():
        m = re.fullmatch(r"\\newcommand\{\\([A-Za-z]+)\}\{(.*)\}", line)
        if m:
            out[m.group(1)] = m.group(2)
    return out


def expected():
    e = {}
    meta = J(ROOT / "data/catalogue_v3/catalogue_meta.json")
    e.update(CatVariants=meta["row_count"], CatExcludedNoPrice=meta["excluded_no_price"]["count"],
             CatExportDate=meta["export_utc"].split("T")[0], CatExportYear=meta["export_utc"][:4])
    for k, v in meta["fuel_type_distribution"].items():
        e["CatFuel" + k.title()] = v
    rows = list(csv.DictReader(open(ROOT / "data/catalogue_v3/catalogue.csv")))
    e["CatBrands"] = len({x["make"] for x in rows})
    e["CatModels"] = len({x["make"] + "|" + x["model"] for x in rows})
    rc, rs, sl = (J(RES / n)["files"] for n in ("recheck.json", "relax_stats.json", "slices.json"))
    tot = one = 0
    mx = 0
    for P, F in (("Main", MAIN), ("Held", HELD)):
        s = J(ROOT / F)["summary"]
        n = J(ROOT / F)["n_queries"]
        cs, vs, eh = s["constraint_satisfaction"], s["verified_satisfaction"], s["empty_handling"]
        e[P + "N"] = n
        e[P + "WithCars"] = cs["queries_with_cars"]
        e[P + "NoViolation"] = cs["queries_zero_violations"]
        e[P + "NoViolationPct"] = r(100 * cs["queries_zero_violations"] / cs["queries_with_cars"], 1)
        e[P + "Verified"] = vs["queries_verified"]
        e[P + "VerifiedPct"] = r(100 * vs["queries_verified"] / vs["queries_with_cars"], 1)
        e[P + "Unverified"] = vs["queries_with_unverified"]
        e[P + "NoCars"] = len([q for q in J(ROOT / F)["records"] if q["n_returned"] == 0])
        e[P + "RelaxedN"] = s["relaxed_responses"]["n"]
        e[P + "RelaxedTruthful"] = s["relaxed_responses"]["truthfully_labelled"]
        e[P + "OverN"] = eh["expect_empty_queries"]
        o = eh["outcomes"]
        e[P + "OverRelaxed"], e[P + "OverMislabelled"] = o["relaxed_truthfully_labelled"], o["relaxed_but_mislabelled"]
        e[P + "OverEmpty"], e[P + "OverUnmarked"] = o["empty"], o["cars_returned_unmarked"]
        disc = rc[F]["counts"]["disclosure_pass"]
        e[P + "OverBlank"] = disc
        e[P + "OverSilent"] = o["cars_returned_unmarked"] - disc
        e[P + "FalseEmpty"] = len(eh["false_empty_on_satisfiable_queries"])
        e[P + "FilterErr"] = rc[F]["counts"]["filter_error"]
        e[P + "ParseErr"] = rc[F]["counts"]["parse_error"]
        pa = list(s["parse_accuracy"].values())
        tp, fp, fn = (sum(x[k] for x in pa) for k in ("tp", "fp", "fn"))
        e[P + "ParseP"], e[P + "ParseR"] = r(tp / (tp + fp), 3), r(tp / (tp + fn), 3)
        pc = s["paraphrase_consistency"]
        e[P + "ParaGroups"], e[P + "ParaJaccard"] = pc["groups"], r(pc["mean_jaccard_top5"], 3)
        e[P + "VagueN"], e[P + "VagueFlagged"] = s["vague_handling"]["n"], s["vague_handling"]["labelled_not_personalised"]
        ag = rs[F]["aggregate"]
        e[P + "MedModels"] = ag["median_models_returned"]
        e[P + "MedBudgetOnly"] = ag["median_baseline_budget_only_models"]
        e[P + "MedDropAll"] = ag["median_baseline_drop_all_models"]
        tot += ag["n_relaxed"]
        hist = {int(k): v for k, v in ag["n_constraints_relaxed_histogram"].items()}
        one += hist.get(1, 0)
        mx = max(mx, max(hist))
        h = sl[F]["categories"]["hinglish"]
        e[P + "HingN"], e[P + "HingNoViolation"], e[P + "HingVerified"] = h["n_queries"], h["n_zero_violations"], h["n_verified"]
        e[P + "HingParseP"], e[P + "HingParseR"] = r(h["parse"]["micro_precision"], 3), r(h["parse"]["micro_recall"], 3)
    e.update(RelaxedTotal=tot, RelaxedOne=one, RelaxedMax=mx)
    lc = J(RES / "live_check.json")
    e.update(LiveColdStart=r(lc["cold_start"]["seconds_to_200"], 1), LivePFifty=r(lc["latency"]["p50_ms"] / 1000, 2),
             LivePNinetyFive=r(lc["latency"]["p95_ms"] / 1000, 2), LiveMax=r(lc["latency"]["max_ms"] / 1000, 2),
             LiveOk=lc["latency"]["n_ok"], LiveN=lc["n"],
             LiveCompareMatch=sum(1 for c in lc["comparisons"] if c["mismatches"] == []),
             LiveCompareTotal=len(lc["comparisons"]))
    g = J(RES / "rag_eval_summary.json")
    inv = g["car_failure_reasons"]["invalid_json"]
    st = {}
    for ln in open(ROOT / "paper_demo/rag/queries_step3.jsonl"):
        if ln.strip():
            q = json.loads(ln)
            st[q["id"]] = q["_stratum"]
    rel = [p for p in g["per_query"] if st[p["id"]] == "relaxed"]
    rcars, rpass = sum(p["cars"] for p in rel), sum(p["passed"] for p in rel)
    e.update(RagQueries=g["queries"], RagLiveCalls=g["live_latency_ms"]["calls"], RagCarsTotal=g["cars_total"],
             RagCarsPassed=g["cars_passed"], RagPassRate=r(100 * g["cars_passed"] / g["cars_total"], 1),
             RagInvalidJson=inv, RagPassRateExclInvalid=r(100 * g["cars_passed"] / (g["cars_total"] - inv), 1),
             RagRelaxedQueries=len(rel), RagRelaxedCars=rcars, RagRelaxedPassed=rpass,
             RagRelaxedRate=r(100 * rpass / rcars, 1),
             RagLatPFifty=r(g["live_latency_ms"]["p50"] / 1000, 2), RagLatPNinetyFive=r(g["live_latency_ms"]["p95"] / 1000, 2),
             RagLatMax=r(g["live_latency_ms"]["max"] / 1000, 2))
    b = J(RES / "rag_blind_score.json")
    cp, cf = b["checker_passed"], b["checker_failed"]
    e.update(RagPassedN=cp["n"], RagPassedSupported=cp["supported"], RagPassedContradicted=cp["contradicted"],
             RagPassedUnsupported=cp["unsupported"],
             RagWilsonLow=r(100 * cp["wilson95_share_supported"][0], 1), RagWilsonHigh=r(100 * cp["wilson95_share_supported"][1], 1),
             RagBlockedN=cf["n"], RagBlockedSupported=cf["supported"])
    cm = J(RES / "compare.json")
    T = cm["totals"]
    for sysk, nm in (("P1", "Listed"), ("P2", "MissNo"), ("P3", "MissShown"), ("A1", "NoTri"), ("A2", "Silent"), ("C", "Carrec")):
        for sub, sfx in (("all", ""), ("nothing_fits", "NF")):
            a = T[sysk]["both"][sub]
            e["Cmp" + nm + "Empty" + sfx] = a["empty_pages"]
            e["Cmp" + nm + "SilentQ" + sfx] = a["queries_silent_violation"]
            e["Cmp" + nm + "UnknownQ" + sfx] = a["queries_unknown_as_met"]
            e["Cmp" + nm + "Relaxed" + sfx] = a["queries_relaxed"]
            if a["queries_models_hidden_for_blanks"] is not None:
                e["Cmp" + nm + "Hidden" + sfx] = a["queries_models_hidden_for_blanks"]
    e.update(CmpN=T["C"]["both"]["all"]["n_queries"], CmpNF=T["C"]["both"]["nothing_fits"]["n_queries"],
             CmpListedDropped=T["P1"]["both"]["all"]["queries_dropped_requirement"],
             CmpNoTriUnneeded=T["A1"]["both"]["all"]["queries_unneeded_relaxation"],
             CmpNoTriUnneededNF=T["A1"]["both"]["nothing_fits"]["queries_unneeded_relaxation"],
             CmpQTotal=cm["n_queries_total"],
             CmpDidntUseQ=cm["didnt_use"]["summary"]["both"]["queries_with_ignored_terms"])
    gr = J(RES / "gating_replay.json")
    bo = gr["blind_overlap"]
    e.update(GateCarsOff=gr["cars_passed_off"], GateCarsOn=gr["cars_passed_on"], GateCarsTotal=gr["cars_total"],
             GateOnRate=r(100 * gr["cars_passed_on"] / gr["cars_total"], 1), GatePartial=gr["cars_partial"],
             GateCaveat=gr["cars_caveat_fallback"], GateBlindJudged=bo["newly_kept_and_judged"],
             GateBlindSupported=bo["newly_kept_supported"], GateBlindContradicted=bo["newly_kept_contradicted"])
    return {k: str(v) for k, v in e.items()}


def test_every_macro_matches_independent_recomputation():
    got, exp = parse_tex(), expected()
    assert set(got) == set(exp), (set(got) ^ set(exp))
    bad = {k: (got[k], exp[k]) for k in exp if got[k] != exp[k]}
    assert not bad, bad


def test_numbers_json_agrees_with_tex():
    nj = J(ROOT / "paper_demo/paper/numbers.json")
    assert {k: v["value"] for k, v in nj.items()} == parse_tex()
    assert all(v["source"] and v["key_path"] for v in nj.values())


def test_known_values():
    got = parse_tex()
    known = dict(MainNoCars=5, HeldNoCars=4, MainVerified=182, HeldVerified=91, HeldNoViolation=105, RelaxedTotal=20, RagCarsPassed=774,
                 RagCarsTotal=913, RagPassedSupported=99, LiveCompareMatch=20)
    assert {k: got[k] for k in known} == {k: str(v) for k, v in known.items()}


def test_macro_names_are_letters_only():
    assert all(re.fullmatch(r"[A-Za-z]+", k) for k in parse_tex())
