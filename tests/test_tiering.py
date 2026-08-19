"""Plan B tiering is deterministic and monotonic."""

from __future__ import annotations

from field_os.practices import (
    Practice,
    score_practice,
    tier_and_rationale,
    tier_from_score,
)


def _practice(**kwargs) -> Practice:
    defaults = dict(
        practice_id="fixed-id",
        name="Test Practice",
        address_line1="1 Test St",
        city="Northgate",
        state="DM",
        zip="10001",
        cluster="metro_north",
        is_transfer_zip=False,
        tier=None,
        tier_rationale="",
        tiering_method="PLAN_B",
        physician_count=1,
        has_rad_onc=False,
        competitor_state="unknown",
        last_visit_date=None,
        next_committed_visit=None,
        notes="",
        data_vintage="2026-04-18",
        manual_priority=False,
        cross_cutting_system=None,
    )
    defaults.update(kwargs)
    return Practice(**defaults)


def test_score_components_add_up():
    # 5 docs * 10 = 50, +30 metro_north, +20 rad onc = 100
    assert score_practice(
        physician_count=5, cluster="metro_north",
        has_rad_onc=True, manual_priority=False,
    ) == 100
    # Cap at 10 physicians; non-metro cluster contributes no bonus.
    assert score_practice(
        physician_count=25, cluster="rural_corridor",
        has_rad_onc=False, manual_priority=False,
    ) == 100
    # Manual priority adds 50 on top.
    assert score_practice(
        physician_count=1, cluster="rural_corridor",
        has_rad_onc=False, manual_priority=True,
    ) == 60


def test_tier_thresholds():
    assert tier_from_score(100) == "A"
    assert tier_from_score(80) == "A"
    assert tier_from_score(79) == "B"
    assert tier_from_score(40) == "B"
    assert tier_from_score(39) == "C"
    assert tier_from_score(10) == "C"
    assert tier_from_score(9) == "D"
    assert tier_from_score(0) == "D"


def test_tiering_is_deterministic():
    p1 = _practice(physician_count=3, cluster="metro_north", has_rad_onc=True)
    p2 = _practice(physician_count=3, cluster="metro_north", has_rad_onc=True)
    assert tier_and_rationale(p1) == tier_and_rationale(p2)


def test_rationale_mentions_key_factors():
    tier, rationale = tier_and_rationale(
        _practice(
            physician_count=4, cluster="metro_north",
            has_rad_onc=True, manual_priority=True,
        )
    )
    assert tier == "A"
    assert "4 provider(s)" in rationale
    assert "metro_north" in rationale
    assert "rad onc" in rationale
    assert "manual priority" in rationale
