"""Excel export — basic structure + sort invariants."""

from __future__ import annotations

from pathlib import Path

from openpyxl import load_workbook

from field_os.build import build_practices
from field_os.excel_export import export_excel


def test_export_creates_expected_sheets(tmp_repo: Path, fake_summary_csv: Path):
    build_practices(root=tmp_repo)
    out = tmp_repo / "plans" / "practices.xlsx"
    counts = export_excel(out, root=tmp_repo)
    assert out.exists()

    wb = load_workbook(out)
    names = wb.sheetnames
    assert "All practices" in names
    assert "metro_north" in names
    assert "metro_south" in names
    assert "suburb_east" in names
    assert "suburb_west" in names
    assert "rural_corridor" in names
    assert "expansion_zone" in names
    assert "cross_cutting" in names
    assert "All providers" in names

    # Counts line up with the fixture (6 synthetic practices).
    assert counts["All practices"] == 6
    assert counts["metro_north"] == 2
    assert counts["suburb_east"] == 1
    assert counts["suburb_west"] == 1
    assert counts["rural_corridor"] == 1
    assert counts["expansion_zone"] == 1
    assert counts["cross_cutting"] >= 1  # North Health + Eastside Group + Regional One


def test_practice_sheet_sorts_tier_a_first(tmp_repo: Path, fake_summary_csv: Path):
    build_practices(root=tmp_repo)
    out = tmp_repo / "plans" / "practices.xlsx"
    export_excel(out, root=tmp_repo)
    wb = load_workbook(out)
    ws = wb["All practices"]
    headers = [c.value for c in ws[1]]
    tier_col = headers.index("tier") + 1
    tiers = [ws.cell(row=r, column=tier_col).value for r in range(2, ws.max_row + 1)]
    order_val = {"A": 0, "B": 1, "C": 2, "D": 3}
    ordered = [order_val.get(t, 9) for t in tiers]
    assert ordered == sorted(ordered), f"expected tier-sorted, got {tiers}"


def test_freeze_and_autofilter_applied(tmp_repo: Path, fake_summary_csv: Path):
    build_practices(root=tmp_repo)
    out = tmp_repo / "plans" / "practices.xlsx"
    export_excel(out, root=tmp_repo)
    wb = load_workbook(out)
    ws = wb["All practices"]
    assert ws.freeze_panes == "A2"
    assert ws.auto_filter.ref is not None
