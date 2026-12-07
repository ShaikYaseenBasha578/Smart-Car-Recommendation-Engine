# Draft review notes (step 6), 2 Dec 2026

## 1. Blind claim audit (`CLAIM_AUDIT.md`)
**Auditor:** a fresh Opus subagent. It read the paper, the result files, the app code and the cited papers' primary sources, but not our notes or plans.

**Result:** 104 claims checked. 77 supported, 16 overstated, 7 unsupported, 4 wrong. Every macro value matched its source key, so the problems were all in wording.

**Fixed in 7da7287 (all 27):**
- **Wrong:**
  - the car page has no per-variant source link;
  - "pickup" can be filtered;
  - "petrol bachana hai" was read as petrol **or hybrid**;
  - the frozen run was of the engine code, not "the code tagged demo-v1".
- **Overstated:**
  - amounts are shown only for numeric misses;
  - the "similar to" chip is not checked per car;
  - "Didn't use" uses a fixed list, at most four terms;
  - cited facts include ratings and review notes;
  - not-applicable blanks are not marked unverified;
  - "far" is shown only past three relaxed constraints;
  - the checker is pattern-based, so it narrows but cannot prove;
  - the live latency was measured before the explanations were switched on;
  - the cold-start wording;
  - what the reader saw;
  - no causal claim for the 54.4%;
  - the cost table is hand-copied.
- **Unsupported:**
  - citations added for silent loosening (MACS, MIRAGE-Bench);
  - the query sets are now described as written with an AI assistant, and their labels as corrected after the first runs;
  - the h-084 parse error added to the limitations;
  - the licensing sentence reworded.

## 2. Blind CIKM demo-track review (`BLIND_REVIEW.md`)
**Reviewer:** a fresh Opus subagent that saw the PDF and the public links only.

**Score:** weak accept, leaning borderline (confidence 4/5).

**Fixed in this revision (the one planned round):**
- Table 2 now partitions the queries: it has a "no cars" row (5 / 4) and a note on the relaxed answer to a satisfiable query. Jaccard@5 is defined.
- Audience and booth plan paragraph added (§1).
- "Blind LLM reader" in the abstract; the reader's model family is disclosed in §5.
- The novelty sentence is narrowed to *showing the user* which requirements are unknown.
- The live-versus-offline check is dated "before the LLM explanations were switched on".
- Limitations state that there is no comparison with LLM assistants or portals here.
- The `demo-v1` sentence is clarified.
- Bibliography: build notes removed from the McSherry entries; ShoppingComp year set to 2025 (arXiv 2511.22978).

**Not done here (larger than one revision; for the venue version):**
1. **A comparison with LLM assistants or car portals on the same queries.** The research paper measures this; the demo paper cites it as companion work. A small "portal filter" comparison could be added later.
2. **A human check of the parse labels and of the 100 judged sentences.** This was deferred with the owner's agreement (no hand-labelling now). The paper discloses that the reader is an LLM.
3. **An ablation showing what the combination adds.** None was done.
4. **Car names in Figure 2.** The crops are kept as they are.

## 3. Found during the review: live cited explanations are failing (2 Dec)
- **What the reviewer saw:** no cited text on the live site.
- **What I checked:** each live call ends in fallback `http_error` within about 0.4 s. That is a non-429 HTTP error from the provider: 4 queries, 2 of them a minute apart.
- **What still works:** the cards fall back to template text as designed, so nothing false is shown.
- **The key itself is fine:** the same key and model answered HTTP 200 from the owner's machine at the same time.
- **Likely cause:** the `GEMINI_API_KEY` value stored in Render; this is unconfirmed, because we can't see Render's request.
- **Action for the owner:** re-enter the key in Render, with no quotes or spaces, and redeploy. I will re-check live afterwards.
- **Effect on the paper:** it describes the explanations as the deployed system's optional feature. The demo scenes in the video and Figure 2 were captured on 30 Nov, while they worked.

## 4. Build
- 5 pages: the body ends on page 4; references and the GenAI disclosure follow.
- Digit check: ok. Number tests: pass.
- `arxiv_submission.zip` holds main.tex, numbers.tex, fig1.tex, fig2.pdf, refs.bib and main.bbl.

## 5. Revision 2 (7 Dec): portal comparison and ablations (the review's top request)
Plan: `PLAN_DEMO_COMPARISON_2026-12-07.md` (kb/kbpipe ad23a34). The owner approved it with K1–K6 as recommended.

**What was added**
- **Table 3:** three simulated portal filters and two CarRec ablations, run on the gold requirements of the 301 constrained queries.
- **Where it comes from:**
  - `paper_demo/compare/run_compare.py` writes `results/compare.json`, SHA-1 `cba30e4e…`. Two runs were byte-identical.
  - The tests are in `test_compare.py` (10).
  - The facet list is recorded in `paper_demo/compare/FACETS.md`.
- **Text changes:**
  - one paragraph in §5;
  - §1 now points to the comparison;
  - the Limitations line was updated.

**Checks**
- **Blind recount:** a fresh Opus subagent that never saw the code recounted 20 stratified queries × 3 portal systems × 3 counts. All 180 values match (`paper_demo/compare/BLIND_RECOUNT.md`).
- **Claim audit:** a fresh Opus subagent compared 59 macros with their JSON keys. All match.
- **Wording fixes from the audit (6):**
  - §1 names the two parts that are ablated;
  - "parse errors play no part" is limited to the table, and *Didn't use* is measured by the parser over all 329 raw queries;
  - the "unneeded relaxations" are reworded, because 7 of the 8 are on queries labelled "nothing fits";
  - "static filter menu", plus "we also allow a model";
  - the caption says CarRec's zeros check its own labels;
  - "hides models that CarRec shows as not verified" became "hides models that CarRec shows", because the code checks only that CarRec shows them.
- **Code review (mine):** the silent-relaxation ablation also drops the banner. The not-applicable blanks and the model facet were fixed before the audit.
- **Space:** the body still ends on page 4. One related-work sentence was cut (RecAI and CRSLab), so the bibliography now has 11 entries.

**Blind re-review** (`BLIND_REVIEW_2.md`, a fresh Opus reviewer that saw only the PDF and the public links): **weak accept, confidence 4/5.** The first review said "weak accept, leaning borderline".
- Comparison with existing systems is still "Partly": simulated on our catalogue, and no real LLM assistant. LLM assistants are left to the companion study (owner decision K1).
- **Its top weakness is new:** the live cited explanations fail. The `/predict` response shows "400 FAILED_PRECONDITION: User location is not supported". The cause is the Render region; the owner deferred the fix on 5 Dec. The reviewer also notes that the failure is invisible to users.
- **Other points:**
  - the query sets are self-written;
  - the judge comes from the same model family;
  - no user study;
  - how Not-verified cars are ranked;
  - the cold start (about 50 s for the reviewer);
  - repo inconsistencies: the README says 181 verified where the paper has 182, an export date of 21 Nov where the paper has 22 Nov, the set is called "Held-out", and the repo description mentions used cars.
