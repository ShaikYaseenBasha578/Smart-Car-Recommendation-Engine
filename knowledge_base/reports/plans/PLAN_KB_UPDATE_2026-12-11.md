# Plan: bring the KB up to date with launches since 2026-11-22 (for owner approval)

Status: **proposed, not approved.** Nothing in this plan has been run, and no file outside this plan and its report has changed. Discovery: `knowledge_base/reports/kbpipe/DISCOVERY_2026-12-11.md`.

## What was found

| # | Car | Kind (P7) | OEM brochure needed | Brochure on disk? |
|---|---|---|---|---|
| A | Honda Alpha | **New model** (EV, launched 2026-12-02; Core, Pro, Ultra, all 51.3 kWh) | Honda Alpha brochure / spec sheet (Honda Cars India) | No |
| B | Mahindra XEV 9e → "XEV 9e Stiluxe" | **Model-year change** of an existing model (new trims One to Four, 70/79 kWh, launched 2026-12-08; old trims dropped) | New XEV 9e (Stiluxe) brochure | Only the old XEV 9e brochure (`oem_kbpipe/mahindra/xev_9e/3aa2aa55…`, fetched 2026-11-15). It predates the change, so P9 applies |
| C | Toyota Innova Hycross | **Model-year change** (2026-11-25: GX Hybrid added, (O) trims dropped, new paint versions) | 2026-11 Innova Hycross brochure | Only `sources/oem/toyota/innova_hycross` (Sep 2026, generation uncertain). It predates the change |
| D | Kia Seltos | Variant changes on a held model (4 variants unlisted) | Current Seltos brochure | The `sources/oem` copy's generation is uncertain. Seltos is already held |
| E | Tata Sierra | Variant changes (3 AT variants unlisted) | Current Sierra brochure | `oem_kbpipe/tata/sierra` (2026-11-15). Check whether it still lists those trims |
| F | Older gaps (not launches): Carens Clavis HTE (O) ×2, Triber Emotion Turbo DT, Fortuner Legender Limited Edition; ZR-V, Hector Tomahawk PHEV, X-Trail | New variants of existing models / models with one-site identity only | For the 4 variants, the brochures already on disk (Clavis, Triber, Fortuner in `sources/oem`) | Yes, for the 4 variants |

## How ingestion stays inside the freeze

- **P15.** The freeze still covers the old ingesters and `resolver.py`; none of them is run. The writes would be made only by `kbpipe`, under the owner's D7 amendment. It uses its own linker that requires equal identity, and it writes prod only through `kbpipe/write.py`, which runs P10 and P11 in code: holder and side-file check, backup, staging, gates, idempotency, one transaction, integrity check and changelog entry. If the owner reads P15 as also covering kbpipe for this update, the alternative is to stop after step 1 below and add nothing until the resolver fix is merged and blind-checked.
- **P1/P2.** Aggregator values go only onto new rows, where both sites agree, marked `AGGREGATOR_AGREED_UNVERIFIED` (D5). Existing values change only from a brochure or through a review item the owner ticks.
- **P7.** Model-year changes (B, C and D) are held and recorded. No variant of those models is added, renamed or marked discontinued until its new brochure is on disk.
- **P13.** These items touch fuel, transmission, seats and price on new rows. The paper-exposure check runs on a byte copy of the frozen snapshot before any write, and the result is recorded in the run report.

## Steps (each needs your yes, in order)

1. **Config (no KB write).** In `kbpipe.config.json` on `kb/kbpipe`:
   - add the alias `"xev9estiluxe": "xev9e"` so the Stiluxe line is matched to the KB's XEV 9e and not created as a second model. CarWale's launch date then marks XEV 9e as a facelift, so `plan.py` holds it;
   - add `"XEV 9e"` and `"Innova Hycross"` to `held_models`, so the hold does not depend on CarWale's date field.

   Then run the identical no-write command again on a fresh checked copy. Check that it adds only A plus the 4 older variants in F, and that B and C go to review. This step is done by `coder` and reviewed by `reviewer`.
