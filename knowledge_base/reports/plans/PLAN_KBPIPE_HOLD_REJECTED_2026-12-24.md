# Plan: hold values the AI checker rejects, hold unchecked groups, resume the audit (2026-12-24, draft for owner approval)

Follows PR #78. Owner said "yes plan it" on 2026-12-24. Nothing is built yet.

## What past runs show (read from the run folders and a copy of the KB, 2026-12-24)
- Every rejection found before a save is in one run, 2026-11-13: 16 values, all saved. **In all 16 the text the checker quoted agrees with our value** (998 vs "998 cc", 0 vs "Android Auto: No", RWD vs "Drivetrain: RWD"). No past save shows a value rightly rejected before the save.
- The false alarms had a cost: two of them ("Apple CarPlay: Wireless" vs 1) stopped the whole comfort group in that run (32 of 34 matched), and `flags.tsv` lists 2,914 values left out as FIELD_GROUP_STOPPED.
- After-save audits rejected 45 values, and those differ in the quoted text. The 14 Nov audit has 42 of them: 22 have changed in the KB since, 20 have not (3 of the 20 are "2WD" vs FWD, which can both be true).
- `fields.same` on the quoted text recognises only 6 of the 16 false alarms; units and words ("998 cc", "5 Person", "Wireless", "Automatic (AMT)", "Rear") need a parser.
- Only a sample is checked before saving: 533 of 9,691 new values on 2026-11-13, 467 of 2,914 on 2026-11-18. Holding rejections cannot catch a wrong value that was never picked.

So a plain "hold every rejection" would have held 16 values that agree with their source. The re-check in step 1 has to come first.

## What gets built
1. **Re-check each rejection with code.** The quoted text is already required to be on the page. Code reads the value from that quote with a per-field parser (number with unit, yes/no words, gearbox and driven-wheel names).
   - Quote names the same value: the row counts as a match, and keeps the checker's own answer plus a note, so nothing is hidden.
   - Quote differs, or code cannot read it: the rejection stands. The parser never guesses.
   - Applies to the pre-save checks and the audit. The 95% group rule uses the result.
2. **Hold each rejection that stands.** The value is taken out of the save and put in `pending.json` and `REVIEW_<run>.md` as CHECK_DISAGREES, with our value, the quoted text and the link. Ticking approve saves it through the existing `apply-review` path; the old KB value stays until then.
   - Fuel or gearbox rejected: that variant's whole set of new values is held, because the rest hangs on it.
3. **Hold groups that were not checked.** In each batch, a field group with under half of its picked checks working is not saved for that batch's models. Those models are not marked as done, so the next run reads them again. The run's result names the groups. The 80% rule for the whole run stays.
4. **Resume a stopped audit where it stopped.** `update.py` records the stage's earlier status before setting "running", and the audit uses it to reuse its folder. Answers already given are not asked again.
5. **List what the audit rejects.** Rejections that stand after step 1 appear in the audit result and the run summary with value, quote and link. The audit still changes nothing in the KB.
6. **Panel:** the existing "values need your review" count includes the held values. No layout change.

## What does not change
KB schema, the write path and its gates, the panel's security code, the sample size, `sources/oem/`, the brochures stage's own Opus checker. No value in the KB is touched by this work.

## How it is checked
- Tests first, for each step, including the opposite cases (a real difference must still be held; "Not Available" must never read as yes).
- **Replay on past verdicts, no AI calls:** all 16 pre-save false alarms must become matches, and none of the 45 audit rejections may become a match unless its quote states the same value (each such case listed by hand).
- Full suite, then `reviewer` (Opus). No kbpipe run, no Gemini use, production KB unchanged (SHA-1 before and after).
- Own branch from `origin/kb/kbpipe` and a pull request; never merged by Claude.

## Left for later (not in this plan)
- The 20 audit rejections of 14 Nov that are unchanged in the KB: look at them against brochures under P1/P2.
- Whether the values left out by the comfort stop on 13 Nov were filled by later runs.
- Checking more than a sample before saving (costs Gemini quota).

## Amendment 1 (2026-12-24, after review round 1: FAIL)
Decided since the plan: a rejected fuel, gearbox or engine figure holds a new variant whole; a new variant whose engine, fuel or gearbox group was not checked is not created until a later run has checked it.

