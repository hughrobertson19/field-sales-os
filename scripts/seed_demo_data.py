#!/usr/bin/env python3
"""Generate synthetic demo state so the build pipeline runs end-to-end.

Writes:
  - data/territory_zips.csv     — synthetic territory zip list
  - data/sf_providers.csv       — synthetic CRM provider-volume export
  - state/practices.json        — 50 synthetic practices across 6 clusters
  - state/version.json          — vintage stamp for the bundle

Re-run any time — overwrites all four files. Nothing in this script
talks to a network. The data is fake but plausible enough that the
webapp renders meaningful filters, charts, and details.
"""

from __future__ import annotations

import csv
import json
import random
import uuid
from datetime import date
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
DATA = REPO_ROOT / "data"
STATE = REPO_ROOT / "state"

# Deterministic seed so reviewers see the same sample data.
random.seed(20260101)

# Cluster zip prefixes mirror src/field_os/clusters.py.
CLUSTER_PREFIXES = {
    "metro_north":    ["100", "101", "102"],
    "metro_south":    ["105", "106"],
    "suburb_east":    ["200", "201"],
    "suburb_west":    ["300", "301"],
    "rural_corridor": ["400", "401"],
    "expansion_zone": ["900", "901"],  # transfer zips
}
CLUSTER_CITIES = {
    "metro_north":    ["Northgate", "Bayview", "Harbor Hills"],
    "metro_south":    ["Southtown", "Riverbank", "Old Town"],
    "suburb_east":    ["Eastfield", "Lakebridge", "Fern Park"],
    "suburb_west":    ["Westport", "Riverdale", "Pineview"],
    "rural_corridor": ["Maple Grove", "Cedar Falls", "Walnut Hill"],
    "expansion_zone": ["Newhaven", "Greenfield", "Springwood"],
}

# Cross-cutting health-system display names from practices.py — keep them
# aligned so the cross-cutting filter actually fires.
SYSTEMS = ["North Health", "Eastside Group", "Regional One",
           "Acme Specialty", "Metro Care Network", None, None, None]

# Synthetic practice-name generator. Picks a system/locality template so
# the resulting names look like real customer accounts.
PRACTICE_TEMPLATES = [
    "{system} Urology — {city}",
    "{city} Urology Associates",
    "{city} Specialty Care",
    "{city} Medical Group",
    "Northstar Urology — {city}",
    "{city} Cancer Center",
]

# Realistic-sounding fake provider name pools.
FIRST_NAMES = ["James", "Mary", "John", "Patricia", "Robert", "Jennifer",
               "Michael", "Linda", "William", "Elizabeth", "David", "Barbara",
               "Richard", "Susan", "Joseph", "Jessica", "Thomas", "Sarah",
               "Charles", "Karen", "Christopher", "Nancy", "Daniel", "Lisa",
               "Matthew", "Margaret", "Anthony", "Betty", "Mark", "Sandra",
               "Donald", "Ashley", "Steven", "Kimberly", "Paul", "Donna",
               "Andrew", "Emily", "Joshua", "Michelle", "Kenneth", "Dorothy",
               "Kevin", "Carol", "Brian", "Amanda", "George", "Melissa",
               "Edward", "Deborah", "Ronald", "Stephanie", "Timothy"]
LAST_NAMES = ["Smith", "Johnson", "Williams", "Brown", "Jones", "Garcia",
              "Miller", "Davis", "Rodriguez", "Martinez", "Hernandez",
              "Lopez", "Gonzalez", "Wilson", "Anderson", "Thomas", "Taylor",
              "Moore", "Jackson", "Martin", "Lee", "Perez", "Thompson",
              "White", "Harris", "Sanchez", "Clark", "Ramirez", "Lewis",
              "Robinson", "Walker", "Young", "Allen", "King", "Wright",
              "Scott", "Torres", "Nguyen", "Hill", "Flores", "Green",
              "Adams", "Nelson", "Baker", "Hall", "Rivera", "Campbell"]
STREETS = ["Oak", "Maple", "Cedar", "Pine", "Elm", "Birch", "Walnut",
           "Cherry", "Hickory", "Willow", "Park", "Main", "Lake",
           "River", "Forest", "Hill", "Ridge", "Valley", "Meadow"]
SUFFIXES = ["St", "Ave", "Rd", "Blvd", "Way", "Dr", "Ln", "Ct"]


