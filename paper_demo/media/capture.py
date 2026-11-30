#!/usr/bin/env python
"""Screenshots of the six demo scenes + checks.json.

  python paper_demo/media/capture.py --check-only
  python paper_demo/media/capture.py --out-dir /tmp/pd_media_local [--base-url https://carrec.onrender.com]

Each scene runs in a fresh light-theme context at 1440x900 (device scale factor 2) with licensing.css applied
(no car photos, no review text). Exit status 1 if any expectation fails; a missing cited explanation (scene 5,
explanation_rag absent) is only a warning.
"""
import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from playwright.sync_api import sync_playwright  # noqa: E402

import _common  # noqa: E402
from licensing import apply_licensing  # noqa: E402
from scenes import SCENES  # noqa: E402

PAD = 12
BOX_JS = """(sels) => {
  const boxes = [];
  for (const s of sels) {
    const el = document.querySelector(s);
    if (!el) return {missing: s};
    const r = el.getBoundingClientRect();
    if (r.width === 0 || r.height === 0) return {missing: s + ' (zero size)'};
    boxes.push(r);
  }
  const x0 = Math.min(...boxes.map(b => b.left)), y0 = Math.min(...boxes.map(b => b.top));
  const x1 = Math.max(...boxes.map(b => b.right)), y1 = Math.max(...boxes.map(b => b.bottom));
  return {x: x0 + scrollX, y: y0 + scrollY, w: x1 - x0, h: y1 - y0};
}"""


def scroll_to(page, sel, offset=110):
    page.evaluate("""([s, o]) => { const el = document.querySelector(s); if (el) window.scrollTo({top: Math.max(0, el.getBoundingClientRect().top + scrollY - o), behavior: 'instant'}); }""", [sel, offset])
    page.wait_for_timeout(500)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--base-url", default=_common.DEFAULT_BASE)
    ap.add_argument("--check-only", action="store_true", help="run the checks, write no images")
    ap.add_argument("--out-dir", help="where to write PNGs and checks.json")
    a = ap.parse_args()
    if not a.check_only and not a.out_dir:
        ap.error("give --out-dir or --check-only")
    if a.out_dir:
        os.makedirs(a.out_dir, exist_ok=True)

    waited = _common.warm(a.base_url)
    print(f"site answered 200 after {waited:.0f}s")
    results, ok_all = {}, True
    with sync_playwright() as p:
        browser = _common.launch(p)
        for sc in SCENES:
            ctx = _common.new_context(browser)
            page = ctx.new_page()
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            apply_licensing(ctx)
            try:
                sc.setup(page, a.base_url, False)
                apply_licensing(page)
                page.wait_for_timeout(300)
                res = sc.check(page)
                res["page_errors"] = errors
                files = []
                if a.out_dir:
                    # search scenes: bring the "You searched for ..." heading up under the sticky header
                    if page.locator("#results [data-turn-heading]").count():
                        scroll_to(page, "#results [data-turn-heading]", 76)
                    else:
                        scroll_to(page, sc.focus[0], 150)
                    f = f"s{sc.id}_{sc.name}_viewport.png"
                    page.screenshot(path=os.path.join(a.out_dir, f))
                    files.append(f)
                    for name, sels in sc.crops.items():
                        box = page.evaluate(BOX_JS, sels)
                        if "missing" in box:
                            res["expectations"].append({"name": f"crop {name}", "pass": False, "detail": "missing " + box["missing"]})
                            res["pass"] = False
                            continue
                        clip = {"x": max(0, box["x"] - PAD), "y": max(0, box["y"] - PAD),
                                "width": min(1440, box["w"] + 2 * PAD), "height": box["h"] + 2 * PAD}
                        f = f"s{sc.id}_{sc.name}_{name}.png"
                        page.screenshot(path=os.path.join(a.out_dir, f), clip=clip, full_page=True)
                        files.append(f)
                res["files"] = files
            except Exception as e:  # a scene that cannot even be set up is a failure, reported, not a crash
                res = {"pass": False, "found": {}, "warnings": [], "page_errors": errors, "files": [],
                       "expectations": [{"name": "scene ran", "pass": False, "detail": repr(e)[:300]}]}
            res.update(scene=sc.id, name=sc.name, query=sc.query)
            results[str(sc.id)] = res
            ok_all &= res["pass"]
            mark = "PASS" if res["pass"] else "FAIL"
            print(f"scene {sc.id} {sc.name:18s} {mark}" + ("  (warning: " + "; ".join(res["warnings"]) + ")" if res["warnings"] else ""))
            for e in res["expectations"]:
                if not e["pass"]:
                    print("    FAIL:", e["name"], "-", e["detail"])
            ctx.close()
        browser.close()
    summary = {"base_url": a.base_url, "all_pass": ok_all, "scenes": results}
    out = a.out_dir or os.path.dirname(os.path.abspath(__file__))   # --check-only without --out-dir: next to this script
    if True:
        with open(os.path.join(out, "checks.json"), "w", encoding="utf-8") as f:
            json.dump(summary, f, indent=2, ensure_ascii=False)
        print("wrote", os.path.join(out, "checks.json"))
    sys.exit(0 if ok_all else 1)


if __name__ == "__main__":
    main()
