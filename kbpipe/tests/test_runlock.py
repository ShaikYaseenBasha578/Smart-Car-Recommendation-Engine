"""runlock: one kbpipe run at a time; re-entrant for the same process; a dead process's lock is replaced."""
import json
import os
import subprocess
import sys

import pytest

from kbpipe import kb, pipeline, runlock, update
from kbpipe.tests.test_update import fake_stages, opts


def dead_pid():
    p = subprocess.Popen([sys.executable, "-c", "pass"])
    p.wait()
    return p.pid


def write_lock(cfg, pid, label="other"):
    os.makedirs(cfg["runs_dir"], exist_ok=True)
    with open(runlock.path(cfg), "w") as f:
        json.dump({"pid": pid, "label": label, "cmd": "kbpipe update", "started": "2026-12-11T00:00:00Z"}, f)


def test_acquire_release_and_current(cfg):
    assert runlock.current(cfg) is None
    runlock.acquire(cfg, "u1", "kbpipe update")
    d = runlock.current(cfg)
    assert d["pid"] == os.getpid() and d["label"] == "u1" and d["cmd"] == "kbpipe update" and d["started"]
    runlock.release(cfg)
    assert runlock.current(cfg) is None and not os.path.exists(runlock.path(cfg))


def test_reentrant_for_the_same_process(cfg):
    assert runlock.acquire(cfg, "u1", "kbpipe update") is True
    assert runlock.acquire(cfg, "u1_specs", "kbpipe run") is False   # update calls pipeline.run inside a stage: not the creator
    assert runlock.current(cfg)["label"] == "u1"
    runlock.release(cfg)                                              # only the creator releases
    assert runlock.current(cfg) is None


def test_refused_while_another_live_process_holds_it(cfg):
    write_lock(cfg, os.getppid())                         # the test runner's parent is alive and is not us
    with pytest.raises(kb.Stop, match="another kbpipe run is going: other"):
        runlock.acquire(cfg, "u2", "kbpipe update")
    runlock.release(cfg)                                  # not ours: must not remove it
    assert os.path.exists(runlock.path(cfg))


def test_stale_lock_is_replaced_with_a_line(cfg):
    write_lock(cfg, dead_pid())
    assert runlock.current(cfg) is None
    lines = []
    runlock.acquire(cfg, "u3", "kbpipe update", echo=lines.append)
    assert runlock.current(cfg)["label"] == "u3" and "stale lock" in lines[0]
    runlock.release(cfg)


def test_update_refuses_with_rc_2_when_locked(cfg):
    write_lock(cfg, os.getppid())
    out = []
    state, rc = update.run(cfg, opts(), stages=fake_stages([]), echo=out.append, sha_fn=lambda: "x")
    assert rc == 2 and state is None and "another kbpipe run is going" in out[0]
    assert not os.path.exists(os.path.join(cfg["runs_dir"], "u1"))


def test_update_releases_the_lock_even_when_a_stage_crashes(cfg):
    calls = []

    def boom(ctx):
        raise RuntimeError("x")
    update.run(cfg, opts(), stages=fake_stages(calls, {"specs": boom}), echo=lambda *_: None, sha_fn=lambda: "x")
    assert runlock.current(cfg) is None


def test_pipeline_run_records_stopped_when_locked(cfg):
    write_lock(cfg, os.getppid())
    R = pipeline.run(cfg, label="r1", echo=lambda *_: None)
    assert "another kbpipe run is going" in R["stopped"] and not R["write"]


def test_lock_survives_a_stage_that_runs_pipeline_run_and_is_gone_after_update(cfg):
    seen = []

    def stage_calls_pipeline(ctx):
        pipeline.run(cfg, label="u1_specs", echo=lambda *_: None)      # the real wrapper: acquires re-entrantly, then stops (no KB)
        seen.append(runlock.current(cfg))
        return {"status": update.DONE, "result": "ok"}
    update.run(cfg, opts(), stages=fake_stages([], {"specs": stage_calls_pipeline}), echo=lambda *_: None, sha_fn=lambda: "x")
    assert seen and seen[0] and seen[0]["label"] == "u1" and seen[0]["cmd"] == "kbpipe update"
    assert runlock.current(cfg) is None and not os.path.exists(runlock.path(cfg))


