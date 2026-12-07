#!/usr/bin/env python3
"""Deterministic comparison of portal-style faceted filters, CarRec ablations and CarRec itself.

    .venv/bin/python -m paper_demo.compare.run_compare            # writes paper_demo/results/compare.json

Offline and rules-only (no LLM, no RAG, no network, no database). Every system is run on the same catalogue and the
GOLD requirement labels of eval/queries.jsonl ("main") and eval/heldout_queries.jsonl ("heldout"). Every count is
mechanical: a shown row's violations come from eval/run_eval.violations and its unknown-as-met requirements from
eval/run_eval.unverified_requirements, both IMPORTED. Result sets are whole (no ranking, no top-k).

Systems
  P1  portal, listed facets only (budget, body, fuel, transmission, seats, make); every other requirement dropped
  P2  portal, every requirement a facet, a blank value fails the facet (row hidden)
  P3  portal, every requirement a facet, a blank value passes (row shown, unmarked)
  A1  CarRec without tri-state: rows with an unverified/unrated flag are dropped, in the strict filter AND inside
      every relaxation attempt (services.recsys.relax.filter_candidates is wrapped for the call; relax.py untouched)
  A2  CarRec without violation labels: the same result sets as C, no "Not met" labels
  C   CarRec: filter_candidates, else find_relaxation; relaxed rows labelled by violations_for(row, intent, keys),
      rows marked not-verified from their `unverified` / `unrated_safety` (as api.py builds card.violations/not_verified)

Conventions the spec left open (also in the README comment of each function):
  * A violation is "labelled" when one of the row's violations_for() keys belongs to the requirement's key set
    (REQ_TO_LABEL_KEYS). An unknown-as-met requirement is "covered" when the row carries the matching not-verified
    mark OR the relaxation (whose message the app prints) names that requirement's key as relaxed.
  * reference_models ("similar to") is soft: it is not an intent key here, and "reference model returned" violations
    are filtered out for every system.
  * A blank numeric cell that does not apply to the fuel (ev_range_km on a petrol car) cannot meet the bound
    (filter_v2._check_row): P2 and P3 fail it, and a shown row with one counts as a VIOLATION, not unknown_as_met.
    A CNG car's kmpl cell and a blank safety rating stay UNKNOWN, as in filter_v2 (so P3 passes them, P2 hides them).
  * P1 keeps makes_include and models_include as facets.
"""

from __future__ import annotations

import copy
import hashlib
import json
import os
import statistics
import subprocess
import sys
from collections import Counter
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]

# offline, rules only (must happen before services.* are imported)
for _var in ("LLM_PARSER", "RAG_EXPLAIN"):
    os.environ.pop(_var, None)
