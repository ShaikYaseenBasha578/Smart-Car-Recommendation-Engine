# Spec: AI keys for the Dock app, and no saving without working checks (2026-12-24)

Owner approved both parts on 2026-12-24 ("Yes, build it").

## Cause
- The LaunchAgent starts the panel with a bare environment. `GEMINI_API_KEY` and `GROQ_API_KEY` are exported in `~/.zshrc`, which only an interactive zsh reads, and `claude` is in `~/.local/bin`, which is not on the job's PATH. All 33 checks of `update_2026-12-23` ended as `verifier_error`.
- `pipeline._verify_batch` stops a field group only when `accuracy is not None`. When every check errors, or the batch raises QuotaExhausted, accuracy is None, so a write run saves unchecked values. Runs 2026-11-13_2, ev_range_clavis_brochure_..._b and ev_range_windsor_brochure_2026-11-22 wrote with no batch verified (quota).
- `update_stages.preflight` warns about keys only when the run is not `--quick`.

## Part A: environment for the Dock app (kbpipe/mac)
1. New `kbpipe/mac/panel_job.sh`: the LaunchAgent's program. make_app.sh puts `[ROOT/kbpipe/mac/panel_job.sh, --port, 8765]` in ProgramArguments.
   - It asks `/bin/zsh -ic` (stdin /dev/null, stderr discarded) for GEMINI_API_KEY and GROQ_API_KEY only. The rc file may print its own text, so read the values between unique markers. Bound it to about 6 s: a hanging rc file must not block the panel, and only the script's own child may be ended.
   - It never writes a key value to a file, the log, the plist or a command line (argv). Exporting into the process environment is the only channel.
   - It adds `$HOME/.local/bin` to PATH, then `exec`s `ROOT/bin/kbpipe panel --no-open --port N`. `exec` matters: launchd tracks this pid.
   - A key that is not found: log `<NAME> not found in your Terminal settings` (name only) and start the panel anyway.
   - Test hook: the shell command is replaceable only when `KBPIPE_APP_TEST=1`.
2. launcher.sh: the start-up wait must cover the extra time (default KBPIPE_WAIT 20).
3. README: say where the keys come from, and that changing them needs the panel closed and reopened.

## Part B: a run that needs checks must have them
1. **One helper** (llm.py or a small module): which backends of a role are usable? gemini/openai kinds need their `key_env` set and non-empty; claude_cli needs `claude` on PATH; mock and ollama count as usable. An openai/gemini backend with an empty key raises a clear LLMError naming the variable, never a request with an empty key.
2. **Before a run starts**, for `update` (new AND `--resume`; quick or not) and `kbpipe run`: if checks are on (not `no_verify`) and no `verify` backend is usable, refuse. Do this before creating or altering the update folder or state. Message: "No AI checker is available: GEMINI_API_KEY and GROQ_API_KEY are not set. Set them in ~/.zshrc, then close and reopen the panel." Exit code non-zero. If only some are usable, warn (also for quick). `--no-verify` behaves as today.
   - The `--resume` check applies only if a stage that will still run uses checks (specs, reviews with an engine, audit). A redo of export alone must not need keys.
3. **Panel:** the same check in `_launch`, before spawning, for start, resume and redo export: `Bad(409, <same message>)`. The page already shows an API error; confirm that it shows this one. No new UI and no layout change.
4. **Write guard in pipeline.py**, just before `write.promote`, when `vt` is set and at least one cell was picked for checking:
   - picked = cells picked over all batches, INCLUDING batches that raised QuotaExhausted; completed = match + mismatch.
   - If completed / picked < `verify_min_completed` (new config key, 0.8): do not write. `R["stopped"]` = "not saved: only N of M AI checks worked (<short reason>)" and `R["checks_missing"]` = {picked, completed, reason}. Reason: "usage limit" or the most common verifier_error note, shortened, never including a key.
   - Record `picked` in each verify_batches entry, also for a failed batch.
   - Measured on past runs: healthy runs complete 0.99 to 1.0; 2026-11-13 completed 0.73, with 185 errors.
   - The owner's `--no-verify` and the brochures stage (`no_verify=True`; it has its own Opus checker) are unaffected.
   - The fingerprint state (`_state`) must not mark these models as applied.
   - In a look-only run: same record and a warning in the result, status stays DONE.