2. **Brochures.** You save the three missing brochures into `knowledge_base/sources/oem_kbpipe/` (Honda Alpha, XEV 9e Stiluxe, Innova Hycross 2026-11), or approve kbpipe's brochure layer to fetch them from the makers' own sites. The fetch obeys robots.txt and uses Sonnet to read and Opus to check, which costs subscription allowance. Nothing is ever written under `sources/oem/`.
3. **Write run A + F** (Honda Alpha and the 4 older variants): `kbpipe run --only` for those models, with the verifier on. Alpha's price stays blank until its brochure or a two-site agreement settles it (the sites currently differ: Rs 14.94 vs 18.99 lakh). Brochure values from step 2 override the aggregator values. Prod SHA-1 is checked before and after, and the result is logged in `KB_CHANGELOG.md`.
4. **Model-year changes B and C**, only once their new brochures are on disk. This is a separate plan, written then. It is needed because the KB has no model-year dimension (CATALOG_CURRENCY), and retiring trims means setting `is_discontinued` on the dropped variants and adding the new trims, all from the brochure. The P8 edition rules apply to "Platinum White Pearl" and any Stiluxe editions.
5. **Seltos and Sierra (D, E):** the unlisted variants stay in review. Seltos stays held. For Sierra, a variant is marked discontinued only if the current Sierra brochure no longer lists it.
6. **Not now:** the 1,566 two-site differences and fills, the 211 unlisted KB variants, and ZR-V, Hector Tomahawk PHEV and X-Trail. These are the routine review file of a normal `kbpipe update`, not launches. The Virtus facelift is upcoming: re-check in the next run.

## Step 1 result (approved and done 2026-12-11)

- **Change:** `kbpipe/config.py` DEFAULTS, not `kbpipe.config.json` (that file is gitignored, so a hold there would leave no record in git).
  - Alias `"xev9estiluxe": "xev9e"`.
  - `"XEV 9e"` and `"Innova Hycross"` added to `held_models`.
  - A comment warns that a local config setting `held_models` replaces the whole list.
- **Tests:** kbpipe's own tests, 193 passed.
- **Re-run:** the same no-write command, on a fresh checked copy of prod (SHA-1 `b15b7dcb…` before, after and of the copy; no holder; no side files). Run `discovery_2026-12-11_step1`, 56 s, all gates passed.
  - **Models added:** Honda Alpha only. No "XEV 9e Stiluxe" model.
  - **Variants added:** Alpha 3, Carens Clavis HTE (O) 2, Triber Emotion Turbo DT 1, Fortuner Legender Limited Edition 1.
  - **Innova Hycross:** 65 confirming provenance rows only (AGGREGATORS_CONFIRM), no new values.
  - **XEV 9e:** no write ops. Its 7 Stiluxe versions are NEW_VARIANT review items, with 4 PRICE_DISAGREES. One VARIANTS_NOT_LISTED item proposes retiring all 15 old variants; it defaults to hold.
  - **Other cells:** besides the new rows, 5 blank cells on rows kbpipe created earlier would be filled from two agreeing sites (D5): Creta Electric Excellence LR price ×2, Syros EV HTX ER ventilated seats = 0, XUV 3XO REVX EDGE (O) DT rear camera = 1, Harrier Adventure X Plus Dark MT price. A step-3 run with `--only` for Alpha, Clavis, Triber and Fortuner Legender would leave them out.
