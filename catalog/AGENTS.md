# AGENTS.md — City of St. Louis Open Data (Cloud-Native Mirror)

67 collections mirrored from the [City of St. Louis open data
portal](https://www.stlouis-mo.gov/data/) as GeoParquet, 57 of them also as PMTiles. Everything is
range-readable over HTTPS — no download needed.

## Access pattern

```sql
INSTALL httpfs; LOAD httpfs; INSTALL spatial; LOAD spatial;  -- DuckDB
SELECT * FROM 'https://data.source.coop/tge-labs/st-louis-open-data-mirror/urban-development-and-planning/parcels/parcels.parquet' LIMIT 5;
```

Catalog root: `https://data.source.coop/tge-labs/st-louis-open-data-mirror/catalog.json`. Every collection has its own
AGENTS.md with fields, quirks, and joins.

## The join graph

`parcels` is the hub (134,362 rows):

- `property-sales.AsrParcelId` = `parcels.ParcelId`
- `lra-property.Handle` / `tax-abated-parcels.HANDLE` = `parcels.HANDLE`
- `parcels.NBRHD` = `neighborhoods.NHD_NUM` = `csb-311-requests.NEIGHBORHOOD`
- `parcels.WARD` = `wards.DISTRICT`; spatial joins work for everything else

## Read this first

- All geometry is WGS84 lon/lat (EPSG:4326).
- `csb-311-requests` has 18,177 rows with NULL geometry — table counts ≠ map counts.
- Access-style booleans appear as 0/-1 (e.g. `parcels.VacantLot`: -1 = vacant).
- No explicit data license is published by the city; each collection's
  `rel: license` link points at its portal page.
- The 10 `overture-*` collections are NOT city data: they are St. Louis
  bbox extracts of Overture Maps Foundation global datasets (keyword
  `overture`), included to show the catalog blending in outside data. Their
  PMTiles are Overture's own global theme tiles, not files in this catalog
  (except `overture-addresses`, tiled locally — the global addresses
  tileset has no St. Louis coverage).
- The 6 `demographics/` collections are NOT city data either: ACS 2020-2024
  (with margins of error — read a block group's `*_cv` before trusting it),
  LODES 2023 jobs, 1930s HOLC redlining grades (CC BY-NC-SA — the one
  non-commercial license here), and CDC PLACES modeled health estimates.
  GEOIDs join them to each other; spatial joins tie them to everything
  else. The demographics group AGENTS.md has worked cross-dataset queries.
- The catalog is a mirror, not an official city service. `updated` on each
  object is the sync time.

## Beyond the city line: the Portolan registry

St. Louis data stops at the city boundary (FIPS `29510` — the city is its
own county-equivalent). Three other catalogs on the
[Portolan registry](https://github.com/portolan-sdi/portolan-registry) pick
up where it stops, over the same join keys:

- **[US Census demographics](https://data.source.coop/portolan-mirrors/us-census-catalog/catalog.json)**
  (`portolan-mirrors/us-census-catalog`) — the same curated ACS indicators
  as `demographics/` for every US block group, tract, county, state, ZCTA
  and place. Shares `geoid` with the demographics collections: prefix
  `29510` is this city, `29189` is St. Louis County, `17163` is St. Clair
  County on the Illinois side.
- **[US Census TIGER/Line](https://parquetry.geomermaids.com/census/catalog/catalog.json)**
  (`us-census-tiger`) — the raw TIGER 2026 boundary layers this catalog
  does not mirror (county subdivisions, school and legislative districts),
  plus ACS 2024 and LODES 2024 releases.
- **[US Federal Data](https://data.source.coop/portolan-mirrors/us-federal-data/catalog.json)**
  (`portolan-mirrors/us-federal-data`) — county-keyed federal datasets
  where `county_geoid = '29510'` selects the city: FEMA disaster
  declarations, QCEW employment and wages by industry, BEA regional
  accounts, IPEDS colleges, USACE port tonnage, CDC PLACES nationwide.

The demographics group
[AGENTS.md](https://data.source.coop/tge-labs/st-louis-open-data-mirror/demographics/AGENTS.md) ends with validated queries
joining this catalog to those three.
