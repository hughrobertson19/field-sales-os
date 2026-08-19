#!/usr/bin/env python3
"""Produce data/labeling_worklist.csv for hand-labeling against your
priority list.

Reads state/practices.json (not providers_summary.csv directly — we need
the practice_id that build-practices assigned). Filters to practices
where name == "UNKNOWN", sorts descending by physician_count, writes the
top 60 rows.

Columns: practice_id, address, city, cluster, total_providers,
         urologist_names, rad_onc_names

Rerun at any time — overwrites the output file.

Usage:
    python scripts/make_labeling_worklist.py
"""

from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
PRACTICES = REPO / "state" / "practices.json"
OUT = REPO / "data" / "labeling_worklist.csv"
TOP_N = 60


def main() -> int:
    if not PRACTICES.exists():
        print(f"ERROR: {PRACTICES} not found. Run build-practices first.",
              file=sys.stderr)
        return 1

    all_p = json.loads(PRACTICES.read_text())
    # Post fix-#1, NPPES-UNKNOWN records now carry "UNKNOWN - <CITY>".
    # Accept both formats so the script is stable across pre/post rebuilds.
    unknown = [
        p for p in all_p
        if (p.get("name") or "").upper().startswith("UNKNOWN")
    ]
    unknown.sort(key=lambda p: -int(p.get("physician_count") or 0))
    top = unknown[:TOP_N]

    fieldnames = [
        "practice_id", "address", "city", "cluster",
        "total_providers", "urologist_names", "rad_onc_names",
    ]
    with OUT.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        for p in top:
            w.writerow({
                "practice_id": p["practice_id"],
                "address": p.get("address_line1", ""),
                "city": p.get("city", ""),
                "cluster": p.get("cluster", ""),
                "total_providers": p.get("physician_count", 0),
                "urologist_names": " | ".join(p.get("urologist_names", [])),
                "rad_onc_names": " | ".join(p.get("rad_onc_names", [])),
            })

    print(f"Wrote {OUT.relative_to(REPO)} — {len(top)} rows "
          f"(of {len(unknown)} UNKNOWN practices total).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
