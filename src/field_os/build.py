"""Build practices.json from provider-registry summary + territory CSV.

Reads:
  - data/providers_summary.csv  (practice-level rollup from registry pull)
  - data/territory_zips.csv     (for is_transfer_zip flag per zip)

Writes:
  - state/practices.json

Idempotent: matches existing practice_id by (name, address, city, zip)
and preserves ids + fields that weren't rebuilt (notes, last_visit_date,
next_committed_visit, manual_priority, competitor_state).
"""

from __future__ import annotations

import csv
from datetime import date
from pathlib import Path
from typing import Any

from .clusters import assign_cluster
from .labels import (
    LabelTables,
    load_known_practices,
    load_manual_labels,
    resolve_name,
)
from .practices import (
    Practice,
    infer_cross_cutting_system,
    new_practice_id,
    tier_and_rationale,
)
from .state import (
    data_dir,
    load_practices,
    save_practices,
    write_version,
)


def _transfer_map(territory_csv: Path) -> dict[str, bool]:
    out: dict[str, bool] = {}
    with territory_csv.open() as f:
        for row in csv.DictReader(f):
            zip5 = (row["postal_code"] or "").strip()[:5]
            out[zip5] = str(row.get("territory_change", "")).strip().upper() == "TRUE"
    return out


def _practice_key(name: str, address: str, city: str, zip5: str) -> tuple[str, str, str, str]:
    return (
        (name or "").upper().strip(),
        (address or "").upper().strip(),
        (city or "").upper().strip(),
        (zip5 or "").strip(),
    )


def _existing_raw_name(prior: dict[str, Any]) -> str:
    """Recover the raw registry practice_name for an existing record.

    Records written after the dedup fix carry `raw_nppes_name` directly.
    Legacy records (pre-fix) don't, so we infer: a resolved name of
    "UNKNOWN - <CITY>" came from the fallback path, where the registry
    literally sent "UNKNOWN". Anything else is taken at face value — the
    only way a legacy record's `name` could differ from its raw registry
    name is via a manual / known label, and prior to this fix those
    labels never reached state/practices.json (the bug being fixed) so
    this inference is safe for the one-time migration.
    """
    if "raw_nppes_name" in prior:
        return prior.get("raw_nppes_name") or ""
    name = prior.get("name", "") or ""
    if name.startswith("UNKNOWN - "):
        return "UNKNOWN"
    return name


