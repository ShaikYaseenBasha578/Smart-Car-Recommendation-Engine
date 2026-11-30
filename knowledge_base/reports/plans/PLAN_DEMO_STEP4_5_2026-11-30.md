# Plan: demo paper, steps 4–5 (related work in full; screenshots and screencast), 30 Nov 2026

**Status: a proposal for the owner. Nothing is built.** This plan carries out steps 4 and 5 of `PLAN_DEMO_PAPER_2026-11-29.md`. They are bundled because they are independent and neither touches the app. Decisions H1–H6 are in §4.

**Rules:**
- No change to the app or its code.
- No KB access.
- No LLM calls from agents. The live site's own cited explanations use your key while the video is recorded; that is about 20 requests.
- Sonnet subagents write the scripts; Opus reviews them and runs them. A fresh Opus subagent reads the papers; Haiku is never used.
- Any design of the title card or captions loads the impeccable skill (your standing UI rule).

---

## Step 4: related work, read in full

**Why.** §5 of the parent plan rests on abstracts and search snippets only. Two papers may narrow the claimed contribution:
- **MACS** (2608.14068) discloses which constraints it loosened;
- **VERITYGATE** (2610.00833) is a checker very like ours.

So the novelty claim must come from the full texts.

**List (13):**
- **Systems and demos:** MACS; VERITYGATE; RecAI (2403.06465); CRSLab (2101.00939).
- **Relaxation and infeasibility:** AWARE-US (2601.02643); Jannach (AICOM 2009) on query relaxation; Felfernig and Schubert, the diagnosis paper with the car example; Varges (SIGdial 2006).
- **Benchmarks:** τ-Rec (2606.10156), PCN-Rec (2601.09771), MIRAGE-Bench (2507.21017), ShoppingComp (2511.22978).
- **Hinglish:** Flipkart code-mix query translation (2208.03713).

Plus **one targeted search** for 2024–2026 RecSys, CIKM, SIGIR and WWW demo papers on constraint handling, unknown values or grounded explanations. Each hit is read in full only if its abstract shows it is close.

**How:**
1. **Avoid duplicate reading.** The research paper's plan also has to read τ-Rec, AWARE-US, PCN-Rec and MIRAGE-Bench. I ask that session first. If it has already written notes, I reuse them, read them critically, and check one claim per paper myself.
2. **The reader.** A fresh Opus subagent reads each paper's full text: the arXiv HTML or PDF, or the ACL Anthology PDF. It answers fixed questions with page and section references:
   - (a) Does the system show the user, for each item, which requirement it breaks?
   - (b) Does it treat a missing value as unknown, distinct from false, and show that?
   - (c) Does it name a relaxation when nothing fits?
   - (d) Is it deployed or live, and on what data?
   - (e) Does it gate generated explanations against evidence, and how?
   - (f) Any code-mixed input?
   - (g) What did it evaluate, and how?

   Notes are written in its own words, with at most one quote of under 15 words per paper. It also records a BibTeX entry taken from the arXiv, ACL or ACM page, not written from memory.
3. **My check.** I spot-check MACS and VERITYGATE myself against their full texts, the two that decide the novelty claim.
4. **Decision point.** If any paper already combines per-item violation labels, unknown-as-unknown, and named relaxation in a live system, I stop and send you a 5-line note with a narrower framing before any drafting.

**Outputs on `paper/demo`:**
- `paper_demo/related/NOTES.md`: one section per paper, with the questions above, which version was read and the date;
- `paper_demo/related/refs.bib`;
- `paper_demo/related/DELTA.md`: the two-sentence novelty statement and a comparison table (paper × features (a)–(f)). The paper's §6 is built from this table.

**Effort:** about 2–3 hours of agent time.

---

## Step 5: screenshots and screencast

**What gets pinned:**
- **The tag.** `demo-v1` goes on `main` 59a5cdf, the commit Render deployed after PR #64. That PR changed only the eval runner, so the app code equals the 9b1b8c0 measured in steps 1–3 [VERIFIED: PR #64 touched `eval/` and `tests/` only]. It is a lightweight tag, pushed, never forced, as E6 approved.
- **The record.** `data_as_of`, the commit, and the `RAG_EXPLAIN` settings go into the media manifest.

