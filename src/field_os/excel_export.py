"""Excel export for the rep.

Writes a single .xlsx with one tab per geographic cluster, an
"All practices" tab, an "All providers" tab (raw registry rows), and a
"Cross-cutting" tab containing practices tagged with a system label.

Practice tabs are sorted by tier (A -> D, nulls last) then total_providers
descending. Top row frozen, autofilter on, column widths tuned for print.
"""

from __future__ import annotations

import csv
from pathlib import Path
from typing import Iterable

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.worksheet import Worksheet

from .clusters import GEOGRAPHIC_CLUSTERS
from .state import data_dir, load_practices

PRACTICE_COLUMNS: tuple[tuple[str, str, int], ...] = (
    # (header, attr_key, column_width)
    ("practice_name",   "name",                 42),
    ("system",          "cross_cutting_system", 22),
    ("cluster",         "cluster",              22),
    ("tier",            "tier",                  6),
    ("city",            "city",                 20),
    ("state",           "state",                 6),
    ("zip",             "zip",                   8),
    ("total_providers", "physician_count",      10),
    ("urologist_count", "_urologist_count",     10),
    ("rad_onc_count",   "_rad_onc_count",       10),
    ("urologist_names", "_urologist_names",     60),
    ("rad_onc_names",   "_rad_onc_names",       60),
    ("address",         "address_line1",        32),
)

TIER_ORDER = {"A": 0, "B": 1, "C": 2, "D": 3, None: 4, "": 4}

HEADER_FILL = PatternFill("solid", fgColor="DDDDDD")
HEADER_FONT = Font(bold=True)


def _practice_row(p: dict) -> dict:
    urologist_names = p.get("urologist_names") or []
    rad_onc_names = p.get("rad_onc_names") or []
    return {
        "name": p.get("name", ""),
        "cross_cutting_system": p.get("cross_cutting_system") or "",
        "cluster": p.get("cluster", ""),
        "tier": p.get("tier") or "",
        "city": p.get("city", ""),
        "state": p.get("state", ""),
        "zip": p.get("zip", ""),
        "physician_count": int(p.get("physician_count") or 0),
        "_urologist_count": len(urologist_names),
        "_rad_onc_count": len(rad_onc_names),
        "_urologist_names": " | ".join(urologist_names),
        "_rad_onc_names": " | ".join(rad_onc_names),
        "address_line1": p.get("address_line1", ""),
    }


def _sort_key(row: dict) -> tuple:
    return (
        TIER_ORDER.get(row.get("tier") or "", 4),
        -int(row.get("physician_count") or 0),
        (row.get("name") or "").lower(),
    )


def _write_practice_sheet(ws: Worksheet, rows: Iterable[dict]) -> None:
    headers = [h for h, _, _ in PRACTICE_COLUMNS]
    ws.append(headers)
    for col_idx, (_, _, width) in enumerate(PRACTICE_COLUMNS, start=1):
        ws.column_dimensions[get_column_letter(col_idx)].width = width

    # Header formatting
    for col_idx in range(1, len(headers) + 1):
        cell = ws.cell(row=1, column=col_idx)
        cell.fill = HEADER_FILL
        cell.font = HEADER_FONT
        cell.alignment = Alignment(vertical="center")

    sorted_rows = sorted((_practice_row(p) for p in rows), key=_sort_key)
    for row in sorted_rows:
        ws.append([row[k] for _, k, _ in PRACTICE_COLUMNS])

    ws.freeze_panes = "A2"
    if ws.max_row >= 1:
        last_col = get_column_letter(len(headers))
        ws.auto_filter.ref = f"A1:{last_col}{ws.max_row}"


def _write_providers_sheet(ws: Worksheet, providers_summary_csv: Path) -> None:
    if not providers_summary_csv.exists():
        ws.append(["(no providers_summary.csv on disk)"])
        return
    with providers_summary_csv.open() as f:
        reader = csv.reader(f)
        try:
            header = next(reader)
        except StopIteration:
            ws.append(["(empty)"])
            return
        ws.append(header)
        for col_idx in range(1, len(header) + 1):
            cell = ws.cell(row=1, column=col_idx)
            cell.fill = HEADER_FILL
            cell.font = HEADER_FONT
            ws.column_dimensions[get_column_letter(col_idx)].width = 24
        for row in reader:
            ws.append(row)
    ws.freeze_panes = "A2"
    if ws.max_row >= 1 and ws.max_column >= 1:
        last_col = get_column_letter(ws.max_column)
        ws.auto_filter.ref = f"A1:{last_col}{ws.max_row}"


def export_excel(
    out_path: Path,
    root: Path | None = None,
) -> dict[str, int]:
    """Produce the rep-facing workbook. Returns counts per sheet."""
    practices = load_practices(root)
    wb = Workbook()
    # Delete the default sheet; we add our own in a controlled order.
    default = wb.active
    wb.remove(default)

    counts: dict[str, int] = {}

    # All practices
    ws = wb.create_sheet("All practices")
    _write_practice_sheet(ws, practices)
    counts["All practices"] = len(practices)

    # Per-cluster tabs (geographic only — cross-cutting is not a cluster)
    for cluster in GEOGRAPHIC_CLUSTERS:
        rows = [p for p in practices if p.get("cluster") == cluster]
        ws = wb.create_sheet(cluster)
        _write_practice_sheet(ws, rows)
        counts[cluster] = len(rows)

    # Cross-cutting practices (label, not a cluster) — one tab
    xc = [p for p in practices if p.get("cross_cutting_system")]
    ws = wb.create_sheet("cross_cutting")
    _write_practice_sheet(ws, xc)
    counts["cross_cutting"] = len(xc)

    # All providers (raw registry)
    ws = wb.create_sheet("All providers")
    _write_providers_sheet(ws, (data_dir(root) / "providers_summary.csv"))
    counts["All providers"] = ws.max_row - 1 if ws.max_row else 0

    out_path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(out_path)
    return counts
