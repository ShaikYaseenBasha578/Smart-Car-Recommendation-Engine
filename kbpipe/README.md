# kbpipe

Keeps the CarRec knowledge base (`knowledge_base/carrec_kb.db`) complete and current. It runs from a terminal, without Claude Code, on free LLM tiers.

One run does five things:

1. **Discovery.** Reads the brand pages of CarWale and CarDekho and compares them with the KB: new models, new variants, models and variants no longer listed, changed prices and specs.
2. **Extraction.** Reads the structured data both sites embed in their pages. No LLM is used for this. Every value keeps its URL, fetch time and method.
3. **Reconciliation.** Applies the precedence rule and logs every disagreement.
   - Near-range rule (owner decision 22 Nov 2026): for `claimed_ev_range_km` only, when CarWale and CarDekho differ by 10 km or less, the higher figure is taken (reason stays AGGREGATOR_AGREED_UNVERIFIED; the lower source is recorded as confirmed with `near_gap_km`, and the pair is logged as a non-high `near_take_higher` conflict). Gaps above 10 km stay a held CONFLICT. A brochure value still wins over both sites. A stored value that differs from the chosen figure goes to review, never auto-changed. No other field uses this rule.
4. **Verification.** A separate step sends sampled values back to their sources and asks a different model whether the source supports them.
5. **Gates and report.** Four scripted checks decide whether the staged changes reach the KB. Then it writes the summary and the review file.

## Setup

```bash
cd ~/carrec_worktrees/kb-kbpipe
```

```bash
./bin/kbpipe status
```

The first call creates a virtualenv (`.venv-kbpipe/`) and installs two packages: PyMuPDF and pytest. Everything else is the Python standard library.

Set the API keys in your shell profile. They are read from the environment and never stored:

```bash
export GEMINI_API_KEY=...   # free tier
```

```bash
export GROQ_API_KEY=...     # free tier, used as fallback
```

To call it as `kbpipe` from anywhere:

```bash
ln -s ~/carrec_worktrees/kb-kbpipe/bin/kbpipe /usr/local/bin/kbpipe
```

## Control panel

```bash
./bin/kbpipe panel
```

Opens a page in your browser (`kbpipe panel --no-open` only prints the address; `--port N` picks the port, default 8765). Or double-click `kbpipe-panel.command` in the repo root. It listens on **127.0.0.1 only**, and every action needs a token that is generated at each launch and placed in the page. It adds no new way to write the KB: it starts `kbpipe update ...` as a child process from a fixed list of options.

- **New run** opens a sheet with three cards. *Quick look* is `update --no-write --quick` (nothing written, pushed or opened; the default). *Weekly refresh* is `update --quick` (writes the KB, pushes a branch, opens a pull request; no Claude allowance). *Full update* is `update` (adds brochures and review text, which use Sonnet and Opus). Each card says what it uses, how long it usually takes (the range of your own finished runs of that kind, "One past run: ..." for a single one, left out until there is one) and, for a write, a warning. Under "More options": model cap, stages to skip, no PR, no verifier, label. A run that writes shows the exact command, the KB SHA-1 and what it may do, and starts only after you confirm. While a run is going the button becomes **Stop after this model** (or *stage*).
- **Pipeline** (v4) is one page: a top bar with the run picker (newest first), **Play back** and New run; a result bar with one plain sentence about the run (for example "13 new cars added, sample check passed, pull request opened"; "sample check passed" appears only when the audit matched at least one value, none were wrong and no save failed); a map of the 13 steps as tiles between Sources and Publish, joined by lines and two hubs (Safety gate, Database); a panel for the step you click (it follows the running, failed or stopped step until you click one); and a bottom strip with what the run added (cars by maker, blanks filled, audit result). Tiles and the step panel show only numbers the run files contain; an unknown number is left out, never shown as 0. The log sits under "What kbpipe recorded" and opens by itself only on a failure. **Stop** leaves a `STOP_REQUESTED` file in the update folder. The specs, reviews and text stages check it between models and stop after the current model (nothing is staged or written; the step is marked `stopped` and `--resume` runs it again from its start, cheaply because pages read within 90 days are not re-read). Every other stage stops at its end: the runner checks the file before each stage starts. Once a stage has begun staging and writing, nothing interrupts it. The runner keeps the request as `stop_request_<time>.json`, and halts as `stopped_by_owner` (exit code 4). **Resume** runs `update --resume` with the stored flags; **Redo export** runs `update --resume --redo export` (use it after applying review decisions). One server function (`verdict`) decides what the run was (running, ended unexpectedly, stopped, failed, finished; whether the database changed; whether a save reported an error; the audit result) and the bar, hubs, strip, Database panel, run picker and History all read it. A step left "running" by a dead run shows as "ended unexpectedly" with Resume. A finished run lists what it left for you (the pull request, photos to pick, items to review) under "Left for you by this run". A failed step opens with "What went wrong" and, when the recorded reason names one, "What to do". The step panel sits beside the map from 1240 px wide and under it below that.
- **Play back** ("Shows how it went. Nothing runs again.") plays a finished run back in about a minute (at most 60 s; each step 3 to 9 s, longer steps a little longer) using the saved final attempt of each step. It is a picture of the run, not real time, and it says so; skipped steps are left out. It reads the run once and then sends nothing; it is off while a real run is going, and Pause, Continue and Exit are on the result bar. A run that stopped, failed or was halted cannot be played back.
- **History** lists one row per update (its step sub-runs are folded in): when, mode, result (from the same verdict as the bar), what it did ("13 cars added, 3,240 blanks filled, pull request 41"), time ("2 h 5 min of work", with "over 3 days" below when it was resumed), the database fingerprint before and after (smaller, muted) and a Play back button on runs that can be played back; click a row to open it on the Pipeline tab. Under 600 px each row is a card. Times on the page are local time. The New run cards show "One past run: 2 h 5 min of work, over 3 days" or "Past runs: X to Y of work" from your own finished runs.
- Only one kbpipe run can go at a time (`knowledge_base/runs/kbpipe.lock`, created atomically). `update`, `run`, `reviews`, `apply-review` and `run --resume-audit` all take it, and a second one is refused. A lock left by a dead process is replaced. Only the process that created the lock releases it (`update` calls `run` inside a stage without releasing it).
- A stop request written before an update started is kept as `stop_request_<time>_stale.json` and ignored, so an old request never halts a fresh `--resume`.
- **Close panel program** (or Ctrl-C in its terminal; two clicks on the page) does **not** stop a run: the child runs in its own session. Start the panel again and it picks the run up from the lock and `state.json`. Ctrl-C in the terminal that runs the update itself is still the emergency stop.

