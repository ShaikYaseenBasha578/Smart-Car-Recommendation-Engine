#!/usr/bin/env python
"""Figure 2 of the demo paper: three panels built from capture.py crops.

  python paper_demo/media/figure2.py --in-dir /tmp/pd_media_local --out fig2.png   (also writes fig2.pdf)

(a) relaxation banner + violation chip   (scene 2)
(b) "Not verified" message + chip        (scene 3)
(c) "Didn't use" chip + the Hinglish requirements strip (scene 4; its strip holds both)
All crops share one scale (same text size), white background, ~2400 px wide.
"""
import argparse
import base64
import html
import os
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from playwright.sync_api import sync_playwright  # noqa: E402

import _common  # noqa: E402

W = 2400
MARGIN = 60

PANELS = [
    ("(a)", "No car fits everything: the smallest change is named, and the unmet requirement stays on the card.",
     ["s2_relaxation_banner.png", "s2_relaxation_chip.png"]),
    ("(b)", "A blank in the data is not a pass: the message says so and the card is marked Not verified.",
     ["s3_not_verified_banner.png", "s3_not_verified_chip.png"]),
    ("(c)", "Hinglish is understood; a word the catalogue cannot filter on (convertible) is shown as Didn't use.",
     ["s4_didnt_use_strip.png"]),
]


def png_size(path):
    with open(path, "rb") as f:
        head = f.read(24)
    return struct.unpack(">II", head[16:24])


def data_uri(path):
    with open(path, "rb") as f:
        return "data:image/png;base64," + base64.b64encode(f.read()).decode()


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--in-dir", required=True)
    ap.add_argument("--out", required=True, help="PNG path; a PDF with the same stem is written too")
    a = ap.parse_args()

    paths = [[os.path.join(a.in_dir, f) for f in files] for _, _, files in PANELS]
    widest = max(png_size(p)[0] for ps in paths for p in ps)
    k = min(1.0, (W - 2 * MARGIN) / widest)          # one scale for every crop: same text size everywhere
    blocks = []
    for (tag, text, _), ps in zip(PANELS, paths):
        imgs = "".join(f'<img src="{data_uri(p)}" style="width:{png_size(p)[0] * k:.0f}px">' for p in ps)
        blocks.append(f'<section><h2><b>{tag}</b><span>{html.escape(text)}</span></h2>{imgs}</section>')
    page_html = f"""<!doctype html><meta charset="utf-8"><style>
      html,body{{margin:0;background:#fff}} body{{width:{W}px;padding:{MARGIN}px;box-sizing:border-box;font-family:Helvetica,Arial,sans-serif}}
      section{{margin-bottom:90px}} section:last-child{{margin-bottom:0}}
      h2{{display:flex;gap:28px;align-items:baseline;margin:0 0 20px;font-weight:400;font-size:34px;color:#5a5a5a}}
      h2 b{{font-size:44px;color:#141414}}
      img{{display:block;margin-bottom:28px;border:2px solid #d6d6d2;box-sizing:content-box}}
      section img:last-child{{margin-bottom:0}}
    </style>{''.join(blocks)}"""
    with sync_playwright() as p:
        browser = _common.launch(p)
        page = browser.new_page(viewport={"width": W, "height": 800}, device_scale_factor=1)
        page.set_content(page_html)
        page.wait_for_load_state("load")
        h = page.evaluate("document.documentElement.scrollHeight")
        page.screenshot(path=a.out, full_page=True)
        pdf = os.path.splitext(a.out)[0] + ".pdf"
        page.pdf(path=pdf, width=f"{W}px", height=f"{h}px", print_background=True, margin={"top": "0", "right": "0", "bottom": "0", "left": "0"})
        browser.close()
    print(f"wrote {a.out} ({W}x{h}) and {pdf}; crop scale {k:.2f}")


if __name__ == "__main__":
    main()
