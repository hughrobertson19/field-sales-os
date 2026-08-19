"""Zip → cluster assignment.

Six geographic clusters plus one cross-cutting label:

    metro_north      — dense-urban accounts in the northern primary market
    metro_south      — dense-urban accounts in the southern primary market
    suburb_east      — suburban ring, east side
    suburb_west      — suburban ring, west side
    rural_corridor   — rural feeder zips covered alongside the metro loop
    expansion_zone   — newly-acquired territory, never worked
                       (treat as discovery — see discovery.py)
    cross_cutting    — label applied to multi-cluster health systems or
                       multi-location specialty groups. NOT a geographic
                       bucket — Practice records may sit in any cluster
                       and still carry a cross_cutting_system string.

Zip-prefix rules only apply when territory_change is FALSE. If TRUE, the
zip is part of a recent transfer and belongs to expansion_zone regardless
of prefix.
"""

from __future__ import annotations

CLUSTERS = (
    "metro_north",
    "metro_south",
    "suburb_east",
    "suburb_west",
    "rural_corridor",
    "expansion_zone",
    "cross_cutting",
)

# Geographic clusters, in the order plan-week accepts them as input.
GEOGRAPHIC_CLUSTERS = tuple(c for c in CLUSTERS if c != "cross_cutting")


def assign_cluster(postal_code: str, territory_change: bool) -> str:
    """Return the cluster for a 5-digit zip + its transfer flag.

    Transfer zips always land in expansion_zone. Everything else resolves
    by zip prefix.
    """
    zip5 = (postal_code or "").strip()[:5]
    if len(zip5) != 5 or not zip5.isdigit():
        raise ValueError(f"expected 5-digit numeric zip, got {postal_code!r}")

    if territory_change:
        return "expansion_zone"

    p3 = zip5[:3]

    # metro_north: 100-104
    if p3 in {"100", "101", "102", "103", "104"}:
        return "metro_north"

    # metro_south: 105-109
    if p3 in {"105", "106", "107", "108", "109"}:
        return "metro_south"

    # suburb_east: 200-204
    if p3 in {"200", "201", "202", "203", "204"}:
        return "suburb_east"

    # suburb_west: 300-304
    if p3 in {"300", "301", "302", "303", "304"}:
        return "suburb_west"

    # rural_corridor: 400-404
    if p3 in {"400", "401", "402", "403", "404"}:
        return "rural_corridor"

    raise ValueError(
        f"no cluster rule for zip {zip5!r} (territory_change={territory_change}); "
        "update clusters.py if territory changed"
    )
