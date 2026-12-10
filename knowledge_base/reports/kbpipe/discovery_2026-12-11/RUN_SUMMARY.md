# Run discovery_2026-12-11

**Stopped / not merged:** --no-write: staged and gated, the KB was not touched

## Coverage (before → after)
Source: database counts in `discovery_2026-12-11/run.json`.

- Models: 105 → 107. Variants: 1619 → 1633. Marked discontinued: 0 → 0.
- Filled cells: 41952 → 42146 of 58788 possible.
- Cells with at least one URL-backed evidence row: 32921 → 33186.

| Segment | Models | Variants |
|---|---|---|
| Hatchback | 15 → 15 | 180 → 180 |
| MPV | 11 → 11 | 136 → 139 |
| Pickup | 1 → 1 | 3 → 3 |
| SUV | 66 → 68 | 1175 → 1186 |
| Sedan | 11 → 11 | 121 → 121 |
| Van | 1 → 1 | 4 → 4 |

## Discovery and changes
Source: `discovery_2026-12-11/discovery.json`, `discovery_2026-12-11/run.json`.

- On sale on both sites and already in the KB: 103. New models found: 5. Out of scope by price: 11.
- Models processed this run: 108. Unchanged and skipped: 0. Deferred to the next run: 0.
- Models added: 2. Variants added: 14. Cells written: 238. Existing cells confirmed by both sites: 24991.
- Variants not added because only one site lists them or the sites disagree on identity: 278.
- Existing cells where both sites differ from the KB or could fill a blank (in review, not applied): 1566.
- KB variants not found in the current listing (in review, not marked): 211. Discontinued-model candidates: 2.

## Verification
Source: `discovery_2026-12-11/verify/results.jsonl` only (written by the verifier, read-only).

- Overall: no checked cells. Sample size 0.

| Field type | Accuracy | Checked | Match | Mismatch | Unreachable | Verifier errors |
|---|---|---|---|---|---|---|

No field type is below the 95% bar.

By field type and source class:

| Stratum | Accuracy | Checked |
|---|---|---|

Human agreement sheet: not produced (no checked cells). Fill the last column, then run `kbpipe agreement <file>`.

## Conflicts
Source: `discovery_2026-12-11/conflicts.tsv`.

- 741 conflict(s); 331 above the disagreement threshold.
- Resolution: left null: 414; specific label kept: 323; carwale fuel kept: every CarWale version of the model is a strong hybrid: 4.
- Most frequent fields: transmission (323), claimed_ev_range_km (87), power_bhp (62), torque_nm (53), tyre_pressure_monitoring_system (38), wireless_charging (28), ventilated_front_seats (27), mileage_arai_kmpl (19).

## Cells left blank
Source: `discovery_2026-12-11/flags.tsv`.

- SINGLE_SOURCE: 915
- NO_SOURCE: 686
- POWERTRAIN_DIFFERS: 471
- VARIANT_NOT_ADDED: 278
- CONFLICT: 11

## Waiting for you
421 item(s) in `discovery_2026-12-11/REVIEW_discovery_2026-12-11.md`. Top of the list:

- R001 (PRICE_CHANGE): Tata Nexon: price_ex_showroom on 80 variant(s) differs from the KB
- M-Honda-elevate (FACELIFT): Honda Elevate: CarWale gives launch date 2026-10-06, after the KB's first data for this model (2026-06-25)
- M-Mahindra-thar (FACELIFT): Mahindra Thar: CarWale gives launch date 2026-09-22, after the KB's first data for this model (2026-06-25)
- M-Mahindra-xev9e (DISCONTINUED_CANDIDATE): Mahindra XEV 9e: CarWale: not listed, CarDekho: discontinued
- M-Maruti-baleno (FACELIFT): Maruti Suzuki Baleno: CarWale gives launch date 2026-09-05, after the KB's first data for this model (2026-06-22)
- M-Maruti-brezza (FACELIFT): Maruti Suzuki Brezza: CarWale gives launch date 2026-07-24, after the KB's first data for this model (2026-06-22)
- M-Skoda-slavia (FACELIFT): Skoda Slavia: CarWale gives launch date 2026-10-06, after the KB's first data for this model (2026-06-25)
- M-Tata-tigor (DISCONTINUED_CANDIDATE): Tata Tigor: CarWale: not listed, CarDekho: discontinued
- M-Toyota-glanza (FACELIFT): Toyota Glanza: CarWale gives launch date 2026-10-14, after the KB's first data for this model (2026-06-24)
- M-Toyota-hilux (FACELIFT): Toyota Hilux: CarWale gives launch date 2026-07-28, after the KB's first data for this model (2026-06-24)
- M-Toyota-innovahycross (FACELIFT): Toyota Innova Hycross: CarWale gives launch date 2026-11-25, after the KB's first data for this model (2026-06-24)
- R002 (PRICE_CHANGE): Tata Sierra: price_ex_showroom on 52 variant(s) differs from the KB

## Gates
Source: `discovery_2026-12-11/run.json`.

- schema: pass — schema 87b7f560cd53, integrity ok, 297 known orphans
- provenance: pass — 226 of 226 new or changed cells have provenance
- rows: pass — evidence_amendment 690->690; evidence_quarantine 1636->1636; field_provenance 153275->191027
- explained: pass — 39785 changed rows, all in the run log
- reviews: pass — 0 new or changed review rows have provenance
- idempotency re-run: 0 changes

## Cost and runtime
- LLM calls: 0 (none). Cost: Rs 0 (free tier).
- Pages fetched: 263 from the network, 1435 from cache, 0 failed.
- Runtime: 10 minutes.