def _random_provider() -> str:
    first = random.choice(FIRST_NAMES).upper()
    last = random.choice(LAST_NAMES).upper()
    cred = random.choice(["MD", "MD", "MD", "DO", "MD, MS"])
    return f"{first} {last}, {cred}"


def _random_address(city: str) -> str:
    n = random.randint(100, 9000)
    street = random.choice(STREETS)
    suffix = random.choice(SUFFIXES)
    return f"{n} {street} {suffix}"


def _random_phone() -> str:
    return f"555-{random.randint(200, 999)}-{random.randint(1000, 9999):04d}"


def _random_zip(prefix: str) -> str:
    return f"{prefix}{random.randint(0, 99):02d}"


def _practice_name(city: str, system: str | None) -> str:
    if system:
        tpl = "{system} Urology — {city}"
        return tpl.format(system=system, city=city)
    tpl = random.choice(PRACTICE_TEMPLATES[1:])  # skip the system-required one
    return tpl.format(city=city)


def _score_to_tier(score: int) -> str:
    if score >= 80:
        return "A"
    if score >= 40:
        return "B"
    if score >= 10:
        return "C"
    return "D"


def generate_practices(n: int = 50) -> list[dict]:
    """Generate ~n practices distributed across the 6 clusters."""
    cluster_weights = [
        ("metro_north", 12),
        ("metro_south", 10),
        ("suburb_east", 8),
        ("suburb_west", 8),
        ("rural_corridor", 6),
        ("expansion_zone", 6),
    ]
    practices: list[dict] = []
    today_iso = date.today().isoformat()

    for cluster, count in cluster_weights:
        for _ in range(count):
            city = random.choice(CLUSTER_CITIES[cluster])
            zip_prefix = random.choice(CLUSTER_PREFIXES[cluster])
            zip_code = _random_zip(zip_prefix)
            system = random.choice(SYSTEMS)
            name = _practice_name(city, system)
            urol_count = random.randint(1, 9)
            rad_onc_count = random.choice([0, 0, 0, 1, 2, 3])
            urol_names = [_random_provider() for _ in range(urol_count)]
            rad_onc_names = [_random_provider() for _ in range(rad_onc_count)]
            phys = urol_count + rad_onc_count

            # Score: same logic as field_os.practices.score_practice.
            base = min(phys, 10) * 10
            cluster_bonus = 30 if cluster in {"metro_north", "metro_south"} else 0
            rad_onc_bonus = 20 if rad_onc_count > 0 else 0
            score = base + cluster_bonus + rad_onc_bonus
            tier = _score_to_tier(score)

            is_transfer = cluster == "expansion_zone"
            practices.append({
                "practice_id": str(uuid.uuid4()),
                "name": name,
                "address_line1": _random_address(city),
                "city": city,
                "state": "DM",
                "zip": zip_code,
                "cluster": cluster,
                "is_transfer_zip": is_transfer,
                "tier": tier,
                "tier_rationale": (
                    f"Tier {tier} (score {score}, Plan B registry-only): "
                    f"{phys} provider(s)"
                    + (f", high-density cluster ({cluster})" if cluster_bonus else "")
                    + (", has rad onc" if rad_onc_bonus else "") + "."
                ),
                "tiering_method": "PLAN_B",
                "physician_count": phys,
                "has_rad_onc": rad_onc_count > 0,
                "competitor_state": random.choice(
                    ["unknown", "unknown", "unknown",
                     "competitor_a_dom", "mixed", "native"]
                ),
                "last_visit_date": None,
                "next_committed_visit": None,
                "notes": "",
                "data_vintage": today_iso,
                "manual_priority": False,
                "cross_cutting_system": system,
                "phone": _random_phone(),
                "urologist_names": urol_names,
                "rad_onc_names": rad_onc_names,
                "raw_nppes_name": name.upper(),
            })

    return practices


def write_territory_csv(practices: list[dict]) -> None:
    """Build a territory CSV from the zips that show up in practices."""
    seen: dict[str, tuple[str, bool]] = {}
    for p in practices:
        seen.setdefault(p["zip"], (p["city"], p["is_transfer_zip"]))

    DATA.mkdir(parents=True, exist_ok=True)
    path = DATA / "territory_zips.csv"
    with path.open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["postal_code", "city", "territory", "territory_change"])
        for zip_, (city, is_transfer) in sorted(seen.items()):
            w.writerow([zip_, city, "Demo Region", "TRUE" if is_transfer else "FALSE"])
    print(f"Wrote {path.relative_to(REPO_ROOT)} ({len(seen)} zips)")


