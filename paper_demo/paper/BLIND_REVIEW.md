# CIKM 2026 Demo Track: Review

**Submission:** CarRec: A Car Recommender That Says What It Could Not Do

## 1. Summary

The paper demonstrates CarRec, a live web recommender over 1556 variants (101 models, 12 brands) of new cars sold in India. English and Hinglish queries are parsed into hard constraints by rules, with an optional LLM fallback that must quote the query words it uses. The system's contract is to never silently violate a parsed constraint. Every result card meets each requirement, names what it misses inside a cost-ordered relaxation, or marks unknown data as "Not verified". Query terms it cannot filter on are shown back as "Didn't use". Optional LLM explanations are shown only if a deterministic, fact-citation checker passes them. The evaluation uses two author-written query sets (209 + 120), a 140-query explanation study and an LLM "blind reader".

## 2. Overall score

**Weak accept** (leaning borderline). **Confidence: 4/5.**

The system is well engineered and honest about its limits. The live demo works, and the scenarios in the paper reproduce. The research novelty is modest, though: the paper itself calls it "the combination", and most of the parts have clear prior art. The evaluation is also largely self-referential, with author/AI-written labels, the filter checked against its own parse, and an LLM judge. For CIKM the paper needs a sharper statement of why this combination advances the state of the art, and a comparison with the systems it criticises.

## 3. Strengths

- A clear, testable design principle ("never silently violate a stated requirement"), carried through parsing, filtering, relaxation, explanation and the UI. Figure 1 and Figure 2 make the contract concrete.
- Three-valued handling of missing specification data (met / known-false / unknown), surfaced to the user as "Not verified". This is a practically important and often-ignored failure mode in product search.
- Relaxation is transparent (Table 1, with costs given explicitly), and each car's violations are recomputed with their size ("Not met: Petrol, not diesel"; rupees over budget). The "drop one requirement instead" alternatives with model counts are a nice interaction touch (Fig. 2a).
- The LLM explanation gate is conservative and well specified (Sec. 4), and fails closed to a template.
- Code-mixed Hinglish input is handled. This is relevant to a large, underserved user population and gives the demo regional timeliness.
- A real, reproducible artefact: the live site, a public MIT repository with a `demo-v1` tag, and a video. The limitations paragraph is unusually candid (parse errors leak through, no user study, LLM reader, cold starts).

## 4. Weaknesses (most important first)

1. **No comparison with the systems the paper motivates against.** The introduction argues that LLM recommenders and chat assistants silently break constraints [2, 12]. Yet Sec. 5 never runs a single LLM assistant, or an existing Indian car portal's filter UI (CarWale/CarDekho-style faceted search), on the same queries. The only baseline is a strawman: "a fallback that keeps only the budget would have shown 44 and 33 unlabelled models" (Sec. 5). The comparison is deferred to a "companion study (in preparation)" (Sec. 6). The rubric asks explicitly "how it is compared with existing systems".
2. **The evaluation is largely self-referential.**
   - The query sets and labels were written "by the author with an AI assistant", and some labels were corrected after the first runs.
   - The second set "was then used while fixing the parser", so there is no held-out test set (Sec. 5).
   - "Filter errors 0" is measured against the system's own parse, so it is close to true by construction.
   - The explanation "blind reader" is an LLM (Claude), and the GenAI disclosure says the same assistant family also wrote the code and evaluation scripts. That reader is not independent.
   - None of the numbers involve real users.
