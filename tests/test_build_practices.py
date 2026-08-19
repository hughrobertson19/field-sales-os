"""End-to-end build-practices from a fake summary CSV."""

from __future__ import annotations

from pathlib import Path

from field_os.build import build_practices
from field_os.state import load_practices


def test_build_from_fixture(tmp_repo: Path, fake_summary_csv: Path):
    stats = build_practices(root=tmp_repo)
    assert stats["total"] == 6
    assert stats["inserted"] == 6
    assert stats["updated"] == 0

    practices = load_practices(tmp_repo)
    assert len(practices) == 6

    # Cluster assignment — synthetic zips map to sanitized cluster names.
    by_name = {p["name"]: p for p in practices}
    assert by_name["North Health Urology Northgate"]["cluster"] == "metro_north"
    assert by_name["Bayview Urology"]["cluster"] == "metro_north"
    assert by_name["Cedar Falls Urology Associates"]["cluster"] == "rural_corridor"
    assert by_name["Eastside Group Urology Lakebridge"]["cluster"] == "suburb_east"
    assert by_name["Regional One Urology Riverdale"]["cluster"] == "suburb_west"
    assert by_name["Greenfield Urology Group"]["cluster"] == "expansion_zone"
    assert by_name["Greenfield Urology Group"]["is_transfer_zip"] is True

    # Cross-cutting systems picked up via substring match.
    assert by_name["North Health Urology Northgate"]["cross_cutting_system"] == "North Health"
    assert by_name["Eastside Group Urology Lakebridge"]["cross_cutting_system"] == "Eastside Group"
    assert by_name["Regional One Urology Riverdale"]["cross_cutting_system"] == "Regional One"
    assert by_name["Bayview Urology"]["cross_cutting_system"] is None

    # Tier assignment — North Health has 8 docs + metro_north + rad onc → A.
    assert by_name["North Health Urology Northgate"]["tier"] == "A"
    assert by_name["North Health Urology Northgate"]["tiering_method"] == "PLAN_B"


def test_build_is_idempotent_on_practice_id(tmp_repo: Path, fake_summary_csv: Path):
    build_practices(root=tmp_repo)
    before = {p["name"]: p["practice_id"] for p in load_practices(tmp_repo)}
    stats = build_practices(root=tmp_repo)
    after = {p["name"]: p["practice_id"] for p in load_practices(tmp_repo)}
    assert before == after
    assert stats["inserted"] == 0
    assert stats["updated"] == 6


def test_build_preserves_human_edits(tmp_repo: Path, fake_summary_csv: Path):
    build_practices(root=tmp_repo)
    practices = load_practices(tmp_repo)
    target = next(p for p in practices if p["name"] == "Bayview Urology")
    target["notes"] = "Flagship account"
    target["competitor_state"] = "competitor_a_dom"
    target["manual_priority"] = True
    target["last_visit_date"] = "2026-04-01"
    # Save back
    from field_os.state import save_practices
    save_practices(practices, root=tmp_repo)

    build_practices(root=tmp_repo)
    after = {p["name"]: p for p in load_practices(tmp_repo)}["Bayview Urology"]
    assert after["notes"] == "Flagship account"
    assert after["competitor_state"] == "competitor_a_dom"
    assert after["manual_priority"] is True
    assert after["last_visit_date"] == "2026-04-01"
    # manual_priority bumps score so tier might change; that's the point.
    assert after["tier"] in {"A", "B"}


def test_build_rejects_missing_summary(tmp_repo: Path):
    import pytest

    with pytest.raises(FileNotFoundError):
        build_practices(root=tmp_repo)


