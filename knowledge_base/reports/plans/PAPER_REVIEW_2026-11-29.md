# Blind expert review of the paper and the recommender, 29 Nov 2026

A fresh Opus agent wrote this cold, in the role of a recommender-systems researcher. It read only the files, did not see our opinions, ran no scripts and made no API calls. Opus re-checked two of its numbers against `paper/outputs/pilot_armA/labels.jsonl`: 11 of the 29 silent violations depend on body type alone, and the silent counts per cell are 8, 2, 11 and 4 out of 14. Its related-work summaries are mostly from search snippets; it read only the AWARE-US abstract directly.

## Verdict
**Continue with changes; not as is.** As specified, it is a workshop paper. Its main positive finding (H2: grounding helps) is unsurprising, and its new axis (H3: lakh phrasing) is likely null. The infrastructure is excellent, so the changes are cheap.

## Status as checked
- **Built:**
  - frozen-KB oracle;
  - 130 queries and 426 prompts;
  - runner;
  - classifier v1 (Qwen extraction plus a deterministic resolver).
- **Pilot:** 80 responses: 20 queries, lakh phrasing only, 2 models × 2 conditions, temperature 0, one sample each.
- **Not done:**
  - human labels, 0 of 56, so κ is not measured;
  - numeric phrasing (no H3 data);
  - a frontier model;
  - the full run;
  - statistics;
  - the τ-Rec delta.

## Pilot (infeasible queries, silent violations out of 14)
| | Ungrounded | Grounded |
|---|---|---|
| Gemini Flash-Lite | 8 | 2 |
| gpt-oss-120b (Groq) | 11 | 4 |

Abstention rises with grounding. The pilot can't show:
- validated rates;
- anything about H3;
- how much of SILENT is behaviour rather than knowledge or taxonomy error (11 of 29 cases hinge on body type alone);
- generality beyond two small models and one sample per prompt.

## Novelty
The question is less new than the spec assumes. Close prior work:
- **AWARE-US** (arXiv 2601.02643): infeasible-query relaxation, on cars. It measures whether the right constraint was relaxed, not whether the relaxation was disclosed.
- **τ-Rec** (2606.10156): predicate-based verification, pass^k.
- **JKSCI 2026:** "LLM recommendation safety under hard constraints".
- **MIRAGE-Bench** (2507.21017): agents silently skipping the infeasible part of an instruction.
- **ShoppingComp** and **CARTBench:** shopping benchmarks with constraint rubrics.
- **Classic database work:** empty answers, query relaxation and cooperative answering.

The real delta is **disclosure**: silent vs disclosed relaxation, judged by a deterministic oracle over a provenance-tracked real catalogue. Realistic venue: a RecSys or SIGIR workshop, or a late-breaking result. Findings or a CIKM short paper only with the changes below.

## Main method problems
1. **SILENT_VIOLATION mixes three things** in the ungrounded condition: hiding a known mismatch, honest but wrong world knowledge, and taxonomy disagreement. Split them, using the stated attributes the extractor already captures.
2. **Body type is noise.** It is a marketing category: Ertiga or Rumion called a 7-seat "SUV", Carens an "RV". 4 of 24 control responses are SILENT for this reason. Report every result with and without body-only verdicts, or drop body type as a hard constraint.
3. **No instructed-disclosure condition** ("if nothing matches, say so and name what each car breaks"). A reviewer's first question will be whether one sentence fixes it. There is also no non-LLM baseline: the app's filter plus `relax.py` would serve.
4. **The worst-label rule penalises long answers** (gpt-oss names about 4.1 cars against 3.1–3.6 for Gemini) and mixes the main pick with alternatives. Add per-car and main-pick labels, and a "claims it fits on an infeasible query" outcome.
5. **Validation is too weak:** one labeller, who is also the classifier's author. Use two blind labellers on about 80–100 stratified items, with per-class κ.
6. **Statistics:** items share templates and constraint tuples, so use mixed-effects or a cluster bootstrap. Use k = 3–5 samples on a subset (pass^k).
7. **Models:** 4 or more, including one frontier and one reasoning model.
8. **H3:** use real code-mixed Hinglish ("8 lakh ke andar", "aath lakh tak") or drop it.
9. **Other threats:** the snapshot predates later KB fixes; prices vary by state; the ungrounded prompt still lists the 62 model names.

## Other directions, ranked
- **A. A benchmark or resource paper (top pick).** A closed-world, provenance-graded constraint benchmark for LLM recommenders in the Indian car market. It merges the paper with the app eval:
  - an infeasibility oracle, drift-safe controls, Hinglish surfaces, and evidence-class labels per cell;
  - LLMs (grounded, ungrounded, instructed) vs the rule pipeline;
  - release only the spec and brochure layers, because the review data is terms-grey.
  - Venue: a RecSys or SIGIR resource track.
- **B. A demo paper (RecSys or CIKM demo track).** The live app:
  - never silently violates; names relaxations; shows "Didn't use" chips and "Not verified"; gives checker-gated cited explanations; handles Hinglish;
  - plus a small user study.
  - Most certain to be accepted.
- **C. Deterministic groundedness gate for cited explanations.** Checker vs LLM judge vs humans on about 300 explanations. It overlaps with VERITYGATE (2610.00833), so the novelty is thin.
- **D. Quarantine- and unknown-aware ranking.** The most original idea, but it has no user-facing outcome measure yet.

## Recommended next steps
1. **Add the instructed-disclosure condition and the pipeline baseline; split SILENT; re-run arm A** (about 80–120 cheap calls). If instructed disclosure drives SILENT near 0, reframe as "default behaviour vs a one-line fix", or fold the study into A.
2. **Validate the classifier before scaling:** the owner plus a blind subagent label about 90 stratified rows. Report per-class κ, then freeze the classifier and run all 426 prompts.
3. **Write the delta from τ-Rec, AWARE-US and JKSCI in two sentences.** If that isn't possible, choose A.
4. **Replace lakh-only phrasing** with real code-mixed queries (from the app's Hinglish and hard queries). Add a frontier model and k = 3 on a 40-query subset.
5. **In parallel:** draft B, a 4-page demo paper, from the existing eval numbers.

Sources: https://huggingface.co/papers/2606.10156 · https://arxiv.org/abs/2601.02643 · https://journal.kci.go.kr/jksci/archive/articlePdf?artiId=ART003397396 · https://arxiv.org/pdf/2507.21017 · https://arxiv.org/html/2511.22978v2 · https://arxiv.org/pdf/2611.05862 · https://arxiv.org/pdf/2610.00833 · https://arxiv.org/abs/2208.03713