### Open the panel from the Dock

```bash
kbpipe/mac/make_app.sh
```

Run it **once from Terminal**. It builds **CarRec Pipeline.app** in `~/Applications` (`--dest DIR` to put it elsewhere) and, so the panel can outlive a click on the app, it also writes `~/Library/LaunchAgents/com.carrec.kbpipe-panel.plist` and registers it with macOS. That job starts nothing at login (`RunAtLoad` and `KeepAlive` are off). macOS may show a "Background Items Added" notice and list it under Login Items; that is expected. Drag the app to the Dock, or right-click its Dock icon, Options, Keep in Dock.

**Where the AI keys come from.** The job (`kbpipe/mac/panel_job.sh`) asks your interactive zsh for `GEMINI_API_KEY` and `GROQ_API_KEY`, so export them in `~/.zshrc`. It gives that about 6 seconds, keeps the values only in the panel's environment (never a file, the log or a command line), and adds `~/.local/bin` to `PATH` for the `claude` command. A key it does not find is named in the log and the panel starts anyway. **After changing a key, close the panel ("Close panel program") and open it again.** If you built the app before this, run `make_app.sh` once more while the panel is closed.

**No saving without working checks.** `update` (also `--resume` and `--quick`), `run` and the panel refuse to start when no `verify` backend is usable (`--no-verify` is your own choice and still starts). A check works when the AI says match, mismatch, or that the source does not state the field (a page that could not be read does not count). If fewer than `verify_min_completed` (0.8) of the cells picked for checking have a working check, or none has a match or mismatch, nothing is saved: the specs step is marked paused (usage limit) or failed, its folder is kept as `..._stopped_<time>`, and `--resume` runs it again. The audit and the review layers apply the same share.

**Rejected values are held.** A rejection from the AI is first re-checked by code (`verify.quote_agrees`): the line it quoted, which must be a whole line of the page, is read with a strict pattern per field (number with that field's unit, yes/no words, gearbox and driven-wheel names). Words that the line alone does not settle are not read ("Automatic" may be AMT or DCT by the car's name, "Petrol" may be a hybrid, "Parking Assist: Yes"). Planted errors are never re-checked. `human_check.csv` shows the AI's own answer (`ai_verdict`) beside the final verdict, and the summaries say how many rejections code overruled. If that line states our value, the check counts as a match and the row keeps `ai_verdict: mismatch` and a note. If it states something else, or code cannot read it (brochure table rows, `2WD`), the rejection stands. Before a save, each value rejected this way is taken out and put in `REVIEW_<run>.md` as `CHECK_DISAGREES` with our value, the quoted line and the link; tick approve and run `apply-review` to save it. A rejected fuel or gearbox, or a rejected engine size, power or torque of a new variant (they sit on a shared engine row and could not be filled in later), holds all of that variant's new values as one item. A single value held on a new variant that the run did not create (nothing saved, or its group unchecked) has no approve box: the next run that checks it asks again. The audit changes nothing in the KB: its standing rejections are listed in the step's warnings, in `UPDATE_SUMMARY.md` and in `rejections.tsv` in the audit folder.

