# Related-work notes for the CarRec demo paper

- Date written: 2026-11-30. All sources accessed 2026-11-30.
- Method: each paper was fetched from its primary source (arXiv HTML of the latest version, ACL Anthology PDF, or the PDF URL given in the brief) and read as text. The main body was read in full for every paper. Exceptions are noted per paper (MIRAGE-Bench: appendix skimmed; ShoppingComp: appendix partly read). Figures that are images were not inspected unless the text describes them; where a figure might matter, this is said.
- Tables and numbers that the arXiv HTML renders as math were recovered from the HTML `alttext` or from the abstract page.
- Questions asked of every paper, with section or page references:
  - (a) Does it show the end user, for each recommended item, which stated requirement that item breaks (and by how much)?
  - (b) Does it treat a missing attribute value as unknown (not as false) and show that to the user?
  - (c) When nothing fits, does it name the relaxation to the user?
  - (d) Is it a deployed or live system, or a public demo? What data and domain?
  - (e) Does it gate generated explanations or claims against evidence, and how?
  - (f) Does it handle code-mixed or non-English queries?
  - (g) What was evaluated, how, and what are the headline numbers?
- "No / not described" means the paper does not do it or does not say so. I did not guess.
- Quotes: at most one per paper, under 15 words.
- CarRec facts used below come from the brief I was given. I did not verify them against the code.

---

## 1. MACS

- **Citation:** Juli Huang, Hannah Clay, Sajjad Beygi, Thomas Sarda, Negin Golrezaei, Amin Saberi. *MACS: A Hybrid Multi-Agent Framework for Reliable Conversational E-Commerce Recommendation.* arXiv:2608.14068, 2026.
- **Read:** https://arxiv.org/html/2608.14068 (v1, 14 Aug 2026, the only version). Full text read, including appendices A and B. The figures are images; I relied on their captions.
- **Summary:** MACS splits a shopping assistant into two parts. An LLM "shopping agent" rewrites, routes and extracts slots. A deterministic "merchant agent" runs SQL hard-constraint filtering, brand exclusion, knowledge-graph lookups and progressive relaxation over a fixed catalogue. A typed, session-persistent slot dictionary carries constraints across turns, including budget overwrites and exclusion reversals. Evaluation combines SQL-checked constraint metrics with G-Eval (GPT-4o-mini) scores of response quality. The comparison is against GPT and Gemini given the same injected catalogue.
- **(a) Per-item violation shown?** Partial. Products returned are meant to satisfy the current constraints (§4.2, §5.3). When relaxation happens, the disclosure covers the whole response: it says which constraints were loosened (§5.4). It is not a per-item label, and it does not say "by how much".
- **(b) Missing = unknown?** No / not described.
- **(c) Relaxation named when nothing fits?** Yes. Relaxation runs when fewer than 3 results remain. It drops the least-critical optional specification constraint first and never relaxes price ceilings or brand exclusions. Quote (§5.4): "the response explicitly discloses which constraints were loosened". The disclosure score on 8 catalogue-impossible queries was 0.925 (6/8 explicit; Table 7).
- **(d) Live/demo? Data?** No public deployment is described; it is a research prototype. Data: a consumer-electronics catalogue of 21,000+ items, including 1,490+ laptops with 12 specification fields (§5.2). The paper says it does not claim generalisation beyond this domain (Table 3 note; Limitations).
- **(e) Explanations gated?** Partial. Comparison pros/cons, delivery options and prices come from the relational store, not from the LLM (Fig. 2 caption, §5.4). The LLM recommendation narrative is not checked at run time. G-Eval is used only for offline scoring.
- **(f) Code-mixed / non-English?** No.
- **(g) Evaluation:**
  - Single-turn: 140 queries. Pass rate: MACS 87.1%, GPT+Catalog 72.1%, Gemini+Catalog 68.6%. MACS brand compliance 1.000.
  - Expanded set: 225 queries, MACS only, 85.3% pass.
  - Multi-turn: 10 scripted scenarios, macro Pass@5 72% vs 56% / 52%. Exclusion reversal 100% vs 20% / 0%.
  - Ablations: no-session drops Pass@5 to 52%; no-SQL drops brand score from 1.000 to 0.684.
  - All queries were authored by the team. There was no human evaluation.
