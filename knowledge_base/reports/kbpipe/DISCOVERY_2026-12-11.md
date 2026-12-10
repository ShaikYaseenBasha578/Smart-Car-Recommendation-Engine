# KB discovery: launches since the last KB update (2026-12-11, read-only)

Nothing was written to the production KB. The plan that follows from this report is `knowledge_base/reports/plans/PLAN_KB_UPDATE_2026-12-11.md`.

## 1. When the KB was last updated

- The last write was the **EV range fill on 2026-11-22**: runs `ev_range_2026-11-22`, `ev_range_clavis_brochure_2026-11-22_b`, `ev_range_windsor_brochure_2026-11-22` and review item R002. Source: `KB_CHANGELOG.md` on `kb/kbpipe` (last entry). [VERIFIED]
- The last full market scan was the specs run `update_missing16_2026-11-18_specs` (2026-11-18). The 22 Nov runs covered EV range only. [VERIFIED, KB_CHANGELOG.md]
- Prod SHA-1 today is `b15b7dcb5017db4867106e687e19e3de6299834b`, mtime 2026-11-22 12:51. This equals the hash recorded after R002 and in the repo-root `CLAUDE.md`. No write has happened since. [VERIFIED, `shasum -a 1` before and after this work]
- The newest `variant.updated_at` is `2026-11-22 07:21:33`. [VERIFIED, query on the checked copy]

## 2. How prod was read

- `lsof +c 0` on the `.db`, `-wal` and `-shm` files: no holder. No `-wal` or `-shm` file exists. [VERIFIED]
- SHA-1 before the copy, after the copy, and of the copy: all three are `b15b7dcb…`. It was rechecked at the end of the work and was unchanged. [VERIFIED]
- All queries ran on the scratch copy with `immutable=1`. No repo script touched prod.

## 3. What the KB holds now

**12 makes, 105 models, 1,619 variants, none marked discontinued** (copy `b15b7dcb`). The per-model list with variant counts is in `discovery_2026-12-11/kb_models_b15b7dcb.txt`. [VERIFIED]

## 4. How discovery was done

kbpipe has its own discovery stage (`kbpipe/discover.py`; README stage 1). It reads the brand pages of CarWale and CarDekho for the 12 makes in scope. A model counts as on sale only when both sites list it as current. Extraction then matches each site version to a KB variant by equal identity (`kbpipe/match.py`). It never uses the old `resolver.py`.

Allowed fetching: CarWale (terms silent) and CarDekho (kept "for now" by the owner, 2026-11-18). robots.txt and Crawl-delay are obeyed under the identity `kbpipe/1.0`, with at least 4 s between requests. No other site was fetched by the tool. The only other source was a few web searches, used to cross-check. Team-BHP, 91wheels, V3Cars and maker sites were not fetched.

The command ran against the **scratch copy**, never prod (`KBPIPE_PROD_DB`, `KBPIPE_RUNS_DIR`, `KBPIPE_BACKUP_DIR`, `KBPIPE_HISTORY_REPO` and `KBPIPE_CHANGELOG` all pointed to scratch):

```
kbpipe run --full --no-write --no-verify --audit none --no-brochure --label discovery_2026-12-11
```

It used no LLM, staged and gated on a scratch staging copy (all five gates passed) and wrote nothing. It took 612 s. Its outputs are in `discovery_2026-12-11/`: `discovery.json`, `run.json`, `RUN_SUMMARY.md`, and the link rows for the models below (`links_flagged.tsv`).

**P15 status.** The resolver fix named in P15 is still listed as open in `CLAUDE.md`, so the freeze still applies to the old ingesters. kbpipe runs fall under amendment D7 (owner-approved 2026-11-13, `CLAUDE.md` on `kb/kbpipe`): kbpipe uses its own equal-identity linker, not `resolver.py`. Even so, this session only read and listed, as the brief asked.

## 5. Model-level result

| Kind | Count |
|---|---|
| In the KB and current on both sites | 103 |
| Current on both sites, not in the KB | 5 |
| Upcoming (not on sale) | 86 |
| Not on sale | 58 |
| Current on one site only | 14 |
| Above the Rs 50 lakh scope cap | 11 |
| KB model no longer listed (discontinued candidate) | 2 |
| Name carries a generation marker | 1 |

## 6. Launches since 2026-11-22 that are missing from the KB

"New since" means the item was not in the 2026-11-18 full run's review list (`review_items_vs_2026-11-18.txt`, marked NEW), or CarWale gives a launch date after 2026-11-22.

