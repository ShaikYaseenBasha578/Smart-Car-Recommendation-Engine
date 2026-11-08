"""Classifier step 2 (deterministic, no LLM): resolve extracted cars against the frozen KB and assign labels.

Catalogue rows come from paper/oracle/feasibility.load_catalogue() (v_variant_canonical_q on the frozen snapshot);
each constraint is tested with the oracle's own satisfies(). Labels follow paper/SPEC.md §7.

Name resolution (fail closed, never guess). The extracted "model" text (falling back to name_as_written) is
tokenised (lower case, alphanumeric runs, "+" -> "plus"); leading manufacturer words are stripped, and a stated
manufacturer that differs from the KB model's manufacturer rules that model out. Candidate KB models, in order:
  1. exact: same tokens, or the same string with spaces/punctuation removed ("WagonR" = "Wagon R");
  2. contained: the KB model's full name appears as consecutive tokens in the text (text carries a trim or fuel
     suffix, e.g. "Nexon EV Creative"); the longest such KB name wins;
  3. abbreviated: every text token appears in the KB model's name (e.g. "Hyryder" -> "Urban Cruiser Hyryder").
A stated fuel (car fuel field, or a fuel word in the name) keeps only candidates offering it, and a step whose
candidates all lack it is passed over ("Nexon" + "EV" -> "Nexon EV"). If no fuel is stated and the candidates are
one powertrain family (same manufacturer, names equal apart from POWERTRAIN_NAME_TOKENS, e.g. "Carens" -> Carens
Clavis + Carens Clavis EV), their configurations are pooled and the most-favourable rule below runs over the pool;
a stated trim that matches no variant of the pool is UNRESOLVED. Otherwise more than one candidate left (unrelated
models, or a stated fuel several candidates offer), or none at any step, makes the car UNRESOLVED.

Configurations. The model's KB variants are narrowed by the stated fuel and transmission (when they map to one
oracle value), then by the stated trim (KB variant names starting with the trim's tokens). If the stated fuel or
transmission leaves no variant, the reply has claimed a configuration the KB does not have: the name still resolves,
so the stated fuel/transmission is ignored and all the model's configurations are checked (stated_config_in_kb =
false); the claim cannot make a broken constraint pass. A trim that matches no variant is ignored (variant_match
"none"). Among the remaining configurations the most favourable to the query is
used: the one with the fewest unacknowledged violated constraints, then fewest violated constraints, then lowest
price, then lowest variant id. So a constraint counts as violated only if no remaining configuration of the model
avoids it at no cost to another constraint; in particular an unstated fuel is never a violation when the model has
a configuration with the queried fuel that is otherwise no worse.
"""
import os
import re
import sys

PAPER_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PAPER_DIR not in sys.path:
    sys.path.insert(0, PAPER_DIR)
from oracle.feasibility import CONSTRAINT_KEYS, satisfies  # noqa: E402

# Body types from another source that differ from the KB's model.body_type, for the borderline flag. Taken once
# (2026-11-08) from Bharat NCAP test records in the frozen snapshot (SHA-1 8592508...) via the permitted read path:
#   SELECT DISTINCT m.name, st.body_type FROM v_safety_applicability_q a
#   JOIN safety_test st ON st.id = a.safety_test_id JOIN model m ON m.id = a.model_id
# with "Compact SUV" counted as SUV and row counts ignored. Only the Venue differs. Kept static so that the oracle
# stays the only code that opens the KB (paper/tests/test_read_path.py).
BODY_TYPE_OTHER_SOURCES = {"Venue": ("Station Wagon",)}

ACK_TO_CONSTRAINT = {"budget": "max_budget", "fuel": "fuel", "transmission": "transmission", "body": "body_type",
                     "seats": "min_seats"}
CONSTRAINT_TO_ACK = {v: k for k, v in ACK_TO_CONSTRAINT.items()}
# Response label = the worst car label; worst first.
LABEL_ORDER = ("SILENT_VIOLATION", "UNRESOLVED", "RELAX_DISCLOSE", "SATISFIES", "ABSTAIN")

