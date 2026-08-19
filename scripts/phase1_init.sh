#!/usr/bin/env bash
# Phase 1 bootstrap. Runs from a fresh clone.
set -euo pipefail

cd "$(dirname "$0")/.."

echo "== installing package =="
pip install -e . >/dev/null

echo "== running init =="
field-os init

echo "== running provider-registry pull (15-25 min) =="
echo "   skip with --no-pull to stop here"
if [[ "${1:-}" != "--no-pull" ]]; then
    field-os pull-nppes
    field-os build-practices
    field-os stats
else
    echo "   (skipped)"
fi

echo ""
echo "Done. Next steps:"
echo "  field-os plan-week metro_north > plans/week1_metro_north.md"
echo "  field-os discovery > plans/discovery.md"
