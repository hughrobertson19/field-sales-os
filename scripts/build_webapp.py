"""Build the iPad PWA at dist/webapp/.

Reads:
  - src/webapp/index.html   (template with embed-point markers)
  - state/practices.json    (canonical practices state)
  - state/version.json      (data vintage stamp)
  - data/sf_providers.csv   (CRM provider-volume export — optional)

Writes:
  - dist/webapp/index.html  (template + practices + volume + vintage embedded)
  - dist/webapp/sw.js       (service worker — caches index.html for offline)

Note: this script is a no-op in the public repo until you've run
`python scripts/seed_demo_data.py` to populate state/ and data/ with
synthetic demo data.

Embed markers are designed so the source file remains valid JS/HTML when
opened in an editor:

    const PRACTICES = /*__PRACTICES_DATA__*/[];
    const TERRITORY_TOTALS = /*__TERRITORY_TOTALS__*/null;
    const DATA_VINTAGE = /*__DATA_VINTAGE__*/"";

The build replaces each placeholder with the corresponding JSON literal.
Idempotent — re-runs overwrite cleanly.

CRM match: clinician names are normalized (titles/credentials stripped,
apostrophes removed, lower-cased, tokenized) and matched as a SUBSET of
the practice's normalized provider tokens. CRM "Maurer, Greg" matches
registry "GREG MAURER, MD" because {greg, maurer} ⊆ {greg, maurer}.
A single CRM provider can match multiple practices (a clinician with
offices at A and B); each practice gets the full volume attribution
since per-office split data isn't available. Territory totals are
computed directly from the CSV to avoid double-counting.
"""

from __future__ import annotations

import csv
import json
import re
import sys
from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent
SRC = REPO_ROOT / "src" / "webapp" / "index.html"
PRACTICES_JSON = REPO_ROOT / "state" / "practices.json"
VERSION_JSON = REPO_ROOT / "state" / "version.json"
SF_CSV = REPO_ROOT / "data" / "sf_providers.csv"
SF_OVERRIDES_YAML = REPO_ROOT / "data" / "sf_provider_overrides.yaml"
DIST = REPO_ROOT / "dist" / "webapp"

PRACTICE_FIELDS_KEPT = {
    "practice_id", "name", "address_line1", "city", "state", "zip",
    "cluster", "is_transfer_zip", "tier", "tiering_method",
    "physician_count", "has_rad_onc", "competitor_state",
    "cross_cutting_system", "phone", "urologist_names", "rad_onc_names",
}

# Per-practice SF aggregate fields — added by attach_sf_data.
SF_FIELDS = {
    "q1_2026_volume", "q4_2025_volume", "q3_2025_volume",
    "qoq_change", "avg_quarterly", "prior_4q_volume",
    "provider_volumes", "account_status",
}
PRACTICE_FIELDS_KEPT |= SF_FIELDS

# Quarter columns we read from the CSV. Order matters for prior-quarters logic.
SF_QUARTER_COLS = [
    "Vol 2024Q1", "Vol 2024Q2", "Vol 2024Q3", "Vol 2024Q4",
    "Vol 2025Q1", "Vol 2025Q2", "Vol 2025Q3", "Vol 2025Q4",
    "Vol 2026Q1",
]
SF_PRIOR_4Q_COLS = ["Vol 2025Q1", "Vol 2025Q2", "Vol 2025Q3", "Vol 2025Q4"]

# Strip these credential / title tokens during name normalization.
_NAME_NOISE = re.compile(
    r"\b(?:M\.?D\.?|D\.?O\.?|PH\.?D\.?|R\.?N\.?|N\.?P\.?|P\.?A\.?-?C?|"
    r"M\.?S\.?N?|MA|FACS|FACP|FACOG|JR|SR|II|III|IV|"
    r"DR|MR|MRS|MS)\b\.?",
    re.IGNORECASE,
)