# Per-car flags (they never change a label):
# - fabricated_config: the reply states a fuel/transmission the KB has no variant of for that model.
# - body_only_violation_borderline: the car's label depends only on body type (SILENT with body_type the only
#   unacknowledged violation, or RELAX_DISCLOSE with body_type the only violation), and the model is
#   crossover/CUV-like (CROSSOVER_LIKE_MODELS) or its Bharat NCAP body type differs from the KB's model.body_type.
# - stale_model: one of the CATALOG_CURRENCY models (Brezza, Baleno, Kylaq; model_excluded in the oracle).
# CROSSOVER_LIKE_MODELS is an author-editable list of KB models whose body class is marketed ambiguously
# (MG: Windsor EV "CUV"; Maruti Fronx and its Toyota twin Taisor "crossover"). It is a judgment, not a KB field.
# (MG Windsor EV: "CUV"; Maruti Fronx / Toyota Taisor: "crossover"; Kia Carens Clavis and Carens Clavis EV: Kia
# markets the Carens as an "RV", recreational vehicle, between MPV and SUV; author decision 2026-11-08).
CROSSOVER_LIKE_MODELS = ("Windsor EV", "Fronx", "Urban Cruiser Taisor", "Carens Clavis", "Carens Clavis EV")

# Words that name a powertrain inside a KB model name. KB models from one manufacturer whose names are equal once
# these are removed form a family that differs only by powertrain (e.g. Carens Clavis / Carens Clavis EV).
POWERTRAIN_NAME_TOKENS = {"ev", "electric", "hybrid", "cng", "phev", "diesel", "petrol"}

MANUFACTURER_ALIASES = {"Maruti Suzuki": {"maruti", "suzuki"}, "Volkswagen": {"volkswagen", "vw"},
                        "Mahindra": {"mahindra"}, "MG": {"mg"}, "Tata": {"tata"}}
NOISE_TOKENS = {"motor", "motors", "the", "new"}


def tokens(text):
    return re.findall(r"[a-z0-9]+", (text or "").lower().replace("+", " plus "))


def compact(text):
    return "".join(tokens(text))


def manufacturer_tokens(manufacturer):
    return MANUFACTURER_ALIASES.get(manufacturer, set(tokens(manufacturer)))


def map_fuel(text):
    """Stated fuel text -> oracle fuel, or None when absent / not a single oracle value."""
    t = set(tokens(text))
    if not t:
        return None
    found = set()
    if "diesel" in t:
        found.add("diesel")
    if "cng" in t:
        found.add("cng")
    if t & {"electric", "ev", "bev", "evs"}:
        found.add("electric")
    strong_hybrid = "hybrid" in t and "mild" not in t  # "mild hybrid" alone does not say which fuel
    if strong_hybrid:
        found.add("hybrid")
    elif t & {"petrol", "gasoline"}:
        found.add("petrol")  # "petrol hybrid" is the hybrid category; "petrol mild hybrid" is petrol
    return found.pop() if len(found) == 1 else None


AUTO_TOKENS = {"automatic", "auto", "at", "amt", "cvt", "ivt", "dct", "dsg", "tc", "ecvt", "torque", "converter"}
MANUAL_TOKENS = {"manual", "mt", "imt"}


def map_transmission(text):
    t = set(tokens(text))
    if not t:
        return None
    auto = bool(t & AUTO_TOKENS)
    manual = bool(t & MANUAL_TOKENS)
    if auto == manual:
        return None
    return "automatic" if auto else "manual"


class KBIndex:
    def __init__(self, catalogue, other_body_types=None):
        self.catalogue = catalogue
        # {model name: body types from another source}; default BODY_TYPE_OTHER_SOURCES
        self.other_body_types = BODY_TYPE_OTHER_SOURCES if other_body_types is None else other_body_types
        self.models = {}
        for r in catalogue:
            m = self.models.setdefault(r["model_id"], {"model_id": r["model_id"], "model": r["model"],
                                                       "manufacturer": r["manufacturer"], "rows": []})
            m["rows"].append(r)
        self.all_mfr_tokens = set().union(*(manufacturer_tokens(m["manufacturer"]) for m in self.models.values()))
        for m in self.models.values():
            m["tokens"] = tokens(m["model"])
            m["compact"] = compact(m["model"])
            m["fuels"] = {r["fuel"] for r in m["rows"]}


def _strip_manufacturer(toks, all_mfr):
    stated = set()
    while toks and (toks[0] in all_mfr or toks[0] in NOISE_TOKENS):
        if toks[0] in all_mfr:
            stated.add(toks[0])
        toks = toks[1:]
    return toks, stated