3. **The novelty is incremental, and the novelty statement is hedged.** Every component has acknowledged prior art: compromise-driven retrieval [7, 8], minimal relaxation [3], verbalised relaxation [11], per-response disclosure [2], and an evidence-gated narration checker [1]. The contribution is defined as the combination (Sec. 1, Sec. 6). The paper does not argue what the combination enables that the parts do not, for example through an ablation or a user-facing consequence. "Unknown ≠ no" is also standard three-valued (NULL) semantics, so its novelty claim needs a sharper framing.
4. **The LLM explanations, the most "CIKM-modern" part, work worst exactly where they matter.** Only 54.4% of cars on relaxed answers pass the checker, and failure reasons were not recorded (Sec. 5). 7 of 50 blocked-car sentences were unsupported, while 43 of 50 were fine: the checker is whole-car all-or-nothing, so it discards a lot of sound text. On the two queries I ran live, I saw only template "Why this car" bullets and no numbered-citation LLM text. A demo visitor may not see the feature at all.
5. **The audience and the on-site demo plan are under-specified.** The paper never states who the intended CIKM audience is (IR/RecSys researchers? practitioners building constrained product search?). It also does not say what attendees will do at the booth beyond "six scenes in the video" reproduced by quoted queries (Sec. 3). Interaction options beyond the single text box and the "drop one requirement" buttons (multi-turn refinement? editing a parsed chip?) are not described.
6. **Table 2 is hard to reconcile, and some metrics are unexplained.**
   - Main set: 193 non-relaxed + 11 relaxed = 204 of 209 queries. It is unclear where the other 5 go, and whether the 4 "blank-data, disclosed" queries are inside the 193.
   - Second set: "Relaxed, truthfully labelled 9/9", but only 8 of the 11 "nothing fits" queries are "relaxed and labelled". This implies a relaxation that is not a "nothing fits" query, which the text does not explain.
   - "Paraphrase groups (Jaccard@5) 10 (1.000)" is never defined in the text.
7. **Robustness of the live system.** Free-tier cold start: one attempt timed out, and the site answered only after 37.3 s (Sec. 5). With explanations on, latency can grow by up to 4 s more. For a conference booth this is a real risk, and the paper should say how it will be mitigated.
8. **Presentation issues.**
   - References [7] and [8] contain leftover bibliographic-provenance notes ("DOI, title, booktitle and pages from the DOI resolver's BibTeX export; …").
   - [10] is dated 2026 with an arXiv 2511.* id.
   - Fig. 2 crops out the car name and price, so the cards cannot be checked against the catalogue.
   - The "Setup" sentence about tag `demo-v1` "adds only an evaluation-script change" is confusing.

## 5. Rubric check