**Unchecked groups are held.** In each batch, a field group with under half of its picked checks working is not saved for that batch's models. If that group is the engine or drivetrain one (fuel, engine figures, gearbox), the batch's new variants are not created at all, so the next run can create them whole. Those models are not marked as done, so the next saving run reads them again; the specs step names the groups in a warning. Fuel, gearbox and new variants are held this way even if their group was stopped earlier for low accuracy.

**Held means held, in every later run and stage.** `holds.json`, beside the pipeline's `state.json` in `cache_dir`, records what was kept out, and every pipeline run (the brochures step too) applies it right after planning a model. A kept-out value stays out until one of four things is seen: you approve it (the entry goes once the KB holds the value); you reject it, which keeps it out for good (`OWNER_REJECTED` in `flags.tsv`; the decision is copied into `holds.json` the next time a run reads it); it has no item you can tick (none was made, or its folder or item was deleted) and a later check answers `match` ("not stated", unreadable or an error does not count); or the KB already holds it for that variant. A different value on the site is a new question. Items are matched by run folder (also after the `_stopped_` rename) and content, so ticks on runs that did not save count too. `HELD_FOR_REVIEW` flags name the run and item, and `RUN_SUMMARY.md` says how many earlier values still wait for you. Rejected values that are checked only because they are remembered do not count towards a group's accuracy or the share of working checks. An owner stop records the rejections found so far. The file is written before the KB is saved: if that fails, nothing is saved. A damaged `holds.json` stops a run that would save; a look-only run goes on and says so. Restore it from `holds.json.bak` (the last good copy, beside it); removing the file releases every held and rejected value. A group that could not be checked is kept out by runs without a checker until a checking run has read it. A value taken from an OEM brochure is never kept out by this file. A run folder whose run has saved to the KB, or that holds review decisions, is never used again: a resume gets a new folder (`..._2`). Every attempt of a step counts: the audit's new values and links, the brochures step's new models and `UPDATE_SUMMARY.md` read all of them (not `_stopped_` folders, which saved nothing), and items still waiting in an earlier attempt are counted and listed. The database says whether an attempt saved: its evidence rows count for the audit only if they carry that attempt's change-set time (`apply_log.tsv` is written from the staging copy, before the save). The summary says `not saved: <why>` for an attempt with none of them in the KB, or that it cannot tell, and points to held items still waiting in a set-aside (`_stopped_`) attempt. A failed `holds.json.bak` write is reported and does not stop the save.

The app only starts that job: clicking it opens the panel in your browser, reusing a panel that is already running, otherwise starting it. The panel's output goes to `~/Library/Logs/kbpipe-panel.log`.

`make_app.sh --remove` deletes the app and the plist. It refuses while the panel or a kbpipe run is going (close the panel with "Close panel program" first). If you move the repo, run `make_app.sh` again while the panel is closed, because the repo path is baked into the app and the plist. Running it while the panel or a run is going builds the app but leaves the registration as it was.

## Updating everything with one command

```bash
./bin/kbpipe update
```

One command brings the KB up to date with the market and prepares the app to show it. It ends with a **pull request** for you to merge and a **review file** for you to tick. It never deploys by itself, never applies a change to an existing value without your approval, and never touches the app's `main`.

| Stage | What it does | LLM |
|---|---|---|
| 1 preflight | KB free (holder, -wal), hash recorded, backup, disk space, today's LLM quotas, app worktree state | no |
| 2 specs | new models and variants, changed prices and specs (`kbpipe run`, brochure layer off) | verifier only |
| 3 brochures | brochure layer for models added in stage 2 and models with many blanks | Sonnet reads, Opus checks |
| 4 reviews | expert scores and owner ratings | no |
| 5 text | expert notes and owner themes, only for new or changed pages | Sonnet writes, Opus checks |
| 6 saved | Team-BHP pages you saved by hand, only files not read before (never fetched) | Sonnet writes, Opus checks |
| 7 audit | audit of what this update added (resumable) | verifier |
| 8 export | catalogue and review files into a clone of the app repository | no |
| 9 checks | the app's tests and evaluation; golden snapshots regenerated only when the catalogue alone moved | no |
| 10 pages | project pages regenerated (`--app-base /`) and synced | no |
| 11 pr | branch `data/kb-update-<date>` from `origin/main`, commit of data, golden files and project pages only, push, pull request | no |
| 12 images | photo candidates from the makers' brochures on disk for catalogue models without a photo: a contact sheet and `picks.json` in `update_<date>/images/`. Nothing is fetched and no choice is pre-filled; you pick | no |
| 13 summary | `UPDATE_SUMMARY.md` | no |