- **Closest overlap with CarRec:** deterministic constraint enforcement plus a minimal, disclosed relaxation that never relaxes price or brand exclusions, but the disclosure covers the whole response, not each item, and missing values are not treated as unknown.

## 2. VERITYGATE

- **Citation:** Sachin Gupta. *VERITYGATE: A Four-Gate Schema-Level Faithfulness Framework and Paired Benchmark for Grounded LLM Narrations over Structured Evidence.* Proc. 1st Workshop on Grounding Language Models (GroundLM 2026), ACL, pp. 56–71, Budapest, Oct 2026. Also arXiv:2610.00833.
- **Read:** https://arxiv.org/html/2610.00833 (v1, 30 Sep 2026). Full text read, including appendices A–F. I confirmed the ACL Anthology entry and BibTeX at https://aclanthology.org/2026.groundlm-1.5/. I downloaded the Anthology PDF but did not read it separately from arXiv v1.
- **Summary:** A deterministic backend (a MILP for credit-card portfolios) emits typed evidence. An LLM narrator must return claims as JSON, with the evidence ids, entities and number strings each claim cites. Four set-membership and type-rule gates check those declared fields: evidence exists, entity is allowed, number string is allowed, and claim type cites the required evidence type. Failing claims are dropped ("permissive emission"), with one optional repair pass. The benchmark has 900 instances per setting across 3 LLMs, with paired grounded and ungrounded variants.
- **(a)** No.
- **(b)** No.
- **(c)** No.
- **(d)** No. All runs were offline in local environments, on parametric profiles in the credit-card domain. The Ethics section states that no production system was involved.
- **(e) Explanations gated?** Yes, deterministically: four gates over *declared* claim fields, with no LLM in the check (§3.2). The author says the guarantee is schema-level, not prose-level. Quote (abstract): "it does not verify every fact in the prose". Two weaknesses are documented (App. A): exact-string matching wrongly rejects 2400.0 when 2400.00 is allowed, and a claim whose cited fields are empty passes. §5 suggests a "deterministic template fallback" when nothing survives.
- **(f)** No.
- **(g) Evaluation:**
  - Before repair, 80.3% of GPT-4o-mini claims and 47.9% of Sonnet 4.6 claims fail.
  - One repair pass raises survival from 19.7% to 28.0% (mini) and from 52.1% to 54.3% (Sonnet).
  - Gate 4 (claim type) causes 97–100% of the remaining failures.
  - A counterbalanced GPT-4o judge picked slot A in 83% of calls and preferred the ungrounded prose.
  - Rater studies: 3 raters × 25 items. Gates 1–3: 74% mean pairwise agreement. Gate 4: 88% majority agreement with the verifier.
- **Closest overlap with CarRec:** deterministic checking of LLM explanation claims against cited evidence ids, numbers and entities, with filtering or fallback, but the domain is offline credit cards, the checks are schema-level only, and there are no claim types for absence, fit or safety.

## 3. AWARE-US

- **Citation:** Mehmet Kurmaz. *AWARE-US: Preference-Aware Infeasibility Resolution in Tool-Calling Agents.* arXiv:2601.02643, 2026.
- **Read:** https://arxiv.org/html/2601.02643 (v2, 1 Mar 2026, the latest). Full text read, including appendices A.1–A.6. Figure 1 is an image that "illustrates" a desired versus undesired conversation; I did not inspect the image.
- **Summary:** The paper frames "preference-aware resolution". When a fully specified structured query returns nothing, the agent should relax the constraint the user cares least about, inferring importance from the dialogue. It compares three LLM importance methods (local weighting, global one-shot weighting, pairwise ranking) against greedy and formal-solver baselines. It releases a persona-grounded car-query benchmark of about 120 instances in three settings, and trains Qwen3-8B with SFT followed by DPO.
- **(a)** No.
- **(b)** No. A user's "no preference" becomes a null constraint (App. A.4). Missing *item* attributes are not discussed.
- **(c) Relaxation named?** Partial. The method picks and records which constraint to relax, and the evaluation scores "relax match". Whether the relaxation is stated to the user is not described in the text; Fig. 1 may show it, but I did not inspect it.
- **(d)** No. This is a benchmark and offline experiments. Data: a public tabular US car catalogue cited as CooperUnion (2016), with attributes Make, Vehicle Style, Transmission, Driven_Wheels, MSRP and MPG (§3).
- **(e)** No.
- **(f)** No.
- **(g) Evaluation:** Settings S1 (41), S2 (41) and S3 (40). Models: Qwen3-8B, Gemma-2-9B and Llama-3-8B. Metrics: slot completion, SAT/UNSAT, relax match, and car match given correct relaxation.
  - Abstract: local weighting with SFT+DPO aligns best with user preferences (48%), and global weighting gets the highest correct-relaxation accuracy (56%).
  - Table 5, trained Qwen: local car match 36% → 48%; global relax match 40% → 56%.
  - The formal-solver baseline reaches near-100% feasibility but low oracle agreement (e.g., 14.6% relax match on S1 with Qwen).
