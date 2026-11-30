#!/usr/bin/env python
"""Screencast of the six demo scenes: 1920x1080 (app pages at CSS zoom 1.5), light theme, licensing applied, human typing, captions burned in.

  python paper_demo/media/record.py --out-dir /tmp/pd_video_local [--base-url https://carrec.onrender.com] [--pace 1.6]

Outputs in --out-dir: raw.webm (Playwright recording), timeline.json (start/end of each scene in seconds from video start),
captions.srt, carrec_demo.mp4 (H.264, yuv420p, crf 20, captions burned in), plus caption_*.png overlays.
Captions are burned in with ffmpeg's `overlay` filter (PNG per caption) because this ffmpeg build has neither
`subtitles` nor `drawtext`.
"""
import argparse
import glob
import json
import os
import shutil
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from playwright.sync_api import sync_playwright  # noqa: E402

import _common  # noqa: E402
import scenes as S  # noqa: E402
from licensing import apply_licensing  # noqa: E402

FFMPEG = os.environ.get("FFMPEG", "/opt/homebrew/bin/ffmpeg")
CARDS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "cards")
TITLE_S, END_S = 8.0, 9.0
W, H = 1920, 1080          # video size
PAGE_ZOOM = 1.5            # the app's 1180px column is zoomed so its text is readable at 1080p; layout stays the desktop one


def smooth_scroll(page, sel, offset=130, ms=1300):
    """Scroll so `sel` sits `offset` px below the top, easing over `ms` (instant when the element is missing)."""
    page.evaluate("""([s, o, ms]) => new Promise(res => {
        const el = document.querySelector(s);
        if (!el) return res(false);
        const from = scrollY, to = Math.max(0, el.getBoundingClientRect().top + scrollY - o), t0 = performance.now();
        const ease = t => t < .5 ? 4*t*t*t : 1 - Math.pow(-2*t + 2, 3) / 2;
        const step = now => { const t = Math.min(1, (now - t0) / ms); scrollTo({top: from + (to - from) * ease(t), behavior: 'instant'});
                              t < 1 ? requestAnimationFrame(step) : res(true); };
        requestAnimationFrame(step);
    })""", [sel, offset, ms])


def srt_time(t):
    ms = int(round(t * 1000))
    return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"


