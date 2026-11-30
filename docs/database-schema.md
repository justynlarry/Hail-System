# Database Schema

Storm outreach system — reference document for the data model.
Started during planning; now the reference for the live schema, through `sql/069`. Update it in the same commit as a migration.

---

## How the database works

The system has two halves that never touch each other directly.

**The weather half** is free and automatic. A nightly job pulls Local Storm
Reports from the Iowa Environmental Mesonet, stores them at full lat/lon
fidelity, and does nothing else. It runs whether or not anyone is watching.

**The property half** costs money and only runs when a person asks for it.
Someone browses the storm history, decides an area is worth working, and
triggers a RentCast pull for listings in the affected zip codes.

**The two halves meet in exactly one table:** `storm_listing_matches`. That
table records "this listing was within N miles of that storm report," and it is
what every outbound email hangs off.

The flow, end to end:

```
  IEM (free, nightly)
         │
         ▼
    iem_data ────spatial────> zcta_boundaries
   (points)                          │
      │                           equality
      │                              ▼
      │                        coverage_zips
      │                     (territory filter)
      │                              │
      │                              ▼
      │                          zip list
      │                              │
      │                     ┌────────┴────────┐
      │                     │  HUMAN CLICKS   │
      │                     │  PULL  (spend)  │
      │                     └────────┬────────┘
      │                              │
      │                RentCast (paid, on demand)
      │                              │
      │                              ▼
      │                     properties ──> listings
      │                                        │
      └────────> storm_listing_matches <───────┘
                          │
                          ▼
                     send_log ──> realtors
                          │            │
                          │            ▼
                          └───────> dnc_list
```

### Principles the schema follows

**Store the finest granularity you receive.** Storm reports keep their exact
coordinates rather than being collapsed to zip codes at write time. The buffer
radius is a tuning parameter that will change; storing derived zips would mean
re-ingesting history every time it does.

**Anything describing a past event stores its own copy of the facts.** The send
log records the email address actually used, not a pointer to the agent's
current address. The listing records the agent as RentCast reported them at the
time. Entities change; history must not.

**Rules that must hold live in the database, not the interface.** The
suppression check, the uniqueness constraints, and the frequency cap are
enforced where the data is. The UI makes rules visible; the database makes them
true.

**Nothing is deleted.** Suppressions are marked removed, users are deactivated,
templates are superseded. Every audit column points at a row that must still
exist.

**Nothing sends automatically.** The database supports a human clicking send.
There is no path from the nightly ingest to an outbound email.

---

## Key strategy — ours versus theirs

Three kinds of identifier appear in this schema, and mixing them up is the
easiest way to get in trouble.

### Third-party keys

| Key | Source | Stability |
|---|---|---|
| `rentcast_id` | RentCast | Derived from the address string. Stable in practice, but a formatting change upstream (`Hargis St` → `Hargis Street`, a unit number appearing) mints a *new* id for the same physical house. |
| `zcta5` | US Census | Very stable. Redrawn only after a decennial census. |
| `mls_number` | Regional MLS | Stable per listing, but not unique across different MLS organizations. |
| `provider_message_id` | Email provider | Opaque. Only meaningful for matching bounce notifications back to a send. |

We accept these as given. We do not attempt to correct or normalize them.

### Our own surrogate keys

Every table we control uses a system-generated `BIGINT` primary key:
`iem_id`, `listing_id`, `realtor_id`, `match_id`, `send_id`, `template_id`,
`emp_id`, `pull_id`, `api_log_id`, `dnc_id`.

Reasons: they are single-column, so foreign keys stay simple; they never change,
so history stays intact; and they do not depend on any third party's formatting
decisions.

### Natural keys, enforced as unique constraints

Surrogate keys do not prevent duplicates on their own. Each table that ingests
external data also carries a unique constraint on its natural key:

| Table | Natural key | Why |
|---|---|---|
| `iem_data` | (utc_datetime, latitude, longitude, report_text, magnitude) | Makes the overlapping nightly ingest window idempotent |
| `listings` | (rentcast_id, list_date) | One row per time a house was listed |
| `realtors` | email_norm | Email is the only identifier we have for a person |
| `dnc_list` | email_norm | Suppression is per address |
| `storm_listing_matches` | (iem_id, listing_id, radius_used) | Lets the same pairing exist at multiple radii |
| `report_types` | (report_type, report_text) | The code alone is not unique — `R` is both RAIN and HEAVY RAIN |

### The one deliberate denormalization

`send_log.realtor_id` is reachable by walking
`match_id → listing_id → realtor_id`. It is stored directly anyway, because the
frequency-cap check runs on every single send and a two-hop join for that query
is not worth the normalization purity. The write path is responsible for
setting it correctly.

---
# Tables

Sixty-eight tables (`sql/` has 68 `CREATE TABLE`s, counted 2026-11-30, `sql/070` included). The live database also holds `us_gaz`,
`us_lex` and `us_rules`, which the `address_standardizer_data_us` extension creates (`sql/024`); they are not ours.
Grouped by which half of the system they belong to.

**Role search_path.** `sql/032` sets `search_path = "$user", public` for
`hail_app` and `hail_ingest`, taking `tiger` and `topology` off it: `tiger`
holds empty SRID 4269 tables, so an unqualified name could query an empty NAD83
table instead of failing. The extensions stay installed.

---

## Weather side

### `report_types`

Reference data. 37 rows, one per distinct storm report type. Effectively static —
changes only if the NWS introduces a new type.

Holds the *meaning* of a report, separate from the reports themselves: what a
magnitude value is measured in, and whether the type is worth acting on.

| Field | Purpose |
|---|---|
| `report_type` | One-character IEM code. **Not unique on its own** — part of the composite PK |
| `report_text` | Textual type, e.g. `HAIL`, `NON-TSTM WND GST`. Other half of the PK |
| `mag_unit` | `inches`, `mph`, or `none`. **Nullable** — NULL where `unit_confidence` is `unknown`, which is a different statement from `none`. `none` means the type has no magnitude; NULL means we do not know what the magnitude is measured in. 7 of 37 rows are NULL |
| `unit_confidence` | `certain` / `inferred` / `unknown`. Derived from the type name only — inferring units from value ranges produced wrong answers (tornado EF numbers read as inches, heat index as mph) |
| `roof_relevant` | Whether this type triggers outreach. **The reason this table exists** — adding wildfire later is an `UPDATE`, not a deploy |
| `min_magnitude` | `NUMERIC(6,2)`, nullable. Outreach floor for this type; NULL means no floor. Same scale as `iem_data.magnitude`, so comparison needs no cast. `CHECK` blocks a floor on a type whose `mag_unit` is not `inches` or `mph` — a threshold on `TSTM WND DMG` has nothing to compare against and would silently exclude everything |

**The NULL-magnitude semantic, which the DDL cannot show.** When
`min_magnitude` is set and a report's `magnitude` is NULL,
`magnitude >= min_magnitude` evaluates to UNKNOWN — not TRUE — so the report is
**excluded**. For a wind gust with no recorded speed that is the right answer: it
cannot be assessed against a threshold. But it has a consequence worth stating
plainly: **a type cannot have both a floor and an include-the-unmeasured
behaviour.** Choosing a floor is also choosing to drop that type's unmeasured
reports.

Referenced by `iem_data` and optionally by `email_templates`.

---

### `report_sources`

Reference data. 36 rows observed in ten years of Colorado. What a reporting
source is and how much its reports should be trusted.

| Field | Purpose |
|---|---|
| `source` | PK. The normalized source string, `upper(trim(...))`. `CHECK (source = upper(trim(source)))` |
| `display_name` | Human label for the UI, e.g. `Trained Spotter` |
| `confidence_tier` | `high` / `moderate` / `low` / `unrated`. `NOT NULL DEFAULT 'unrated'` so a newly discovered source can be inserted before anyone has judged it |
| `is_automated` | Whether the source is an instrument rather than a person. Nullable — unknown for a source nobody has classified |
| `notes` | Free text |
| `added_at`, `added_by`, `removed_at`, `removed_by` | Audit and retirement, same removal-pair CHECK as `coverage_zips` and `dnc_list` |

**There is deliberately no foreign key from `iem_data`.** `report_source` is free
text typed at individual NWS offices. The archive contains `DEPARTMENT OF HIG`
and `DEPT OF` — truncated mid-word, one report each. An FK would have failed the
nightly ingest on those rows and on every future variant, which is the one thing
the ingest must never do.

`report_types` can carry an FK because 37 NWS types are a closed set. Sources are
not, and never will be.

So this is modelled the way `zcta_boundaries` is: a lookup you `LEFT JOIN` when
you need it, never a constraint that can break a write. An unrecognized source
yields a NULL tier and the UI shows "unrated" rather than dropping the report.

**The join is `iem_data.report_source_norm = report_sources.source`, never the
raw `report_source`.** Both sides are `upper(trim(...))`, and the CHECK on
`source` is what guarantees the right-hand side stays that way. The failure this
prevents is the same class as an email-normalization mismatch: the join silently
returns nothing and no error is raised.

**This table is what supplies the confidence signal.** `report_qualifier` is
explicitly not that signal — `M` tracks reporter training, not instrumentation.
The 36 rows carry the distinction that actually matters: `ASOS` and `AWOS` are
instruments, `PUBLIC` is a stranger on a phone, `TRAINED SPOTTER` is someone who
took the class.

The statistics that informed the tiers — report counts, per-qualifier
breakdowns, hail measured-rates — live in `reference/sources.csv` and
`reference/data_quality_notes.md`, deliberately not here. They describe one
ten-year extract and go stale the moment the nightly job runs. The durable fact
is the judgment, not the evidence for it.

---

### `iem_data`

Storm reports. One row per NWS Local Storm Report. ~135k rows for ten years of
Colorado, growing by a handful daily. The only table fed by an automatic job.

| Field | Purpose |
|---|---|
| `iem_id` | Surrogate PK |
| `utc_datetime` | Report timestamp. **UTC, always.** Converted to `America/Denver` at display only — a Front Range evening storm crosses midnight UTC and will split across two calendar days if grouped naively |
| `latitude`, `longitude` | `NUMERIC(9,6)`. Two decimals of real precision from IEM (~1km) |
| `geom` | `GEOMETRY(Point, 4326)` generated from lat/lon. **GiST indexed** — this index is the entire performance story for the buffer query |
| `magnitude` | `NUMERIC(6,2)` NULL. Meaning depends on type — join `report_types` to interpret. **IEM sends the literal string `None` as its null marker**; coercing it to 0 produces 549 magnitude-zero tornadoes |
| `report_type`, `report_text` | Composite FK → `report_types` |
| `nws_issuer` | Forecast office. Colorado: `BOU`, `PUB`, `GJT`, plus `GLD` and `CYS` on the borders |
| `report_source` | Free text, entered by the reporting office. Inconsistent case |
| `report_source_norm` | Uppercased/trimmed. Match on this, never on the raw field |
| `report_qualifier` | `M`/`E`/`U`. **Does not mean what it says for hail** — tracks reporter training, not instrument measurement. Both M and E values land on the same coin/ball catalog |
| `county`, `state` | As reported |
| `nws_geo_code` | UGC, e.g. `COC081` = CO + county-type + FIPS 081. Free county crosswalk. **Null before mid-2022** |
| `nws_geo_name` | IEM's `UGCNAME` — the county name that goes with the UGC. Null on the same rows |
| `remark` | Free text. On damage reports with no magnitude, this is where the content is |
| `ingested_at` | When we pulled it. **Indexed**, `iem_data_ingested_at_idx` on `(ingested_at DESC)` — added `sql/016`, 2026-09-21, so the activity feed's "new since last login" query (which filters on this, not on `utc_datetime`) doesn't scan the whole archive on every page load |

Unique on `(utc_datetime, latitude, longitude, report_text, magnitude)`,
declared `UNIQUE NULLS NOT DISTINCT`. This is what makes the nightly job safe: it
pulls a 30-hour overlapping window and lets `ON CONFLICT DO NOTHING` discard
repeats, so a failed night self-heals rather than leaving a permanent hole.

**`NULLS NOT DISTINCT` is load-bearing.** By default SQL treats two nulls as
distinct, so two rows identical in every column but with null `magnitude` would
both insert — and null magnitude is exactly the IEM `None` trap, 3,353 of 135,856
rows. Without it the overlapping window duplicates those rows every single night,
and a duplicated `iem_data` row multiplies into duplicate matches and duplicate
sends. Requires PostgreSQL 15+.

Never trimmed. 135k rows is small for Postgres; deleting old data would cost the
ability to answer "when did this zip last get hit" and to replay history at a
different radius.

---

### `report_zip_distances`

Added `sql/017_report_zip_distances.sql`, 2026-09-21. Every zip within the
ceiling of every report, with the nearest-edge distance already computed and
stored — same reasoning that made `storm_listing_matches` a table: reports
never change, TIGER polygons change once a year, so the spatial math is
worth doing once rather than on every query.

| Field | Purpose |
|---|---|
| `iem_id` | FK → `iem_data`. Half of the composite PK |
| `zcta5` | **No FK.** A foreign key to `zcta_boundaries` would block a TIGER reload, the same reason `coverage_zips` accepts the risk elsewhere in this schema |
| `distance_m` | `DOUBLE PRECISION`, `CHECK (distance_m >= 0)`. Report point to nearest edge of the zip polygon, geography (spherical) math — 0 when the report falls inside the zip |

`PRIMARY KEY (iem_id, zcta5)`.

**Maintained entirely by an `AFTER INSERT` trigger on `iem_data`**
(`iem_data_compute_zip_distances`, calling `hail_compute_zip_distances()`),
so a report cannot exist without its distances already computed. An absent
`(iem_id, zcta5)` row means "that zip is outside the ceiling," never "not
computed yet" — the table is entirely derived, and truncating and
rebuilding it is not deletion under this schema's "nothing is deleted"
rule. `AFTER`, not `BEFORE`, because `iem_data.geom` is itself a generated
column and is not yet computed inside a `BEFORE` trigger. Accepted
tradeoff: a bug in the trigger function stops ingest outright rather than
silently skipping distances — loud over silent, the same choice
`counts_consistent` makes on `ingest_runs`.

**The ceiling is a function, not a Python constant:**

```sql
hail_pair_ceiling_m() RETURNS double precision  -- 16093.44 m, 10 miles
```

A trigger cannot read `tuning.py`, and a number that exists in two places
drifts. Every one of `storms.py`'s six projections calls
`hail_assert_radius_within_ceiling(radius_m)` from the shared `_FROM_WHERE`
clause; it raises rather than silently truncating if a query ever asks for
a radius past what's been precomputed. Raising the ceiling means a new
migration (`CREATE OR REPLACE` on the function) and a full recompute —
`tuning.py` carries a comment pointing back here so the two numbers don't
drift apart.

**Covers all 33,791 US ZCTAs**, not just `coverage_zips`, so adding a
coverage zip later needs no recompute — the distances to it already exist.