- **Closest overlap with CarRec:** relaxing constraints in a car catalogue when nothing fits, but the choice is preference-weighted and LLM-inferred, it is evaluated offline, and the paper does not describe per-item labels or unknown-value handling.

## 4. τ-Rec

- **Citation:** Bharath Sivaram Narasimhan, Karthik R Narasimhan. *τ-Rec: A Verifiable Benchmark for Agentic Recommender Systems.* Proc. 20th ACM Conference on Recommender Systems (RecSys '26), pp. 915–919, 2026. Also arXiv:2606.10156.
- **Read:** https://arxiv.org/html/2606.10156 (v3, 24 Jul 2026, the latest). Full text read. Venue and pages come from Crossref for DOI 10.1145/3773078.3831847.
- **Summary:** A τ-bench-style benchmark for conversational recommender agents. A simulated user (GPT-5 mini) holds constraints tagged volunteer, on_ask or hidden. The agent uses catalogue tools and must call a recommend tool. Success is checked deterministically against typed catalogue predicates and seven policy checks; one is "transparency", meaning abstain on impossible tasks. Reliability is reported as pass^k.
- **(a)** No. This is an evaluation benchmark, and the agent's interface is not designed by the paper.
- **(b)** No. Quote (§3.1): "Items missing any required field are dropped". So missing values are removed from the catalogue, not shown as unknown.
- **(c)** No. Five of 60 tasks have no valid item. The policy expects the agent to *abstain* rather than relax (§3, §3.2).
- **(d)** No. A public benchmark with code and data on GitHub. Data: 153 TMDB movies from 2025–2026.
- **(e)** No run-time gating of explanations. Scoring of the recommendation is deterministic (zero LLM calls), but it is evaluation only.
- **(f)** No.
- **(g) Evaluation:** 9 configurations (6 model families), 60 tasks × 4 trials. The best pass^1 is 0.571 (DeepSeek V4 Flash, max thinking). The best pass^4 is 0.383 (high thinking); the abstract's "35% at pass^4" refers to another configuration. Pass rates fall sharply from volunteer to hidden constraints: for DeepSeek V4 Flash, 0.846 → 0.200.
- **Closest overlap with CarRec:** deterministic predicate checks of recommendations against stated constraints, plus an explicit "impossible request" case, but it is a benchmark that abstains rather than relaxes and drops items with missing fields.

## 5. PCN-Rec

- **Citation:** Aradhya Dixit, Shreem Dixit. *PCN-Rec: Agentic Proof-Carrying Negotiation for Reliable Governance-Constrained Recommendation.* arXiv:2601.09771, 2026. The paper's first page says it is for the LARS Workshop at The Web Conference 2026 (WWW '26 Companion). I did not find a DOI or page numbers to confirm this.
- **Read:** https://arxiv.org/html/2601.09771 (v1, 14 Jan 2026, the only version). Full text read. Several numbers are rendered as math in the HTML, so I took them from the arXiv abstract page.
- **Summary:** An MF/CF recommender produces a candidate window (W = 80). Two LLM agents argue: a User Advocate for relevance and a Policy Agent for governance constraints (long-tail exposure, genre diversity). A mediator LLM proposes a top-N slate plus a JSON certificate. A deterministic verifier recomputes the constraints from the slate. If they fail, a deterministic constrained-greedy repair runs, and the trace is logged for audit.
- **(a)** No. The constraints are per-slate platform governance rules, not user requirements per item.
- **(b)** No.
- **(c)** No. Infeasible users, where no compliant slate exists within W, are separated out and reported (§2.2). Relaxation is mentioned only as something future work could do.
- **(d)** No. Offline, on MovieLens-100K.
- **(e)** Partial. The *certificate's* constraint claims are recomputed deterministically by code. The authors say natural-language rationales are not verified. Quote (§6.2): "it does not automatically guarantee that explanations are faithful".
- **(f)** No.
- **(g) Evaluation:** Pass rate on feasible users (n = 551, W = 80) is 98.55%, versus 0.000 for a single-LLM baseline in Table 1. NDCG@10 is 0.403 vs 0.424, and the abstract reports p < 0.05. The significance procedure is only sketched ("e.g., paired bootstrap").
- **Closest overlap with CarRec:** the LLM proposes and deterministic code verifies before anything is shown, but the paper applies this to slate-level governance constraints, not to user requirements or explanation text.

