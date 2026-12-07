# CIKM 2026 Demo Track: blind re-review after revision 2 (7 Dec 2026)

**Reviewer:** a fresh Opus subagent. It saw only the PDF built on 7 Dec (before the claim-audit wording fixes) and the public links: the live site, YouTube and GitHub.

**Score:** weak accept. **Confidence:** 4/5.
**Reason given:** the "never silently violate" contract is clear, demonstrable and suits a demo, and the paper is candid. But the LLM explanations could not be seen live, and the novelty is a combination of known parts.

## Strengths
- A crisp, testable principle, visible on every card. Fig. 2's three scenes reproduce live exactly.
- Tri-state missing values are well motivated. Table 3 makes the cost of each policy concrete: hidden models, empty pages, silent violations.
- The relaxation is transparent: a cost table, a named banner with drop-one alternatives, and per-car chips that are recomputed.
- Honest reporting: the second set is called a development set, parse errors are itemised, checker over-blocking is reported, and the 54.4% pass rate is disclosed.
- Hinglish is parsed directly into constraints.
- Public MIT code with the `demo-v1` tag, a video and a live site.

## Weaknesses (most important first)
1. **The live cited explanations fail.** The `/predict` response shows `rag.status: fallback`, http_error and "400 FAILED_PRECONDITION: User location is not supported for the API use". Every card showed only the template. The failure is not visible to the user.
2. **Evaluation independence:** self-written queries and labels, the second set used while fixing the parser, a judge from the same model family as the build assistant, and no user study.
3. **The portal comparison is a simulation** on the authors' catalogue. No real system or LLM assistant is compared; that is deferred to the companion study.
4. **The novelty is a combination.** The "none of the systems we reviewed" claim covers a small review.
5. **Not-verified can surface implausible cars:** for the sunroof hatchback under 5 lakh, an Alto K10, Celerio, S-Presso and Kwid. How unknown cars rank against "probably no" is not discussed.
6. **Didn't use fired on only one query.**
7. **Cold start:** about 50 s.

## Rubric
| Item | Verdict |
|---|---|
| Audience | Met |
| Innovative aspects | Partly |
| CIKM contribution | Partly |
| Audience experience | Met |
| Functionality | Met |
| Scenarios | Met |
| Interface | Partly: the cited-explanation UI is not in a figure and is not live |
| Comparison | Partly: simulated only |

## Changes ranked by impact on the score
1. Fix the live explanation path and show a cited card in a figure; say so in the UI when the call fails.
2. A small user study, 8–12 people, comparing the card with silent relaxation.
3. A human annotation subset, with agreement reported.
4. At least one real LLM assistant on a subset of queries.
5. Evaluate how Not-verified cars are ranked.

## Possibly overclaimed
- "never shows a car that silently breaks one": this holds relative to the parse; the abstract should carry the qualifier.
- The LLM-explanation feature as a working part of the demo.
- "blind LLM reader": it comes from the same model family.
- The §1 claim to measure "what each part adds" (fixed in the audit pass).
- **Repo inconsistencies:**
  - the README has 181 (94%) where Table 2 has 182 (94.3%);
  - the README calls the set "Held-out";
  - the README gives the export date as 21 Nov, where the paper and site say 22 Nov;
  - the repo description mentions used cars.

## What was checked
- **Live site:** the cold start, all three Fig. 2 queries (each matches), and the data date.
- **Video:** the page exists ("CarRec Demo", 3:00), but the content was not watched.
- **GitHub:** public, MIT licence, the `demo-v1` tag, and `eval/`.