Folder: `knowledge_base/runs/update_<date>/` holds `state.json` (per stage: pending / done / failed / skipped / stopped_on_limit, start and finish times, KB hash before and after, the sub-run folder, one line of result) and `UPDATE_SUMMARY.md`. Each stage's own run folder is `knowledge_base/runs/update_<date>_<stage>/`.

### Commands

```bash
./bin/kbpipe update --quick                 # the cheap weekly refresh: no subscription allowance used
./bin/kbpipe update                         # the full update
./bin/kbpipe update --no-write --quick      # look first: no KB write, no push, no pull request
./bin/kbpipe update --resume                # continue the latest interrupted update
./bin/kbpipe update --resume --label update_2026-11-20
```

| Flag | Meaning |
|---|---|
| `--no-write` | Every stage runs against staging copies (later stages read what earlier ones would have written). Nothing is written to the KB, pushed or opened. The app work happens in a scratch clone under `~/carrec_kb_cache/update_ws/`. |
| `--resume` | Continue from the first stage not done. A stage that is done is **never** repeated (except the report, which is rewritten). Flags stored at the start (`--quick`, `--no-write`, ...) are kept. |
| `--redo <stage>` | Run one stage again although it is done (name or number), for example `--resume --redo export` after you applied review decisions. |
| `--only-stages specs,reviews` | Run only these stages (names or numbers). The others stay as they were. |
| `--skip-stages brochures,text` | Leave stages out. |
| `--max-models N` | Cap the models processed in stage 2 (default cap on new models: 40). |
| `--quick` | Skip stages 3, 5 and 6 (brochures, review text, saved pages). |
| `--no-pr` | Do stage 11 locally (branch and commit in the scratch clone); no push, no pull request. |
| `--no-verify` | No verifier calls at all: stage 2 does not verify and stage 7 is skipped. For rehearsals. |
| `--label NAME` | Name of the update folder. |

