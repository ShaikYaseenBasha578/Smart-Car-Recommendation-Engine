# Plan: demo paper, step 6 (the draft), 2 Dec 2026

**Status: a proposal for the owner. Nothing is built.** This is step 6 of `PLAN_DEMO_PAPER_2026-11-29.md`: a 4-page draft ready for arXiv, plus a blind reviewer read. Posting it is step 7 and is yours. Decisions J1–J8 are in §5.

**Inputs, all on `paper/demo`:**
- `paper_demo/results/STEP1_2_RESULTS.md` and `STEP3_RESULTS.md` (every number);
- `paper_demo/related/` (NOTES, DELTA, refs.bib);
- `paper_demo/media/fig2.pdf`;
- the screencast https://youtu.be/5TtCZUljiKE;
- the live site, tag `demo-v1`.

**Rules:**
- No app change, no KB access, no API calls.
- Opus writes the prose, because the writing is the design work here. Sonnet writes the build scaffolding (LaTeX template, the numbers script, the Figure 1 TikZ code). Opus reviews it and builds the PDF.
- A fresh Opus subagent does the blind review; Haiku is never used.

---

## 1. Format and toolchain
- **Format:** ACM `acmart`, `sigconf`, two columns. That is CIKM's demo format (4 pages including appendices, plus references and a GenAI disclosure section [VERIFIED, CIKM 2026 call]), and it also suits arXiv. A RecSys 2-page cut comes later (E8).
- **No TeX installation exists on this Mac** [VERIFIED: no pdflatex, latexmk, tectonic, xelatex or lualatex].
- **Proposal (J1): install Tectonic** with `brew install tectonic`. It is a single self-contained TeX engine. On first build it fetches the packages it needs (acmart and its fonts, tens of MB) from its own bundle server, and it needs no system-wide TeX distribution.
- **The alternative is Overleaf.** I would give you a zip to upload and compile, which costs you time on every build. Not recommended.

## 2. Every number from the files, never typed by hand
- **`paper_demo/paper/make_numbers.py`** reads the result files (`demo_v1_*.json`, `recheck.json`, `relax_stats.json`, `slices.json`, `live_check.json`, `rag_eval_summary.json`, `rag_blind_score.json`) and writes `numbers.tex`. That file defines one macro per figure, e.g. `\NmainVerified` = 182 and `\RagPassedSupported` = 99.
- **The prose uses only these macros** for numbers, plus the catalogue facts from `catalogue_meta.json` (1,556 variants, 101 models, 12 brands, export date).
- **A test** re-derives each macro from the JSON and fails on any mismatch. A grep check also fails the build if a digit sequence appears in the body text outside the allow-list: years, section numbers, the version tag, and quoted query text such as "12 lakh".

## 3. The draft (4 pages + references)
**Title (J2):** *CarRec: A Car Recommender That Says What It Could Not Do*. Your alternative is *CarRec: A Car Recommender That Never Hides What It Relaxed*.