def _write_unknown_summary(path: Path) -> None:
    """A summary CSV where the registry sent practice_name='UNKNOWN'
    (Individual-type record with no organization name)."""
    import csv as _csv
    fn = [
        "practice_name", "address_1", "city", "state", "postal_code", "phone",
        "urologist_count", "rad_onc_count", "total_providers",
        "urologist_names", "rad_onc_names",
    ]
    with path.open("w", newline="") as f:
        w = _csv.DictWriter(f, fieldnames=fn)
        w.writeheader()
        w.writerow({
            "practice_name": "UNKNOWN",
            "address_1": "100 Main St",
            "city": "Northgate", "state": "DM", "postal_code": "10001",
            "phone": "555-555-0001",
            "urologist_count": 4, "rad_onc_count": 0, "total_providers": 4,
            "urologist_names": "Doc, MD",
            "rad_onc_names": "",
        })


def test_unknown_records_do_not_duplicate_on_rebuild(tmp_repo: Path):
    """Regression: pre-fix, records with registry name='UNKNOWN' got
    resolved to 'UNKNOWN - <CITY>' and stored under that name, so the
    next rebuild couldn't match them and inserted duplicates."""
    summary = tmp_repo / "data" / "providers_summary.csv"
    _write_unknown_summary(summary)

    s1 = build_practices(root=tmp_repo)
    assert s1["total"] == 1 and s1["inserted"] == 1

    s2 = build_practices(root=tmp_repo)
    assert s2["total"] == 1, "rebuild duplicated an UNKNOWN-named record"
    assert s2["inserted"] == 0
    assert s2["updated"] == 1


def test_manual_label_applies_on_rebuild_after_id_capture(tmp_repo: Path):
    """End-to-end: build → label-by-id → rebuild must surface the manual
    label as the practice's name. Pre-fix this failed because the rebuild
    keyed existing records by their resolved name, so the label-bearing
    practice_id was preserved as a stale duplicate while a fresh record
    came through under a new id."""
    import yaml as _yaml

    summary = tmp_repo / "data" / "providers_summary.csv"
    _write_unknown_summary(summary)

    build_practices(root=tmp_repo)
    practices = load_practices(tmp_repo)
    assert len(practices) == 1
    pid = practices[0]["practice_id"]
    assert practices[0]["name"].startswith("UNKNOWN - ")

    manual_yaml = tmp_repo / "data" / "manual_labels.yaml"
    manual_yaml.write_text(_yaml.safe_dump({
        "labels": {pid: {"name": "Northstar Medical Center - Urology",
                         "system": "Northstar Medical"}}
    }))

    build_practices(root=tmp_repo)
    after = load_practices(tmp_repo)
    assert len(after) == 1
    assert after[0]["practice_id"] == pid
    assert after[0]["name"] == "Northstar Medical Center - Urology"
    assert after[0]["cross_cutting_system"] == "Northstar Medical"


def test_legacy_records_without_raw_nppes_name_match_on_rebuild(tmp_repo: Path):
    """A practices.json written by the pre-fix build won't have a
    raw_nppes_name field. The migration inference (UNKNOWN- prefix → raw
    'UNKNOWN') must let those records match new rows on the next rebuild."""
    from field_os.state import save_practices

    summary = tmp_repo / "data" / "providers_summary.csv"
    _write_unknown_summary(summary)

    # Hand-write a legacy record (no raw_nppes_name) that should match the
    # CSV row above.
    legacy = {
        "practice_id": "legacy-id-001",
        "name": "UNKNOWN - NORTHGATE",
        "address_line1": "100 Main St",
        "city": "Northgate", "state": "DM", "zip": "10001",
        "cluster": "metro_north", "is_transfer_zip": False,
        "tier": "B", "tier_rationale": "", "tiering_method": "PLAN_B",
        "physician_count": 4, "has_rad_onc": False,
        "competitor_state": "unknown",
        "last_visit_date": None, "next_committed_visit": None,
        "notes": "", "data_vintage": "2026-04-18",
        "manual_priority": False, "cross_cutting_system": None,
        "phone": "", "urologist_names": [], "rad_onc_names": [],
    }
    save_practices([legacy], root=tmp_repo)

    stats = build_practices(root=tmp_repo)
    assert stats["total"] == 1, "legacy record duplicated instead of matching"
    assert stats["updated"] == 1
    after = load_practices(tmp_repo)
    assert after[0]["practice_id"] == "legacy-id-001"
