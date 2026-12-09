#!/usr/bin/env python3
"""Run every documented query and claim check against the published data.

Reads the Markdown under catalog/ — the same files that get synced to
Source Cooperative — so the docs stay the single copy of every query
(git-backed-catalog practice: test the docs, don't duplicate them).

Three kinds of checks:

- ```sql fences: run with DuckDB. Fail on error, and fail on an empty
  result unless the fence is preceded by `<!-- docs-check: may-return-empty -->`.
  A fence preceded by `<!-- docs-check: skip -->` is not run (use sparingly,
  e.g. for deliberately partial fragments).
- ```python fences: run with the current interpreter in a temp directory.
  Fail on a nonzero exit.
- `<!-- claim-check ... -->` HTML comments holding SQL: the query encodes
  the *contradiction* of a prose claim nearby, so any returned row means
  the claim has drifted from the data — fail.

Queries read the published URLs they contain; nothing here rewrites them.
Exit code: number of failures.
"""

import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CATALOG = ROOT / "catalog"
TIMEOUT = 600

FENCE = re.compile(
    r"(?:<!-- docs-check: (skip|may-return-empty) -->\s*\n)?"
    r"```(sql|python)\n(.*?)```", re.DOTALL)
CLAIM = re.compile(r"<!-- claim-check\n(.*?)-->", re.DOTALL)


def run_sql(sql: str, cwd: Path | None = None) -> tuple[bool, int, str]:
    """Returns (ok, n_result_rows, message)."""
    pre = "INSTALL httpfs; LOAD httpfs; INSTALL spatial; LOAD spatial;\n"
    p = subprocess.run(["duckdb", "-list", "-c", pre + sql], cwd=cwd,
                       capture_output=True, text=True, timeout=TIMEOUT)
    if p.returncode != 0:
        return False, 0, p.stderr.strip()[-400:]
    # -list prints header|rows; count non-empty data lines of the last
    # statement's output (blank line separates statements).
    blocks = [b for b in p.stdout.strip().split("\n\n") if b.strip()]
    last = blocks[-1].splitlines() if blocks else []
    return True, max(len(last) - 1, 0), ""


def run_python(code: str, cwd: Path) -> tuple[bool, str]:
    p = subprocess.run([sys.executable, "-c", code], cwd=cwd,
                       capture_output=True, text=True, timeout=TIMEOUT)
    return p.returncode == 0, (p.stderr.strip()[-400:] if p.returncode else "")


def main() -> int:
    failures = []
    n_sql = n_py = n_claim = 0
    tmp = Path(tempfile.mkdtemp(prefix="docs-check-"))
    for md in sorted(CATALOG.rglob("*.md")):
        rel = md.relative_to(CATALOG)
        text = md.read_text()
        for m in FENCE.finditer(text):
            marker, lang, code = m.groups()
            if marker == "skip":
                continue
            if lang == "sql":
                n_sql += 1
                ok, rows, msg = run_sql(code, cwd=tmp)
                # A COPY ... TO block writes a file instead of returning
                # rows; an error is still a failure, empty output is not.
                writes_file = re.search(r"^\s*COPY\b", code,
                                        re.MULTILINE | re.IGNORECASE)
                if not ok:
                    failures.append(f"{rel}: sql error: {msg}")
                elif (rows == 0 and marker != "may-return-empty"
                      and not writes_file):
                    failures.append(f"{rel}: sql returned no rows")
            else:
                n_py += 1
                ok, msg = run_python(code, tmp)
                if not ok:
                    failures.append(f"{rel}: python error: {msg}")
        for m in CLAIM.finditer(text):
            n_claim += 1
            ok, rows, msg = run_sql(m.group(1))
            if not ok:
                failures.append(f"{rel}: claim-check error: {msg}")
            elif rows > 0:
                failures.append(
                    f"{rel}: claim contradicted ({rows} row(s)): "
                    f"{' '.join(m.group(1).split())[:120]}")
    print(f"ran {n_sql} sql, {n_py} python, {n_claim} claim checks; "
          f"{len(failures)} failure(s)")
    for f in failures:
        print(f"✗ {f}")
    return len(failures)


if __name__ == "__main__":
    sys.exit(main())
