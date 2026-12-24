"""The run: discovery -> extraction -> reconciliation -> verification -> gates -> write -> report."""
import csv
import json
import os
import random
import time
from datetime import datetime, timezone

from . import __version__, brochure, discover, extract, fetch, gates, holds, kb, llm, match, plan, report, runlock, verify, write
from . import fields as F


SAVING = "KB_SAVE_STARTED"       # written before the KB is saved: a run killed after it keeps its folder, pending.json and all


def _run_dir(cfg, label=None):
    day = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    base = os.path.join(cfg["runs_dir"], label or day)
    d, n = base, 1
    while any(os.path.exists(os.path.join(d, x)) for x in ("RUN_SUMMARY.md", SAVING, "review_done.json")):
        n += 1
        d = "%s_%d" % (base, n)
    os.makedirs(d, exist_ok=True)
    return d, os.path.basename(d)


def _state(cfg, new=None):
    p = os.path.join(cfg["cache_dir"], "state.json")
    if new is not None:
        with open(p, "w") as f:
            json.dump(new, f, indent=0, sort_keys=True)
        return new
    if os.path.exists(p):
        with open(p) as f:
            return json.load(f)
    return {}


def _planned_cells(ops, obs, start):
    """Cells the plan would write (new values), in the shape verify.check_cell expects."""
    out = []
    for op in ops[start:]:
        if op["op"] != "cell" or op["reason"] in ("AGGREGATORS_CONFIRM",):
            continue
        ev = next((e for e in op["evidence"] if e["decision"] == "accepted"), None)
        if not ev:
            continue
        o = obs[ev["obs"]]
        out.append({"variant_id": "%s|%s|%s" % (op["make"], op["model"], op["variant"]), "field_name": op["field"],
                    "full_name": "%s %s %s" % (op["make"], op["model"], op["variant"]), "value": op["value"],
                    "group": F.FIELDS[op["field"]][2], "cls": "brochure" if o["source"] == "oem" else "aggregator",
                    "source": o["source"], "source_url": o["url"],
                    "raw_payload": o["payload"] if isinstance(o["payload"], str) else json.dumps(o["payload"])})
    return out


def run(cfg, full=False, max_models=None, only=None, no_write=False, no_verify=False, audit=None, label=None, echo=print, should_stop=None):
    try:
        created = runlock.acquire(cfg, label or "run", "kbpipe run", echo=echo)
    except kb.Stop as e:
        echo("%s [stop] %s" % (datetime.now(timezone.utc).strftime("%H:%M:%S"), e))
        return {"run": label, "version": __version__, "started": fetch.now_iso(), "full": full, "stopped": str(e), "write": None}
    try:
        return _run(cfg, full, max_models, only, no_write, no_verify, audit, label, echo, should_stop)
    finally:
        if created:
            runlock.release(cfg)


