"""NPPES NPI Registry pull — providers in the territory zip list.

NPPES (npiregistry.cms.hhs.gov) is a public, free, no-auth provider
directory maintained by CMS. The pull queries each zip in the configured
territory list for two specialty taxonomies and rolls the results up
into practice-level rows.

Output paths are repo-relative:

    data/nppes_raw.csv            — one row per unique NPI
    data/providers_summary.csv    — one row per practice address (rollup)
    pull.log                      — what happened

build-practices consumes providers_summary.csv.
"""

from __future__ import annotations

import csv
import time
from pathlib import Path
from typing import Iterable

import requests

NPPES_URL = "https://npiregistry.cms.hhs.gov/api/"
API_VERSION = "2.1"
PAGE_SIZE = 200
MAX_PAGES_PER_QUERY = 10

SPECIALTIES: tuple[tuple[str, str], ...] = (
    ("Urology", "urology"),
    ("Radiation Oncology", "rad_onc"),
)

SLEEP_BETWEEN_CALLS = 0.15
TIMEOUT = 20


def _log(log_path: Path, msg: str) -> None:
    line = f"[{time.strftime('%H:%M:%S')}] {msg}"
    print(line)
    with log_path.open("a") as f:
        f.write(line + "\n")


def _pull_zip_specialty(zip_code: str, taxonomy: str, log_path: Path) -> list[dict]:
    """Fetch all providers for one (zip, specialty). Handles pagination."""
    all_results: list[dict] = []
    skip = 0
    for _ in range(MAX_PAGES_PER_QUERY):
        params = {
            "version": API_VERSION,
            "postal_code": zip_code,
            "taxonomy_description": taxonomy,
            "limit": PAGE_SIZE,
            "skip": skip,
            "country_code": "US",
        }
        try:
            r = requests.get(NPPES_URL, params=params, timeout=TIMEOUT)
            r.raise_for_status()
            data = r.json()
        except Exception as e:
            _log(log_path, f"  ERROR zip={zip_code} tax={taxonomy}: {e}")
            time.sleep(2)
            return all_results

        results = data.get("results", [])
        all_results.extend(results)

        if len(results) < PAGE_SIZE:
            break
        skip += PAGE_SIZE
        time.sleep(SLEEP_BETWEEN_CALLS)

    return all_results


def _extract_provider(raw: dict, specialty_label: str, query_zip: str) -> dict:
    """Flatten one NPPES result into a CSV-ready row."""
    basic = raw.get("basic", {})
    addrs = raw.get("addresses", [])
    taxonomies = raw.get("taxonomies", [])

    location = next((a for a in addrs if a.get("address_purpose") == "LOCATION"), None)
    if not location and addrs:
        location = addrs[0]
    location = location or {}

    primary_tax = next((t for t in taxonomies if t.get("primary")), None)
    if not primary_tax and taxonomies:
        primary_tax = taxonomies[0]
    primary_tax = primary_tax or {}

    entity_type = raw.get("enumeration_type", "")
    first = basic.get("first_name", "")
    last = basic.get("last_name", "")
    org = basic.get("organization_name", "")
    credential = basic.get("credential", "")

    if entity_type == "NPI-2":
        name = org
    else:
        name = f"{first} {last}".strip()
        if credential:
            name = f"{name}, {credential}"

    return {
        "npi": raw.get("number", ""),
        "specialty": specialty_label,
        "entity_type": "Individual" if entity_type == "NPI-1" else "Organization",
        "name": name,
        "first_name": first,
        "last_name": last,
        "credential": credential,
        "organization_name": org,
        "taxonomy_code": primary_tax.get("code", ""),
        "taxonomy_desc": primary_tax.get("desc", ""),
        "practice_name": location.get("organization_name", "") or org,
        "address_1": location.get("address_1", ""),
        "address_2": location.get("address_2", ""),
        "city": location.get("city", ""),
        "state": location.get("state", ""),
        "postal_code": (location.get("postal_code", "") or "")[:5],
        "phone": location.get("telephone_number", ""),
        "fax": location.get("fax_number", ""),
        "query_zip": query_zip,
    }


def _iter_zips(zips_csv: Path) -> Iterable[tuple[str, str, bool]]:
    with zips_csv.open() as f:
        for row in csv.DictReader(f):
            yield (
                row["postal_code"],
                row.get("city", ""),
                str(row.get("territory_change", "")).strip().upper() == "TRUE",
            )


