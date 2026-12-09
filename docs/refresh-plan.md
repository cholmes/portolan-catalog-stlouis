# Plan: automated upstream sync

Status: **proposal, not built.** This plan covers what it would take to put
this catalog's 67 collections on an automated update cycle, which ones are
worth automating, and the traps this catalog's sources have already shown us.

The design follows the `portolan:automated-catalog-updates` skill and the two
reference catalogs it names, [phl-housing-demo][phl] (ArcGIS, daily) and
[pergamino-ide-catalog][perg] (GeoNode, weekly). Both built the same shape
independently: a probe, a due-check, a per-collection extract with rollback,
a row-hash gate that skips no-op versions, and a two-job workflow that keeps
cloud credentials and repo-write credentials apart.

[phl]: https://github.com/nlebovits/phl-housing-demo
[perg]: https://github.com/nlebovits/pergamino-ide-catalog

## Why this catalog needs it

The 2026-08-14 sync went stale in the ways you would expect and in two ways
you would not:

- Seven city layers moved (`parcels`, `zoning`, `city-trees`,
  `forest-park-trees`, `tif-districts`, `lead-service-lines`,
  `polling-places`), and `crime` gained four monthly files.
- `parks` **lost its upstream layer**. The August extract came from
  `PARKS/Reservable_Park_Amenities/FeatureServer/1`, named `Parks`, 117 rows.
  That layer is gone; the service now has only layer 0,
  `Reservable Amenities`, 173 rows. A re-fetch fails loudly
  (`parks: failed — no parquet produced`), which is the right behaviour, but
  nothing was watching, so the collection has been pointing at a dead
  source for an unknown part of those four months. No parks polygon layer
  exists anywhere on `maps6`/`maps8`/`maps9` now; the portal's
  `parks.zip` download is the remaining source.
- `OVERTURE_RELEASE = "2026-07-22.0"` **no longer exists** in Overture's
  bucket. Overture keeps about four releases. The `via` provenance links
  point at a prefix that 404s, and the extract is no longer reproducible.

The first bullet is ordinary drift and is what a schedule fixes. The second
and third are the real argument for automation: both are silent, and both
would have gone unnoticed for another four months.

Re-running the pipeline then exposed two more silent failures, both now
fixed, and both of which an automated run would have published:

- **The ArcGIS extracts no longer arrive in WGS84.** They come in the
  service's native CRS, and `assemble.py` reprojected only shapefiles. Six
  of the eight refreshed collections were assembled with projected
  coordinates and tiled to near-empty PMTiles (parcels: 4 KB instead of
  35 MB). Worse, `gpio convert geoparquet` drops a PROJJSON CRS it does not
  recognise while leaving the coordinates projected, so the file then
  *claims* CRS84 and lies — metadata alone cannot catch it.
  `assemble.to_4326` now reprojects from the staged source's CRS and
  `assert_lonlat` range-checks the coordinates afterwards.
- **`updated` was stamped on all 67 collections from one global
  `staging/synced.txt`.** Harmless when every run rebuilt everything;
  wrong the moment a run refreshes a subset, which is the entire premise
  of this plan. It claimed all 67 were synced today when 8 were.
  `finalize_stac.coll_synced` now reads each collection's own fetch time
  and ignores a *failed* fetch's timestamp, and the root and group
  catalogs take the newest date below them.

Two more were rule-1 violations rather than drift bugs — fixes that had
been applied to the generated output and never to the generator:

- cf2c33f ("stop reporting file:size on remote Overture basemap tiles")
  edited nine `collection.json` files directly. The first re-run of
  `finalize_stac.py` put all nine back, and the conformance gate caught
  them.
- d73fcc3 ("refresh stale total_size_bytes/asset_count rollup")
  hand-wrote the root's size rollup. `finalize_stac.py` never computed it
  at all, so it silently went stale again the moment the data changed —
  and nothing would have caught that one.

Both are now computed in `finalize_stac.py`. The lesson for automation is
blunt: a hand-patched output survives exactly until the next scheduled
run. A schedule turns every such patch into either a recurring regression
or a permanently stale number, and only the first kind has a test.

These are all the same shape as the parks and Overture findings: nothing
was watching, so nothing was reported. That is the case for the probe in
step 1 more than for any of the publishing machinery after it.

## What should go on a cycle, and what should not

The 67 collections fall into five groups with genuinely different economics.

| Group | n | Cadence | Automate? |
|---|---|---|---|
| ArcGIS, edit-tracked | 8 | Daily probe, `min_days` per layer | **Yes — first** |
| ArcGIS, no edit signal | 25 | Daily probe on row count | **Yes — second** |
| Static city files | 17 | Weekly probe on `Content-Length` | **Yes — third**, serially |
| Overture releases | 10 | Monthly probe for a new release | **Notify only** |
| Census family | 6 | Annual; probe monthly | **Notify only** |

### ArcGIS, edit-tracked (8) — start here

