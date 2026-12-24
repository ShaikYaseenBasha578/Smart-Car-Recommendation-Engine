"""SPEC_KBPIPE_CHECKS_REQUIRED_2026-12-24 part B: a run that needs AI checks must have them. Fake keys and mock verdicts only."""
import glob
import json
import os
import urllib.request

import pytest

from kbpipe import __main__ as cli
from kbpipe import audit, kb, llm, pipeline, plan, reviews, update, update_stages, verify
from kbpipe import review_text as RT
from kbpipe.tests.conftest import good_changeset
from kbpipe.tests.test_panel import call, env, make_update  # noqa: F401  (env is a fixture)
from kbpipe.tests.test_reviews import FAKES, _fake_engine, _setup
from kbpipe.tests.test_stop_between_models import _fake_pipeline_world
from kbpipe.tests.test_update import FETCHER, fake_stages, opts

MSG = ("No AI checker is available: GEMINI_API_KEY and GROQ_API_KEY are not set. "
       "Set them in ~/.zshrc, then close and reopen the panel.")


def no_keys(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setenv("GROQ_API_KEY", "")


def no_network(monkeypatch):
    def boom(*a, **k):
        raise AssertionError("a request was made")
    monkeypatch.setattr(urllib.request, "urlopen", boom)


# ---------------------------------------------------------------- the helper and the empty key
def test_usable_backends_of_a_role(cfg, monkeypatch):
    assert llm.checker_problem(cfg) == (None, None)
    no_keys(monkeypatch)
    assert llm.checker_problem(cfg) == (MSG, None)
    monkeypatch.setenv("GROQ_API_KEY", "test-fake-groq")
    err, warn = llm.checker_problem(cfg)
    assert err is None and "GEMINI_API_KEY is not set" in warn and "groq" in warn and "test-fake" not in warn


def test_claude_mock_and_ollama_usability(cfg, monkeypatch):
    b = cfg["llm"]["backends"]
    assert llm.unusable(b["mock"]) is None and llm.unusable(b["ollama"]) is None
    monkeypatch.setattr(llm.shutil, "which", lambda n: None)
    assert "claude" in llm.unusable(b["claude_sonnet"])
    monkeypatch.setattr(llm.shutil, "which", lambda n: "/x/claude")
    assert llm.unusable(b["claude_sonnet"]) is None


@pytest.mark.parametrize("name,var", [("gemini_alt", "GEMINI_API_KEY"), ("groq", "GROQ_API_KEY")])
def test_an_empty_key_is_never_sent(cfg, monkeypatch, name, var):
    no_network(monkeypatch)
    monkeypatch.setenv(var, "")
    with pytest.raises(llm.LLMError, match=var):
        llm.Backend(name, cfg["llm"]["backends"][name]).complete("x")


# ---------------------------------------------------------------- refusal before a run starts
def run_update(cfg, calls, **kw):
    lines = []
    state, rc = update.run(cfg, opts(**kw), stages=fake_stages(calls), echo=lines.append, sha_fn=lambda: "abc")
    return state, rc, "\n".join(lines)


def snapshot(d):
    out = {}
    for base, _, files in os.walk(d):
        for f in files:
            p = os.path.join(base, f)
            out[p] = (os.path.getmtime(p), open(p, "rb").read())
    return out


@pytest.mark.parametrize("quick", [False, True])
def test_new_run_is_refused_and_nothing_is_created(cfg, monkeypatch, quick):
    no_keys(monkeypatch)
    calls = []
    state, rc, out = run_update(cfg, calls, quick=quick)
    assert state is None and rc != 0 and calls == [] and MSG in out
    assert not os.path.exists(os.path.join(cfg["runs_dir"], "u1"))


def test_no_verify_still_starts(cfg, monkeypatch):
    no_keys(monkeypatch)
    calls = []
    _, rc, _ = run_update(cfg, calls, no_verify=True)
    assert rc == 0 and "specs" in calls


def test_one_key_warns_also_for_a_quick_run(cfg, monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY")
    _, rc, out = run_update(cfg, [], quick=True)
    assert rc == 0 and "warning" in out and "GEMINI_API_KEY is not set" in out


def _half_done(cfg, done):
    """An update folder whose stages in `done` are done; the rest pending."""
    d = os.path.join(cfg["runs_dir"], "u1")
    os.makedirs(d)
    stages = {s.name: {"num": s.num, "title": s.title, "status": "done" if s.name in done else "pending"} for s in fake_stages([])}
    with open(os.path.join(d, "state.json"), "w") as f:
        json.dump({"label": "u1", "created": "2026-12-24T00:00:00Z", "opts": {}, "stages": stages, "halt": None}, f)


def test_resume_is_refused_and_the_state_is_untouched(cfg, monkeypatch):
    _half_done(cfg, {"preflight"})
    before = snapshot(os.path.join(cfg["runs_dir"], "u1"))
    no_keys(monkeypatch)
    calls = []
    _, rc, out = run_update(cfg, calls, resume=True)
    assert rc != 0 and calls == [] and MSG in out and snapshot(os.path.join(cfg["runs_dir"], "u1")) == before


def test_redo_of_export_alone_needs_no_keys(cfg, monkeypatch):
    _half_done(cfg, {"preflight", "specs", "brochures", "reviews", "text", "audit", "export", "pr"})
    no_keys(monkeypatch)
    calls = []
    _, rc, _ = run_update(cfg, calls, resume=True, redo=["export"])
    assert rc == 0 and calls == ["export", "summary"]
    calls.clear()
    _, rc, _ = run_update(cfg, calls, resume=True, redo=["specs"])
    assert rc != 0 and calls == []


def test_kbpipe_run_is_refused(cfg, monkeypatch, capsys):
    no_keys(monkeypatch)
    monkeypatch.setattr(cli.config, "load", lambda p=None: cfg)
    got = []
    monkeypatch.setattr(cli.pipeline, "run", lambda cfg_, **kw: got.append(kw) or {})
    assert cli.main(["run"]) != 0 and got == [] and MSG in capsys.readouterr().out
    assert cli.main(["run", "--no-verify"]) == 0 and len(got) == 1


# ---------------------------------------------------------------- panel
@pytest.mark.parametrize("path,body", [("/api/start", {"preset": "look"}), ("/api/start", {"preset": "weekly"}),
                                       ("/api/resume", {"label": "u_p"}), ("/api/redo-export", {"label": "u_p"})])
def test_panel_refuses_before_spawning(env, monkeypatch, path, body):  # noqa: F811
    make_update(env.cfg, "u_p", opts={"no_write": False})
    no_keys(monkeypatch)
    s, r = call(env, "POST", path, body)
    assert s == 409 and r["error"] == MSG and env.spawned == []


def test_panel_starts_without_keys_when_no_check_will_run(env, monkeypatch):  # noqa: F811
    names = ["preflight", "specs", "brochures", "reviews", "text", "saved", "audit", "export", "checks", "pages", "pr", "images", "summary"]
    done = {n: {"num": i, "title": n, "status": "done"} for i, n in enumerate(names, 1)}
    make_update(env.cfg, "u_p", opts={"no_write": True}, stages=done)
    no_keys(monkeypatch)
    assert call(env, "POST", "/api/redo-export", {"label": "u_p"})[0] == 200
    env.pn.child.alive = False
    assert call(env, "POST", "/api/start", {"preset": "look", "options": {"no_verify": True}})[0] == 200


# ---------------------------------------------------------------- the write guard, on a real scratch DB
def _world(monkeypatch, cfg, db, verdict):
    """pipeline.run with one fake model that plans 10 cells; real staging, gates and write. `verdict(i)` -> verdict of the i-th check."""
    real_stage, real_promote = pipeline.write.stage, pipeline.write.promote
    _fake_pipeline_world(monkeypatch, 1)
    monkeypatch.setattr(pipeline.write, "stage", real_stage)
    monkeypatch.setattr(pipeline.write, "promote", real_promote)
    cs = good_changeset()
    seat = dict(cs["ops"][-1], field="seating_capacity", value=5, evidence=[dict(e, value=5) for e in cs["ops"][-1]["evidence"]])
    cs["ops"].append(seat)

    def plan_model(it, b, conn, cfg_, P):
        P["ops"] += cs["ops"]
        P["obs"].update(cs["observations"])
    monkeypatch.setattr(plan, "plan_model", plan_model)
    n = []

    def check(cell, *a, **k):
        n.append(1)
        v = verdict(len(n))
        if isinstance(v, Exception):
            raise v
        return {"variant_id": cell["variant_id"], "field": cell["field_name"], "group": cell["group"], "source_class": "aggregator",
                "kb_value": cell["value"], "verdict": v, "note": "no usable reply: boom test-fake-gemini" if v == "verifier_error" else "",
                "car": cell["full_name"], "source_ref": "u", "evidence": "", "source_value": ""}
    monkeypatch.setattr(verify, "check_cell", check)
    cfg.update(prod_db=db, planted_errors=0)


def _state_applied(cfg):
    st = pipeline._state(cfg)
    return [k for k, v in st.items() if v.get("applied")]


def _run(cfg, **kw):
    kw.setdefault("label", "g1")
    return pipeline.run(cfg, audit="none", echo=lambda *_: None, **kw)


def test_all_checks_failing_saves_nothing(cfg, kbfile, monkeypatch):
    _world(monkeypatch, cfg, kbfile, lambda i: "verifier_error")
    sha = kb.sha1(kbfile)
    R = _run(cfg)
    assert kb.sha1(kbfile) == sha and R["write"] is None and _state_applied(cfg) == []
    assert R["checks_missing"]["picked"] == 10 and R["checks_missing"]["completed"] == 0
    assert R["stopped"].startswith("not saved: only 0 of 10 AI checks worked (") and "test-fake" not in json.dumps(R)
    assert R["verify_batches"][0]["picked"] == 10


def test_quota_in_every_batch_saves_nothing(cfg, kbfile, monkeypatch):
    _world(monkeypatch, cfg, kbfile, lambda i: llm.QuotaExhausted("gemini_alt: daily call budget reached"))
    sha = kb.sha1(kbfile)
    R = _run(cfg)
    assert kb.sha1(kbfile) == sha and R["write"] is None and R["checks_missing"]["reason"] == "usage limit"
    assert R["checks_missing"]["picked"] == 10 and R["verify_batches"][0]["picked"] == 10 and R["verify_batches"][0]["error"]


@pytest.mark.parametrize("good,written", [(10, True), (8, True), (7, False)])
def test_write_at_the_limit_and_not_just_under(cfg, kbfile, monkeypatch, good, written):
    _world(monkeypatch, cfg, kbfile, lambda i: "match" if i <= good else "verifier_error")
    sha = kb.sha1(kbfile)
    R = _run(cfg)
    assert bool(R["write"]) == written and (kb.sha1(kbfile) != sha) == written
    assert bool(R.get("checks_missing")) != written and bool(_state_applied(cfg)) == written


def test_look_only_records_and_warns(cfg, kbfile, monkeypatch):
    _world(monkeypatch, cfg, kbfile, lambda i: "verifier_error")
    ctx = update.Ctx(cfg, cfg["runs_dir"], opts(no_write=True), {"label": "u", "stages": {}, "created": "x"}, lambda *_: None, [])
    r = update_stages.specs(ctx)
    assert r["status"] == update.DONE and "0 of 10 AI checks worked" in r["result"] and "0 of 10" in r["warnings"][0]
    assert os.path.isdir(os.path.join(cfg["runs_dir"], "u_specs"))


@pytest.mark.parametrize("fail,status", [("verifier_error", update.FAILED),
                                         (llm.QuotaExhausted("gemini_alt: budget"), update.LIMIT)])
def test_specs_stage_stops_and_moves_its_folder(cfg, kbfile, monkeypatch, fail, status):
    _world(monkeypatch, cfg, kbfile, lambda i: fail)
    ctx = update.Ctx(cfg, cfg["runs_dir"], opts(), {"label": "u", "stages": {}, "created": "x"}, lambda *_: None, [])
    r = update_stages.specs(ctx)
    assert r["status"] == status and r["result"].startswith("not saved: only 0 of 10 AI checks worked")
    assert r["data"]["wrote"] is False and r["data"]["checks_missing"]["picked"] == 10
    assert not os.path.exists(os.path.join(cfg["runs_dir"], "u_specs"))
    assert len(glob.glob(os.path.join(cfg["runs_dir"], "u_specs_stopped_*", "run.json"))) == 1


# ---------------------------------------------------------------- cached errors and the audit
def _cells(n):
    return [{"variant_id": i, "field_name": "price_ex_showroom", "group": "price", "cls": "aggregator", "full_name": "c%d" % i, "value": 1,
             "source": "carwale", "source_url": "u%d" % i, "pid": i, "extraction_method": "kbpipe_json"} for i in range(1, n + 1)]


NOT_STATED = "the source does not state this field"


def _row(cell, verdict):
    if verdict == "not_stated":
        return dict(_row(cell, "unreachable"), answered=True, note=NOT_STATED)
    return {"variant_id": cell["variant_id"], "field": cell["field_name"], "group": "price", "source_class": "aggregator",
            "verdict": verdict, "kb_value": cell["value"]}


def test_a_cached_verifier_error_is_checked_again(cfg, tmp_path, monkeypatch):
    cells, out = _cells(4), str(tmp_path / "v")
    first = dict(zip([1, 2, 3, 4], ["verifier_error", "match", "mismatch", "unreachable"]))
    monkeypatch.setattr(verify, "check_cell", lambda c, *a, **k: _row(c, first[c["variant_id"]]))
    verify.run(cells, cfg, None, {}, out, lambda *a: None)
    again = []
    monkeypatch.setattr(verify, "check_cell", lambda c, *a, **k: again.append(c["variant_id"]) or _row(c, "match"))
    rows = verify.run(cells, cfg, None, {}, out, lambda *a: None, with_cached=True)
    assert again == [1] and len(rows) == 4


def _audit_stage(cfg, tmp_path, monkeypatch, verdicts):
    import sqlite3
    db = str(tmp_path / "x.db")
    sqlite3.connect(db).close()
    cells = _cells(len(verdicts))
    monkeypatch.setattr(verify, "population", lambda conn, only_run_methods=False: list(cells))
    monkeypatch.setattr(llm, "get", lambda cfg_, role, run_dir=None, **k: object())
    monkeypatch.setattr(verify, "check_cell", lambda c, *a, **k: _row(c, verdicts[c["variant_id"] - 1]))
    monkeypatch.setattr(audit, "changed_pids", lambda *d: {c["pid"] for c in cells})
    monkeypatch.setattr(audit, "own_pids", lambda dirs, db, logged: (logged, []))       # no real rows behind these cells
    monkeypatch.setattr(audit.fetch, "Fetcher", lambda *a, **k: FETCHER)
    cfg.update(audit_per_stratum=100, planted_errors=0)
    ctx = update.Ctx(cfg, str(tmp_path), opts(no_write=True), {"label": "u", "stages": {}, "created": "x", "current_db": db},
                     lambda *_: None, [])
    return update_stages.audit(ctx)


@pytest.mark.parametrize("verdicts,status,text", [
    (["verifier_error"] * 5, update.FAILED, "audit incomplete: only 0 of 5 checks worked"),
    (["unreachable"] * 5, update.FAILED, "audit incomplete: only 0 of 5 checks worked"),
    (["match"] * 3 + ["verifier_error"] * 2, update.FAILED, "audit incomplete: only 3 of 5 checks worked"),
    (["match"] * 3 + ["unreachable", "verifier_error"], update.FAILED, "audit incomplete: only 3 of 5 checks worked"),
    (["match"] * 3 + ["not_stated", "verifier_error"], update.DONE, "accuracy 1.0"),
    (["not_stated"] * 5, update.FAILED, "audit incomplete: only 0 of 5 checks worked"),
])
def test_audit_needs_working_checks(cfg, tmp_path, monkeypatch, verdicts, status, text):
    r = _audit_stage(cfg, tmp_path, monkeypatch, verdicts)
    assert r["status"] == status and text in r["result"]


# ---------------------------------------------------------------- reviews
def _broken_checker(monkeypatch, fail_on):
    """The reviews engine with a checker whose reply for labels containing `fail_on` is an error."""
    def eng(cfg_, run_dir, log=None):
        e = _fake_engine(cfg_, run_dir, log)
        real = FAKES["c"].complete

        def complete(prompt, **kw):
            if fail_on in kw.get("label", ""):
                raise llm.LLMError("boom")
            return real(prompt, **kw)
        FAKES["c"].complete = complete
        return e
    monkeypatch.setattr(reviews, "make_engine", eng)


def _review_run(cfg, **kw):
    lines = []
    R = reviews.run(cfg, only=["Nexon"], no_write=True, label="rv", echo=lines.append, **kw)
    with open(os.path.join(cfg["runs_dir"], "rv", "changeset.json")) as f:
        ops = json.load(f)["ops"]
    return R, ops, "\n".join(lines)


def test_text_that_could_not_be_checked_is_withheld(monkeypatch, cfg, tmp_path):
    _setup(monkeypatch, cfg, tmp_path)
    _broken_checker(monkeypatch, "autocar_check")
    R, ops, log = _review_run(cfg, verify_all=True)
    assert R["text"]["autocar"]["withheld"] and not [o for o in ops if o["op"] == "assessment" and (o.get("note") or o.get("quote"))]
    assert [o for o in ops if o["op"] == "owner_theme"] and "autocar text" in log and "checks worked" in log


def test_numbers_that_could_not_be_rechecked_are_not_written(monkeypatch, cfg, tmp_path):
    _setup(monkeypatch, cfg, tmp_path)
    _broken_checker(monkeypatch, "carwale_numbers")
    cfg["reviews"]["numbers_min"] = 1000       # every model is sampled
    R, ops, log = _review_run(cfg)
    assert R["numbers_check"]["carwale"]["below_bar"] and not [o for o in ops if o["op"] == "owner_rating"]
    assert [o for o in ops if o["op"] == "assessment"] and "carwale numbers" in log and "checks worked" in log


def test_numbers_whose_recheck_never_ran_are_not_written(monkeypatch, cfg, tmp_path):
    _setup(monkeypatch, cfg, tmp_path)
    cfg["reviews"]["numbers_min"] = 1000

    def eng(cfg_, run_dir, log=None):
        e = _fake_engine(cfg_, run_dir, log)
        FAKES["c"].fail = llm.QuotaExhausted("checker: daily budget")
        return e
    monkeypatch.setattr(reviews, "make_engine", eng)
    R, ops, _ = _review_run(cfg, verify_all=True)
    assert not [o for o in ops if o["op"] in ("assessment", "owner_rating")]


def test_working_checks_and_no_engine_are_unchanged(monkeypatch, cfg, tmp_path):
    _setup(monkeypatch, cfg, tmp_path)
    cfg["reviews"]["numbers_min"] = 1000
    R, ops, _ = _review_run(cfg, verify_all=True)
    assert not any(t.get("withheld") for t in R["text"].values()) and not any(t.get("below_bar") for t in R["numbers_check"].values())
    assert {o["op"] for o in ops} == {"assessment", "owner_rating", "owner_theme"}
    cfg2 = dict(cfg, runs_dir=str(tmp_path / "r2"))
    R, ops, _ = _review_run(cfg2, no_text=True)
    assert {o["op"] for o in ops} == {"assessment", "owner_rating"}


# ---------------------------------------------------------------- amendment 1
@pytest.mark.parametrize("answered", [8, 9])
def test_a_batch_that_ends_on_quota_still_runs_the_group_gate(cfg, kbfile, monkeypatch, answered):
    cfg["verify_stop_min_n"] = 1
    _world(monkeypatch, cfg, kbfile, lambda i: "mismatch" if i <= answered else llm.QuotaExhausted("q"))
    R = _run(cfg)
    assert R["stopped_groups"]
    with open(os.path.join(cfg["runs_dir"], "g1", "changeset.json")) as f:
        fields = {o["field"] for o in json.load(f)["ops"] if o["op"] == "cell"}
    assert not {f for f in fields if pipeline.F.FIELDS[f][2] in R["stopped_groups"]} - {"fuel_type", "transmission"}


def test_a_save_after_a_quota_batch_carries_a_warning(cfg, kbfile, monkeypatch):
    _world(monkeypatch, cfg, kbfile, lambda i: "match" if i <= 9 else llm.QuotaExhausted("q"))
    ctx = update.Ctx(cfg, cfg["runs_dir"], opts(), {"label": "u", "stages": {}, "created": "x"}, lambda *_: None, [])
    r = update_stages.specs(ctx)
    assert r["status"] == update.DONE and r["data"]["wrote"] and any("usage limit" in w and "9 of 10" in w for w in r["warnings"])


@pytest.mark.parametrize("other,written", [("unreachable", False), ("not_stated", True)])
def test_only_an_answered_not_stated_counts_in_the_write_guard(cfg, kbfile, monkeypatch, other, written):
    real = verify.check_cell
    _world(monkeypatch, cfg, kbfile, lambda i: "match" if i <= 7 else "unreachable")
    fake = verify.check_cell

    def check(cell, *a, **k):
        r = fake(cell, *a, **k)
        if r["verdict"] == "unreachable" and other == "not_stated":
            r.update(answered=True, note=NOT_STATED)
        return r
    monkeypatch.setattr(verify, "check_cell", check)
    assert bool(_run(cfg)["write"]) == written


def test_no_match_or_mismatch_at_all_saves_nothing(cfg, kbfile, monkeypatch):
    _world(monkeypatch, cfg, kbfile, lambda i: "unreachable")
    fake = verify.check_cell
    monkeypatch.setattr(verify, "check_cell", lambda c, *a, **k: dict(fake(c, *a, **k), answered=True, note=NOT_STATED))
    R = _run(cfg)
    assert R["write"] is None and R["checks_missing"]["completed"] == 0


def test_check_cell_marks_whether_the_ai_answered(cfg):
    from kbpipe.tests.test_match_verify import F, backend, cell
    for reply, verdict, answered in (({"verdict": "not_found"}, "unreachable", True),
                                     ({"verdict": "match", "evidence": "Airbags: 6"}, "match", True),
                                     ({"verdict": "what"}, "verifier_error", False)):
        be, _ = backend(reply)
        r = verify.check_cell(cell(), cfg, F(), be)
        assert r["verdict"] == verdict and r["answered"] is answered
    r = verify.check_cell(cell("https://down/punch/#vid=7"), cfg, F(), be)
    assert r["answered"] is False and not verify.worked(r)
    assert verify.worked({"verdict": "unreachable", "note": NOT_STATED})                 # an older row: by its note
    assert not verify.worked({"verdict": "unreachable", "note": "fetch failed"})


@pytest.mark.parametrize("name,text", [("autocar_check", "autocar text was not saved"), ("carwale_numbers", "carwale numbers were not saved")])
def test_a_withheld_source_is_named_in_the_stage_warnings(monkeypatch, cfg, tmp_path, name, text):
    _setup(monkeypatch, cfg, tmp_path)
    _broken_checker(monkeypatch, name)
    cfg["reviews"].update(numbers_min=1000, verify_fraction=1.0)
    ctx = update.Ctx(cfg, str(tmp_path), opts(no_write=True), {"label": "u", "stages": {}, "created": "x"}, lambda *_: None, [])
    r = update_stages.reviews_text(ctx)
    assert any(text in w and "checks worked" in w for w in r["warnings"]) and "0 of 0" not in r["result"]


def test_a_source_below_its_bar_is_named_too(monkeypatch, cfg, tmp_path):
    R = {"run": "r", "stopped": None, "write": None, "models": {}, "stage": None,
         "text": {"carwale": {"verified": 10, "ok": 5, "withheld": True}},
         "numbers_check": {"autocar": {"checked": 8, "ok": 1, "below_bar": True}}}
    monkeypatch.setattr(reviews, "run", lambda cfg_, **kw: R)
    ctx = update.Ctx(cfg, str(tmp_path), opts(), {"label": "u", "stages": {}, "created": "x"}, lambda *_: None, [])
    w = " | ".join(update_stages.reviews_text(ctx)["warnings"])
    assert "carwale text was not saved: 5 of 10" in w and "autocar numbers were not saved: 1 of 8" in w
    monkeypatch.setattr(reviews, "import_saved", lambda *a, **k: {"run": "r", "stopped": None, "write": None, "stage": None, "text": {
        "teambhp_saved": {"verified": 4, "ok": 4, "withheld": True, "incomplete": "only 4 of 9 checks worked"}}})
    monkeypatch.setattr(update_stages, "_saved_new_files", lambda c: ("f", [("a.html", "h")]))
    assert "teambhp_saved text was not saved: only 4 of 9 checks worked" in update_stages.saved_pages(ctx)["warnings"][0]


def test_an_unusable_backend_is_left_out_of_the_chain(cfg, monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY")
    ch = llm.get(cfg, "verify")
    assert [b.name for b in ch.backends] == ["groq"]

    def out(*a, **k):
        raise llm.QuotaExhausted("daily")
    ch.backends[0].complete = out
    for _ in range(2):
        with pytest.raises(llm.QuotaExhausted):
            ch.complete("x")
    monkeypatch.delenv("GROQ_API_KEY")          # none usable: the backends stay, so the error still names the variable
    with pytest.raises(llm.LLMError, match="API_KEY") as e:
        llm.get(cfg, "verify").complete("x")
    assert not isinstance(e.value, llm.QuotaExhausted)


@pytest.mark.parametrize("bad", ["fakeAAA\nfakeBBB", "fakeAAA fakeBBB", "fakeAAA\x01", "fakeAAA\n"])
def test_a_malformed_key_is_rejected_by_name_only(cfg, monkeypatch, bad):
    no_network(monkeypatch)
    monkeypatch.setenv("GROQ_API_KEY", bad)
    spec = cfg["llm"]["backends"]["groq"]
    assert "GROQ_API_KEY" in llm.unusable(spec) and "fake" not in llm.unusable(spec)
    with pytest.raises(llm.LLMError, match="GROQ_API_KEY") as e:
        llm.Backend("groq", spec).complete("x")
    assert "fake" not in str(e.value)


def test_notes_are_masked_before_they_are_written(cfg, tmp_path, monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "fakeAAA\nfakeBBB")
    from kbpipe.tests.test_match_verify import F, cell

    class Be:
        name = model = "x"

        def complete(self, *a, **k):
            raise ValueError("Invalid header value %r / %s" % (b"Bearer fakeAAA\nfakeBBB", "x" * 0 + "fakeAAA\nfakeBBB"))
    out = str(tmp_path / "v")
    verify.run([cell()], cfg, F(), {"text": Be(), "image": Be()}, out, lambda *a: None)
    with open(os.path.join(out, "results.jsonl")) as f:
        raw = f.read()
    assert "fakeAAA" not in raw and "fakeBBB" not in raw and "***" in raw


@pytest.mark.parametrize("kw", [{"only_stages": ["export"]}, {"skip_stages": ["specs,text,audit"]}])
def test_a_new_run_with_no_check_stage_needs_no_key(cfg, monkeypatch, kw):
    no_keys(monkeypatch)
    calls = []
    _, rc, _ = run_update(cfg, calls, **kw)
    assert rc == 0 and "export" in calls


def test_panel_start_with_every_check_stage_skipped_needs_no_key(env, monkeypatch):  # noqa: F811
    no_keys(monkeypatch)
    body = {"preset": "look", "options": {"skip_stages": ["specs", "audit"]}}       # quick already leaves out text and saved
    assert call(env, "POST", "/api/start", body)[0] == 200


def test_the_quota_warning_claims_a_save_only_when_there_was_one(cfg, kbfile, monkeypatch):
    base = {"run": "u_specs", "discovery": {}, "checks_quota": {"picked": 10, "completed": 9, "reason": "usage limit"}}
    monkeypatch.setattr(update_stages, "_pipeline_stage", lambda *a, **k: R)
    monkeypatch.setattr(update_stages, "_summarise_pipeline", lambda *a: ("f", "nothing to write"))
    monkeypatch.setattr(update_stages, "_fold", lambda *a: None)
    monkeypatch.setattr(update_stages, "_staging", lambda *a: kbfile)
    said = []
    for w in (None, {"sha1_before": "a" * 40, "sha1_after": "b" * 40}):
        R = dict(base, write=w)
        ctx = update.Ctx(cfg, cfg["runs_dir"], opts(), {"label": "u", "stages": {}, "created": "x"}, lambda *_: None, [])
        said.append(update_stages.specs(ctx)["warnings"][0])
    assert "usage limit was reached" in said[0] and "the run saved" not in said[0]
    assert said[1].endswith("and the run saved")
