"""Cluster assignment coverage + transfer-zip invariants."""

from __future__ import annotations

import pytest

from field_os.clusters import CLUSTERS, assign_cluster

from .conftest import SYNTHETIC_TERRITORY


def test_every_zip_resolves_to_one_cluster():
    for zip5, _city, _terr, change in SYNTHETIC_TERRITORY:
        c = assign_cluster(zip5, change)
        assert c in CLUSTERS
        assert c != "cross_cutting", (
            "cross_cutting is a label, not a geographic bucket"
        )


def test_transfer_zips_land_in_expansion_zone():
    transfer_count = 0
    for zip5, _city, _terr, change in SYNTHETIC_TERRITORY:
        if change:
            transfer_count += 1
            assert assign_cluster(zip5, True) == "expansion_zone"
    assert transfer_count > 0, "fixture must include at least one transfer zip"


def test_non_transfer_zips_never_land_in_expansion_zone():
    for zip5, _city, _terr, change in SYNTHETIC_TERRITORY:
        if not change:
            assert assign_cluster(zip5, False) != "expansion_zone"


def test_assign_cluster_rejects_bad_input():
    with pytest.raises(ValueError):
        assign_cluster("abc12", False)
    with pytest.raises(ValueError):
        assign_cluster("", False)
    with pytest.raises(ValueError):
        # Prefix not in any of our rules, non-transfer.
        assign_cluster("99999", False)


def test_assign_cluster_covers_all_geographic_clusters():
    """Sanity: every non-cross-cutting cluster shows up at least once
    in the synthetic territory fixture."""
    seen = {assign_cluster(z, c) for z, _, _, c in SYNTHETIC_TERRITORY}
    expected = set(CLUSTERS) - {"cross_cutting"}
    assert expected <= seen, f"missing clusters in fixture: {expected - seen}"