`flood-controls`, `land-use`, `lead-service-lines`, `market-value-analysis`,
`neighborhood-organizations`, `polling-places`, `tornado-damage-2025`,
`vacancy-composite`.

These carry `editingInfo.dataLastEditDate`, so the probe is exactly what the
skill describes and what phl-housing-demo implements. Two cheap requests per
layer. `lead-service-lines` edited yesterday with an unchanged row count,
which is the case the row-hash gate exists for — the count says nothing, the
hash says whether anything that matters moved.

Note that four of these eight have not been touched since 2019–2021
(`land-use` 2019-01-28, `neighborhood-organizations` 2021-09-09). They cost
two requests a day and will almost never be due. That is the right outcome,
not waste.

### ArcGIS without an edit signal (25) — the hard half

Three quarters of the ArcGIS layers here have edit tracking **off**, so
there is no `editingInfo` at all. The skill's probe does not apply. The
options, in order of cost:

1. **Row count only.** One request. Catches insertions and deletions,
   misses every attribute-only edit. This is what caught six of the seven
   stale layers today.
2. **Row count, then a full extract and row hash when the count moved.**
   Still misses attribute-only edits, but never publishes a no-op.
3. **Extract and hash on every run.** Catches everything, costs a full
   extract per layer per run. For `parcels` (134k) and `zoning` (127k) that
   is minutes each; for the 20 small layers it is seconds.

Recommendation: **(2) for the four big layers, (3) for the rest.** The
dividing line is cheap to compute — anything under ~20k rows extracts fast
enough to hash unconditionally. That gives full attribute coverage on 21 of
25 layers and count-coverage on `parcels`, `zoning`, `city-trees` and
`lead-service-lines`, which are the ones where a weekly full extract would
dominate the job's runtime.

A real fix is available for the big four and worth a look before settling:
some ArcGIS layers expose a per-row edit date. If `parcels` has one, a
`where` clause on it returns only changed rows and the whole cost argument
goes away. No reference catalog does incremental extraction yet, and it
needs a stable row key — `HANDLE` on parcels is a candidate.

### Static city files (17) — automate, but serially

`Content-Length` from a `HEAD` is a sound signal and the manifest in
`sources/source_checksums.json` already stores the comparison value.

A caution about the host, learned the hard way today. `AGENTS.md` records
that these two hosts "drop TLS handshakes under sustained load", and when
74 `HEAD` requests four at a time were followed by hours of connection
failures, that looked like a confirmed rate limit. It was not. The cause
was a **local VPN** (Lantern) intercepting DNS and routing the city's
address range through its own tunnel; a third-party fetcher got HTTP 200
from all three hosts the entire time. The lesson for an automated probe is
to **not infer a server-side block from connection failures**. Treat an
unreachable host as "unknown, retry next run" and never as a change — but
also do not build in long back-off penances for a limit that may not
exist.

Being gentle is still right on principle: probe serially, with a pause,
and keep the probe well under anything that could look like a scrape. A
pause of ~8s across 74 files takes about ten minutes, which is fine for a
weekly job. **Do not parallelise it.** Whether these hosts actually rate
limit remains unconfirmed; the one documented incident has another
explanation.

`crime` is the one static source with a cheap, well-behaved probe: scrape
`slmpd.org/crime_stats.shtml` and count `.csv` links. 36 today against 32
in the manifest. Monthly cadence, published the following month.

### Overture (10) — notify, do not auto-publish

The probe is one `aws s3 ls` of `s3://overturemaps-us-west-2/release/`
(public, no credentials) against `OVERTURE_RELEASE`. That part is trivial.
Auto-publishing is not, for three reasons:

- A release bump is **not** a per-collection decision. `AGENTS.md` rule 6
  requires `fetch_overture` → `assemble` → `finalize` in lockstep so
  parquet, tile URLs and styles move together. All 10 collections move or
  none do.
- Each extract reads a bbox out of Overture's global parquet (19–195 GB per
  theme). That is a large, slow read, and the skill's own compute table has
  no tried-and-tested answer for work this size on a free runner.
- A new release can add columns. `docs/overture-column-notes.json` must gain
  a gloss for each, and `finalize_stac` warns rather than shipping a blank
  Description cell. That is a human writing a sentence from Overture's
  schema, which is exactly what rule 6's never-invent rule requires.

So: **probe monthly, open an issue naming the new release, and bump by
hand.** The one thing worth automating today is the rot check — fail the
probe loudly when the *pinned* release disappears from the bucket, which is
the state the catalog is in right now and nothing detected.

### Census family (6) — notify, do not auto-publish

Annual vintages, each a deliberate decision with lockstep re-runs
(`AGENTS.md` rule 7), MOE rules, and a geometry vintage that has to match
the ACS vintage. Nothing here should publish itself. A monthly probe that
opens an issue is the whole scope.

There is a specific trap to encode. Checking whether ACS 2021–2025 is out,
the obvious probe lies:

