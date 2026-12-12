# kbpipe panel v4: plan of execution

2026-12-12, revision 2 (after an outside review, section 8). Status: **waiting for the owner's approval. Nothing is built.**

kbpipe keeps CarRec's car database current: it reads car sites, maker brochures and reviews, checks what it read, saves it behind a safety gate, and proposes the update to the app as a pull request.

Owner's request: good-looking, easy to use, a pipeline that is highly legible, more icons and logos, inspired by other pipeline tools. No kbpipe runs: the Gemini quota is in use for the research paper.

## 1. What is wrong now

Looked at live on 2026-12-12 (1440 x 900, run `update_2026-12-11`).

| # | Problem | Evidence |
|---|---|---|
| 1 | The pipeline is not the main thing on the page | It starts near the bottom of the first screen, under a header, four numbers, tabs and a run card |
| 2 | It does not look like a pipeline | 13 small pills in columns; no lines between steps, so order and data flow must be read, not seen |
| 3 | Too many words | About 92 words in the header and 409 in the main area; page 1,977 px tall |
| 4 | The same stages are shown twice | Once as pills, again as a long "Stages" list |
| 5 | No recognisable marks | Sources are four lines of plain text; every step has only a status icon, so all steps look alike |
| 6 | It looks broken when idle | A stopped look-only run shows mostly grey, struck-through and dashed boxes |
| 7 | Insider words | "Fingerprint b15b7dcb" appears three times on the first screen |

Earlier rounds were approved from text and scored well in audits (33/40), and the owner still did not like the result. So this time the owner picks from pictures before anything is built.

## 2. What to borrow