5. **Stage status:** specs returns LIMIT when the reason is a usage limit, else FAILED, with that sentence as the result. The sub-run folder is moved aside (same mechanism as `_owner_stop`, kept, never deleted), so `--resume` runs the stage again from a clean folder.
6. **verify.run:** a cached `verifier_error` row is never reused; the cell is checked again. match, mismatch and unreachable rows are reused as today.
7. **Audit stage:** cells > 0 and completed share < `verify_min_completed` → FAILED with "audit incomplete: only N of M checks worked". It must not be DONE with accuracy None. `unreachable` rows count as attempted and not as an error here: compute the share as (match + mismatch + unreachable) / cells, but require match + mismatch > 0.
8. **reviews.py:** the same hole. When an engine is in use: a source whose text claims were all or mostly unchecked (verified / (verified + unchecked) < the limit) is withheld exactly like one below `verify_bar`; a source whose score re-check completed under the limit is not written, exactly like `below_bar`. Log the reason. With no engine (by design), unchanged.
9. **Panel verdict/labels:** a specs stage with `checks_missing` must not read as success. Reuse the existing failed/limit presentation; the sentence comes from the result.

## Constraints
- Worktree `~/carrec_worktrees/kb-kbpipe`, branch `kb/kbpipe`. No commit, stash, reset or branch change. Leave HANDOVER.md, scratch/ and knowledge_base/ alone (read only).
- No real kbpipe run, no network or AI call, no launchctl, no port 8765, no write to ~/Library/LaunchAgents or ~/Applications, no process killed except children the tests start. Never print or log an environment key value.
- Never pytest from the main checkout's root. No Gemini/agy.
- Tests first: write the failing test, see it fail for the right reason, then fix. Use mock backends and fake keys.
- The existing security code in panel.py (token, Host/Origin, confirm, allow-list) is unchanged.

## Tests at least
- Job script: noisy rc output, key with special characters, missing key, hanging shell, PATH, exec keeps the pid, no key value in the log, argv or plist.
- Refusal: new run, quick run, resume; no folder or state created or changed; --no-verify still starts; redo export alone starts; one key present warns.
- Write guard on a real scratch DB: all errors → not written and DB hash unchanged; quota in every batch → not written, LIMIT; 100% completed → written; just under and exactly at 0.8; look-only.
- Cached error re-checked; audit with only errors → FAILED; reviews with unchecked text or numbers → withheld.
- All 374 existing tests still pass. If an old test encoded the old behaviour, report it and why it changed.

## Done when
All tests pass. Speed: split the suite into independent parts run at the same time in one command (separate basetemp and cache dirs), and report the totals of every part.

## Amendment 1 (2026-12-24, after review round 1: FAIL)
1. **Quota stop late in a batch.** On QuotaExhausted, `_verify_batch` loads the rows already answered for the picked cells and runs the same per-group accuracy gate (stopped_groups, _drop_group) before returning. A run that still saves after a batch ended on quota carries a warning in the stage result.
2. **What counts as a check that worked.** match, mismatch, and "the AI answered that the source does not state this field". A page that could not be read, a verifier_error and a cell never reached do NOT count. Mark it on the row (`answered`), and for older rows fall back on the note text. Share = worked / picked, limit 0.8 as before, and at least one match or mismatch is required. Same rule in the write guard and the audit stage (this replaces B7's formula). Accuracy itself is still match / (match + mismatch).
3. **Reviews and saved pages:** when a source is withheld, below its bar or incomplete, the stage result carries a warning that says which source was not saved and why. Never "0 of 0 re-checked values agree".
4. **Chain:** a backend that is unusable (no key) is left out of the chain, so one usable backend out of quota gives QuotaExhausted, hence LIMIT.
5. **Malformed key:** `unusable()` rejects a key holding whitespace or control characters, with a message naming the variable only. Mask notes before they are written to results.jsonl, including the escaped form.
6. **New runs use the same `will_check` test as resumes:** `--only-stages export` needs no key.
7. **panel_job.sh:** say "did not answer within N seconds" only when the wait really ran out; otherwise "could not read your Terminal settings".

Each of 1 to 6 gets a test seen failing first. The reviewer's probes are in `/private/tmp/claude-501/s/989537088657/scratchpad/rev2/` (test_probe.py, test_probe2.py) and may be adapted.

Not in this change: the audit resume never reusing its folder (update.py sets `running` before the stage looks at its old status). Confirmed, predates this work, reported to the owner.