- **Review:** an independent `reviewer` gave PASS. It confirmed the alias does not merge the wrong listing (CarDekho's discontinued `xev-9e` and current `xev-9e-stiluxe` resolve to the current one). Apart from XEV 9e and Stiluxe, the change-set equals the earlier run's.
- **Limit:** `held_models` is read only by the run's planning step (`plan.py:55`). The hold does not cover a hand-run brochure write.
- **Prod:** unchanged, `b15b7dcb…`.

## Step 2 result (owner chose "kbpipe fetches them", 2026-12-11)

**How:** `python -m kbpipe.tools.brochure_acquire --only ...`. It obeys robots.txt, makes one attempt per URL and saves only under `sources/oem_kbpipe/`. I found the URLs by reading each maker's own page with kbpipe's fetcher and added them to `kbpipe/data/brochure_urls_new_models.json`. No LLM was used and nothing was read into the KB.

| Car | URL (found on) | Result | File |
|---|---|---|---|
| Toyota Innova Hycross e-brochure | toyotabharat.com/documents/brochures/e-brochure-hycross.pdf (showroom/innova/) | **Saved and in the manifest.** 15 pages, PDF modDate 2026-12-07. Mentions the flex-fuel hybrid; no GX (O), VX (O) or ZX (O) trims. This matches the 25 Nov update. The `sources/oem` copy is the 2025-06-13 edition with the (O) trims. | `toyota/innova_hycross/ef273ec6fdd5b5c957e338824528aa13507aa93a.pdf` (SHA-256 `2a3fee4f…`) |
| Toyota Innova Hycross spec sheet | …/e-brochure-hycross-specsheet.pdf (showroom/innova/) | **Downloaded, refused by the tool's guard.** Its text layer never names "Innova Hycross", though its PDF title is "HyCross Digital Brochure_2026", created 2026-12-07, 1 page. It is on disk, **not in the manifest**. | `toyota/innova_hycross/4a627cf0bdda480582c96f25de5f24caf609ece9.pdf` |
| Mahindra XEV 9e Stiluxe | mahindraelectricsuv.com/…/XEV-9E-STILUXE/DOC/XEV-9E-STILUXE-BROCHURE.pdf (esuv/xev-9e.html) | **Downloaded, refused by the guard (no text layer).** I rendered pages 1 and 7 and checked them by eye: cover "XEV 9e STILUXE". The spec table has trims One to Four, battery 70 or 79 kWh, PDF title "XEV 9E STILUXE BROCHURE_R5_WEB", created 2026-12-08, 8 pages. It is on disk, **not in the manifest**. The older R1_20260428 brochure stays recorded as `Mahindra/XEV 9e`. | `mahindra/xev_9e/4b860beb40db19feedb58ff9d6e5c1242232b6f8.pdf` |
| Honda Alpha | hondacarindia.com/web-data/brochures/pdfs/All New Electric SUV Honda ALPHA_2Dec26_new.pdf (home page) | **Not fetched.** The first attempt failed on unencoded spaces in the URL, now fixed (%20). Then a 30 s timeout, then HTTP 504 from Honda's server with a 180 s timeout. I stopped there, so the server was not retried again. | none |

**Open after step 2:**
- **Honda Alpha:** you save the PDF from the Honda link above, or I retry later.
- **The two refused files** (XEV 9e Stiluxe image-only, Hycross spec sheet): they stay on disk unrecorded. Recording them means either a manifest entry by hand or a change to the guard in `brochure.store_new`. That is a small code change, which needs your approval. The Stiluxe brochure can only be read from page images (P1: render and confirm by eye).
- **Hycross reading:** the brochure layer prefers the `sources/oem` brochure (`locate_disk`) to `oem_kbpipe` for a model that has one. Step 4 must point the Hycross reading at the new file.

## Questions for you

1. Is the XEV 9e "Stiluxe" a model-year change of the XEV 9e (my reading: same CarWale page, and CarDekho marks the old line discontinued), or a new model to keep beside it? **Answered by the owner on 2026-12-11: a model-year change.** XEV 9e is held under P7, and the Stiluxe line must not be added as a separate model.
2. Approve step 1 (the config change and a no-write re-run)? **Approved and done 2026-12-11** (see above).
3. For step 2, will you save the brochures yourself, or should kbpipe fetch them?
4. Approve step 3 (write Honda Alpha and the 4 older variants) once steps 1 and 2 pass, under D7?
