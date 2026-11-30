# Demo media scripts (screenshots, Figure 2, screencast)

All scripts live in `paper_demo/media/`, use the repo venv (`.venv/bin/python`, Playwright for Python), and read the site only through a browser.
No script calls an LLM or opens a database. Pillow is **not** needed (Figure 2 is composed in headless Chromium).
The browser is Playwright's cached `chrome-headless-shell` (found automatically; override with `CARREC_CHROMIUM=/path/to/chromium`). Nothing is downloaded.
Video encoding needs ffmpeg (`/opt/homebrew/bin/ffmpeg`, override with `FFMPEG=`).

## Local server (no keys, so cited explanations are OFF)

    env -u RAG_EXPLAIN -u LLM_PARSER -u GEMINI_API_KEY -u GROQ_API_KEY -u NVIDIA_API_KEY \
        .venv/bin/python -c "import app; app.app.run(port=5207)"

Every script has `--base-url` (default `http://127.0.0.1:5207`). For the paper, run them against the live site
(`--base-url https://carrec.onrender.com`) where cited explanations are ON. Each script first does `GET /` until 200 (up to 180 s, for Render cold starts).

## Files

| file | what it is |
|---|---|
| `scenes.py` | the six scenes (query, caption, setup, `check(page)`, crop selectors); shared by capture and record |
| `licensing.css`, `licensing.py` | `apply_licensing(page_or_context)`: hides car photos (neutral grey box, same footprint) and review text; injected at capture time only |
| `capture.py` | screenshots + `checks.json` |
| `figure2.py` | three-panel Figure 2 (PNG + PDF) from capture output |
| `record.py` | screencast: `raw.webm`, `timeline.json`, `captions.srt`, `carrec_demo.mp4` |
| `cards/` | `title.html`, `end.html`, `card.css` (recorded in the same browser) |

## Commands

    # 1. checks only (writes ./checks.json next to the scripts; exit 1 if an expectation fails)
    .venv/bin/python paper_demo/media/capture.py --check-only

    # 2. screenshots: per scene a full-viewport PNG (1440x900 @2x) and crop PNGs, plus checks.json
    .venv/bin/python paper_demo/media/capture.py --out-dir /tmp/pd_media_local --base-url https://carrec.onrender.com

    # 3. Figure 2 from those crops (also writes fig2.pdf)
    .venv/bin/python paper_demo/media/figure2.py --in-dir /tmp/pd_media_local --out /tmp/pd_media_local/fig2.png

    # 4. screencast (about 2:40; --pace scales the reading pauses)
    .venv/bin/python paper_demo/media/record.py --out-dir /tmp/pd_video_local --base-url https://carrec.onrender.com

## Outputs

- `checks.json`: per scene, what was found on the page (chip texts, banner text, cited text, sources, variant rows, link, data stamp) and pass/fail per expectation.
  The cited-explanation check (scene 5) is a **warning, not a failure** when `explanation_rag` is absent ("no cited text").
- `sN_<name>_viewport.png`: full viewport; `sN_<name>_<crop>.png`: crops of the scene's elements (union box + 12 px padding).
- `fig2.png` / `fig2.pdf`: panels (a) relaxation banner + chip, (b) Not verified, (c) Didn't use + Hinglish strip. All crops share one scale.
- `timeline.json`: start/end seconds of the cards and scenes from video start; `captions.srt` is built from it.
- `carrec_demo.mp4`: H.264, yuv420p, crf 20, 1920x1080, 25 fps, captions burned in (via the `overlay` filter, because this ffmpeg has neither `subtitles` nor `drawtext`).
  `raw.webm` is the unprocessed recording; `caption_N.png` are the overlay images.

## Licensing

Photos and review text are hidden by `licensing.css` (see the comments in it): `.car-photo img`, `.detail-photo img` become a grey box labelled "Photo hidden";
reviewer notes/quotes, owner notes/themes, caveat pills, the sources footer and the "Reviews" tab are removed. Cited sentences, numbered source rows (label, source, date), specs, prices and chips stay.
In the video, app pages are shown at CSS zoom 1.5 so text is readable at 1080p.