**Rules.** A failed gate stops the update at that stage; later stages stay pending. A usage limit or quota stop is recorded as `stopped_on_limit`; the command prints when and how to continue, and because every LLM answer is cached, the resume repeats no call. Fetching is polite: robots.txt is obeyed on every fetch (for this tool's name and for `*`, Crawl-delay included) under the truthful identity `kbpipe/1.0 (personal research; contact via repository)` (config key `user_agent`). A path that robots.txt disallows is reported and nothing is written for it; no other identity is ever tried. Team-BHP is never fetched.

### What stays manual

- **The review file** (`REVIEW_<run>.md` in the specs run folder): tick items, then `kbpipe apply-review <file>`, then `./bin/kbpipe update --resume --redo export` to refresh stages 8 to 11. Changes to existing values, removals and held models always go there.
- **Merging the pull request.** Merging is the deploy and stays your click.
- **Choosing photos.** Open `update_<date>/images/contact_sheet.html`, set `"choice"` to 1, 2 or 3 in `picks.json` (null keeps the placeholder), then `python -m kbpipe.images --apply <picks.json>` writes the image and manifest row into the app worktree for you to commit. The automatic ranking matched a by-eye choice for only 7 of 28 models, so it never chooses for you.
- Pushing the `kb/kbpipe` branch of this repository to GitHub.

### Where it stops and how to continue

`UPDATE_SUMMARY.md` (also printed) ends with "Stopped?" and the exact command. For a usage limit, wait for the allowance to refresh (free Gemini and Groq quotas reset daily; a Claude limit resets at the time its message states, see `/usage`) and run the printed `--resume` command.

An interrupted audit continues on its own: `kbpipe run --audit full --resume-audit knowledge_base/runs/<run folder>` reads that folder's `verify/results.jsonl` and checks only the cells without a verdict.

`update --resume` does the same: when the audit step stopped on a limit, failed, or its process was killed, it reuses the newest audit folder of that update and asks only for the cells without an answer. The rejection list and accuracy count only the current sample and values.

### Config

| Key | Default | Meaning |
|---|---|---|
| `app_repo` | `~/carrec_worktrees/recsys-v3` | The app repository. It is only read and cloned; its worktree is never modified. Its `.venv` runs the exporters, tests and evaluation. |
| `app_python` | the app's `.venv/bin/python` | Override the interpreter used for the app. |
| `user_agent` | `kbpipe/1.0 (personal research; contact via repository)` | Truthful identity for every fetch. No personal details. |
| `obey_robots` | `true` | robots.txt and Crawl-delay on every fetch. |
| `update.blank_threshold`, `update.brochure_blank_models` | 0.5, 10 | Stage 3 also reads brochures for up to 10 models with more than half their variant cells blank. |

### Troubleshooting

| Symptom | Meaning | What to do |
|---|---|---|
| `STOPPED ... on a usage limit` | A free quota or the Claude allowance ran out. | Wait, then run the printed `--resume` command. Nothing is repeated. |
| Stage 1: "KB is held by ..." | Something other than the read-only VM service has the KB open (P11). | Close it (for example DB Browser), then `--resume`. |
| Stage 2: "robots.txt disallows every brand page of <site>" | The site's rules refuse this tool's identity for the paths it needs. | Nothing is written for that site. Do not work around it; talk to the site or use the other source only if the rules allow. |
| Stage 2/4 "gates failed on staging" | A gate (schema, provenance, rows, explained) refused the change-set. | Read `RUN_SUMMARY.md` of the stage's run folder; nothing was merged. |
| Stage 9 "app tests failed ... golden files NOT regenerated" | A test other than the golden snapshot fails, or the golden snapshot moved without a catalogue change. | Look at `app/tests.log` in the update folder. The KB is already updated; the app is simply not ahead. |
| Stage 11 "refused: the app worktree has uncommitted changes" | The app worktree has edits to tracked files. | Commit or stash them, then `--resume --redo pr`. |
| Stage 11 "gh pr create failed" / "git push failed" | Not logged in to GitHub, or no network. | `gh auth login`, then `--resume --redo pr`; the commit is kept in the scratch clone. |
| Stage 11 "the app already has this data" | The export produced no change apart from a timestamp. | Nothing to do. |
| `error: <folder> already exists` | The label is taken. | `--resume --label <it>` or another label. |

## Commands

| Command | What it does |
|---|---|
| `kbpipe panel` | Local control panel in the browser (127.0.0.1 only): start, watch, stop and resume `kbpipe update`. |
| `kbpipe run` | The whole pipeline. Incremental: only models whose listing changed are processed. |
| `kbpipe run --full` | Re-process every model and run the full audit. |
| `kbpipe run --no-write` | Do everything except touch the KB. Use this to look first. |
| `kbpipe run --only Punch --only Nexon` | Limit the run to named models. |
| `kbpipe run --max-models 10` | Stop after 10 models; the rest wait for the next run. |
| `kbpipe run --audit full\|changed\|none` | Scope of the final audit. Default: `full` on the first run and with `--full`, otherwise `changed`. |
| `kbpipe apply-review <REVIEW file>` | Apply the review items you ticked. |
| `kbpipe agreement <human_check.csv>` | Your agreement with the verifier, from the sheet you filled in. |
| `kbpipe reviews` | Review layers: Autocar India expert scores (out of 10), CarWale owner ratings (out of 5), short notes and owner themes. See below. |
| `kbpipe status` | KB hash, whether anything holds the file, recent runs. |

Tests:

```bash
.venv-kbpipe/bin/python -m pytest kbpipe/tests -q
```

## What a run writes

Everything goes to `knowledge_base/runs/<date>/`:

| File | Contents |
|---|---|
| `RUN_SUMMARY.md` | The report. Every number names the file it came from. |
| `REVIEW_<date>.md` | Only what needs you. |
| `human_check.csv` | 30 audited values with the final verdict, the AI's own answer (`ai_verdict`) and a blank column for your verdict. |
| `verify/results.jsonl` | The verifier's verdicts. Read-only. The accuracy numbers come from this file alone. |
| `conflicts.tsv` | Every disagreement between sources and how it was resolved. |
| `flags.tsv` | Every cell left blank and why. |
| `links.tsv` | Which CarWale version was linked to which CarDekho variant and which KB variant. |
| `changeset.json` | Exactly what was applied. |
| `pending.json` | The changes behind each review item. |
| `apply_log.tsv` | Every row inserted or updated. |
| `run.json`, `run.log` | Machine-readable result and the log. |

## How to read the report

- **Coverage** is counted from the database before and after.
- **Verification** gives accuracy as match ÷ (match + mismatch). "Unreachable" (the source could not be fetched, or no longer states the field) and "verifier errors" (no usable reply, or evidence that is not in the source) are listed beside it and never counted as matches.
- **Source classes**: `brochure` (OEM PDF, cited by page), `aggregator` (CarWale or CarDekho page), `legacy` (values from the June 2026 import, which recorded no URL; they are checked against the current page for that variant, so a mismatch can also mean the car changed since June).
- **Below the bar** lists any field type under 95%. If a field type falls below the bar during a run, extraction of that type stops and its new values are not written.
- **Gates** must all pass, or nothing is merged.

## Review

Open `REVIEW_<date>.md`. Each item with changes behind it has two boxes:

```
- [ ] approve R001  (applies 46 change(s))
- [ ] reject R001
```

Put an `x` in one, save, and run:

```bash
kbpipe apply-review knowledge_base/runs/<date>/REVIEW_<date>.md
```

Approved items go through the same backup, staging, gates and write path as a run. Unticked items stay pending. Items with no boxes (a facelift, a model on one site only) need a decision the tool cannot turn into a change by itself.

What always goes to review and is never applied by itself:

- any value on an existing variant that both sites agree on but that differs from the KB, including prices;
- blanks on existing variants that both sites could fill;
- a new variant in a held model, or one that looks like a rename of a variant the KB has;
- KB variants and models no longer listed (nothing is ever deleted; approval marks them discontinued);
- models whose launch date is newer than the KB's data for them (facelift or new generation);
- models listed on one site only.

## Rules the tool follows

- **Never fabricates.** A value is written only when two sites agree on it for the same variant, or an OEM brochure states it. One site alone decides nothing; the cell stays blank and is listed in `flags.tsv`.
- **Precedence:** OEM brochure, then two agreeing aggregators. Journalist sources are not used.
- **Existing values are not changed by aggregators.** When both sites agree with the KB, that is recorded as confirming evidence with URLs.
- **Linking is strict.** A CarWale version and a CarDekho variant are linked only when fuel, gearbox class and trim words are equal, and the ex-showroom prices match within 0.5%. A page that turns out to show a different variant than requested is discarded.
- **Editions are skipped.**
- **Safe write:** holder check, hash check, backup, staging copy, four gates, idempotency re-run, one transaction, integrity check, prod compared with staging table for table. Before every write the KB is dumped to a local git repository (`~/carrec_kb_history`, no remote) and tagged `kb-run-<date>`.
- It never touches the app repository's `main`, any remote, or the deploy.

## Configuration

Defaults are in `kbpipe/config.py`. To override, create `kbpipe.config.json` in the repo root with only the keys you want to change. Useful ones:

| Key | Default | Meaning |
|---|---|---|
| `scope_makes` | the 12 makes in the KB | Makes covered. |
| `scope_max_base_price` | 5000000 | Models whose cheapest variant costs more are out of scope. |
| `max_new_models_per_run` | 40 | Cap on new models per run. |
| `held_models` | Seltos, Brezza, Baleno, WagonR, Jimny, Kylaq | Every change to these goes to review. |
| `refresh_days` | listing 0.5, model_page 1, spec 90 | How old a cached page may be before it is fetched again. |
| `min_seconds_between_requests` | 4 | Politeness delay per site. |
| `audit_per_stratum` | 25 | Audit sample per (field type × source class). |
| `verify_bar` | 0.95 | Accuracy bar. |
| `verify_min_completed` | 0.8 | Share of picked checks that must work (the AI answered) before anything is saved. |
| `llm` | Gemini first, Groq fallback | Backends per role. See below. |
| `model_aliases` | {} | Listing name → KB name, for models the sites spell differently. |

### LLM backends

Each role (`extract`, `verify`, `verify_image`) lists backends in order; the next is used when one runs out of quota. Kinds: `gemini`, `openai` (any OpenAI-compatible endpoint, such as Groq), `ollama` (local), `claude_cli` (optional, not free). Model names change; if a model is retired the run log says so and you edit the `model` in your config. Each backend has a `daily_calls` budget so a run stops cleanly before the provider cuts it off; the audit then resumes on the next run.

## When something breaks

| Symptom | What it means | What to do |
|---|---|---|
| "brand page … could not be read" | A site changed its page format or blocked the request. Affected models are marked UNKNOWN and nothing about them is written. | Open the URL in a browser. If the page loads, the embedded JSON moved: the parsers are `kbpipe/sources/carwale.py` and `cardekho.py`, each about 150 lines. |
| Many "VARIANT_NOT_ADDED" | The two sites name or price variants differently, so they were not linked. | Read `links.tsv`. Nothing wrong is written; coverage is lower. |
| "KB is held by …" or "non-empty -wal" | Another program has the database open. | Close it and run again. The tool will not work around it. |
| "gates failed on staging" | A check failed. The KB was not touched. | The summary names the gate and the row. |
| "daily call budget reached" | The free tier ran out. | Run again tomorrow; finished verdicts are kept. |
| A field type is below 95% | The mapping for that field is probably wrong for some make. | Look at the mismatches in `verify/results.jsonl`, fix the mapping, rerun with `--full --only <model>`. |

To undo a write, restore the backup named in the summary (`knowledge_base/backups/pre_kbpipe_…db`) over the KB. Do that by hand and deliberately; the tool has no command for it.

## Limits you should know

- Dimensions, boot space, fuel tank, ABS and ESC come from CarDekho only, because CarWale's model page does not carry them per variant. Under the two-site rule they stay blank on new variants until a brochure or a third site supplies them.
- Brochure extraction for new models is not part of this version. Brochure-backed values already in the KB are audited (the verifier renders the cited page).
- Aggregators copy from each other, so "two sites agree" is weaker than two independent sources. Values accepted this way are tagged `AGGREGATOR_AGREED_UNVERIFIED`.
- The site terms of use have not been reviewed. The tool fetches public pages at one request every four seconds per site and caches them.


## Review layers (`kbpipe reviews`)

Plan: `knowledge_base/reports/REVIEW_LAYERS_PLAN.md` (section 9a wins). Page findings: `knowledge_base/reports/kbpipe/REVIEW_PAGE_INSPECTION.md`.

```bash
./bin/kbpipe reviews --no-write --label reviews_pilot --only "Hyundai Creta" --only "Tata Nexon" --verify-all
```

| Flag | Meaning |
|---|---|
| `--only NAME` | A model name or `Make Model` (repeatable). |
| `--max-models N` | Stop after N models (most variants first). |
| `--no-write` | Stage and gate on a scratch copy; the KB is not touched. A missing review schema is added to the copy only. |
| `--no-text` | Numbers only; no LLM calls. |
| `--verify-all` | Check every note and theme (default: a fixed 25% of models, the same ones every run; the pilot uses all). |
| `--write-only` | Only warm the writer cache (Sonnet). The checker is not called and no text is kept. Run the same command without it later to do the checks. |
| `--force` | Ignore the 90-day freshness of rows already in the KB. Use it to add text to rows that hold only numbers; pages and LLM answers come from the caches. |
| `--label NAME` | Run folder `knowledge_base/runs/<label>/`: `RUN_SUMMARY.md`, `reviews_rows.tsv`, `flags.tsv`, `changeset.json`, `run.log`. |
| `--import-saved FOLDER` | Read Team-BHP pages you saved in a browser (local files only, nothing is fetched) into `owner_theme`. |
| `--teambhp-links` | Write `teambhp_links.html` (one search link per model, most popular first). Fetches nothing. |

How it works:
- Fetching goes through `Fetcher.get_polite`: robots.txt is read first and obeyed, one request per 4 s per site, cached, one attempt only. A 403, 429 or captcha is recorded in `flags.tsv` and the model is skipped; there is no retry around a block. Only autocarindia.com and carwale.com are contacted; Team-BHP never.
- Numbers come from the pages by parsers (`sources/autocar_reviews.py`, `sources/carwale_ratings.py`); no LLM writes a score. The page must be for the requested make and model, scores must be in range, and all seven aspect labels must be present, or the model is left out and flagged.
- Text (`kbpipe/review_text.py`): **Claude Sonnet writes** (`llm.reviews_write`, the subscription, one call per model for Autocar; CarWale reviews in chunks, the 60 newest of the first six pages, ids as the recency proxy) and **the free Gemini then Groq chain checks** (`llm.reviews_check`, one call per model per source carrying all claims). Writer and checker must be different backends and models; Haiku is refused; the checker chain never falls back to the writer. Autocar notes: at most 25 words, own words, one aspect, optional quote of at most 25 words that must be an exact substring of the page text. CarWale themes: at least 3 mentions in at least 20 reviews sampled; the checker lists the reviews that support each theme with a line copied from each, and the stored `mentions` is the number it confirmed. A checker verdict counts only if its supporting line is a substring of the page text. Below 95% supported per source, that source's text is not written; its numbers still are.
- Numbers re-check (plan section 5): for 15% of models per source (at least 15, so all in a small run) the checker confirms each stored score on the page text; `numbers_check.jsonl`. Below 98% the source's numbers are not written.
- Cache: every writer and checker answer is stored in `~/carrec_kb_cache/review_llm/` keyed by model, source, hash of the text sent and prompt version. An unchanged page costs no call on a rerun or on the write run (`RUN_SUMMARY.md` shows calls made and cache hits). `llm_calls.jsonl` lists only real calls.
- Audit: `text_audit.jsonl` has every note and theme, kept or dropped, with claim, checker verdict, supporting line and drop reason.
- Free-tier limits seen on 2026-11-15: Gemini flash-lite 500 requests a day (resets about 08:00 UTC); Groq gpt-oss-120b 8,000 tokens a minute, 200,000 tokens a day (rolling). Roughly 250 checker calls cover a full run, so one day of Gemini is enough; Groq alone is not. A run that finds both empty stops cleanly (nothing is lost).
- Order of a full text run: `--write-only` (Sonnet only, cache warmed), then the same command without it (checks), then the write run with the same flags, which makes no new calls.
- Quota: if the Sonnet subscription limit or all the free checker quota runs out, the run stops text cleanly, lists the models not reached in `RUN_SUMMARY.md`, and a rerun resumes from the cache. It never switches writers.
- Autocar slugs: aliases and the models with no expert review of their own are in `reviews.autocar_slugs`, `reviews.autocar_page_names`, `reviews.autocar_no_review` (config.py). Autocar redirects a retired page with HTTP 308; kbpipe does not follow it, it records it.
- Rows are refreshed after 90 days (`reviews.refresh_days`). A changed score inserts a new row and marks the old one `superseded`; nothing is deleted.
- Off switch: `reviews.sources.autocar.enabled` (false: Autocar is neither fetched nor written).
- Writing needs the tables from `kbpipe/migrations/reviews_tables.py`, which creates `professional_assessment`, `owner_rating`, `owner_theme` and three `source` rows. It is DDL, so the owner approves it (P16) and runs it with `--prod` once; it refuses the production file otherwise. `reviews` refuses to write while the production KB lacks the tables, and the schema pin (`kbpipe pin-schema`) must be refreshed after the migration.
- Team-BHP: save a thread in your browser into `~/carrec_saved_pages/teambhp/`, then `kbpipe reviews --import-saved ~/carrec_saved_pages/teambhp --no-write`. The model and thread URL are read from the saved page (a `saved from url` comment, the canonical link or the title); an unknown model is asked for. The saved files stay local and are never committed or exported. Read Team-BHP's terms in a browser first; that risk is yours.

## Brochure layer for models already in the KB (13 Nov 2026 additions)

Official brochures for the 30 models kbpipe added on 13 Nov 2026 are downloaded into `oem_new_dir` (`knowledge_base/sources/oem_kbpipe`, never `sources/oem`) by:

```bash
.venv-kbpipe/bin/python -m kbpipe.tools.brochure_acquire
```

URLs are in `kbpipe/data/brochure_urls_new_models.json` (each found on the maker's own brochure or model page). robots.txt is obeyed, one attempt per URL, no retry around a block; a host whose robots.txt answers 404 has no rules. URL, date and hashes go to `oem_new_dir/brochure_manifest.json`. A KB model with no brochure in `sources/oem` uses the `oem_kbpipe` manifest (`brochure.locate_new_dir`).

Reading and checking (all in `kbpipe/brochure.py`):
- Reader: `llm.brochure_read` = Claude Sonnet only. No fallback to a free model; a usage limit or 3 consecutive failed calls stop the run (`incomplete` in the model's brochure summary) and a rerun resumes from the cache.
- Checker: `llm.brochure_check` = Opus first, then the Gemini image backend. It sees the rendered page and is asked, per cell, supported / not_supported / unclear. Only supported cells are attached. A checker is never the backend that read the page (the reader's backend is removed from the chain; a violation raises). Features: 1 needs a fitted marker for that trim; 0 needs an explicit absence marker; an unmarked blank is `unclear`.
- Cache: reader answers in `<cache_dir>/brochure_reads`, checker answers in `<cache_dir>/brochure_checks` keyed by (PDF SHA-1, page, prompt version, claims). A rerun, including the write run, makes no new LLM call. `brochure.check_prompt_version` must be bumped if the checker prompt changes.
- `brochure.check_fraction` (default 1.0 = every cell). Below 1, a fixed sample per (model, field group) is checked, and unchecked cells of a group are attached only if its sample is at least `check_bar` (0.95) supported.
- Report: `python -m kbpipe.tools.brochure_report <run_dir>` writes `BROCHURE_REPORT.md`, `brochure_cells.tsv` (every cell with verdict and the checker's evidence) and `brochure_disagreements.tsv`.

Dry run of the 30 models:

```bash
./bin/kbpipe run --no-write --full --no-verify --only Alcazar --only Sonet ... --label brochure_new_models_2026-11-15
```
