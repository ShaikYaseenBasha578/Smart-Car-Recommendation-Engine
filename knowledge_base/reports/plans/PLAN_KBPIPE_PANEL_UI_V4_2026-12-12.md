# kbpipe panel v4: plan of execution

2026-12-12. Status: **waiting for the owner's approval. Nothing is built.**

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
| [Fivetran](https://fivetran.com/docs/getting-started/fivetran-dashboard/connectors/status) (docs) | Each sync is a bar split into stages by time | History rows as bars, so slow or failed runs stand out |
| [n8n](https://n8n.io/) (home page only) | Large app tiles on a dotted canvas | Large icon tiles. No dragging |

Not borrowed: zoom, pan and drag. Buildkite had to [limit zoom](https://buildkite.com/resources/changelog/290-the-next-phase-of-the-build-page-experience) because graphs became unreadable. Ours has 13 fixed steps, so it must fit at a readable size with no controls.

## 3. The design

**One screen, one job: see the pipeline.** Order from the top:

1. **Slim bar:** name, run picker, one main button (New run, Resume or Stop, whichever applies).
2. **Result bar:** one coloured strip with a large icon, one plain sentence and the time.
3. **Pipeline map,** at least half of the first screen:

```
 SOURCES           FIND              ENRICH           CHECK          PUBLISH
 [car sites]  --+  [New cars]  ---+  [Reviews]  --+  [Audit] ---+  [App checks]
 [brochures]  --+  [Brochures] ---+  [Notes]    --+  [Export]   |  [Pages] [Photos]
 [reviews]    --+                    [Saved]                    +--[Pull request] GitHub
 [saved pages]-+          \____________\________ safety gate ________> [Knowledge base] SQLite
```

4. **Step panel** beside the map: opens on click; on its own it follows the running or failed step. One sentence, three numbers, the tools used, then log and files.
5. **Three result tiles** below: cars added, values changed, numbers checked.

Rules:

- A step tile holds an icon of at least 24 px, a name of at least 15 px, one number and a status. Nothing else.
- The separate stage list goes. The gates checklist and change preview move into the step panel (safety gate, knowledge base). No information is lost.
- Status is shape + word + colour, never colour alone. Colour is used only for status.
- A line is solid when data has passed and moves only while data is passing. No movement with reduced motion.
- Steps not in this run stay readable and say "Not in this run"; no strike-through.
- Fingerprints, run ids and paths sit under "Technical details".
- The map must match what the code does: knowledge-base writes happen inside specs, brochures, reviews, text and saved, so the gate is drawn on those writes, not as a stage after Check. **v3 draws this wrongly.**
- Under about 900 px wide the map becomes one vertical line of the same tiles.
- Word budget: under 150 visible words on the first screen at 1440 x 900.

**Replay.** A "Replay a past run" button plays a finished run on the map in about 60 seconds, from its saved files. No AI calls, no website reads, no knowledge-base access. It always shows a "Replay" badge and disables run buttons. Default: `update_missing16_2026-11-18`, which added 16 models and went through to a pull request. Its numbers are real: 467 of 468 checked values matched with 1 source unreachable; 20 of 20 planted errors caught; 938 app tests passed. Stage order and lengths are real but compressed; the run's three-day pause is skipped, and the page says so.

**New run** stays a sheet with three cards with icons: Quick look, Full look, Update the knowledge base. Each card shows the usual time and whether it uses AI quota, so a paper-quota clash is visible before starting. Safety confirmations do not change.

## 4. Icons and logos

Checked on 2026-12-12 against the [Simple Icons](https://github.com/simple-icons/simple-icons) list. Its project licence is CC0, but its [disclaimer](https://github.com/simple-icons/simple-icons/blob/develop/DISCLAIMER.md) says individual marks can have other terms and remain trademarks.

| Need | Mark |
|---|---|
| Gemini, Claude, GitHub, SQLite, Python, pytest, Flask | Available |
| Suzuki, Hyundai, Tata, Mahindra, Kia, Toyota, Honda, MG, Skoda, Volkswagen, Renault, Nissan, Jeep, Citroen | Available; used for "cars in this run" |
| Groq | Not in the set: neutral chip icon + name |
| CarWale, Autocar India, CarDekho, 91wheels | Not in the set: neutral icon + name. We do not copy logos from their sites |
| Steps and status (shield, car, document, star, scales, flask) | [Lucide](https://github.com/lucide-icons/lucide), ISC licence |

- Logos are drawn in one colour, unmodified, always with the name, and only to say "this step uses this".
- About 45 small SVG files are copied into the page at fixed versions, with a licence note. Nothing loads from the internet when the panel runs.
- Each logo's own licence field and brand guideline is read before use. Any that forbids this gets the neutral icon.

## 5. Steps

| Step | What happens | Done when | Who |
|---|---|---|---|
| 1. Pictures | Three clickable static pages with real numbers from the November run, each in running, finished and failed states: **A** map left to right (Buildkite style), **B** vertical timeline with large tiles, **C** map with big icon tiles (n8n style) | The owner picks one or mixes them. **Stop here until then** | Opus |
| 2. Spec | Chosen picture turned into a spec: tiles, states, words, data for every number | Every number has a named source field | Opus |
| 3. Build: map | Icons, result bar, map, step panel, phone layout | Matches the chosen picture side by side | Sonnet `coder` |
| 4. Build: replay, history, New run | Replay mode, history bars, three run cards | Replay runs with the network off | Sonnet `coder` |
| 5. Check | Screenshots at 1440, 1280, 900 and 375 px, light and dark; tests; independent UI audit; a fresh agent that has never seen kbpipe explains the page from one screenshot | It names the purpose, the current step and the result correctly; no AA failures | audit agent, then Opus `reviewer` |
| 6. Owner look | The owner uses replay and says yes or no | Owner's yes, then commit on `kb/kbpipe` | Owner |

## 6. Limits

- **No kbpipe run of any kind,** including look-only, scratch or resume. All checks use saved runs and made-up fixture files. Unit tests make no AI calls.
- The halted run `update_2026-12-11` is not touched.
- Only `kbpipe/panel.py`, its new icon and page files, its tests and README change. Pipeline stages, gates and knowledge-base code do not.
- The page moves out of `panel.py` (1,896 lines) into its own files served by the same local server. Token, host check, allow-list and confirmations stay as they are.
- Not proven by this plan: a real live run in the new design. That waits until the owner next runs kbpipe.

## 7. Owner's decisions

1. Approve step 1 (three pictures to choose from).
2. Allow downloading about 45 small SVG icon files from the Simple Icons and Lucide GitHub repositories (roughly 1 to 3 KB each).

Recommendation: yes to both. Expected pick: A, because it shows order and data flow at a glance and people already know the pattern.