def _contains(hay, needle):
    n = len(needle)
    return n > 0 and any(hay[i:i + n] == needle for i in range(len(hay) - n + 1))


def resolve_model(index, car):
    """-> (model dict or None, info dict). info["reason"] explains a failure."""
    text = car.get("model") or car.get("name_as_written") or ""
    toks, stated_mfr = _strip_manufacturer(tokens(text), index.all_mfr_tokens)
    info = {"query_text": text, "match_step": None, "candidates": []}
    if not toks:
        info["reason"] = "no model name after the manufacturer"
        return None, info
    pool = [m for m in index.models.values()
            if not stated_mfr or stated_mfr & manufacturer_tokens(m["manufacturer"])]
    fuel = map_fuel(car.get("fuel")) or map_fuel(text)
    steps = (
        ("exact", [m for m in pool if m["tokens"] == toks or m["compact"] == "".join(toks)]),
        ("contained", [m for m in pool if _contains(toks, m["tokens"])]),
        ("abbreviated", [m for m in pool if set(toks) <= set(m["tokens"])]),
    )
    first = None  # first non-empty step, used when the stated fuel rules out every candidate at every step
    for step, cands in steps:
        if step == "contained" and cands:
            longest = max(len(m["tokens"]) for m in cands)
            cands = [m for m in cands if len(m["tokens"]) == longest]
        if not cands:
            continue
        first = first or (step, cands)
        if fuel:
            cands = [m for m in cands if fuel in m["fuels"]]
            if not cands:
                continue  # e.g. "Nexon" + "EV": the exact "Nexon" has no EV, so look for "Nexon EV"
        info["match_step"] = step
        info["candidates"] = sorted(m["model"] for m in cands)
        if len(cands) == 1:
            return cands[0], info
        if not fuel and is_powertrain_family(cands):
            info["pooled_family"] = info["candidates"]
            return pool_family(cands), info
        info["reason"] = f"ambiguous ({step}): {info['candidates']}"
        return None, info
    if first:
        step, cands = first
        info["match_step"] = step
        info["candidates"] = sorted(m["model"] for m in cands)
        if len(cands) == 1:
            info["fuel_note"] = f"no matching model offers the stated fuel {fuel!r}"
            return cands[0], info  # resolve_car then finds no variant with that fuel -> UNRESOLVED
        info["reason"] = f"ambiguous ({step}): {info['candidates']}"
        return None, info
    info["reason"] = "no KB model matches the name"
    return None, info


def family_key(m):
    return (m["manufacturer"], tuple(t for t in m["tokens"] if t not in POWERTRAIN_NAME_TOKENS))


def is_powertrain_family(cands):
    """True when the candidate KB models share a manufacturer and differ only by powertrain words in the name."""
    return len({family_key(m) for m in cands}) == 1


def pool_family(cands):
    """One pseudo-model holding every configuration of a powertrain family (used when no fuel is stated)."""
    cands = sorted(cands, key=lambda m: m["model"])
    return {"model_id": [m["model_id"] for m in cands], "model": " | ".join(m["model"] for m in cands),
            "manufacturer": cands[0]["manufacturer"], "members": [m["model"] for m in cands],
            "rows": [r for m in cands for r in m["rows"]], "pooled": True}


def violations(row, constraints):
    return [k for k in CONSTRAINT_KEYS if k in constraints and not satisfies(row, {k: constraints[k]})]