def write_sf_providers_csv(practices: list[dict]) -> None:
    """Synthesize a CRM-style provider export with quarterly volume.

    Pulls a random subset of providers from each practice, assigns
    quarterly volume that drifts over time so QoQ trends are visible.
    Column names are generic ("Vol 2024Q1" etc.) to match build_webapp.py.
    """
    DATA.mkdir(parents=True, exist_ok=True)
    path = DATA / "sf_providers.csv"

    quarter_cols = [
        "Vol 2024Q1", "Vol 2024Q2", "Vol 2024Q3", "Vol 2024Q4",
        "Vol 2025Q1", "Vol 2025Q2", "Vol 2025Q3", "Vol 2025Q4",
        "Vol 2026Q1",
    ]
    fieldnames = [
        "Area", "Territory", "ClinicianName", "Specialty",
        "Primary Account Name", "Target", "CO Flag", "Product CO Flag",
        *quarter_cols,
        "QoQ Incr.", "QoQ Growth %",
        "Avg Qtrly Volume (4 Qtrs)", "CQ Vs Avg. Qtrly",
    ]

    rows: list[dict] = []
    for p in practices:
        # Convert "FIRST LAST, MD" → "Last, First" for the CRM-export style.
        for raw in p["urologist_names"] + p["rad_onc_names"]:
            stem = raw.split(",")[0].strip()
            parts = stem.split()
            if len(parts) < 2:
                continue
            first = parts[0].title()
            last = parts[-1].title()
            clinician = f"{last}, {first}"

            base = random.randint(0, 12)
            quarters = [max(0, base + random.randint(-3, 4)) for _ in quarter_cols]
            prior_4q = quarters[4:8]
            avg = round(sum(prior_4q) / 4, 2) if prior_4q else 0
            cq = quarters[-1]
            qoq_incr = cq - quarters[-2]
            qoq_growth = round(qoq_incr / quarters[-2], 3) if quarters[-2] else 0

            rows.append({
                "Area": "Region 1",
                "Territory": "Demo Territory",
                "ClinicianName": clinician,
                "Specialty": "Urology" if raw in p["urologist_names"] else "Radiation Oncology",
                "Primary Account Name": p["name"],
                "Target": "Yes" if random.random() > 0.4 else "No",
                "CO Flag": random.choice([0, 1]),
                "Product CO Flag": random.choice([0, 1]),
                **{col: vol for col, vol in zip(quarter_cols, quarters)},
                "QoQ Incr.": qoq_incr,
                "QoQ Growth %": qoq_growth,
                "Avg Qtrly Volume (4 Qtrs)": avg,
                "CQ Vs Avg. Qtrly": round(cq - avg, 2),
            })

    with path.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        for row in rows:
            w.writerow(row)
    print(f"Wrote {path.relative_to(REPO_ROOT)} ({len(rows)} clinicians)")


def write_state(practices: list[dict]) -> None:
    STATE.mkdir(parents=True, exist_ok=True)

    practices_path = STATE / "practices.json"
    practices_path.write_text(
        json.dumps(practices, indent=2, sort_keys=True, ensure_ascii=False) + "\n"
    )
    print(f"Wrote {practices_path.relative_to(REPO_ROOT)} ({len(practices)} practices)")

    today_iso = date.today().isoformat()
    version_path = STATE / "version.json"
    version_path.write_text(
        json.dumps({
            "schema_version": 1,
            "last_updated": today_iso,
            "data_vintages": {
                "practices": today_iso,
                "nppes_summary": today_iso,
            },
        }, indent=2, sort_keys=True) + "\n"
    )
    print(f"Wrote {version_path.relative_to(REPO_ROOT)}")

    for fname, default in (("promises.json", []), ("touches.json", [])):
        p = STATE / fname
        if not p.exists():
            p.write_text(json.dumps(default) + "\n")


def main() -> None:
    practices = generate_practices(50)
    write_state(practices)
    write_territory_csv(practices)
    write_sf_providers_csv(practices)
    print("Demo data ready. Run `python scripts/build_webapp.py` next.")


if __name__ == "__main__":
    main()
