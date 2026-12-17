import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "paper_demo" / "rag"))
import replay_gating  # noqa: E402


def _main_source():
    out = subprocess.run(["git", "show", f"{replay_gating.SOURCE_COMMIT}:{replay_gating.SOURCE_FILE}"], cwd=ROOT,
                         capture_output=True, text=True)
    if out.returncode != 0:
        pytest.skip("commit 0ac26fe is not available in this clone")
    return out.stdout


@pytest.mark.skipif(shutil.which("git") is None, reason="git not available")
def test_copied_source_matches_main_commit():
    src = _main_source()
    start = src.index("LINKING_WORDS = frozenset")
    end = src.index("\n\ndef check_response")
    assert src[start:end].strip() == replay_gating.GATING_SOURCE.strip()


def test_hash_matches_text():
    import hashlib
    assert replay_gating.source_sha256() == hashlib.sha256(replay_gating.GATING_SOURCE.encode()).hexdigest()


def test_leans_on_previous():
    ns = replay_gating.load_gating_namespace()
    f = ns["_leans_on_previous"]
    assert f("Also it has ABS.") and f("However, it is dear.") and f("This makes it cheap.") and f("This.")
    assert not f("This model offers ABS.") and not f("It has ABS.") and not f("Priced at 5 lakh.")


def test_result_file_consistent_with_step3_summary():
    g = json.loads((ROOT / "paper_demo/results/gating_replay.json").read_text())
    s = json.loads((ROOT / "paper_demo/results/rag_eval_summary.json").read_text())
    assert g["cars_total"] == s["cars_total"] and g["cars_passed_off"] == s["cars_passed"]
    assert g["cars_passed_on"] == g["cars_passed_off"] + g["cars_partial"]
    assert g["cars_with_parsed_answer"] - g["cars_passed_on"] == g["cars_caveat_fallback"] + g["cars_every_sentence_fails"]
    assert g["forced_invalid_json_cars"] == s["car_failure_reasons"]["invalid_json"]
    assert g["sentences_dropped"] == sum(g["sentences_dropped_by_reason"].values())
    assert g["source_commit"].startswith("0ac26fe")
