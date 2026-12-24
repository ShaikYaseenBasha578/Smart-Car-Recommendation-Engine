"""Amendment 3 of PLAN_KBPIPE_HOLD_REJECTED_2026-12-24: every attempt of a step counts, the memory keeps a .bak, and the two
passes over it stay cheap. Runner and stages are real; web pages and verdicts are mocked."""
import json
import os
import shutil

import pytest

from kbpipe import holds, kb, llm, pipeline, update, update_stages, verify
from kbpipe.tests.test_hold_memory import Web, holds_file, items, q, run
from kbpipe.tests.test_hold_release import interrupt
from kbpipe.tests.test_update import opts

STAGES = [update.Stage("specs", 2, "s", update_stages.specs), update.Stage("brochures", 3, "b", update_stages.brochures),
          update.Stage("audit", 7, "a", update_stages.audit), update.Stage("summary", 12, "y", update_stages.summary, always=True)]


def world(cfg, kbfile, mp):
    web = Web(mp, cfg, kbfile)
    mp.setattr(llm, "get", lambda *a, **k: type("X", (), {"calls": []})())
    return web


def upd(cfg, **kw):
    state, rc = update.run(cfg, opts(label="u1", **kw), stages=STAGES, echo=lambda *_: None)
    assert rc == 0, state["halt"]
    return state["stages"]


def summary(cfg):
    with open(os.path.join(cfg["runs_dir"], "u1", "UPDATE_SUMMARY.md")) as f:
        return f.read()


def added(kbfile):
    conn = kb.ro(kbfile)
    try:
        return len(verify.population(conn, only_run_methods=True))
    finally:
        conn.close()


def test_a_redone_step_does_not_hide_the_first_attempt_from_the_audit(cfg, kbfile, monkeypatch):
    world(cfg, kbfile, monkeypatch)
    first = upd(cfg)
    st = upd(cfg, resume=True, redo=["specs", "audit"])
    assert os.path.isdir(os.path.join(cfg["runs_dir"], "u1_specs_2"))
    assert st["audit"]["data"]["cells"] == first["audit"]["data"]["cells"] == added(kbfile) > 0
    assert "u1_specs/run.json" in summary(cfg) and "u1_specs_2/run.json" in summary(cfg)


def test_a_step_killed_after_its_save_still_counts(cfg, kbfile, monkeypatch):
    web = world(cfg, kbfile, monkeypatch)
    web.bad = {"airbags"}
    cfg["planted_errors"] = 20
    real = verify.planted
    monkeypatch.setattr(verify, "planted", interrupt)
    with pytest.raises(KeyboardInterrupt):
        upd(cfg)
    monkeypatch.setattr(verify, "planted", real)
    cfg["planted_errors"] = 0
    assert q(kbfile, "v.price_ex_showroom") == 664990 and items(cfg, "u1_specs")
    st = upd(cfg, resume=True)
    assert st["audit"]["data"]["cells"] == added(kbfile) > 0
    assert "1 not yet in the KB" in st["brochures"]["result"]
    assert st["specs"]["data"]["review_items"] == 1
    text = summary(cfg)
    assert "specs: 1 review item(s)" in text and "u1_specs/REVIEW_u1_specs.md" in text
    assert "u1_specs/KB_SAVE_STARTED" in text           # the attempt that saved is named although it left no run.json


def test_links_come_from_every_attempt_and_the_later_one_wins(tmp_path):
    from kbpipe import audit
    for n, rows in (("a", "1\told1\tc1\n2\told2\tc2\n"), ("b", "2\tnew2\tc2\n")):
        os.makedirs(tmp_path / n)
        (tmp_path / n / "links.tsv").write_text("kb_variant_id\tcardekho_url\tcarwale_url\n" + rows)
    look = audit._links_lookup([str(tmp_path / "a"), str(tmp_path / "b")])
    assert look({"variant_id": "1"}) == ["old1", "c1"] and look({"variant_id": "2"}) == ["new2", "c2"]


def test_a_damaged_memory_is_restored_from_its_backup(cfg, kbfile, monkeypatch):
    web = world(cfg, kbfile, monkeypatch)
    web.bad = {"airbags"}
    run(cfg, "a")
    with open(holds_file(cfg), "w") as f:
        f.write("{not json")
    web.bad = set()
    said = run(cfg, "b")["stopped"]
    assert holds_file(cfg) + ".bak" in said and "releases every held and rejected value" in said
    shutil.copyfile(holds_file(cfg) + ".bak", holds_file(cfg))
    R = run(cfg, "c")
    assert R["write"] and q(kbfile, "v.airbags") is None


def test_refresh_reads_each_run_folder_once(cfg, kbfile, monkeypatch, tmp_path):
    os.makedirs(cfg["cache_dir"], exist_ok=True)
    os.makedirs(tmp_path / "r")
    held = [{"variant": "Tata|Punch|V%d" % i, "field": "airbags", "value": 6, "runs": [str(tmp_path / "r")], "decision": None}
            for i in range(50)]
    with open(holds_file(cfg), "w") as f:
        json.dump({"held": held, "unchecked": []}, f)
    reads, real = [], holds._read
    monkeypatch.setattr(holds, "_read", lambda p, d: reads.append(p) or real(p, d))
    holds.Memory(cfg).refresh(None)
    assert len(reads) == 2


def test_nothing_to_recheck_costs_nothing():
    pipeline._keep_unreleased({}, {})                                   # would fail if it looked at the plan at all

    class Ops(list):
        looked = 0

        def __contains__(self, x):
            Ops.looked += 1
            return super().__contains__(x)
    ops = Ops({"op": "cell", "make": "T", "model": "M", "variant": "V%d" % i, "field": "airbags", "value": 6, "reason": "x"}
              for i in range(100))
    pipeline._keep_unreleased({"ops": ops, "recheck": {("T|M|other", "airbags", "6")}, "stats": {}, "flags": []}, {})
    assert Ops.looked == 0