def test_race_loser_is_refused_and_the_winners_lock_is_kept(cfg, monkeypatch):
    """Another process links its lock between our check and our link: our os.link fails with EEXIST and we must not overwrite it."""
    real_link = os.link

    def lose(src, dst):
        write_lock(cfg, os.getppid(), "winner")          # the other process got there first
        return real_link(src, dst)                       # raises FileExistsError
    monkeypatch.setattr(os, "link", lose)
    with pytest.raises(kb.Stop, match="winner"):
        runlock.acquire(cfg, "loser", "kbpipe update")
    assert runlock.current(cfg)["label"] == "winner"
    assert not [f for f in os.listdir(cfg["runs_dir"]) if f.endswith(".new")]      # no temp file left


def test_stale_lock_removed_then_linked_once(cfg):
    write_lock(cfg, dead_pid(), "ghost")
    assert runlock.acquire(cfg, "fresh", "kbpipe update") is True
    assert runlock.current(cfg)["label"] == "fresh"
    runlock.release(cfg)


def test_many_processes_starting_together_only_one_wins(cfg, tmp_path):
    code = ("import sys,time,json\nfrom kbpipe import runlock, kb\ncfg={'runs_dir':sys.argv[1]}\n"
            "time.sleep(max(0,float(sys.argv[2])-time.time()))\n"
            "try:\n    runlock.acquire(cfg,'p'+sys.argv[3],'x'); print('WON'); time.sleep(1.5)\n"
            "except kb.Stop: print('LOST')\n")
    import time
    at = time.time() + 1.5
    root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    ps = [subprocess.Popen([sys.executable, "-c", code, cfg["runs_dir"], str(at), str(i)], cwd=root, stdout=subprocess.PIPE, text=True) for i in range(6)]
    outs = [p.communicate()[0].strip() for p in ps]
    assert outs.count("WON") == 1 and outs.count("LOST") == 5


def test_apply_review_reviews_and_resume_audit_take_the_lock(cfg, monkeypatch):
    from kbpipe import __main__ as M
    monkeypatch.setenv("KBPIPE_RUNS_DIR", cfg["runs_dir"])
    write_lock(cfg, os.getppid())
    cfgfile = os.path.join(os.path.dirname(cfg["runs_dir"]), "none.json")
    for argv in (["apply-review", "x.md"], ["reviews"], ["run", "--resume-audit", "somewhere"]):
        assert M.main(["--config", cfgfile] + argv) == 2
    os.remove(runlock.path(cfg))
    seen = []
    monkeypatch.setattr(M, "_dispatch", lambda a, c, ap: seen.append(runlock.current(c)) or 0)
    assert M.main(["--config", cfgfile, "apply-review", "x.md"]) == 0
    assert seen[0]["cmd"] == "kbpipe apply-review" and runlock.current(cfg) is None


def test_stale_lock_taken_over_by_another_process_is_put_back(tmp_path, monkeypatch):
    """Two processes replace the same dead lock: the one that moves aside a lock which is by then live puts it back and refuses."""
    import json, os
    from kbpipe import kb, runlock
    cfg = {"runs_dir": str(tmp_path)}
    p = runlock.path(cfg)
    with open(p, "w") as f:
        json.dump({"pid": 999999991, "label": "dead", "cmd": "x", "started": "t"}, f)
    real_read = runlock._read
    calls = {"n": 0}

    def racing_read(path):
        d = real_read(path)
        if path == p and calls["n"] == 0:      # after we read the dead lock, another process (our parent pid) replaces it
            calls["n"] += 1
            with open(p, "w") as f:
                json.dump({"pid": os.getppid(), "label": "other", "cmd": "x", "started": "t"}, f)
        return d
    monkeypatch.setattr(runlock, "_read", racing_read)
    try:
        runlock.acquire(cfg, "me", "kbpipe update")
        assert False, "should have refused"
    except kb.Stop as e:
        assert "other" in str(e)
    assert real_read(p)["label"] == "other"
    assert not [x for x in os.listdir(tmp_path) if ".stale." in x or x.endswith(".new")]
