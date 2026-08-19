"""Practice-name label resolution.

Two YAML tables augment the registry:

  data/known_practices.yaml  — address-keyed (flagship locations)
  data/manual_labels.yaml    — practice_id-keyed (hand-labeled long tail)

Precedence applied in build-practices:
  1. registry organization_name            (when present and non-UNKNOWN)
  2. data/manual_labels.yaml               (by practice_id)
  3. data/known_practices.yaml             (by normalized address match)
  4. "UNKNOWN - <CITY>"                    (fallback)

Manual beats known so hand-labels override address defaults.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml


# Suite / unit suffixes the registry sometimes appends to street
# addresses. Strip them before matching so "100 OAK ST STE 970"
# collapses to "100 OAK ST". The `#` form (e.g. "100 OAK ST # MC6038")
# is matched without a trailing \b because `#` is itself non-word — \b
# after it would require a word char to follow, which fails when a
# space is next.
_SUITE_SPLIT = re.compile(
    r"\s+(?:#|(?:STE|SUITE|APT|UNIT|FL|FLOOR|BOX|RM|ROOM|BLDG)\b)",
    re.IGNORECASE,
)

# Ordinal word ↔ numeric equivalence for street names (e.g. some
# sources spell "100 S 1ST AVE" as "100 S FIRST AVE").
_ORDINAL_WORDS = re.compile(r"\bFIRST\b")


def _normalize_street(s: str) -> str:
    """Uppercase, trim, collapse whitespace, drop trailing punctuation
    and suite portions, and normalize ordinal words to numeric form."""
    if not s:
        return ""
    s = s.upper().strip().rstrip(".,")
    s = _SUITE_SPLIT.split(s, maxsplit=1)[0]
    s = _ORDINAL_WORDS.sub("1ST", s)
    return " ".join(s.split())


def _normalize_city(s: str) -> str:
    return (s or "").upper().strip()


@dataclass(frozen=True)
class LabelHit:
    name: str
    system: str | None
    source: str  # "manual" | "known" — for debugging / reporting


class LabelTables:
    """Bundles both label tables. Load once per build."""

    def __init__(
        self,
        *,
        known_practices: list[dict[str, Any]] | None = None,
        manual_labels: dict[str, dict[str, Any]] | None = None,
    ) -> None:
        self._address_index: dict[tuple[str, str, str], LabelHit] = {}
        for entry in known_practices or []:
            m = entry.get("match", {})
            key = (
                _normalize_street(m.get("street", "")),
                _normalize_city(m.get("city", "")),
                (m.get("state") or "").upper().strip(),
            )
            if not key[0] or not key[1]:
                continue
            self._address_index[key] = LabelHit(
                name=entry["name"],
                system=entry.get("system"),
                source="known",
            )

        self._manual: dict[str, LabelHit] = {}
        for pid, entry in (manual_labels or {}).items():
            self._manual[pid] = LabelHit(
                name=entry["name"],
                system=entry.get("system"),
                source="manual",
            )

    def lookup(
        self,
        *,
        practice_id: str,
        address: str,
        city: str,
        state: str,
    ) -> LabelHit | None:
        hit = self._manual.get(practice_id)
        if hit is not None:
            return hit
        key = (_normalize_street(address), _normalize_city(city), (state or "").upper().strip())
        return self._address_index.get(key)


def load_known_practices(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    doc = yaml.safe_load(path.read_text()) or {}
    return list(doc.get("practices", []) or [])


def load_manual_labels(path: Path) -> dict[str, dict[str, Any]]:
    if not path.exists():
        return {}
    doc = yaml.safe_load(path.read_text()) or {}
    return dict(doc.get("labels", {}) or {})


def save_manual_label(
    path: Path,
    *,
    practice_id: str,
    name: str,
    system: str | None = None,
) -> None:
    """Idempotent upsert — rerunning with the same practice_id overwrites."""
    doc: dict[str, Any] = {"labels": {}}
    if path.exists():
        loaded = yaml.safe_load(path.read_text()) or {}
        doc["labels"] = dict(loaded.get("labels", {}) or {})
    entry: dict[str, Any] = {"name": name}
    if system:
        entry["system"] = system
    doc["labels"][practice_id] = entry
    path.parent.mkdir(parents=True, exist_ok=True)
    header = (
        "# Hand-labeled practice names.\n"
        "# Keyed by practice_id. Overrides known_practices.yaml. Idempotent —\n"
        "# rerunning `field-os label-practice <id> \"<name>\"` overwrites.\n"
    )
    path.write_text(
        header
        + yaml.safe_dump(doc, sort_keys=True, allow_unicode=True, default_flow_style=False)
    )


def resolve_name(
    *,
    nppes_name: str,
    city: str,
    tables: LabelTables,
    practice_id: str,
    address: str,
    state: str,
) -> tuple[str, str | None, str]:
    """Apply precedence. Returns (name, system_or_None, resolution_source).

    Precedence:
      1. data/manual_labels.yaml (by practice_id) — explicit human decision
      2. registry organization_name (when present and non-UNKNOWN)
      3. data/known_practices.yaml (by normalized address)
      4. "UNKNOWN - <CITY>" fallback

    Manual labels beat registry data so the rep can clean up ugly
    all-caps registry org names (e.g., "ACME MEDICAL ASSOCIATES SC" →
    "Acme Medical Associates").

    resolution_source ∈ {"manual", "nppes", "known", "fallback"}.
    """
    hit = tables.lookup(
        practice_id=practice_id, address=address, city=city, state=state,
    )
    # Manual override comes first — it's an explicit human decision and
    # should win over registry default text. (lookup() already returns
    # the manual hit when present; known-practice address matches come
    # second.)
    if hit is not None and hit.source == "manual":
        return hit.name, hit.system, hit.source

    nppes = (nppes_name or "").strip()
    if nppes and nppes.upper() != "UNKNOWN":
        return nppes, None, "nppes"

    if hit is not None:
        return hit.name, hit.system, hit.source
    city_up = (city or "").strip().upper() or "UNKNOWN"
    return f"UNKNOWN - {city_up}", None, "fallback"
