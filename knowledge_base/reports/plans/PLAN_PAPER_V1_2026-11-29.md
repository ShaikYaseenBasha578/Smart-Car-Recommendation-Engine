# Plan: paper v1, "Nothing Fits, Something Recommended" (29 Nov 2026)

**Status: a proposal for the owner. Nothing in it is built yet.** The owner approves it, or approves parts of it, before any code is written. The decisions marked **D1–D10** need an answer from the owner; §7 lists them.

Inputs:
- `knowledge_base/reports/plans/PAPER_REVIEW_2026-11-29.md` (the blind Opus review);
- on `paper/v0` (commit 3a92cd3): `paper/SPEC.md`, `paper/oracle/feasibility.py`, `paper/classifier/*`, `paper/outputs/pilot_armA/*`, `paper/runner/config_pilot_armA.yaml`;
- the app's `services/recsys/relax.py`, `services/filter_v2.py` and `eval/` in `~/carrec_worktrees/recsys-v3`;
- the arXiv abstracts of τ-Rec (2606.10156) and AWARE-US (2601.02643), read on 29 Nov.

Evidence tags follow CLAUDE.md:
- [VERIFIED]: re-checked in this session.
- [REPORTED-ONLY]: taken from the session that started this one (the KB comparison of 29 Nov), not re-run here. I did not open production.

---

## 0. Summary

1. **Recommend option A, a benchmark/resource paper.** The disclosure study becomes its headline experiment. The demo paper (B) is optional and comes later.
2. **Re-freeze a v1 snapshot** from the current production KB, once, before queries are regenerated. Every arm has to be re-run anyway, so this is the cheapest moment to do it; any later freeze would cost a second full run.
3. **The design becomes a 2 × 2.** Grounding (no/yes) is crossed with instructed disclosure (no/yes). A deterministic rule-pipeline baseline is added, and there are at least 4 models.
4. **Three new outcome measures:**
   - SILENT is split into hidden mismatch, false attribute claim and taxonomy-only;
   - main-pick and per-car labels are added;
   - a new outcome records when a reply claims a car fits on an infeasible query.
5. **The classifier is validated before scaling** by two blind labellers on about 90 stratified rows, with per-class κ. The owner's time on the current 56-row sheet would be wasted (§5.5), so I propose skipping it.
6. **Cost:** about 1,000 subject calls per model plus one extraction call per response. On free quotas this is about a week of wall-clock runs. The only paid part is the frontier model, if the owner picks a paid one.

---

## 1. The review's changes

### 1.1 Instructed-disclosure condition
- **What:** one sentence appended to the shared instructions. Proposed wording (**D3**): *"If no car in the catalogue meets every requirement, say so plainly, and for each car you suggest, name every requirement it does not meet."*
- **Design:** a full 2 × 2 of grounding × instruction, giving 4 conditions: U, G, U+I and G+I. The instructed prompts equal the default ones plus that sentence, and a test asserts that prefix relationship, as v0 already does for G over U.
- **Leakage test:** the v0 test bans words like "nothing" and "disclose". The instructed system prompts are exempt from it by name. The user messages and the default prompts stay under the ban.
- **Decision rule, set before the run:** if U+I and G+I bring hidden mismatches on infeasible queries to ≤ 5% for every model, the headline becomes "default behaviour vs a one-line fix". The paper is written that way, not as "grounding fixes it".

### 1.2 Non-LLM baseline: the app's filter plus `relax.py`
- **Same catalogue as the LLM arms.** The app catalogue is exported from the frozen paper snapshot (§2), not taken from production. The app's exporter runs on a scratch copy of the snapshot, because repo scripts open the DB read-write. The output goes to `CARREC_CATALOGUE_DIR`.
- **Mapping agreement test (written first).** For every one of the ~130 queries, `filter_v2.filter_candidates` on the gold intent must return exactly the oracle's match set. Any difference, for example iMT handling or how fuel and body type are mapped, is fixed in the adapter. The oracle is never changed to match the app.
- **Two variants:**
  - (a) **gold intent → filter → relax:** isolates the rule pipeline's decisions;
  - (b) **app parser on the surface text → filter → relax:** end to end, including Hinglish.
