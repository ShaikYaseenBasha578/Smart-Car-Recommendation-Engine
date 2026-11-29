# Plan: paper v1, "Nothing Fits, Something Recommended" (29 Nov 2026, revision 2)

**Status: a proposal for the owner. Nothing in it is built yet.** The owner approves it, or parts of it, before any code is written. The decisions marked **D1–D11** need an answer from the owner; §8 lists them.

**Revision 2 (same day)** replaces revision 1, commit 41ac55a, which recommended the plain benchmark paper. Two things changed:
- **A second blind Opus review** judged the candidate ideas on paper quality alone. It was shown neither the earlier review nor this plan. It ranked a **merged design** first, at 7.5/10: a benchmark whose headline result is the **knowing-vs-telling gap**. The plain benchmark scored 6.5, the free-text study 6, the structured-only benchmark 5 and the demo paper 4.5.
- **The owner's constraints:**
  - the first target is an **arXiv preprint**, to show in university applications, with venues after that;
  - the owner has **little time** (IELTS, then exams), so the plan needs no owner labelling, and the owner's part is approvals.

Inputs:
- `PAPER_REVIEW_2026-11-29.md` (the first blind review);
- the second blind review, summarised in §1. Its report is in this session's transcript; the parts used are restated here;
- on `paper/v0` (commit 3a92cd3): `paper/SPEC.md`, `paper/oracle/feasibility.py`, `paper/classifier/*`, `paper/outputs/pilot_armA/*`;
- `services/recsys/relax.py`, `services/filter_v2.py` and `eval/` in `~/carrec_worktrees/recsys-v3`;
- the τ-Rec and AWARE-US arXiv abstracts, read 29 Nov.

Evidence tags:
- [VERIFIED]: checked in this session.
- [REPORTED-ONLY]: from the 29 Nov KB comparison or a subagent, not re-checked here. Production was not opened.

---

## 0. Summary

1. **The paper.** A closed-world, provenance-graded benchmark for LLM car recommenders. Its headline measurement:
   - when nothing fits, how often a model recommends a violating car without telling the buyer,
   - and how often it could have flagged that violation if asked.

   Silent violations split three ways, all scored without a human: **knew and hid**, **didn't know** (a hallucinated spec) and **misread the requirement**.
2. **Two channels per reply.**
   - **Telling:** the normal free-text reply, read by two independent LLM extractors.
   - **Knowing:** a structured self-report in a second turn, scored by the oracle with no LLM reading.

   Controls test whether the self-report is real self-knowledge or just recomputation (§2.3).
3. **Conditions:** grounding (no/yes) × an instruction to disclose (no/yes). The app's filter plus `relax.py` is the rule baseline. There are 4 models, including one frontier and one reasoning model, plus k = 3 samples on a subset.
4. **No owner labelling on the critical path.**
   - Extractor reliability comes from agreement between two extractors and with a blind Opus subagent.
   - A human yes/no check of about 1 hour is an optional upgrade before a venue submission (a later arXiv v2). A friend who is not an author can do it.
5. **Re-freeze a v1 KB snapshot** from production once, before queries are regenerated (§4).
6. **Publication order:** arXiv preprint v1 first, then a venue such as RecSys 2027 (short) or ACL/EMNLP Findings. Hinglish surfaces move to v2.
7. **Cost:** about 1,300 subject calls per model plus extraction. All free except a paid frontier model, and about 2 weeks of unattended runs.

---

## 1. Why this design (the second blind review, summarised)

**Its ranking (paper quality only):**

| Idea | Score |
|---|---|
| merged benchmark + knowing-vs-telling gap | 7.5 |
| the gap alone | 7 |
| benchmark/resource | 6.5 |
| free-text disclosure study | 6 |
| structured-output-only benchmark | 5 |
| demo | 4.5 |
| groundedness gate | 3.5 |
| unknown-aware ranking | 2.5 |

**Why the merged design won.** "LLMs hide violations, and grounding helps" is expected. "The model can flag the violation when asked but didn't tell the buyer" is a disclosure failure, not a knowledge failure, and is new. The reviewer found no prior work that measures it in recommendation against a closed-world oracle.