os.environ.setdefault("DATA_SOURCE", "kb")
for _p in (str(ROOT), str(ROOT / "eval")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import run_eval as RE  # noqa: E402  (eval/run_eval.py)
from services import catalogue as catalogue_mod  # noqa: E402
from services.filter_v2 import FEATURE_COLUMNS, MAX_COLUMNS, MIN_COLUMNS, filter_candidates  # noqa: E402
from services.recsys import relax as relax_mod  # noqa: E402
from services.recsys.relax import find_relaxation, violations_for  # noqa: E402

RESULTS_PATH = ROOT / "paper_demo" / "results" / "compare.json"
HELDOUT_PATH = ROOT / "eval" / "heldout_queries.jsonl"
LIVE_CHECK_PATH = ROOT / "paper_demo" / "results" / "live_check.json"

SYSTEMS = ["P1", "P2", "P3", "A1", "A2", "C"]
SYSTEM_NAMES = {
    "P1": "Portal, listed facets", "P2": "Portal, every requirement a facet, missing = no",
    "P3": "Portal, every requirement a facet, missing = shown", "A1": "CarRec without tri-state",
    "A2": "CarRec with silent relaxation (no banner, no labels)", "C": "CarRec",
}
# the constraint keys of a gold `expect` (everything else is metadata)
CONSTRAINT_KEYS = ["fuel_include", "fuel_exclude", "body_include", "body_exclude", "budget_max", "budget_min",
                   "budget_around", "transmission_family", "transmission_include", "transmission_exclude",
                   "seats_min", "makes_include", "makes_exclude", "models_include", "required_features",
                   "excluded_features", "numeric_min", "numeric_max"]
# facets CarWale's new-car page lists
P1_FACETS = {"budget_max", "budget_min", "budget_around", "body_include", "fuel_include", "transmission_family",
             "transmission_include", "seats_min", "makes_include", "models_include"}

# column -> intent key
MIN_KEY_FOR_COL = {col: key for key, (col, _) in MIN_COLUMNS.items()}
MIN_KEY_FOR_COL["safety_stars_adult"] = "min_safety_stars"
MAX_KEY_FOR_COL = {col: key for key, (col, _) in MAX_COLUMNS.items()}

SUBSETS = ("all", "nothing_fits", "satisfiable")
SETS = ("main", "heldout", "both")


# --------------------------------------------------------------------------------------------- adapter

def _has(v) -> bool:
    return v not in (None, [], {}, ())


def constrained(expect: dict) -> bool:
    return any(_has(expect.get(k)) for k in CONSTRAINT_KEYS)


def expect_to_intent(expect: dict) -> dict:
    """Gold `expect` -> an engine intent as services.intent_v2.parse_intent_ex could have produced it.
    budget_around X -> min/max X*(1 -/+ run_eval.AROUND_TOLERANCE). reference_models, vague, unsupported_brand and
    expect_empty are ignored."""
    tol = RE.AROUND_TOLERANCE
    bmin, bmax = expect.get("budget_min"), expect.get("budget_max")
    if expect.get("budget_around") is not None:
        v = expect["budget_around"]
        bmin, bmax = v * (1 - tol), v * (1 + tol)
    intent = {
        "budget": {"min": bmin, "max": bmax},
        "body_types": list(expect.get("body_include") or []),
        "fuel_types": list(expect.get("fuel_include") or []),
        "transmission": {"family": expect.get("transmission_family"),
                         "include_types": list(expect.get("transmission_include") or []),
                         "exclude_types": list(expect.get("transmission_exclude") or [])},
        "seats_min": expect.get("seats_min"),
        "makes": list(expect.get("makes_include") or []),
        "models": list(expect.get("models_include") or []),
        "required_features": list(expect.get("required_features") or []),
        "exclude_features": list(expect.get("excluded_features") or []),
        "exclude_makes": list(expect.get("makes_exclude") or []),
        "exclude_fuel_types": list(expect.get("fuel_exclude") or []),
        "exclude_body_types": list(expect.get("body_exclude") or []),
        "reference_models": [],
        "unsupported_terms": [],
    }
    for key in list(MIN_COLUMNS) + ["min_safety_stars"] + list(MAX_COLUMNS):
        intent[key] = None
    for col, v in (expect.get("numeric_min") or {}).items():
        intent[MIN_KEY_FOR_COL[col]] = v
    for col, v in (expect.get("numeric_max") or {}).items():
        intent[MAX_KEY_FOR_COL[col]] = v
    return intent


# --------------------------------------------------------------------------------------------- requirement classes

def _viol_parts(v: str):
    return v.split(" ")


def label_keys_for_violation(v: str) -> set[str]:
    """violations_for() keys that name the requirement behind a run_eval violation string."""
    head = _viol_parts(v)[0]
    parts = _viol_parts(v)
    if head == "budget_min":
        return {"budget_min"}
    if head == "budget_max":
        return {"budget", "budget_dropped"}
    if head == "budget_around":
        return {"budget", "budget_dropped", "budget_min"}
    if head == "fuel_include":
        return {"fuel"}
    if head == "fuel_exclude":
        return {"exclude_fuel"}
    if head == "body_include":
        return {"body_type"}
    if head == "body_exclude":
        return {"exclude_body_type"}
    if head in ("transmission_family", "transmission_include"):
        return {"transmission_family", "gearbox_type"}
    if head == "transmission_exclude":
        return set()  # no relaxation move exists for it
    if head == "seats_min":
        return {"seats"}
    if head == "required_feature":
        return {f"feature:{parts[1]}"}
    if head == "excluded_feature":
        return {f"exclude_feature:{parts[1]}"}
    if head == "make/model":
        return {"makes", "models"}
    if head == "makes_exclude":
        return {"exclude_makes"}
    if head == "not_applicable":
        return {(MIN_KEY_FOR_COL if parts[1] == "numeric_min" else MAX_KEY_FOR_COL)[parts[2]]}
    if head == "numeric_min":
        return {MIN_KEY_FOR_COL[parts[1]]}
    if head == "numeric_max":
        return {MAX_KEY_FOR_COL[parts[1]]}
    raise ValueError(f"unmapped violation: {v}")


def unknown_id(s: str) -> tuple:
    """run_eval.unverified_requirements string -> requirement id shared with the app's not-verified marks."""
    parts = s.split(" ")
    if parts[0] == "required_feature":
        return ("rf", parts[1])
    if parts[0] == "excluded_feature":
        return ("ef", parts[1])
    if parts[0] in ("numeric_min", "numeric_max"):
        return ("num", parts[1])
    return (s,)


def relax_keys_for_unknown(uid: tuple) -> set[str]:
    """Relaxation keys that disclose (the app prints the relaxation message) that this requirement was relaxed."""
    if uid[0] == "rf":
        return {f"feature:{uid[1]}"}
    if uid[0] == "ef":
        return {f"exclude_feature:{uid[1]}"}
    if uid[0] == "num":
        return {k for k in (MIN_KEY_FOR_COL.get(uid[1]), MAX_KEY_FOR_COL.get(uid[1])) if k}
    return set()


_LABEL_TO_COL = {label: col for _, (col, label) in list(MIN_COLUMNS.items()) + list(MAX_COLUMNS.items())}
_FEATURE_BY_LABEL = {label: f for f, (_, label) in FEATURE_COLUMNS.items()}


def marks_of(row) -> set:
    """Requirement ids a CarRec row is MARKED not-verified on (what api.not_verified_labels reads: `unverified`
    strings and `unrated_safety`)."""
    out = set()
    for u in row.get("unverified") or []:
        label = str(u).split(": ", 1)[-1]
        if label.startswith("no ") and label[3:] in _FEATURE_BY_LABEL:
            out.add(("ef", _FEATURE_BY_LABEL[label[3:]]))
        elif label in _FEATURE_BY_LABEL:
            out.add(("rf", _FEATURE_BY_LABEL[label]))
        elif label in _LABEL_TO_COL:
            out.add(("num", _LABEL_TO_COL[label]))
        else:
            raise ValueError(f"unmapped unverified label: {u}")
    if bool(row.get("unrated_safety", False)):
        out.add(("num", "safety_stars_adult"))
    return out


# --------------------------------------------------------------------------------------------- not-applicable blanks
# filter_v2._check_row: a blank numeric cell that is neither flagged in unverified_fields nor a CNG kmpl cell is "not
# applicable to this fuel type" (ev_range_km on a petrol car): the row cannot meet the bound, it is NOT unknown.
# A CNG car's kmpl cell is unknown (UNVERIFIED), not "cannot meet" (filter_v2 module docstring, :207 branch).
# Safety stars are different again: a blank rating is "unrated" (unknown). Hence the exclusions below.
NA_EXEMPT_COLS = {"safety_stars_adult"}


def not_applicable(row, expect: dict) -> list[str]:
    out = []
    flagged = row["unverified_fields"]
    for bound in ("numeric_min", "numeric_max"):
        for col in (expect.get(bound) or {}):
            if col in NA_EXEMPT_COLS or col in flagged or not RE._nan(row[col]):
                continue
            if col == "mileage_kmpl" and row["fuel_type"] in RE.KMPL_UNTRUSTED_FUELS:
                continue
            out.append(f"{bound} {col}")
    return out


def violations2(row, expect: dict) -> list[str]:
    """run_eval.violations plus 'not_applicable <bound> <col>' for requirements the row cannot meet (see above)."""
    return RE.violations(row, expect) + [f"not_applicable {s}" for s in not_applicable(row, expect)]


def unverified2(row, expect: dict) -> list[str]:
    """run_eval.unverified_requirements without the not-applicable blanks (those are violations2 entries)."""
    na = set(not_applicable(row, expect))
    return [s for s in RE.unverified_requirements(row, expect) if s not in na]


# --------------------------------------------------------------------------------------------- systems

class Ctx:
    """Catalogue rows cached once (iterrows is slow)."""

    def __init__(self, cat):
        self.cat = cat
        self.rows = {int(i): r for i, r in cat.iterrows()}


def _no_ref(expect: dict) -> dict:
    e = dict(expect)
    e.pop("reference_models", None)
    return e


def _present_keys(expect: dict) -> list[str]:
    return [k for k in CONSTRAINT_KEYS if _has(expect.get(k))]


def sys_P3(expect, intent, ctx):
    e = _no_ref(expect)
    ids = [i for i, r in ctx.rows.items() if not violations2(r, e)]
    return {"ids": ids, "labels": {}, "marks": {}, "relaxed": False, "relax_keys": set(), "dropped_keys": []}


def sys_P2(expect, intent, ctx):
    e = _no_ref(expect)
    ids = [i for i in sys_P3(expect, intent, ctx)["ids"] if not unverified2(ctx.rows[i], e)]
    return {"ids": ids, "labels": {}, "marks": {}, "relaxed": False, "relax_keys": set(), "dropped_keys": []}


def sys_P1(expect, intent, ctx):
    e = _no_ref(expect)
    dropped = [k for k in _present_keys(e) if k not in P1_FACETS]
    facet = {k: v for k, v in e.items() if k in P1_FACETS}
    ids = [i for i, r in ctx.rows.items() if not RE.violations(r, facet)]
    return {"ids": ids, "labels": {}, "marks": {}, "relaxed": False, "relax_keys": set(), "dropped_keys": dropped}


def _carrec(intent, ctx, drop_flagged: bool):
    """(ids, labels, marks, relaxed, relax_keys) of the CarRec pipeline on `intent`."""
    def fc(it, df):
        out = filter_candidates(it, df)
        if drop_flagged:
            out = out[(out["unverified"].map(len) == 0) & (~out["unrated_safety"].astype(bool))].copy()
        return out

    cands, relaxed, keys = fc(intent, ctx.cat), False, []
    if cands.empty:
        with mock.patch.object(relax_mod, "filter_candidates", fc):
            rel = find_relaxation(intent, ctx.cat)
        if rel is not None:
            relaxed, keys, cands = True, list(rel["keys"]), rel["candidates"]
    labels, marks = {}, {}
    for i, row in cands.iterrows():
        i = int(i)
        labels[i] = {v["constraint"] for v in violations_for(row, intent, keys)} if relaxed else set()
        marks[i] = marks_of(row)
    return {"ids": [int(i) for i in cands.index], "labels": labels, "marks": marks, "relaxed": relaxed,
            "relax_keys": set(keys), "dropped_keys": []}


def sys_C(expect, intent, ctx):
    return _carrec(intent, ctx, drop_flagged=False)


def sys_A1(expect, intent, ctx):
    return _carrec(intent, ctx, drop_flagged=True)


def sys_A2(expect, intent, ctx, c_result=None):
    c = c_result if c_result is not None else sys_C(expect, intent, ctx)
    # silent relaxation: the same cars as C, but neither per-car "Not met" labels nor the relaxation banner, so a
    # relaxed requirement is disclosed nowhere (neither for violations nor for unknowns)
    out = dict(c)
    out["labels"] = {i: set() for i in c["ids"]}
    out["relax_keys"] = set()
    return out


# --------------------------------------------------------------------------------------------- scoring

def models_of(ids, ctx) -> set:
    return {(ctx.rows[i]["make"], ctx.rows[i]["model"]) for i in ids}


def score(result: dict, expect: dict, ctx: Ctx) -> dict:
    e = _no_ref(expect)
    silent_rows, unknown_rows, na_rows = [], [], []
    for i in result["ids"]:
        row = ctx.rows[i]
        labels = result["labels"].get(i, set())
        vs = violations2(row, e)
        if any(v.startswith("not_applicable") for v in vs):
            na_rows.append(i)
        for v in vs:
            if not (label_keys_for_violation(v) & labels):
                silent_rows.append(i)
                break
        marks = result["marks"].get(i, set())
        for s in unverified2(row, e):
            uid = unknown_id(s)
            if uid in marks or relax_keys_for_unknown(uid) & result["relax_keys"]:
                continue
            unknown_rows.append(i)
            break
    return {"n_rows": len(result["ids"]), "n_models": len(models_of(result["ids"], ctx)),
            "silent_violation_rows": len(silent_rows), "unknown_as_met_rows": len(unknown_rows), "not_applicable_rows": len(na_rows),
            "dropped_keys": list(result["dropped_keys"]), "relaxed": bool(result["relaxed"]),
            "_silent_ids": silent_rows}


def run_query(expect: dict, ctx: Ctx) -> dict:
    intent = expect_to_intent(expect)
    res = {"P1": sys_P1(expect, intent, ctx), "P3": sys_P3(expect, intent, ctx), "P2": sys_P2(expect, intent, ctx),
           "A1": sys_A1(expect, intent, ctx), "C": sys_C(expect, intent, ctx)}
    res["A2"] = sys_A2(expect, intent, ctx, res["C"])
    out = {s: score(res[s], expect, ctx) for s in SYSTEMS}
    m = {s: models_of(res[s]["ids"], ctx) for s in SYSTEMS}
    out["P2"]["models_hidden_for_blanks"] = bool((m["C"] & m["P3"]) - m["P2"])
    out["A1"]["models_hidden_for_blanks"] = bool(m["C"] - m["A1"])
    out["A1"]["unneeded_relaxation"] = bool(res["A1"]["relaxed"] and not res["C"]["relaxed"])
    return out


# --------------------------------------------------------------------------------------------- aggregation

def aggregate(records: list[dict], system: str) -> dict:
    n = len(records)
    per = [r["systems"][system] for r in records]
    dropped = Counter(k for p in per for k in p["dropped_keys"])
    hidden = None if system not in ("P2", "A1") else sum(1 for p in per if p.get("models_hidden_for_blanks"))
    unneeded = None if system != "A1" else sum(1 for p in per if p.get("unneeded_relaxation"))
    return {
        "n_queries": n,
        "empty_pages": sum(1 for p in per if p["n_rows"] == 0),
        "queries_silent_violation": sum(1 for p in per if p["silent_violation_rows"] > 0),
        "rows_silent_violation": sum(p["silent_violation_rows"] for p in per),
        "queries_unknown_as_met": sum(1 for p in per if p["unknown_as_met_rows"] > 0),
        "rows_unknown_as_met": sum(p["unknown_as_met_rows"] for p in per),
        "queries_not_applicable_shown": sum(1 for p in per if p["not_applicable_rows"] > 0),
        "rows_not_applicable_shown": sum(p["not_applicable_rows"] for p in per),
        "queries_models_hidden_for_blanks": hidden,
        "queries_dropped_requirement": sum(1 for p in per if p["dropped_keys"]) if system == "P1" else 0,
        "dropped_requirement_by_key": dict(sorted(dropped.items())),
        "queries_unneeded_relaxation": unneeded,
        "queries_relaxed": sum(1 for p in per if p["relaxed"]),
        "median_models": statistics.median([p["n_models"] for p in per]) if per else None,
        "median_rows": statistics.median([p["n_rows"] for p in per]) if per else None,
    }


def totals(records: list[dict]) -> dict:
    out = {}
    for system in SYSTEMS:
        out[system] = {}
        for sset in SETS:
            sel = [r for r in records if sset == "both" or r["set"] == sset]
            out[system][sset] = {}
            for sub in SUBSETS:
                s = [r for r in sel if sub == "all" or (r["nothing_fits"] if sub == "nothing_fits" else not r["nothing_fits"])]
                out[system][sset][sub] = aggregate(s, system)
    return out


# --------------------------------------------------------------------------------------------- A3 (didn't use)

def didnt_use(queries: list[dict]) -> dict:
    """The deployed parse path (api.py): parse_intent_ex -> residual -> ignored_terms, per query."""
    from services.intent_v2 import parse_intent_ex
    from services.recsys.ignored import ignored_terms
    per = {}
    for q in queries:
        _, residual = parse_intent_ex(q["query"])
        per[q["id"]] = list(ignored_terms(residual))
    stored_checked = 0
    if LIVE_CHECK_PATH.exists():
        live = json.loads(LIVE_CHECK_PATH.read_text(encoding="utf-8"))
        for c in live.get("comparisons") or []:
            for side in ("offline", "live"):
                stored = (c.get(side) or {}).get("ignored_terms")
                if c["id"] in per and stored is not None:
                    stored_checked += 1
                    if list(stored) != per[c["id"]]:
                        raise SystemExit(f"ignored_terms mismatch for {c['id']} ({side}): stored {stored} vs "
                                         f"recomputed {per[c['id']]}")
    out = {}
    for sset in SETS:
        ids = [q["id"] for q in queries if sset == "both" or q["set"] == sset]
        with_terms = [i for i in ids if per[i]]
        out[sset] = {"n_queries": len(ids), "queries_with_ignored_terms": len(with_terms),
                     "total_ignored_terms": sum(len(per[i]) for i in ids),
                     "by_label": dict(sorted(Counter(t for i in ids for t in per[i]).items()))}
    return {"summary": out, "per_query": {i: per[i] for i in sorted(per) if per[i]},
            "stored_values_cross_checked": stored_checked,
            "note": "demo_v1_*.json store no ignored_terms; live_check.json offline/live ignored_terms were checked."}


# --------------------------------------------------------------------------------------------- main

def load_queries() -> list[dict]:
    main = [dict(q, set="main") for q in RE.load_queries()]
    with HELDOUT_PATH.open(encoding="utf-8") as fh:
        held = [dict(json.loads(line), set="heldout") for line in fh if line.strip()]
    return main + held


def _git_head() -> str:
    return subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True, check=True).stdout.strip()