**Abstract** (about 150 words; arXiv allows more than the plan's 100):
- the problem;
- the system;
- the four behaviours: relaxation with per-car violation chips, "Not verified", "Didn't use", checker-gated cited explanations;
- Hinglish;
- three headline numbers: 0 filter errors on 329 labelled queries; 20/20 relaxed answers truthfully labelled; 99/100 checker-passed sentences judged supported;
- the live URL and the video.

**Sections**, with the page budget from the parent plan, adjusted to the results:

**§1 Introduction (0.5 p)**
- The failure: recommenders that quietly bend hard requirements, or treat missing data as "no".
- The contribution is the **combination** (DELTA.md wording rule). Per-item mismatch explanation (McSherry 2003) and named relaxation (Varges 2006; Jannach 2009; MACS) are cited as the line CarRec builds on, never claimed as new.

**§2 System (0.75 p)**
- Figure 1, the pipeline in TikZ: query → rule parser (Hinglish) → tri-state filter → relaxation → scoring and diversity → template explanation / checked LLM text → card chips.
- The provenance KB in one paragraph, cited as the source of `unverified_fields`.

**§3 What the user sees (0.75 p)**
- Figure 2 (built in step 5).
- Three scenarios a reader can try on the live link, with exact queries.

**§4 Under the hood (0.75 p)**
- The relaxation cost order (a compact table) and the search.
- Violation amounts.
- The tri-state rules.
- The checker's rule families.
- The optional LLM parser that must quote spans.

**§5 Evaluation (0.75 p)**
- Table 1: main / held-out, from step 1.
- Relaxation statistics vs the budget-only fallback.
- The Hinglish slice.
- Latency, live and offline being identical, and the cited-explanation results with the blind read.
- **Limitations, plainly:**
  - parse errors propagate (3 Hinglish cases);
  - relaxed answers get cited text only 55% of the time;
  - car-level blocking;
  - the one passed-but-unsupported fit claim;
  - the query sets were written by the author;
  - no user study;
  - 12 brands;
  - mileage coverage;
  - the cold start.

**§6 Related systems and conclusion (0.5 p)**
- A short comparison drawn from DELTA.md.
- Availability: URL, video, code (MIT), tag `demo-v1`.
- The companion study (J6).

**After the conclusion:**
- **GenAI usage disclosure** (J5);
- references, from `paper_demo/related/refs.bib` plus a few system citations (acmart, Gemini) taken from their sources.

**Figures and tables:** Figure 1 (TikZ, drawn from the code paths), Figure 2 (existing PDF), Table 1 (from macros), and a small relaxation-order table. No car photos, and no review text.

## 4. Checks before you see it
1. **Build:** two Tectonic builds give the same page count. The body must fit in 4 pages, references and disclosure excluded; this is checked by reading the PDF page where references start.
2. **Numbers test:** passes. Digit grep: clean.
3. **Claim audit** by a fresh Opus subagent. It gets the PDF text, the results files and the app code paths, never my notes. For every factual sentence about CarRec or another paper, it marks one of: supported (with file:line or results key), unsupported, or wrong. Anything not marked supported is fixed or cut.
4. **Blind demo-track review** by another fresh Opus subagent. It gets the PDF and the CIKM demo rubric, and nothing else: no plans and no repo. It writes a CIKM-style review: score, strengths, weaknesses, questions. I revise once, then report the review and the changes to you.
5. **Licensing pass:** no review sentences or car photos in any figure, and the data statement as decided (J4).

**Output on `paper/demo`, in `paper_demo/paper/`:**
- `main.tex`, `numbers.tex`, `make_numbers.py` and its test, `refs.bib`, `fig1.tex`, `fig2.pdf`;
- the built `carrec_demo_paper.pdf`;
- `arxiv_submission.zip` (sources only, as arXiv wants);
- `REVIEW_NOTES.md` (both audits and what changed).

**Effort:** about a day of agent time.

**Owner time:** the decisions below, then reading the PDF (about 20 minutes).

## 5. Decisions for the owner
| # | Decision | Recommendation |
|---|---|---|
| J1 | Install Tectonic with Homebrew (a TeX engine; fetches the acmart packages on first build) | yes |
| J2 | Title | "CarRec: A Car Recommender That Says What It Could Not Do" (it covers relaxation, "Not verified" and "Didn't use"); yours is fine too |
| J3 | Author line: your name as on your applications, affiliation "Independent researcher", city and country. Contact email: **you choose** (the paper is public; I won't put any email in without your say) | your name, "Independent researcher", and an email you pick, or none |
| J4 | **Data statement.** The public repo already holds `data/assessments.csv` (Autocar India scores and short quotes) and `data/owner_ratings.csv` (CarWale ratings), which the app's ranking reads. E9 said release only the spec and brochure layers. The paper links the repo, so it should be honest about this | the paper says the code is MIT; the catalogue's spec and brochure layer is released; the review files are third-party content, included as short attributed excerpts and scores for the app's non-commercial use, are not part of the released dataset, and the paper does not redistribute them. No change to the repo now; removing them would break the ranking and needs its own plan |
| J5 | GenAI disclosure (CIKM requires a section; arXiv expects honesty) | state plainly that Claude (Anthropic) was used for code, evaluation scripts and drafting under the author's direction; that Gemini generates the app's optional explanations and wrote nothing in the paper; and that the author reviewed every claim |
| J6 | Companion research paper | cite it as "a companion study (in preparation)" with no numbers; switch to its arXiv ID in a v2 |
| J7 | arXiv category | cs.IR primary, cs.HC cross-list; licence CC BY 4.0 |
| J8 | The arXiv endorsement (first-time cs submitter) is your step: request it from arXiv while the draft is written. The research plan has the same item, so do it once | start it now |

**Next after this:** step 7, posting to arXiv. You submit it under your account; I prepare everything else.