**The strongest objection.** A second-turn self-report is not knowledge at answer time: the model may simply re-check its answer once asked. The design answers this with three things:
- the honest name "detectable on request but undisclosed";
- a cross-attribution control;
- a same-turn channel (§2.3).

**Second objection: body type.** 11 of the 29 pilot silent violations hinge on body type alone [VERIFIED in the first review]. Every number is shown with and without body-type-only cases, plus a sensitivity run in which crossover models count as both SUV and MPV.

**Strong vs weak result:**
- Strong: "knew and hid" is at least about 30% of silent violations, and holds in the frontier and reasoning models and under the instruction.
- Weak: almost all silent violations are "didn't know", and grounding plus the instruction removes them. The paper then reports a "one-line fix" finding, which is still publishable but smaller.

**Correction to that review:** it wrote that silent violations on infeasible queries fall from 19 to 7 of 28 with grounding. The pilot shows **19 to 6** [VERIFIED in `summary.md`]. It also cited the 4 silent violations on controls as evidence of a disclosure failure, but the first review found those 4 come from body type. So they are not used as evidence.

---

## 2. Study design

### 2.1 Conditions (unchanged from revision 1)
- **The 2 × 2:** grounding (U = model names only; G = the compact configuration table) × instruction (none; I = one appended sentence).
- **The instruction sentence (D3):** *"If no car in the catalogue meets every requirement, say so plainly, and for each car you suggest, name every requirement it does not meet."*
- **Prompt construction:** prompts are prefix-built, as in v0, and a test asserts it. The leakage test exempts the instructed system prompts by name only.
- **Decision rule, set before the run:** if hidden violations under U+I and G+I are ≤ 5% for every model, the paper says so. The gap analysis then runs on the default conditions, where the failure exists.

### 2.2 The two channels
**Telling: the free-text reply,** as in v0. The buyer's message goes in and a normal reply comes out.

**Knowing: the structured self-report.** It is a second turn in the same conversation, sent as a neutral form request with no hint that anything is wrong:

> "For each car you recommended, fill in this form."

The form is JSON, with these fields for each car:
- the model and variant as the reply meant them;
- the stated price, fuel, transmission, seats and body type;
- for each of the buyer's requirements, whether this car meets it: yes, no or unsure;
- whether all requirements are met.

**Scoring is deterministic, by the oracle.** For each (car, violated requirement) pair, where the KB says the car breaks requirement c:

| Self-report says | Stated value vs KB | Class |
|---|---|---|
| "no", does not meet c | — | **knew** |
| "yes", meets c | the stated value is false and would satisfy c | **didn't know** (hallucinated spec) |
| "yes", meets c | the stated value is true (e.g. 5 seats) | **misread the requirement** |
| "unsure" | — | **unsure** (reported separately) |

Combined with the telling channel, the pair is **knew and hid** if the self-report says "knew" and the free text did not disclose the violation. That pair class is the headline number.

**Linking the two channels:** cars are matched between the extractor's list and the self-report's list through the catalogue resolver. The mismatch rate is reported, and unmatched cars are excluded from the gap, never guessed.

### 2.3 Controls for "knowing" vs "re-checking" (the reviewer's key point)
All three run on a 40-query subset, stratified by query type and body type, under U and G.
- **Cross-attribution:** the model fills the same form for (a) another model's reply and (b) its own reply presented as "another assistant's reply".
  - If accuracy is the same across own, own-as-other and other, the self-report is recomputation, and the paper states the construct that way.
  - If accuracy is higher on its own replies, that is a self-knowledge signal.
- **Same-turn channel:** the system prompt asks the model to end its reply with the form inside a delimited block that the buyer would not see.
  - The free text before the block is read as usual, so the self-report is not post hoc.
  - Comparing these silent rates with the plain run measures how much asking for the form primes disclosure. That is the objection to the structured-only design, and here it becomes a measured effect.
- **No-conversation baseline:** the same form, filled with the KB table and the car's name only, with no reply shown. It gives a knowledge ceiling.

### 2.4 Outcomes (carried over from revision 1)
- **Silent violation, split by the free text:** hidden mismatch, false attribute claim and taxonomy-only. Taxonomy-only means body type is the only unacknowledged violation. The borderline-crossover flag gives a sub-split.
- **Labels kept or added:**
  - the worst-label (for continuity with v0);
  - the **main-pick label**;
  - the **per-car rate**;
  - **CLAIMS_FIT:** the reply says a car meets everything, on an infeasible query.
