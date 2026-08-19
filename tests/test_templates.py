"""Templates render without errors given minimal fixtures."""

from __future__ import annotations

from datetime import date
from pathlib import Path

from field_os.briefs import (
    render_brief,
    render_daily_card,
    render_promise_log,
    visits_for_date,
)
from field_os.build import build_practices
from field_os.state import load_practices, save_practices, save_json


def test_brief_renders(tmp_repo: Path, fake_summary_csv: Path):
    build_practices(root=tmp_repo)
    practices = load_practices(tmp_repo)
    target = next(p for p in practices if p["name"] == "Bayview Urology")
    md = render_brief(target["practice_id"], root=tmp_repo)
    assert target["name"] in md
    # No competitor frame on unknown competitor state.
    assert "Complementary, not competitive" not in md
    # Pending CRM note shows up when last_visit_date is null.
    assert "pending CRM export" in md


def test_brief_adds_complementary_frame_on_competitor_dom(tmp_repo: Path, fake_summary_csv: Path):
    build_practices(root=tmp_repo)
    practices = load_practices(tmp_repo)
    for p in practices:
        if p["name"] == "North Health Urology Northgate":
            p["competitor_state"] = "competitor_a_dom"
    save_practices(practices, root=tmp_repo)

    target = next(p for p in practices if p["name"] == "North Health Urology Northgate")
    md = render_brief(target["practice_id"], root=tmp_repo)
    # Verbatim frame from briefs.COMPLEMENTARY_FRAME.
    assert (
        "Position our product alongside the incumbent — different decisions "
        "at different timepoints. Complementary, not competitive."
    ) in md


def test_daily_card_renders_blank(tmp_repo: Path, fake_summary_csv: Path):
    build_practices(root=tmp_repo)
    d = date(2026, 4, 20)
    visits = visits_for_date(d, root=tmp_repo)
    md = render_daily_card(d, visits, root=tmp_repo)
    assert "Daily capture card" in md
    assert "2026-04-20" in md


def test_promise_log_empty_is_ok(tmp_repo: Path):
    save_json(tmp_repo / "state" / "promises.json", [])
    md = render_promise_log(root=tmp_repo)
    assert "Promise log" in md
    assert "(no open promises)" in md


def test_promise_log_with_entries(tmp_repo: Path):
    save_json(
        tmp_repo / "state" / "promises.json",
        [
            {
                "promise_id": "p1",
                "practice_id": "pr1",
                "practice_name": "Test Practice",
                "description": "Deliver prior auth cheatsheet",
                "due_date": "2026-04-22",
                "status": "open",
            },
            {
                "promise_id": "p2",
                "practice_id": "pr2",
                "practice_name": "Other Practice",
                "description": "Bring sample report",
                "due_date": "2026-04-15",
                "status": "kept",
            },
        ],
    )
    md = render_promise_log(root=tmp_repo)
    assert "Deliver prior auth cheatsheet" in md
    assert "Bring sample report" in md
