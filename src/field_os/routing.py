"""Cluster week planner.

Produces a Mon-Fri route for one cluster: tier-A first, then tier-B; one
rad-onc-capable practice scheduled per day if the cluster has enough.
Output is Markdown, printable on one side of letter paper.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from .state import load_practices

DAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday")
VISITS_PER_DAY = 6
TIER_ORDER = {"A": 0, "B": 1, "C": 2, "D": 3, None: 4}


@dataclass
class WeekPlan:
    cluster: str
    start_date: date
    days: list[dict[str, Any]]  # each: date, day_name, visits list, rad_onc
    warnings: list[str]


def _eligible(practices: list[dict], cluster: str) -> list[dict]:
    return [p for p in practices if p.get("cluster") == cluster]


def _sort_for_week(ps: list[dict]) -> list[dict]:
    return sorted(
        ps,
        key=lambda p: (
            TIER_ORDER.get(p.get("tier"), 4),
            -int(p.get("physician_count") or 0),
            p.get("zip", ""),
            p.get("name", ""),
        ),
    )


def plan_week(cluster: str, start_date: date, root: Path | None = None) -> WeekPlan:
    practices = load_practices(root)
    pool = [
        p for p in _eligible(practices, cluster)
        if p.get("tier") in {"A", "B"}
    ]
    pool = _sort_for_week(pool)

    rad_onc_pool = [p for p in pool if p.get("has_rad_onc")]
    non_rad_onc_pool = [p for p in pool if not p.get("has_rad_onc")]

    warnings: list[str] = []
    if cluster == "expansion_zone":
        warnings.append(
            "Expansion-zone accounts are in discovery. Use `field-os "
            "discovery` instead of plan-week until the discovery burst is "
            "complete."
        )
    if len(rad_onc_pool) < len(DAYS):
        warnings.append(
            f"Only {len(rad_onc_pool)} rad-onc-capable tier A/B practices "
            f"in {cluster}; cannot schedule one per day. Expect gaps — see "
            "`field-os stats --rad-onc` for cluster coverage."
        )

    days: list[dict[str, Any]] = []
    used_ids: set[str] = set()

    for i, day_name in enumerate(DAYS):
        day_date = start_date + timedelta(days=i)
        rad_onc_pick: dict | None = None
        for candidate in rad_onc_pool:
            if candidate["practice_id"] in used_ids:
                continue
            rad_onc_pick = candidate
            used_ids.add(candidate["practice_id"])
            break

        visits: list[dict] = []
        if rad_onc_pick is not None:
            visits.append(rad_onc_pick)

        for candidate in non_rad_onc_pool:
            if len(visits) >= VISITS_PER_DAY:
                break
            if candidate["practice_id"] in used_ids:
                continue
            visits.append(candidate)
            used_ids.add(candidate["practice_id"])

        # Top up with leftover rad onc capable if we didn't hit the day cap
        if len(visits) < VISITS_PER_DAY:
            for candidate in rad_onc_pool:
                if len(visits) >= VISITS_PER_DAY:
                    break
                if candidate["practice_id"] in used_ids:
                    continue
                visits.append(candidate)
                used_ids.add(candidate["practice_id"])

        days.append({
            "date": day_date.isoformat(),
            "day_name": day_name,
            "rad_onc_practice": rad_onc_pick,
            "visits": visits,
        })

    return WeekPlan(cluster=cluster, start_date=start_date, days=days, warnings=warnings)


def render_week_markdown(plan: WeekPlan) -> str:
    lines: list[str] = []
    lines.append(f"# Week of {plan.start_date.isoformat()} — {plan.cluster}")
    lines.append("")
    if plan.warnings:
        lines.append("## Warnings")
        for w in plan.warnings:
            lines.append(f"- {w}")
        lines.append("")
    lines.append("## Tier-A priority list for the week")
    tier_a = [
        v for d in plan.days for v in d["visits"] if v.get("tier") == "A"
    ]
    if not tier_a:
        lines.append("- (none assigned this week)")
    for v in tier_a:
        lines.append(
            f"- {v['name']} — {v['city']}, {v['state']} {v['zip']} "
            f"({v['physician_count']} providers"
            + (", rad onc" if v.get("has_rad_onc") else "")
            + ")"
        )
    lines.append("")

    for day in plan.days:
        lines.append(f"## {day['day_name']} {day['date']}")
        if day["rad_onc_practice"]:
            ro = day["rad_onc_practice"]
            lines.append(f"- **Rad onc stop:** {ro['name']} ({ro['city']})")
        else:
            lines.append("- **Rad onc stop:** — (no rad-onc-capable practice available)")
        lines.append("")
        if not day["visits"]:
            lines.append("- (empty)")
            lines.append("")
            continue
        for i, v in enumerate(day["visits"], 1):
            xc = v.get("cross_cutting_system")
            xc_note = f" [{xc}]" if xc else ""
            lines.append(
                f"{i}. **{v['name']}**{xc_note} — Tier {v.get('tier') or '—'} — "
                f"{v['address_line1']}, {v['city']}, {v['state']} {v['zip']}"
            )
            if v.get("phone"):
                lines.append(f"   - phone: {v['phone']}")
            last = v.get("last_visit_date") or "—"
            source = "" if v.get("last_visit_date") else " (source: pending CRM export)"
            lines.append(f"   - last visit: {last}{source}")
            lines.append(f"   - brief: `field-os brief {v['practice_id']}`")
        lines.append("")

    lines.append("---")
    lines.append("")
    lines.append("*Generated by field-os. Print, carry, mark up. Digitize the "
                 "daily capture card at EOD.*")
    return "\n".join(lines) + "\n"
