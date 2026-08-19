"""Practice record schema + tiering.

Tiering is provider-count-based (Plan B). A volume-weighted variant
(Plan A) is left as a TODO for when category-volume data is available.

The schema here is the authoritative shape of state/practices.json.
Every record is a plain dict so a human can open the file in a text
editor and read it.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import date
from typing import Any

# Known multi-cluster systems. Best-effort match against
# organization_name / practice_name from the provider registry — do not
# over-engineer. Grow this list as the rep's CRM and field intel surface
# new multi-location groups.
CROSS_CUTTING_SYSTEMS: tuple[tuple[str, tuple[str, ...]], ...] = (
    # Display name, list of case-insensitive substrings
    ("North Health",       ("north health", "northhealth")),
    ("Eastside Group",     ("eastside group", "east side medical")),
    ("Regional One",       ("regional one",)),
    ("Acme Specialty",     ("acme specialty",)),
    ("Metro Care Network", ("metro care",)),
)


def new_practice_id() -> str:
    return str(uuid.uuid4())


def infer_cross_cutting_system(practice_name: str, organization_name: str = "") -> str | None:
    """Best-effort match of practice to a multi-cluster system.

    Returns display name or None. Only substring matching on the names we
    know about today. Do not add heuristics; this is intentionally thin.
    """
    blob = f"{practice_name or ''} {organization_name or ''}".lower()
    for display, needles in CROSS_CUTTING_SYSTEMS:
        for n in needles:
            if n in blob:
                return display
    return None


def score_practice(
    *,
    physician_count: int,
    cluster: str,
    has_rad_onc: bool,
    manual_priority: bool,
) -> int:
    """Plan B tier score.

    base = min(physician_count, 10) * 10
    +30 if cluster in (metro_north, metro_south)
    +20 if has_rad_onc
    +50 if manual_priority
    """
    score = min(max(physician_count, 0), 10) * 10
    if cluster in {"metro_north", "metro_south"}:
        score += 30
    if has_rad_onc:
        score += 20
    if manual_priority:
        score += 50
    return score


def tier_from_score(score: int) -> str:
    if score >= 80:
        return "A"
    if score >= 40:
        return "B"
    if score >= 10:
        return "C"
    return "D"


def build_rationale(
    *,
    score: int,
    tier: str,
    physician_count: int,
    cluster: str,
    has_rad_onc: bool,
    manual_priority: bool,
) -> str:
    parts = [f"{physician_count} provider(s)"]
    if cluster in {"metro_north", "metro_south"}:
        parts.append(f"high-density cluster ({cluster})")
    if has_rad_onc:
        parts.append("has rad onc")
    if manual_priority:
        parts.append("manual priority")
    return (
        f"Tier {tier} (score {score}, Plan B registry-only): " + ", ".join(parts) + "."
    )


@dataclass
class Practice:
    """Practice record. One per distinct practice location."""

    practice_id: str
    name: str
    address_line1: str
    city: str
    state: str
    zip: str
    cluster: str
    is_transfer_zip: bool
    tier: str | None
    tier_rationale: str
    tiering_method: str  # "PLAN_A" or "PLAN_B"
    physician_count: int
    has_rad_onc: bool
    competitor_state: str  # competitor_a_dom | competitor_b_dom | mixed | native | unknown
    last_visit_date: str | None
    next_committed_visit: str | None
    notes: str
    data_vintage: str  # ISO date
    manual_priority: bool
    cross_cutting_system: str | None
    # Auxiliary fields not in the spec but needed for briefs / routing:
    phone: str = ""
    urologist_names: list[str] = field(default_factory=list)
    rad_onc_names: list[str] = field(default_factory=list)
    # Raw registry practice_name preserved so rebuilds can match
    # existing records by it instead of by `name` (which gets rewritten
    # by manual / known-practice labels and so drifts from what the
    # registry sends).
    raw_nppes_name: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "practice_id": self.practice_id,
            "name": self.name,
            "address_line1": self.address_line1,
            "city": self.city,
            "state": self.state,
            "zip": self.zip,
            "cluster": self.cluster,
            "is_transfer_zip": self.is_transfer_zip,
            "tier": self.tier,
            "tier_rationale": self.tier_rationale,
            "tiering_method": self.tiering_method,
            "physician_count": self.physician_count,
            "has_rad_onc": self.has_rad_onc,
            "competitor_state": self.competitor_state,
            "last_visit_date": self.last_visit_date,
            "next_committed_visit": self.next_committed_visit,
            "notes": self.notes,
            "data_vintage": self.data_vintage,
            "manual_priority": self.manual_priority,
            "cross_cutting_system": self.cross_cutting_system,
            "phone": self.phone,
            "urologist_names": list(self.urologist_names),
            "rad_onc_names": list(self.rad_onc_names),
            "raw_nppes_name": self.raw_nppes_name,
        }

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "Practice":
        return cls(
            practice_id=d["practice_id"],
            name=d["name"],
            address_line1=d.get("address_line1", ""),
            city=d.get("city", ""),
            state=d.get("state", ""),
            zip=d.get("zip", ""),
            cluster=d["cluster"],
            is_transfer_zip=bool(d.get("is_transfer_zip", False)),
            tier=d.get("tier"),
            tier_rationale=d.get("tier_rationale", ""),
            tiering_method=d.get("tiering_method", "PLAN_B"),
            physician_count=int(d.get("physician_count", 0)),
            has_rad_onc=bool(d.get("has_rad_onc", False)),
            competitor_state=d.get("competitor_state", "unknown"),
            last_visit_date=d.get("last_visit_date"),
            next_committed_visit=d.get("next_committed_visit"),
            notes=d.get("notes", ""),
            data_vintage=d.get("data_vintage", date.today().isoformat()),
            manual_priority=bool(d.get("manual_priority", False)),
            cross_cutting_system=d.get("cross_cutting_system"),
            phone=d.get("phone", ""),
            urologist_names=list(d.get("urologist_names", [])),
            rad_onc_names=list(d.get("rad_onc_names", [])),
            raw_nppes_name=d.get("raw_nppes_name", ""),
        )


def tier_and_rationale(p: Practice) -> tuple[str, str]:
    score = score_practice(
        physician_count=p.physician_count,
        cluster=p.cluster,
        has_rad_onc=p.has_rad_onc,
        manual_priority=p.manual_priority,
    )
    tier = tier_from_score(score)
    rationale = build_rationale(
        score=score,
        tier=tier,
        physician_count=p.physician_count,
        cluster=p.cluster,
        has_rad_onc=p.has_rad_onc,
        manual_priority=p.manual_priority,
    )
    return tier, rationale
