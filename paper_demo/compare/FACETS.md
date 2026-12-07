# Portal facets used for baseline P1 (read 7 Dec 2026)

**What was read, once:**
- `https://www.carwale.com/robots.txt` (HTTP 200). The `User-agent: *` group does not disallow `/new-cars/`.
- `https://www.carwale.com/new-cars/` (HTTP 200). Only the "Find The Cars Of Your Choice" filter menu was read. No car names, prices or specifications were recorded.

**Facets listed on that page:**
- **Budget:** fixed buckets, "Under 5 Lakh" … "Under 30 Lakh", plus "Luxury Cars".
- **Body Type:** SUV, Sedan, Hatchback, Compact SUV, Compact Sedan, MUV/MPV, Convertible, Coupe, Station Wagon, Minivan, Pickup.
- **Fuel Type:** Petrol, Diesel, CNG, Electric, Hybrid.
- **Transmission:** Automatic, Manual.
- **Seating Capacity:** 5, 6, 7 or 8 seats.
- **Brands:** a separate list. Models are reachable through the brand and model pages, and the site search.
- **No Features facet** appears on the static page. A JavaScript filter panel may offer more; this was not checked.

**How P1 uses them:** P1 filters on the gold requirements that map to these facets:
- `budget_max`, `budget_min` and `budget_around` (treated as an exact range, which is more generous than buckets);
- `body_include`, `fuel_include`, `transmission_family` and `transmission_include`;
- `seats_min`, `makes_include` and `models_include`.

Every other requirement is dropped: required or excluded features, numeric limits, and the `*_exclude` keys. P1 simulates such a filter on CarRec's catalogue. It is not a measurement of CarWale's site.