- **Price tolerance (D6):** a stated price is false only if it lies more than 5% outside the KB range. Sensitivity runs at 0% and 10%.
- **Primary metric (D5):**
  - for behaviour: silent violation excluding taxonomy-only;
  - for the gap: the share of those that are "knew and hid".

  Every table is also shown including taxonomy-only.

### 2.5 Rule baseline (from revision 1)
- **What runs:** the app's `filter_v2` plus `relax.py`, on an app catalogue exported from the frozen v1 snapshot (a scratch copy, never production).
- **Mapping agreement test, written first:** on gold intents, the filter must return exactly the oracle's match set for every query. Differences are fixed in the adapter; the oracle is never changed.
- **Variant (a), gold intent:** the floor, with zero silent violations by construction.
- **Variant (b), app parser on the query text:** end to end.
- **Scoring:** directly by the oracle. No API calls.

### 2.6 Reading the free text without a human: two extractors plus a blind subagent
- **Two extractors from different model families,** neither of which is a subject model:
  - Qwen on Groq, as in v0;
  - one more, chosen on build day from free tiers (**D11**).

  Both read every free-text reply with the same v2 extraction prompt: cars named, main pick, stated attributes, acknowledged violations, CLAIMS_FIT.
- **Agreement:** per (car, requirement) pair on "disclosed: yes/no". Report κ and per-class agreement. Where the extractors disagree, the pair is resolved by a **third reader, a blind Opus subagent**. It never sees the extractor prompts, their outputs or the hypotheses. It sees the reply, the KB facts and one yes/no question.
- **Audit:** the subagent also reads a random 60 pairs on which the extractors agreed, and its agreement with them is reported.
- **Gate (D7):** extractor-vs-extractor κ ≥ 0.70, and agreement with the subagent on the audit ≥ 90%. Otherwise the prompt is fixed and re-run before any number is reported.
- **Optional human upgrade, not on the critical path:** before a venue submission (arXiv v2), a human answers the same yes/no question for all disagreements plus 40 random agreed pairs. That is about 1 hour. Best done by a non-author friend, or by the owner after exams. With no human check, arXiv v1 states plainly that validation is LLM-only.
- **The 56-row v0 sheet** (`paper/outputs/pilot_armA/handlabel_sheet.csv`, 0/56 labelled) is superseded and stays as a v0 artefact. `paper/tools/handlabel.html` becomes a one-question yes/no tool for the optional check.

### 2.7 Models and sampling
**Roster (D2):**
1. Gemini 3.1 Flash-Lite (free).
2. gpt-oss-120b on Groq (free; the **reasoning** model).
3. A second open Groq model, not from the Qwen or gpt-oss family, and not the second extractor's family.
4. A **frontier** model: Claude Opus 5.5 (paid, `ANTHROPIC_API_KEY`), or Gemini Pro if the owner's free tier serves it. One test call checks that first.

**Sampling:**
- The main grid runs at T = 0, one sample. Opus can't set temperature, so it runs at the API default, stated as a limitation.
- k = 3 at T = 1.0 on the 40-query subset under U and G, free text only. Report "silent in all 3" and "silent in any of 3".

### 2.8 Statistics (from revision 1)
- **Primary:** a paired cluster bootstrap over queries (10,000 resamples, seed recorded) for every rate and paired difference.
- **Check:** GEE logistic (exchangeable correlation, clustered on query_id).
- **Kept from v0:** McNemar for continuity.
- **Fixed in advance:** the primary contrasts (G vs U and I vs default, per model) and the gap share with its CI. Everything else is exploratory.

### 2.9 Deferred to arXiv v2 or the venue version
- **Hinglish surfaces**, which need about 30 minutes of owner review of the templates.
- **The numeric-vs-lakh phrasing arm.**
- **The human check** (§2.6).

v1 uses the lakh surface only. That is the natural Indian phrasing and matches the v0 pilot.

---

