# How CarRec differs from the related work

- This table is built only from `NOTES.md` (written 2026-11-30). Section references are in that file.
- Columns:
  - **(a)** per-item label naming the broken requirement and by how much, shown to the end user
  - **(b)** a missing value shown as unknown, distinct from "no"
  - **(c)** when nothing fits, the relaxation is named to the user
  - **(d-live)** deployed or live system (a downloadable toolkit or benchmark counts as "no" here and is marked separately)
  - **(e)** generated explanations or claims checked against evidence at run time
  - **(f)** code-mixed or non-English queries
- Values: yes / partial / no. "Partial" is explained in the notes column.

| # | Paper | (a) | (b) | (c) | (d-live) | (e) | (f) | Notes on the "partial" values |
|---|---|---|---|---|---|---|---|---|
| 1 | MACS (2026, arXiv) | partial | no | **yes** | no | partial | no | (a) relaxation is disclosed for the whole response, not per item, and without amounts; (e) prices and pros/cons come from the DB, but the LLM narrative is not checked |
| 2 | VERITYGATE (GroundLM 2026) | no | no | no | no | **yes** | no | (e) deterministic, but checks only the declared claim fields (schema level) |
| 3 | AWARE-US (2026, arXiv) | no | no | partial | no | no | no | (c) picks and records the relaxed constraint; telling the user is not described in the text |
| 4 | τ-Rec (RecSys 2026) | no | no | no | no | no | no | it abstains on impossible tasks; items missing fields are dropped; deterministic scoring is evaluation only |
| 5 | PCN-Rec (2026, arXiv; LARS@WWW'26 per the paper) | no | no | no | no | partial | no | (e) checks certificate claims about slate constraints, not the explanation prose |
| 6 | MIRAGE-Bench (2025, arXiv) | no | no | no | no | no | no | uses an LLM judge for evaluation only |
| 7 | ShoppingComp (2025/26, arXiv) | partial | partial | no | no | no | no | (a) per-product Yes/No check-list is an output format of the benchmark, not a user interface; (b) "Unable to Determine" exists only in the judge |
| 8 | RecAI (WWW'24 demo) | no | no | no | no (public toolkit) | no | no | uses an LLM judge for explanation quality |
| 9 | CRSLab (ACL'21 demo) | no | no | no | no (public toolkit) | no | partial | (f) includes Chinese datasets; no code-mixing |
| 10 | Kulkarni et al. (SIGIR eCom'22) | no | no | no | **yes** (Flipkart) | no | **yes** (Hinglish) | |
| 11 | Jannach (AI Comm. 2009) | partial | no | **yes** | **yes** (Advisor Suite, commercial) | no | no | (a) a per-product relaxation is computed internally but deliberately not shown per item, and has no amounts |
| 12 | Schubert, Felfernig & Mandl (ICAIS 2009) — **wrong paper for the brief** | no | no | no | no | no | no | conflict-set algorithm on laptops; not the requested car-configuration paper |
| 13 | Varges et al. (SIGdial 2006) | no | no | **yes** | no (user study) | no | no | (c) "I found no X. However, there are N Y"; constraints are verbalised for the result set |
| 14 | McSherry, *Explanation in Recommender Systems* (AI Review 2005), covering First Case (ICCBR 2003) and ShowMe (2004) | **partial** | no | partial | no (research prototypes) | no | no | added by Opus after the review, see NOTES §14. (a) First Case explains a recommended case by the query attributes it differs on ("differs from your query only in processor speed and monitor size"); attributes are named, amounts are not. (c) ShowMe names the feature combinations with no match. Missing values are not discussed |
| — | **CarRec (per the brief)** | yes | yes | yes | yes | yes (deterministic checker) | yes (Hinglish) | not verified by me; taken from the system description I was given |

## Does any paper already combine (a) per-item violation labels, (b) unknown-as-unknown and (c) a named relaxation in a live system?

**No, not among the papers reviewed here.**

- No paper has (b) as a feature shown to users at all. ShoppingComp's "Unable to Determine" exists only inside its LLM judge. τ-Rec removes items with missing fields.
- **Per-item mismatch explanation is prior art.** McSherry's First Case (ICCBR 2003, described in the 2005 survey, §14) already tells the user which query attributes a recommended case differs on. CarRec cannot claim (a) on its own.
  - No reviewed paper shows the **size** of each violation per item (e.g. "₹40,000 over budget").
  - MACS discloses loosened constraints for the whole response only. Jannach computes per-product failed-constraint sets but argues against showing them per item.
  - ShoppingComp's per-requirement Yes/No list is a format for scoring the benchmark, not an interface.
- (c) is well established. Varges 2006, Jannach 2009 (deployed) and MACS 2026 all name the relaxation to the user. **CarRec cannot claim novelty for (c) on its own.**
- (d-live) appears only in Jannach (commercial Advisor Suite deployments) and Kulkarni (Flipkart). Kulkarni is the only paper with code-mixed (Hinglish) handling, and it translates queries for keyword search; it does not parse them into constraints.
- (e) is closest in VERITYGATE: deterministic gates on cited evidence ids, entities and numbers, with filtering and a suggested template fallback. It is offline, schema-level only, and limited to credit cards. It has no claim types for absence, fit or safety.

## Proposed two-sentence novelty statement (revised by Opus on 30 Nov after reading McSherry 2005)

> Naming a relaxation (Varges 2006; Jannach 2009; MACS 2026) and listing an item's mismatched attributes (McSherry's First Case, 2003) are established. To our knowledge, none of the systems we reviewed also keeps a missing value distinct from a "no" and shows it to the user ("Not verified"), states how far each shown item misses each requirement, reports the query terms it could not use, and gates LLM explanations with a deterministic, fact-cited checker; CarRec combines these in a live, provenance-backed recommender for new cars in India that accepts English and Hinglish.

**Wording rule for the paper:**
- Claim only the **combination**, and **"not verified" as a user-facing outcome**: no reviewed paper shows unknowns to users.
- Never claim per-item mismatch explanation or named relaxation as new.
- Cite McSherry 2003/2005, Varges 2006, Jannach 2009 and MACS as the line CarRec builds on.

### Claims in that statement I am unsure of

1. **"In the work we reviewed"** is essential and should stay.
   - The coverage is 12 papers that matched the brief, plus one search.
   - That search found no 2024–2026 demo-track paper with these features, but one search is not exhaustive.
   - I did not search industrial systems (e.g., CarWale/CarDekho filter UIs, Amazon/Flipkart product comparison) or the wider critiquing/constraint-based recommender literature, e.g., McSherry 2004/2005 "explanation of retrieval mismatches" and "incremental relaxation", which Jannach cites as [14], [15] and [17].
   - **Checked on 30 Nov:** McSherry's survey does describe per-item mismatch explanation (First Case), so (a) is no longer claimed on its own. The 2003 workshop paper itself ("Explanation of retrieval mismatches…") was not found online, and Hammond et al.'s Car Navigator (1996) is known only through the survey. Both are cited only through it.
2. **CarRec's features** were stated in the reader's brief. Opus has since checked them in the code (`services/recsys/relax.py`, `filter_v2.py`, `ignored.py`, `rag_explain.py`) and on the live site (steps 1–3, `paper_demo/results/`).
3. **The "minimal relaxation" wording overlaps with Jannach (minimal/optimal relaxations) and MACS (least-critical first).** The novelty is the *combination* with per-item labels and unknown handling, not relaxation itself.
4. **The paper intended as item 12 (Felfernig & Schubert, the car configuration example) was not reviewed**, because the PDF supplied is a different paper. If that paper presents per-item diagnoses or repairs to users, it could affect claim (a) or (c).
5. **AWARE-US Fig. 1 and the MACS UI figures were not inspected as images.** If either shows per-item violation chips, the "partial"/"no" entries for (a) would need revisiting.