```
acsdt5y2025-b19013.dat  ->  HTTP 200, content-type: text/html
```

`www2.census.gov` answers a missing summary-file path with **HTTP 200 and an
HTML error page**, so a status-code probe reports a release that does not
exist. The reliable signal is the 5-year table-shells file, which is also
the file `fetch_census.py` pins line numbers against:

```
.../2025/table-based-SF/documentation/ACS20255YR_Table_Shells.txt  -> 404
.../2024/table-based-SF/documentation/ACS20245YR_Table_Shells.txt  -> 200
```

The 2025 directory currently holds the **1-year** release only
(`ACS20251YR_Table_Shells.txt`, `Geos20251YR.txt`). ACS 2021–2025 5-year is
not out; the December release is close, so this probe will earn its keep
within weeks. Any probe must check the 5YR shells file **and** assert
`content-type` is not `text/html`.

LODES 2024 **is** available for Missouri (`LODES_YEAR` is 2023).

## Build order

Each phase ships on its own and is useful without the next.

1. **`tools/probe.py` and `state/checks.json`.** The probe and the due-check
   for all five groups, `--dry-run` printing what is due and why, and no
   write path at all. Run it on the schedule, reporting into the step
   summary, and let it run for a few weeks before anything acts on it. This
   is also where the two silent failures above become loud: a configured
   ArcGIS layer name that no longer matches, and a pinned Overture release
   that no longer exists.
2. **Row-hash gate and per-collection extract with rollback.** Add the
   extract path for the 33 ArcGIS collections, the DuckDB normalized row
   hash from the skill, and the version layout under `<coll>/versions/`.
   Still no upload — publish to a local staging dir and diff it by hand.
3. **Workflow, uploads and the commit split.** Copy phl-housing-demo's
   three-job shape: a `refresh` job with `id-token: write` and
   `contents: read`, a `commit` job with `contents: write` and no cloud
   credentials, and a `report` job that comments on one long-lived issue.
   Share one `catalog-write` concurrency group with any publish workflow,
   `cancel-in-progress: false`.
4. **Static files, weekly, serial.** Separate schedule from the ArcGIS job
   so the slow serial probe never delays it.
5. **Overture and census notifiers.** Probe-and-issue only.

## Things to settle before step 2

- **Tighten the layer-name fallback.** The data path already fails when the
  configured layer name does not match (`parks` proves it), so this is not
  urgent. But the *metadata and style* capture in `tools/fetch.py` falls
  back to `layers[:1]`, which means a renamed layer can attach the wrong
  renderer style and field list to a collection without complaint. Make
  that branch fail too, so the probe reports a rename instead of papering
  over it.
- **`min_days` per collection, with its source recorded.** phl-housing-demo
  keeps `update_frequency`, `frequency_source` (the URL the claim came from)
  and `min_days` side by side in `tools/sources.json`. The equivalent here
  is a field per entry in `tools/sources.py`. The city's portal pages are
  the place to look for a stated cadence; where there is none, 7 is the
  skill's default. Record the absence, not just the number.
- **Gate the CRS and the coordinates on every run.** `assert_lonlat` is in
  `assemble.py` now, but an automated run should also refuse to replace a
  current file whose new extent has moved implausibly far from the old
  one. The near-empty tiles were obvious in hindsight and invisible in the
  moment; a tile file that shrinks by three orders of magnitude is a
  cheap, decisive signal.
- **A name for the source-edit date.** The reference catalogs use
  `phl:source_updated` and `pergamino:source_updated`; `stl:source_updated`
  is the obvious choice. The spec has not settled this
  ([portolan-cli#1131][1131]), and the 67 existing collections will carry
  `null` because their source edit date is unknowable after the fact.
- **The documentation-rot gates.** `tests/test_no_data_numbers.py` and
  `tests/test_no_stale_dates.py` from the reference catalogs. Worth adding
  **before** automation rather than after: this catalog's prose currently
  quotes measured numbers freely, and the first automated version would
  make all of them wrong at once. This is likely the largest single piece
  of work in the whole plan, and it is a one-time cleanup.
- **Where the big extracts run.** `parcels`, `zoning`, `city-trees`,
  `csb-311-requests` (1.48M rows) and `parcels-history` (3.1M) need a
  measured run before picking a runner. Record wall time, peak disk and
  peak memory for each, as the skill's compute section asks.
- **The 60-day lapse rule.** GitHub disables a scheduled workflow in a
  public repo after 60 days with no repository activity. A quiet period
  across all 67 collections is unlikely but the failure is silent, so it
  needs a watch either way.

[1131]: https://github.com/portolan-sdi/portolan-cli/issues/1131

## What this plan does not cover

Adding or removing collections. Per the skill, a dataset appearing upstream
is **never** auto-added — a public portal can hold records about private
people, and every layer needs a data review first. A removed dataset stays
in the catalog at its last version. Both become notices in the refresh
issue.