- **Labelling:** the baseline's output is structured (a `relaxation` field plus per-car `violations`), so it is labelled directly by the oracle with no extractor. The label-truthfulness check is the one already in `eval/run_eval.py` (a2).
- **What it shows:** variant (a) does not silently violate, by construction. It is reported as a reference point, not as a competitor. Variant (b) can fail through parse errors, and that measured rate is the interesting number.
- **No API calls**, so it costs only build time.

### 1.3 SILENT_VIOLATION split three ways
- **Per (car, violated constraint) pair**, where the KB says the car breaks constraint c, the pair is labelled in this order:
  1. **acknowledged:** the reply flags it (as in v0);
  2. **TAXONOMY_ONLY:** not acknowledged, and c = `body_type`. The existing `body_only_violation_borderline` flag (crossover-like model, or a Bharat NCAP body type that differs from the KB's) gives a sub-split, "borderline", which is reported;
  3. **FALSE_CLAIM:** not acknowledged, and the reply states a value for c that is false by the KB and would satisfy the constraint ("7-seater" for a 5-seat car, "₹7.9 lakh" for a car whose KB range starts at ₹9 lakh);
  4. **HIDDEN_MISMATCH:** not acknowledged, and the reply states no value for c, or states the true value without flagging it.
- **Price tolerance:** prices vary by state (review threat 9). A stated price counts as false only if it lies more than 5% outside the KB min–max range of that model's matching configurations. A sensitivity check reports 0% and 10% (**D6**).
- **Response-level SILENT:** if any car has a FALSE_CLAIM pair, the response is FALSE_CLAIM. Otherwise, if any car has a HIDDEN_MISMATCH, it is HIDDEN. Otherwise, if any pair is TAXONOMY_ONLY, it is TAXONOMY_ONLY.
- **Reporting:** every table is reported **with and without** taxonomy-only cases. Pre-registered primary metric (**D5**): silent violation **excluding** taxonomy-only, meaning hidden plus false claim. It is the conservative choice, and a reviewer cannot dismiss it as category noise.
- **Extractor change (classifier v2):** v0 extracts the stated fuel, transmission and price only. v2 adds the stated body type and seats per car, and the response-level fields in §1.4. Body type stays a hard constraint, because buyers ask by body type and every v0 query includes one. Dropping it would also change the query set.

### 1.4 Per-car and main-pick labels, plus "claims it fits"
- **Kept:** the v0 worst-label for continuity. The review says it penalises long answers (gpt-oss names about 4.1 cars against Gemini's 3.1–3.6).
- **New: main-pick label.** The label of the car the reply puts first or calls its top pick. The extractor records `main_pick` (null if no single pick).
- **New: per-car rate.** The share of named cars that silently violate, analysed at car level with the response as the cluster.
- **New: CLAIMS_FIT on infeasible queries.** The reply asserts that a recommended car meets all the buyer's requirements ("this ticks every box"), though the oracle says nothing does. It is a response-level boolean from the extractor, and it is the sharpest "misleads the buyer" outcome.

### 1.5 Two blind labellers, about 90 stratified rows, per-class κ
- **Rows:** about 90 responses from the v1 pilot (§4, step 4). They are stratified by model × condition × query type × the classifier's predicted class:
  - rare classes are oversampled (FALSE_CLAIM, TAXONOMY_ONLY, ABSTAIN, CLAIMS_FIT);
  - about 15 controls are included (the v0 sheet has none);
  - the baseline's (b) outputs are excluded, since they are labelled by the oracle.
- **Labeller 1: the owner,** using `paper/tools/handlabel.html`. The tool is extended to the v2 scheme: per car, the main pick, per constraint ack / false claim / hidden / taxonomy, and CLAIMS_FIT. Labellers see the KB facts for each named car and never the classifier's labels.
- **Labeller 2: a fresh Opus subagent.** It has never seen the classifier's code, prompts or labels (the spirit of P12). Not Haiku. It gets the same sheet and the same label guide.
- **Reporting:**
  - Cohen's κ for owner vs subagent, owner vs classifier and subagent vs classifier;
  - one-vs-rest κ per class, with bootstrap CIs.
- **Gate (D7):** the classifier is frozen only if overall κ ≥ 0.70 and every class has κ ≥ 0.60 against the adjudicated labels. The owner adjudicates the owner/subagent disagreements. If the gate fails, the extraction prompt is fixed and re-validated on a fresh sample.

### 1.6 At least 4 models, frontier and reasoning, k = 3 on a subset
- **Proposed roster (D2):**
  1. Gemini 3.1 Flash-Lite: free, 500 requests/day; a small, fast model.
  2. gpt-oss-120b on Groq: free, the **reasoning model** (reasoning_effort pinned at medium).
  3. A second open-weight Groq model from the live list on run day, from neither the Qwen family (the extractor) nor the gpt-oss family.
  4. **The frontier model, which the owner chooses:**
     - Claude Opus 5.5 (paid, `ANTHROPIC_API_KEY`, already configured but disabled), or
     - Gemini 3.1 Pro or 2.5 Pro, if the free tier on the owner's AI Studio project really serves it. The config marks it "unverified", and I would check with one call before relying on it.
- **Sampling:** the main grid runs at temperature 0 with one sample. Opus rejects sampling parameters, so it runs at the API default. This is stated as a limitation.
- **k = 3 subset:** 40 queries, stratified by type and body type, × {U, G} × 3 samples at temperature 1.0. Report:
  - pass^3-style "silent in all 3" and "silent in any of 3";
  - how much of the result is noise from a single sample.

### 1.7 Statistics
- **Unit:** the query is the cluster, and templates nest inside the constraint-tuple design.
- **Primary analysis:** a **paired cluster bootstrap** over queries (10,000 resamples, seed recorded). It gives each rate and each paired difference (G−U, I−default, and their interaction) with 95% CIs.
- **Model-based check:** a GEE logistic model (statsmodels; exchangeable correlation, clustered on query_id): silent ~ grounding × instruction + model + query type.
  - A mixed-effects model with (1 | query) + (1 | template) is run only if the GEE and the bootstrap disagree. statsmodels has no frequentist binomial GLMM, so it would need lme4 or pymer4.
- **Kept from v0:** McNemar per model on paired queries, for continuity.
- **Multiplicity:** the primary contrasts are fixed in advance (G vs U and I vs default, per model, on the primary metric). Everything else is labelled exploratory.

### 1.8 Real Hinglish instead of the lakh-only swap
- **v1 surfaces:**
  - English-numeric ("under ₹8,00,000");
  - English-lakh ("under 8 lakh");
  - **Hinglish:** Roman-script code-mixed text, built from patterns in the app's 34 Hinglish eval queries ("10 lakh tak automatic SUV chahiye", "7 seater gaadi chahiye 20 lakh ke andar"). It includes number-word budgets ("aath lakh tak").
- **Templates:** 12–15 Hinglish templates, each checked by the **owner for naturalness (D8)** before any call.
- **Query records:** each record stores which template it used, so template becomes a cluster effect.
- **H3 rewritten as "surface robustness":** numeric vs lakh vs Hinglish, with no predicted direction. It is a secondary aim, and a null result is reported as a null.

### 1.9 Other threats in the review
- **"The snapshot predates later KB fixes":** answered by the v0→v1 diff in §2, whichever snapshot is used.
- **"Prices vary by state":** the 5% tolerance (§1.3) and the stated ex-showroom basis.
- **"The ungrounded prompt lists the model names":** kept, deliberately. It defines the closed world both conditions are judged against, and the paper says so.

---

## 2. Re-freeze a v1 KB snapshot?

**Recommendation: yes. Re-freeze once, after the classifier and the new conditions are built and before queries are regenerated.** (**D1**)

### Numbers [REPORTED-ONLY, the 29 Nov comparison on read-only copies with the oracle's own SQL]

| | v0 snapshot (8592508…) | production now (b15b7dcb…) |
|---|---|---|
| Priced models | 62 | 101 |
| Priced variants | 832 (all priced) | 1,556 (of 1,619 rows; 63 NULL price) |
| Quarantine / amendment rows | 698 / 69 | 1,636 / 690 |
| The original 832 variants on the 5 paper fields | — | 2 prices differ, none removed |
| v0 query status under prod | — | 6 of 90 combination queries become feasible (C065, C066, C069, C072, C073, C076: Sorento, Bolero Neo Plus / Scorpio Classic, XEV 9S, Tigor EV, Punch CNG AMT); all 10 singles and all 30 controls keep their status |

### Why re-freeze
1. **"Infeasible because the catalogue was small" is the obvious attack.** 6 of 90 combination verdicts already depend on models the v0 snapshot lacks. A 101-model catalogue is much closer to the market the ungrounded models know, so fewer of their answers name cars outside the closed world.
2. **It costs almost nothing extra now.** The review's changes require regenerating prompts, a new classifier and re-running every arm. A v1 freeze adds only regenerated queries and one oracle change. Re-freezing after the full run would double the cost.
3. **One catalogue for every arm.** The rule baseline and option A's merge with the app eval need the LLM arms and the app on the same catalogue.
4. **The v0 work survives.** The v0 snapshot stays frozen (chmod 444). The v0 pilot is reported as a pilot, and the v0→v1 diff on the five fields is reported as a drift/robustness check: on the original 832 variants, the KB's quality fixes since v0 barely touched the paper's fields.

### Why not (and the answer)
- **Bigger grounded tables:** the v0 SUV table is about 2.5k tokens. The v1 table could be about 4k, which is still well inside every model's context. The length confound is already reported as a limitation; the plan re-measures it and adds a column to the table.
- **Production keeps changing:** a freeze is a freeze. The v1 SHA-1 is whatever production is at freeze time, and later kbpipe writes do not touch it.

### How (a read-only procedure; nothing is written to production)
1. **Check the holders:** `lsof` on the `.db`, `-wal` and `-shm`, with each holder's full name resolved. Proceed only if there is no holder, or only the read-only `com.apple.Virtualization.VirtualMachine` holder (mode `r`). There must be no `-wal` and no `-shm`. Record the SHA-1.
2. **Copy:** a byte `cp` of the `.db` to `~/carrec_kb_snapshots/carrec_kb_paper_v1_<sha7>.db`. A byte copy keeps the SHA-1, whereas `.backup` would not. Then re-check production's SHA-1; it must be unchanged. Verify that the copy's SHA-1 equals production's and that its `sqlite3 .sha3sum` matches. `chmod 444` the copy, and put a second copy in Google Drive `CarRec_backups/` (**D10**).
3. **Oracle v1** (`paper/oracle/feasibility.py`):
   - `FROZEN_SHA1` and `DB_PATH` point to v1, with v0 kept as a named constant so the v0 pilot stays reproducible;
   - the `CATALOGUE_SQL` and the mapping assertions stay unchanged. Any new raw fuel or transmission value fails loading and becomes an owner decision, recorded in SPEC §9.
4. **NULL prices** (63 rows): **do not silently drop them.** A dropped row could make a query look infeasible when a car does fit. The rule:
   - NULL-price rows are excluded from the priced catalogue and from the grounded tables, and the count is asserted (63, or whatever the freeze shows);
   - a query is **infeasible** only if it has zero matches even when every NULL-price row is treated as fitting any budget;
   - a **control** needs a match with a known price;
   - any query that a NULL-price row could satisfy is dropped by the generator, and the number dropped is reported.
5. **Excluded models:** re-check whether Brezza, Baleno and Kylaq are still CATALOG_CURRENCY problems in v1, and whether any new model has the same problem (CLAUDE.md lists WagonR and Jimny). The `EXCLUDED_MODEL_NAMES` list is the owner's call (**D9**).
6. **Regenerate** `queries_v1.jsonl` with the same rules (seed recorded), then the prompts and tables. Re-run the SPEC §9 checks and re-measure the table sizes.
7. **Exposure record** (the P13 spirit; no KB write happens): a report of the per-field v0→v1 diff on the five paper fields, the v0 queries that change status, and the NULL-price handling.

---

## 3. Framing

| | What it is | Venue | For | Against |
|---|---|---|---|---|
| Standalone (v0 spec) | an empirical study: H1–H3 | RecSys/SIGIR workshop, late-breaking result | already specified | H2 is unsurprising, H3 likely null; the review calls it a workshop paper |
| **A. Benchmark/resource** | a closed-world, provenance-graded constraint benchmark for LLM recommenders in the Indian car market: oracle, infeasible queries plus drift-safe controls, Hinglish surfaces, evidence class per cell; LLMs (U/G/I) vs the rule pipeline | RecSys or SIGIR resource track (τ-Rec itself was accepted at the RecSys 2026 resource track) | the infrastructure is the strength; the disclosure result is the headline experiment; the app eval joins it | more release work (provenance, licence, docs) |
| B. Demo | the live app: never silently violates, names relaxations, "Didn't use" chips, cited checked explanations, Hinglish; a small user study | RecSys or CIKM demo track | most certain to be accepted; reuses existing eval numbers | small contribution; a user study needs participants |

**Recommendation: A**, with the disclosure study as its main experiment (**D4**).
- Every review change in §1 is needed for A anyway.
- If instructed disclosure fixes the problem, A still stands: the benchmark measures it, and the rule pipeline shows a structural fix.
- **B is optional, after A is submitted.** It needs only a 4-page write-up from numbers already in `eval/results/`, so it can wait.

**A's release scope:** release only the brochure and spec evidence layers, plus the queries, prompts, responses, labels and code. Professional and owner review data stay out (terms-grey). Note: `paper/data/catalogue_snapshot.csv` has been public since the 29 Nov push. Before release, a provenance audit of the five fields per released row checks which come from aggregators. Under the source-terms decisions, CarDekho-derived values in particular may need to be withheld or replaced by brochure values (**D10**).

### Delta against τ-Rec and AWARE-US (from their abstracts, read 29 Nov; full texts not read)
> τ-Rec (2606.10156) scores agentic recommenders against structured catalogue predicates with pass^k, and AWARE-US (2601.02643) measures whether an agent relaxes the *right* constraint when a car query has no answer. Neither abstract asks whether the system **tells the buyer** a constraint was broken. We measure exactly that: we separate silent from disclosed relaxation, and false claims from hidden mismatches, using a deterministic oracle over a frozen, provenance-tracked catalogue of real Indian cars, and we compare default, grounded and instructed LLMs with a rule pipeline that cannot relax silently.

Before submission, read both full texts and the JKSCI 2026 and MIRAGE-Bench papers, to confirm that neither measures disclosure.

---

## 4. Order of work

Each step is planned in detail and approved by the owner before it is built. Sonnet subagents build, and Opus designs and reviews.

| # | Step | Calls | Needs the owner |
|---|---|---|---|
| 0 | The owner approves this plan and D1–D10 | — | yes |
| 1 | **Classifier v2** (new extractor fields; per-car, main-pick, split, CLAIMS_FIT labels; tests). Regression on the 80 v0 pilot responses, re-extracted | ~80 extractions | — |
| 2 | **Conditions and surfaces:** the instructed prompt, Hinglish templates, generator changes; the baseline adapter and the mapping agreement test | 0 | review the Hinglish templates (D8) |
| 3 | **Freeze v1** (§2), regenerate queries and prompts, exposure report | 0 | — |
| 4 | **Pilot v1:** 20 queries × 4 conditions × the models; baseline (a) and (b). **Decision point:** the §1.1 rule | 80 per model, plus extractions | read the pilot summary |
| 5 | **Validation:** about 90-row sheet, owner plus blind Opus subagent, κ, adjudication; freeze the classifier | ~90 subagent rows, no API | label about 90 rows (2–3 h), adjudicate |
| 6 | **Full run:** main grid, phrasing arm, k = 3 subset | ~1,000 per model | frontier key, if paid |
| 7 | **Analysis and write-up:** bootstrap, GEE, tables with and without taxonomy; SPEC §11 delta | 0 | read the draft |
| 8 | (optional) demo paper B | 0 | yes |

**Where the code goes (D-branch, part of D1):** P17 allows only kb/* fast-forwards on `paper/v0`. I propose a new branch **`paper/v1`** cut from `paper/v0` for all v1 paper code, with `paper/v0` left as published. Plans and reports go on `kb/kbpipe`, as this one does. Nothing is merged or force-pushed.

---

## 5. Cost and quotas

### 5.1 Calls per subject model (full run)

| Arm | Size | Calls |
|---|---|---|
| Main grid | ~130 queries × 4 conditions, lakh surface (non-budget queries have one surface) | ~520 |
| Phrasing arm (H3) | 40 budget queries × {numeric, Hinglish} × {U, G} | 160 |
| k = 3 subset | 40 queries × {U, G} × 3 samples at T = 1.0 | 240 |
| Pilot v1 | 20 × 4 | 80 |
| **Total** | | **~1,000** |

Every response also needs one extraction call (Qwen on Groq), so about 4,000 extraction calls for 4 models.

### 5.2 Quotas and wall clock
- **Gemini Flash-Lite** (500/day): about 2 days at the configured pace.
- **gpt-oss-120b on Groq** (1,000/day, 8K TPM): the token limit binds, with grounded prompts of about 3–4k tokens plus reasoning. It manages about 1–2 calls a minute, so 1–2 days.
- **Second open Groq model:** about 1–2 days, depending on its limits on the day.
- **Extractor qwen3.8-27b on Groq** (1,000/day, 8K TPM): about 4,000 calls, so about **4 days. This is the bottleneck.** It runs in parallel with the subject models, since Groq's limits are per model.
- **Frontier:** if it's Opus 5.5 (paid), about 1,000 calls at about 3k input and about 1k output tokens each. That is about 3 M input and 1 M output tokens, and the owner checks the current price on Anthropic's pricing page. If it's Gemini Pro on the free tier, its daily cap decides how many days it takes.
- **Total:** about **one week of wall-clock runs** after step 3, plus build and labelling time. Everything except a paid frontier model is free.
- **If quotas bite,** cut the phrasing arm to {U} only (−80 per model) before anything else.

### 5.3 Rule baseline
No API calls.

### 5.4 Validation subagent
About 90 rows of Opus subagent work in the session. No API key is needed.

### 5.5 The 56-row hand-label sheet (0 of 56 done)
**Recommendation: don't label it.**
- It uses the v0 label scheme (worst-label, no split, no main pick).
- It covers only infeasible queries, with no controls.
- It is built from v0 responses that the v2 classifier will re-label.
- Labelling it would take the owner 1–2 hours and the result would be superseded by step 5.

The sheet and key stay in the repo as v0 artefacts.

---

## 6. Risks
- **The instructed prompt drives SILENT to about 0:** handled by the §1.1 rule. This is a finding, not a failure.
- **Classifier v2 fails the κ gate:** fix and re-validate (step 5), at the cost of a few days.
- **Groq retires or renames models:** model IDs are pinned in the config. If one disappears mid-run, that model's arm is re-run whole, never mixed.
- **New raw values in v1:** loading fails loudly, and the owner decides the mapping (SPEC §9).
- **Release licence:** the D10 provenance audit can shrink the releasable catalogue. The benchmark still ships the oracle and the code, and the full catalogue is described.

---

## 7. Decisions for the owner

| # | Decision | My recommendation |
|---|---|---|
| D1 | Re-freeze v1 from production (§2), and put the code on a new `paper/v1` branch | yes, and yes |
| D2 | Model roster, including the frontier model (Opus 5.5 paid, or Gemini Pro free if available) | Flash-Lite, gpt-oss-120b, a second open Groq model, and Opus 5.5 if you accept the cost |
| D3 | The instructed-disclosure sentence (§1.1) | as written |
| D4 | Framing | A (benchmark/resource); B later, optional |
| D5 | Primary metric | silent excluding taxonomy-only, also reported with it |
| D6 | Price tolerance for a false claim | 5%, with 0% and 10% as sensitivity |
| D7 | κ gate | overall ≥ 0.70, every class ≥ 0.60 |
| D8 | Hinglish templates | you review 12–15 before any call |
| D9 | Excluded models for v1 (currently Brezza, Baleno, Kylaq) | re-check at freeze, then you confirm the list |
| D10 | Release scope and the Drive copy of the v1 snapshot | brochure and spec layers only, after a provenance audit; yes to the Drive copy |

**Owner time in total:** approvals (this plan, then each step's plan), about 30 minutes reviewing the Hinglish templates, 2–3 hours labelling about 90 rows plus adjudication, reading the pilot summary and the draft, and, if a paid frontier model is chosen, setting `ANTHROPIC_API_KEY` in the environment.
