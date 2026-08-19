"""Label resolution precedence."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from field_os.labels import (
    LabelTables,
    load_known_practices,
    load_manual_labels,
    resolve_name,
    save_manual_label,
)


def _tables(*, known=None, manual=None) -> LabelTables:
    return LabelTables(known_practices=known or [], manual_labels=manual or {})


def test_registry_name_wins_when_present():
    tables = _tables(known=[
        {"match": {"street": "100 MAIN ST", "city": "DEMO CITY", "state": "DM"},
         "name": "Known Override", "system": None},
    ])
    name, sys_, src = resolve_name(
        nppes_name="Real Practice, LLC", city="Demo City", tables=tables,
        practice_id="p1", address="100 MAIN ST", state="DM",
    )
    assert name == "Real Practice, LLC"
    assert sys_ is None
    assert src == "nppes"


def test_manual_beats_registry():
    """Manual labels override registry names so the rep can clean up
    ugly all-caps registry org names (e.g.,
    ACME MEDICAL ASSOCIATES SC → Acme Medical Associates)."""
    tables = _tables(manual={"p1": {"name": "Acme Medical Associates", "system": None}})
    name, sys_, src = resolve_name(
        nppes_name="ACME MEDICAL ASSOCIATES SC", city="Demo City", tables=tables,
        practice_id="p1", address="200 OAK ST", state="DM",
    )
    assert name == "Acme Medical Associates"
    assert src == "manual"


def test_manual_beats_known():
    tables = _tables(
        known=[{"match": {"street": "100 MAIN ST", "city": "DEMO CITY", "state": "DM"},
                "name": "Known Name", "system": "KnownSys"}],
        manual={"p1": {"name": "Manual Name", "system": "ManualSys"}},
    )
    name, sys_, src = resolve_name(
        nppes_name="UNKNOWN", city="Demo City", tables=tables,
        practice_id="p1", address="100 MAIN ST", state="DM",
    )
    assert name == "Manual Name"
    assert sys_ == "ManualSys"
    assert src == "manual"


def test_known_applies_when_registry_unknown_and_no_manual():
    tables = _tables(known=[
        {"match": {"street": "100 MARYLAND AVE", "city": "DEMO CITY", "state": "DM"},
         "name": "Northstar Medical Center - Urology", "system": "Northstar Medical"},
    ])
    name, sys_, src = resolve_name(
        nppes_name="UNKNOWN", city="Demo City", tables=tables,
        practice_id="p1", address="100 MARYLAND AVE", state="DM",
    )
    assert name == "Northstar Medical Center - Urology"
    assert sys_ == "Northstar Medical"
    assert src == "known"


def test_suite_suffix_stripped_in_match():
    tables = _tables(known=[
        {"match": {"street": "1725 W HARRISON ST", "city": "DEMO CITY", "state": "DM"},
         "name": "Westgate Health", "system": "Westgate"},
    ])
    name, _, src = resolve_name(
        nppes_name="UNKNOWN", city="Demo City", tables=tables,
        practice_id="p1", address="1725 W HARRISON ST STE 970", state="DM",
    )
    assert name == "Westgate Health"
    assert src == "known"


def test_hash_suite_suffix_stripped():
    """`# MC6038` style suffix must collapse to the base address. The
    earlier regex required a word boundary after `#`, which fails when
    a space follows."""
    tables = _tables(known=[
        {"match": {"street": "100 OAK AVE", "city": "DEMO CITY", "state": "DM"},
         "name": "Northstar", "system": "Northstar Medical"},
    ])
    name, _, src = resolve_name(
        nppes_name="UNKNOWN", city="Demo City", tables=tables,
        practice_id="p1", address="100 OAK AVE # MC6038", state="DM",
    )
    assert name == "Northstar"
    assert src == "known"


def test_first_and_1st_are_equivalent():
    """Some sources spell ordinals ('FIRST AVE'), others use numerics
    ('1ST AVE'). Both spellings must resolve to the same canonical name."""
    tables = _tables(known=[
        {"match": {"street": "100 S 1ST AVE", "city": "DEMO CITY", "state": "DM"},
         "name": "Demo Health", "system": "Demo Health Network"},
    ])
    # YAML key uses "1ST"; record uses "FIRST" — must still hit.
    name, _, src = resolve_name(
        nppes_name="UNKNOWN", city="Demo City", tables=tables,
        practice_id="p1", address="100 S FIRST AVE", state="DM",
    )
    assert name == "Demo Health"
    assert src == "known"
    # Reverse direction: YAML "FIRST", record "1ST".
    tables2 = _tables(known=[
        {"match": {"street": "100 S FIRST AVE", "city": "DEMO CITY", "state": "DM"},
         "name": "Demo Health", "system": "Demo Health Network"},
    ])
    name2, _, _ = resolve_name(
        nppes_name="UNKNOWN", city="Demo City", tables=tables2,
        practice_id="p2", address="100 S 1ST AVE", state="DM",
    )
    assert name2 == "Demo Health"


def test_fallback_includes_city():
    name, sys_, src = resolve_name(
        nppes_name="UNKNOWN", city="Springwood", tables=_tables(),
        practice_id="p1", address="99 NOWHERE ST", state="DM",
    )
    assert name == "UNKNOWN - SPRINGWOOD"
    assert sys_ is None
    assert src == "fallback"


def test_save_manual_label_is_idempotent(tmp_path: Path):
    p = tmp_path / "manual_labels.yaml"
    save_manual_label(p, practice_id="abc", name="First Name")
    save_manual_label(p, practice_id="abc", name="Second Name", system="SysX")
    loaded = load_manual_labels(p)
    assert loaded == {"abc": {"name": "Second Name", "system": "SysX"}}


def test_known_practices_yaml_loads(tmp_path: Path):
    p = tmp_path / "known.yaml"
    p.write_text(yaml.safe_dump({
        "practices": [
            {"match": {"street": "1 A ST", "city": "X", "state": "DM"},
             "name": "A", "system": None},
        ]
    }))
    entries = load_known_practices(p)
    assert len(entries) == 1
    assert entries[0]["name"] == "A"