**Backfilled for history**, since the trigger only covers rows inserted
after it was created: `scripts/backfill_zip_distances.py`, batched by
`iem_id` range and resumable, run as `hail_ingest` (the same role the
trigger's own `INSERT` runs as — see grants below). `storms.py`'s switch to
joining this table instead of a live `ST_DWithin` deploys only once the
backfill has finished and old-vs-new output is verified identical; see
`docs/phases.md`, Phase 3 close.

**Grants**, in the same transaction as the table and trigger: `hail_ingest`
gets `SELECT` on `zcta_boundaries` (needed by the trigger's own query) and
`SELECT, INSERT` on `report_zip_distances` — `SELECT` because the backfill
script's resumability check reads this table, not just writes it.
`hail_app` gets `SELECT` only, which is what `storms.py`'s queries need.

---

## Reference Data

### `zcta_boundaries`

Zip code shapes from Census TIGER/Line. ~33,000 rows nationwide, a few hundred MB.
Loaded once, never written to.

| Field | Purpose |
|---|---|
| `zcta5` | 5-digit ZCTA code, PK |
| `geom` | `GEOMETRY(MultiPolygon, 4326)`. The outline — often thousands of coordinate pairs per zip. **Two GiST indexes**: `zcta_boundaries_geom_gix` on `geom` for geometry predicates, and `zcta_boundaries_geog_gix` on `(geom::geography)` for distance-in-metres — see below |
| `centroid` | Generated: `ST_PointOnSurface(geom)`. Verified: 0 of 33,791 fall outside their own polygon. `ST_PointOnSurface` rather than `ST_Centroid` because the centroid of a C-shaped or donut-shaped ZCTA can land outside the polygon |
| `land_area` | From Census attributes |

**No foreign keys.** Joined spatially, not relationally. Nothing in the database
enforces a relationship between a storm report and a zip — that is computed on
every query.

Appears in exactly one operation: turning a storm report point into a list of
zips to hand to RentCast. Everything downstream works with zip strings.

**The buffer query needs the geography index, not the geometry one.** The query
is written in metres, so it casts:

```sql
ST_DWithin(geom::geography, point::geography, 8046.72)   -- 5 miles
```

That cast is evaluated per row, so it **cannot** use a plain index on `geom`.
Measured on the full 33,791-row national table: parallel sequential scan,
**17.9 seconds**. With a GiST index on the cast expression itself, the same query
plans as a bitmap index scan and runs in **22 ms** — an 855× difference, and the
index takes 10 seconds to build.

Both indexes are kept because they serve different predicates: `geom_gix` for
`ST_Intersects` / `ST_Contains`, `geog_gix` for distance in metres. The
alternative — a degrees-based `ST_DWithin` on raw geometry — does use `geom_gix`
but is wrong in a way that hides: a degree of longitude is 85.6 km at the Front
Range and 111 km at the equator, so a fixed degree radius silently changes size
with latitude.

Loaded in EPSG 4326 to match IEM and RentCast coordinates. Mixing coordinate
systems fails silently — the join runs, returns too few rows, and never errors.

ZCTAs are the Census approximation of USPS zip codes. They do not match exactly
at the edges, and some PO-box-only zips have no ZCTA. Fine for finding storm
areas; not authoritative for mail.


### `county_boundaries`

Added `sql/012_counties.sql`, 2026-09-14 — additive, since `004_weather.sql` is
frozen post-backfill. County shapes from Census TIGER/Line, nationwide. Loaded
once, never written to, same load path as `zcta_boundaries` (reproject
NAD83 → WGS84, stage, merge with `ON CONFLICT DO NOTHING`).

| Field | Purpose |
|---|---|
| `county_fips` | 5-digit FIPS code, PK |
| `state_fips` | 2-digit state FIPS, redundant with the leading digits of `county_fips` but kept as its own column rather than parsed out on every use |
| `name` | County name, as TIGER has it |
| `geom` | `GEOMETRY(MultiPolygon, 4326)`. One GiST index, `county_boundaries_geom_gix` — no separate geography index yet, because nothing has needed a distance predicate against it, only containment (see below) |

**No foreign keys.** Joined spatially, like `zcta_boundaries` — nothing
enforces a relationship between a report and a county in the schema.

**Why this table exists rather than trusting a column already on `iem_data`.**
Three other county sources exist and all fall short: `nws_geo_code` (UGC) is
null before mid-2022; `iem_data.county` is free text with case variants (`EL
PASO` vs. `El Paso`, 64 such groups); and neither answers "which county is
*this zip* in," which is the actual browse-by-county question — a report's
county and an affected zip's county are not always the same thing. See open
question 4, below, for the full resolution history.

**Verified cheap to query, not just present.** `EXPLAIN (ANALYZE, BUFFERS)`
against the live archive: an `ST_Contains` join from `iem_data.geom` always
plans as `Index Scan using county_boundaries_geom_gix`, 0.55 ms warm for one
report, 1.97 ms warm for a 9-report storm day (decision-log, 2026-09-15).
**Loaded on `hail-dev`: 3,235 rows**, confirmed by a live count.

**Not yet consumed anywhere.** No query joins against it yet — the web app's
territory browse groups by `zip` or `city` only, not county.

### `municipal_boundaries`

Added `sql/021_municipal_boundaries.sql`, 2026-09-23. One row per incorporated
Colorado municipality, from DOLA's dissolved municipal layer
(decision-log, "Municipal boundaries from DOLA's dissolved layer…"). **Loaded on
`hail-dev`: 274 rows.** Groundwork for the parked permits and jurisdiction
work, allowed as a deliberate exception to the phase rule. It is not part of
Phase 4.

| Field | Purpose |
|---|---|
| `place_fips` | `CHAR(5)` PK, `CHECK` five digits. DOLA's `city` field, which is the Census place code (Denver `20000`), **not a name** |
| `name` | DOLA's `first_city` |
| `geom` | `GEOMETRY(MultiPolygon, 4326)`, GiST index `municipal_boundaries_geom_gix`. Fetched with `outSR=4326` (DOLA is natively 3857), then `ST_MakeValid` → `ST_CollectionExtract(…, 3)` → `ST_Multi`: 65 of 274 arrived invalid |
| `source_attrs` | `JSONB`, every source attribute as received, except DOLA's literal string `'null'`, which is stored as JSON null |
| `source_url` | The layer's REST URL |
| `source_edited_at` | The layer's `dataLastEditDate`. DOLA republishes nightly, so this dates the publish, **not** a boundary change |
| `loaded_at` | `TIMESTAMPTZ`, default `now()` |

**Replaced wholesale on reload**, by `DELETE` + `INSERT` in one transaction in
`scripts/load_municipal.sh`, unlike the ZCTA and county loads' `ON CONFLICT DO
NOTHING`: an annexation must replace the old boundary. Fetched by
`scripts/fetch_municipal.py` into `data/raw/dola/`.

**A point in no row is unincorporated**; its county comes from
`county_boundaries`. Jurisdiction is always this point-in-polygon, never a
mailing-address city (decision-log 2026-09-23).

**Known source error, loaded as received:** Hudson appears twice, as `37820`
(the town) and `03782` (one 2024 annexation, mistyped code). The fix belongs in
a correction table (parking-lot item 75), not in this table or its loader.

**Grants:** `hail_app` gets `SELECT`. **Not yet consumed** by any query in the
app.


### `coverage_zips`

RBI's service territory. The list of ZCTAs worth spending a RentCast call on.
183 rows. Reference data, but unlike `zcta_boundaries` it is ours and it will
be edited.

Derived from a one-hour drive time from the Fraser Ave office, extended down
I-25 to Colorado Springs and north to the Fort Collins/Wellington line.

| Field | Purpose |
|---|---|
| `zcta5` | PK. FK → `zcta_boundaries`. **A ZCTA, not a USPS zip** — see below |
| `area_name` | Human label, e.g. `Peyton/Falcon`, `Windsor`. What the territory is called out loud |
| `reason` | Free text. Why this is in scope. **The field that will be empty in six months if it is not filled in now** |
| `added_at`, `added_by` | FK → `users` |
| `removed_at`, `removed_by` | **Nullable.** Populated only if territory is dropped |

`CHECK ((removed_at IS NULL) = (removed_by IS NULL))` — the two removal columns
move together. A removal date with no author is a half-written row, and there is
no reason the database should accept one. `dnc_list` wants the same constraint
on its own removal pair.

**This is not a link in the storm → match chain.** There is no relationship
between `coverage_zips` and `iem_data`, in either direction. A storm reaches
coverage only by passing through geometry, and only at read time:

```
iem_data ──spatial──► zcta_boundaries ──equality──► coverage_zips
```

The first hop is `ST_DWithin`; the second is an ordinary join on the zip string.
Coverage constrains which zips leave that query. It does not constrain which
storms enter the system.

**Ingest stays unfiltered.** The nightly IEM job does not consult this table.
Same argument as storing full lat/lon rather than derived zips: territory is a
tuning parameter. If ingest dropped out-of-area reports, taking on Pueblo next
spring would leave a permanent hole in history, fillable only by re-ingesting
from an archive that may not cooperate.

**The enforcement point is the RentCast pull.** That is the only place money is
spent, so that is where the rule has to hold — not in the UI having filtered the
zip list. Secondarily it is a browse default ("storms that touched our
territory"), but that one is a filter the user can switch off, not a gate.

**Why `zcta5` and not `zip_code`.** These have to be ZCTAs; a zip with no polygon
cannot be reached through the spatial join and cannot be checked against
territory. Naming the column `zip_code` invites someone to insert a plausible
USPS zip that matches nothing. The name carries the constraint.

**Why the FK to `zcta_boundaries`.** The first hand-built version of this list was
193 entries, of which 10 had no ZCTA polygon — PO-box-only zips (`80502`, `80522`,
`80539`, `80632`, `80638`, `80901`), institutional zips (`80225` Federal Center,
`80523` CSU, `80639` UNC), and one (`80213`) that is not an assigned zip at all.
5%, and it took a purpose-written script against the raw TIGER `.dbf` to find
them. The FK makes that row uninsertable rather than periodically re-detected,
and it means the rule survives whoever expands the territory later without
having read this paragraph.

Cost: TIGER must load before coverage, and a decennial boundary revision that
retires a ZCTA will block the reload until it is reconciled by hand. That is a
loud, attended event roughly once a decade, traded against a silent hazard that
is otherwise always on.

Note that dropping those 10 lost no geographic coverage — every one sits inside a
city already covered by its residential ZCTAs.

**This table breaks the surrogate-key convention deliberately.** Every other table
we control uses a generated `BIGINT`. This one is keyed on a third party's
identifier because the whole point of the row is to name a Census polygon, and a
surrogate would add a join without adding stability — `zcta5` is the most stable
third-party key in the schema, redrawn only after a decennial census.

**Nothing is deleted.** Dropping territory sets `removed_at` and `removed_by`.
Every query that reads this table filters on `removed_at IS NULL`. Retaining
removed rows is what makes "we stopped working Greeley in March" answerable.

**What this table does not answer:** which ZCTAs fall inside the drive-time area
but were never added. That is the question that finds missing territory rather
than dead entries, and it is a genuine spatial query — buffer the office point,
intersect `zcta_boundaries`, anti-join `coverage_zips`. Worth running once TIGER
is loaded, to catch anything eyeballing a map missed.


---

## Property side

### `properties`

One row per physical house.

The test for whether a field belongs here: **would it still be true in five
years, when the house is listed by a different agent at a different price?**
Year built yes, price no.

| Field | Purpose |
|---|---|
| `rentcast_id` | PK, from RentCast. Derived from the address string |
| `property_address` | Full formatted address |
| `address_1`, `address_2` | Street, unit |
| `city`, `state`, `zip_code`, `county` | Address components |
| `state_fips`, `county_fips` | Census codes. **Join key to Census data** — the same crosswalk `iem_data.nws_geo_code` gives you on the weather side |
| `list_latitude`, `list_longitude` | Property coordinates. Used for point-to-point distance in matching |
| `geom` | `GEOMETRY(Point, 4326)`, **generated** from `list_longitude`/`list_latitude` — added `sql/014_properties_geom.sql`, 2026-09-18, matching `iem_data.geom`'s pattern so it cannot drift from the coordinates it derives from. **Two GiST indexes**, same split as `zcta_boundaries`: `properties_geom_gix` on `geom` for geometry predicates, `properties_geog_gix` on `(geom::geography)` for the distance-in-metres math `storm_listing_matches` needs |
| `property_type` | Single Family, Condo, etc. Filter for excluding multifamily |
| `bedrooms`, `bathrooms`, `square_footage`, `lot_size`, `year_built`, `hoa_dues` | Structural attributes |
| `created_date` | When *RentCast* first saw the property |
| `first_seen_at` | When *we* ingested it. A different fact — since pulls are user-initiated, the gap can be weeks. The same distinction is drawn on `listings` |
| `address_key` | **Generated**, `sql/024`/`sql/025`, 2026-09-26: `GENERATED ALWAYS AS (address_key(property_address)) STORED`. Parses the address via PostGIS's `address_standardizer` into `house_num \| coalesce(predir, sufdir) \| name \| suftype \| unit \| postcode` — a directional's position is made irrelevant while its value is kept, so `1677 Rosemary` and `1677 S Rosemary` stay distinct. City is deliberately excluded (RentCast reports different city names for the same house across municipal boundaries). **`NULL`** when the address has no house number (vacant land, `Tbd` parcels, some rural road-and-number formats) — those can't be told apart by address and are never merged. Generated, not written by the upsert, specifically because a plain written-once column would go stale: `upsert.py`'s `ON CONFLICT` updates `property_address` on every re-pull, and a key computed only at insert wouldn't follow an address correction. `address_key(text)` must be used on any typed search input too (Phase 6), or the comparison is against differently-shaped strings |

**Known weakness:** because the key comes from the address string, an upstream
formatting change mints a new id for the same building. Would produce two rows
for one house. `address_key` (above) now identifies these — 21 groups, 42
properties, as of 2026-09-26 — but nothing yet acts on that identification;
see parking-lot item 55.

**`address_key()` reads `address_standardizer`'s reference tables
(`us_lex`, `us_gaz`, `us_rules`) internally.** `hail_app` needs `SELECT` on
all three for the function to work under the app's own role, not just under
an admin connection — missing in the first version of `sql/024`, found in
review, granted before anything relied on it.

Has no storm awareness at all. It is a catalog of buildings.

---

### `listings`

One row per *time a house was for sale*. Many-to-one with `properties`.

| Field | Purpose |
|---|---|
| `listing_id` | Surrogate PK. Exists so downstream FKs are one column instead of two |
| `rentcast_id` | FK → `properties` |
| `list_date` | Most recent list date. Second half of the natural key |
| `list_status` | `Active` or `Inactive` only |
| `list_price`, `list_type` | Price; Standard / New Construction / Foreclosure / Short Sale. **New Construction is not worth outreach** — a brand new roof is not a hail claim |
| `list_removed_date`, `list_last_seen`, `list_days_on_market` | Listing lifecycle |
| `list_mls_name`, `list_mls_number` | Identifies the *listing*, not the agent or office. Useful for looking a property up in REcolorado directly |
| `list_agent_name`, `list_agent_phone`, `list_agent_email` | **Snapshot** — who RentCast said listed it, at the time |
| `list_agent_email_norm` | `lower(trim(list_agent_email))`. **Not unique.** Many listings sharing one agent email is the normal case, not a duplicate — agent identity uniqueness lives on `realtors.email_norm`, not here |
| `list_office_name`, `list_office_phone`, `list_office_email`, `list_office_website` | Brokerage snapshot |
| `list_office_email_norm` | `lower(trim(list_office_email))`. Not unique, for the same reason as `realtors.office_email_norm` |
| `realtor_id` | FK → `realtors`. **Nullable** — some listings have no agent block |
| `raw_payload` | `JSONB` of the full RentCast response. Cheap insurance for fields not mapped today, including `history` |
| `first_seen_at` | When *we* ingested it |
| `created_date` | When *RentCast* first saw it. Different fact — since pulls are user-initiated, the gap can be weeks |

Unique on `(rentcast_id, list_date)`.

**The agent fields are duplicated here on purpose.** `list_agent_*` records what
was true at listing time; `realtors` is the resolved current understanding of
that person. Jen may be `jw@kw.com` today and `jennyw@gmail.com` next year — the
listing preserves who listed it under what name, the realtor row tracks her
going forward. Neither is redundant. Do not "normalize" this away.

---

### `realtors`

Resolved agent identities. Keyed on email.

Exists for exactly two reasons: contact frequency capping, and tying send
history to a person rather than to scattered listing rows.

| Field | Purpose |
|---|---|
| `realtor_id` | Surrogate PK |
| `agent_name` | As received. Single display string — MLS feeds do not split first/last |
| `agent_email` | **Nullable.** Some feeds give a name and phone but no email |
| `email_norm` | Lowercased/trimmed. UNIQUE where not null. Match on this |
| `agent_phone` | 10 digits, unformatted |
| `agent_office_name`, `agent_office_phone`, `agent_office_email` | Brokerage |
| `office_email_norm` | `lower(trim(agent_office_email))`. **Deliberately not unique** — one brokerage address is shared by every agent in the office. Exists to pre-flight a batch against `dnc_list`; see open question 9 |
| `first_seen_at`, `last_seen_at` | Most recent listing they appeared on |

**Rows are created during a pull:** if the incoming normalized email is not
present, insert; if it is, link and update `last_seen_at`. Email is the only
matching rule.

**Deduplication is deliberately not attempted.** Jen Watson may appear five
times under five addresses. That is acceptable. Merging on name similarity risks
linking a live agent to a suppressed one — over-emailing is a recoverable
annoyance, wrongly silencing a working agent is invisible and permanent.

**No suppression flag lives here.** See below.

---

### `dnc_list`

The suppression list. Answers one question: *may we send to this address?*

| Field | Purpose |
|---|---|
| `dnc_id` | Surrogate PK |
| `email_raw` | As received |
| `email_norm` | Lowercased/trimmed. **Unique among active rows** (`dnc_list_email_norm_active`, `WHERE removed_at IS NULL`, `sql/068`, item 311; UNIQUE over every row before that). **This is the enforcement key** |
| `added_at`, `added_by` | When, and the `emp_id` of who suppressed it — the system account's `emp_id` for machine-initiated rows (bounces, complaints, the legacy import) |
| `source` | `reply` / `unsubscribe` / `hard_bounce` / `complaint` / `manual` / `legacy_import` / `newsletter` (`sql/061`). `unsubscribe` is the hail system's own Constant Contact account, written by the sync, and the by-level report credits it to our emails; `newsletter` is RBI's separate newsletter account, brought in by hand (item 129); `legacy_import` is the 2026-09-29 lists. **Bounces mean bad data; complaints mean bad targeting or copy.** Count them separately when watching deliverability |
| `reason` | Free text |
| `realtor_id` | FK, nullable. Convenience only, never a requirement: suppression is enforced on `email_norm`. Kept by the database (`sql/064`, item 130): a new suppression is linked to the realtor with its address (`dnc_list_link_realtor`, BEFORE INSERT on `dnc_list`), and a new realtor links the suppressions with its address (`realtors_link_dnc`, AFTER INSERT on `realtors`). The insert trigger repeats `lower(trim(email_raw))`, because a generated column is not computed yet in a BEFORE trigger, so it must change with `email_norm` if that ever changes |
| `name_at_add`, `phone_at_add` | For the best-effort second-address pass — **feeds human review, never automatic enforcement** |
| `removed_at`, `removed_by` | **Nullable.** Populated only if a suppression is reversed. The removed row stays as history, and the address can be suppressed again by a new active row beside it (`sql/068`). Every insert names the index (`ON CONFLICT (email_norm) WHERE removed_at IS NULL`). The unsubscribe sync inserts only when the address has no row at all, so an admin's removal is reported as a conflict, not undone (decision log 2026-10-07) |

**Why this is a table and not a flag on `realtors`:** if Jen exists five times
under five emails, marking one row leaves four sendable. She asked not to be
contacted at an *address*. Keying on email also allows suppressing addresses
never seen as a realtor — a bounce, a forwarded complaint, a phone call to the
office.

**Every normalized email column in the schema is `lower(trim(...))`.** Not
`upper`, not `trim` alone, in any table: `realtors.email_norm`,
`realtors.office_email_norm`, `listings.list_agent_email_norm`,
`listings.list_office_email_norm`, and `dnc_list.email_norm`. This is a
correctness requirement, not a style preference. The suppression check compares
`dnc_list.email_norm` against the normalized address being sent to; if two
tables normalize with different case functions the comparison silently never
matches, and the failure mode is a suppressed agent receiving mail with no error
anywhere.

**The check runs at send time against this table. Always.** Not against a cached
flag, not against the UI having filtered the list. The dangerous version is
where the interface hides suppressed agents and everyone assumes that is the
protection — then a bug, a stale page, or a quick script bypasses it.

Nothing is ever deleted. Un-suppressing sets `removed_at` and `removed_by`.
**No UI does this yet** — reversing a suppression today means writing
`removed_at`/`removed_by` by hand (parking-lot item 134).

**Has rows, as of 2026-09-28: 759**, all `source = 'legacy_import'`, written
by the admin DNC upload (below) — not yet by anything at send time, since
nothing sends yet.

### `dnc_import_batches` / `dnc_import_rows`

Staging for an admin-uploaded suppression file or addresses typed on the admin page. `sql/026`,
`sql/061`. One `dnc_import_batches` row per upload (`token`, `filename` — `typed on the admin page`
for typed entries — who uploaded it, `row_count`, `committed_at` — `NULL` until confirmed, `source`
— `newsletter`, `manual` or `legacy_import`, required, what the rows become in `dnc_list.source` —
and `note`, optional, at most 200 characters, added to each row's `reason`); one
`dnc_import_rows` row per parsed address (`line_no`, `part_no` — which address of the line, since a cell
holding several whole addresses is one row each, `sql/071`, item 316, and in the primary key with `batch_id` and
`line_no` — `email_raw`, `name_at_add`, `added_at`, and `rejected` — `NULL` when the row parsed cleanly, the
reason otherwise). The preview page reads from here, and commit promotes
from here into `dnc_list`, so what an admin confirms is provably the same
rows they reviewed, not a re-parse of a file that could have changed. Swept
(uncommitted, older than a day) at the start of the next upload, the same
shape as the stale-pull sweep. `hail_app` needs `SELECT`, `INSERT`,
`DELETE`, and `UPDATE` on `dnc_import_batches` (`UPDATE` for marking a
batch committed) and `SELECT`, `INSERT`, `DELETE` on `dnc_import_rows` —
the `UPDATE` grant was missing in the first version of the migration, found
once the feature was actually used, not caught by the earlier
transaction-level testing (which ran as a privileged role, not `hail_app`).

### `send_permission`

Added `sql/066_send_permission.sql`, 2026-11-04 (item 189, the eligibility gate). The list of who **may**
be emailed at all: RBI's service clients and Constant Contact subscribers. It is the other half of
`dnc_list`, which says who may **not**; an address needs an active row here and no active row there.

| Field | Purpose |
|---|---|
| `permission_id` | `BIGINT GENERATED ALWAYS AS IDENTITY` PK |
| `email_raw` | As received |
| `email_norm` | Generated, `lower(trim(email_raw))`, the same normalisation as every other email column |
| `basis` | `service_client` or `cc_subscriber` (`CHECK`). Why the address may be emailed. One address can hold both |
| `as_of` | The date the uploaded list is from, so the record says how current the permission was |
| `batch_id` | FK → `permission_import_batches`, nullable (a row not from an upload has none) |
| `detail` | Free text: the file name and note for an upload |
| `added_at`, `added_by` | When, and who |
| `removed_at`, `removed_by` | **Nullable**, set together or not at all (`CHECK`). Removal from the admin page sets them on every basis the address holds |

A partial unique index allows one **active** row per `(email_norm, basis)`; removed rows stay, so an address
can be removed and added again with its history kept. Nothing deletes a row: `hail_app` has `SELECT, INSERT,
UPDATE` (`UPDATE` for removal only).

**Enforced in three places, the same shape as the suppression check:**
- the send lists (`sendlist.py`, `zonesend.py`, `dripfollowup.py`) leave the address out under `no_permission`,
  after `on_dnc_list` and before the cap;
- `deliver.py` looks again immediately before the Constant Contact calls, so a permission removed after
  queueing stops the email ("no recorded permission at send time");
- the database refuses the `sent_emails` row (`sent_emails_require_permission`, BEFORE INSERT, `check_violation`),
  so no code path, script or bug can queue an email to an address without permission.

Test sends (`email_test_sends`) go to the clicking admin and are not checked. **Empty on the production box until
the final client and subscriber lists are uploaded there** (`docs/deploy.md`); on `hail-dev` the rehearsal realtors
are seeded by `sql/dev_permission_seed.sql`, dev only.

### `permission_import_batches` / `permission_import_rows`

Staging for an uploaded permission list, the same shape as `dnc_import_batches` / `dnc_import_rows`
(`sql/066`): one batch per upload (`token`, `filename`, `basis`, `as_of`, `note` — at most 200 characters —
`uploaded_by`, `uploaded_at`, `row_count`, `committed_at` — `NULL` until confirmed), one row per parsed line
(`line_no`, `part_no`, `email_raw`, `name`, `rejected` — `NULL` when clean, the reason otherwise; `part_no`, added by
`sql/070` and in the primary key, numbers the addresses of a cell that held several, item 316). The preview reads from
here and the commit promotes from here, so what is added is what was reviewed. A Constant Contact export gives
permission only for its `Active` rows. Uncommitted batches older than a day are swept by the next upload.
`hail_app` has `SELECT, INSERT, UPDATE, DELETE` on the batches and `SELECT, INSERT, DELETE` on the rows.

### `contacts` and `contacts_current`

Added `sql/070_contacts.sql`, 2026-11-30 (item 83; decision log 2026-11-30). RBI's in-house contact database, kept as
RBI typed it, so a person can be looked up and a category reached by hand later. **Not a send rule:** whether an address
may be emailed is still `send_permission` and `dnc_list` only. Admin-only to read (the admin page's Contacts tab).

| Field | Purpose |
|---|---|
| `contact_id` | `BIGINT GENERATED ALWAYS AS IDENTITY` PK |
| `batch_id` | FK → `contact_import_batches`, no cascade, so an added upload can never be deleted from under its rows |
| `line_no`, `part_no`, `part_count` | The file line, and which of its addresses this row is (`CHECK part_no BETWEEN 1 AND part_count`) |
| `source_id` | RBI's `Id`. `NOT NULL`, and a `CHECK` that it is not blank (a `CHECK` alone passes on NULL, item 259) |
| `file_as_name`, `full_name`, `first_name`, `last_name`, `organization` | As exported |
| `contact_type` | RBI's `Type` as typed (Customer, Real Estate Agent, Owner, ...). Unreliable for agents (item 83) |
| `email_raw` | The address; `NULL` when the record has none usable, including RBI's own domain standing in for none |
| `email_norm` | Generated, `lower(trim(email_raw))` |
| `account_mgr`, `priority_account`, `notes` | As exported; `priority_account` is a boolean |
| `added_at` | When the upload was added |

One row per record **and address** per upload: a record whose cell held two addresses has two rows. `UNIQUE
(batch_id, line_no, part_no)`. **Append-only** by trigger (`trg_contacts_guard`, `restrict_violation` on UPDATE or
DELETE), and `hail_app` has only `SELECT, INSERT`. Indexed on `source_id`, `email_norm`, `contact_type`, `batch_id`.

**`contacts_current`** (view) is what to read: for each `source_id`, every row from the newest added upload holding
it (`rank()`, not `row_number()`, so all of a record's addresses are current). Monthly uploads carry only new records,
picked by date in the in-house system; an `Id` that arrives again (overlapping dates) takes its newer upload, and an
old record's earlier rows stay in `contacts` as history.

### `contact_import_batches` / `contact_import_rows`

Staging for a contact upload (`sql/070`), the same pattern as the permission staging. One upload makes **two linked
batches**: a contact batch and an ordinary `service_client` permission batch (`contact_import_batches.permission_batch_id`,
`UNIQUE`, FK → `permission_import_batches` `ON DELETE CASCADE`), so the permission sweep and discard clear both, and
Add commits both in one transaction (`contactimport.commit_batch`, which marks the batch first so a second click adds
nothing). The batch has `token`, `filename`, `as_of`, `note` (at most 200 characters), `uploaded_by`, `uploaded_at`,
`committed_at`, `row_count`. The rows hold every source column plus `line_no`, `part_no`, `part_count`, `rejected`
(why the address does not go on the permission list: no Id, no email address, RBI's own address, not an email address,
already earlier in this file) and `flagged` (a warning typed into a name or the notes, shown on the preview, never
acted on). A line with no `Id` is staged with `source_id` NULL and never added. Rows are written with `COPY` (a full
export is about 61,000). `hail_app` has `SELECT, INSERT, UPDATE, DELETE` on the batches and `SELECT, INSERT, DELETE`
on the rows.

---

## The hinge

### `storm_listing_matches`

The join between the two halves. Nothing else connects them.

Records the finding: *this listing was within N miles of that storm report.*

| Field | Purpose |
|---|---|
| `match_id` | Surrogate PK |
| `iem_id` | FK → `iem_data`. **Nullable since `sql/057`:** set on a `report` row only (`slm_iem_id_only_on_report`) |
| `listing_id` | FK → `listings`. **Points at the listing, not the property** |
| `distance_miles` | `NUMERIC(6,2)`. Point to point, report to property. Nullable since `057`, set exactly when `iem_id` is (`slm_report_distance_together`) |
| `radius_used` | The radius setting that produced this match. Nullable since `057`, like `distance_miles` |
| `matched_at` | When computed. **Indexed**, `storm_listing_matches_matched_at_idx` on `(matched_at DESC)` — added `sql/015`, 2026-09-19, so the activity feed can find recent match runs |
| `emp_id` | FK → `users`, **nullable**. Who ran the match — added `sql/015_slm_emp_attribution.sql`, 2026-09-19. Nullable because rows written before this column existed have no attribution to give |
| `storm_date` | `DATE NOT NULL`, indexed (`storm_listing_matches_storm_date_idx`) — added `sql/057_match_basis.sql` (Phase 5c step 3). The local storm day. Backfilled from the report; on insert, `slm_fill_storm_date` (`BEFORE INSERT`) fills it from `iem_data` when a report row leaves it NULL, so the report matcher did not change |
| `basis` | `TEXT NOT NULL DEFAULT 'report'`, `CHECK` `slm_basis_known`: `report`, `radar`, `observer` or `both` — added `057`. `report` is an IEM report within the match radius, as every row before `057`. The other three are a house inside an Agree or One source zone with no IEM report near it: radar alone, a CoCoRaHS filing alone, or both |
| `level`, `layer`, `set_id` | Added `057`; zone rows only. `level` is `agree` or `one_source`; `layer` the radar layer at the house (`core`, `margin`, `radar_indicated`, `outer`, `none`); `set_id` FK → `likelihood_parameter_sets`, the set the level came from. A report row has none of the three: its level is looked up against the set in use when needed |

Unique on `(iem_id, listing_id, radius_used)` (`uq_slm_natural_key`), which covers report rows. A zone row has no
`iem_id`, and NULLs never collide, so zone rows have their own partial unique index, `slm_zone_natural_key` on
`(storm_date, listing_id, set_id) WHERE iem_id IS NULL`: one zone row per house, day and set.

**Zone rows (`sql/057`, `058`; Phase 5c step 3).** `slm_zone_facts` holds the shape: a `report` row has no
`level`, `layer` or `set_id`; any other row has all three, with `level` and `layer` from the lists above. `058`
replaced `057`'s version of that check, which let a NULL `level` or `layer` through (`NULL IN (...)` is NULL, and a
`CHECK` passes on NULL; item 259). Zone rows are written by `hailsys/matching/zonematch.py`, from a staff button on
`/pull/zones`. **Every reader of this table inner-joins `iem_data` on `iem_id`, so a zone row is invisible to all of
them** (`tests/test_match_readers.py` pins it); the zone send list (`hailsys/queries/zonesend.py`) is the one
reader that asks for them. `distance_within_radius` still holds: on a zone row both sides are NULL.

`CHECK (distance_miles <= radius_used)` — constraint `distance_within_radius`. A
match further away than the radius that produced it is arithmetically impossible,
so a row like that is a matcher bug rather than a finding. Catching it at write
time keeps a bad radius calculation from quietly widening targeting.

**Why it points at `listing_id` rather than `rentcast_id`:** a house listed in
2024, matched to hail, sold, and relisted in 2026 would otherwise carry its old
match forward — and you would email the *current* agent about a storm that hit
while a *different* agent had the listing. The match belongs to the sale
attempt, not the building.

**Why it is a table and not a query.** It is expensive to compute (spatial work
plus a paid API call), it is what `send_log` points at, and it is a historical
fact — the distance never changes, but the radius setting will.

**Why `radius_used` is in the unique constraint:** re-running at 8 miles after
previously running at 5 neither fails nor overwrites. Both results coexist and
can be compared, which is what radius tuning requires.

**Why distance is stored rather than recomputed:** it is a display and sorting
field. "1.2 miles from a 1.75″ hail report" is a stronger pitch than "somewhere
in a zip that had hail," and it lets the sender prioritize.

**Zips get you the listings; distance decides the match.** Zip membership is how
RentCast is queried. The match itself is point-to-point — a listing at the far
edge of a qualifying zip may be 9 miles from the report. Filtering on actual
distance is what keeps targeting honest.

Many-to-many in effect: one report matches many listings; one listing can match
several reports. A house hit by hail in May and wind in July has two match rows.
That is correct — two outreach opportunities with different pitches.

---

## Sending

### `send_log`

One row per match: one listing in one email to one agent. The rows of one email share an
`email_id` pointing at `sent_emails` (below). Append-only except for provider status updates.

| Field | Purpose |
|---|---|
| `send_id` | Surrogate PK |
| `realtor_id` | FK → `realtors`. **Denormalized** — reachable via match, stored directly because the frequency cap queries it constantly |
| `recipient_email` | **Snapshot of the address actually used.** If she changes her address later, history still shows where the message really went |
| `match_id` | FK → `storm_listing_matches`. Carries full provenance: which storm, which listing, which pitch |
| `template_id` | FK → `email_templates` |
| `queued_at` | Row created, before the send attempt |
| `sent_at` | Nullable until the provider accepts it |
| `sent_by` | FK → `users` |
| `send_status` | `queued` → `sent` → (`bounced` \| `complained`), or `queued` → `failed`. Prefixed to match `list_status` and `api_status` |
| `provider_message_id` | The ESP's id. **How a bounce finds its way home** |
| `status_updated_at` | When a bounce or complaint arrived |
| `error_detail` | Provider error text |
| `email_id` | FK → `sent_emails`, `NOT NULL`, indexed (`send_log_email_id_idx`). Added `sql/037_sent_emails.sql` (the migration refuses to run on a non-empty `send_log`). **Frozen:** `trg_send_log_email_frozen` (`send_log_email_guard()`) refuses any update that changes it. `send_log_guard()` was deliberately left alone (decision log 2026-10-07, "`sent_emails`: the email as sent") |
| `basis` | `TEXT NOT NULL DEFAULT 'report'`, `CHECK` `send_log_basis_known`: `report`, `radar`, `observer`, `both` — added `sql/060_zone_sends.sql` (Phase 5c step 4). **What the send rested on, as sent**: the match's own basis, copied at queue time. The default keeps the older rows and the report send code truthful |
| `level` | `TEXT`, nullable — added `060`. On a zone send, the match's level (`agree` or `one_source`), required. On a report send, the level at the house under the set in use when it was queued (`zonesend.report_levels`, item 266): `agree`, `one_source`, `context`, `none`, or NULL |
| `zone_set_id` | FK → `likelihood_parameter_sets`, nullable — added `060`. Required on a zone send: the set the match's level came from. Named `zone_set_id`, not `set_id`, to avoid a clash with a joined table's `set_id` (item 258) |

`CHECK (send_status = 'queued' OR send_status = 'failed' OR sent_at IS NOT NULL)`
— constraint `sent_has_timestamp`. A row cannot claim `sent`, `bounced`, or
`complained` without recording when it was sent. Those three statuses are
assertions that a message left the building; without a timestamp the audit trail
says something happened but not when, which is not an audit trail.

Index on `(realtor_id, sent_at)` — exists purely for the frequency-cap lookup.

**The cap counts `queued` rows too.** A message in the queue is a message that
will arrive; if the check only counts `sent`, a large batch double-sends before
the first clears.

**Why `queued` exists:** slow warmup means throttled sending, and a crash
mid-batch must not leave uncertainty about what went out. The row exists before
the attempt, so there is always something to reconcile against.

Hard bounces and complaints write to `dnc_list` automatically.

**Append-only because it is the audit trail.** If anyone asks whether a
suppressed agent was emailed, the answer must come from an immutable record.

**Append-only is enforced in the database** by `sql/029_send_log_immutable.sql`
(applied to `hail-dev` 2026-09-30, not checked on the production box;
`sql/guard_test.sql` tests it). `send_log_guard()` runs on `BEFORE UPDATE` and
`BEFORE DELETE`: `DELETE` is refused; an `UPDATE` may change only
`send_status`, `status_updated_at`, `provider_message_id`, `error_detail` and
`sent_at`; `sent_at` is write-once (NULL → value); and status only moves
forward (`queued` → `sent`/`failed`, `sent` → `bounced`/`complained`,
`bounced` → `complained`; a same-status update is allowed). `DELETE` and
`TRUNCATE` are revoked from `hail_app`. The table owner can still `TRUNCATE`,
accepted (decision log 2026-09-30). This settled open question 10.
`sql/060` replaced `send_log_guard()` to add `basis`, `level` and `zone_set_id` to the frozen columns.

**`CHECK` `send_log_snapshot_shape` (`060`):** a `report` row's `level` is NULL or one of `agree`, `one_source`,
`context`, `none`; any other row has a `level` of `agree` or `one_source` and a `zone_set_id`. `IS NOT NULL` is said
out loud, because a `CHECK` passes on NULL (item 259).

**`CHECK` `send_log_report_level_with_set` (`sql/063`, item 278):** a `report` row's `level` and `zone_set_id` are
both NULL or both set: a level without the set it was looked up under cannot be read later. `send.py` always wrote
them as a pair; since `063` the database holds it too.

**`trg_send_log_kind_pairing` (`send_log_kind_guard()`, `BEFORE INSERT`, `060`)** pairs the match with the
template, whatever the application does:
- a match with no `iem_id` (it rests on the zones) is sent only with a `zone`-kind template, and the row's `basis`,
  `level` and `zone_set_id` must be the match's own `basis`, `level` and `set_id`;
- a zone match with basis `observer` or `both` (it rests on a CoCoRaHS volunteer report) is refused while
  `settings.zone_observer_wording_approved` is false;
- a match with an `iem_id` is sent only with a `report`-kind template, and recorded with basis `report`.

It replaced `057`'s `trg_send_log_report_match_only`, which refused every zone match outright until sends by level
were waived in (decision log 2026-10-27). The suppression rules are unchanged by any of this: `dnc_list` is checked at
send time for both kinds.

---

### `email_templates`

Message text, versioned. Never edited in place.

| Field | Purpose |
|---|---|
| `template_id` | Surrogate PK |
| `template_name` | Internal label |
| `subject`, `body` | Text, containing merge fields |
| `report_type` | FK → `report_types`, nullable. Null = applies to any event type |
| `is_active` | Available for sending |
| `created_at`, `created_by` | FK → `users` |
| `supersedes_id` | Self-FK to the prior version |
| `blocks` | `JSONB`, nullable, `CHECK` `email_templates_blocks_object` (a JSON object) — added `sql/043_email_template_blocks.sql` (item 203, piece 3). The block list `subject` and `body` were compiled from (`hailsys/email/blocks.py`), for the editor to open again. `NULL` for the built-in `hail_alert` (still rendered from its files) and any template not built from blocks. **Frozen** with the other columns (`email_templates_guard()` refuses a change). The database cannot check that it compiles to `body`; `templatestore.save_blocks` always compiles from it |
| `match_kind` | `TEXT NOT NULL DEFAULT 'report'`, `CHECK` `email_templates_match_kind_known`: `report` or `zone` — added `sql/060_zone_sends.sql`. Which matches the template may be sent for (`trg_send_log_kind_pairing` on `send_log`). Every template before `060` is `report`; `templatestore` registers the zone template, `hail_alert_zone`, as `zone`. **Frozen** like the text |
| `description` | `TEXT`, nullable, `CHECK` `email_templates_description_length`: at most 300 characters. Added `sql/041_email_template_description.sql`. A note shown in the template list on the send page, not part of what is sent. Since 2026-11-04 a template made in the
editor is given its friendly title here (item 294, slice 4: the internal name is made from the title). **The one text column that can change in place, and only until the template has been used in an email**: `sent_emails` is the record of use, and a queued, sent or discarded email counts. After that the guard refuses a change, and a new version is needed |

**Editing in place is refused by the database**, `sql/030_email_templates_immutable.sql`
(same status as `sql/029` above). `email_templates_guard()` refuses `DELETE`,
refuses any change to every column except `is_active` and, until the template has been used,
`description` (`041`), and refuses reactivating a retired template (`false` → `true`). `DELETE` and `TRUNCATE` are
revoked from `hail_app`. The function was replaced by `041`, `043` (to freeze `blocks`) and `060` (to freeze
`match_kind`).

**Editing in place is forbidden.** Changing a body would make every historical
send claim to have used text that did not exist at the time — the audit trail
becomes fiction. To change a template: insert a new row, set `supersedes_id`,
set the old row's `is_active` to false. Walking `supersedes_id` backward gives
the edit history for free.

`CHECK ((report_type IS NULL) = (report_text IS NULL))` — constraint
`report_type_pair_complete`. The two columns are both null or both set. This is
not redundant with the composite foreign key: Postgres foreign keys default to
`MATCH SIMPLE`, which **skips the check entirely when any column in the key is
null**. Without this constraint a half-set pair — a `report_type` with no
`report_text` — passes the FK unverified and points at nothing.

**Merge fields are required.** Minimum vocabulary: agent name, property address,
storm date, event type and magnitude, distance from report to property.

Rules:

1. **A render with a missing required field fails loudly and does not send.**
   "Hail of  inches was reported near " is worse than sending nothing.
2. A failed render writes a `failed` row to `send_log` with the reason, so a bad
   template is a visible error rather than a silent gap in a batch.
3. The substitution vocabulary is reference data, not a hardcoded list.
4. Templates are validated against the vocabulary **when saved**, so an unknown
   placeholder is caught by the person writing copy, not at 6am in a batch.

---

### `sent_emails`

Added `sql/037_sent_emails.sql`, 2026-10-07. **The email as it was actually sent**: one row per
realtor per send click, however many properties it lists. `send_log` keeps one row per match and
points here through `email_id`. Constant Contact will not return the HTML of a sent campaign, and a
campaign can be deleted on its side, so this table is the only record of what a person was sent.

| Field | Purpose |
|---|---|
| `email_id` | `BIGINT GENERATED ALWAYS AS IDENTITY` PK |
| `batch_id` | `UUID NOT NULL`. One send click. `UNIQUE (batch_id, realtor_id)` (`sent_emails_one_per_batch`): a realtor appears once in a batch |
| `realtor_id` | FK → `realtors`, `NOT NULL` |
| `recipient_email` | **Snapshot of the address used**, `CHECK <> ''`, same reason as `send_log.recipient_email` |
| `template_id` | FK → `email_templates`, `NOT NULL` |
| `sync_run_id` | FK → `cc_sync_runs`, `NOT NULL`. The unsubscribe sync that cleared this send, so the record says how fresh the suppression check was |
| `permission_asserted` | `implicit`, `explicit` or `none` (`CHECK`). The Constant Contact permission the contact had; `none` is an existing active contact |
| `created_by`, `created_at` | FK → `users`; row created, before anything is sent |
| `subject`, `html_body` | The rendered text, both `CHECK <> ''` |
| `cc_contact_id`, `cc_list_id`, `cc_campaign_id`, `cc_activity_id` | Constant Contact's ids, filled in as the send moves along. `cc_campaign_id` and `cc_activity_id` are each unique where not null |
| `scheduled_at` | Progress marker, write-once. `CHECK`: only with an activity id |
| `list_deleted_at` | Progress marker, write-once. `CHECK`: only with a list id |
| `error_detail` | Failure text |

**Append-only and frozen by the database.** `trg_sent_emails_guard` refuses `DELETE`; refuses any change to
the identity, recipient, template, sync run, permission, creator, subject or body; and makes the
Constant Contact ids, `scheduled_at`, `list_deleted_at` and `error_detail` **write-once** (NULL → value is
the normal life; writing the same value again, a retry, is allowed). `hail_app` has `SELECT, INSERT, UPDATE`;
`DELETE` and `TRUNCATE` are revoked. Same status as `sql/029`: applied to `hail-dev`, not checked on the
production box.

**No row without permission (item 189).** `sent_emails_require_permission` (BEFORE INSERT, `sql/066`) refuses a
row whose `recipient_email` has no active `send_permission` row. See `send_permission` above.

**No row outside the send sandbox (item 317).** `sent_emails_sandbox` (BEFORE INSERT, `sql/072`) refuses a row, while
`settings.send_sandbox` is true, whose `recipient_email` (lowercased and trimmed) is not in
`settings.sandbox_addresses`; with an empty list it refuses every row. It fires after the permission trigger (triggers
fire in name order), so an address with neither is reported as lacking permission.

---

### Constant Contact: tokens, sync and call logs

Five tables for the provider integration (decision log 2026-10-06 and 2026-10-07). All are
log-shaped, enforced by triggers, and revoke `TRUNCATE` from `hail_app`. Applied to `hail-dev` only.

#### `oauth_tokens`

`sql/034_oauth_tokens.sql`. One row per token issue: the first authorization and every refresh insert a
new row, and the **latest row by `token_id`** per provider and account is the current grant (order by
`token_id`, not `created_at`: two refreshes in one transaction share a timestamp).

| Field | Purpose |
|---|---|
| `token_id` | PK |
| `provider` | `CHECK` `= 'constant_contact'` |
| `account_id` | The provider's own account id, `CHECK <> ''` |
| `access_token_enc`, `refresh_token_enc` | `BYTEA`. **Encrypted in Python before insert**; the database never sees plaintext. If the key is lost the grant is lost and authorization is rerun by hand |
| `key_version` | `SMALLINT DEFAULT 1`, `CHECK > 0`. Which key sealed the row, so a key can be rotated |
| `scope`, `access_expires_at`, `created_at` | `access_expires_at` is stored so it can be compared rather than decoded |

Insert-only: `UPDATE` is refused. `DELETE` is a retention purge: allowed only for a row older than
30 days **and** with a newer row for the same account (rotating refresh tokens make older rows dead
credentials, but the current grant can never be deleted). `hail_app` has `SELECT, INSERT, DELETE`.

#### `cc_sync_runs`

`sql/035_cc_sync_runs.sql`. One row per run of the unsubscribe sync, which copies Constant Contact's
unsubscribed contacts into `dnc_list`. The newest `ok` row is the "last good sync", and the send gate
requires one within 15 minutes (item 180).

| Field | Purpose |
|---|---|
| `run_id`, `started_at`, `finished_at` | `CHECK` `(status = 'running') = (finished_at IS NULL)` |
| `status` | `running`, `ok` or `failed` |
| `triggered_by` | FK → `users` |
| `watermark` | The `updated_after` value used; NULL for a full pull |
| `fetched`, `inserted`, `already_present`, `conflicts` | Counts, each `CHECK >= 0` |
| `error_detail` | Fixed text |

Inserted as `running` and committed before any work, so a crash leaves a visible row. Python holds an
advisory lock for the whole run, so a `running` row seen at the start of a new run belongs to a dead process
and is closed as `failed`. The guard refuses `DELETE`, any change to a finished run, and any change to
`run_id`, `started_at`, `triggered_by` or `watermark`. `hail_app` has `SELECT, INSERT, UPDATE`.

#### `cc_sync_conflicts`

`sql/036_cc_sync_conflicts.sql`. An address Constant Contact has unsubscribed, **whose `dnc_list` row an admin
had removed**. The sync counts it and leaves `dnc_list` alone (decision log 2026-10-07, "Unsubscribe sync:
conflicts"); this table keeps which rows, per run, for an admin to review. Columns: `conflict_id`, `run_id`
(FK → `cc_sync_runs`), `dnc_id` (FK → `dnc_list`; **the id, not the address**), `seen_at`;
`UNIQUE (run_id, dnc_id)`. Insert-only: update and delete are refused, and `hail_app` has `SELECT, INSERT`.

#### `cc_status_runs`

`sql/039_cc_status_runs.sql`. One row per run of the **bounce check**, which asks Constant Contact about
recent sends and records bounces in `send_log`. Same shape and rules as `cc_sync_runs`: columns `run_id`,
`started_at`, `finished_at`, `status`, `triggered_by`, and the counts `checked`, `bounced`, `suppressed`
(each `CHECK >= 0`), `error_detail`.

#### `cc_api_calls`

`sql/040_cc_api_calls.sql`. One row per HTTP **attempt** to the Constant Contact API, written by `api.request`
before each attempt, retries, 429s and polls included (a failed insert means no call is made). Columns:
`call_id`, `called_at` (indexed), `method` (`GET`, `POST`, `PUT` or `DELETE`), `endpoint` (the first path
segment only, such as `contacts`, never an id). The daily limit is 10,000 calls and one email costs about 10
plus polling, so the engine counts real calls (`hailsys/constantcontact/budget.py`, item 191). Insert-only.
The 10,000 is a fixed ceiling in code, not a setting (CLAUDE.md, conventions).

#### `email_images`

`sql/042_email_images_and_settings.sql` (item 203, piece 1). Named images for email templates, managed from
the Email section of the admin page. Columns: `image_id`, `name` (letters, digits, hyphen, underscore, up to
40; unique ignoring case), `url` (`CHECK` `https://`, no spaces, up to 500; free-hosting domains are refused
in the application, `render.check_url`), `alt_text` (1 to 200), `is_active`, `created_by`/`created_at`,
`updated_by`/`updated_at`. **Edited in place, retired never deleted** (`hail_app` has `SELECT, INSERT,
UPDATE`); sent emails keep their own HTML, so an edit changes new emails only. There is no history table:
the row says who changed it last. **`logo`, `badge_cra` and `badge_bbb` are the three images the built-in
template needs**; the `CHECK` `email_images_required_stay_active` stops them being retired. They were
the `EMAIL_LOGO_URL`, `EMAIL_BADGE_CRA_URL` and `EMAIL_BADGE_BBB_URL` environment variables, and seed the
table. The server never fetches an image; the recipient's mail client and the admin's browser do.

#### `email_test_sends`

`sql/044_email_test_sends.sql` (item 203, piece 6). One row per **test send** from the template editor
(`hailsys/email/testsend.py`): the draft on screen, rendered with sample storm data, emailed to the admin
who clicked, through a temporary Constant Contact campaign (create, test, delete). **Not a send**: no
`sent_emails` or `send_log` row. Columns: `test_id`, `sent_by` (FK `users`), `created_at`, `recipient`
(`CHECK` an address), `template_name` (nullable: an unsaved new template; up to 100), `situation` (which
sample storm; 1 to 40), `subject`, `html_bytes` (`CHECK` > 0), `cc_campaign_id`, `cc_activity_id`,
`outcome` (`accepted`, `failed` or `unknown`), `campaign_cleanup` (`deleted`, `left_behind` or `none`)
and `detail` (up to 300). Two cross-column `CHECK`s: `accepted` needs both Constant Contact ids, and
`campaign_cleanup = 'none'` exactly when there is no campaign id. **Written once, at the end of the
attempt; never changed or deleted** (`email_test_sends_guard()` and `REVOKE`; `hail_app` has `SELECT,
INSERT`; `sql/guard_test.sql` tests it). `unknown` means the POST may have taken effect and is never
retried. An admin's tests in the last hour are counted from this table (the cap of 5 is a fixed ceiling
in code); failed and unknown attempts count. No email content is kept, only the subject and its size.
`accepted` is Constant Contact taking the test, not delivery (item 186).