def _run(cfg, full, max_models, only, no_write, no_verify, audit, label, echo, should_stop=None):
    t0 = time.time()
    run_dir, run_id = _run_dir(cfg, label)
    lines = []

    def log(stage, *msg):
        line = "%s [%s] %s" % (datetime.now(timezone.utc).strftime("%H:%M:%S"), stage, " ".join(str(m) for m in msg))
        lines.append(line)
        echo(line)
        with open(os.path.join(run_dir, "run.log"), "a") as f:
            f.write(line + "\n")

    R = {"run": run_id, "version": __version__, "started": fetch.now_iso(), "full": full, "stopped": None, "write": None,
         "stage": None, "verify_batches": [], "stopped_groups": {}, "llm": {}}
    try:
        sha = kb.copy_for_read(cfg["prod_db"], os.path.join(run_dir, "before.db"))
    except kb.Stop as e:
        R["stopped"] = str(e)
        log("stop", e)
        report.write_summary(cfg, run_dir, R, {}, [], None)
        return R
    R["sha1_before"] = sha
    memory = holds.Memory(cfg)                  # values earlier runs kept out
    if memory.damaged:
        fix = "Restore it from %s.bak" % memory.path if os.path.isfile(memory.path + ".bak") else "Repair %s" % memory.path
        R["holds_warning"] = ("holds.json is damaged, so held values cannot be kept out. %s (removing the file releases every held "
                              "and rejected value)" % fix)
        log("holds", R["holds_warning"])
        if not no_write:
            R["stopped"] = "nothing was read or saved. " + R["holds_warning"]
            report.write_summary(cfg, run_dir, R, {}, [], None)
            return R
    before = os.path.join(run_dir, "before.db")
    conn = kb.ro(before)
    first_run = conn.execute("select count(*) from source_observation where extraction_method like 'kbpipe%'").fetchone()[0] == 0
    R["coverage_before"] = report.coverage(conn)
    fetcher = fetch.Fetcher(cfg, log=log)
    state = _state(cfg)
    R["waiting"], gone = memory.refresh(None if no_write else conn)
    said = []
    if memory.missing and not no_write:
        said.append("there was no holds.json (%s): nothing is held from earlier runs" % memory.path)
    if gone:
        said.append("the review item of %d held value(s) is gone (folder or item deleted); they stay out until a check answers match" % gone)
    if said:
        R["holds_warning"] = "; ".join(said)
        log("holds", R["holds_warning"])

    # 1 discovery
    lst, failed = discover.listings(cfg, fetcher, log)
    items = discover.classify(cfg, conn, lst, failed)
    with open(os.path.join(run_dir, "discovery.json"), "w") as f:
        json.dump(items, f, indent=1, default=str)
    R["discovery"] = {}
    for it in items:
        R["discovery"][it["kind"]] = R["discovery"].get(it["kind"], 0) + 1
    log("discover", json.dumps(R["discovery"], sort_keys=True))

    # 2+3 extraction and reconciliation, with verification every N models
    P = plan.new()
    P["run"] = run_id
    todo = [it for it in items if it["kind"] in ("EXISTING", "NEW_MODEL") and (not only or it["model"] in only)]
    todo.sort(key=lambda it: (it["kind"] != "NEW_MODEL", it["make"], it["model"]))
    cap_new = cfg["max_new_models_per_run"]
    vdir = os.path.join(run_dir, "verify")
    vt = None if no_verify else {"text": llm.get(cfg, "verify", run_dir), "image": llm.get(cfg, "verify_image", run_dir)}
    rng = random.Random(cfg["seed"])
    processed, skipped_unchanged, new_done, deferred, legacy_url, ops_mark, since = 0, 0, 0, [], {}, 0, 0
    new_state = dict(state)
    bundles_meta, bundle_of = {}, {}
    n_todo = len(todo)

    def stop_now(what):
        """Owner stop between models (never reached once write.stage has begun). Nothing is staged or written and the
        pipeline's own state file is not updated. The caller (the update runner) moves this run folder aside, so a resume
        starts clean and no cached verifier verdict can stand in for this run's accuracy gate."""
        if not (should_stop and should_stop()):
            return False
        R["stopped"] = "stopped by you after model %d of %d" % (processed, n_todo)
        R["stopped_by_owner"] = True
        R.pop("picked_cells", None)
        _remember(memory, P, R, None, set(), log)
        log("stop", "%s (%s): nothing was staged or written" % (R["stopped"], what))
        R["runtime_seconds"] = round(time.time() - t0, 1)
        conn.close()
        with open(os.path.join(run_dir, "run.json"), "w") as f:
            json.dump(R, f, indent=1, default=str)
        return True

    for it in todo:
        if max_models is not None and processed >= max_models:
            deferred.append(it)
            continue
        if it["kind"] == "NEW_MODEL" and new_done >= cap_new:
            deferred.append(it)
            continue
        if stop_now("before %s %s" % (it["make"], it["model"])):
            return R
        key = "%s/%s" % (it["make"], it["key"])
        b = extract.model_bundle(it, cfg, fetcher, log, state)
        for p in b["problems"]:
            log("extract", "%s %s: %s" % (it["make"], it["model"], p))
        if not b["versions"]:
            P["review"].append({"kind": "SOURCE_UNREADABLE", "make": it["make"], "model": it["model"], "impact": 30,
                                "title": "%s %s could not be read" % (it["make"], it["model"]),
                                "why": "; ".join(b["problems"])[:400], "ops": [], "default": "hold"})
            continue
        if not full and not b["changed"] and state.get(key, {}).get("applied") and not memory.wants(it["make"], it["model"]):
            skipped_unchanged += 1
            continue
        n_ops = len(P["ops"])
        kept = {g for g in R["stopped_groups"]}
        brochure.enrich(it, b, conn, cfg, fetcher, log, run_dir)   # OEM brochure evidence onto each version's "brochure" list
        brochure.confirm_links(b)                                  # record (never block) "brochure confirms" on battery and hybrid links
        plan.plan_model(it, b, conn, cfg, P)
        _keep_out(P, n_ops, memory, it, vt is not None, R)
        for g in kept:   # a stopped field group is not extracted any further
            _drop_group(P, P["ops"][n_ops:], g, "verification fell below the bar earlier in this run")
        processed += 1
        since += 1
        new_done += it["kind"] == "NEW_MODEL"
        bundle_of[(it["make"], it["model"])] = key
        bundles_meta[key] = {"fingerprint": b["fingerprint"], "processed_at": fetch.now_iso(), "applied": False, "linker": match.LINKER_VERSION}
        log("extract", "%s %s: %d versions, %d linked on both sites" % (
            it["make"], it["model"], len(b["versions"]), sum(1 for v in b["versions"] if v["fields_cd"])))
        if vt and since >= cfg["verify_every_models"]:
            if stop_now("before a verify batch"):
                return R
            since = 0
            ops_mark = _verify_batch(cfg, P, ops_mark, fetcher, vt, vdir, R, rng, log)
    if vt and since:
        if stop_now("before the last verify batch"):
            return R
        ops_mark = _verify_batch(cfg, P, ops_mark, fetcher, vt, vdir, R, rng, log)
    _keep_unreleased(P, R)
    missing = _checks_missing(cfg, R, vdir) if vt else None
    if missing:
        R["checks_missing"] = missing
        log("verify", checks_sentence(missing))
    plan.finish(P)
    R["processed"], R["skipped_unchanged"], R["deferred"] = processed, skipped_unchanged, [
        "%s %s" % (d["make"], d["model"]) for d in deferred]
    for d in deferred:
        if d["kind"] == "NEW_MODEL":
            P["review"].append({"id": "D-%s" % d["key"], "kind": "DEFERRED_MODEL", "make": d["make"], "model": d["model"], "impact": 40,
                                "title": "%s %s is on sale but was not processed in this run" % (d["make"], d["model"]),
                                "why": "run limit reached (max_new_models_per_run or --max-models); the next run picks it up",
                                "ops": [], "default": "next run"})
    for it in items:
        if it["kind"] in ("REVIEW_MODEL", "ONE_SITE_ONLY", "DISCONTINUED_CANDIDATE", "UNKNOWN") or it.get("facelift"):
            if it["kind"] == "ONE_SITE_ONLY" and not it["in_kb"] and not (it.get("cw") and it["cw"]["status"] == "current"):
                continue   # listed by CarDekho only (fleet and commercial versions): reported in discovery.json, not a review item
            P["review"].append({
                "id": "M-%s-%s" % (it["make"].split()[0], it["key"]),
                "kind": "FACELIFT" if (it.get("facelift") and it["kind"] == "EXISTING") else it["kind"], "make": it["make"],
                "model": it["model"], "impact": 60 if it["in_kb"] else 20,
                "title": "%s %s: %s" % (it["make"], it["model"], it.get("facelift") or it["reason"]),
                "why": it["reason"], "ops": [], "default": "hold"})
    R["stats"] = P["stats"]

    # outputs of reconciliation
    cs = {"run": run_id, "ts": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S"), "observations": {}, "ops": P["ops"]}
    used = {e["obs"] for op in P["ops"] for e in op.get("evidence", [])}
    cs["observations"] = {k: v for k, v in P["obs"].items() if k in used}
    with open(os.path.join(run_dir, "changeset.json"), "w") as f:
        json.dump(cs, f, default=str)
    report.write_tables(run_dir, P)
    _write_pending(run_dir, run_id, P)

    # what is kept out is remembered before anything is saved; if that fails, nothing is saved
    saving = not (no_write or missing)
    unremembered = not _remember(memory, P, R, os.path.abspath(run_dir), set(bundle_of) if vt and saving else set(), log) and saving
    if unremembered:
        R["stopped"] = "not saved: " + R["holds_warning"]
        for r in P["review"]:
            if r.get("causes"):                  # a tick could not be linked back, so there is nothing to tick
                r.update(ops=[], default="next run")
        _write_pending(run_dir, run_id, P)

    # 5 gates on staging, then the write
    after_db = before
    if cs["ops"]:
        ok, st = write.stage(cfg, cs, run_dir, before, log)
        R["stage"] = {k: v for k, v in st.items() if k not in ("staging", "before")}
        log("gates", "staging %s: %s" % ("passed" if ok else "FAILED", json.dumps({k: v["ok"] for k, v in st.get("gates", {}).items()})))
        if ok and not (no_write or missing or unremembered):
            try:
                with open(os.path.join(run_dir, SAVING), "w") as f:
                    f.write(fetch.now_iso())
                R["write"] = write.promote(cfg, cs, run_dir, st, log)
                after_db = st["staging"]
                for k in bundles_meta:
                    bundles_meta[k]["applied"] = True
                log("write", "KB updated: %s -> %s" % (R["write"]["sha1_before"][:8], R["write"]["sha1_after"][:8]))
            except (kb.Stop, Exception) as e:
                R["stopped"] = "write stopped: %s" % e
                log("stop", R["stopped"])
        elif ok and no_write:
            after_db = st["staging"]
            R["stopped"] = "--no-write: staged and gated, the KB was not touched"
        elif ok:
            pass        # checks missing: said below
        else:
            R["stopped"] = "gates failed on staging; nothing was merged (%s)" % (st.get("error") or
                           "; ".join("%s: %s" % (k, v["detail"][0]) for k, v in st["gates"].items() if not v["ok"]) or "not idempotent")
    else:
        for k in bundles_meta:
            bundles_meta[k]["applied"] = not (missing or unremembered)
        log("write", "nothing to write")
    # a single value held on a new variant that was not created has nothing to apply to; ticked, it would block the others
    added = {_vid(op) for op in P["ops"] if op["op"] == "add_variant"} if R["write"] else set()
    orphans = [r for r in P["review"] if r.get("new_variant") and r["new_variant"] not in added]
    for r in orphans:
        r.update(ops=[], default="next run", why=r["why"] + NOT_CREATED)
    if orphans:
        _write_pending(run_dir, run_id, P)
    if missing and not no_write:
        R["stopped"] = "not saved: " + checks_sentence(missing)
        log("stop", R["stopped"])
    for m in R.pop("unchecked_models", []):      # a group of theirs was not saved: not applied, so the next run reads them again
        if tuple(m) in bundle_of:
            bundles_meta[bundle_of[tuple(m)]]["applied"] = False
    new_state.update(bundles_meta)
    if not no_write:
        _state(cfg, new_state)

    # 4 final audit (stratified), from the post-run database
    aconn = kb.ro(after_db)
    R["coverage_after"] = report.coverage(aconn)
    do_audit = audit if audit is not None else ("full" if (first_run or full) else "changed")
    cells, lookup = [], None
    if vt and do_audit != "none":
        pop = verify.population(aconn, only_run_methods=(do_audit == "changed"))
        if do_audit == "changed":
            pop = [r for r in pop if str(r["extraction_method"]).endswith("_json") and R["write"]]
        by_kb = {l["kb_variant_id"]: [l["cardekho_url"], l["carwale_url"]] for l in P["links"] if l["kb_variant_id"] != ""}

        def lookup(cell):
            return by_kb.get(cell["variant_id"], [])
        cells, strata = verify.sample(pop, cfg["audit_per_stratum"], cfg["seed"], legacy_lookup=lookup)
        leg = [r for r in pop if r["cls"] == "legacy"]
        R["audit_scope"], R["audit_strata"] = do_audit, strata
        R["audit_legacy"] = {"cells": len(leg), "with_current_page": sum(1 for r in leg if any(lookup(r)))}
        log("verify", "final audit: %d cells from %d strata (population %d)" % (len(cells), len(strata), len(pop)))
        try:
            verify.run(cells, cfg, fetcher, vt, vdir, log, legacy_lookup=lookup, batch="audit")
        except llm.QuotaExhausted as e:
            R["audit_incomplete"] = str(e)
            log("verify", "audit stopped early: %s. Continue with: kbpipe run --audit %s --resume-audit %s" % (e, do_audit, run_dir))
    rows = verify.load(vdir)
    if vt and rows and cfg.get("planted_errors", 20):
        try:
            allc = (cells if (do_audit != "none") else []) + _planned_cells(P["ops"], P["obs"], 0)
            R["planted"] = verify.planted(allc, rows, cfg.get("planted_errors", 20), cfg, fetcher, vt, vdir, log,
                                          legacy_lookup=lookup if do_audit != "none" else None)
            log("verify", "planted-error control: %s" % json.dumps(R["planted"]))
        except llm.QuotaExhausted as e:
            R["planted"] = {"error": str(e)}
    R["verify"] = verify.summarise(rows)
    R["overruled"] = verify.overruled(rows)
    R["verify_audit_only"] = verify.summarise([r for r in rows if r.get("batch") == "audit"])
    sheet = report.human_sheet(run_dir, rows, cfg)
    if vt:
        calls = vt["text"].calls + vt["image"].calls
        R["llm"] = {"calls": len(calls), "by_model": {}, "seconds": round(sum(c["seconds"] for c in calls), 1), "cost_inr": 0}
        for c in calls:
            R["llm"]["by_model"][c["model"]] = R["llm"]["by_model"].get(c["model"], 0) + 1
    R["fetch"] = fetcher.stats
    R["robots_blocked"] = sorted({u for u, why in getattr(fetcher, "blocks", []) if why == "robots"})
    if R["robots_blocked"]:
        log("fetch", "robots.txt disallows %d address(es) the pipeline needs; nothing was written for them (see run.json robots_blocked)" % len(R["robots_blocked"]))
    R["runtime_seconds"] = round(time.time() - t0, 1)
    R["review_items"] = len(P["review"])
    R["conflicts"] = len(P["conflicts"])
    with open(os.path.join(run_dir, "run.json"), "w") as f:
        json.dump(R, f, indent=1, default=str)
    report.write_summary(cfg, run_dir, R, P, items, sheet)
    if R["write"]:
        report.append_changelog(cfg, R, P)
    log("done", "%s  (%.0f s)" % (os.path.join(run_dir, "RUN_SUMMARY.md"), time.time() - t0))
    return R


def _write_pending(run_dir, run_id, P):
    used = {e["obs"] for r in P["review"] for op in r["ops"] for e in op.get("evidence", [])}
    with open(os.path.join(run_dir, "pending.json"), "w") as f:
        json.dump({"run": run_id, "observations": {k: v for k, v in P["obs"].items() if k in used}, "items": P["review"]}, f, default=str)
    report.write_review(run_dir, run_id, P["review"])


def _verify_batch(cfg, P, mark, fetcher, vt, vdir, R, rng, log):
    cells = _planned_cells(P["ops"], P["obs"], mark)
    mark = len(P["ops"])
    if not cells:
        return mark
    n = max(cfg["verify_batch_min"], int(len(cells) * cfg["verify_batch_fraction"]))
    by = {}
    for c in cells:
        by.setdefault(c["group"], []).append(c)
    pick = []
    for g in sorted(by):                                 # stratified by field group, proportional with a floor
        rows = by[g]
        rng.shuffle(rows)
        pick += rows[:max(3, int(round(n * len(rows) / float(len(cells)))))]
    extra = [c for c in cells if _key(c) in P.get("recheck", ()) and c not in pick]   # rejected before: checked, not counted
    keys = {_key(c) for c in pick}
    counted = lambda rows: [r for r in rows if (r.get("variant_id"), r.get("field"), str(r.get("kb_value"))) in keys]
    bno = len(R["verify_batches"]) + 1
    R.setdefault("picked_cells", []).extend([c["variant_id"], c["field_name"], str(c["value"])] for c in pick)
    try:
        res = verify.run(pick + extra, cfg, fetcher, vt, vdir, log, batch="batch%d" % bno, with_cached=True)
    except llm.QuotaExhausted as e:
        log("verify", "batch %d not verified: %s" % (bno, e))
        R["verify_batches"].append({"batch": bno, "picked": len(pick), "error": llm.mask(cfg, str(e))})
        # the cells answered before the quota ran out still face the per-group accuracy gate
        return _settle(cfg, P, cells, pick, extra, verify.summarise(counted(verify.load(vdir))), bno, R, vdir, log)
    res = counted(res)
    s = verify.summarise(res)
    R["verify_batches"].append({"batch": bno, "cells_new": len(cells), "picked": len(pick), "sampled": len(res), "overall": s["overall"],
                                "by_group": s["by_group"]})
    mark = _settle(cfg, P, cells, pick, extra, s, bno, R, vdir, log)
    log("verify", "batch %d: %s" % (bno, json.dumps(s["overall"])))
    return mark


def _settle(cfg, P, cells, pick, extra, s, bno, R, vdir, log):
    """What a batch's checks decide, in this order: rejected values are held for the owner, field groups below the bar are
    stopped, field groups that were not checked are not saved. Returns the new ops mark."""
    rows = _rows_by_cell(vdir)
    got = [(c, rows.get((c["variant_id"], c["field_name"], str(c["value"])))) for c in pick]
    both = got + [(c, rows.get((c["variant_id"], c["field_name"], str(c["value"])))) for c in extra]
    R.setdefault("matched", []).extend(_key(c) for c, r in both if r and r["verdict"] == "match")
    _hold_rejected(P, [(c, r) for c, r in both if r and r["verdict"] == "mismatch"], log)
    _gate_groups(cfg, P, cells, s, bno, R, log)
    _hold_unchecked(P, cells, got, bno, R, log)
    return len(P["ops"])


def _rows_by_cell(vdir):
    return {(r.get("variant_id"), r.get("field"), str(r.get("kb_value"))): r for r in verify.load(vdir)}


def _vid(op):
    return "%s|%s|%s" % (op.get("make"), op.get("model"), op.get("variant", op.get("name")))


def _key(cell):
    return (cell["variant_id"], cell["field_name"], str(cell["value"]))


IDENTITY = ("fuel_type", "transmission")
ROW_FIELDS = tuple(F.POWERTRAIN_FIELDS) + ("transmission",)   # a new variant is made with these; a blank cannot be filled later
ROW_GROUPS = {F.FIELDS[f][2] for f in ROW_FIELDS}
NOT_CREATED = " Its variant was not created in this run, so there is nothing to approve: the next run that checks it asks again."


def _variant_ops(P, vid):
    """(add_variant op or None, the variant's new cell ops). Confirmations are not new values and are left out."""
    ops = [op for op in P["ops"] if _vid(op) == vid]
    return (next((op for op in ops if op["op"] == "add_variant"), None),
            [op for op in ops if op["op"] == "cell" and op["reason"] != "AGGREGATORS_CONFIRM"])


def _take_variant(P, vid, emptied):
    """Remove one variant's new ops from the save and return them. `emptied` collects the models that lost a new variant."""
    new, cells = _variant_ops(P, vid)
    held = ([new] if new else []) + cells
    for op in held:
        P["ops"].remove(op)
    if new:
        emptied.add((new["make"], new["model"]))
        P["stats"]["variants_added"] = P["stats"].get("variants_added", 1) - 1
    return held


def _drop_empty_models(P, models, emptied):
    """A new model none of whose variants is left is not created either."""
    for key in emptied:
        if key in models and models[key] in P["ops"] and not any(o["op"] == "add_variant" and (o["make"], o["model"]) == key for o in P["ops"]):
            P["ops"].remove(models[key])
            P["stats"]["models_added"] = P["stats"].get("models_added", 1) - 1


def _new_models(P):
    return {(o["make"], o["model"]): o for o in P["ops"] if o["op"] == "add_model"}


def _hold_rejected(P, rejected, log):
    """Take every rejected value out of the save and make it a CHECK_DISAGREES review item that `apply-review` can save.
    A rejected fuel or gearbox holds all of that variant's new values as one item; so does a rejected engine figure of a
    new variant, because it sits on a shared engine row and could not be filled in later."""
    models, by, emptied = _new_models(P), {}, set()
    for c, r in rejected:
        by.setdefault(c["variant_id"], []).append((c, r))

    def item(cell, op, field, bad, ops, **extra):
        said = "; ".join('%s is %s here, but the line the AI quoted is "%s" (%s)' % (
            c["field_name"], c["value"], " ".join(str(r.get("evidence") or "").split()), r.get("source_ref") or c["source_url"])
            for c, r in bad)
        P["review"].append(dict({"kind": "CHECK_DISAGREES", "make": op["make"], "model": op["model"], "field": field, "impact": 35,
                                 "title": "%s: the AI check disagrees on %s" % (cell["full_name"], ", ".join(c["field_name"] for c, _ in bad)),
                                 "why": "Not saved unless you approve. " + said, "ops": ops, "default": "hold",
                                 "causes": [list(_key(c)) for c, _ in bad]}, **extra))
        log("verify", "held for review: %s %s" % (cell["full_name"], field))

    for vid, bad in by.items():
        new, cells = _variant_ops(P, vid)
        whole = [c["field_name"] for c, _ in bad if c["field_name"] in (ROW_FIELDS if new else IDENTITY)]
        if whole:
            held = _take_variant(P, vid, emptied)
            if not held:
                continue
            add_model = models.get((new["make"], new["model"])) if new else None
            item(bad[0][0], held[0], whole[0], bad, ([add_model] if add_model else []) + held)
            continue
        for c, r in bad:
            for op in [o for o in cells if o["field"] == c["field_name"]]:
                P["ops"].remove(op)
                held = dict(op)
                if new and op["field"] == "drivetrain":          # the value also lives on add_variant: blank it there, and
                    new["drivetrain"], held["expect_old"] = None, None        # approving fills the blank
                item(c, held, held["field"], [(c, r)], [held], **({"new_variant": vid} if new else {}))
    _drop_empty_models(P, models, emptied)


def _hold_unchecked(P, cells, got, bno, R, log):
    """A field group with under half of its picked checks working is not saved for this batch's models. Where the group holds
    what a new variant is made with (engine, fuel, gearbox), that variant is not created, so the next run can create it whole."""
    n = {}
    for c, r in got:
        worked, picked = n.get(c["group"], (0, 0))
        n[c["group"]] = (worked + bool(r and verify.worked(r)), picked + 1)
    for g, (worked, picked) in sorted(n.items()):
        # fuel, gearbox and new variants are held whenever their checks did not work, also after their group was stopped
        if 2 * worked >= picked or (g in R["stopped_groups"] and g not in ROW_GROUPS):
            continue
        keys = {c["variant_id"] for c in cells if c["group"] == g}
        why = "batch %d: %d of %d checks worked" % (bno, worked, picked)
        _drop_unchecked(P, keys, g, why)
        names = sorted({tuple(k.split("|")[:2]) for k in keys})
        R.setdefault("unchecked_groups", []).append({"batch": bno, "group": g, "worked": worked, "picked": picked})
        R.setdefault("unchecked_models", []).extend(names)
        R.setdefault("unchecked_memory", []).extend({"model": list(m), "group": g} for m in names)
        log("verify", "field group %s not checked, not saved (%s)" % (g, why))


def _drop_unchecked(P, keys, group, why, leave_brochure=False):
    """Take one unchecked group's new values out for the variants `keys`. A new variant is not created when the group holds
    what it is made with."""
    mine = [op for op in P["ops"] if _vid(op) in keys and not (leave_brochure and _from_brochure(P, op))]
    if group in ROW_GROUPS:
        models, emptied = _new_models(P), set()
        for vid in sorted({_vid(op) for op in mine if op["op"] == "cell" and F.FIELDS[op["field"]][2] == group}):
            if _variant_ops(P, vid)[0]:
                for op in _take_variant(P, vid, emptied)[1:]:
                    _flag(P, op, "GROUP_NOT_CHECKED", why + "; variant not created")
        _drop_empty_models(P, models, emptied)
    _drop_group(P, [op for op in mine if op in P["ops"]], group, why, "GROUP_NOT_CHECKED", keep=())


def _flag(P, op, code, why):
    P["flags"].append({"make": op["make"], "model": op["model"], "variant": op["variant"], "field": op["field"], "why": code,
                       "detail": why})


def _from_brochure(P, op):
    return any(e["decision"] == "accepted" and P["obs"].get(e["obs"], {}).get("source") == "oem" for e in op.get("evidence") or [])


def _keep_out_cell(P, op, code, why, emptied):
    """Keep one value out of the save without a review item. Fuel, gearbox or (new variant) an engine figure takes the variant."""
    new = _variant_ops(P, _vid(op))[0]
    if op["field"] in IDENTITY or (new and op["field"] in ROW_FIELDS):
        for o in _take_variant(P, _vid(op), emptied):
            if o["op"] == "cell":
                _flag(P, o, code, why + "; variant not created")
        return
    P["ops"].remove(op)
    if new and op["field"] == "drivetrain":
        new["drivetrain"] = None
    _flag(P, op, code, why)


KEPT_OUT = {"held": ("HELD_FOR_REVIEW", "waiting for your decision on an earlier review item"),
            "rejected": ("OWNER_REJECTED", "you rejected this value"),
            "recheck": ("REJECTED_BY_CHECK", "an earlier check rejected it and no check has matched it since")}


def _keep_out(P, start, memory, it, checking, R):
    """Right after a model is planned: take out what earlier runs kept out (see holds.py). Brochure values are left alone."""
    models, emptied, model = _new_models(P), set(), (it["make"], it["model"])
    cells = [o for o in P["ops"][start:]
             if o["op"] == "cell" and o["reason"] != "AGGREGATORS_CONFIRM" and not _from_brochure(P, o)]
    for op in cells:
        why, item = memory.state(_vid(op), op["field"], op["value"]) if op in P["ops"] else (None, "")
        if why == "recheck" and checking:
            P.setdefault("recheck", set()).add((_vid(op), op["field"], str(op["value"])))
        elif why:
            code, said = KEPT_OUT[why]
            _keep_out_cell(P, op, code, said + (" (%s)" % item if item else ""), emptied)
            if why == "recheck":
                R.setdefault("unchecked_models", []).append(model)
    if not checking:
        for g in memory.unchecked(*model):
            keys = {_vid(o) for o in cells if o in P["ops"] and F.FIELDS[o["field"]][2] == g}
            _drop_unchecked(P, keys, g, "an earlier run could not check it", leave_brochure=True)
            R.setdefault("unchecked_models", []).append(model)
    _drop_empty_models(P, models, emptied)


def _keep_unreleased(P, R):
    """A value rejected before is saved only if this run's check answered match."""
    recheck = P.get("recheck")
    if not recheck:
        return
    models, emptied, matched = _new_models(P), set(), set(R.get("matched", []))
    for op in [o for o in P["ops"] if o["op"] == "cell" and o["reason"] != "AGGREGATORS_CONFIRM"]:
        key = (_vid(op), op["field"], str(op["value"]))
        if key in recheck and key not in matched and op in P["ops"]:
            _keep_out_cell(P, op, *KEPT_OUT["recheck"], emptied=emptied)
            R.setdefault("unchecked_models", []).append((op["make"], op["model"]))
    _drop_empty_models(P, models, emptied)


def _remember(memory, P, R, run_dir, checked_models, log):
    """Write what this run keeps out. False when it could not be written."""
    rejected = [c for r in P["review"] for c in r.get("causes") or []]
    try:
        memory.record(rejected, run_dir, R.pop("matched", []), R.pop("unchecked_memory", []), checked_models, R["stopped_groups"])
        if memory.bak_error:
            R["holds_warning"] = "; ".join(filter(None, [R.get("holds_warning"), memory.bak_error]))
            log("holds", memory.bak_error)
        return True
    except OSError as e:
        R["holds_warning"] = "holds.json could not be written (%s: %s)" % (memory.path, e)
        log("holds", R["holds_warning"])
        return False


def _gate_groups(cfg, P, cells, s, bno, R, log):
    """Stop every field group whose checked values in this batch are below the bar."""
    for g, a in s["by_group"].items():
        if a["accuracy"] is not None and (a["match"] + a["mismatch"]) >= cfg["verify_stop_min_n"] and a["accuracy"] < cfg["verify_bar"]:
            R["stopped_groups"][g] = "batch %d: %d of %d matched" % (bno, a["match"], a["match"] + a["mismatch"])
            log("verify", "field group %s stopped: %s" % (g, R["stopped_groups"][g]))
            keys = {c["variant_id"] for c in cells}
            _drop_group(P, [op for op in P["ops"] if _vid(op) in keys], g, R["stopped_groups"][g])


def _checks_missing(cfg, R, vdir):
    """{"picked", "completed", "reason"} when too few of the checks of the picked cells worked (verify.worked), or none gave a
    match or mismatch; else None. A run that passes after a batch ended on quota records the same counts in R["checks_quota"].
    Read from results.jsonl, so the cells checked before a batch ran out of quota still count."""
    picked = R.pop("picked_cells", [])
    if not picked:
        return None
    rows = _rows_by_cell(vdir)
    got = [rows.get(tuple(p)) for p in picked]
    judged = any(r and r["verdict"] in ("match", "mismatch") for r in got)
    completed = sum(1 for r in got if r and verify.worked(r)) if judged else 0
    quota = any("error" in b for b in R["verify_batches"])
    if judged and completed >= cfg["verify_min_completed"] * len(picked):
        if quota:
            R["checks_quota"] = {"picked": len(picked), "completed": completed, "reason": "usage limit"}
        return None
    if quota:
        reason = "usage limit"
    else:
        notes = [r.get("note") for r in got if r and r["verdict"] == "verifier_error"] or \
                [r.get("note") for r in got if r and r["verdict"] == "unreachable" and not verify.worked(r)]
        notes = [n for n in notes if n]
        reason = max(set(notes), key=notes.count) if notes else "no usable answer"
        reason = " ".join(llm.mask(cfg, reason).split())[:80]
    return {"picked": len(picked), "completed": completed, "reason": reason}


def checks_sentence(m):
    return "only %d of %d AI checks worked (%s)" % (m["completed"], m["picked"], m["reason"])


def _drop_group(P, ops, group, why, code="FIELD_GROUP_STOPPED", keep=("fuel_type", "transmission")):
    """Remove one field group's new values from `ops` (a slice of P["ops"]). Identity fields stay: without fuel and
    gearbox a variant cannot exist. Values that live on add_variant (drivetrain, engine figures) are blanked too."""
    for op in list(ops):
        if op["op"] == "add_variant":
            if group == "drivetrain":
                op["drivetrain"] = None
            if group == "engine":
                op["powertrain"].update(engine_cc=None, power_bhp=None, torque_nm=None)
        elif op["op"] == "cell" and F.FIELDS[op["field"]][2] == group and op["field"] not in keep \
                and op["reason"] != "AGGREGATORS_CONFIRM":
            P["ops"].remove(op)
            P["flags"].append({"make": op["make"], "model": op["model"], "variant": op["variant"], "field": op["field"],
                               "why": code, "detail": why})
