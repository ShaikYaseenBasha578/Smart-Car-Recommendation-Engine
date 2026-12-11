"""Stop request: honoured before a stage starts, kept as a record, resumable; a stage left 'running' by a dead process re-runs."""
import glob
import json
import os

from kbpipe import update
from kbpipe.tests.test_update import fake_stages, opts, run


def stop_during(name):
    """A stage that asks for a stop (as the panel does) while it runs."""
    def fn(ctx):
        with open(os.path.join(ctx.update_dir, update.STOP_FILE), "w") as f:
            json.dump({"requested": "now"}, f)
        return {"status": update.DONE, "result": "ok %s" % name}
    return fn


def test_stop_request_halts_before_stage_2_and_summary_still_runs(cfg):
    calls = []
    state, rc = run(cfg, calls, {"preflight": stop_during("preflight")})
    d = os.path.join(cfg["runs_dir"], "u1")
    assert rc == 4 and calls == ["preflight", "summary"]
    assert state["halt"]["kind"] == update.STOPPED == "stopped_by_owner" and state["halt"]["stage"] == "specs"
    assert state["halt"]["resume"] == "./bin/kbpipe update --resume --label u1"
    assert state["stages"]["specs"]["status"] == update.PENDING and state["stages"]["audit"]["status"] == update.PENDING
    assert not os.path.exists(os.path.join(d, update.STOP_FILE))                 # renamed ...
    kept = glob.glob(os.path.join(d, "stop_request_*.json"))
    assert len(kept) == 1 and json.load(open(kept[0]))["requested"] == "now"      # ... and kept
    assert update.load_state(d)["halt"]["kind"] == "stopped_by_owner"


def test_resume_continues_from_the_stopped_stage(cfg):
    calls = []
    run(cfg, calls, {"preflight": stop_during("preflight")})
    calls.clear()
    state, rc = update.run(cfg, opts(resume=True), stages=fake_stages(calls), echo=lambda *_: None, sha_fn=lambda: "abc123")
    assert rc == 0 and calls == ["specs", "brochures", "reviews", "text", "audit", "export", "pr", "summary"]
    assert state["halt"] is None
    assert len(glob.glob(os.path.join(cfg["runs_dir"], "u1", "stop_request_*.json"))) == 1   # the record stays


def test_stop_is_not_checked_for_skipped_done_or_the_summary(cfg):
    calls = []
    # the request arrives during the last real stage; only the always-run summary is left, so nothing is halted
    state, rc = run(cfg, calls, {"pr": stop_during("pr")})
    assert rc == 0 and calls[-2:] == ["pr", "summary"] and state["halt"] is None


def test_stop_ignores_stages_that_will_not_run(cfg):
    calls = []
    state, rc = run(cfg, calls, {"preflight": stop_during("preflight")}, skip_stages=["specs", "brochures", "reviews", "text", "audit", "export", "pr"])
    assert rc == 0 and calls == ["preflight", "summary"] and state["halt"] is None


def test_summary_text_names_a_stop_by_the_owner(cfg):
    from kbpipe import update_stages
    import types
    calls = []
    state, rc = run(cfg, calls, {"preflight": stop_during("preflight")})
    ctx = update.Ctx(cfg, os.path.join(cfg["runs_dir"], "u1"), opts(), state, lambda *_: None, fake_stages([]))
    ctx.cfg = dict(cfg)
    update_stages.summary(ctx)
    txt = open(os.path.join(cfg["runs_dir"], "u1", "UPDATE_SUMMARY.md")).read()
    assert "stopped by you before it started" in txt and "--resume --label u1" in txt


def test_stage_left_running_by_a_dead_process_runs_again_on_resume(cfg):
    calls = []
    run(cfg, calls)
    d = os.path.join(cfg["runs_dir"], "u1")
    st = update.load_state(d)
    st["stages"]["reviews"].update(status="running", finished=None)       # the process died inside this stage
    st["stages"]["audit"]["status"] = "pending"
    json.dump(st, open(os.path.join(d, "state.json"), "w"))
    calls.clear()
    state, rc = update.run(cfg, opts(resume=True), stages=fake_stages(calls), echo=lambda *_: None, sha_fn=lambda: "abc123")
    assert rc == 0 and calls[0] == "reviews" and "audit" in calls and state["stages"]["reviews"]["status"] == update.DONE


def test_stop_request_after_the_last_stage_is_kept_and_does_not_halt_the_next_resume(cfg):
    calls, out = [], []
    d = os.path.join(cfg["runs_dir"], "u1")
    state, rc = update.run(cfg, opts(skip_stages=["specs", "brochures", "reviews", "text", "audit", "export", "pr"]),
                           stages=fake_stages(calls, {"preflight": stop_during("preflight")}), echo=out.append, sha_fn=lambda: "x")
    assert rc == 0 and calls == ["preflight", "summary"]
    assert not os.path.exists(os.path.join(d, update.STOP_FILE)) and len(glob.glob(os.path.join(d, "stop_request_*.json"))) == 1
    assert any("nothing left to stop" in l for l in out)
    calls.clear()
    state, rc = update.run(cfg, opts(resume=True, skip_stages=None), stages=fake_stages(calls), echo=lambda *_: None, sha_fn=lambda: "x")
    assert rc == 0 and state["halt"] is None and calls == ["summary"]   # stored skips kept; not halted at once


def test_old_stop_request_never_halts_a_fresh_resume_but_a_new_one_still_does(cfg):
    calls = []
    state, rc = run(cfg, calls, {"preflight": stop_during("preflight")})
    assert rc == 4
    d = os.path.join(cfg["runs_dir"], "u1")
    json.dump({"requested": "2020-01-01T00:00:00Z", "by": "panel"}, open(os.path.join(d, update.STOP_FILE), "w"))   # left over from long ago
    out = []
    calls.clear()
    state, rc = update.run(cfg, opts(resume=True), stages=fake_stages(calls), echo=out.append, sha_fn=lambda: "x")
    assert rc == 0 and calls[0] == "specs" and state["halt"] is None
    assert glob.glob(os.path.join(d, "stop_request_*_stale*.json")) and any("old stop request" in l for l in out)
    assert not os.path.exists(os.path.join(d, update.STOP_FILE))
    # a request written after this run started is honoured
    update.run(cfg, opts(resume=True, redo=["specs", "reviews"]), stages=fake_stages([], {"specs": stop_during("specs")}), echo=lambda *_: None, sha_fn=lambda: "x")
    st = update.load_state(d)
    assert st["halt"] and st["halt"]["kind"] == update.STOPPED


def test_leftover_stop_is_consumed_after_the_lock_is_released(cfg):
    from kbpipe import runlock
    seen = []
    orig = update._stale_stop

    def spy(update_dir, echo):
        seen.append(runlock.current(cfg))
        return orig(update_dir, echo)
    update.run.__globals__["_stale_stop"] = spy
    try:
        run(cfg, [], {"pr": stop_during("pr")})
    finally:
        update.run.__globals__["_stale_stop"] = orig
    assert seen == [None]