1. **Held means held, in every later run and stage.** One small file beside the pipeline's own state file remembers what was kept out. Every pipeline run reads it right after planning a model, including the brochures stage, which has no verifier of its own for site values.
   - `held` (written only by a run that saved; carries run folder, item id, variant, field, value; a whole-variant hold carries the field and value that caused it): the same value stays out until the owner decides. The decision is read from that run's `review_done.json`: applied -> the entry no longer acts; rejected -> the same value stays out for good, flagged OWNER_REJECTED. A different value on the site is a new question.
   - `recheck` (a rejection with nothing to approve, also from look-only runs): the value is always among the cells picked in the next run that checks. A run without a verifier keeps it out.
   - `unchecked` (model and group): a run without a verifier keeps that group out for that model and does not mark the model applied. A run that checks the group clears it.
   - A value whose accepted evidence is an OEM brochure is never kept out by this file: the brochures stage has its own checker.
   - Written atomically; a damaged or missing file is reported, never a crash, and never treated as "nothing held" without a warning.
2. **The quote may only settle what the quote alone can settle.** None for "Automatic", "Petrol", "Rear Camera" = 0, and any other word where a source reader also uses the car's name or another line. Remove "yes" for Parking Assist and Air Conditioner Control. Proof: over the cached pages, no case where quote_agrees is True and the reader's value differs. The re-check never applies to planted rows.
3. The re-check needs the quote to equal a whole line of the page content, not a part of one.
4. Audit resume takes the newest attempt folder whether or not it has `verify/`; with none there, it starts fresh in it.
5. Identity fields and new variants are held when their checks did not work, even if their group was stopped earlier.
6. `human_check.csv` shows the AI's own answer beside the final verdict, and the summary says how many rejections code overruled.
7. The audit's rejection list and accuracy use only the current sample and values.
8. Wording: nothing says "the next run asks again" unless it does.

Known and left as is: a sibling variant that was not sampled can still be saved with the value rejected for another; values of a group stopped for low accuracy are not retried.

## Amendment 2 (2026-12-24, after review round 2: FAIL)
One rule for the memory file: **an entry keeps its value out until one of four things is seen**, and nothing else releases it.
- The owner approved it (the entry goes once the KB holds the value).
- The owner rejected it: it stays out for good. The decision is copied into the memory file when first read, so deleting a run folder cannot undo it.
- It has no item the owner can tick (none was made, or its folder or item is gone): a later check answers `match`. "Not stated", unreadable or an error does not release it. When an item is gone, the run says so.
- The KB already holds that value for that variant.

And:
1. An item is matched to its entry by run folder AND content (variant, field, value), never by its number alone. Items with tick boxes from runs that did not save are linked the same way, so a reject there counts. The link survives the `_stopped_` rename.
2. A run folder whose run has saved to the KB is never reused; a resume gets a new folder and leaves `pending.json` and the review file of the first as they are.
3. The memory is written before the KB is saved. If that write fails, nothing is saved. If the KB save then fails, the entries stay, which is the safe side.
4. A damaged memory file stops a run that would save, with a message naming the file; a look-only run goes on and says so. A missing file is a first run and needs no warning on look-only runs.
5. Cells picked only because of the memory are settled on their own answer and are left out of the group accuracy, the under-half rule and the 80% share.
6. An owner stop records the rejections found so far.
7. Removing an emptied new model tolerates that it is already gone.
8. The run summary says how many earlier held values still wait for the owner, and in which runs; the HELD_FOR_REVIEW flag names run and item.

Accepted: a brochure value for the very field that was rejected (fuel, gearbox, engine figure) lets a held new variant in with its other site values.

## Amendment 3 (2026-12-24, after review round 3: FAIL, one must-fix)
1. **Every attempt of a step counts.** The audit's evidence ids, the links, the list of new models and the summary's "What needs you" read all attempt folders of a step (`<label>_<step>`, `_2`, ...), as the panel's `attempt_dirs` does, not only the last one. `_stopped_` folders saved nothing and stay out. Later attempts win where two state the same thing. The step's review count covers items still waiting in earlier attempts.
2. **Damaged memory file:** keep the last good copy as `holds.json.bak`. The message says to restore it, and that removing the file releases every held and rejected value.
3. `_keep_unreleased` returns at once when there is nothing to re-check, and tests the set before the list.
4. `refresh` reads each run folder's files once.

## Amendment 4 (2026-12-24, after review round 4: FAIL, one must-fix)
1. **The database says whether an attempt saved.** An attempt's evidence id counts only if that `field_provenance` row, in the database being audited, has `decided_at` equal to the `ts` of that folder's `changeset.json`. The audit uses only those ids. In the update summary, an attempt with none of its rows there says "not saved: <why>" and gives no filled counts; where it cannot be told, it says so. `run.json["write"]` alone is not enough: it is missing after a kill and after a failed check that followed the save.
2. A failed `holds.json.bak` write is reported by its own name and does not stop the save, because `holds.json` itself was written.
3. The damaged-file message mentions the backup only when it exists.
4. Held items of a set-aside (`_stopped_`) first attempt that still wait are pointed to in the update summary.
