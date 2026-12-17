# CarRec web app: UI/UX audit (17 Dec 2026)

This audit covers the Flask app on `main` at `0ac26fe`, which includes PRs #68 to #72. It is a plan only: nothing was fixed.

## What to decide

- **Top three fixes** (all on the search page): the cold-start wait, the error state, and the results starting low on desktop. Each needs one small change to `static/script.js` / `static/style.css`, plus one server line for the error text.
- **Order:** do 1 and 2 before the next live demo or demo-paper screenshots. A cold Render start currently looks like a hang.

## Ranked fix list (most important first)

| # | Sev | Screen | Problem | Evidence | Fix |
|---|---|---|---|---|---|
| 1 | P1 | Loading / cold start | The staged loading copy stops changing at 6 s ("Ranking by reviews and owner feedback…"). After that the page shows the same skeleton with no change, no time hint and no way out. A cold Render start takes up to about a minute, and `fetch("/predict")` has no timeout, so a hung request spins for ever. | [08-loading-7s](shots/08-loading-7s-desktop-light.png), [08-loading-45s](shots/08-loading-45s-desktop-light.png) (identical). `static/script.js:1920-1929` (last timer at 6000 ms); `static/script.js:2176` (fetch with no `AbortController`). | After about 12 s, swap the line to "Waking the server up. The first search after a quiet spell can take up to a minute." Abort at about 75 s and show the error state (fix 2) with a Retry. Keep the `role=status` text in step with it. |
| 2 | P1 | Error state | (a) There is no Retry button: the user has to retype or press Find cars again. (b) Any non-JSON answer, including Render's 503 page during a cold start, is reported as "We couldn't reach the server", which is wrong because the server answered. (c) On a 500, `/predict` returns `str(e)` and the page shows that raw Python exception text to the user. (d) The red alarm panel with a centred heading is heavy for a passing failure. | [09-error-503](shots/09-error-503-desktop-light.png), [09-error-offline (mobile)](shots/09-error-offline-mobile-light.png). `app.py:258` (`jsonify({"error": str(e)})`, also `/used-cars` at `app.py:229`), `static/script.js:2176-2192`, `renderResults` → `errorState(data.error …)`. | Add a "Try again" button that reruns the same query and drop. Map the cases: offline → "You seem to be offline"; 502/503 → "The server is starting up. Try again in a few seconds"; 500 → a fixed sentence (log `e` on the server only). Use a calmer panel (neutral surface, accent icon). |
| 3 | P2 | Results, desktop | After a search, the full search hero and 5 suggestion chips stay above the answer, so the first car card starts at y≈658 of 800 px. Only its title row is visible without scrolling. | [03-results-cited-desktop-light](shots/03-results-cited-desktop-light.png). | Once a turn exists, shrink the search to a single-line bar and fold the chips behind "More ideas" (mobile already scrolls to the results). |
| 4 | P2 | Results: cited explanations | When only some cars get cited text (a partial pass or checker drops), the AI-written cars and the template cars sit side by side with nothing saying why car 4 has no "Written by AI" block. The page-level notice appears only when the whole call fails. | [03-results-cited-desktop-light-full](shots/03-results-cited-desktop-light-full.png) (cars 1-3 cited, 4-5 template). `static/script.js:1262-1266` (`buildRagStatusLine` fires only on `status=fallback`). | On template cards on a page where other cards are cited, add one quiet line: "Standard summary: the AI text for this car didn't pass the source check." This is also useful for the demo paper's figure. |
| 5 | P2 | Results: "What we understood" | The soft preference chip ("safety") is lower-case, filled differently and unexplained, so users can't tell a requirement from a preference. | [03-results-cited-desktop-light](shots/03-results-cited-desktop-light.png). | Label it "Prefers: good safety" or add a one-word legend ("Must" / "Nice to have"). |
| 6 | P2 | Nonsense / vague query | "asdfgh qwerty" gets the general shortlist panel, but the page never says that nothing in the words was understood. The panel and suggestions themselves are good. | [07-nonsense](shots/07-nonsense-desktop-light.png), [06-vague (mobile)](shots/06-vague-mobile-light.png). | When the parser found no constraint at all, the headline should say so: "We didn't find a budget, body type or feature in that. Here's a general shortlist." |
| 7 | P2 | Header, mobile | "How it works" disappears below 600 px, and the theme button shows a bare "Auto", which reads as a car term (automatic) on a car site. The nav links are 36 px tall and the logo link 28 px (below the 44 px touch guideline). | [01-home-mobile-dark](shots/01-home-mobile-dark.png), `metrics.json` `home-mobile-*` smallTargets. | Use a sun/moon icon with `aria-label="Theme: Auto"`, or the text "Theme". Pad the nav links to 44 px tall. |
| 8 | P3 | Relaxed results | "We relaxed: drop ventilated seats · any fuel type" uses bordered pills that look like buttons but are `<li>`s, while the "Without budget · 1 model" pill below is a real button. They look the same but behave differently. | [05-relaxed](shots/05-relaxed-desktop-light.png), `static/script.js:516-518`. | Render the relaxed items as plain text with separators and keep the pill style for actions only. |
| 9 | P3 | Citation markers | The markers are 15×15 px visually. `.cite::after { inset:-6px }` gives a 27 px hit area (passes WCAG 2.2 target-size minimum), but adjacent markers ("1 2") overlap their hit areas on touch. | [03b-card-expanded](shots/03b-card-expanded-desktop-light.png), `static/style.css:729-736`. | Add 2-3 px of gap between consecutive markers, or merge them into one "1, 2" marker. |
| 10 | P3 | /stats | This is fine as an internal page. Its gaps: no line saying what "Fell back" means for a user, the reason codes (`no_key`) sit beside the label in monospace, and there's no link to `/stats.json`. | [10-stats-desktop-dark](shots/10-stats-desktop-dark.png), [mobile](shots/10-stats-mobile-light.png). | Add one sentence under "Cars": "Fell back = the car showed its standard summary." Optional. |