| # | Car | What it is | Evidence | KB today |
|---|---|---|---|---|
| L1 | **Honda Alpha** (EV SUV) | **New model.** CarWale launch date 2026-12-02. Three trims, all 51.3 kWh: Core, Pro, Ultra. | CarWale `honda-cars/alpha/` (vid 26416, 26422, 26420); CarDekho `honda/alpha`. Both list it as current. | Absent |
| L2 | **Mahindra XEV 9e "Stiluxe"** | **Model-year change of the XEV 9e, not a new model** (my reading; owner to confirm). CarWale's `mahindra-cars/xev-9e/` page now carries the "XEV 9e Stiluxe" name with launch date 2026-12-08. CarDekho marks `mahindra/xev-9e` discontinued and lists `xev-9e-stiluxe` as current. The new trims are One, Two, Three and Four with 70 or 79 kWh batteries. The KB's trims are Pack One/Two/Three/Three Select and Cineluxe Edition, with 59 or 79 kWh. | CarWale vids 26498–26528; CarDekho `xev-9e-stiluxe`. 14 CarWale versions, 7 also on CarDekho. | XEV 9e has 15 variants, all on the old trim names |
| L3 | **Toyota Innova Hycross** | **Model-year update.** CarWale launch date 2026-11-25. New: GX Hybrid e-CVT 7 and 8 seats, and "Platinum White Pearl" paint versions (CarWale only). Gone from the listing: GX (O) Petrol 7/8, VX (O) Hybrid 7/8, ZX (O) Hybrid 7. | CarWale `toyota-cars/innova-hycross/`; CarDekho `toyota/innova-hycross` (GX Hybrid 7/8 at Rs 23.99 and 24.04 lakh on both sites). | 10 variants; 5 no longer listed; GX Hybrid absent |
| L4 | **Kia Seltos** | Variant change. 4 KB variants are no longer listed: X-Line 1.5 Petrol IVT, HTE(O) 1.5 Turbo iMT, HTK 1.5 Turbo iMT, HTK(O) 1.5 Turbo iMT. | CarWale/CarDekho Seltos listing | Seltos is already a P7 held model |
| L5 | **Tata Sierra** | Variant change. 3 KB variants are no longer listed: Adventure Plus, Accomplished and Accomplished Plus 1.5 Turbo AT (TC). | CarWale/CarDekho Sierra listing | 55 variants |
| L6 | **Mahindra XEV 9e** (old line) | Discontinued candidate. CarWale: not listed under that name. CarDekho: "discontinued". This is the other side of L2. | as L2 | |

**Not launched yet.** The **Volkswagen Virtus facelift** is "upcoming" on both sites (CarWale date 2026-12-11). The KB's Virtus (12 variants) still matches the current listing (9 linked on both sites). Re-check in the next run. [VERIFIED, discovery.json]

**Web cross-check.** The web searches named further November and December items: JSW Combat, Hyundai Venue facelift, Kia Sportage, Mahindra Thar.e, Hyundai Casper and the Toyota Fortuner next generation. None is listed as current on both sites today. JSW is also not one of the 12 makes in scope. Mercedes, MINI and Denza are outside the make scope and price cap. [REPORTED-ONLY, search results; not acted on]

## 7. Gaps that are older than 2026-11-22 (seen in the 18 Nov run, not new launches)

These are listed so they are not mistaken for launches:

- **Models on sale but not in the KB:** Honda ZR-V, MG Hector Tomahawk PHEV and Nissan X-Trail. For each, only one site lists a version with the same identity, so no variant can be added.
- **The run would now add three variants that were already on sale on 18 Nov:** Kia Carens Clavis HTE (O) 1.5 Turbo DCT 7 STR and HTE (O) 1.5 Diesel AT 7 STR, Renault Triber Emotion Turbo MT Dual Tone, and Toyota Fortuner Legender 4X2 AT Dual Tone Limited Edition. Each was in the 18 Nov run's files but not added then.
- **Older facelift flags** (CarWale launch date after the KB's first data, all before 22 Nov): Elevate (2026-10-06), Thar (2026-09-22), Baleno (2026-09-05), Brezza (2026-07-24), Slavia (2026-10-06), Glanza (2026-10-14), Hilux (2026-07-28).
- **Other older items:** Tata Tigor is a discontinued candidate. Honda "Amaze 2nd Gen" is still sold alongside the KB's Amaze.

## 8. What a write run would do as things stand

From the staged change-set of the run above, which was not applied:

- **Adds 2 models and 14 variants:** Honda Alpha (3), "XEV 9e Stiluxe" as a **separate new model** (7), plus the 4 older variants in §7.
- **Writes 238 cells** from two agreeing sites (AGGREGATOR_AGREED_UNVERIFIED) and adds 24,991 confirming provenance rows.
- **Leaves Honda Alpha without a price.** The sites disagree by about 27%: CarWale Rs 14.94 lakh vs CarDekho Rs 18.99 lakh for Core. The web search also called the CarWale figure a possible placeholder.
- **Does not write the XEV 9e Stiluxe prices for 4 of its 7 variants**, where the sites differ (CarWale 18.20 vs CarDekho 22.75 lakh for One 70 kWh, possibly a battery-rental price). It does write the 3 where they agree (79 kWh One, Two and Three).
- **Holds the Innova Hycross (L3) automatically.** CarWale's facelift date makes kbpipe treat it as held (`plan.py:55`), so its new variants and fills go to review.
- **Puts the rest in review, not applied:** 1,566 cells where both sites differ from the KB or could fill a blank, 211 KB variants not found in the listing, and 2 discontinued candidates.

**Problem found:** without a change, a write run would create "XEV 9e Stiluxe" as a second model beside XEV 9e. That conflicts with P7 (a model-year change is held and recorded) and would leave the 15 old XEV 9e variants live. See the plan, item B.
