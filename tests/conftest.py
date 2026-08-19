"""Shared pytest fixtures for field-os."""

from __future__ import annotations

import csv
from pathlib import Path

import pytest


REPO_ROOT = Path(__file__).resolve().parent.parent


# Synthetic territory zip list. Covers every prefix in field_os.clusters
# and includes a few transfer zips. Kept small so fixtures stay legible.
SYNTHETIC_TERRITORY = [
    # (postal_code, city, territory, territory_change)
    ("10001", "Northgate",     "Demo Region", False),  # metro_north
    ("10002", "Northgate",     "Demo Region", False),
    ("10100", "Bayview",       "Demo Region", False),  # metro_north
    ("10500", "Southtown",     "Demo Region", False),  # metro_south
    ("10600", "Southtown",     "Demo Region", False),
    ("10901", "Harbor",        "Demo Region", False),  # metro_south
    ("20001", "Eastfield",     "Demo Region", False),  # suburb_east
    ("20100", "Eastfield",     "Demo Region", False),
    ("20400", "Lakebridge",    "Demo Region", False),  # suburb_east
    ("30001", "Westport",      "Demo Region", False),  # suburb_west
    ("30200", "Riverdale",     "Demo Region", False),  # suburb_west
    ("30400", "Pineview",      "Demo Region", False),
    ("40001", "Maple Grove",   "Demo Region", False),  # rural_corridor
    ("40300", "Cedar Falls",   "Demo Region", False),  # rural_corridor
    ("90001", "Newhaven",      "Demo Region", True),   # expansion_zone (transfer)
    ("90002", "Newhaven",      "Demo Region", True),
    ("90050", "Greenfield",    "Demo Region", True),
]


@pytest.fixture()
def tmp_repo(tmp_path: Path) -> Path:
    """A throwaway working directory with data/ and state/ wired up.

    Generates a synthetic territory CSV so clusters and build-practices
    have valid input without depending on real territory data.
    """
    (tmp_path / "data").mkdir()
    (tmp_path / "state").mkdir()
    (tmp_path / "plans").mkdir()

    territory_csv = tmp_path / "data" / "territory_zips.csv"
    with territory_csv.open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["postal_code", "city", "territory", "territory_change"])
        for zip_, city, terr, change in SYNTHETIC_TERRITORY:
            w.writerow([zip_, city, terr, "TRUE" if change else "FALSE"])

    # Symlink templates so briefs render against the same Jinja files.
    (tmp_path / "templates").symlink_to(REPO_ROOT / "templates")
    (tmp_path / "pyproject.toml").write_text("# sentinel for repo-root detection\n")
    return tmp_path


@pytest.fixture()
def fake_summary_csv(tmp_repo: Path) -> Path:
    """A small fake providers_summary.csv covering multiple clusters."""
    path = tmp_repo / "data" / "providers_summary.csv"
    rows = [
        # Each row maps to a synthetic zip in SYNTHETIC_TERRITORY above.
        {
            "practice_name": "North Health Urology Northgate",
            "address_1": "100 Oak Ave",
            "city": "Northgate", "state": "DM", "postal_code": "10001",
            "phone": "555-555-0100",
            "urologist_count": 6, "rad_onc_count": 2, "total_providers": 8,
            "urologist_names": "A. Smith, MD | B. Jones, MD | C. Patel, MD | D. Lee, MD | E. Kim, MD | F. Nguyen, MD",
            "rad_onc_names": "G. Rao, MD | H. Park, MD",
        },
        {
            "practice_name": "Bayview Urology",
            "address_1": "123 Main St",
            "city": "Bayview", "state": "DM", "postal_code": "10100",
            "phone": "555-555-0101",
            "urologist_count": 3, "rad_onc_count": 0, "total_providers": 3,
            "urologist_names": "I. Wu, MD | J. Gomez, MD | K. Ortiz, MD",
            "rad_onc_names": "",
        },
        {
            "practice_name": "Cedar Falls Urology Associates",
            "address_1": "500 Elm St",
            "city": "Cedar Falls", "state": "DM", "postal_code": "40300",
            "phone": "555-555-0102",
            "urologist_count": 2, "rad_onc_count": 0, "total_providers": 2,
            "urologist_names": "L. Stone, MD | M. Reyes, MD",
            "rad_onc_names": "",
        },
        {
            "practice_name": "Eastside Group Urology Lakebridge",
            "address_1": "100 Lakeshore Dr",
            "city": "Lakebridge", "state": "DM", "postal_code": "20400",
            "phone": "555-555-0103",
            "urologist_count": 4, "rad_onc_count": 1, "total_providers": 5,
            "urologist_names": "N. Barnes, MD | O. Chen, MD | P. Diaz, MD | Q. Evans, MD",
            "rad_onc_names": "R. Khan, MD",
        },
        {
            "practice_name": "Regional One Urology Riverdale",
            "address_1": "611 W Park St",
            "city": "Riverdale", "state": "DM", "postal_code": "30200",
            "phone": "555-555-0104",
            "urologist_count": 5, "rad_onc_count": 2, "total_providers": 7,
            "urologist_names": "S. Foster, MD | T. Green, MD | U. Hall, MD | V. Irvin, MD | W. Jackson, MD",
            "rad_onc_names": "X. Long, MD | Y. Malone, MD",
        },
        {
            "practice_name": "Greenfield Urology Group",
            "address_1": "200 Forest Way",
            "city": "Greenfield", "state": "DM", "postal_code": "90050",
            "phone": "555-555-0105",
            "urologist_count": 2, "rad_onc_count": 0, "total_providers": 2,
            "urologist_names": "Z. Vance, MD | A. Ellis, MD",
            "rad_onc_names": "",
        },
    ]
    fn = [
        "practice_name", "address_1", "city", "state", "postal_code", "phone",
        "urologist_count", "rad_onc_count", "total_providers",
        "urologist_names", "rad_onc_names",
    ]
    with path.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fn)
        w.writeheader()
        for r in rows:
            w.writerow(r)
    return path