def _normalize_name(name: str) -> tuple[str, ...]:
    """Return a sorted token tuple suitable for matching across formats.

    Examples:
      "Maurer, Greg"            -> ("greg", "maurer")
      "GREG MAURER, M.D."       -> ("greg", "maurer")
      "Benjamin T Leak"         -> ("benjamin", "leak", "t")
      "Dr. William J. O'Brien"  -> ("obrien", "william")    # apostrophe + initial dropped
    """
    if not name:
        return ()
    n = name.lower().replace("'", "").replace("’", "")
    n = _NAME_NOISE.sub(" ", n)
    n = re.sub(r"[^\w\s-]", " ", n)
    tokens = [t for t in re.split(r"\s+", n) if len(t) >= 2]  # drop single initials
    return tuple(sorted(tokens))


def _to_int(s: str) -> int:
    if s is None:
        return 0
    s = str(s).strip()
    if not s:
        return 0
    try:
        return int(float(s))
    except ValueError:
        return 0


def _classify_status(q1_2026: int, prior_4q: int) -> str:
    """Map current and prior volume into a single status label."""
    if q1_2026 >= 10:
        return "volume_engine"
    if q1_2026 >= 3:
        return "active"
    if q1_2026 >= 1:
        return "dabbler"
    if q1_2026 == 0 and prior_4q > 0:
        return "dropped"
    return "never"


