# Plan: demo paper, the reviewer's top request (a comparison table), 7 Dec 2026

**Status:** approved by the owner on 7 Dec 2026 ("go ahead with the portal comparison now"), K1–K6 as recommended. The owner also asked the research session for its full-run date.

**The request:** the blind CIKM review (`paper_demo/paper/BLIND_REVIEW.md` §7 #1, weakness W1) asks for "one small comparison table". It would run 1–2 LLM assistants, a portal filter, or both, on the "nothing fits" and relaxation queries. For each, it reports:
- silent violations;
- unknowns treated as "no" or as "yes";
- dropped terms.

The review's §7 #5 also asks for a one-line ablation, for example "without tri-state filtering, X of 26 'nothing fits' queries would return no cars". This plan answers both with a single table.

## 1. The main constraint: no overlap with the research paper
**[VERIFIED: memory `paper-v1-plan`, plan f380c3c]** The research paper (`paper/v1`) already measures what LLM assistants say against the catalogue:
- free-text replies plus a structured self-report;
- four free subjects: Gemini 3.1 Flash-Lite, GLM 5.3 Flash, Mistral Large 4 and MiniMax M3.1 Flash;
- CarRec's filter as the rule baseline.

The owner's rule is that the two papers never report each other's numbers.

**What this means:**
- If the demo paper ran its own LLM comparison, it would publish a small, weaker version of the research paper's main result, possibly first.
- So this plan leaves the LLM comparison to the research paper. The demo paper cites it as the companion study, and after it is on arXiv, by its ID.
- The demo paper gets the other comparison the reviewer named: **a portal-style faceted filter**, plus ablations of CarRec itself.

That needs no API calls and no Gemini quota. It is deterministic and needs no hand-labelling. (K1)

## 2. The systems in the table
All systems run on the same catalogue export (the frozen step-1 data, tag `demo-v1`) and the same queries.

| Row | System | How it behaves |
|---|---|---|
| P1 | **Faceted filter, missing = no** | It ANDs every requirement a portal can express as a facet. A car with a blank field is hidden. There is no relaxation: "nothing fits" gives an empty page. This is how portal filters usually behave. |
| P2 | **Faceted filter, missing = shown** | The same, except a car with a blank field is shown as if it matched (the other common choice). |
| P3 | **Budget-only fallback** | The baseline already in the paper (44 and 33 models), kept for continuity. |
| A1 | CarRec without tri-state | Blanks count as "no". This is the reviewer's ablation. |
| A2 | CarRec without violation chips | It relaxes as now, but shows no per-car "Not met" labels, so every relaxed car is a silent violation. |
| A3 | CarRec without "Didn't use" | Unfilterable terms are dropped silently. |
| C | **CarRec as deployed** | The numbers already in the paper. |

**The facet list (K2):** the facets a real portal offers, read once from CarWale's public new-car search page. CarWale's terms are silent, and it is already an allowed source (memory `source-terms-decisions`). This is one read of the filter menu, no car data, recorded with its date in `paper_demo/compare/FACETS.md`.
- A requirement with no facet (e.g. "convertible", "ventilated seats", if absent) counts as a **dropped term** for P1 and P2.
- The paper says plainly that P1 and P2 are *simulations of a facet-based filter on our catalogue*, not measurements of CarWale's site.

**Requirements (K3):**
- P1, P2, P3 and A1–A3 receive the **gold labels** (`expect` in `eval/queries.jsonl` and `eval/heldout_queries.jsonl`), as if a user had set every facet perfectly. That favours the baselines.
- CarRec's row C uses its own parse, as deployed, so the parse errors already disclosed stay in.

## 3. Metrics (one column each; per query set, main 209 and held-out 120, with the 26 "nothing fits" and 20 relaxed queries broken out)
1. **Empty answers** on queries where a relaxed answer exists, and **false empties** on satisfiable queries.
2. **Silent violations:** cars shown that break a stated requirement with no label saying so. This is checked against catalogue values; no judgement is needed.
3. **Unknowns hidden:** cars with a blank field that a "missing = no" rule hides. Also, queries whose only candidates were hidden this way.
4. **Unknowns shown as met:** cars with a blank field shown with no "Not verified" mark.
5. **Dropped terms:** requirements in the gold label that the system silently ignores.

Every count comes from code that checks the system's output against the catalogue and the gold labels. There is no LLM judge and no human labelling, so this table does not inherit the self-referential-judge criticism. (W2 itself stays a limitation.)

## 4. Build (Sonnet writes the code; Opus designs, reviews and runs it)
1. `paper_demo/compare/run_compare.py`. It reuses the engine's own filter and relaxation code, with flags for A1–A3, plus a small facet filter for P1 and P2. Output: `paper_demo/results/compare.json`, with per-query rows and totals.
2. **Tests:** fixed tiny catalogues where each metric has a known answer. Also, the C row must equal the numbers already in `demo_v1_*.json` (a consistency check).
3. **Determinism:** two runs give an identical SHA-1.
4. **Blind check of the counting code:** a fresh Opus subagent that never sees the code recounts 20 sampled queries by hand from the catalogue rows. It must agree on every count; otherwise the code is fixed and the check rerun.
5. **Paper:**
   - Table 3: rows P1, P2, A1, A2, A3 and C, about 6 lines, with macros from `compare.json` via `make_numbers.py`.
   - Two to three sentences in §5.
   - §1's novelty sentence now points to the ablation.
   - The digit check and number tests pass.
6. **Page budget (K4):** the body is already a full 4 pages. The table plus text need about 12 lines, found by tightening §4 (Under the hood) and the §3 scenario text. The relaxation-cost table stays.
7. **Re-review (K5):** a fresh blind Opus reviewer with the same rubric and only the PDF. I report the old and new scores, and the claim audit covers the new sentences.

**Outputs, on `paper/demo`:**
- `paper_demo/compare/` (script, tests, `FACETS.md`);
- `paper_demo/results/compare.json`;
- the rebuilt PDF and `arxiv_submission.zip`;
- an update to `REVIEW_NOTES.md`.

**Effort:** about half a day of agent time. No API cost, and no KB access (the catalogue export only).

**Owner time:** the decisions below, about 5 minutes.

## 5. What this does not fix
- **W1, LLM assistants:** answered only by citing the companion study (K1).
- **W2:** the query sets are still written by the author, and the human check is still deferred.
- **W4:** live explanations are still off until the Render region moves (the owner left this for now, 5 Dec).

The table addresses the comparison and the ablation the reviewer asked for. It doesn't guarantee a higher score.

## 6. Decisions for the owner
| # | Decision | Recommendation |
|---|---|---|
| K1 | Scope: portal-style filter + ablations; LLM assistants left to the research paper. The alternative is a small LLM run here, which overlaps the research paper and would need that session's agreement and Gemini quota | portal + ablations only |
| K2 | Facet list from one read of CarWale's public search filter menu (no car data), dated in `FACETS.md`. The alternative is a generic facet list defined by us, which is weaker, because a reviewer can call it invented | read CarWale's menu once |
| K3 | Baselines get the gold requirements; CarRec uses its own parse | yes |
| K4 | Make room by tightening §3 and §4 text, not by dropping the relaxation-cost table | yes |
| K5 | One fresh blind re-review after the change | yes |
| K6 | Do this before the arXiv v1 submission rather than in a v2 | before v1. It is about half a day, and v1 is what admissions readers see |

**Next after approval:** build steps 1–7, then a short report with the table and the re-review score. Then the arXiv submission (step 7 of the main plan) as before.

## 7. Facet read (K2), 7 Dec 2026
- **What was read:** CarWale's `robots.txt` (it does not disallow `/new-cars/`), then `/new-cars/` (HTTP 200). Only the filter menu was read, no car data.
- **Facets listed:**
  - Budget: buckets from "Under 5 Lakh" to "Under 30 Lakh", plus Luxury;
  - Body Type: 11 values;
  - Fuel: Petrol, Diesel, CNG, Electric, Hybrid;
  - Transmission: Automatic, Manual;
  - Seating: 5, 6, 7 or 8 seats.

  Brands appear as a separate list. **There is no Features facet on the static page.** A JavaScript panel may offer more; that was not checked.
- **How the build uses this:**
  - P1 and P2 filter on **every** gold requirement, as if each one were a facet. That is the most generous reading.
  - The "dropped terms" column counts gold requirements outside the listed set (budget, body, fuel, transmission, seats, brand): terms a user of the listed menu could not set.
