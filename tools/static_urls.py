#!/usr/bin/env python3
"""List the city's static source URLs for a set of collections.

One source of truth for what to download: `tools/sources.py` (AGENTS.md
rule 3). A collection can reach a static file two ways and both count here —
the `type: "static"` pipeline source (`url` / `urls`) and the `SOURCE_FILES`
entries that become `source`-role assets. `city-blocks` and `zoning` are
ArcGIS collections whose only static file is the second kind.

Only the city's own hosts are listed. Anything else a collection links
(slmpd.org, Overture's bucket, census.gov) is somebody else's problem and
has its own fetcher.

    python3 tools/static_urls.py                      # every collection
    python3 tools/static_urls.py csb-311-requests ... # only these

Output is TSV: collection, filename, url.
"""

import sys
from pathlib import Path
from urllib.parse import urlparse

sys.path.insert(0, str(Path(__file__).parent))
from sources import SOURCES, SOURCE_FILES, source_files

CITY_HOSTS = {"www.stlouis-mo.gov", "static.stlouis-mo.gov"}


def urls_for(coll_id: str) -> list:
    """Every city-hosted static URL this collection depends on, in order."""
    src = SOURCES.get(coll_id)
    if src is None:
        raise KeyError(coll_id)
    out = []
    if src.get("type") == "static" and not src.get("crime_scrape"):
        out += src.get("urls") or ([src["url"]] if src.get("url") else [])
    if SOURCE_FILES.get(coll_id) and SOURCE_FILES[coll_id] != "scrape":
        out += [e["url"] for e in source_files(coll_id)]
    return [u for u in dict.fromkeys(out)
            if urlparse(u).hostname in CITY_HOSTS]


def main() -> int:
    want = sys.argv[1:] or list(SOURCES)
    unknown = [c for c in want if c not in SOURCES]
    if unknown:
        print("not in SOURCES: " + ", ".join(unknown), file=sys.stderr)
        return 2
    for coll_id in want:
        for url in urls_for(coll_id):
            print(f"{coll_id}\t{url.rsplit('/', 1)[-1]}\t{url}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
