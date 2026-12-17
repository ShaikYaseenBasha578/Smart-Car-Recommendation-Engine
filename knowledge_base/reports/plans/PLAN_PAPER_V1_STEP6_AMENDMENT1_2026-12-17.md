# Paper v1 step 6, amendment 1: Mistral Large 4 retired (2026-12-17)

## What happened
- NVIDIA retired `mistralai/mistral-large-4-1t-a52b` on 2026-12-15 at 09:00 UTC. [VERIFIED]
  - Since then, every call returns HTTP 410 "has reached its end of life", and the model is no longer in `/v1/models`.
  - Before the retirement, from 2026-12-13 01:08 to 07:16 UTC, NVIDIA also reported it "DEGRADED", along with StepFun and MiniMax.
- **Mistral coverage at retirement:** [VERIFIED, `paper/outputs/v1_main_mistral/responses.jsonl`]
  - main grid: 519 of 520 turn-1 replies ok;
  - repeat samples (k = 3): 0 of 240;
  - control arms: never started.
- **Stop rule (plan §4):** a missing model ID means stop and ask the owner. The Mistral jobs were stopped and the owner was asked.

## Owner decision (2026-12-17): keep Mistral's main grid, swap in Gemma for the controls
1. **Main grid (arm 1):** all five models, Mistral included. Its 519 replies were collected under the same protocol before the retirement.
2. **k = 3 (arm 2):** four models: Flash-Lite, Gemma, GLM and MiniMax.
3. **Control arms 3–5** (same-turn, cross-attribution, no-conversation):
   - Gemma replaces Mistral.
   - The cross-attribution rotation becomes Flash-Lite→GLM→Gemma→MiniMax→Flash-Lite. Every reader still reads another family's reply.
   - Cost: two Google models in the control set.
4. **The paper must state** that Mistral Large 4 was retired mid-run, that its main-grid data were complete beforehand, and which arms use which four models.
5. **Rejected options:**
   - dropping Mistral entirely: it loses a model family from the headline result;
   - Mistral's own API: it needs an owner account, and may not serve the same weights.

## What changed (no frozen file touched)
- **Control configs:** written by `paper/outputs/step6_cfg/build_controls_cfg.py` from the `paper/runner/config_v1_controls_*.yaml` bases, in paper/v1 (untracked outputs). The script swaps the `nim-mistral` block for the Gemma block of the main run, and sets the rotation.
- **Per-model prompt files:** the runner rejects prompts that name a model outside its config, so each model gets its own file.
- **Control prompts:** built by the unchanged `paper/controls/build_control_prompts.py` from the merged main-grid replies, using `--rotation`. The result:
  - xattr 636 built, 4 skipped;
  - same-turn 80 built;
  - noconv 306 built, 14 skipped (mostly Gemma forms with no cars).
  - The missing MiniMax main reply has since been recovered. The builder will be re-run before the final control pass; it is additive and deterministic.
