# Field Sales OS

Offline-capable iPad PWA + Python CLI for a single field sales rep managing ~700 accounts across a multi-state territory.

Built as a personal tool for one rep. The engineering interest is in the matching, voice, and offline pieces — not the CRM itself.

## What it does

- **Offline-first iPad app**: bundled into a single `index.html` (~1 MB) served from a static host. Service worker caches the shell + the Tesseract OCR worker on demand. Works on the road with no signal.
- **Account search across ~700 practices**: tier / cluster / status filter chips, sub-100ms re-render on every keystroke.
- **Voice-to-CRM**: speech-to-text (Web Speech API) → Anthropic Claude cleans the transcript into structured notes + extracted tasks. API key stored client-side; nothing routes through a backend.
- **Business-card OCR**: tap a photo, Tesseract.js extracts name / phone / email, drops into a contact form pre-bound to the current account.
- **Provider-volume matching pipeline**: subset-token name normalization matches the rep's CRM export against a public provider registry pull. Unmatched records fall through a YAML-keyed manual override table.
- **Pre-call brief renderer**: Markdown via Jinja2; one account → one printable page with contact list, last-visit date, and open promises.
- **Weekly route planner**: 6-cluster geographic dispatch from zip prefixes, with per-day scheduling constraints and a discovery-mode fallback for newly-acquired territory.

## Tech stack

| Layer | Tool |
|---|---|
| iPad app | Vanilla JS, single-file HTML, no framework. ~5,500 lines. |
| Offline shell | Service worker, cache-first |
| Speech-to-text | Web Speech API (Safari) |
| Voice cleanup | Anthropic Claude (browser-side fetch) |
| OCR | Tesseract.js (loaded on first use, cached after) |
| CLI | Python 3.11+, Typer |
| Templating | Jinja2 (server-side Markdown) |
| Excel export | openpyxl |
| Build | Python script that inlines JSON state into the HTML template |
| Tests | pytest |

## Architecture

```
                 ┌─────────────────────────┐
provider-registry│   field-os pull-registry│
zip × category   └────────────┬────────────┘
                              │
                  data/providers_summary.csv
                              │
                              ▼
                 ┌─────────────────────────┐
                 │  field-os build-practices│  ──► state/practices.json
                 │  (cluster, tier, label) │       (canonical state)
                 └────────────┬────────────┘
                              │
       CRM export ────────────┤
                              ▼
                 ┌─────────────────────────┐
                 │  python scripts/build_webapp.py
                 │  (subset-token match,   │  ──► dist/webapp/index.html
                 │   inline JSON, sw.js)   │       (deployable PWA)
                 └─────────────────────────┘
```

## Pieces worth looking at

- **`src/field_os/labels.py`** — three-tier name resolution (registry → hand-label → address-keyed fallback), with street normalization that handles suite suffixes and ordinal-word variants ("FIRST AVE" / "1ST AVE").
- **`scripts/build_webapp.py`** — subset-token matching of CRM contact names against registry provider lists, with an override table for the long tail. Inlines the result as JSON into the HTML template.
- **`src/webapp/index.html`** — single-file PWA, ~5,500 lines. Notable pieces: voice panel state machine (idle | recording | processing | complete | error), client-side Anthropic API call with key prompt-and-store, OCR field parsing.

## Quickstart

```bash
pip install -e .
python scripts/seed_demo_data.py      # generates synthetic demo state
python scripts/build_webapp.py
open dist/webapp/index.html
```

CLI:

```bash
field-os stats
field-os plan-week metro_north
field-os brief <practice_id>
```

## Status

Solo project. Not actively maintained as a product. Synthetic data ships with the repo so the demo runs without configuration; real territory data and CRM integrations stay private.
```