Not ranked (taste): the home page's "How it works" (4 numbered steps) followed by 3 link cards is a common template shape. It is clean, but it is the least specific part of an otherwise characterful page. See [01-home-desktop-light](shots/01-home-desktop-light.png).

## What already works (keep it)

- **Dark mode is complete.** The measured text contrast found no failures in dark, in all four screens. The tokens are switched in one place (`static/style.css:65-100`).
- **Keyboard and screen reader basics are good.** There is a skip link ("Skip to results"), a 3 px focus ring on every control (tab order checked over 18 stops, `metrics.json` → `tab-order-results`), a polite `role=status` line for search progress, and focus moves to new results.
- **The cited explanation is honest and readable.** Each sentence carries its own numbered sources, the note says "Written by AI… checked against them before showing", and the fallback line is plain and non-alarming ([04-results-fallback](shots/04-results-fallback-desktop-dark.png)).
- **It is responsive.** There is no page-level horizontal overflow at 320, 375, 640 or 1280 px. On mobile the sort becomes a native select and the chip rows scroll sideways on purpose.
- **Vague queries get help instead of a dead end** ("Tap one to narrow it down"), and the Hinglish example chips match the audience.
- **Reduced motion** turns off the skeleton shimmer and the transitions.

## How each requested skill was applied

**Vector lab.** The skill is installed as the `vectorlab-ux-skills` plugin, and its `ux-audit` was run (hard gate below). The task brief said no such skill existed, but it does.

| Vectorlab hard gate | Result | Evidence |
|---|---|---|
| 1 Banned aesthetics (glass, neon, gradients…) | pass | none seen in the screenshots |
| 2 Modal where inline was needed | n/a | no modals on these screens |
| 3 Single-field rename | n/a | none |
| 4 Destructive confirm | n/a | none |
| 5 Verb-first, no user blame | pass | "Find cars", "Copy link", "Try another search" |
| 6 Blur validation | n/a | the only field is free text |
| 7 Motion = transform/opacity + reduced motion | pass | `style.css:318, 434` |
| 8 One page pattern per page | pass | search + results thread; /stats is a plain table |
| 9 No overflow at 375; targets | partial | no overflow; header targets 28-36 px tall (fix 7) |
| 10 Visual finish | fail on one state | the error panel (fix 2) and the 45 s skeleton (fix 1) look unfinished |

**impeccable `critique`** (Nielsen, 0-4): status 2 (cold start) · real-world match 3 · control 3 · consistency 3 · error prevention 3 · recognition 3 · flexibility 3 · aesthetics 3 · error recovery 1 (no retry, raw exception) · help 3. That is **27/40, Acceptable**, just short of Good. Fixes 1 and 2 alone would make it about 31. Mode: Operate (task UI).

**impeccable `audit`** (0-4): accessibility 3 · performance 3 (not profiled; scored from code and load feel only) · responsive 3 · theming 4 · implementation integrity 3. That is **16/20, Good**. The deterministic detector (`impeccable detect`) found 4 items: 3 "flat type hierarchy" are false positives, because it could not resolve the Jinja `url_for` stylesheet, and 1 "cramped padding" on the project sub-bar is minor.

**`design:accessibility-review`** (WCAG 2.1 AA): no criterion failures were found on these screens. The measured low-contrast hits were all white text on hero/brochure photos, scored against an assumed white background, so they are false positives; the screenshots show the dark scrim working. Keyboard order is logical, the focus ring is visible, the inputs are labelled, and all images have `alt`. Remaining risks: 2.5.5 (AAA, 44 px) on the header controls (fix 7), and 3.3.1/3.3.3 error identification and suggestion on the search error (fix 2). Screen-reader testing with VoiceOver was **not** done.

**`ui-design-review:ui-review`**: its "Must fix / Should fix / Nice to have" order maps to P1 / P2 / P3 above. UXKIN was not connected, so no real-product comparison was made.

## Method and limits

- The app ran locally from `main` (`0ac26fe`) with `RAG_EXPLAIN=on RAG_EXPLAIN_MODE=deferred RAG_SENTENCE_GATING=on` and **no Gemini key**, so there were **zero model calls**. The fallback screenshots show the real path. The **cited-explanation screenshots use a mocked `/explain` answer** (placeholder sentences and example.com sources, first 3 cars only), so they show the layout, not real model output.
- The cold start, 503 and offline states were simulated by holding or replacing `/predict` in the browser. The live Render site was not used.
- Captured in headless Chrome via Playwright at 1280×800 and 375×812, in light and dark, plus reflow at 320 and 640. The scripts are in `scripts/`, the raw measurements in `metrics.json`, and the screenshots in `shots/`. The desktop shots are downsized to 900 px wide.
- Not covered: the car page, compare and used-cars pages (out of scope), 1440 px and 768 px widths, real screen readers, and performance profiling.
- The impeccable critique ran in one context (no separate A/B sub-agents), to keep cost down.