## 6. MIRAGE-Bench

- **Citation:** Weichen Zhang, Yiyou Sun, Pohao Huang, Jiayue Pu, Heyue Lin, Dawn Song. *MIRAGE-Bench: LLM Agent is Hallucinating and Where to Find Them.* arXiv:2507.21017, 2025.
- **Read:** https://arxiv.org/html/2507.21017 (v1, 28 Jul 2025, the only version). Main body read in full. Appendix A (per-setting construction) was skimmed, with A.3 "Unachievable Goal States" read in full. Appendix B was skimmed. Table 6 (per-setting results) was garbled in the HTML extraction, so I report only the overall numbers stated in the text.
- **Summary:** A taxonomy of agent hallucination: actions unfaithful to task instructions, to the interaction history, or to environment observations. There are six risk settings, among them out-of-scope queries, unachievable goal states and ill-specified instructions. Test cases are frozen "contextual snapshots" from WebArena, WorkArena, TheAgentCompany, SWE-bench, OSWorld and τ-bench. An o4-mini judge scores each next action as faithful (2), incomplete (1) or hallucinated (0).
- **(a)** No.
- **(b)** No. Related, though: in the unachievable-goal setting the faithful behaviour is to report infeasibility (e.g., a missing field) rather than invent it (App. A.3).
- **(c)** No.
- **(d)** No. A benchmark with code and data on GitHub; web, office and software-agent environments.
- **(e)** Evaluation only, with an LLM judge (o4-mini). There is no run-time gating.
- **(f)** No.
- **(g) Evaluation:**
  - 12 LLMs. Utility scores are mostly below 0.6 and hallucination rates are often above 0.3.
  - GPT-4o-2024-11-20: US 0.569, HR 0.339. Gemini-2.5-flash: US 0.586, HR 0.308. Qwen2.5-32B: US 0.581, HR 0.324.
  - Judge against human labels on 160 samples: accuracy 0.756–0.769.
- **Closest overlap with CarRec:** it names, as a failure mode, inventing facts the context does not support and not reporting infeasibility, which CarRec's checker and "Not verified" chip target, but it is an agent benchmark judged by an LLM, not a recommender.

## 7. ShoppingComp

- **Citation:** Huaixiao Tou, Ying Zeng, Yuemeng Li, Cong Ma, Muzhi Li, Minghao Li, Weijie Yuan, He Zhang, Kai Jia. *ShoppingComp: Are LLMs Really Ready for Your Shopping Cart?* arXiv:2511.22978, 2025 (v2 dated Feb 2026).
- **Read:** https://arxiv.org/html/2511.22978 (v2, 8 Feb 2026, the latest). Main body read in full (§1–8). Of the appendices I read B (partially), D and F (prompts); I skimmed C and E.
- **Summary:** A benchmark of 145 instances and 558 scenarios, curated by 35 experts, covering open-world product retrieval, expert-level report generation and safety-trap questions. Each instance has rubrics, human-verified product lists and evidence. Scoring uses AnswerMatch P/R/F1 plus rubric-level LLM judges (Gemini-2.5-Pro with Google Search) for SoP, rationale validity, scenario coverage and safety pass rate.
- **(a)** Partial, and on the benchmark side only. The answer prompt asks the *model under test* to output, per candidate product, a check_list of atomic requirements with `is_satisfied` Yes/No (App. F.1). This is an output format for evaluation, not a user-facing interface, and it has no "by how much".
- **(b)** Partial, on the evaluator side only. The SoP judge may answer "Unable to Determine" when evidence is insufficient (App. F.2.1). The system under test is not required to surface unknowns.
- **(c)** No. If nothing fits, the answer prompt says the "best" list should be empty (App. F.1).
- **(d)** No. A benchmark with code and data on GitHub; open-web products across 11 Amazon categories.
- **(e)** Evaluation only, with a search-grounded LLM judge. Judge-human agreement: Product Verifier 81% at rubric level and 84% at question level; Report Verifier 94.5% and 75.6%.
- **(f)** No. Multilingual settings are listed as future work (§6).
- **(g) Evaluation:** AnswerMatch-F1 is 17.76% for GPT-5.2 and 15.82% for Gemini-3-Pro, against 30.02% for human experts. Safety pass rate is below 40% for models (GPT-5.2 35.42%) against 77.08% for experts.
- **Closest overlap with CarRec:** per-product, per-requirement satisfied/not-satisfied judgements and an "Unable to Determine" outcome, but only as benchmark scoring formats, not as labels shown to users.