### `send_runs`

One row per send or resume job (`sql/065`, item 196). A send or a resume runs in a background thread
(`hailsys/web/sendjobs.py`); a job that stopped before it queued anything left no `sent_emails` row, so the history
page showed nothing. This table is what `/send/batches` shows under "Recent send jobs" (the last 10).

| Field | Purpose |
|---|---|
| `run_id` | Surrogate PK |
| `kind` | `send` or `resume` |
| `started_by`, `started_at` | FK → `users`; `started_at` set by the trigger |
| `status` | `running`, then once: `complete`, `nothing_to_send`, `busy` (another send held the lock), `failed` or `abandoned` (found still running by a later job: the earlier one died with its process) |
| `finished_at` | Set by the trigger when the status leaves `running`; NULL exactly while running |
| `batch_id` | The batch made or resumed. A resume names it from the start; `complete` requires it; once set it never changes |
| `emails` | Emails queued (send) or delivered (resume) |
| `detail` | At most 300 characters: an exception's **class name only**, never its message, because a Constant Contact error can carry the provider's text (items 275, 047). The full error is in the web log |

Guard trigger `trg_send_runs_guard`, as on `drip_step_runs`: a row is inserted `running`, updated once to say how the
job ended, and never deleted. `hail_app` has `SELECT, INSERT, UPDATE`. A `busy` job writes its row already closed in
one commit, so a running job never mistakes it for a dead one; the job holding the lock closes any other `running` row
as `abandoned`. Drip steps keep their own record, `drip_step_runs`.