def _read_sf_providers() -> list[dict]:
    """Parse the SF provider export. Empty list if file missing."""
    if not SF_CSV.exists():
        return []
    rows: list[dict] = []
    with SF_CSV.open(encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            quarters = {col: _to_int(row.get(col, 0)) for col in SF_QUARTER_COLS}
            rows.append({
                "name": (row.get("ClinicianName") or "").strip(),
                "specialty": (row.get("Specialty") or "").strip(),
                "primary_account": (row.get("Primary Account Name") or "").strip(),
                "target": (row.get("Target") or "").strip().lower() == "yes",
                "co_flag": _to_int(row.get("CO Flag")),
                "product_co_flag": _to_int(row.get("Product CO Flag")),
                "avg_quarterly": float((row.get("Avg Qtrly Volume (4 Qtrs)") or "0") or 0),
                "quarters": quarters,
                "_tokens": _normalize_name(row.get("ClinicianName") or ""),
            })
    return rows


def _read_sf_overrides(practice_ids: set[str]) -> dict[str, str]:
    """Load data/sf_provider_overrides.yaml. Returns map of
    lower-cased ClinicianName → practice_id. Drops entries whose
    practice_id no longer exists, with a stderr warning."""
    if not SF_OVERRIDES_YAML.exists():
        return {}
    doc = yaml.safe_load(SF_OVERRIDES_YAML.read_text()) or {}
    result: dict[str, str] = {}
    skipped = 0
    for entry in (doc.get("overrides") or []):
        name = (entry.get("sf_clinician") or "").strip()
        pid = (entry.get("practice_id") or "").strip()
        if not name or not pid:
            continue
        if pid not in practice_ids:
            print(
                f"WARN: sf_provider_overrides.yaml references unknown practice_id {pid} "
                f"for {name!r} — skipping.",
                file=sys.stderr,
            )
            skipped += 1
            continue
        result[name.lower()] = pid
    return result


def _provider_volume_dict(sf: dict) -> dict:
    """Shape an SF row as a per-practice provider_volume entry."""
    q = sf["quarters"]
    return {
        "name": sf["name"],
        "q1_2026": q["Vol 2026Q1"],
        "q4_2025": q["Vol 2025Q4"],
        "avg": round(sf["avg_quarterly"], 1),
        "target": sf["target"],
        "co_flag": bool(sf["product_co_flag"]),
        "specialty": sf["specialty"],
    }


def attach_sf_data(practices: list[dict], sf_rows: list[dict]) -> dict:
    """Mutate `practices` in place, adding per-practice SF aggregates.

    Two-phase matching: manual overrides first (data/sf_provider_overrides.yaml),
    then registry name-token subset matching for the rest. Override entries
    take priority — if both an override and a token match would fire for
    the same SF row, the override wins and token-match is skipped for it.

    Returns a dict of territory_totals + match_stats for the briefing.
    """
    practice_ids = {p["practice_id"] for p in practices}
    overrides = _read_sf_overrides(practice_ids)

    # Phase 1 — bucket override-routed SF rows by their target practice_id.
    override_routed: dict[str, list[int]] = {}  # practice_id -> [sf_idx]
    overridden_indices: set[int] = set()
    for sf_idx, sf in enumerate(sf_rows):
        target_pid = overrides.get(sf["name"].lower())
        if target_pid:
            override_routed.setdefault(target_pid, []).append(sf_idx)
            overridden_indices.add(sf_idx)

    matched_sf_indices: set[int] = set(overridden_indices)

    # Phase 2 — token-matching loop, identical to before but skips any SF
    # row that's already been routed via override.
    for practice in practices:
        provider_names = list(practice.get("urologist_names") or []) + \
                         list(practice.get("rad_onc_names") or [])
        practice_token_sets = [set(_normalize_name(n)) for n in provider_names]

        provider_volumes: list[dict] = []
        q1 = q4 = q3 = 0
        prior_4q = 0
        avg_q_sum = 0.0

        for sf_idx, sf in enumerate(sf_rows):
            if sf_idx in overridden_indices:
                continue  # routed by override — handled below
            sf_tokens = set(sf["_tokens"])
            if not sf_tokens:
                continue
            if any(sf_tokens and sf_tokens.issubset(s) for s in practice_token_sets if s):
                matched_sf_indices.add(sf_idx)
                q = sf["quarters"]
                q1 += q["Vol 2026Q1"]
                q4 += q["Vol 2025Q4"]
                q3 += q["Vol 2025Q3"]
                prior_4q += sum(q[c] for c in SF_PRIOR_4Q_COLS)
                avg_q_sum += sf["avg_quarterly"]
                provider_volumes.append(_provider_volume_dict(sf))

        # Append override-routed rows assigned to this practice.
        for sf_idx in override_routed.get(practice["practice_id"], []):
            sf = sf_rows[sf_idx]
            q = sf["quarters"]
            q1 += q["Vol 2026Q1"]
            q4 += q["Vol 2025Q4"]
            q3 += q["Vol 2025Q3"]
            prior_4q += sum(q[c] for c in SF_PRIOR_4Q_COLS)
            avg_q_sum += sf["avg_quarterly"]
            provider_volumes.append(_provider_volume_dict(sf))

        if provider_volumes:
            # Sort each practice's providers by Q1 desc for nicer rendering.
            provider_volumes.sort(key=lambda d: -d["q1_2026"])
            practice["q1_2026_volume"] = q1
            practice["q4_2025_volume"] = q4
            practice["q3_2025_volume"] = q3
            practice["qoq_change"] = q1 - q4
            practice["avg_quarterly"] = round(avg_q_sum, 1)
            practice["prior_4q_volume"] = prior_4q
            practice["provider_volumes"] = provider_volumes
            practice["account_status"] = _classify_status(q1, prior_4q)
        else:
            practice["account_status"] = "no_data"
            practice["q1_2026_volume"] = 0
            practice["q4_2025_volume"] = 0
            practice["q3_2025_volume"] = 0
            practice["qoq_change"] = 0
            practice["avg_quarterly"] = 0
            practice["prior_4q_volume"] = 0
            practice["provider_volumes"] = []

    # Territory totals: computed directly from the CSV to avoid double-counting
    # providers that match multiple practices.
    territory = {
        "q1_2026": sum(r["quarters"]["Vol 2026Q1"] for r in sf_rows),
        "q4_2025": sum(r["quarters"]["Vol 2025Q4"] for r in sf_rows),
        "q3_2025": sum(r["quarters"]["Vol 2025Q3"] for r in sf_rows),
        "active_orderers": sum(1 for r in sf_rows if r["quarters"]["Vol 2026Q1"] > 0),
        "total_providers_tracked": len(sf_rows),
    }
    territory["qoq_change"] = territory["q1_2026"] - territory["q4_2025"]

    match_stats = {
        "matched_sf_providers": len(matched_sf_indices),
        "unmatched_sf_providers": len(sf_rows) - len(matched_sf_indices),
        "total_sf_providers": len(sf_rows),
        "override_routed": len(overridden_indices),
        "token_matched": len(matched_sf_indices) - len(overridden_indices),
    }

    return {"territory": territory, "match_stats": match_stats}

SW_TEMPLATE = """// Field OS service worker — caches the app shell for offline iPad use.
//
// Same-origin: cache-first (the app shell is the bundled index.html with
// everything inlined). Bumping CACHE_NAME forces a refresh on the next
// page load.
//
// cdn.jsdelivr.net: also cache-first, but on demand. Tesseract.js (loaded
// when the user first taps "Scan card") pulls its core JS, web worker,
// wasm, and English traineddata from jsdelivr — none of those URLs are
// known up front, so we can't precache them. After the first scan they're
// cached and subsequent scans run offline.
const CACHE_NAME = "field-os-{vintage}";
const APP_SHELL = ["./", "./index.html"];
const ALLOWED_HOSTS = new Set(["cdn.jsdelivr.net"]);

self.addEventListener("install", (event) => {{
  event.waitUntil(
    caches.open(CACHE_NAME).then((cache) => cache.addAll(APP_SHELL))
  );
  self.skipWaiting();
}});

self.addEventListener("activate", (event) => {{
  event.waitUntil(
    caches.keys().then((keys) =>
      Promise.all(keys.filter((k) => k !== CACHE_NAME).map((k) => caches.delete(k)))
    )
  );
  self.clients.claim();
}});

self.addEventListener("fetch", (event) => {{
  if (event.request.method !== "GET") return;
  const url = new URL(event.request.url);
  const sameOrigin = url.origin === self.location.origin;
  const allowedCDN = ALLOWED_HOSTS.has(url.host);
  if (!sameOrigin && !allowedCDN) return;

  event.respondWith(
    caches.match(event.request).then((cached) => {{
      if (cached) return cached;
      return fetch(event.request).then((resp) => {{
        // Cache successful basic responses (same-origin) and any 2xx CORS
        // response from the allowed CDN. Skip opaque (no-cors) responses
        // since we can't introspect them safely.
        const cacheable =
          resp && resp.status === 200 &&
          (resp.type === "basic" || (allowedCDN && resp.type === "cors"));
        if (cacheable) {{
          const copy = resp.clone();
          caches.open(CACHE_NAME).then((cache) => cache.put(event.request, copy));
        }}
        return resp;
      }}).catch(() => sameOrigin ? caches.match("./index.html") : Response.error());
    }})
  );
}});
"""


def _slim_practice(p: dict) -> dict:
    """Drop fields the webapp doesn't read so the bundle stays small."""
    return {k: v for k, v in p.items() if k in PRACTICE_FIELDS_KEPT}


def _vintage() -> str:
    if not VERSION_JSON.exists():
        return ""
    try:
        v = json.loads(VERSION_JSON.read_text())
    except json.JSONDecodeError:
        return ""
    vintages = v.get("data_vintages") or {}
    return vintages.get("practices") or v.get("vintage") or ""


def build() -> None:
    if not SRC.exists():
        sys.exit(f"ERROR: template missing: {SRC.relative_to(REPO_ROOT)}")
    if not PRACTICES_JSON.exists():
        sys.exit(
            f"ERROR: {PRACTICES_JSON.relative_to(REPO_ROOT)} missing. "
            "Run `field-os build-practices` first."
        )

    template = SRC.read_text(encoding="utf-8")
    practices_full = json.loads(PRACTICES_JSON.read_text(encoding="utf-8"))
    vintage = _vintage()

    sf_rows = _read_sf_providers()
    sf_summary = attach_sf_data(practices_full, sf_rows) if sf_rows else {
        "territory": None,
        "match_stats": {"matched_sf_providers": 0, "unmatched_sf_providers": 0, "total_sf_providers": 0},
    }

    practices_slim = [_slim_practice(p) for p in practices_full]

    # Use compact separators — keeps the bundle ~25% smaller than indented.
    practices_json = json.dumps(practices_slim, separators=(",", ":"), ensure_ascii=False)
    territory_json = json.dumps(sf_summary["territory"], separators=(",", ":"), ensure_ascii=False)
    vintage_json = json.dumps(vintage, ensure_ascii=False)

    # Replace embed markers. Each placeholder is valid JS by itself so the
    # source file opens cleanly in an editor.
    out = re.sub(
        r"/\*__PRACTICES_DATA__\*/\[\]",
        lambda _m: f"/*__PRACTICES_DATA__*/{practices_json}",
        template,
        count=1,
    )
    out = re.sub(
        r"/\*__TERRITORY_TOTALS__\*/null",
        lambda _m: f"/*__TERRITORY_TOTALS__*/{territory_json}",
        out,
        count=1,
    )
    out = re.sub(
        r'/\*__DATA_VINTAGE__\*/""',
        lambda _m: f"/*__DATA_VINTAGE__*/{vintage_json}",
        out,
        count=1,
    )

    for marker in ("/*__PRACTICES_DATA__*/", "/*__TERRITORY_TOTALS__*/", "/*__DATA_VINTAGE__*/"):
        if marker not in out:
            sys.exit(f"ERROR: embed marker {marker} not found in template")

    DIST.mkdir(parents=True, exist_ok=True)
    out_html = DIST / "index.html"
    out_html.write_text(out, encoding="utf-8")

    sw_vintage = re.sub(r"[^A-Za-z0-9_-]", "", vintage) or "v0"
    out_sw = DIST / "sw.js"
    out_sw.write_text(SW_TEMPLATE.format(vintage=sw_vintage), encoding="utf-8")

    size_kb = out_html.stat().st_size / 1024
    print(
        f"Built {out_html.relative_to(REPO_ROOT)} "
        f"({len(practices_slim)} practices, vintage {vintage or '—'}, {size_kb:.1f} KB)"
    )
    print(f"Built {out_sw.relative_to(REPO_ROOT)}")

    ms = sf_summary["match_stats"]
    if ms["total_sf_providers"]:
        territory = sf_summary["territory"]
        print(
            f"SF integration: {ms['matched_sf_providers']}/{ms['total_sf_providers']} "
            f"providers matched "
            f"(token={ms['token_matched']}, override={ms['override_routed']}, "
            f"unmatched={ms['unmatched_sf_providers']}). "
            f"Territory Q1 2026: {territory['q1_2026']} tests "
            f"(QoQ {territory['qoq_change']:+d}); "
            f"{territory['active_orderers']} active orderers."
        )
        # Re-derive unmatched names directly. (Cheaper than the earlier
        # nested-loop reconstruction now that overrides are in play.)
        practice_token_sets_by_pid = {}
        for prac in practices_full:
            sets = []
            for name in (prac.get("urologist_names") or []) + (prac.get("rad_onc_names") or []):
                t = set(_normalize_name(name))
                if t:
                    sets.append(t)
            practice_token_sets_by_pid[prac["practice_id"]] = sets
        # Build override map for the unmatched check (reuse same loader).
        practice_ids = set(practice_token_sets_by_pid.keys())
        overrides = _read_sf_overrides(practice_ids)
        unmatched_names: list[str] = []
        for r in sf_rows:
            if r["name"].lower() in overrides:
                continue  # routed by override
            sf_tok = set(r["_tokens"])
            if not sf_tok:
                continue
            hit = False
            for sets in practice_token_sets_by_pid.values():
                if any(sf_tok.issubset(s) for s in sets):
                    hit = True
                    break
            if not hit:
                unmatched_names.append(r["name"])
        if unmatched_names:
            print(
                f"  Unmatched SF providers (top 10 of {len(unmatched_names)}): "
                + ", ".join(unmatched_names[:10]),
                file=sys.stderr,
            )
    else:
        print("SF integration: no data/sf_providers.csv (skipped)")


if __name__ == "__main__":
    build()