| Rubric item | Verdict | Note |
|---|---|---|
| Intended audience | Partly | End users (Indian car buyers) are clear. The CIKM attendee audience and why they should care are not stated. |
| Innovative aspects | Partly | Listed clearly (unknown-as-unknown, per-car violation size, Didn't use, gated LLM text). Novelty is framed only as a combination. |
| Contribution to state of the art in CIKM topics | Partly | Relevant to constrained recommendation, explainability and LLM grounding. No argument or evidence of advance beyond the cited prior systems. |
| What the audience will experience | Partly | Three of six video scenes are described and reproducible on the live site. There is no booth/interaction plan. |
| Functionality supported | Met | Parsing, tri-state filter, relaxation, ranking, explanations and car pages are all described (Secs. 2–4). |
| User scenarios | Met | Relaxation, blank data and Hinglish/Didn't use, with exact queries (Sec. 3, Fig. 2). |
| Interface and interaction options | Partly | Chips, banners and "drop one requirement" buttons are shown. Other interactions (sort, compare, refining a parse) are not described. |
| Comparison with existing systems | Partly / weak | Related-work prose only. No empirical comparison with LLM assistants or existing car portals. |
| 4 pages + refs + GenAI disclosure; video | Met | Body ends on p. 4. The disclosure is present. The video link resolves (YouTube "CarRec Demo"). |

## 6. Questions for the authors

1. How does a mainstream LLM assistant, or an existing portal's faceted filter, behave on the 20 relaxation and 26 "nothing fits" queries? Even a small table of silent-violation rates would substantiate the motivation.
2. Can you reconcile the Table 2 row counts (209 vs. 193 + 11; 9 relaxed vs. 8 nothing-fits relaxed), and define "Paraphrase groups (Jaccard@5)"?
3. What are the checker's failure reasons on relaxed answers (54.4% pass)? Is it mostly the "fits the request" rule, which the relaxed cases are likely to trigger?
4. Why not gate per sentence rather than per car, given that 43 of 50 blocked sentences were sound?
5. Did any human check a sample of the 100 judged sentences, or of the parse labels? What is the agreement?
6. How were the Table 1 costs chosen? Were they validated with users (e.g., against AWARE-US-style preference data [5])?
7. When a query has a "Didn't use" term, the live site still says "All 8 meet every requirement". Is "convertible" a requirement the user stated? How should users read that banner?
8. How will cold starts and LLM latency be handled at the conference?

## 7. Concrete, minimal changes that would most raise my score (ranked)

1. **Add one small comparison table** (about 6 lines). Run 1–2 LLM assistants (and/or a portal filter) on the "nothing fits" and relaxation queries, and report silent violations, unknowns treated as "no" or "yes", and dropped terms. This single addition answers the rubric's comparison item and grounds the whole motivation.
2. **Add a short human validation.** Have one or two humans label a sample (e.g., 50 parse labels and the 100 explanation sentences) and report agreement with the LLM reader. In the abstract, say "an LLM reader", not "a blind reader".
3. **State the intended CIKM audience and the booth plan in 2–3 sentences.** Say what attendees will type or click, what they can vary, and how cold starts are avoided (keep-warm or a local fallback).
4. **Fix Table 2 accounting** so the rows sum to the totals, and define the Jaccard@5 paraphrase metric, or drop the row.
5. **Sharpen the novelty paragraph.** Say concretely what users or developers gain from the combination that no cited system offers. Even a one-line ablation helps, e.g. "without tri-state filtering, X of 26 'nothing fits' queries would return no cars".
6. **Clean the references** (the provenance notes in [7] and [8], and the year of [10]). Show the car name in at least one Fig. 2 card.

## 8. Possibly inaccurate or overclaimed

- **"a blind reader judged 99 of 100 checker-passed sentences supported" (Abstract).** The abstract does not say that the reader is an LLM. That appears only in Sec. 5, Limitations and the disclosure, and the reader is from the same model family that helped build the system. "Blind" overstates independence.
- **"the filter made no errors on the requirements it parsed" / "Filter errors 0" (Abstract, Table 2).** This is measured against the system's own parse, on labels the authors (with an AI) wrote and corrected after the first runs. It is close to tautological, not evidence of correctness against user intent.
- **"never shows a car that silently breaks one" (Abstract).** This holds only for parsed constraints. Sec. 5 reports 2 answers that did break a stated requirement, plus a Seltos query that forced an unneeded relaxation. The headline should carry the qualifier more visibly.
- **"To our knowledge, none of the systems we reviewed also keeps a missing value distinct from a 'no'…" (Sec. 1).** This is hedged, but three-valued handling of unknowns is standard, and incomplete-case handling exists in CBR recommenders. The claim may hold only for the conjunction of all features.
- **Cited explanations as a demonstrated feature (Sec. 3, "The other scenes show a cited explanation").** On two live queries I saw only template bullets and no numbered sources. On relaxed answers the paper's own pass rate is 54.4%. Visitors may rarely see the feature.
- **Table 2 counts.** The rows do not sum to the query totals, and the 9 vs. 8 relaxed counts on the second set are inconsistent (see W6).
- **"live site and offline gave identical results on 20 of 20" (Sec. 5).** This is plausible, but it was measured before the LLM explanations were switched on. With LLM text the outputs are by design no longer byte-identical.
- **Reference [10]** is listed as 2026 with an arXiv id from Nov 2025. This is a minor accuracy issue.

## Demo link and video

- **Live demo (https://carrec.onrender.com): worked.**
  - "7 seater diesel automatic under 8 lakh" reproduced Fig. 2a exactly: "We relaxed: any fuel type", the options "Without budget · 9 models" and "Without transmission · 1 model", one car (Nissan Gravite AMT, petrol) with "Not met: Petrol, not diesel", and "Meets 3 of 4 requirements".
  - "sunroof wali SUV 12 lakh ke andar convertible" reproduced Fig. 2c: "Under ₹12L / SUV / Sunroof / Didn't use: convertible", with 8 cars.
  - The first result took about 10–15 s to appear. I did not see LLM-written cited explanations on either query.
- **Video (https://youtu.be/5TtCZUljiKE):** the link resolves to a public YouTube video titled "CarRec Demo". I could not play it in my environment, so I did not verify its content or that it is 3 minutes long.
- **GitHub:** the repository is public, the MIT LICENSE is present and the `demo-v1` tag exists. The README gives run instructions.