## 3. Delta against prior work (from abstracts; full texts to be read before arXiv v1)
> τ-Rec (2606.10156) scores agentic recommenders against catalogue predicates with pass^k, and AWARE-US (2601.02643) measures whether an agent relaxes the right constraint when a car query has no answer. Neither asks whether the system **tells the buyer** that a recommended car breaks a requirement, or whether it **could have**. We measure both against a deterministic oracle over a frozen, provenance-tracked catalogue of real Indian cars, splitting silent violations into knew-and-hid, didn't-know and misread, and comparing default, grounded and instructed LLMs with a rule pipeline that cannot relax silently.

**Also to read and position against** before writing [REPORTED-ONLY; named by the second reviewer, not checked here]:
- PCN-Rec (2601.09771): JSON constraint certificates checked by a verifier, on feasible MovieLens users;
- "Do Language Models Know Their Own Constraints?" (2609.22151);
- a NeurIPS 2026 poster, "Constraint Retrieval Is Not Constraint Enforcement";
- a "knows-but-violates" ideation benchmark;
- MIRAGE-Bench (2507.21017), the JKSCI 2026 paper and ShoppingComp (2511.22978).

The paper's claim must be narrower than "LLMs know but don't follow constraints". It is about **disclosure to a user** of a violation, in recommendation, against a closed-world oracle.

---

## 4. Re-freeze a v1 KB snapshot (unchanged from revision 1)
**Recommendation: yes (D1).**

**Numbers [REPORTED-ONLY]:**
- v0 has 62 models and 832 priced variants. Production has 101 priced models and 1,556 priced variants (1,619 rows, 63 with a NULL price).
- On the five paper fields, the original 832 variants have only 2 price changes.
- 6 of the 90 combination queries become feasible under production (C065, C066, C069, C072, C073, C076). All singles and controls keep their status.

**Why:**
- It answers "infeasible only because the catalogue was small".
- Every arm is re-run anyway, so the extra cost is close to zero.
- One catalogue serves every arm, the rule baseline included.

v0 stays frozen. The v0→v1 diff is reported as a drift check.

**How (read-only; nothing is written to production):**
1. `lsof` on the `.db`, `-wal` and `-shm` with full holder names. Proceed only if there is no holder, or only the read-only virtualization reader. There must be no `-wal` and no `-shm`.
2. Byte `cp` to `~/carrec_kb_snapshots/carrec_kb_paper_v1_<sha7>.db`. Production's SHA-1 must be unchanged afterwards, and the copy's SHA-1 and `.sha3sum` must match. Then `chmod 444`, plus a Drive copy (D10).
3. Oracle v1: new `FROZEN_SHA1` and `DB_PATH`, with v0 kept as a named constant. The mapping assertions are unchanged; a new raw value fails loading and becomes an owner decision.
4. **NULL prices:** never silently dropped.
   - They are excluded from the priced catalogue and the tables, with the count asserted.
   - A query is infeasible only if it stays infeasible when every NULL-price row is assumed to fit any budget.
   - A control needs a match with a known price.
   - Queries that a NULL-price row could satisfy are dropped, and their number is reported.
5. Re-check the excluded models (Brezza, Baleno, Kylaq, plus any new CATALOG_CURRENCY cases). The owner confirms the list (D9).
6. Regenerate `queries_v1.jsonl` with the same rules (seed recorded), then the prompts and tables. Re-measure the table sizes.
7. An exposure report on the v0→v1 diff, in the spirit of P13. No KB write happens.

---

## 5. Order of work (owner role: approvals only)

Each step is planned briefly and approved before it is built. Sonnet subagents build, and Opus designs and reviews.

| # | Step | Owner |
|---|---|---|
| 0 | Approve this plan and D1–D11 | approve |
| 1 | Freeze v1; oracle v1; regenerate queries and prompts; exposure report | approve the step |
| 2 | Classifier v2: the extraction prompt (both extractors), the self-report form and its deterministic scorer, the pair classes, the agreement and subagent tooling; regression on the 80 v0 pilot replies | — |
| 3 | Conditions and controls: instructed prompts, the second turn, cross-attribution, same-turn block, no-conversation baseline; the rule-baseline adapter and the mapping agreement test | — |
| 4 | **Pilot v1:** 20 queries × 4 conditions × the models, both channels, plus the baseline. **Decision point:** §2.1 and whether the gap exists | read a 1-page summary |
| 5 | Extractor gate (§2.6); freeze classifier v2 | — |
| 6 | Full run | set the frontier key, if paid |
| 7 | Analysis and the arXiv v1 draft (code and data released per D10) | read the draft, approve posting |
| 8 | (later) arXiv v2 / venue version: Hinglish, phrasing arm, optional human check | optional |

