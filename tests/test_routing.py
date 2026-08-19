"""Routing + discovery produce deduped, tier-sorted output."""

from __future__ import annotations

from datetime import date
from pathlib import Path

from field_os.build import build_practices
from field_os.discovery import plan_discovery, render_discovery_markdown
from field_os.routing import plan_week, render_week_markdown


def test_plan_week_no_duplicates(tmp_repo: Path, fake_summary_csv: Path):
    build_practices(root=tmp_repo)
    wp = plan_week("metro_north", date(2026, 4, 20), root=tmp_repo)
    ids = [v["practice_id"] for day in wp.days for v in day["visits"]]
    assert len(ids) == len(set(ids)), "duplicate practice scheduled twice"


def test_plan_week_rad_onc_warning(tmp_repo: Path, fake_summary_csv: Path):
    build_practices(root=tmp_repo)
    # metro_north fixture has 1 rad-onc-capable practice — 5 days can't
    # all carry one.
    wp = plan_week("metro_north", date(2026, 4, 20), root=tmp_repo)
    assert any("rad-onc" in w.lower() or "rad onc" in w.lower() for w in wp.warnings)


def test_plan_week_renders_markdown(tmp_repo: Path, fake_summary_csv: Path):
    build_practices(root=tmp_repo)
    wp = plan_week("metro_north", date(2026, 4, 20), root=tmp_repo)
    md = render_week_markdown(wp)
    assert "Week of 2026-04-20" in md
    assert "metro_north" in md


def test_discovery_hits_all_transfer_practices(tmp_repo: Path, fake_summary_csv: Path):
    build_practices(root=tmp_repo)
    plan = plan_discovery(date(2026, 4, 20), root=tmp_repo)
    # Fixture has 1 transfer-zip practice (Greenfield).
    assert plan.total_practices == 1
    scheduled = [
        p["practice_id"]
        for wk in plan.weeks
        for day in wk["days"]
        for p in day["practices"]
    ]
    assert len(scheduled) == 1
    assert plan.unrouted_practices == []


def test_discovery_renders_rubric(tmp_repo: Path, fake_summary_csv: Path):
    build_practices(root=tmp_repo)
    plan = plan_discovery(date(2026, 4, 20), root=tmp_repo)
    md = render_discovery_markdown(plan)
    assert "Classification rubric" in md
    assert "Week 1" in md
    assert "unit-of-work volume" in md.lower()
