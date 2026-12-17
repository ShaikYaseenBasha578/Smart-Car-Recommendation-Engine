"""Replay per-sentence gating on the paper's own saved answers (cache only, no network, no model call).

    env -u GEMINI_API_KEY .venv/bin/python paper_demo/rag/replay_gating.py \
        --cache ~/carrec_saved/demo_paper/rag_cache_step3.json --out paper_demo/results/gating_replay.json
    # optional blind overlap (counts only):  --blind-dir ~/carrec_saved/demo_paper

It runs the frozen step-3 pipeline (`eval/rag_eval.py` run/summarise, this branch's checker) twice against a COPY of the
cache made in a temp dir: first unpatched (must give the recorded 774 of 913 and the same per-query results as
rag_eval_summary.json), then with `check_car` replaced by the gating logic copied verbatim from main commit 0ac26fe
(`services/recsys/rag_explain.py`, PRs #70 and #72). The model client raises on any call; a cache miss is an error.

The 6 queries whose answer was invalid JSON were never cached (the call failed), so their ids are read from
rag_eval_summary.json per_query (reason invalid_json) and forced to that recorded outcome in both runs.

Only counts are written. Raw model answers and sentence text are never written.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import shutil
import sys
import tempfile
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "eval"))

SOURCE_COMMIT = "0ac26fe13ea7cff532cc0cbf77581fcc49b6c63c"
SOURCE_FILE = "services/recsys/rag_explain.py"
SUMMARY = ROOT / "paper_demo" / "results" / "rag_eval_summary.json"
QUERIES = ROOT / "paper_demo" / "rag" / "queries_step3.jsonl"

# --- BEGIN COPIED SOURCE (verbatim from 0ac26fe:services/recsys/rag_explain.py; checked by tests) -----------------------
GATING_SOURCE = r'''LINKING_WORDS = frozenset({"also", "however", "but", "and", "additionally", "moreover", "plus", "furthermore", "still",
                           "yet", "so"})
# "this" / "that" / "these" lean on the previous sentence only when they are not followed by a car noun
# ("This model offers ..." stands alone; "This makes it ..." does not). "it" never counts: every sentence is about the same car.
DEMONSTRATIVES = frozenset({"this", "that", "these"})
CAR_NOUNS = frozenset({"car", "cars", "model", "models", "vehicle", "vehicles", "suv", "suvs", "sedan", "sedans",
                       "hatchback", "hatchbacks", "mpv", "mpvs", "ev", "evs", "variant", "variants", "option", "options",
                       "trim", "version"})
CAVEAT_RE = re.compile(r"\b(not|no|never|unknown|unconfirmed|unavailable|unclear|lacks?|lacking|without|missing)\b|n't\b",
                       re.IGNORECASE)
_FIRST_WORD_RE = re.compile(r"^[^\w]*([A-Za-z]+)\b")
_FIRST_TWO_WORDS_RE = re.compile(r"^[^\w]*([A-Za-z]+)\b[^\w]*([A-Za-z]+)?")


def gating_enabled() -> bool:
    return os.environ.get("RAG_SENTENCE_GATING", "off").strip().lower() == "on"


def _leans_on_previous(text: str) -> bool:
    """True when the sentence's first word (leading punctuation ignored) is a linking word, or this/that/these not followed
    by a car noun (a lone "This." leans)."""
    m = _FIRST_TWO_WORDS_RE.match(text or "")
    if not m:
        return False
    first = m.group(1).lower()
    if first in LINKING_WORDS:
        return True
    if first in DEMONSTRATIVES:
        nxt = (m.group(2) or "").lower()
        return nxt not in CAR_NOUNS
    return False


def _check_car_detail(entry: Any, ctx: CarContext, names: Dict[str, Iterable[str]]
                      ) -> Tuple[Optional[List[dict]], List[str], List[dict]]:
    """(kept sentences or None, reasons, dropped [{"index", "reasons"}]). With gating off this is the old all-or-nothing
    check and `dropped` is always empty."""
    sentences, err = parse_sentences(entry)
    if err:
        return None, [err], []
    if not 1 <= len(sentences) <= MAX_SENTENCES:
        return None, [f"sentence_count:{len(sentences)}"], []
    per: List[List[str]] = []
    for text, cites in sentences:
        per.append(["empty_sentence"] if not text else check_sentence(text, cites, ctx, names))
    if not gating_enabled():
        reasons: List[str] = [r for rs in per for r in rs]
        if reasons:
            return None, list(dict.fromkeys(reasons)), []
        return [{"text": t, "cites": c} for t, c in sentences], [], []
    for i, (text, _cites) in enumerate(sentences):
        if not per[i] and i > 0 and per[i - 1] and _leans_on_previous(text):
            per[i] = ["orphaned_connective"]
    kept = [{"text": t, "cites": c} for (t, c), rs in zip(sentences, per) if not rs]
    dropped = [{"index": i, "reasons": list(dict.fromkeys(rs))} for i, rs in enumerate(per) if rs]
    if not kept:
        return None, list(dict.fromkeys(r for rs in per for r in rs)), []
    # an honest caveat that could not be cited must not vanish and leave text that reads as a full fit: fail the car
    if any(d["reasons"] and (any(r.startswith("absence_claim") for r in d["reasons"])
                             or CAVEAT_RE.search(sentences[d["index"]][0]) or ABSENCE_RE.search(sentences[d["index"]][0]))
           for d in dropped):
        return None, list(dict.fromkeys([r for d in dropped for r in d["reasons"]] + ["dropped_caveat"])), []
    return kept, list(dict.fromkeys(r for d in dropped for r in d["reasons"])), dropped


def check_car(entry: Any, ctx: CarContext, names: Dict[str, Iterable[str]]) -> Tuple[Optional[List[dict]], List[str]]:
    """(sentences [{"text","cites"}] when the car passes else None, reasons). Reasons are failure reasons; with
    RAG_SENTENCE_GATING=on a partial pass returns the kept sentences and the dropped sentences' reasons."""
    sentences, reasons, _dropped = _check_car_detail(entry, ctx, names)
    return sentences, reasons