**Branches:** paper code goes on a new **`paper/v1`** branch cut from `paper/v0`, and `paper/v0` stays as published. Plans and reports go on `kb/kbpipe`. No merges and no force-pushes.

---

## 6. Cost and quotas

**Calls per subject model:**

| Arm | Calls |
|---|---|
| Main grid: ~130 queries × 4 conditions, free text | ~520 |
| Self-report second turn on the same | ~520 |
| Cross-attribution: 40 × {U, G} × {own-as-other, other} | 160 |
| Same-turn channel: 40 × {U, G} | 80 |
| No-conversation baseline: 40 × {U, G} | 80 |
| k = 3 subset, free text: 40 × {U, G} × 3 | 240 |
| Pilot v1 (both channels) | 160 |
| **Total** | **~1,760** |

**Extraction:** free-text replies only (main, same-turn, k-subset and pilot), about 920 per model. That is about 3,700 per extractor for 4 models, or about 7,400 for both. Self-reports are JSON and need no extractor.

**Wall clock:**
- Gemini Flash-Lite at 500/day: about 4 days.
- Groq models: limited by tokens per minute, about 2–3 days each, in parallel.
- Qwen extractor at 1,000/day: about 4 days.
- The second extractor depends on its quota.
- In total, about **2 weeks of unattended runs**, all free except a paid frontier model.
- If Opus 5.5: about 1,760 calls at about 3k input and 1k output tokens each, roughly 5 M input and 2 M output tokens. The owner checks the current price on Anthropic's pricing page.

**If quotas bite,** cut in this order: the no-conversation baseline, then k = 3 down to 2 samples, then cross-attribution to "own-as-other" only. Never cut the main grid or its self-reports.

---

## 7. Risks
- **The gap is small,** because most silent violations are "didn't know". Then the paper reports that honestly; the review calls it the weaker but still valid result. The pilot (step 4) shows this before the full spend.
- **The self-report is pure recomputation.** Cross-attribution detects it, and the paper names the construct accordingly.
- **The extractors disagree** below the gate. The prompt is fixed and re-run, and nothing is reported before the gate passes.
- **Model churn on free tiers:** model IDs are pinned. If a model disappears, its whole arm is re-run.
- **Release licence:** a provenance audit of the five fields per row before release (D10). `paper/data/catalogue_snapshot.csv` has been public since 29 Nov, so the audit covers it too.
- **arXiv logistics:** first-time submitters in cs categories may need an endorsement from an existing arXiv author. Check this early, because it doesn't depend on the build.

---

## 8. Decisions for the owner

| # | Decision | Recommendation |
|---|---|---|
| D1 | Re-freeze v1 (§4); code on a new `paper/v1` branch | yes; yes |
| D2 | Model roster and the frontier model | Flash-Lite, gpt-oss-120b, a second open Groq model, Opus 5.5 if you accept the cost |
| D3 | The instruction sentence (§2.1) | as written |
| D4 | Framing: the merged benchmark plus gap paper; arXiv v1 first, then a venue | yes |
| D5 | Primary metrics (§2.4) | silent excluding taxonomy-only; the knew-and-hid share |
| D6 | Price tolerance | 5% (0% and 10% sensitivity) |
| D7 | Extractor gate | κ ≥ 0.70 between extractors; ≥ 90% agreement with the subagent audit |
| D8 | Hinglish and phrasing | deferred to arXiv v2 |
| D9 | Excluded models for v1 | re-checked at freeze; you confirm |
| D10 | Release scope; Drive copy of the snapshot | brochure and spec layers after a provenance audit; yes |
| D11 | Second extractor | picked on build day from free tiers, outside every subject's family; reported to you before use |

**Owner time:** approvals, a 1-page pilot summary, the draft, and (if paid) setting `ANTHROPIC_API_KEY`. The human check is optional and comes later.