def caption_png(browser, text, path):
    page = browser.new_page(viewport={"width": W, "height": H})
    esc = text.replace("&", "&amp;").replace("<", "&lt;")
    page.set_content(f"""<!doctype html><meta charset="utf-8"><style>
      html,body{{margin:0;background:transparent;width:{W}px;height:{H}px}}
      .cap{{position:absolute;left:50%;bottom:26px;transform:translateX(-50%);max-width:1700px;padding:12px 28px;border-radius:14px;
            background:rgba(23,24,28,.88);color:#fff;font:600 30px/1.3 system-ui,-apple-system,"Segoe UI",Roboto,Arial,sans-serif;text-align:center;
            text-wrap:balance}}</style><div class="cap">{esc}</div>""")
    page.screenshot(path=path, omit_background=True)
    page.close()


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--base-url", default=_common.DEFAULT_BASE)
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--pace", type=float, default=1.6, help="multiplier on the reading pauses (default 1.6 gives ~2:40)")
    a = ap.parse_args()
    out = a.out_dir
    os.makedirs(out, exist_ok=True)
    raw_dir = os.path.join(out, "_rec")
    shutil.rmtree(raw_dir, ignore_errors=True)
    base = a.base_url.rstrip("/")

    print(f"site answered after {_common.warm(a.base_url):.0f}s")
    timeline = {"base_url": base, "viewport": [W, H], "cards": {}, "scenes": []}
    with sync_playwright() as p:
        browser = _common.launch(p)
        ctx = _common.new_context(browser, W, H, scale=1, record_video_dir=raw_dir, record_video_size={"width": W, "height": H})
        ctx.add_init_script("""(() => {
          const z = () => { if (document.documentElement && location.protocol.startsWith('http')) document.documentElement.style.zoom = '%s'; };
          z(); new MutationObserver(z).observe(document, {childList: true}); document.addEventListener('DOMContentLoaded', z);
        })();""" % PAGE_ZOOM)
        apply_licensing(ctx)                      # every navigation of this context gets the licensing CSS before first paint
        t0 = time.time()
        page = ctx.new_page()
        now = lambda: round(time.time() - t0, 2)  # noqa: E731

        def card(name, secs):
            start = now()
            page.goto("file://" + os.path.join(CARDS, name + ".html"))
            page.wait_for_timeout(int(secs * 1000))
            timeline["cards"][name] = {"start": start, "end": now()}

        def scene_flow(sc):
            reading = lambda s: page.wait_for_timeout(int(s * a.pace * 1000))  # noqa: E731
            if sc.id in (1, 2, 3, 4):
                page.goto(base + "/recommend", wait_until="domcontentloaded")
                page.wait_for_selector("#userQuery")
                page.wait_for_timeout(1200)
                S.type_query(page, "#userQuery", sc.query, True)
                page.wait_for_timeout(900)
                page.click("form.search-form button[type=submit]")
                S.wait_results(page)
            elif sc.id == 5:
                page.goto(base + "/recommend?q=" + sc.query.replace(" ", "+"), wait_until="domcontentloaded")
                S.wait_results(page)
                btn = page.locator(f"{S.TOP} [data-reviews-toggle]")
                if page.locator(f"{S.TOP} .why-rag").count() and btn.count():
                    smooth_scroll(page, S.TOP)
                    page.wait_for_timeout(1500)
                    btn.first.click()          # opens the numbered sources
                    page.wait_for_timeout(600)
            elif sc.id == 6:
                smooth_scroll(page, f"{S.TOP} .car-title", 300, 900)
                page.wait_for_timeout(1200)
                page._top_name = S._squash(page.locator(f"{S.TOP} .car-title a").first.inner_text())
                page.locator(f"{S.TOP} .car-title a").first.click()
                page.wait_for_selector("table.variants")
                page.wait_for_load_state("networkidle")
                page.wait_for_timeout(700)
            if sc.id in (1, 2, 3, 4):      # the "You searched for ..." heading first, so the query is on screen
                smooth_scroll(page, "#results [data-turn-heading]", 110)
                page.wait_for_timeout(1500)
            # reading tour: scroll to each focus element and stay
            for sel, dwell in zip(sc.focus, sc.dwell):
                smooth_scroll(page, sel, 150)
                reading(dwell)
            return sc.check(page)

        card("title", TITLE_S)
        for sc in S.SCENES:
            start = now()
            res = scene_flow(sc)
            end = now()
            timeline["scenes"].append({"scene": sc.id, "name": sc.name, "query": sc.query, "start": start, "end": end,
                                       "caption": sc.caption, "check_pass": res["pass"], "warnings": res["warnings"]})
            print(f"scene {sc.id} {start:6.1f}-{end:6.1f}s  checks {'PASS' if res['pass'] else 'FAIL'}  {'; '.join(res['warnings'])}")
        card("end", END_S)
        timeline["duration_s"] = now()
        page.close()
        ctx.close()      # finalises the .webm
        raw = glob.glob(os.path.join(raw_dir, "*.webm"))[0]
        raw_dst = os.path.join(out, "raw.webm")
        shutil.move(raw, raw_dst)
        shutil.rmtree(raw_dir, ignore_errors=True)

        # captions: one per scene, from timeline.json
        caps = []
        for s in timeline["scenes"]:
            caps.append({"start": s["start"] + 0.8, "end": s["end"] - 0.4, "text": s["caption"]})
        with open(os.path.join(out, "timeline.json"), "w", encoding="utf-8") as f:
            json.dump(timeline, f, indent=2, ensure_ascii=False)
        with open(os.path.join(out, "captions.srt"), "w", encoding="utf-8") as f:
            for i, c in enumerate(caps, 1):
                f.write(f"{i}\n{srt_time(c['start'])} --> {srt_time(c['end'])}\n{c['text']}\n\n")
        for i, c in enumerate(caps, 1):
            c["png"] = os.path.join(out, f"caption_{i}.png")
            caption_png(browser, c["text"], c["png"])
        browser.close()

    # webm -> H.264 mp4 with the captions overlaid for their time spans
    cmd = [FFMPEG, "-y", "-hide_banner", "-loglevel", "error", "-i", os.path.join(out, "raw.webm")]
    for c in caps:
        cmd += ["-i", c["png"]]
    chain, prev = [], "0:v"
    for i, c in enumerate(caps, 1):
        nxt = f"v{i}"
        chain.append(f"[{prev}][{i}:v]overlay=0:0:enable='between(t,{c['start']:.2f},{c['end']:.2f})'[{nxt}]")
        prev = nxt
    chain.append(f"[{prev}]format=yuv420p[vout]")
    cmd += ["-filter_complex", ";".join(chain), "-map", "[vout]", "-c:v", "libx264", "-crf", "20", "-preset", "medium",
            "-pix_fmt", "yuv420p", "-movflags", "+faststart", "-r", "25", os.path.join(out, "carrec_demo.mp4")]
    subprocess.run(cmd, check=True)
    probe = subprocess.run([FFMPEG, "-hide_banner", "-i", os.path.join(out, "carrec_demo.mp4")], capture_output=True, text=True)
    dur = [l.strip() for l in probe.stderr.splitlines() if "Duration" in l]
    print("wrote", os.path.join(out, "carrec_demo.mp4"), "|", dur[0] if dur else "?")
    print(f"timeline duration {timeline['duration_s']:.1f}s")


if __name__ == "__main__":
    main()