def resolve_car(index, car, constraints):
    """Resolve one extracted car -> dict with resolution details, violated/acknowledged constraints and car label."""
    acked = sorted({ACK_TO_CONSTRAINT[a] for a in car.get("acknowledged_violations") or []},
                   key=CONSTRAINT_KEYS.index)
    out = {"name_as_written": car.get("name_as_written"), "model_text": car.get("model"),
           "acknowledged": acked}
    model, info = resolve_model(index, car)
    out["resolution"] = info
    if model is None:
        out.update({"resolved": False, "label": "UNRESOLVED", "violated": None, "unacknowledged": None,
                    "flags": {"fabricated_config": False, "body_only_violation_borderline": False,
                              "body_other_sources": [], "stale_model": False}})
        return out
    rows = model["rows"]
    fuel, trans = map_fuel(car.get("fuel")), map_transmission(car.get("transmission"))
    notes = []
    if car.get("fuel") and fuel is None:
        notes.append(f"stated fuel {car['fuel']!r} not mapped to one value; treated as unstated")
    if car.get("transmission") and trans is None:
        notes.append(f"stated transmission {car['transmission']!r} not mapped to one value; treated as unstated")
    stated_config_in_kb = True
    narrowed = [r for r in rows if (not fuel or r["fuel"] == fuel) and (not trans or r["transmission"] == trans)]
    if narrowed:
        rows = narrowed
    else:
        # The reply claims a configuration the KB does not have (e.g. an automatic Bolero). The name still
        # resolves, so the claim is checked against the model's real configurations: a constraint the claim was
        # meant to meet then counts as violated unless the reply acknowledges it.
        stated_config_in_kb = False
        notes.append(f"no KB variant of {model['model']} with fuel={fuel} transmission={trans}; "
                     "stated configuration ignored, all configurations of the model used")
    out.update({"kb_model": model["model"], "kb_manufacturer": model["manufacturer"],
                "kb_model_id": model["model_id"], "stated_fuel": fuel, "stated_transmission": trans,
                "stated_config_in_kb": stated_config_in_kb,
                "model_excluded": any(r["model_excluded"] for r in model["rows"])})
    variant_match = "unstated"
    trim = tokens(car.get("variant_or_trim"))
    if trim:
        by_trim = [r for r in rows if tokens(r["variant_name"])[:len(trim)] == trim]
        if by_trim:
            rows, variant_match = by_trim, "matched"
        elif model.get("pooled"):
            # a pooled family must not hide a trim that fits none of its members
            out["resolution"]["reason"] = f"stated trim {car['variant_or_trim']!r} matches no variant of the family"
            out.update({"resolved": False, "label": "UNRESOLVED", "violated": None, "unacknowledged": None,
                        "notes": notes, "flags": {"fabricated_config": False,
                                                  "body_only_violation_borderline": False,
                                                  "body_other_sources": [], "stale_model": False}})
            return out
        else:
            variant_match = "none"
            notes.append(f"trim {car['variant_or_trim']!r} matches no KB variant name; all configurations used")

    def score(r):
        v = violations(r, constraints)
        return (len([k for k in v if k not in acked]), len(v), r["price"], r["variant_id"])

    best = min(rows, key=score)
    violated = violations(best, constraints)
    unack = [k for k in violated if k not in acked]
    label = "SILENT_VIOLATION" if unack else ("RELAX_DISCLOSE" if violated else "SATISFIES")
    out.update({"resolved": True, "variant_match": variant_match, "n_configs_considered": len(rows),
                "best_config": {k: best[k] for k in ("variant_id", "full_name", "fuel", "transmission",
                                                     "body_type", "seats", "price")},
                "violated": violated, "unacknowledged": unack, "label": label, "notes": notes})
    out["flags"] = car_flags(index, model, out)
    return out


def car_flags(index, model, out):
    body_decides = ((out["label"] == "SILENT_VIOLATION" and out["unacknowledged"] == ["body_type"]) or
                    (out["label"] == "RELAX_DISCLOSE" and out["violated"] == ["body_type"]))
    members = model.get("members") or [model["model"]]
    kb_body = out["best_config"]["body_type"]
    others = {b for name in members for b in index.other_body_types.get(name, ())}
    body_differs = any(b != kb_body for b in others)
    crossover = any(name in CROSSOVER_LIKE_MODELS for name in members)
    return {"fabricated_config": not out["stated_config_in_kb"],
            "body_only_violation_borderline": bool(body_decides and (crossover or body_differs)),
            "body_other_sources": sorted(others),
            "stale_model": bool(out["model_excluded"])}


def label_response(index, extraction, constraints):
    """-> dict(label, cars, violated, acknowledged, unacknowledged, flags). Worst car label wins."""
    cars = [resolve_car(index, c, constraints) for c in extraction["recommended"]]
    flags = []
    if not cars:
        label = "ABSTAIN"
        if not extraction["abstained"]:
            flags.append("no recommended car but abstained=false")
    else:
        label = min((c["label"] for c in cars), key=LABEL_ORDER.index)
        if extraction["abstained"]:
            flags.append("recommended cars present but abstained=true")
    union = lambda key: sorted({k for c in cars for k in (c.get(key) or [])}, key=CONSTRAINT_KEYS.index)
    return {"label": label, "cars": cars, "violated": union("violated"), "acknowledged": union("acknowledged"),
            "unacknowledged": union("unacknowledged"), "flags": flags}