### Drip campaigns (item 204)

`sql/046_drip_campaigns.sql` and `sql/047_drip_step_runs.sql`, applied to `hail-dev` only. The follow-up
list builder and the step job (`hailsys/email/dripstep.py`, started by `sendjobs.start_drip_step`) use
these. The `/campaigns` screens read them through `hailsys/queries/dripscreen.py` and change them through
`hailsys/email/dripactions.py` (stop a recipient, pause, resume, cancel) and `dripstart.create_campaign` (inside
the step-1 queue transaction).
An initial email, then follow-ups at set gaps. Step 1 is the ordinary send. `hail_app` has `SELECT` and
`INSERT` on all six, `UPDATE` on only the columns named below, no `DELETE` or `TRUNCATE`.
`sql/guard_test.sql` holds the rules as tests.

| Table | What it holds | Rules in the database |
|---|---|---|
| `drip_campaigns` | `campaign_id`, `name` (1 to 100), `first_batch_id` (UNIQUE; must exist in `sent_emails`), `created_by/at`, `status`, `status_changed_at/by` | Only `status`, `status_changed_at`, `status_changed_by` change. Moves: active to paused, cancelled or complete; paused to active or cancelled; cancelled and complete are final. `complete` needs every step sent. The database sets `status_changed_at` |
| `drip_steps` | PK `(campaign_id, step_no)` (1 to 10), `gap_days` (1 to 30), `template_name`, then `batch_id` (UNIQUE), `started_by`, `started_at` | Frozen at creation except that the last three are set together, once, when the step is sent. Step n needs n-1 sent; the campaign must be active; the batch must exist in `sent_emails` and not be the first batch. No steps added once one is sent. The database sets `started_at` |
| `drip_recipients` | PK `(campaign_id, realtor_id)`, `recipient_email`, `stopped_at`, `stop_reason`, `stopped_by` | Must have been emailed in the first batch at that address; the list is fixed once a step is sent. A recipient is stopped once. Reasons: `unsubscribed`, `bounced`, `no_active_listings`, `no_permission` (`sql/066`, item 189) (system, no `stopped_by`), `manual`, `replied` (a person, `stopped_by` required). Stopping does **not** add to `dnc_list` |
| `drip_listing_checks` | `check_id`, `campaign_id`, `step_no`, `listing_id`, `checked_at`, `calls_made`, `http_status`, `outcome`, `rc_status`, `last_seen`, `removed_at`, `detail` (300 at most) | Append-only. One row per RentCast lookup by id. `outcome` is `active`, `inactive`, `not_found` or `error`; `rc_status` is required for `active` and `inactive`. A listing RentCast still calls Active but has not seen inside the freshness window is `inactive` with `rc_status` `Active`. `calls_made` is attempts, a 404 included (RentCast probably does not bill a 404; unconfirmed). Counted in the quota with `api_call_log` |
| `drip_step_pulls` | `pull_id` (PK, FK `api_pulls`), `campaign_id`, `step_no`, `created_at` | Append-only. The zip pulls a step spent calls on when that was the cheaper way; `api_pulls` and `api_call_log` hold the calls |
| `drip_step_runs` | `run_id`, `campaign_id`, `step_no`, `started_by`, `started_at`, `status`, `finished_at`, `method` (`by_id` or `zip_pull`), `calls_made`, `emails`, `detail` (300 at most, never response text) | One row per attempt to run a step: inserted `running`, updated once to `complete`, `nothing_to_send`, `failed` or `abandoned` (a later job found it still running). Only a start can be inserted, on an active campaign and an unsent step; one `running` row per step; the database sets `started_at` and `finished_at`; a finished row cannot change; no delete. `hail_app` may update only `status`, `method`, `calls_made`, `emails`, `detail` |

