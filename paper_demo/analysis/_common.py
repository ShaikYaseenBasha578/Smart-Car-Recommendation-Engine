"""Shared plumbing for the demo-paper analysis scripts.

Everything is offline and rules-only: the optional LLM parser and the RAG explainer are switched off before any
engine module is imported. The evaluation helpers are IMPORTED from eval/run_eval.py, never copied.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

# offline, rules only (must happen before services.* are imported)
for _var in ("LLM_PARSER", "RAG_EXPLAIN"):
    os.environ.pop(_var, None)
os.environ.setdefault("DATA_SOURCE", "kb")

for _p in (str(ROOT), str(ROOT / "eval")):
    if _p not in sys.path:
        sys.path.insert(0, _p)


def run_eval_module():
    """eval/run_eval.py as a module (loads the data/catalogue_v3 CSVs through services.catalogue; no database)."""
    import run_eval
    return run_eval


def load_results(path) -> dict:
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def write_json(path, payload) -> None:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("w", encoding="utf-8") as fh:
        json.dump(payload, fh, indent=1, sort_keys=True, ensure_ascii=False, default=str)
        fh.write("\n")


def pct(num, den) -> str:
    return "n/a" if not den else f"{100.0 * num / den:.1f}%"