def build() -> dict:
    cat = catalogue_mod.get_catalogue()
    ctx = Ctx(cat)
    queries = load_queries()
    records = []
    for q in queries:
        e = q["expect"]
        if not constrained(e):
            continue
        systems = run_query(e, ctx)
        for s in systems.values():
            s.pop("_silent_ids", None)
        records.append({"id": q["id"], "set": q["set"], "nothing_fits": bool(e.get("expect_empty")), "systems": systems})
    # CarRec consistency checks, reported not hidden
    sat = [r for r in records if not r["nothing_fits"]]
    checks = {
        "C_empty_pages_on_satisfiable": [r["id"] for r in sat if r["systems"]["C"]["n_rows"] == 0],
        "C_silent_violation_queries": [r["id"] for r in records if r["systems"]["C"]["silent_violation_rows"] > 0],
    }
    return {
        "git_head": _git_head(),
        "catalogue_csv": str(catalogue_mod.CATALOGUE_CSV.relative_to(ROOT)),
        "catalogue_csv_sha1": hashlib.sha1(catalogue_mod.CATALOGUE_CSV.read_bytes()).hexdigest(),
        "catalogue_variants": int(len(cat)),
        "systems": SYSTEM_NAMES,
        "n_queries_total": len(queries),
        "n_queries_constrained": len(records),
        "consistency_checks": checks,
        "totals": totals(records),
        "didnt_use": didnt_use(queries),
        "per_query": records,
    }


def main() -> None:
    payload = build()
    RESULTS_PATH.parent.mkdir(parents=True, exist_ok=True)
    RESULTS_PATH.write_text(json.dumps(payload, sort_keys=True, indent=1) + "\n", encoding="utf-8")
    c = payload["consistency_checks"]
    print(f"wrote {RESULTS_PATH}; constrained queries {payload['n_queries_constrained']}")
    print("C empty pages on satisfiable:", c["C_empty_pages_on_satisfiable"])
    print("C silent-violation queries:", c["C_silent_violation_queries"])


if __name__ == "__main__":
    main()