'''
# --- END COPIED SOURCE ----------------------------------------------------------------------------------------------------


def source_sha256() -> str:
    return hashlib.sha256(GATING_SOURCE.encode("utf-8")).hexdigest()


class NoNetworkClient:
    """Raises on any call: the replay is cache-only."""

    def complete(self, system, user, timeout):
        raise RuntimeError("replay is cache-only: a model call was attempted (cache miss)")


def load_gating_namespace():
    """Exec the copied source in the namespace of this branch's rag_explain (so it sees its parse_sentences, check_sentence,
    constants). Returns the namespace; nothing is patched yet."""
    from services.recsys import rag_explain
    ns = dict(vars(rag_explain))
    exec(compile(GATING_SOURCE, f"<{SOURCE_COMMIT[:7]}:{SOURCE_FILE}>", "exec"), ns)
    return ns


def forced_ids(summary) -> list:
    return sorted(p["id"] for p in summary["per_query"] if p.get("reason") == "invalid_json")


def _run_pipeline(queries, forced, cache_copy, gating_ns=None):
    """(summary, rows, gating tallies). Cache-only. `gating_ns` None = unpatched branch checker."""
    os.environ["LLM_PARSER_CACHE_FILE"] = str(cache_copy)
    os.environ["RAG_EXPLAIN"] = "on"
    os.environ.setdefault("LLM_PARSER", "off")
    os.environ.pop("GEMINI_API_KEY", None)
    if gating_ns is not None:
        os.environ["RAG_SENTENCE_GATING"] = "on"
    else:
        os.environ.pop("RAG_SENTENCE_GATING", None)
    from services.recsys import llm_parse, rag_explain
    import rag_eval
    llm_parse.clear_cache()
    orig_check_car = rag_explain.check_car
    tally = {"cars": Counter(), "sentences": Counter(), "dropped_by_reason": Counter(), "records": []}
    if gating_ns is not None:
        detail = gating_ns["_check_car_detail"]

        # the per-sentence tallies recompute the per-sentence verdicts; the car verdict is the copied function's own
        def patched_full(entry, ctx, names):
            sentences, err = rag_explain.parse_sentences(entry)
            kept, reasons, dropped = detail(entry, ctx, names)
            if err is None and sentences and 1 <= len(sentences) <= rag_explain.MAX_SENTENCES:
                per = [["empty_sentence"] if not t else rag_explain.check_sentence(t, c, ctx, names) for t, c in sentences]
                for i, (t, _c) in enumerate(sentences):
                    if not per[i] and i > 0 and per[i - 1] and gating_ns["_leans_on_previous"](t):
                        per[i] = ["orphaned_connective"]
                n_drop = sum(1 for rs in per if rs)
                n_keep = len(per) - n_drop
                tally["cars"]["parsed"] += 1
                if n_drop and n_keep == 0:
                    tally["cars"]["all_sentences_fail"] += 1
                if kept is not None:
                    # kept sentences of a passing car are all shown
                    tally["sentences"]["kept"] += n_keep
                    tally["sentences"]["dropped"] += n_drop
                    for rs in per:
                        if rs:
                            tally["dropped_by_reason"][rs[0].split(":")[0]] += 1
                else:
                    tally["sentences"]["in_failed_cars"] += len(per)
                    tally["sentences"]["in_failed_cars_kept_by_rules"] += n_keep
                    tally["sentences"]["in_failed_cars_dropped_by_rules"] += n_drop
                tally["records"].append({"ctx": ctx.car_id, "per": per, "kept": kept is not None,
                                         "caveat": "dropped_caveat" in reasons})
            else:
                tally["cars"]["unparsed"] += 1
            if kept is None:
                tally["cars"]["failed"] += 1
                if "dropped_caveat" in reasons:
                    tally["cars"]["caveat_fallback"] += 1
            else:
                tally["cars"]["passed"] += 1
                if dropped:
                    tally["cars"]["partial"] += 1
            return kept, reasons

        rag_explain.check_car = patched_full
    rag_explain.CLIENT_OVERRIDE = NoNetworkClient()
    try:
        rows = rag_eval.run(queries, NoNetworkClient())
    finally:
        rag_explain.check_car = orig_check_car
        rag_explain.CLIENT_OVERRIDE = None
    return rows, tally


def _apply_forced(rows, forced):
    """Query ids whose call failed (never cached) get their recorded invalid_json outcome."""
    return [r for r in rows if r["q"]["id"] in forced]


def run_replay(cache_path, out_path=None, blind_dir=None):
    from eval import rag_eval  # noqa: F401  (path set above)
    import rag_eval as re_
    summary_ref = json.loads(SUMMARY.read_text())
    forced = forced_ids(summary_ref)
    queries = re_.load_queries([QUERIES])
    by_id = {q["id"]: q for q in queries}
    assert set(forced) <= set(by_id), set(forced) - set(by_id)
    live_queries = [q for q in queries if q["id"] not in forced]
    ref_pq = {p["id"]: p for p in summary_ref["per_query"]}

    with tempfile.TemporaryDirectory() as td:
        cache_copy = Path(td) / "cache_copy.json"
        shutil.copyfile(cache_path, cache_copy)
        before = hashlib.sha256(cache_copy.read_bytes()).hexdigest()

        # ---- run 1: unpatched, must reproduce the recorded step-3 result
        rows_off, _ = _run_pipeline(live_queries, forced, cache_copy)
        assert hashlib.sha256(cache_copy.read_bytes()).hexdigest() == before, "cache copy was modified: a miss tried to write"
        summ_off = _summarise_with_forced(rows_off, summary_ref, forced, by_id)
        mismatches = [pid for pid, p in ((p["id"], p) for p in summ_off["per_query"])
                      if (p["cars"], p["passed"], p["status"], p["reason"]) !=
                      (ref_pq[pid]["cars"], ref_pq[pid]["passed"], ref_pq[pid]["status"], ref_pq[pid]["reason"])]
        if summ_off["cars_total"] != summary_ref["cars_total"] or summ_off["cars_passed"] != summary_ref["cars_passed"] or mismatches:
            raise SystemExit(f"unpatched replay does not reproduce the recorded result: "
                             f"{summ_off['cars_passed']}/{summ_off['cars_total']}, mismatching queries {mismatches}")

        # ---- run 2: gating logic from 0ac26fe
        ns = load_gating_namespace()
        rows_on, tally = _run_pipeline(live_queries, forced, cache_copy, gating_ns=ns)
        assert hashlib.sha256(cache_copy.read_bytes()).hexdigest() == before
        summ_on = _summarise_with_forced(rows_on, summary_ref, forced, by_id)

    # the gating run's per-car verdicts are `tally`; the 41 invalid-JSON cars (forced queries) stay failed in both runs
    cars = tally["cars"]
    forced_cars = sum(ref_pq[i]["cars"] for i in forced)
    out = {
        "what": "per-sentence gating replayed on the step-3 saved answers; counts only",
        "source_commit": SOURCE_COMMIT,
        "source_file": SOURCE_FILE,
        "source_sha256": source_sha256(),
        "cache_only": True,
        "cache_misses_allowed": 0,
        "forced_invalid_json_query_ids": forced,
        "forced_invalid_json_cars": forced_cars,
        "forced_note": "These queries' calls failed with invalid JSON and were never cached; their recorded outcome is forced "
                       "in both runs, so they fail under gating too.",
        "unpatched_reproduces_recorded": True,
        "cars_total": summ_off["cars_total"],
        "cars_passed_off": summ_off["cars_passed"],
        "cars_passed_on": summ_on["cars_passed"],
        "cars_partial": cars["partial"],
        "cars_caveat_fallback": cars["caveat_fallback"],
        "cars_every_sentence_fails": cars["all_sentences_fail"],
        "cars_with_parsed_answer": cars["parsed"],
        "sentences_kept": tally["sentences"]["kept"],
        "sentences_dropped": tally["sentences"]["dropped"],
        "sentences_dropped_by_reason": dict(tally["dropped_by_reason"].most_common()),
        "sentences_dropped_by_reason_note": "first reason of each dropped sentence, in passing cars only",
        "sentences_in_failed_cars": tally["sentences"]["in_failed_cars"],
        "queries_all_cars_passed_off": summ_off["queries_all_cars_passed"],
        "queries_all_cars_passed_on": summ_on["queries_all_cars_passed"],
    }
    if blind_dir:
        out["blind_overlap"] = _blind_overlap(blind_dir, rows_on, tally, ns)
    if out_path:
        Path(out_path).parent.mkdir(parents=True, exist_ok=True)
        Path(out_path).write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8")
    return out


def _summarise_with_forced(rows, summary_ref, forced, by_id):
    """rag_eval.summarise over the replayed rows plus the forced rows (recorded outcome, every car failed invalid_json)."""
    import rag_eval as re_
    ref_pq = {p["id"]: p for p in summary_ref["per_query"]}
    forced_rows = []
    for fid in forced:
        p = ref_pq[fid]
        cars = {f"forced-{fid}-{i}": {"passed": False, "reasons": ["invalid_json"]} for i in range(p["cars"])}
        forced_rows.append({"q": by_id[fid], "trace": None, "n_cars": p["cars"], "error": None,
                            "rag": {"status": "fallback", "reason": "invalid_json", "cached": False, "latency_ms": None, "cars": cars}})
    allrows = {r["q"]["id"]: r for r in rows + forced_rows}
    ordered = [allrows[q["id"]] for q in (by_id[p["id"]] for p in summary_ref["per_query"])]
    return re_.summarise(ordered)


def _blind_overlap(blind_dir, rows_on, tally, ns):
    """Counts only. Matches each blind-judged sentence to a model sentence by (query id, car id, sentence text)."""
    from services.recsys import rag_explain
    bd = Path(blind_dir).expanduser()
    need = [bd / n for n in ("blind_sheet.csv", "blind_key.csv", "blind_judgements.csv")]
    if not all(p.exists() for p in need):
        return {"skipped": "blind files missing"}

    def rd(p):
        with open(p, newline="", encoding="utf-8") as fh:
            return list(csv.DictReader(fh))
    sheet = {r["id"]: r for r in rd(need[0])}
    key = {r["id"]: r for r in rd(need[1])}
    judg = {r["id"]: r["judgement"] for r in rd(need[2])}
    # per (query id, car id): list of (sentence text, verdict under gating: kept?) from the replayed rows
    verdict = {}
    ambiguous = 0
    for r in rows_on:
        t = r["trace"]
        if not t:
            continue
        for car in t["cars"]:
            ents = car["raw"]
            if not isinstance(ents, list):
                continue
            sentences, err = rag_explain.parse_sentences(ents)
            if err or not sentences:
                continue
            verdict[(r["q"]["id"], car["id"])] = [t_ for t_, _c in sentences]
    # per-sentence gating verdict for blocked-and-now-passing cars is recomputed from the rows' stored sentences
    kept_text = {}
    for r in rows_on:
        t = r["trace"]
        if not t:
            continue
        for car in t["cars"]:
            if car["passed"] and car["sentences"] is not None:
                kept_text[(r["q"]["id"], car["id"])] = {s["text"] for s in car["sentences"]}
    blocked_ids = [i for i, k in key.items() if k["checker_passed"] != "True"]
    matched = unmatched = 0
    newly = Counter()
    for i in blocked_ids:
        k = key[i]
        qid_car = (k["query_id"], str(k["variant_id"]))
        texts = verdict.get(qid_car)
        sentence = sheet[i]["sentence"]
        if texts is None or sentence not in texts or texts.count(sentence) != 1:
            unmatched += 1
            continue
        matched += 1
        if sentence in kept_text.get(qid_car, set()):
            newly["judged"] += 1
            newly[judg[i]] += 1
    return {"blocked_sentences_in_sheet": len(blocked_ids), "matched_exactly": matched, "unmatched": unmatched,
            "newly_kept_and_judged": newly["judged"], "newly_kept_supported": newly["supported"],
            "newly_kept_unsupported": newly["unsupported"], "newly_kept_contradicted": newly["contradicted"]}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--cache", default=str(Path("~/carrec_saved/demo_paper/rag_cache_step3.json").expanduser()))
    ap.add_argument("--out", default=str(ROOT / "paper_demo" / "results" / "gating_replay.json"))
    ap.add_argument("--blind-dir", default=None)
    a = ap.parse_args(argv)
    out = run_replay(a.cache, a.out, a.blind_dir)
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