**Tools:**
- **Playwright** (Python), installed with pip into the `paper-demo` virtual environment only. It uses the Chromium already cached on this machine, so nothing new is downloaded for the browser, and the PyPI package is the only install.
- **ffmpeg**, already installed at `/opt/homebrew/bin/ffmpeg`, converts the video and burns in the captions.
- The scripts go in `paper_demo/media/`.

### 5a. Queries, fixed and re-checked before recording
| Scene | Query | Must show (checked on the live site just before recording) |
|---|---|---|
| Hinglish | "sunroof wali SUV 12 lakh ke andar" | the understood-requirements strip; 8 cards with cited text |
| Relaxation | "7 seater diesel automatic under 8 lakh" | the "no cars match … any fuel type" banner; the violation chip; template text |
| Not verified | one "nothing known fits" query from steps 1–2 (e.g. "sunroof hatchback under 5 lakh") | "Not verified" chips; the "data is blank" message |
| Didn't use | "sunroof wali SUV 12 lakh ke andar convertible" | the "Didn't use: convertible" chip |
| Cited explanation | the Hinglish query's top card, expanded | the cited sentences with fact labels; the source on a fact |
| Car page | that card's car page | the variant table; a source link; `data_as_of` |

If a query no longer shows what its scene needs, for example because the catalogue changed, the script stops and reports. Queries are not swapped silently.

### 5b. Screenshots (for the paper's Figure 2 and the README)
- **Format:** desktop 1440×900, light theme, device pixel ratio 2, PNG. Mobile 375×812 only if a panel needs it.
- **Figure 2:** a composite of three panels, (a) relaxation with its chip, (b) "Not verified", and (c) "Didn't use" plus Hinglish. It is assembled with Pillow, with an exact crop per panel.

### 5c. Screencast, 2:30–3:00
- **Recording:** Playwright's built-in video recording at 1920×1080, driving the live site.
- **Order:** the site is warmed first, so the cold start is not in the video; the paper states the cold start instead. The scenes follow the parent plan's §4.2 order.
- **Pacing:** typed queries at a readable speed, with scrolls and pauses timed per scene.
- **Captions:** burnt in by ffmpeg from a subtitle file. There is no voiceover, so none of your time is needed.
- **Title and end cards:** simple local HTML pages, styled with the impeccable skill loaded. The end card shows the URL, the code URL and "not affiliated with any manufacturer".
- **Output:** `carrec_demo_v1.mp4` (H.264), plus the subtitle file. You upload it, unlisted (E7).

### 5d. Licensing at capture time (no app change)
- **Car photos:** the live site shows brochure photos, which are not licensed for reuse. During capture only, a stylesheet injected by the script hides them and shows a plain body-type silhouette. The site's own silhouette class is used where it exists; otherwise a neutral grey box.
- **Review text:** expert quotes and owner-theme lines are hidden the same way.
- The paper and the video caption say "photos and review text hidden for licensing". The live site is unchanged.
- **This is not a UI change:** nothing is committed to the app, and nothing reaches `main`.

**Outputs:**
- On `paper/demo`: `paper_demo/media/` holding the scripts, the PNG screenshots, the Figure 2 composite, the subtitle file, and `MEDIA_MANIFEST.md` with the commit, the tag, `data_as_of`, the queries, the capture time and the SHA-256 of each file.
- **The MP4 is not committed;** it is too large for git. It goes to `~/carrec_saved/demo_paper/` for you to upload.

**Effort:** about 3–4 hours of agent time, including re-takes.

**Owner time:** watch the video once, then upload it.

---

## 4. Decisions for the owner
| # | Decision | Recommendation |
|---|---|---|
| H1 | Approve steps 4–5 as above | yes |
| H2 | Tag `demo-v1` on 59a5cdf (E6) | yes |
| H3 | Hide car photos and review text in every paper figure **and the video**, by a capture-time stylesheet; the live site is unchanged | yes (E9, and the video is public) |
| H4 | Record from the live site (authentic, uses your Gemini key for about 20 requests) rather than a local server | yes, live |
| H5 | Captions only, no voiceover | yes |
| H6 | If a paper turns out to cover the same combination, I stop and send a short re-framing note before the draft | yes |

**Next after this:** step 6, a plan for the draft (LaTeX sigconf, Figure 1 diagram, a blind Opus "demo-track reviewer" read).