## 8. RecAI

- **Citation:** Jianxun Lian, Yuxuan Lei, Xu Huang, Jing Yao, Wei Xu, Xing Xie. *RecAI: Leveraging Large Language Models for Next-Generation Recommender Systems.* Companion Proceedings of the ACM Web Conference 2024 (WWW '24 Companion, demo track), pp. 1031–1034. DOI 10.1145/3589335.3651242. Also arXiv:2403.06465.
- **Read:** https://arxiv.org/html/2403.06465 (v1, 11 Mar 2024, the only version). Full 4-page text read. Pages come from Crossref.
- **Summary:** An open-source toolkit with five parts:
  - Recommender AI Agent (InteRecAgent): an LLM plans tool use. Hard conditions go through SQL and soft conditions through embedding matching.
  - RecLM-emb and RecLM-gen: fine-tuned language models.
  - Knowledge Plugin (DOKE): domain knowledge added to the prompt.
  - RecExplainer: an LLM used as a surrogate to explain embedding models.
  - Evaluator: NDCG/Recall, a GPT-4 user simulator, and GPT-4-judged explanations and chit-chat.
- **(a)** No.
- **(b)** No.
- **(c)** No.
- **(d)** Partial. A public open-source toolkit in a demo track. No live user-facing deployment is described. The examples are on a gaming platform; data details are deferred to cited papers.
- **(e)** No run-time gating. Explanations are evaluated by an LLM judge (GPT-4) for informativeness, persuasiveness and helpfulness (§6).
- **(f)** No.
- **(g) Evaluation:** No numbers are reported in this paper. Results are deferred to the cited component papers; the paper says a fine-tuned 7B Llama-2 can beat GPT-4 at item ranking (§3.2).
- **Closest overlap with CarRec:** it separates hard conditions (SQL) from soft ones in an LLM recommender agent, but it does not show violations, unknowns or relaxations to users, and it does not gate explanations.

## 9. CRSLab

- **Citation:** Kun Zhou, Xiaolei Wang, Yuanhang Zhou, Chenzhan Shang, Yuan Cheng, Wayne Xin Zhao, Yaliang Li, Ji-Rong Wen. *CRSLab: An Open-Source Toolkit for Building Conversational Recommender System.* ACL-IJCNLP 2021 System Demonstrations, pp. 185–193. DOI 10.18653/v1/2021.acl-demo.22. Also arXiv:2101.00939.
- **Read:** I read both versions in full: the ACL Anthology PDF (https://aclanthology.org/2021.acl-demo.22.pdf, 9 pp.) and arXiv v1 (https://arxiv.org/html/2101.00939). The ACL version reports 19 models where arXiv v1 reports 18. The ACL version adds §4.3, Performance Evaluation on TG-ReDial, whose results are given only on GitHub.
- **Summary:** A modular PyTorch toolkit for conversational recommenders. It unifies 6 human-annotated datasets (ReDial, TG-ReDial, GoRecDial, DuRecDial, INSPIRED, OpenDialKG) and 19 models across recommendation, conversation and policy subtasks. It provides standard automatic metrics (Hit/MRR/NDCG, BLEU, Distinct, etc.) and a human-machine chat interface for qualitative testing.
- **(a)** No.
- **(b)** No.
- **(c)** No.
- **(d)** Partial. An open-source toolkit with a local interaction interface; no live service. Domains: movies, music and books.
- **(e)** No.
- **(f)** Partial. It includes Chinese datasets (TG-ReDial and DuRecDial, with CN-DBpedia and HowNet knowledge graphs; Table 1). It does not handle code-mixed text.
- **(g) Evaluation:** No result tables in the paper. The ACL §4.3 reports that GNN and pre-training models perform well on TG-ReDial and points to GitHub for the numbers.
- **Closest overlap with CarRec:** both are demo-track conversational recommender systems with a chat interface, but CRSLab is a research toolkit with none of the constraint-transparency features.

## 10. Kulkarni et al. (code-mix search query translation)

- **Citation:** Mandar Kulkarni, Soumya Chennabasavaraj, Nikesh Garera. *Study of Encoder-Decoder Architectures for Code-Mix Search Query Translation.* arXiv:2208.03713, 2022. The venue is confirmed on the SIGIR eCom'22 accepted-papers page (https://sigir-ecom.github.io/ecom2022/accepted-papers.html, item 6); the arXiv record itself has no venue comment.
- **Read:** https://arxiv.org/html/2208.03713 (v1, 7 Aug 2022, the only version). Full text read. Table values come from the HTML `alttext`.
- **Summary:** Flipkart found that about 21% of its search queries are Hinglish (Hindi words in Latin script). It translates them to English with fine-tuned English-pretrained encoder-decoders (BART/T5), trained on 5M pseudo-labelled queries plus about 70k in-house labels, with augmentation (DropChar, AutoEncoder, Masking). Hinglish queries are detected with a CRF. Latency is reduced by distilling to a 1-layer quantized student. The paper says the model is live on the Flipkart app and website after A/B testing.
- **(a)** No.
- **(b)** No.
- **(c)** No.
- **(d)** Yes, live in production: "currently live on Flipkart app and website, serving millions of queries" (abstract, §7). Domain: general e-commerce search in India.
- **(e)** No.
- **(f)** Yes. Hinglish is translated to English before search. The paper covers spelling errors, articulation gaps ("juta bina dori wala" → "shoe without lace") and price phrases ("teen char sau wali saree" → "saree for 300-400 rupees") (Tables 1, 6).
- **(g) Evaluation:**
  - On a 15k-query Hinglish test set, BART with augmentation scores 51.3 BLEU, against Google Translate 35.8 and Azure 25.5 (Table 4).
  - The distilled 1-layer student with JS loss scores 50.8 BLEU, with p95 latency about 47 ms against about 200 ms (Table 5).
  - Hinglish detection with the CRF: F1 0.76 (P 0.84, R 0.72) (Table 3).
  - The paper says A/B testing was done but reports no A/B numbers.
- **Closest overlap with CarRec:** live handling of Hinglish e-commerce queries in India, including price phrases, but it translates for keyword search; it does not parse to constraints or explain fit.

## 11. Jannach (query relaxation in knowledge-based recommenders)

- **Citation:** Dietmar Jannach. *Fast computation of query relaxations for knowledge-based recommenders.* AI Communications 22(4):235–248, 2009. DOI 10.3233/AIC-2009-0454.
- **Read:** the PDF at https://web-ainf.aau.at/pub/jannach/files/Journal_AICOM09.pdf (15 pp., author copy; SHA-1 e990fc4463996e90c20e9fe725db6166d827c5ed). Full text read.
  - Verification: the PDF itself shows the title, the author (TU Dortmund) and "AI Communications, ISSN 0921-7126, IOS Press". It does **not** show the year, volume or pages; those come from Crossref for DOI 10.3233/aic-2009-0454. Crossref lists the publisher as SAGE, while the PDF says IOS Press.
- **Summary:** When a conjunctive product query returns nothing, the paper computes "minimal" and cost-"optimal" relaxations, that is, sets of user constraints to drop. It evaluates each constraint once into an in-memory bit matrix and derives a product-specific relaxation (PSX) for every item. MinRelax (proven sound and complete), NRelax (an optimal relaxation that keeps at least n items) and a QuickXPlain-based interactive procedure (present one preferred minimal conflict for the user to resolve) all work from this matrix. The algorithms are implemented in the commercial Advisor Suite framework.
- **(a)** Partial, internal only. The system computes for each product exactly which user constraints it fails (PSX, §2–3). However, the paper argues *against* showing a different relaxation for each item. Quote (§3.3, p. 7): per-item relaxations are "hard to explain to the end user". Deployed systems compute one optimal relaxation (§5). There is no "by how much".
- **(b)** No / not described.
- **(c)** Yes. In Advisor Suite each filter rule carries an explanation text for when it was applied and another for when it had to be relaxed. These are shown in the explanation phase, and the one optimal relaxation "is subsequently used to explain the proposal to the user" (§5, pp. 13–14; Fig. 11). The interactive mode presents conflicts for the user to choose from (§4, Fig. 10).
- **(d)** Yes, commercially deployed. The paper reports about twenty Advisor Suite applications "successfully deployed in commercial settings", including a digital-camera advisor for "Austria's largest e-commerce site" (§5). The running example is digital cameras.
- **(e)** No. The explanation texts are written by domain experts as templates; there is no generation and so no gating.
- **(f)** No.
- **(g) Evaluation:** Run time: about 5 ms per catalogue query with about 500 products; 35 active filters take about 175 ms; never more than 500 ms to find the optimal relaxation (§5). An end-user survey of about 1,600 feedback forms from the camera advisor reported that the relaxation features were "particularly appreciated" (§5). There is no controlled user study.
- **Closest overlap with CarRec:** a deployed knowledge-based product advisor that computes per-item failed-constraint sets and explains the relaxation it used, though it shows one relaxation rather than per-item chips and does not handle unknown values.

## 12. "Felfernig & Schubert, diagnosis paper with the car configuration example" — CONTENT DOES NOT MATCH

- **What the given PDF actually is:** Monika Schubert, Alexander Felfernig, Monika Mandl. *Solving Over-Constrained Problems using Network Analysis.* 2009 International Conference on Adaptive and Intelligent Systems (ICAIS), IEEE, pp. 9–14. DOI 10.1109/ICAIS.2009.12. Read from https://ase.sai.tugraz.at/wp-content/uploads/sites/34/2014/01/camera.pdf (6 pp.; SHA-1 3b9d45367a37ede94b8f2ac242f6bb49edda0bb1). Full text read. Title, authors, venue, year and DOI are printed on page 1; pages come from Crossref.
- **Mismatch:**
  - The brief says "Felfernig & Schubert" and "the car configuration example". This PDF has **three** authors, Schubert first.
  - Its working example is **laptops** (Table I: price, weight, size, RAM, hard drive, OS). It has no car configuration example.
  - It is about computing minimal conflict sets, not diagnosis with a car example.
  - I did **not** substitute another paper. The intended Felfernig/Schubert paper still needs to be identified; the user should supply the right link.
- **Summary of the PDF as read:** User requirements and items form a bipartite matrix. Folding it into a constraint graph lets missing edges (conflicts of size 2) and fully connected subgraphs with no shared item (larger conflicts) give all minimal conflict sets. This is compared for run time with QuickXPlain plus HSDAG on random problems.
- **(a)–(f):**
  - (a) No.
  - (b) No.
  - (c) No. It computes conflict sets that "can be used as a basis for" repairs; it does not present them to users.
  - (d) No. Synthetic problems.
  - (e) No.
  - (f) No.
- **(g) Evaluation:** Random problems with 100–1600 items and 6–20 constraints, 30 runs each. With 500 items, NA beats QuickXPlain above 10 constraints: at 14 constraints, under 5 s against about 75 s (§IV-B). QuickXPlain is faster with many items or high satisfaction rates.
- **Closest overlap with CarRec:** it computes which requirements conflict when nothing fits, but it is an algorithm paper with no user-facing presentation.

## 13. Varges, Weng & Pon-Barry (SIGdial 2006)

- **Citation:** Sebastian Varges, Fuliang Weng, Heather Pon-Barry. *Interactive Question Answering and Constraint Relaxation in Spoken Dialogue Systems.* Proc. 7th SIGdial Workshop on Discourse and Dialogue, pp. 28–35, Sydney, 2006. ACL Anthology W06-1304.
- **Read:** https://aclanthology.org/W06-1304.pdf (8 pp.). Full text read. The ID resolves and the content matches the brief: constraint relaxation in spoken-dialogue restaurant search.
- **Summary:** A spoken dialogue system for restaurant selection and MP3 control. A content optimiser relaxes, tightens, adds or removes query constraints depending on the size of the result set. Relaxation goes to the parent concept in an ontology (cuisine), to an adjacent value (price) or to the opposite value (binary attributes). A production-rule generator always verbalises the constraints actually used. When it modified the query, it states both the original and the relaxed constraint set.
- **(a)** No. Constraints are summarised for the result set, not per item.
- **(b)** No for missing item values. A related point (§7): the generator takes an open-world view so it can say it found no restaurants serving an unknown cuisine, rather than refusing the input.
- **(c) Relaxation named?** Yes. Quote (Table 1, strategy s3b): "I found no [NP-original]. However, there are N [NP-optimized]." Example dialogue 2.11 relaxes "british" to "European food" and says so.
- **(d)** No. An implemented research system (Bosch/CSLI). User study with 20 subjects on a database of 2,500 restaurants; not a public deployment.
- **(e)** No LLM. Output is generated deterministically from the constraint indices actually used (§5), so statements about constraints come straight from the query state. This is not gating in the LLM sense.
- **(f)** No. English speech.
- **(g) Evaluation:**
  - 20 subjects, 180 tasks, 1,144 user turns. Task completion 94.44% (170/180).
  - Constraint relaxation was needed in 21 cases; all ended with non-empty results.
  - Users largely ignored refinement suggestions (§6).
- **Closest overlap with CarRec:** it names the relaxation and states exactly which constraints were used ("I found no X. However, there are N Y"), which is close to CarRec's named relaxation and "Didn't use: X" echo, but at result-set level, without per-item labels or unknowns.

---

## Targeted search, 2024–2026 demo papers

- **The one search run:** "demo paper conversational recommender shopping assistant constraint violation unknown attributes query relaxation grounded explanations 2025 RecSys CIKM SIGIR WWW ACL EMNLP demo track" (extended mode).
- **Result:** no demo-track paper found that matches. The hits that are papers are 2026 arXiv benchmarks, not demos. I judged them from the abstract plus a keyword scan of the full HTML, and did **not** read them in full.
- Seen, not close:
  - **RealWorldShop** (arXiv 2609.38974): a shopping-agent benchmark plus an agent with runtime guards. The simulator rejects items that break hard constraints. No relaxation or unknown-value handling, and not a demo.
  - **CARTBench** (arXiv 2611.05862): a rubric benchmark for shopping advice. One criterion is "Unknowns preserved", but it concerns unconfirmed *user needs*, not missing item attributes. Not a demo.
  - **CoShop / "Beyond expert users"** (arXiv 2606.30863): a benchmark about helping users form preferences. No overlap with violation labels or relaxation.
  - MACS and AWARE-US were also returned; both are covered above.
  - The remaining hits were GitHub repos or vendor blogs, not papers, and are not cited.


## 14. McSherry, "Explanation in Recommender Systems" (Artificial Intelligence Review 24(2):179–197, 2005)
- **Added by Opus on 30 Nov 2026, after the main review.** The full text (19 pages) was read from https://folk.idi.ntnu.no/agnar/CBR%20papers/McSherry2005-AIR.pdf, with text extracted locally. The DOI is 10.1007/s10462-005-4612-x.
- **Summary:** a survey of explanation in case-based and knowledge-based recommenders, built around the author's own systems. Top Case explains why each question is asked and why a case is recommended. First Case (ICCBR 2003, "Similarity and Compromise") explains a recommendation by its benefits and its compromises. ShowMe (2004) explains retrieval failure.
- (a) **Partial.** First Case explains a recommended case by the attributes in which it differs from the user's query, illustrated with a PC example. Top Case's template lists the attributes in which the recommended case differs from the query. The attributes are named, but no amounts are given.
- (b) **No.** Unknown or missing attribute values are not discussed.
- (c) **Partial.** ShowMe explains a failed retrieval by listing the combinations of query features that have no matching case, then supports recovery by mixed initiative. Hammond et al.'s Car Navigator (1996) is described as explaining common trade-offs in the car domain (fuel economy versus horsepower) and asking the user to revise the query.
- (d) No. These are research prototypes on case libraries (PCs, Travel).
- (e) No (no generated text).
- (f) No.
- (g) Top Case is evaluated on dialogue length: up to 63% fewer questions on the Travel case library.
- **Closest overlap with CarRec:** per-item explanation of which requirements a recommended item misses. This is prior art for CarRec's violation chips, but it has no amounts and no unknown handling.