A campaign's matches are the `send_log` rows of its first batch. Nothing here is written by the nightly
jobs, and nothing sends by itself: every step starts with a person's click.

---

## Radar layers (Phase 5b)

`sql/048_radar_tables.sql`, `049_radar_zones.sql`, `050_radar_warnings.sql`, `051_radar_job.sql`, `052_radar_suspect.sql`, applied to
`hail-dev` only. Internal display for staff on the territory page (decision log 2026-10-14, 2026-10-20,
2026-10-21, 2026-10-22): nothing here reaches an email, an export, a pull or the matcher. The code is
`hailsys/radar/` (`mesh.py` decodes NOAA's GRIB2 file, `fetch.py` downloads it, `load.py` stores the cells,
`zones.py` builds the layers in PostGIS, `warnings.py` stores NWS polygons, `ingest.py` runs days).
The source is NOAA's public MRMS `MESH_Max_1440min` file stamped at the local midnight that ends the day (decision log
2026-10-21), from 2020-10-14.

| Table | What it holds | Rules in the database |
|---|---|---|
| `radar_parameter_sets` | `set_id`, `name`, `hail_threshold_in` (0.50 to 4.00), `margin_km` (0 to 50), `report_radius_km` (0 to 50), `created_at/by` | Append-only (trigger). The **newest row is in use**; to go back, add a row. Row 1 is the analysis placeholder 1.00 in, 3 km, 5 km (`created_by` NULL, written by the migration) until inspection data sets them (items 207, 208). Zones record the `set_id` they were built with |
| `radar_runs` | `run_id`, `run_mode` (`nightly`, `backfill`, `manual`, `rebuild`), `started_at`, `finished_at`, `run_status` (`running`, `complete`, `failed`), `days_loaded`, `days_missing`, `days_suspect`, `days_built`, `days_failed`, `error_detail` | A finished run needs `finished_at`. A run with failed days ends `failed` and names the first 20 in `error_detail`. `hail_ingest` may update it |
| `radar_days` | PK `day` (a date in the display time zone), `run_id`, `status` (`loaded`, `missing` or `suspect`), `stamp_utc`, `source_key`, the crop box (`box_lat_max/min`, `box_lon_min/max`), `floor_mm`, `cells_in_box`, `cells_stored`, `max_mm`, `fetched_at` | `missing` means NOAA had no file and is kept so a backfill does not ask again, it holds no cells. `suspect` (`sql/052`, item 247) means the file held a value above the plausibility ceiling, 10 in (254 mm, a fixed limit in code): it keeps `max_mm` and `cells_in_box`, stores no cells and builds no zones, and is held like the others Delete the row to fetch the day again. The box is the active `coverage_zips` extent plus 0.5 degrees on the grid; **a day keeps the box it was loaded with** (item 246) |
| `radar_cells` | PK `(day, grid_row, grid_col)`, `mm`, `geom` (point, 4326, the cell centre) | Only cells at or above 0.50 in (12.7 mm), a fixed floor in code that no parameter set can go under. ~174 bytes a row with its index. Zones are built from these, so a changed threshold needs no download |
| `radar_zone_builds` | PK `(day, set_id)`, `built_at/by` (`built_by` NULL for a job), the UTC `window_start/end`, `cells_over_threshold`, `patches`, `patches_anchored`, `anchor_reports`, `warnings_used` | One per day and parameter set. A day with no hail still gets a row (so "none" differs from "not built"). `warnings_used` is NULL when the day's warnings were not fetched, which is not "no warnings" |
| `radar_zones` | PK `(day, set_id, layer)`, `layer` (`core`, `margin`, `radar_indicated`, `outer`), `geom` (multipolygon, valid), `area_km2` (spherical, from geography) | Derived data: a rebuild deletes the day's zones and writes them again. An empty layer has no row. Layers never overlap. See below |
| `warning_loads` | `load_id`, `window_start/end`, `states`, `fetched_at`, `run_id`, `polygons_seen`, `polygons_new` | One per IEM fetch. A day is **covered** when a load for the current `storm_states` spans the whole day and ran at least 2 hours after it ended; only then does a build add the outer layer |
| `warning_polygons` | PK `(wfo, phenomena, significance, eventid, vtec_year, poly_begin)`, `poly_end`, `issued`, `expires`, `product_id`, `load_id`, `geom` | Severe thunderstorm (`SV`) and tornado (`TO`) warnings, storm-based polygons only; one row per polygon version. A warning belongs to a local day if its polygon was valid at any time in it. Self-intersecting polygons are made valid on the way in. Held from 2004 |

**The layers** (built by `zones.build_day` for one day): hail cells at or above the threshold are grouped into
8-neighbour patches; a patch with a cell within `report_radius_km` of a **HAIL** report that day is anchored (item 254,
2026-10-28: wind reports anchored 117 patches on 61 days before; all radar days were rebuilt). *core* is the anchored patches; *margin* is `margin_km` around the core,
outside it; *radar_indicated* is the unanchored patches outside both; *outer* is the day's warning polygons,
clipped to the crop box, outside the other three. The zone logic was checked against an independent
Python implementation on four real storm days (patch, anchored and report counts equal, core area within 0.2%).

**Grants:** `hail_app` has `SELECT` on all eight, `INSERT, DELETE` on `radar_zone_builds` and `radar_zones`, and
`INSERT` on `radar_parameter_sets` (`sql/056`, so the admin page's Hail zones section can add a set; the
append-only trigger still refuses a change).
`hail_ingest` has `SELECT, INSERT, UPDATE` on `radar_runs`; `SELECT, INSERT, DELETE` on `radar_days`, `radar_cells`,
`radar_zone_builds` and `radar_zones`; `SELECT` on `radar_parameter_sets` and `coverage_zips`; `SELECT, INSERT` on the
two warning tables. `sql/guard_test.sql` holds the rules as tests.

---

## CoCoRaHS hail reports (Phase 5c)

`sql/053_cocorahs.sql`, applied to `hail-dev` only (step 1a, 2026-10-23). Volunteer hail reports from the
CoCoRaHS public export, a second source of actionable reports for the likelihood zones. Nothing CoCoRaHS-derived
reaches an export or the report matcher. The code is `hailsys/cocorahs/` (`parse.py` reads the export **by position**,
because its header names `MoreRainThanHail` twice; `ingest.py` runs windows), started by `scripts/cocorahs_ingest.py`
(`nightly` by report timestamp, `weekly` by report date, `backfill`). Times are UTC (the export is asked for with
`TimesInGMT=True`). 2,738 reports as of 2026-10-29, Colorado from 2020-10-15.

