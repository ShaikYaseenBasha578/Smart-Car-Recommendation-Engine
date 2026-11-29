# Plan: demo paper on the CarRec app (29 Nov 2026)

**Status: a proposal for the owner. Nothing in it is built.** No app change, no paper draft, no API call and no KB write was made to write it. The owner approves it, or parts of it, before any work starts. Decisions **E1–E9** are in §8.

**Relation to the research paper.** `PLAN_PAPER_V1_2026-11-29.md` (rev 2, f380c3c) is a benchmark of LLM recommenders, with the "knowing vs telling" gap as its headline. It uses the app's `filter_v2` + `relax.py` only as a rule baseline. This demo paper is about **the app as a system**: what a buyer sees and why it can be trusted. It reports no LLM-behaviour results. It cites the research paper for those and never repeats its numbers or its method. The two papers share no table.

Inputs read for this plan (all read-only):
- app code at `origin/main` 9b1b8c0 (PR #63), exported to a scratch folder: `services/recsys/{api,relax,explain,rag_explain,facts,ignored,evidence,llm_parse}.py`, `services/filter_v2.py`, `eval/README.md`, `eval/run_eval.py`, `README.md`, `docs/API_AND_DEPLOY.md`. Note: the `~/carrec_worktrees/recsys-v3` checkout is on `feat/new-model-images` (d42fb44), 34 files behind `main`, so `main` was read instead.
- `eval/results/final_v3_{main,heldout}.json` (saved 16 Nov) and `audit_fix_v3_{main,heldout}.json` (saved 17 Nov, the latest saved runs).
- `PLAN_PAPER_V1_2026-11-29.md`, `PAPER_REVIEW_2026-11-29.md`, the repo-root `CLAUDE.md`.
- the live site https://carrec.onrender.com/ (3 public queries on 29 Nov, as any visitor would send them);
- the RecSys 2026 and CIKM 2026 demo calls (read in the browser), plus web-search results for related work (§5).

Production KB: not opened.

**Update (same day): the owner's extra context.** It came through the research-paper session, which now keeps the research paper only.
- **Ownership.** This demo-paper session owns the demo paper end to end: the plan now, then the build once the owner approves it.
- **Coding rule.** Sonnet subagents write all code (eval scripts, figure and screencast scripts, LaTeX). Opus designs, reviews code quality and runs the tests and eval itself; a subagent's report is never taken as proof. Haiku never verifies.
- **Owner's draft title and abstract** ("CarRec: A Car Recommender That Never Hides What It Relaxed"):
  - It is weighed against the eval results in §1. Its title is kept as the main alternative.
  - Its abstract's "explanations pass a checker before they are shown" is true in the code but off on the live site, so the abstract says "cite the facts they rest on" unless E4 turns the checker on.
- **Branches.**
  - The demo paper's sources go on its own branch, `paper/demo`, in the app repository (§6.1), in a new worktree `~/carrec_worktrees/paper-demo`.
  - `paper/v1` and `~/carrec_worktrees/paper-v1` belong to the research paper and are never touched.
  - Plans go on `kb/kbpipe`, committing only this file and retrying on `index.lock`.
- **No shared numbers.** The research paper's rule baseline runs on a catalogue exported from its new frozen v1 KB snapshot. This paper reports the live app on its live catalogue (`data_as_of` recorded). Neither reports the other's numbers as its own. The research paper is cited as companion work, and so are any of its numbers this paper mentions (§0, §5).

Evidence tags: **[VERIFIED]** = checked in this session (file + key, or page read). **[REPORTED-ONLY]** = stated somewhere else, not re-checked. **[CONTRADICTED]** = a source says otherwise.

---

## 0. Summary

1. **The paper:** a 4-page system demo, "CarRec". It is a natural-language new-car recommender for India that **never quietly bends a requirement**. Every car it shows either meets each parsed hard requirement, or carries a named chip saying which one it breaks and by how much, or a "Not verified" chip saying the data is missing.
2. **Evidence:** existing offline eval (no LLM, no network), re-run once on the deployed commit and frozen. Plus two cheap new measurements: relaxation statistics and live latency. A checker-gated explanation run is optional (free tier, unattended).
3. **No user study for arXiv v1.** A small one is an optional later upgrade.
4. **Artefacts:**
   - the existing Render URL;
   - a silent, captioned 3-minute screencast recorded by an agent, with no owner time;
   - screenshots at a pinned commit.

   No UI change is planned. If one turns out to be needed, it gets its own plan and PR screenshots (P14).
5. **Order:** arXiv first in the 4-page CIKM format (sigconf). Then the CIKM 2027 demo track, or a 2-page cut for RecSys 2027 demos. Both require in-person presentation, which is an owner decision (E8).
6. **Owner time:** about 4 approvals. One possible dashboard task (a Render env var and key) if the cited explanations are to be live.

---

## 1. Title and abstract

**Title (proposed):** *CarRec: A Constraint-Faithful Car Recommender That Says What It Could Not Do*

Alternatives:
- the owner's *CarRec: A Car Recommender That Never Hides What It Relaxed*. It is shorter and catchier, but it covers relaxation only, not the "Not verified" and "Didn't use" disclosures. It is equally good if the owner prefers it (E1).
- *Never Silently Wrong: A Provenance-Aware Recommender for Buying a New Car in India*.

**Abstract (100 words):**
> Shoppers state hard requirements ("diesel automatic, 7 seats, under 8 lakh"), but recommenders and LLM assistants often return cars that break them without saying so. We demonstrate CarRec, a live recommender over 1,556 new-car variants on sale in India. It parses English and Hinglish queries into hard constraints. It never shows a car that silently breaks one. When nothing fits, it finds the cheapest named relaxation and labels each car with exactly what it breaks. Missing data is shown as "Not verified", never as a yes or no. Explanations cite the facts they rest on. An offline evaluation on 329 labelled queries finds zero unlabelled relaxations.

(The last sentence is final only after step 1 re-runs the eval on the deployed commit. Its wording follows the re-run numbers, see §3.1.)

### What is new as a system (the claimed contribution)
1. **Tri-state constraint matching, carried to the screen.** Each hard requirement on each car is in one of three states: meets, known to break (removed), or unknown (kept, labelled "Not verified: X"). "Not mentioned" is never read as "no" (`filter_v2.py` docstring [VERIFIED]). Most recommender demos treat missing as false or simply drop the car.
2. **Never-silent relaxation with per-car violation chips.** `relax.py` holds a fixed cost order of willingness:
   - budget +5/10/20%;
   - a feature dropped;
   - gearbox type widened to its family;
   - body; fuel; make;
   - seats last.

   It searches every single relaxation and every pair, then falls back to cumulative. It returns the cheapest relaxation that gives results, prefers one that returns at least `MIN_MODELS_FOR_RELAXATION` models, and flags `far` relaxations. `violations_for` names exactly what each shown car breaks, with amounts ("₹40,000 over budget"). [VERIFIED: `services/recsys/relax.py`]
3. **"Didn't use" honesty.** Words the parser could not act on ("convertible", colour, AWD) come back as `ignored_terms` and are shown to the buyer, so an unsupported wish is never dropped quietly. [VERIFIED: `services/recsys/ignored.py`; the live site returned `ignored_terms: ["convertible"]` for "sunroof wali SUV 12 lakh ke andar convertible"]
4. **Provenance from a curated KB.** The catalogue is exported from a provenance-tracked KB with quarantine. A quarantined or NULL cell becomes `unverified_fields`, and the UI shows it as not verified. Each response carries `data_as_of` with the KB phase. [VERIFIED: `scripts/export_catalogue_from_kb.py:105,329` on main; the live response `data_as_of = {exported: 2026-11-22, kb_phase: kbpipe-ev_range_windsor_brochure_2026-11-22-review}`]
5. **Checker-gated cited explanations (optional LLM layer).** The LLM writes 1–3 sentences per car, each citing fact ids. A deterministic checker covers shape, citations, numbers, names, safety wording, comparatives, features and absence claims. A car whose text fails keeps the template explanation, so the LLM can never add an uncited number or a rival model's name. [VERIFIED: `rag_explain.py` docstring.] **Off on the live site today** [VERIFIED: no `explanation_rag` on any of 9 live cards; `llm.reason = "off"`].
6. **LLM-optional parsing with quoted spans.** The rule parser (English plus Hinglish) is the default. An optional LLM may add a hard constraint only if it quotes the query words that state it, and any failure falls back to the rules. [VERIFIED: `llm_parse.py` docstring]

**What a demo reviewer will look for (RecSys and CIKM rubrics, §7):**
- a working live link;
- a video;
- a clear audience: Indian car buyers, and recommender researchers who build constraint-heavy domains;
- what is new compared with existing systems;
- what the visitor experiences;
- the technical challenges.

The pitch is **trustworthy failure behaviour**, not ranking accuracy.

### What it must not claim
- **Not "never violates a requirement".** The guarantee is relative to the **parsed** intent. On the held-out set, two queries returned violating cars because the parser misread the query, not because the filter failed:
  - h-030 "12 lakh ke aaspaas" was read as a maximum of 12 lakh;
  - h-035 "petrol bachana hai" ("want to save petrol") was read as fuel = petrol OR hybrid.

  [VERIFIED: `audit_fix_v3_heldout.json` records, label vs intent.] The paper says this plainly and reports parse accuracy separately.
- **No claim that the ranking is better than any other system.** There is no comparison, and shortlist agreement exists for the main set only (§3.1).
- **No LLM-behaviour finding.** That belongs to the research paper.

---

## 2. Outline and page budget (4 pages, ACM sigconf, plus references)

| § | Content | Budget |
|---|---|---|
| 1 Introduction | The buyer's problem: hard requirements, Hinglish, sparse spec data. The failure mode: silent violation by LLM assistants and filter UIs (cite the research paper for the measured rate). Contributions as bullets. | 0.5 p |
| 2 System overview | **Figure 1:** the pipeline, query → parse (rules, optional LLM) → tri-state filter → relax → score and diversify → explain (template, optional checked RAG) → UI chips. The KB and export in one paragraph, with a pointer to the provenance policy (precision over coverage). | 0.75 p |
| 3 What the buyer sees | **Figure 2:** one screenshot composite, three panels: (a) a relaxed result with the banner and violation chips; (b) a "Not verified" chip; (c) the "Didn't use" chip plus a Hinglish query. Text walks through the three scenarios a visitor can try. | 0.75 p |
| 4 Under the hood | Relaxation cost order and search (a short table); violation-chip truthfulness; the tri-state rules; the explanation checker's 8 rules as a compact list; the parser and LLM fallback. | 0.75 p |
| 5 Evaluation | **Table 1:** constraint satisfaction, verified satisfaction, relaxed-label truthfulness, over-constrained outcomes, parse micro P/R, paraphrase consistency, on main and held-out. Short text on the unknown-handling probe, the relaxation statistics and latency. Limitations: parse errors propagate; 12 brands; mileage coverage. | 0.75 p |
| 6 Related systems and conclusion | Positioning against §5 in one paragraph; links (live URL, video, code, data release scope). | 0.5 p |
| (refs) | not counted at CIKM | — |

For a RecSys 2-page cut: drop §4 to a paragraph, keep Figure 2, and move Table 1 to the extra page (the page allows tables and screenshots).

---

## 3. Evidence

### 3.1 Existing numbers (to report, after the re-run in step 1)
From `eval/results/audit_fix_v3_main.json` (209 queries) and `audit_fix_v3_heldout.json` (120 queries). Both are the latest saved runs (17 Nov), v3 engine, rules only, no network.

| Metric | Main | Held-out | Tag |
|---|---|---|---|
| Queries answered with cars, non-relaxed | 193 | 106 | [VERIFIED] `constraint_satisfaction.queries_with_cars` |
| ... with zero known violations | 193 (100%) | 104 (98.1%) | [VERIFIED] `queries_zero_violations` |
| ... every hard requirement verified (unknown = not satisfied) | 180 (93.3%) | 94 (88.7%) | [VERIFIED] `verified_satisfaction` |
| Relaxed responses with truthful per-car labels | 11 / 11 | 10 / 10 | [VERIFIED] `relaxed_responses` |
| Over-constrained queries: relaxed and labelled | 11 / 15 | 9 / 11 | [VERIFIED] `empty_handling.outcomes` |
| Over-constrained queries: cars shown as "not verified" (see note) | 4 / 15 | 2 / 11 | [VERIFIED] `cars_returned_unmarked` + record messages |
| False "nothing fits" on satisfiable queries | 0 | 0 | [VERIFIED] `false_empty_on_satisfiable_queries` |
| Parse micro precision / recall (hard fields) | 0.989 / 1.000 | 0.973 / 0.990 | [VERIFIED] summed from `parse_accuracy` (tp 456, fp 5, fn 0; tp 393, fp 11, fn 4) |
| Paraphrase consistency (Jaccard@5, top-1, RBO@8) | 1.0 / 1.0 / 1.0 over 10 groups | 1.0 over 5 groups | [VERIFIED] `paraphrase_consistency`; every group parsed to an identical intent, so this shows parse robustness, not ranking robustness |
| Vague queries flagged "not personalised" | 10 / 10 | 5 / 5 | [VERIFIED] `vague_handling` |
| Unsupported brand named in the message | 5 / 5 | 4 / 5 | [VERIFIED]; h-105 "Opel Corsa dikhao" was treated as vague, a parser miss |
| Unknown-handling probe: a known-lacking car newly ranked above a blanked one | 4 of 75 probes | same | [VERIFIED] `unknown_probe.known_lacking_newly_above`; soft wishes only |
| Shortlist agreement (40 owner-made shortlists) | recall@8 0.755, MRR 0.788 | not filled | [VERIFIED] `shortlist_agreement` |

**Note on "cars_returned_unmarked".** The runner's label is misleading. All 6 cases carry the message *"No car is confirmed to have all of: … These cars are listed because the data is blank, not because they were found to qualify. Not confirmed in our data for the cars shown: X."* (empty-04, -06, -08, -11; h-092, h-094) [VERIFIED in the records]. They are disclosed **unknown-data** results, not silent violations. The paper reports them as a third outcome, "shown as not verified". A one-line rename in `run_eval.py` is proposed as an optional small PR (E5). Until then, the paper uses the record-level check.

**Numbers that disagree.** `README.md` on main states 181 verified on main, and 107 answered / 105 clean / 91 verified on held-out, with recall@8 0.745 [CONTRADICTED by the saved files above]. The README was probably updated from a later run that was never saved; that is unverified. Main has also had PRs #56–#63 since the 17 Nov files, including parser fixes (#60, #63). **So no number above goes into the paper as is.** Step 1 re-runs the eval on the deployed commit, saves the files, and the paper quotes only those files.

### 3.2 New evidence, ranked by value per cost
1. **N1. Frozen re-run on the deployed commit** (offline, about 10 min, no API). Main, held-out and `--check-labels`, plus the hard-query draft set if the owner has approved it (it is `draft: true`, so otherwise it is left out). The `expect_empty` labels must be re-verified on the 1,556-variant catalogue; `--check-labels` does that. **Required.**
2. **N2. Relaxation statistics** (offline, from N1's records). For relaxed responses:
   - the distribution of moves used (budget step, feature, family, ...);
   - the number of constraints relaxed;
   - the `far` rate;
   - models returned;
   - the share where a budget step alone sufficed.

   Plus one counterfactual: how many cars a "drop everything but budget" fallback would have shown. That shows the relaxation is small, not just named. **High value, about 1 h of agent time.**
3. **N3. Live latency.** p50 and p95 of `/predict` on Render over 50 public queries, warm, plus the cold-start time, recorded once. A reviewer will try the link, so the paper should state the cold start honestly. **Cheap.**
4. **N4. Hinglish slice** from N1 records: constraint satisfaction and parse P/R on the Hinglish category (34 main queries, plus the held-out Hinglish ones) vs the English ones. **Cheap, and it supports the Hinglish claim.**
5. **N5. Checker-gated explanations** (`eval/rag_eval.py`, free Gemini tier, paced, resumable, unattended). It reports:
   - the checker pass rate per car;
   - the failure reasons;
   - a **blind Opus subagent** that reads about 100 passed and about 50 failed explanations against the facts and judges "faithful yes/no", giving the checker's precision.

   No saved RAG eval result exists today [VERIFIED: no `rag_*` file in `eval/results/` on main]. **Medium value.** Without it, the paper describes the checker as a feature and says it is not yet evaluated. That is acceptable for a demo, but weaker. It needs a key in the environment (E4). Haiku is not used as a verifier.
6. **N6. Mock-free unit evidence.** Cite the test counts (`tests/test_rag_explain.py`, relax and filter tests) as engineering evidence only. **Very cheap.**

**Not new evidence here:** any LLM-vs-rules comparison. That is the research paper; cite it.

### 3.3 User study?
**Not for arXiv v1.** The owner has no time to recruit, consent or moderate. Neither venue requires one (RecSys lists "recommender user experiments" as a topic, not a requirement [VERIFIED, call text]). A tiny study (n ≈ 5) would add little credibility and would raise ethics paperwork (RecSys has an "Ethical Review for Human-Subjects Research" policy [VERIFIED, call text]).

**The no-user-study version (proposed):**
- the offline evaluation (§3.1–3.2);
- three scripted scenarios a reviewer can reproduce on the live link;
- a "try these" list in the paper.

**Optional later upgrade** (venue version, after the owner's exams): 5–8 friends do a 10-minute think-aloud on 3 tasks with one question per task: "Did any shown car break what you asked without saying so?". Run by the owner or a non-author helper. Not planned now.

---

## 4. Demo artefacts

### 4.1 Public URL
- **Today:**
  - https://carrec.onrender.com/ serves `main` (Render deploys on merge, per the owner's rule).
  - It runs on the free tier and sleeps when idle. On 29 Nov the first request got Render's 503 wake page, and the app came up within about 30 s [VERIFIED].
  - Live: engine `v3`, parser `intent_v2`, `llm.reason = "off"`, no cited explanations. `/compare` and `/car/<make>/<model>` return 200 [VERIFIED].
- **What would need to change** (each is an owner decision, none is code):
  1. **Cold start.** Either state it in the paper and the video ("the first load can take about a minute"), or move the service to a paid always-on instance (price unverified; the owner checks Render's pricing page). A keep-alive pinger is not recommended: it works around the free tier's terms in spirit. **Recommendation:** state it, and upgrade only for the weeks a venue is reviewing (E3).
  2. **Cited explanations live.** Set `RAG_EXPLAIN=on` and a provider key in the Render dashboard. The owner does this: keys are never typed by an agent. The daily cap (`LLM_PARSER_DAILY_CAP`, default 400 live calls) and the fallback keep the cost bounded and the page working when the quota runs out. **Recommendation:** turn it on only if N5 passes (E4). Otherwise the paper shows it from a local run and says it is off on the public site.
  3. **Pinned demo commit.** Record the deployed commit SHA and `data_as_of` in the paper. Later merges change the live site, so the paper also links the tagged commit (E6: create a lightweight tag `demo-v1` on `main`, pushed, no force).
- **No UI change is planned.** If the screencast shows a gap (for example, the violation chip is not obvious on mobile), it becomes a separate UI plan: the impeccable skill is loaded, a PR with before/after screenshots, never merged by an agent (P14).

### 4.2 Screencast (2–3 min; CIKM requires 3 min [VERIFIED]; RecSys requires "a video recording" [VERIFIED])
**Production with no owner time:**
- a Playwright script drives the live site (or a local run at the pinned commit, if the cold start or the RAG switch makes that clearer);
- it records the browser video;
- captions are burnt in, with no voiceover;
- it is uploaded as an unlisted video, which the owner does (E7) because it is publishing.

| t | Scene | Shows |
|---|---|---|
| 0:00–0:15 | Title card + the problem in one sentence | — |
| 0:15–0:45 | "sunroof wali SUV 12 lakh ke andar" | Hinglish parse; the understood-requirements strip; template reasons |
| 0:45–1:25 | "7 seater diesel automatic under 8 lakh" | "No cars match all…", the named relaxation ("any fuel type" on 29 Nov [VERIFIED live]), the per-car violation chip |
| 1:25–1:55 | a feature query with blank data (e.g. ventilated seats under 8 lakh) | "Not verified" chips and the "data is blank" message |
| 1:55–2:15 | "… convertible" | the "Didn't use: convertible" chip |
| 2:15–2:40 | a car page | the variant table; the source link on a value; `data_as_of` |
| 2:40–3:00 | cited explanation (local, RAG on) or the checker in one slide | fact ids; a failed text falls back |

**Query choice is fixed before recording** and re-checked on the pinned commit, because relaxations change as the catalogue changes.

### 4.3 Screenshots
- Captured at the pinned commit, desktop light theme, 2× DPR, by script. Mobile shots only if a figure needs them.
- **Car photos are cropped out or replaced by the body silhouette** in every paper figure. The README says brochure images are not licensed for reuse [VERIFIED README "Limitations"].
- **Review quotes and owner ratings are not shown legibly** in figures (terms-grey, see §6 risks).
- Existing shots in `docs/screenshots/` (`audit_fix/`, `uiux_b/rag_*`) are references for framing only. They predate PRs #56–#63.

---

## 5. Related demo and system papers (positioning)

**What was actually read:** search-result abstracts and snippets only, on 29 Nov, plus the two venue calls in full. **No paper below was read in full.** Each is to be read before the arXiv draft (step 5), and positioning claims stay tentative until then.

| Work | Kind | Read | How CarRec differs (tentative) |
|---|---|---|---|
| AWARE-US (arXiv 2601.02643, v2 Mar 2026; COLM 2026 under review) | benchmark + method: LLM agents resolving infeasible car queries by inferred constraint importance | abstract via search | They learn **which** constraint to relax. CarRec uses a fixed, inspectable cost order, and its contribution is **disclosure on every shown car**, plus tri-state unknowns. Deployed system vs benchmark. |
| MACS (arXiv 2608.14068) | multi-agent conversational e-commerce recommender; relaxes by importance when fewer than 3 results; discloses loosened constraints | search snippet | Closest system. CarRec adds per-car violation amounts, "Not verified" for missing data, ignored-term disclosure, and a provenance-tracked KB. Must be read in full: the novelty claim depends on it. |
| Jannach (AICOM 2009) and Felfernig et al., query relaxation and minimal conflict sets in knowledge-based recommenders | classic method | search snippet | CarRec's relaxation is in this tradition (cite as foundation). The new part is a cost order over constraint kinds and per-item violation labels in a live NL system, not the search itself. |
| Varges (SIGdial 2006), constraint relaxation in spoken-dialogue restaurant search | classic system | search snippet | The same "no results → relax" idea in dialogue; cite as precedent. |
| VERITYGATE (arXiv 2610.00833; GroundLM 2026) | four-gate checker for LLM narrations over structured evidence (evidence ids, entities, numbers, claim types) | search snippet | Very close to `rag_explain.check_car`. **Do not claim the checker as novel.** Present it as an applied instance, with domain rules (safety wording, comparatives, absence claims) and fallback to template text. |
| RecAI / InteRecAgent (WWW'24 demo, arXiv 2403.06465; 2308.16505) | LLM-as-controller recommender toolkit | abstract via search | An example of the demo-track format. LLM-first, where CarRec is rules-first with an optional LLM that must quote spans. |
| CRSLab (ACL 2021 demo, arXiv 2101.00939) | CRS toolkit | abstract via search | Demo-track precedent; a toolkit, not a deployed constraint-faithful system. |
| Flipkart code-mix query translation (SIGIR eCom 2022, arXiv 2208.03713; ACL 2023 Industry) | Hinglish query → English for search | abstract via search | Hinglish is handled there by translation. CarRec parses Hinglish directly into constraints; cite for the Hinglish motivation. |
| The sibling research paper (PLAN_PAPER_V1) | LLM disclosure benchmark | own plan | Cited for the measured rate at which LLMs silently violate. CarRec is its rule baseline. |

**Also to check before drafting** (named in the 29 Nov reviews, not searched here): τ-Rec (2606.10156), PCN-Rec (2601.09771), MIRAGE-Bench (2507.21017), ShoppingComp (2511.22978), cooperative-answering work on empty answers. If MACS or another system already shows per-item violation labels and unknown labels together, the contribution narrows to "live, provenance-backed, Hinglish". The paper is still a demo, but the framing changes.

---

## 6. Order, effort, owner role, risks

### 6.1 Order (each step planned briefly and approved before building; Sonnet subagents write all code; Opus designs, reviews code quality and runs the tests and eval; Haiku never verifies)
| # | Step | Agent effort | Owner |
|---|---|---|---|
| 0 | Approve this plan and E1–E9 | — | approve |
| 1 | N1 frozen re-run on the deployed `main` commit; save `eval/results/demo_v1_{main,heldout}.json` on a `paper/demo` branch of the app repo, via PR, never merged by an agent | ~1 h | — |
| 2 | N2 relaxation statistics, N4 Hinglish slice, N3 latency (public queries only) | ~2 h | — |
| 3 | (optional, E4) N5 RAG eval run, unattended on the free tier, plus a blind Opus faithfulness read | ~1 h build + about 1 day of wall clock | none, if a key is already in the local env; otherwise set one |
| 4 | Read the related work in full (§5); write a 2-sentence delta. If MACS already covers it, report back before drafting | ~2 h | read a 5-line note only if the framing changes |
| 5 | Screenshots + screencast script and recording at the pinned commit | ~2 h | upload the video, unlisted (E7) |
| 6 | Draft the 4-page paper (LaTeX, sigconf) on `paper/demo`; a blind Opus review in the role of a demo-track reviewer | ~4 h | read the draft, approve |
| 7 | arXiv submission package | ~1 h | submit (the owner's account; endorsement, §6.3) |
| 8 | (later) venue version: CIKM 2027 or a RecSys 2027 2-page cut; optional user study | — | decide (E8) |

**Total agent effort:** about 2–3 working days, plus about 1 day of unattended wall clock for N5.

**Owner time:** about 4 approvals, one upload, one arXiv submission, and optionally a Render env change.

**Branches:** paper sources and the demo eval outputs go on a new **`paper/demo`** branch in the app repository. Plans and reports stay on `kb/kbpipe`. No merges and no force-pushes by agents.

### 6.2 Risks
- **Data licence (main risk):**
  - Release only the spec and brochure layers (the public catalogue CSV is already in the repo).
  - Review data (Autocar quotes, CarWale owner ratings) is terms-grey. The paper describes it in aggregate, shows no legible quote, and the release statement excludes it.
  - Brochure photos are not licensed: none in paper figures.
  - CarDekho is kept per the owner's 2026 decision, but the paper names no site as a redistributed source.
  - The live site already shows quotes and photos. That is the owner's existing decision and does not change here.
- **Novelty narrower than hoped.** MACS (system disclosure) and VERITYGATE (checker) are close. Mitigation: frame the contribution as a combination in a deployed system (tri-state unknowns + never-silent relaxation + ignored-term disclosure + provenance), not as any single mechanism.
- **Parse errors look like violations.** Reviewers may try a tricky Hinglish query and get a violating car. Mitigation: state the guarantee as relative to parsed intent; show the parsed-requirements strip in the UI and the video; report parse P/R.
- **The live site changes under the paper.** Pin the commit and tag it (E6); record `data_as_of`; the screencast is the stable record.
- **Cold start and the free tier.** The first reviewer click can hit Render's wake page. State it, or upgrade during review (E3).
- **Cited explanations off live.** Either turn them on after N5 (E4), or say plainly that the public site shows template explanations only.
- **Overlap with the sibling paper.** Different claims and tables. The demo cites it; if the demo posts first, the research paper cites the demo arXiv ID.
- **In-person presentation.** Both venues require it (RecSys: "present a poster and a live demonstration … in person"; CIKM: "register to present … on-site") [VERIFIED, call texts]. Travel and visa cost is the owner's call. arXiv needs no travel.
- **arXiv endorsement** for a first-time cs submitter: check early. The same item is in the research plan; do it once for both.
- **Number drift.** Every number in the paper comes from the step-1 files; README figures are not used.

### 6.3 What needs the owner
Approvals of E1–E9; uploading the video; the arXiv submission and endorsement; optionally the Render env var and key, and an instance upgrade. Nothing else.

---

## 7. Venue facts

| Venue | Pages | Video | Live link | Review | Attendance | Deadline | Tag |
|---|---|---|---|---|---|---|---|
| RecSys 2026 demos | 2 pages + 1 page only for references and supplementary content (figures, tables, screenshots allowed there), double column | required | required (or a reason why not) | links need not be anonymous | in person: poster + live demo | submission 15 Jul 2026, AoE (no abstract) | [VERIFIED] recsys.acm.org/recsys26/call/ |
| CIKM 2026 demos | 4 pages incl. appendices; references and GenAI disclosure unlimited; ACM sigconf | 3 min, URL in the paper | supplementary allowed | single-blind | in person (Rome); an author must also be nominated as a reviewer, or desk rejection | abstract 30 May 2026, paper 6 Jun 2026 | [VERIFIED] cikm2026.diag.uniroma1.it/demonstration-papers/ |
| RecSys 2027 / CIKM 2027 demos | unverified | unverified | unverified | unverified | unverified | **unverified** (no 2027 call found on 29 Nov; by the 2026 pattern, likely Jun–Jul 2027, which is an inference) | — |
| WSDM 2027 demos | 4 pages incl. references (search snippet) | unverified | unverified | unverified | unverified | unverified | [REPORTED-ONLY] |

**Recommendation:**
- arXiv v1 in the 4-page CIKM format, to fit the most content.
- Then whichever 2027 demo deadline the owner can attend. CIKM's 4 pages fit this paper as written. A RecSys 2-page cut is mechanical (§2), and RecSys is where the research paper is aimed.
- The CIKM reviewer-nomination rule adds a reviewing load during exam season. That counts against CIKM if the dates clash.

---

## 8. Decisions for the owner

| # | Decision | Recommendation |
|---|---|---|
| E1 | Do the demo paper at all, framed as "constraint-faithful, says what it could not do"; title: §1's, or your "Never Hides What It Relaxed" | yes; either title works, §1's covers all three disclosures |
| E2 | No user study for arXiv v1 (§3.3) | yes; optional 5–8 person think-aloud later |
| E3 | Render cold start: state it, or a paid instance during venue review | state it; upgrade only during review |
| E4 | Run N5 (RAG eval, free tier, unattended) and, if it passes, turn on `RAG_EXPLAIN` live (you set the key in the dashboard) | run N5; decide live after its result |
| E5 | Small PR to rename the runner's "cars_returned_unmarked" to split out "shown as not verified" | yes (tiny, separate PR; you merge) |
| E6 | Lightweight tag `demo-v1` on the deployed `main` commit (pushed, not forced) | yes |
| E7 | Video hosting: unlisted YouTube (or Drive), uploaded by you | unlisted YouTube |
| E8 | Venue after arXiv: CIKM 2027 (4 p) vs RecSys 2027 (2 p), given in-person attendance | decide when the 2027 calls are out; arXiv now |
| E9 | Release scope: spec and brochure layers only; no review data, no photos in the paper | yes |