def build_practices(
    *,
    summary_csv: Path | None = None,
    territory_csv: Path | None = None,
    known_practices_yaml: Path | None = None,
    manual_labels_yaml: Path | None = None,
    root: Path | None = None,
    vintage: str | None = None,
) -> dict[str, int]:
    """Build or update state/practices.json from registry summary + territory.

    Applies name precedence: registry org -> manual_labels -> known_practices
    -> "UNKNOWN - <CITY>".

    Returns stats dict: inserted, updated, total, label_sources.
    """
    summary_csv = summary_csv or (data_dir(root) / "providers_summary.csv")
    territory_csv = territory_csv or (data_dir(root) / "territory_zips.csv")
    known_practices_yaml = known_practices_yaml or (data_dir(root) / "known_practices.yaml")
    manual_labels_yaml = manual_labels_yaml or (data_dir(root) / "manual_labels.yaml")
    vintage = vintage or date.today().isoformat()

    if not summary_csv.exists():
        raise FileNotFoundError(
            f"Registry summary not found at {summary_csv}. "
            "Run `field-os pull-nppes` first."
        )
    if not territory_csv.exists():
        raise FileNotFoundError(
            f"Territory CSV not found at {territory_csv}. "
            "Run `field-os init` first."
        )

    transfer = _transfer_map(territory_csv)
    tables = LabelTables(
        known_practices=load_known_practices(known_practices_yaml),
        manual_labels=load_manual_labels(manual_labels_yaml),
    )

    existing = load_practices(root)
    existing_by_key: dict[tuple, dict[str, Any]] = {
        _practice_key(
            _existing_raw_name(p), p.get("address_line1", ""),
            p.get("city", ""), p.get("zip", ""),
        ): p
        for p in existing
    }

    updated: list[dict[str, Any]] = []
    seen_keys: set[tuple] = set()
    stats = {"inserted": 0, "updated": 0, "total": 0}
    label_sources = {"nppes": 0, "manual": 0, "known": 0, "fallback": 0}

    with summary_csv.open() as f:
        for row in csv.DictReader(f):
            raw_name = row.get("practice_name", "") or ""
            address = row.get("address_1", "") or ""
            city = row.get("city", "") or ""
            state_code = row.get("state", "") or ""
            zip5 = (row.get("postal_code", "") or "").strip()[:5]
            phone = row.get("phone", "") or ""

            if not zip5:
                continue

            try:
                cluster = assign_cluster(zip5, transfer.get(zip5, False))
            except ValueError:
                # Zip not in the territory file — skip silently; the
                # provider lives outside the rep's territory bounds.
                continue

            urologist_count = int(row.get("urologist_count") or 0)
            rad_onc_count = int(row.get("rad_onc_count") or 0)
            physician_count = urologist_count + rad_onc_count
            has_rad_onc = rad_onc_count > 0
            urologist_names = [
                n.strip() for n in (row.get("urologist_names") or "").split(" | ")
                if n.strip()
            ]
            rad_onc_names = [
                n.strip() for n in (row.get("rad_onc_names") or "").split(" | ")
                if n.strip()
            ]

            # Key on the raw registry name so rebuilds stay idempotent
            # even after labels change.
            key = _practice_key(raw_name, address, city, zip5)
            seen_keys.add(key)
            prior = existing_by_key.get(key)
            practice_id = prior["practice_id"] if prior else new_practice_id()

            resolved_name, resolved_system, source = resolve_name(
                nppes_name=raw_name,
                city=city,
                tables=tables,
                practice_id=practice_id,
                address=address,
                state=state_code,
            )
            label_sources[source] = label_sources.get(source, 0) + 1
            cross_cutting = resolved_system or infer_cross_cutting_system(resolved_name)

            p = Practice(
                practice_id=practice_id,
                name=resolved_name,
                address_line1=address,
                city=city,
                state=state_code,
                zip=zip5,
                cluster=cluster,
                is_transfer_zip=transfer.get(zip5, False),
                tier=None,
                tier_rationale="",
                tiering_method="PLAN_B",
                physician_count=physician_count,
                has_rad_onc=has_rad_onc,
                # Preserve human-entered state on updates.
                competitor_state=(prior or {}).get("competitor_state", "unknown"),
                last_visit_date=(prior or {}).get("last_visit_date"),
                next_committed_visit=(prior or {}).get("next_committed_visit"),
                notes=(prior or {}).get("notes", ""),
                data_vintage=vintage,
                manual_priority=bool((prior or {}).get("manual_priority", False)),
                cross_cutting_system=cross_cutting,
                phone=phone,
                urologist_names=urologist_names,
                rad_onc_names=rad_onc_names,
                raw_nppes_name=raw_name,
            )
            tier, rationale = tier_and_rationale(p)
            p.tier = tier
            p.tier_rationale = rationale

            if prior:
                stats["updated"] += 1
            else:
                stats["inserted"] += 1
            updated.append(p.to_dict())

    # Preserve records that no longer show up in the summary (registry may drop
    # them on a future pull; don't destroy human-entered data). Re-resolve
    # the name through the label tables on the way out so manual /
    # known-practice labels added since the last build apply retroactively.
    for key, prior in existing_by_key.items():
        if key in seen_keys:
            continue
        raw = _existing_raw_name(prior)
        resolved_name, resolved_system, source = resolve_name(
            nppes_name=raw,
            city=prior.get("city", ""),
            tables=tables,
            practice_id=prior["practice_id"],
            address=prior.get("address_line1", ""),
            state=prior.get("state", ""),
        )
        prior["name"] = resolved_name
        prior["raw_nppes_name"] = raw
        prior["cross_cutting_system"] = (
            resolved_system or infer_cross_cutting_system(resolved_name)
        )
        label_sources[source] = label_sources.get(source, 0) + 1
        updated.append(prior)

    # Deterministic ordering: by cluster, tier (A first), zip, name.
    tier_order = {"A": 0, "B": 1, "C": 2, "D": 3, None: 4}
    updated.sort(
        key=lambda p: (
            p.get("cluster", "zzz"),
            tier_order.get(p.get("tier"), 4),
            p.get("zip", ""),
            p.get("name", ""),
        )
    )

    save_practices(updated, root=root)
    write_version(
        root=root,
        data_vintages={
            "practices": vintage,
            "nppes_summary": vintage,
        },
    )

    stats["total"] = len(updated)
    stats["label_sources"] = label_sources
    return stats