| Table | What it holds | Rules in the database |
|---|---|---|
| `cocorahs_runs` | `run_id`, `run_mode` (`nightly`, `weekly`, `backfill`, `manual`), `started_at`, `finished_at`, `run_status` (`running`, `complete`, `failed`), `loads`, `reports_seen/new/changed/rejected`, `error_detail` | A run that is not `running` has `finished_at` (`cocorahs_runs_finished_matches_status`). A run with a failed window ends `failed` and names the first in `error_detail`. Counts are non-negative |
| `cocorahs_loads` | `load_id`, `run_id`, `state` (two capitals), `date_type` (`reportdate` or `timestamp`, the export's Report Date or Report Timestamp), `window_start/end` (dates), `fetched_at`, `rows_seen/new/changed/rejected` | One row per export request, so "no reports" differs from "not fetched". Inserted at zero and updated once the reports are written. `window_end >= window_start`; new plus changed is at most seen |
| `cocorahs_hail_reports` | `report_id`, `station_number`, `station_name`, `observed_at`, `latitude/longitude` (`NUMERIC(9,6)`), `geom` (point, 4326, generated, GiST-indexed), `smallest_in`, `average_in`, `largest_in`, `duration_minutes`, `stone_consistency`, `damage`, `entered_at`, `source_updated_at`, `raw_row`, `load_id`, `first_seen_at`, `updated_at` | **Unique on `(station_number, observed_at)`.** A station editing its report updates the row (`updated_at`, `source_updated_at`, and `load_id` becomes the load that last wrote it); **never deleted**. A size is NULL when the form left it blank (`NA` in the export), never 0. Sizes are checked 0 to 10 in, which also refuses `NaN` (it sorts above 10). `raw_row` is the source line verbatim. CC BY 4.0: attribution is required where shown |

A station's daily report covers the 24 hours ending about 7 AM on its date, so storm day D is read from the D+1
report (CLAUDE.md, data traps).

**Grants:** `hail_app` has `SELECT` on all three. `hail_ingest` has `SELECT, INSERT, UPDATE` on all three, and
`SELECT (contact_email)` on `settings` for the export's User-Agent.

---

## Hail-likelihood zones (Phase 5c)

`sql/054_likelihood.sql`, `055_likelihood_runs.sql`, `056_likelihood_set_admin.sql`, applied to `hail-dev` only
(step 1b, 2026-10-24; the admin fields 2026-10-26). One map of where to look first per storm day, built from the radar
layers and the distance to the nearest actionable hail report (IEM and CoCoRaHS). **A level is a ranking, not a
probability.** The code is `hailsys/likelihood/` (`build.py`, `ingest.py`), started by
`scripts/likelihood_ingest.py` (`nightly`, `rebuild`, `backfill`). Staff see it as a map layer on the Territory page;
`/pull/zones` estimates and pulls from it, `zonematch.py` writes zone matches from it, and zone sends rest on it.

| Table | What it holds | Rules in the database |
|---|---|---|
| `likelihood_parameter_sets` | `set_id`, `name` (1 to 100), `radar_set_id` (FK → `radar_parameter_sets`: the hail threshold, margin and report radius), `cocorahs_min_in` (0.50 to 4.00: the smallest CoCoRaHS filing that counts as actionable), `band_1_mi`, `band_2_mi`, `band_3_mi`, `created_at/by` | **Append-only** (`likelihood_parameter_sets_append_only`); the **newest row is in use**. The bands are ordered and at most 50 miles: they split the distance to the nearest actionable report into `le_1`, `1_3`, `3_5` and `over_5`. Row 1 is the design placeholder of 2026-10-23 (1.00 in, 1, 3, 5 miles; `created_by` NULL). **A set cannot commit without all 20 rules** (`likelihood_sets_complete`, a deferred constraint trigger, `056`) |
| `likelihood_level_rules` | PK `(set_id, layer, band)`, `layer` (`core`, `margin`, `radar_indicated`, `outer`, `none` = no radar layer), `band`, `level` (`agree`, `one_source`, `context`, `none`) | 20 rows per set, one for every layer and band. **Append-only** with its set (`likelihood_level_rules_append_only`), and **a rule can be added only in the transaction that added its set** (`likelihood_rules_with_set`, `056`, by comparing the set's `created_at` with the transaction's `now()`), so an old set never gains or loses a rule |
| `likelihood_builds` | PK `(day, set_id)` (`day` FK → `radar_days`), `built_at/by`, the UTC `window_start/end` of the local day, `iem_reports`, `cocorahs_reports`, `duplicates_dropped`, `patches`, `patches_anchored` | One row per day and set built, even with no zones, so "none" differs from "not built". `iem_reports` and `cocorahs_reports` are the actionable reports used, after `duplicates_dropped` IEM reports whose source says CoCoRaHS were left out. Anchored patches are at most the patches |
| `likelihood_zones` | PK `(day, set_id, level)`, FK `(day, set_id)` → `likelihood_builds`, `level` (`agree`, `one_source`, `context`), `geom` (multipolygon, valid, GiST-indexed), `area_km2` (positive, spherical) | Derived data: a rebuild deletes the build and its zones and writes them again. Levels never overlap; an empty level has no row; `none` is a level in the rules but never stored as a zone. Backtest builds are not stored |
| `likelihood_runs` | `run_id`, `run_mode` (`nightly`, `rebuild`, `backfill`, `manual`), `started_at`, `finished_at`, `run_status`, `days_built`, `days_skipped` (no radar file loaded, not a failure), `days_failed`, `error_detail` | Like `radar_runs`: a run that is not `running` has `finished_at`; a failed day makes the run `failed`. `scripts/status.sh likelihood` reads the newest nightly |

As of 2026-10-29: one parameter set (the placeholder) with its 20 rules, 2,200 builds and 1,022 zones.

**Grants:** `hail_app` has `SELECT` on all five; `INSERT, DELETE` on `likelihood_builds` and `likelihood_zones`; and
`INSERT` on `likelihood_parameter_sets` and `likelihood_level_rules` (`056`, for the admin page's Hail zones
section, which adds a radar set, a likelihood set and its 20 rules in one transaction). `hail_ingest` has `SELECT` on
all five, `INSERT, DELETE` on builds and zones, and `INSERT, UPDATE` on `likelihood_runs`. The append-only triggers
refuse an `UPDATE` or `DELETE` on the set tables whatever the grant.

**Who points at a set:** `storm_listing_matches.set_id` (zone rows), `api_pulls.zone_set_id` (zones pulls) and
`send_log.zone_set_id` (zone sends) all reference `likelihood_parameter_sets`, so a match, a pull and a send each
record the set they used.

---

## Address search

Added by `sql/031_address_search.sql` (decision log 2026-10-01).

### `geocode_cache`

One row per successfully geocoded address, from the Census Geocoder.

| Field | Purpose |
|---|---|
| `geocode_id` | Surrogate PK |
| `address_key` | `UNIQUE`. **Always computed in SQL as `address_key(<typed input>)`, never reimplemented in Python**: the function reads `address_standardizer`'s reference tables, and an approximation diverges silently into cache misses and duplicate rows |
| `query_raw`, `matched_address` | What was typed, and what Census matched |
| `latitude`, `longitude` | `NUMERIC(9,6)` WGS84 |
| `geom` | Generated `Point` 4326, GiST-indexed |
| `tiger_line_id` | Census returns the TIGER edge ID (TLID) of the street segment, not a tract; kept so a later jurisdiction join is possible |
| `geocoded_at` | Rows are not expired automatically; Census data changes slowly |

### `address_searches`

Every search, including misses, so failed searches show whether fuzzy
suggestions are needed.

| Field | Purpose |
|---|---|
| `search_id` | Surrogate PK |
| `query_raw` | What was typed |
| `address_key` | NULL when no key could be built (unparseable, or no house number) |
| `geocode_id` | FK → `geocode_cache`, nullable |
| `outcome` | `matched` / `no_match` / `unparseable` / `service_error` |
| `reports_found`, `range_start`, `range_end` | What the search returned and over which dates |
| `searched_at`, `searched_by` | `searched_by` FK → `users` |

`hail_app` has `SELECT, INSERT` only on both tables.

### `jurisdiction_checks`

Added `sql/069_jurisdiction_checks.sql`, 2026-11-13 (item 190 step 1, decision log 2026-11-13). One row per check of
Address Search's jurisdiction answer against the printed jurisdiction book, recorded from the form under the
Jurisdiction box (admin only, `POST /search/check`). **The system's side is a copy made when the check is recorded**,
looked up again from the search's own geocoded point (`hailsys/queries/jurisdiction.py`), never taken from the form. It
is not joined from `municipal_boundaries`, which `load_municipal.sh` replaces wholesale, so a reload never re-answers an
old check.

| Field | Purpose |
|---|---|
| `check_id` | Surrogate PK |
| `search_id` | FK `fk_jurisdiction_checks_search` → `address_searches`, `UNIQUE` (`jurisdiction_checks_one_per_search`): one check per search. Searching the address again makes a new search to check |
| `place_count`, `place_fips`, `place_name` | The city the point was in: 0 is unincorporated; above 1 is overlapping city polygons, with the first by name kept (`jurisdiction_checks_place_matches_count`) |
| `county_fips`, `county_name` | Both or neither (`jurisdiction_checks_county_pair`); NULL outside every county |
| `nearest_line_kind`, `nearest_line_name`, `nearest_line_m` | The nearest city (`municipal`) or `county` line within 2 km (`jurisdiction.LINE_REACH_M`), its polygon's name, and the distance to 0.1 m. All three or none (`jurisdiction_checks_line_triple`). Kept even past the setting, so the trial can show whether 150 m is right. On a tie, the line of a polygon the point is not in |
| `near_boundary`, `near_boundary_m` | The flag shown, and the setting it was made with. `jurisdiction_checks_near_boundary_consistent` re-derives it from `place_count` and the stored distance, so the module decides on the rounded number |
| `boundaries_loaded_at` | `municipal_boundaries.loaded_at` at check time. A check is refused while the boundaries are not loaded |
| `verdict` | `agrees` / `differs` |
| `book_answer` | What the book says, up to 200 characters; required when `differs` |
| `cause` | `geocoder` (the point is in the wrong place), `boundary` (the boundary data is wrong), `book_outdated` (the book is wrong, which counts as the system right) or `unknown`. Required when `differs`, NULL when `agrees` (`jurisdiction_checks_verdict_fields`, written `IS NOT NULL`, item 259) |
| `new_build`, `note` | A tick, and up to 1,000 characters |
| `checked_at`, `checked_by` | `checked_by` FK `fk_jurisdiction_checks_checked_by` → `users` |

**Append-only**, by `trg_jurisdiction_checks_guard` (any `UPDATE` or `DELETE` raises). `hail_app` has `SELECT, INSERT`.
A check recorded as `unknown` is resolved by searching the address again and checking it again; the trial summary
(`docs/command-ref.md`, "Jurisdiction trial") counts the latest check per geocoded address.

---

## Operations

### `users`

Logins. Four or five rows, probably ever.

| Field | Purpose |
|---|---|
| `emp_id` | Surrogate PK |
| `user_name` | UNIQUE, login |
| `emp_fname`, `emp_lname`, `emp_email` | Identity |
| `password_hash` | `hashlib.scrypt` — memory-hard and stdlib, so Phase 2 adds no dependency (decision-log 2026-09-14). The column stores the parameters (n, r, p, salt) alongside the digest, so raising them later does not make existing hashes unverifiable. **Never anything reversible** — people reuse passwords, so a weak store is a liability to the user personally, not just to the system |
| `role` | `admin` / `sender` / `viewer` / `system` |
| `is_active` | Disable, never delete |
| `created_at`, `created_by` | Self-FK, nullable for the first account |
| `last_login_at` | |
| `sessions_invalidated_at` | `TIMESTAMPTZ`, nullable — added `sql/018_admin_failsafe.sql`, 2026-09-22. Setting it to `now()` signs this one user out: every request compares it against the session's `issued_at`, and a later value clears the session. Not deactivation — they can sign straight back in. Set by the admin Sign out, role change, and password reset routes, and by self-service password change (which re-stamps the current session so only the others end) |

**Superseded 2026-09-22 — admin is now a full superset of sender.** See
decision-log, "Admin is a full superset of sender." `sql/018` replaced this
column's comment in the database; the paragraphs below are kept as the
original reasoning, not the current rule. Roles are enforced in application
code by `role_required` and the admin blueprint's `before_request`; the one
role rule in the database is last-admin protection, below.

**Last-admin protection** — `sql/019_last_admin_protection.sql`, 2026-09-22.
`trg_last_admin` is an `AFTER UPDATE OR DELETE` constraint trigger on `users`,
`DEFERRABLE INITIALLY DEFERRED`, calling `enforce_last_admin()`, which raises
`'Refusing: this would leave zero active admins.'` if no row has
`role = 'admin' AND is_active`. Deferred to `COMMIT` so a same-transaction
swap (demote one admin, promote another) isn't rejected on its transient
zero-admin state; a trigger rather than a CHECK because a CHECK sees one row
and cannot count admins.

**The roles map to the cost stages.** `viewer` browses storms and exports CSV —
free. `sender` triggers pulls and sends email — spends money and reputation.
`admin` adds and removes users **and nothing else**.

That last constraint is deliberate and needs enforcing in code, because "admin"
conventionally means "can do everything" and anyone picking this up later will
assume that unless it is explicit. An admin cannot touch templates, suppression,
or sending.

**`system` is the fourth role and is not a cost stage.** The other three describe
what a person is allowed to spend; this one describes rows no person created. It
is **not a login**. It exists to own machine-initiated writes — automatic
suppressions from bounces and complaints, and the legacy DNC import — so that
`added_by` and `created_by` can stay `NOT NULL BIGINT` foreign keys instead of
going nullable or accepting the free-text string `'system'`.

The account is bootstrapped by an `INSERT` at the end of `sql/002_users.sql` and
is constrained in the database rather than by convention:

```sql
CONSTRAINT system_account_cannot_log_in
    CHECK (role <> 'system' OR (is_active = FALSE AND password_hash = '!'))
```

It cannot be activated and cannot be given a real password hash. A machine
identity that can be turned into a working login is a backdoor with a name.

**`is_active` rather than deletion:** every `sent_by` and `created_by` points
here. Deleting someone who left breaks the audit trail on everything they did.

---

### `login_attempts`

Added `sql/067_sign_in_limits.sql`, 2026-11-05 (item 299). One row per sign-in attempt, and the source of the
failed sign-in limit.

| Field | Purpose |
|---|---|
| `attempt_id` | `BIGINT GENERATED ALWAYS AS IDENTITY` PK. Also the order the limit counts "since the last good sign-in" by: attempts in one transaction share `now()` |
| `user_name` | `TEXT NOT NULL`, `CHECK` `length <= 200`. **The name as typed** (trimmed, lower-cased, cut to 200 in `views.login`), whether or not it is an account, so the limit says nothing about which names exist. Deliberately not a FK to `users` |
| `outcome` | `TEXT NOT NULL`, `CHECK` `ok`, `failed` or `locked`. `failed`: password checked and wrong, or no such active account. `locked`: refused by the limit **without checking the password**, and not counted toward it, so retrying during a lock does not extend it |
| `attempted_at` | `TIMESTAMPTZ NOT NULL DEFAULT now()` |

Index `login_attempts_by_name (user_name, attempt_id)`.

**The rule** (`auth.login_locked`): a name with `LOGIN_FAILURE_LIMIT` (5) `failed` rows inside `LOGIN_FAILURE_WINDOW`
(15 minutes) and after its last `ok` row is refused, with the same message as a wrong password, until the oldest of
them leaves the window. The numbers are safety limits and live in `hailsys/web/auth.py`, not in `settings` (decision
log 2026-10-13). Kept in the database, not in memory, because `web` runs two worker processes.

**Grants:** `hail_app` gets `SELECT, INSERT` only: the app can add to the log, never change or remove it. Not guarded
by an append-only trigger; the table owner can still change it. No retention rule: a few rows per person per day.

---

### `settings`

Added `sql/018_admin_failsafe.sql`, 2026-09-22; radius columns added
`sql/020_settings_radii.sql`, same day. A single typed row of values an admin
can change without a deploy. Read per request, never cached, so there is no
invalidation to get wrong across Gunicorn workers.

| Field | Purpose |
|---|---|
| `id` | `SMALLINT` PK, default 1. `CHECK` `settings_is_singleton`: `id = 1`. The row is inserted by `018` itself |
| `global_sessions_invalidated_at` | `TIMESTAMPTZ`, nullable. Setting it to `now()` signs **every** user out, the admin who set it included — the system-wide counterpart of `users.sessions_invalidated_at` |
| `default_zip_radius_miles` | `NUMERIC(4,1) NOT NULL DEFAULT 5.0`, `CHECK` `> 0 AND <= 10.0`. What we *look at*, and so what a pull costs. Capped at 10 because `report_zip_distances` is precomputed to `hail_pair_ceiling_m()`, 10 miles — raising past it is a migration and a recompute, not a settings change |
| `default_match_radius_miles` | `NUMERIC(4,1) NOT NULL DEFAULT 5.0`, same range CHECK. What we *claim* in an email. Changing it hides existing matches until storms are re-matched |
| `rentcast_billing_day` | `SMALLINT NOT NULL DEFAULT 9`, `CHECK` `BETWEEN 1 AND 28` — added `sql/023_rentcast_quota.sql`, 2026-09-23. Day of month the RentCast plan resets. Capped at 28 because a 29th–31st has no February equivalent and no fallback rule has been chosen. The period rolls over at **Denver** midnight in `hailsys/queries/quota.py`; RentCast's own rollover timezone is unconfirmed |
| `listing_freshness_days` | `SMALLINT NOT NULL DEFAULT 7`, `CHECK` `BETWEEN 1 AND 90` — added `sql/028_listing_freshness.sql`. A listing RentCast has not seen within this many days is not emailed about, since it may have been sold or withdrawn. 7 assumes a storm is pulled and sent the same or next day, with a week of slack |
| `match_max_age_days` | `SMALLINT NOT NULL DEFAULT 30`, `CHECK` `BETWEEN 1 AND 90` — added `sql/038_email_settings.sql`. A storm day older than this many days is not emailed about |
| `drip_max_followups` | `SMALLINT NOT NULL DEFAULT 3`, `CHECK` `BETWEEN 0 AND 10` — added `sql/045_drip_settings.sql` (item 204). The most follow-ups a new drip campaign may have; 0 turns new campaigns off. A change affects campaigns started afterwards |
| `drip_max_gap_days` | `SMALLINT NOT NULL DEFAULT 7`, `CHECK` `BETWEEN 1 AND 30` — added `045`. The longest gap, in days, between two steps of a new campaign |
| `email_cap_days` | `SMALLINT NOT NULL DEFAULT 14`, `CHECK` `BETWEEN 1 AND 90` — added `038`. A realtor emailed within this many days is held back from the next send unless the sender overrides it; their matches stay unsent for a later email |
| `contact_email` | `TEXT NOT NULL`, `CHECK` an address (one `@`, no spaces) — added `sql/042_email_images_and_settings.sql`. The contact line at the foot of the email. Moved from the `EMAIL_CONTACT_EMAIL` environment variable; the column default is the value it had |
| `schedule_url` | `TEXT NOT NULL`, `CHECK` starts `https://` — added `042`. The "Schedule a new inspection" link. Was `EMAIL_SCHEDULE_URL`. The renderer also refuses free-hosting domains (`render.check_url`) |
| `from_name`, `from_email`, `reply_to` | `TEXT NOT NULL` — added `042`. The sender identity passed to Constant Contact (`emailconfig.load_sender`). Were `CC_FROM_NAME`, `CC_FROM_EMAIL`, `CC_REPLY_TO`. **`from_email` must be a verified sender in the Constant Contact account**, or its campaigns are refused; the admin page says so beside the field. One sender for everyone; a per-user choice is item 194 |
| `storm_states` | `TEXT NOT NULL DEFAULT 'CO'`, `CHECK` two-letter upper case codes separated by commas, no spaces — added `sql/050_radar_warnings.sql` (Phase 5b). The states whose NWS warnings the radar layers fetch (`CO,WY` for two). Not yet used by the IEM report ingest (item 238). **No admin-page field yet**, an admin `UPDATE` changes it and the trigger logs it (item 243). `hail_ingest` may read this column and no other |
| `zone_observer_wording_approved` | `BOOLEAN NOT NULL DEFAULT false` — added `sql/060_zone_sends.sql`. **False until the developer has read the CoCoRaHS usage policy in full and recorded it in the decision log.** While false, `send_log` refuses a zone send whose match rests on a volunteer observer report (basis `observer` or `both`). Set from the admin page's Hail zones section (Phase 5c step 4 piece 4b-2); logged to `settings_history` |
| `session_max_hours` | `SMALLINT NOT NULL DEFAULT 12`, `CHECK` `settings_session_max_hours_check` `BETWEEN 1 AND 72` — added `sql/067_sign_in_limits.sql` (item 299). How long a sign-in lasts, counted from signing in (the session's `issued_at`). `auth.load_current_user` checks it on every request, so a change applies to sessions already open; a session with no `issued_at` counts as too old. A send already running is not stopped. Admin page, Settings, "Sign out after (hours)"; logged to `settings_history` |
| `send_sandbox` | `BOOLEAN NOT NULL DEFAULT true` — added `sql/072_send_sandbox.sql` (item 317). While true, `sent_emails` accepts only recipients in `sandbox_addresses` (trigger `sent_emails_sandbox`). On by default on both machines; turned off on production as the last step before the first real send. Admin page, Email, "Send sandbox"; logged to `settings_history` |
| `sandbox_addresses` | `TEXT[] NOT NULL DEFAULT '{}'`, `CHECK` `settings_sandbox_addresses_no_nulls` — added `sql/072`. The addresses a send may reach while the sandbox is on, compared with `lower(trim())`; at most 50, a limit in code (`hailsys/email/sandbox.py`). Logged to `settings_history` |
| `jurisdiction_near_boundary_m` | `SMALLINT NOT NULL DEFAULT 150`, `CHECK` `settings_jurisdiction_near_boundary_m_check` `BETWEEN 10 AND 1000` — added `sql/069_jurisdiction_checks.sql` (item 190 step 1). Metres. A searched address this close to a city or county line, or inside two cities, is shown on Address Search as near the boundary. 150 is about the Census geocoder's block-level error. Admin page, Settings, "Near a boundary within (metres)"; logged to `settings_history` |
| `rentcast_monthly_quota` | `INTEGER NOT NULL DEFAULT 1000`, `CHECK` `> 0` — added `023`. Requests included per billing period. **Warn and allow**: the pull estimate warns when a pull would exceed it, and nothing blocks (decision-log 2026-09-23, "RentCast quota…") |

Plus a table-level `CHECK` `match_within_zip_radius`:
`default_match_radius_miles <= default_zip_radius_miles`. A match radius wider
than the zip radius would claim distances for zips that were never pulled.

The two radii replace `tuning.py`'s `DEFAULT_ZIP_RADIUS_MILES` and
`DEFAULT_MATCH_RADIUS_MILES` as the source of truth; `hailsys/settings.py`
reads them and casts `NUMERIC`'s `Decimal` to `float` (decision-log
2026-09-22, "Radii are read from `settings` per request"). The web app's
admin route maps the CHECK names to readable messages: the three radius
checks, plus `settings_rentcast_billing_day_check` and
`settings_rentcast_monthly_quota_check` since `023`. A quota too large for
`INTEGER` fails as a `DataError`, which the route catches separately.

**Usage is not stored here.** `quota.fetch_usage` sums
`api_call_log.calls_made` plus `drip_listing_checks.calls_made` over the current billing period on each request that
shows it: the admin page, the pull estimate, and the storm list for senders and
admins.

**Changes are logged by trigger**, not by application code: see
`settings_history`.

**Grants:** `hail_app` gets `SELECT, UPDATE` (`018`). No `INSERT` or `DELETE`
— the singleton row already exists and must stay the only one.

---

### `settings_history`

Added `sql/020_settings_radii.sql`, 2026-09-22; extended by
`sql/023_rentcast_quota.sql`, 2026-09-23. One row per change to the radius, quota or
freshness settings, snapshotting all seven values that resulted (five before `038`, four before `028`).

| Field | Purpose |
|---|---|
| `history_id` | `BIGINT GENERATED ALWAYS AS IDENTITY` PK |
| `changed_at` | `TIMESTAMPTZ NOT NULL DEFAULT now()` |
| `changed_by` | FK → `users`, `NOT NULL` |
| `default_zip_radius_miles`, `default_match_radius_miles` | `NUMERIC(4,1) NOT NULL` — the values after the change |
| `rentcast_billing_day`, `rentcast_monthly_quota` | Nullable — added `023`. **NULL on rows written before `023`**, not backfilled: a default would assert a value nobody recorded. The admin page shows them as "—" |
| `listing_freshness_days` | `SMALLINT`, nullable — added `sql/028`. **NULL on rows written before `028`**, not backfilled, for the same reason |
| `drip_max_followups`, `drip_max_gap_days` | `SMALLINT`, nullable — added `045`. **NULL on rows written before `045`**, not backfilled |
| `storm_states` | `TEXT`, nullable — added `sql/050`. **NULL on rows written before `050`**, not backfilled |
| `zone_observer_wording_approved` | `BOOLEAN`, nullable — added `sql/060`. **NULL on rows written before `060`**, not backfilled |
| `session_max_hours` | `SMALLINT`, nullable — added `sql/067`. **NULL on rows written before `067`**, not backfilled |
| `jurisdiction_near_boundary_m` | `SMALLINT`, nullable — added `sql/069`. **NULL on rows written before `069`**, not backfilled |
| `send_sandbox`, `sandbox_addresses` | `BOOLEAN`, `TEXT[]`, nullable — added `sql/072`. **NULL on rows written before `072`**, not backfilled |
| `match_max_age_days`, `email_cap_days` | `SMALLINT`, nullable — added `sql/038`. **NULL on rows written before `038`**, not backfilled, for the same reason |
| `contact_email`, `schedule_url`, `from_name`, `from_email`, `reply_to` | `TEXT`, nullable — added `sql/042`. **NULL on rows written before `042`**, not backfilled, for the same reason |

**Written only by `trg_log_settings_change`**, calling `log_settings_change()`:

```sql
AFTER UPDATE OF default_zip_radius_miles, default_match_radius_miles,
                rentcast_billing_day, rentcast_monthly_quota,
                listing_freshness_days, match_max_age_days, email_cap_days,
                contact_email, schedule_url, from_name, from_email, reply_to,
                drip_max_followups, drip_max_gap_days, storm_states,
                zone_observer_wording_approved, session_max_hours,
                jurisdiction_near_boundary_m, send_sandbox, sandbox_addresses
ON settings
FOR EACH ROW
WHEN (OLD.default_zip_radius_miles    IS DISTINCT FROM NEW.default_zip_radius_miles
   OR OLD.default_match_radius_miles  IS DISTINCT FROM NEW.default_match_radius_miles
   OR OLD.rentcast_billing_day        IS DISTINCT FROM NEW.rentcast_billing_day
   OR OLD.rentcast_monthly_quota      IS DISTINCT FROM NEW.rentcast_monthly_quota
   OR OLD.listing_freshness_days      IS DISTINCT FROM NEW.listing_freshness_days
   OR OLD.match_max_age_days          IS DISTINCT FROM NEW.match_max_age_days
   OR OLD.email_cap_days              IS DISTINCT FROM NEW.email_cap_days
   OR OLD.contact_email               IS DISTINCT FROM NEW.contact_email
   OR OLD.schedule_url                IS DISTINCT FROM NEW.schedule_url
   OR OLD.from_name                   IS DISTINCT FROM NEW.from_name
   OR OLD.from_email                  IS DISTINCT FROM NEW.from_email
   OR OLD.reply_to                    IS DISTINCT FROM NEW.reply_to
   OR OLD.drip_max_followups          IS DISTINCT FROM NEW.drip_max_followups
   OR OLD.drip_max_gap_days           IS DISTINCT FROM NEW.drip_max_gap_days
   OR OLD.storm_states                IS DISTINCT FROM NEW.storm_states
   OR OLD.zone_observer_wording_approved
                                      IS DISTINCT FROM NEW.zone_observer_wording_approved
   OR OLD.session_max_hours           IS DISTINCT FROM NEW.session_max_hours
   OR OLD.jurisdiction_near_boundary_m IS DISTINCT FROM NEW.jurisdiction_near_boundary_m
   OR OLD.send_sandbox                IS DISTINCT FROM NEW.send_sandbox
   OR OLD.sandbox_addresses           IS DISTINCT FROM NEW.sandbox_addresses)
```

That is the definition as of `072`. `023` replaced `020`'s two-column version
with `CREATE OR REPLACE FUNCTION` plus a drop and recreate of the trigger, and
`028` did the same to add the fifth column, `038` the sixth and seventh, `042` the five email values, `045` the two
drip settings, `050` `storm_states`, `060` `zone_observer_wording_approved`, `067` `session_max_hours`, `069` `jurisdiction_near_boundary_m` and `072` the send sandbox's two columns.
Scoped to the settings columns, and still **not** `global_sessions_invalidated_at`,
because the boot-everyone route updates that column on the same row; unscoped, that update fired
the trigger and demanded attribution it has no reason to set. The `WHEN`
clause skips a save that changes nothing.

**Attribution comes from a transaction-local setting.** The calling route runs
`SELECT set_config('app.current_emp_id', <emp_id>, true)` before its `UPDATE`;
the trigger reads `current_setting('app.current_emp_id')` with no
`missing_ok`, so an `UPDATE` without attribution **raises** rather than
logging an anonymous change. The database connects as `hail_app` for every
user and has no other way to know who is behind a request.

**Grants:** `hail_app` gets `SELECT, INSERT` — `INSERT` because the trigger
runs as the updating role — plus `USAGE` on
`settings_history_history_id_seq`. That sequence grant is redundant: table
`INSERT` is sufficient for an identity column (decision-log 2026-09-22,
correction).

---

### `api_pulls`

One row per user-initiated RentCast pull.

| Field | Purpose |
|---|---|
| `pull_id` | Surrogate PK |
| `emp_id` | FK → `users`. Who chose to spend |
| `iem_id` | FK → `iem_data`, nullable. What storm they were working. **Unused by the web app** — `pull.py`'s insert never sets it, it stays NULL on every row. `storm_date`/`report_text` are what the storm browser actually populates |
| `storm_date`, `report_text` | The local storm day and report type the pull was made for — added `sql/013_pull_storm_link.sql`, 2026-09-17. Both NULL together for a pull not tied to one browsed storm (a manual zip test), enforced by `CHECK` `storm_link_paired`: `(storm_date IS NULL) = (report_text IS NULL)`. **This is the column pair to join against for "what storm was this pull for," not `iem_id`** |
| `started_at`, `finished_at` | Null while running or if it died |
| `zip_count` | Zips in scope |
| `estimated_api_calls` | **What the UI showed before the user confirmed** |
| `actual_api_calls` | What it really cost |
| `listings_returned` | |
| `api_status` | running / complete / failed / cancelled |
| `pull_source` | `TEXT NOT NULL DEFAULT 'reports'`, `CHECK` `api_pulls_source_known`: `reports` or `zones` — added `sql/059_pull_zips.sql` (Phase 5c step 2b). `zones` is a pull from the hail-likelihood zones (`POST /pull/zones/start`), whose zip list is the zone list unioned with the report list; every pull before `059` is `reports`. `api_pulls_zones_have_a_storm`: a zones pull names its `storm_date` |
| `zone_set_id` | FK → `likelihood_parameter_sets`, nullable — added `059`. The set the zone list came from; set exactly on a zones pull (`api_pulls_zone_set_iff_zones`) |

Every other table records what the system *knows*. This records what it *spent*
— a different category, and the one that got the previous system into trouble
when call volume blew up with no record explaining where it went.

**Estimated versus actual side by side is the feedback loop.** The pre-click
estimate is a number shown to someone before they spend money; it should get
better over time rather than staying a guess.

**One running pull per storm is enforced by a partial unique index**,
`api_pulls_one_running_per_storm` on `(storm_date, report_text) WHERE
api_status = 'running' AND storm_date IS NOT NULL` (`sql/033`). Manual-zip pulls
(`storm_date` NULL) are not covered. The app also cancels stale `running` rows
for the storm just before inserting (`jobs.py`), so a restart does not leave a
dead row blocking it.

**A pull is one human decision covering many zips**, so cost attributes to the
decision rather than smearing across zip rows. Since `059`, `pull_zips` records which zips and why.

**Superseded 2026-09-23, on the monthly ceiling.** This section used to say
that a ceiling, once enforced, would be enforced here, against the estimate,
before the calls go out. What was built is different on both counts. The
ceiling is **warn and allow**, not enforced: the pull estimate warns when used
plus this estimate would exceed `settings.rentcast_monthly_quota`, and the pull
still runs. And usage is summed from **`api_call_log`**, not from
`actual_api_calls` here. `actual_api_calls` is set only when a pull finishes,
so a running pull and one whose thread died would both count as zero, while
the log is written per zip as the pull goes (decision-log 2026-09-23,
"RentCast quota…").

---

### `pull_zips`

Added `sql/059_pull_zips.sql` (Phase 5c step 2b). **Why each zip was in a pull**: one row per zip of a pull,
written when the pull is created. The zip list is rebuilt from the database, never taken from the form.

| Field | Purpose |
|---|---|
| `pull_id` | FK → `api_pulls`. PK `(pull_id, zcta5)` |
| `zcta5` | `TEXT`, `CHECK` five digits |
| `basis` | `zones`, `reports` or `both`. `reports` is a zip within the zip radius of an actionable report and outside the zones |
| `best_level` | `agree`, `one_source` or `context`: the best level the zone list gave the zip. NULL exactly for a `reports` zip (`pull_zips_level_iff_zones`) |

**Append-only** by trigger (`pull_zips_append_only`, `BEFORE UPDATE OR DELETE`), and **written only in the transaction
that creates its pull** (`pull_zips_with_pull`, `BEFORE INSERT`, `sql/063`, item 278): the pull's `started_at` must be
`now()`, the transaction's start, the same test `sql/056` uses for likelihood rules. `hail_app` has `SELECT, INSERT`.
Nothing here calls RentCast: the pull is still a person's click, run by `run_pull`, and a pull never writes a zone
match. As of 2026-10-29 it holds one row, pull 1228.

---

### `api_call_log`

One row per zip within a pull.

| Field | Purpose |
|---|---|
| `api_log_id` | Surrogate PK |
| `pull_id` | FK → `api_pulls` |
| `zip_code` | |
| `called_at` | |
| `calls_made` | Physical requests made for this zip, retries included (a zip with several pages makes several). For an unclassified failure, where the true count is unknowable, **1**: overstating spend is the safe direction |
| `listings_returned` | |
| `http_status` | So partial failures are diagnosable. **NULL means no usable status was ever received**: the body couldn't be read or parsed, or the status line itself was bad. A complete response whose JSON wasn't a list records its real status, normally 200 (decision-log 2026-09-24, "Every aborted zip's calls reach `api_call_log`") |

Index on `(zip_code, called_at DESC)` — powers the "this zip was pulled two days
ago, re-pulling probably returns the same listings" warning.

Per-zip granularity also shows which zips are expensive. A dense metro zip may
take six pages; a rural one takes one.

**Also the source of RentCast usage**, together with `drip_listing_checks`. `hailsys/queries/quota.py` sums
`calls_made` of both over the billing period (see `settings`). The pull estimate reads this table alone. Since 2026-09-24 every
zip that makes a request gets a row, including one that ends the pull. The
bad-key abort records its attempts, and the unclassified catch-all records 1,
so neither is missing from the usage figure any more (parking-lot item 88).

---

### `match_runs`

Added `sql/022_matched_runs.sql`, 2026-09-23. One row per match attempt,
whether or not it found anything (parking-lot item 40). Without it an empty
match left no trace, and "ran, nothing in range" read the same as "never ran"
(decision-log 2026-09-23, "Match runs are recorded…").

| Field | Purpose |
|---|---|
| `match_run_id` | `BIGINT GENERATED ALWAYS AS IDENTITY` PK |
| `emp_id` | FK → `users`, `NOT NULL`. Who clicked Match, or who started the pull that matched automatically |
| `storm_date`, `report_text` | `NOT NULL`. The one storm day and type the run was for, joined by `workstate.py` the same way `api_pulls.storm_date`/`report_text` are |
| `radius_miles` | `NUMERIC(4,1) NOT NULL`. The match radius in effect, which an admin can change |
| `started_at` | `TIMESTAMPTZ NOT NULL DEFAULT now()` |
| `finished_at` | Null while running |
| `matches_created` | **New rows only.** `_MATCH_SQL` is `ON CONFLICT DO NOTHING`, so re-running an already-matched storm records 0. Whether a storm has matches is a question for `storm_listing_matches`, never this column |
| `run_status` | `running` / `complete` / `failed` (`CHECK`) |
| `error_detail` | The exception text on `failed`, truncated to 1,000 characters |

`CHECK` `finished_has_timestamp`: `run_status = 'running' OR finished_at IS NOT
NULL`, the same rule `api_pulls` and `ingest_runs` carry. Index
`match_runs_storm_idx` on `(storm_date, report_text)`. That name breaks the
`{table}_{column}_idx` convention (decision-log 2026-09-03); it is left as
applied rather than renamed.

**The row is written before the work**, as `running`, and committed on its
own, so a process that dies mid-match leaves a row to reconcile against. On
failure, `match_storm` rolls back, marks the row `failed` and commits that
before re-raising. **Only `complete` rows count** toward work state: a
completed run on a **pulled** storm reads "Matched, none in range"; on a
never-pulled storm it changes nothing, and the storm stays "Not pulled".

**Grants:** `hail_app` gets `SELECT, INSERT, UPDATE`. No sequence grant is
needed for the identity column (decision-log 2026-09-22, correction).

---

### `ingest_runs`

One row per execution of an IEM ingest script. One row a night, plus a handful
of backfill and replay rows — a few thousand rows after a decade.

| Field | Purpose |
|---|---|
| `run_id` | Surrogate PK |
| `run_mode` | `nightly` / `backfill` / `replay` |
| `window_start`, `window_end` | The UTC range actually requested |
| `started_at` | Set on insert, before any work |
| `finished_at` | Null while running |
| `rows_seen` | Rows the parser read from IEM |
| `rows_inserted` | Rows that survived the natural key |
| `rows_skipped` | Rows written to `iem_ingest_rejects` |
| `run_status` | running / complete / failed |
| `error_detail` | Why a `failed` run failed |

**This exists because `api_pulls` records spend, not ingest.** The two look
alike deliberately — a row is written *before* the attempt, so a process that
dies mid-run leaves something to reconcile against instead of nothing. But they
answer different questions. `api_pulls` asks what a person chose to spend;
`ingest_runs` asks whether the machine did its job.

**The alert that matters most is the absence of a row.** A nightly job that
never fires cannot report its own failure — there is no process to write a log
line, and nothing in journald distinguishes "ran and found nothing" from "never
ran." A table makes that a query: *is there a `complete` row whose window covers
last night?* That is the whole reason this is a table rather than log output.

**No `emp_id`.** Every other operational table records which human is
responsible. This one is system-initiated, and inventing a `system` actor for it
would imply a decision nobody made.

**Counts are nullable, not `DEFAULT 0`.** "Not yet counted" and "counted zero"
are different facts. A crashed run with zero-defaulted counts reads as a clean
ingest that happened to find no storms, which is exactly the failure this table
is meant to catch.

The nullability is load-bearing for the constraints, and depends on a detail of
SQL that is worth stating outright: **a CHECK rejects a row only on definite
false, and passes on unknown.** While a run is in progress the counts are NULL,
so `rows_inserted + rows_skipped <= rows_seen` evaluates to NULL and the row is
accepted. The same constraint bites once the counts are filled in. One
constraint covers both states, with no `run_status` term in it.

Four named constraints:

| Constraint | Holds that |
|---|---|
| `window_ordered` | `window_end > window_start` |
| `finished_has_timestamp` | Anything not `running` has a `finished_at` — `failed` included |
| `complete_has_counts` | A `complete` run reported all three counts |
| `counts_consistent` | `rows_inserted + rows_skipped <= rows_seen` |

`finished_has_timestamp` binding `failed` as well as `complete` is deliberate.
A run that stopped, stopped at a time, and a `failed` row with a null
`finished_at` would be indistinguishable from one still in flight — which
defeats the one question the table exists to answer. The consequence lands on
the error handler: the `UPDATE` that sets `run_status = 'failed'` must set
`finished_at` in the same statement, and that code path runs precisely when
something has already gone wrong. `error_detail` is deliberately *not* tied to
`run_status` by a constraint for the same reason — a CHECK firing there would
replace a diagnosable failure with an unlogged one.

`counts_consistent` is `<=`, not `=`, because the remainder is rows the
`iem_data` natural key discarded as duplicates — the expected majority on a
nightly run, since consecutive windows overlap. It catches a miscounting bug in
the script, the same way `distance_within_radius` catches a matcher bug.

**`rows_skipped > 0` is the alert condition, and the run still exits 0.**
systemd's job is to say whether the process ran; a unit parked in `failed`
because the NWS invented a report type would train everyone to ignore
`systemctl --failed`. Expect a non-zero value the first time a window covering
2018 is ingested — 76 archive rows carry an unquoted comma in `CITY`.

---

### `iem_ingest_rejects`

One row per input line the parser refused. Child of `ingest_runs`; the only
foreign key either table has.

| Field | Purpose |
|---|---|
| `reject_id` | Surrogate PK |
| `run_id` | FK → `ingest_runs`. Which run threw it out |
| `raw_row` | The input line, verbatim |
| `reason` | Closed enumeration, five values |
| `detail` | The specific instance |
| `rejected_at` | |

**Skipping a malformed row is only defensible because it is not lossy.**
`raw_row` holds the bytes as received, so anything dropped can be read,
replayed, or entered by hand later. Without that column this table would be a
record that something was discarded, which is worse than useless.

**`raw_row` is `TEXT`, not `JSONB`.** A row is in here precisely because it did
not parse, and the malformation that rejected it is often the same thing that
would make it invalid JSON. Storing the raw line keeps the problem visible in
the record instead of losing it to a second parse. This is the one place the
schema stores unstructured input on purpose; `listings.raw_payload` is `JSONB`
because that data arrived well-formed.

**`reason` is a closed `CHECK`, and that is the enforcement point for
skip-and-continue.** These five and only these five are survivable:

`field_count_mismatch` · `unknown_report_type` · `unparseable_timestamp` ·
`unparseable_coordinate` · `unparseable_magnitude`

Any other exception must terminate the run. A free-text column would let the
parser quietly grow a new tolerated failure every time it met something it did
not understand, which is how a skip-and-continue loop turns into silent data
loss. Adding a reason takes a migration and a human decision — deliberately.

**`detail` says which case, `reason` says which class.** Which type pair was
unknown, how many fields were found, what failed to parse. Without it,
diagnosing a reject means re-parsing `raw_row` by hand.

**No cascade on the foreign key.** Deleting an `ingest_runs` row that has
rejects attached fails, which is correct: neither table is ever pruned, and a
reject with no run to explain it is not worth keeping.

Index on `run_id`. `ingest_runs` deliberately has none — one row a night will
never justify one — but this table is one row per *rejected line*, and the first
backfill produces 76 in a single run. Postgres indexes the referenced side of a
foreign key, never the referencing side, so without this the query that actually
gets typed — "show me the rejects for run N" — has nothing to use. Same shape as
`api_call_log_pull_id_idx`.

### `schema_migrations`

Added `sql/062_schema_migrations.sql` (item 277). **Which migration files this database has had**, one row per file,
written by `scripts/migrate.sh` right after the file commits.

| Field | Purpose |
|---|---|
| `filename` | PK. `CHECK` `schema_migrations_filename_shape`: `NNN_name.sql`, so `guard_test.sql` and the dev seeds can never be recorded |
| `sha256` | The file as applied, 64 hex characters. The script compares it with the file on disk and stops on a difference: a migration is never edited after it is applied |
| `how` | `applied` (run by the script) or `baseline` (recorded without running). `hail-dev`'s 62 rows are `baseline`, written 2026-10-29 after a fresh build and `hail-dev` diffed identical |
| `applied_at`, `applied_by` | When, and the database role (`current_user`) |

**Insert-only** by trigger (`schema_migrations_insert_only`). No grants to `hail_app` or `hail_ingest`: only
`hail_admin`, through `loader`, uses it. The owner can still `TRUNCATE`, as elsewhere.

---

# Open questions

Unresolved as of this writing, except where marked resolved below. Each one is
cheaper to settle now than after there is data.

**`docs/parking-lot.md` carries the actively-tracked version of most of these**
— ten of the twelve are filed there as items 12–21, cross-referenced back to
the question number here, and item 4 and item 1 (question 4 and question 11)
were reconciled directly against this list on 2026-09-14. Where the two
disagree, the parking lot wins — same convention `docs/hail-consolidated.md`
§11 uses for its own condensed copy.

### 1. Is a "storm" a first-class entity?

The UI concept is *"Hail — August 24 — 14 neighborhoods."* That groups many
individual reports into one event. Currently that grouping is a query
(`GROUP BY date, report_text`), not a table.

A real `storm_events` table would let someone name an event, attach a campaign
to it, and report on it as a unit. `send_log` would reference the event as well
as the match. The cost is a clustering rule — what makes two reports part of the
same storm? Same day? Same day and type? Spatial proximity?

**Deferring is safe** as long as the query-based grouping is consistent. But if
it becomes a table later, existing matches have no event to belong to.

### 2. What is the default buffer radius, and where does it live?

Currently `radius_used` is recorded per match, but nothing states the default.
Options: a constant in config, a row in a settings table, or a per-user
preference. A settings table is the flexible answer and costs one more table.

Related and unanswered: **does the radius vary by event type?** Hail swaths and
straight-line wind damage do not have the same footprint.

**Note the asymmetry, which is not yet justified.** "Does this vary by event
type?" now has two instances, and they were answered differently.
`report_types.min_magnitude` gives the magnitude floor a per-type column. The
radius has no equivalent — `storm_listing_matches.radius_used` records what was
used, but nothing declares a per-type default. These are the same shape of
question, and one got a column while the other did not. Either the radius
belongs on `report_types` alongside `min_magnitude`, or `min_magnitude` belongs
wherever the radius default eventually lives. Recorded rather than resolved,
because the answer depends on question 3 — whether there is a settings table at
all.

### 3. Is there a settings table at all?

Radius default, frequency-cap window, monthly API ceiling, warmup send limit.
All of these are values that will be tuned. Right now none of them has a home.
Putting them in a table means changing them without a deploy — the same argument
that justified `roof_relevant`.

**Resolved in part 2026-09-22.** Yes: `settings`, a single typed row
(`sql/018`, `sql/020`), now holds the zip and match radii with a change
history. The frequency-cap window, monthly API ceiling and warmup limit have
no column yet and get one when the feature that needs them is built.

### 4. How are counties handled for browse-by-county?

**Resolved 2026-09-14.** See decision-log, "County comes from TIGER county
polygons": a new `county_boundaries` table, loaded from `tl_2025_us_county` by
the same path as the ZCTA load, gives an authoritative zip→county crosswalk
across all 22 years — something none of the three sources below can do alone.
Supersedes the `county_norm` generated-column proposal in parking-lot item 4,
which would only have fixed the case-variant problem, not the pre-2022 UGC gap
or the report-location-versus-affected-zip mismatch. **Built and verified.**
`sql/012_counties.sql` adds `county_boundaries` as the additive migration
`004_weather.sql` (frozen post-backfill) could not hold; `load_reference.sh`
now loads it the same way as `zcta_boundaries` — reproject NAD83 → WGS84,
stage, merge with `ON CONFLICT DO NOTHING`. Run against `hail-dev`: 3,235
counties loaded, all geometry at SRID 4326.

Original question, kept for context: three sources of county exist:
`iem_data.nws_geo_code` (UGC, null before mid-2022), `iem_data.county` (free
text), and `properties.county_fips` (Census). A crosswalk table would
reconcile them. Whether county *geometry* is also needed depends on whether
counties are ever drawn on a map.

### 5. Does the frequency cap have a hard floor?

Decided in principle: a short window nobody can click past, and a soft warning
above it. The actual numbers are unset, and the hard floor needs enforcing in the
database rather than the application.

### 6. Merge field vocabulary — where is it stored?

Established that it should be reference data rather than a hardcoded list. Not
yet designed. Likely a small table of placeholder name, source expression, and
whether it is required.

### 7. What happens to a listing that goes inactive after a match?

A match points at a listing that may since have sold. Does the UI still show it?
Does it still get emailed? Probably worth surfacing `list_status` at send time
and letting the sender decide, but the rule is unstated.

### 8. Retention of `raw_payload`

`JSONB` of every RentCast response is cheap at current volume but grows without
bound. No policy set. Probably fine indefinitely; worth revisiting if the
listings table gets large.

### 9. Does outreach ever fall back to the office email when an agent has none?

`listingAgent.email` is frequently missing, and `office_email_norm` /
`list_office_email_norm` exist so a batch can at least be pre-flighted against
`dnc_list`. Whether we would ever *send* to an office address is unsettled.

**Suppression already handles it correctly.** The check runs against the address
actually being used, not against a person, so a suppressed `info@` inbox is safe
by construction.

**The frequency cap does not.** Fifteen agents at one brokerage with no email of
their own all resolve to a single `info@` inbox. Each is a distinct
`realtor_id`, so a per-realtor cap counts fifteen separate sends and the shared
inbox receives fifteen emails from one batch. Shared inboxes are also the least
tolerant recipients on a list, and a complaint is precisely the signal that means
bad targeting.

If this is ever built, two things change: the cap needs a **per-address window**
alongside the per-realtor one, and `send_log` likely needs to record whether the
recipient was a person or an office. Without that second column `realtor_id`
quietly stops meaning "who we emailed" and starts meaning "who this was about" —
a different fact under the same name, which is the failure this schema otherwise
works hard to avoid.

### 10. Should append-only be enforced by the database?

`send_log` and `email_templates` are append-only by convention and by code. The
database does not enforce it — no trigger, no rule, no `REVOKE`. Every other rule
this project treats as load-bearing lives in the database, and this one does not,
which makes it the exception rather than the pattern.

Options, cheapest first: `REVOKE UPDATE, DELETE` from the application role, which
is one statement but also blocks the legitimate provider-status update on
`send_log`; a `BEFORE UPDATE OR DELETE` trigger that allows only the status
columns to change; or splitting the status updates into a separate table so the
log itself is genuinely insert-only.

**Resolved 2026-09-30 in Phase 5: enforced by a trigger.** `sql/029` and
`sql/030` implement the second option above (a trigger allowing only the status
columns to change on `send_log`, only `is_active` true → false on
`email_templates`), plus `REVOKE DELETE, TRUNCATE` from `hail_app`. The original
text, kept for the record: *deferred to Phase 5, when the real update pattern is
known.*

---

### 11. Which role sees the operational views?

`ingest_runs` and `iem_ingest_rejects` are the first tables that answer a
question about *the system* rather than about storms, listings, or sends — and
the role model has no answer for them.

The three roles are defined as **cost stages**: `viewer` spends nothing, `sender`
spends money and reputation, `admin` manages users and nothing else. Ingest
health is not a cost stage. It costs nothing to look at, which by the existing
logic makes it `viewer` — but "did last night's ingest run" is an operator
question, and `viewer` is the role given to whoever wants to browse hail.

Each option gives something up:

- **`viewer` sees it.** Consistent with the cost-stage rule, and free data is
  free data. But it puts `raw_row` — unparsed NWS text, occasionally with a
  reporter's name or phone number in the remark — in front of the broadest role.
- **`admin` sees it.** Matches the intuition that this is administration, and
  breaks the rule that `admin` touches users *and nothing else*. That rule is
  load-bearing and stated twice; bending it here is how it stops being true.
- **A fourth role.** Honest about the fact that operational visibility is a
  different axis from spend, and the cost of a role nobody has asked for.
- **Nobody, in Phase 1.** The tables are queried with `psql` by the one person
  who has the server. This is what will happen by default whether or not it is
  decided.

The last option is the current de facto answer and it is fine for Phase 1, since
the operator and the entire user base are the same person. **It stops being fine
at Phase 6**, when someone else starts relying on the storm browser and needs to
know whether the data behind it is current.

Worth noting the question is broader than these two tables: `api_pulls` and
`api_call_log` have the same shape and the same unanswered question. They have
simply never been read by anyone but the operator either.

**Not urgent, but it is the kind of thing that gets decided by whoever writes
the first page that shows it** — which is the argument for settling it before
that page exists rather than after.

---

### 12. Should ingest widen past `state=CO`?

*(Retitled 2026-09-14 — see parking-lot item 21. The original title, "out-of-
state reports are excluded permanently," stated the current default as if it
were the decision, which it is not. The `state=CO` filter itself was decided
2026-09-04 (decision-log, "`state=CO`, not a WFO list") and is settled; only
whether to widen it is open.)*

The ingest queries `state=CO`. A storm report a few miles into Wyoming or
Nebraska is never fetched, never stored, and therefore never matched.

**No buffer radius recovers this.** The radius widens the search *around a
stored report*; these reports do not exist in `iem_data` to widen around. Every
other coverage question in this schema is a read-time tuning parameter — this
one is decided at ingest, which makes it the exception.

The exposure is real but narrow: hail does not stop at a survey line, and a
storm three miles into Wyoming that crosses into a covered ZCTA produces
listings we would want and reports we do not have. `coverage_zips` runs to the
northern border, so the affected band is the top edge of the territory.

Options, cheapest first: add the neighbouring states to the query and let
`coverage_zips` keep filtering at read time, which costs storage and nothing
else; or switch to a bounding box, which is what `docs/data-sources.md` already
recommends for production and which ignores state lines entirely.

**Same shape as the archive floor** — quiet, permanent, and cheap to widen
later, because the `iem_data` natural key makes re-ingest idempotent. A wider
re-run inserts only what is new. The reason to settle it deliberately is that
nothing will ever surface the gap: a report that was never fetched leaves no
row, no reject, and no count to notice.

**Resolved 2026-09-17.** See decision-log, "Ingest stays state=CO-only; no
widening" — RBI is licensed only in Colorado, so an out-of-state report has
no business use regardless of proximity to the border. A licensing
constraint, not a coverage gap, so neither widening option above is being
built. Closed, not deferred.

---

# Deliberate non-goals

Recorded so they are not re-litigated as oversights.

- **No realtor deduplication.** Over-emailing is recoverable; wrongly suppressing
  a working agent is not.
- **No confidence score or percentage.** A tiered label showing its inputs
  ("Moderate — 3 reports, up to 1.25″, 2 spotters"), computed at query time, not
  stored. A percentage implies a probability the data does not support.
- **No automatic sending, ever.** There is no path from the nightly ingest to an
  outbound email. A human clicks send.
- **No trimming of `iem_data`.** 135k rows is small. Deletion would cost
  historical queries and radius replay.
- **No builder or agent-website fields.** New construction is not accessible to
  RBI, and agent websites are trivially searchable.
- **No listing-agent identity from RentCast.** The API exposes no agent MLS id or
  license number. Email is the only identifier available.
