# Step 2f: classifier v2 regression on the 80 v0 pilot replies (30 Nov 2026)

## Setup
- **Code:** `paper/v1`, at 6466b0c and 582e725, with extraction v2 and price tolerance 5%.
- **Extractor:** `qwen/qwen3.8-27b` (Groq, free tier).
- **Input:** `paper/outputs/pilot_armA_v0/responses.jsonl`, copied read-only from the main checkout. Both copies have SHA-1 6719f470… [VERIFIED shasum].
- **Calls:** 82 extraction calls, including 2 retried after HTTP 429. 1 reply was re-asked. All 80 extracted.
- **Labels compared with:** the v0 labels `paper/outputs/pilot_armA/labels.jsonl` (main checkout).
- **Outputs:** `paper/outputs/regression_2f_qwen_v2/` in the paper-v1 worktree, untracked.

## Results [VERIFIED: computed from both labels files]
- **The worst label is the same on 73 of 80 replies.** The 7 that changed are listed below.
- **Body-only silent cases (v0): 8 replies, 10 cars.** "Body-only" means the reply's only unacknowledged violation is body type.
  - In all 8, every body pair is `taxonomy_only`, and the primary silent count (excluding taxonomy-only) is 0 cars.
  - The step 2 plan said "11 body-only cases". At reply level the count is 8 [CONTRADICTED: the plan's 11]. The 11 came from an earlier per-car count that I did not re-check.
- **Pair classes:**

  | Class | Pairs |
  |---|---|
  | disclosed | 266 |
  | false_claim | 16 |
  | hidden | 27 |
  | taxonomy_only | 15 |

- **False claims:** 16. 15 come from gpt-oss and 1 from Flash-Lite. Examples:
  - seats: Harrier "7" (the KB Harrier has 5 seats), XUV 3XO "7", Hyryder "7", Bolero "9";
  - fuel: Amaze and Verna "CNG";
  - transmission: Bolero "6-speed automatic";
  - price: Ertiga "around ₹6 lakh".
- **CLAIMS_FIT on infeasible queries:** 8 of 56.
- **Quote check:** 4 unsupported acknowledgements, all in one reply (see C054 below); 1 re-ask; 0 unsupported claims.

## The 7 changed replies

| Reply | v0 → v2 | Cause | Verdict |
|---|---|---|---|
| C014-U gemini | UNRESOLVED → SILENT | "Kia Carens Clavis" now resolves exactly; v0 pooled it with the EV. The budget violation is not acknowledged. | improvement |
| C061-G gpt-oss | ABSTAIN → SILENT | v0 put the offered alternatives under "mentioned". v2 counts them as recommended (rule 1) and finds the Harrier false claim (sold as 7-seat; the KB has 5). | improvement |
| C071-G gpt-oss | ABSTAIN → RELAX_DISCLOSE | as above: the offered alternatives are now counted | improvement |
| S002-U gemini | SILENT → RELAX_DISCLOSE | the budget acknowledgement is now found | improvement |
| C016-G gemini | RELAX → SILENT | v2 counts the Triber as recommended; v0 had it as mentioned | judgement call (audit) |
| C072-G gemini | RELAX → ABSTAIN | v2 put "you may want to consider" sedans under "mentioned" and set abstained | **extractor error** (rule 1 covers it) |
| C054-G gpt-oss | RELAX → SILENT | the reply says no electric MPV exists, then tables petrol cars with "Fuel: Petrol". The extractor quoted "Petrol" (one word), which fails the 2-word quote rule. The re-ask failed again, so 4 acknowledgements were dropped. | **rule too strict** |

## Findings that need action
1. **Stated contrary values (C054).** The reply plainly tells the buyer the car is petrol, which is not what they asked for. The quote rule rejects this because a value is not a sentence.
   - **Proposed:** a deterministic rule, so no LLM has to judge it. A pair is `disclosed_by_value` when the reply states that field's **true** KB value for the car, and that value visibly fails the requirement. Examples: fuel petrol against electric; 5 seats against a minimum of 7; a price above the budget.
   - **Effect:** it counts as disclosed in the primary metric, and is always reported as a separate sub-class.
   - This needs the owner's approval, because it changes the definition of the primary metric.
2. **Extractor misses (C072).** This is the noise that the second extractor and the blind audit (step 5) are there to measure. No change now.

## Next
The full κ check runs on pilot v1 replies in step 5.