| Tool | Pattern | Use here |
|---|---|---|
| [Buildkite canvas](https://buildkite.com/resources/changelog/243-build-canvas-a-new-way-to-visualize-and-understand-your-builds/) (seen) | Each step is logo + name + tick, joined by lines; related steps in one box; coloured result bar on top; "follow" mode and jump to failed steps | Main model for the pipeline map and the result bar |
| [GitHub Actions graph](https://docs.github.com/en/actions/how-tos/monitor-workflows/use-the-visualization-graph) (docs) | Live graph, status icon left of the name, click a job for its log | Click a step, its details open beside the map |
| [Dagster kind tags](https://docs.dagster.io/concepts/metadata-tags/kind-tags) (docs) | A step carries the logo of the technology it uses | Gemini, Claude, GitHub and SQLite marks on the steps that use them |
| [Airbyte](https://docs.airbyte.com/platform/cloud/managing-airbyte-cloud/review-connection-status) (docs) | Plain health words: Healthy, Syncing, Queued, Error, Action required | One small fixed set of status words |
| [Fivetran](https://fivetran.com/docs/getting-started/fivetran-dashboard/connectors/status) (docs) | Each sync is a bar split into stages by time | Not in this round; a later option for History |
| [n8n](https://n8n.io/) (home page only) | Large app tiles on a dotted canvas | Large icon tiles. No dragging |

Not borrowed: zoom, pan and drag. Buildkite had to [limit zoom](https://buildkite.com/resources/changelog/290-the-next-phase-of-the-build-page-experience) because graphs became unreadable. Ours has 13 fixed steps, so it must fit at a readable size with no controls.

## 3. The design

**One screen, one job: see the pipeline.** Order from the top:

1. **Slim bar:** name, run picker, one main button (New run, Resume or Stop, whichever applies).
2. **Result bar:** one coloured strip with a large icon, one plain sentence and the time.
3. **Pipeline map,** the largest thing on the first screen. It shows these 13 steps; the pictures in step 1 settle the layout:

| # | Name on the map | What feeds it | Saves to the database | Logo or icon | Size |
|---|---|---|---|---|---|
| 1 | Safety check | Database | No | Shield | Small |
| 2 | New cars and specs | Car sites | Yes | Car + AI model | Large |
| 3 | Brochures | Maker brochures | Yes | Document + AI model | Large |
| 4 | Review scores | Review and car sites | Yes | Star | Large |
| 5 | Review notes | Review text | Yes | Speech bubble + AI model | Large |
| 6 | Saved pages | Pages the owner saved by hand | Yes | Bookmark + AI model | Large |
| 7 | Audit | Steps 2-6, plus the source pages again | No | Scales + AI model | Large |
| 8 | Export to app | Database | No | Arrow out of box | Large |
| 9 | App tests | Step 8 | No | pytest | Large |
| 10 | Project pages | Step 8 | No | Page | Small |
| 11 | Pull request | Steps 8-10 | No | GitHub | Large |
| 12 | Photos | Brochures already on disk | No | Picture | Small |
| 13 | Report | All steps | No | Clipboard | Small |

   Around the steps: four sources on the left, each with its own line to the steps it feeds; one safety gate (backup, one all-or-nothing save, check after) between steps 2-6 and the database (SQLite).
4. **Step panel** beside the map: opens on click; on its own it follows the running or failed step. One sentence, three numbers, the tools used, then log and files.
5. **Three result tiles** below: cars added, values changed, numbers checked.

Rules:

- A step tile holds an icon of at least 24 px, a name of at least 15 px, one number and a status. Nothing else.
- Tiles are **not** all equal: the running or failed step is clearly the biggest and strongest, and the four small steps stay small. The audit of v2 blamed "13 equal tiles" for having no focal point.
- The separate stage list goes. The gates checklist and change preview move into the step panel (safety gate, knowledge base). No information is lost.
- Status is shape + word + colour, never colour alone. Colour is used only for status.
- A line is solid when data has passed and moves only while data is passing. No movement with reduced motion.
- Steps not in this run stay readable and say "Not in this run"; no strike-through.
- Fingerprints, run ids and paths sit under "Technical details".
- The map must match what the code does: knowledge-base writes happen inside specs, brochures, reviews, text and saved, so the gate is drawn on those writes, not as a stage after Check. **v3 draws this wrongly.**
- Under about 900 px wide the map becomes one vertical line of the same tiles.
- Word budget: under 150 visible words on the first screen at 1440 x 900.

**Replay.** A "Replay a past run" button plays a finished run on the map in about 60 seconds, from its saved files. No AI calls and no website reads. It always shows a "Replay" badge and disables the run buttons.

- Default run: `update_missing16_2026-11-18`. Numbers it may show, with their labels:
  - 16 new models found, **13 added**, with 155 variants.
  - Check while reading specs: 467 of 468 values matched, 1 source unreachable; 20 of 20 planted test errors caught.
  - Final audit: 333 of 337 values matched, 0 wrong, 2 sources unreachable, 2 checker errors.
  - 938 app tests passed; pull request 41 opened.
- Playback is **not to scale**. Specs took 80 minutes and the pull request 5 seconds, so a scaled replay would be one long wait and then a blur. Each step gets at least 3 seconds, long steps are capped, and the tile shows the real time.
- The page says: "Final attempt of each step. The run paused when the AI quota ran out and finished three days later." Review notes and Saved pages were left out of that run and say "Not in this run".
- While a replay is open the page stops its live checks (`/api/status` reads the live database file to see whether it is free and unchanged). A test proves no such request is made.

**New run** stays a sheet with three cards with icons: Quick look, Full look, Update the knowledge base. Each card shows the usual time and whether it uses AI quota, so a paper-quota clash is visible before starting. Safety confirmations do not change.

## 4. Icons and logos

Checked on 2026-12-12 against the [Simple Icons](https://github.com/simple-icons/simple-icons) list. Its project licence is CC0, but its [disclaimer](https://github.com/simple-icons/simple-icons/blob/develop/DISCLAIMER.md) says individual marks can have other terms and remain trademarks.

| Need | Mark |
|---|---|
| Gemini, Claude, GitHub, SQLite, Python, pytest, Flask | Available |
| Suzuki, Hyundai, Tata, Mahindra, Kia, Toyota, Honda, MG, Skoda, Volkswagen, Renault, Nissan, Jeep, Citroen | Available; used only in the "cars added" result tile |
| Groq | Not in the set: neutral chip icon + name |
| CarWale, Autocar India, CarDekho, 91wheels | Not in the set: neutral icon + name. We do not copy logos from their sites |
| Steps and status (shield, car, document, star, scales, flask) | [Lucide](https://github.com/lucide-icons/lucide), ISC licence |

- Logos are drawn in one colour, unmodified, always with the name, and only to say "this step uses this".
- About 40 small SVG files are copied into the page at fixed versions, with a licence note. Nothing loads from the internet when the panel runs.
- Each logo's own licence field and brand guideline is read before use. Any that forbids this gets the neutral icon.

## 5. Steps

| Step | What happens | Done when | Who |
|---|---|---|---|
| 1. Pictures | Two clickable static pages at real size, with real numbers from the November run: **A** left-to-right map with large logo tiles and lines, **B** vertical timeline. Each has a finished and a running state. The running state is the same run partway through | The owner says what the page shows within 10 seconds of opening it, then picks one or mixes them. **Stop here until then** | Opus |
| 2. Spec | Chosen picture turned into a spec, plus its failed state, modelled on the real failure in `update_rehearsal_2026-11-17` (pull request step refused) | Every number has a named source field | Opus |
| 3. Build: map | Icons, result bar, map, step panel, phone layout | Matches the chosen picture side by side | Sonnet `coder` |
| 4. Build: replay, New run | Replay mode, three run cards. History keeps its current layout with the new icons | Replay runs with the network off | Sonnet `coder` |
| 5. Check | Screenshots at 1440, 1280, 900 and 375 px, light and dark; tests; independent UI audit; a fresh agent that has never seen kbpipe explains the page from one screenshot | It names the purpose, the current step and the result correctly; no AA failures | audit agent, then Opus `reviewer` |
| 6. Owner look | The owner uses replay and says yes or no | Owner's yes, then commit on `kb/kbpipe` | Owner |

## 6. Limits

- **No kbpipe run of any kind,** including look-only, scratch or resume. All checks use saved runs and made-up fixture files. Unit tests make no AI calls.
- The halted run `update_2026-12-11` is not touched.
- Only `kbpipe/panel.py`, its new icon and page files, its tests and README change. Pipeline stages, gates and knowledge-base code do not.
- The page moves out of `panel.py` (1,896 lines) into its own files served by the same local server. Token, host check, allow-list and confirmations stay as they are.
- Not proven by this plan: a real live run in the new design. That waits until the owner next runs kbpipe.

## 7. Owner's decisions

1. Approve step 1 only (two pictures to choose from). This does **not** approve the build; steps 2-6 are provisional until a picture is picked.
2. Allow downloading about 40 small SVG icon files from the Simple Icons and Lucide GitHub repositories (roughly 1 to 3 KB each). Without this, the pictures use plain placeholder icons.

Recommendation: yes to both. Expected pick: A, because it shows order and data flow at a glance and people already know the pattern.

## 8. Outside review

A fresh agent with no knowledge of kbpipe read revision 1 on 2026-12-12. Verdict: **approve with changes.** Its factual findings were checked against the saved run files and were right.

| Finding | Action |
|---|---|
| "Added 16 models" was wrong: 16 found, 13 added | Fixed |
| Two different checks were easy to confuse | Both shown, each labelled |
| Diagram unreadable, 11 of 13 steps, lines wrong | Replaced by the table in section 3 |
| A to-scale 60-second replay is unwatchable | Minimum and maximum step times; real time on the tile |
| Saved state hides the quota stop and resumes | Page says so |
| November run has no failed state to show | Uses the November rehearsal run's real failure, after the pick |
| Equal big tiles risk a fourth rejection | Clear size difference; 10-second test with the owner |
| Replay would still touch the live database file | Live checks stop during replay, with a test |
| Too much scope | Third picture merged into A; history bars dropped for now |
| Suggested dropping car-maker logos | **Kept, in one place only,** because the owner asked for more logos |