def run_pull(
    *,
    zips_csv: Path,
    out_raw: Path,
    out_summary: Path,
    log_path: Path,
) -> dict:
    """Pull NPPES for every zip+specialty. Return stats dict.

    This function is pure I/O against NPPES. Do not call it from tests —
    it hits the live network.
    """
    log_path.write_text("")  # wipe prior run

    zips = list(_iter_zips(zips_csv))
    _log(log_path, f"Loaded {len(zips)} zips from {zips_csv}")
    _log(log_path, f"Pulling {len(SPECIALTIES)} specialties = "
                   f"{len(zips) * len(SPECIALTIES)} API queries")

    seen_npis: dict[str, dict] = {}
    stats = {"queries": 0, "providers_found": 0, "zips_with_results": 0}

    for zi, (zc, _city, _is_new) in enumerate(zips, 1):
        zip_had_results = False
        for tax_desc, tax_label in SPECIALTIES:
            results = _pull_zip_specialty(zc, tax_desc, log_path)
            stats["queries"] += 1
            for raw in results:
                row = _extract_provider(raw, tax_label, zc)
                npi = row["npi"]
                if not npi:
                    continue
                if npi not in seen_npis:
                    seen_npis[npi] = row
                    stats["providers_found"] += 1
                    zip_had_results = True
            time.sleep(SLEEP_BETWEEN_CALLS)

        if zip_had_results:
            stats["zips_with_results"] += 1

        if zi % 25 == 0 or zi == len(zips):
            pct = 100 * zi / len(zips)
            _log(
                log_path,
                f"Progress: {zi}/{len(zips)} zips ({pct:.0f}%) — "
                f"{stats['providers_found']} unique providers so far",
            )

    _write_raw(out_raw, seen_npis, log_path)
    practices = _write_summary(out_summary, seen_npis, log_path)

    _log(log_path, "=" * 50)
    _log(log_path, "DONE")
    _log(log_path, f"  API queries:       {stats['queries']}")
    _log(log_path, f"  Unique providers:  {len(seen_npis)}")
    _log(log_path, f"  Unique practices:  {len(practices)}")
    _log(log_path,
         f"  Zips with results: {stats['zips_with_results']}/{len(zips)}")

    return {
        **stats,
        "unique_providers": len(seen_npis),
        "unique_practices": len(practices),
        "total_zips": len(zips),
    }


def _write_raw(out_raw: Path, seen_npis: dict[str, dict], log_path: Path) -> None:
    out_raw.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = [
        "npi", "specialty", "entity_type", "name", "first_name", "last_name",
        "credential", "organization_name", "taxonomy_code", "taxonomy_desc",
        "practice_name", "address_1", "address_2", "city", "state", "postal_code",
        "phone", "fax", "query_zip",
    ]
    with out_raw.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        for row in sorted(
            seen_npis.values(),
            key=lambda r: (r["state"], r["city"], r["last_name"]),
        ):
            w.writerow(row)
    _log(log_path, f"Wrote {out_raw} ({len(seen_npis)} rows)")


def _write_summary(out_summary: Path, seen_npis: dict[str, dict], log_path: Path) -> dict:
    """Practice-level rollup. Keeps the shape build-practices expects."""
    practices: dict[tuple[str, str, str, str], dict] = {}
    for r in seen_npis.values():
        key = (
            r["practice_name"].upper().strip()
                or r["organization_name"].upper().strip()
                or "UNKNOWN",
            r["address_1"].upper().strip(),
            r["city"].upper().strip(),
            r["postal_code"],
        )
        if key not in practices:
            practices[key] = {
                "practice_name": r["practice_name"] or r["organization_name"] or "UNKNOWN",
                "address_1": r["address_1"],
                "city": r["city"],
                "state": r["state"],
                "postal_code": r["postal_code"],
                "phone": r["phone"],
                "urologist_count": 0,
                "rad_onc_count": 0,
                "urologist_names": [],
                "rad_onc_names": [],
            }
        p = practices[key]
        if r["specialty"] == "urology":
            p["urologist_count"] += 1
            p["urologist_names"].append(r["name"])
        elif r["specialty"] == "rad_onc":
            p["rad_onc_count"] += 1
            p["rad_onc_names"].append(r["name"])

    out_summary.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = [
        "practice_name", "address_1", "city", "state", "postal_code", "phone",
        "urologist_count", "rad_onc_count", "total_providers",
        "urologist_names", "rad_onc_names",
    ]
    with out_summary.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        for p in sorted(
            practices.values(),
            key=lambda x: -(x["urologist_count"] + x["rad_onc_count"]),
        ):
            p["total_providers"] = p["urologist_count"] + p["rad_onc_count"]
            p["urologist_names"] = " | ".join(p["urologist_names"])
            p["rad_onc_names"] = " | ".join(p["rad_onc_names"])
            w.writerow(p)

    _log(log_path, f"Wrote {out_summary} ({len(practices)} rows)")
    return practices
