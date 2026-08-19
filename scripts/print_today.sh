#!/usr/bin/env bash
# Print today's briefs + a blank daily capture card.
# Writes a stack of Markdown files to plans/<date>/ and a combined
# plans/<date>/today.md. User converts to PDF with pandoc separately.
set -euo pipefail

cd "$(dirname "$0")/.."

TARGET="${1:-$(date +%F)}"
OUT_DIR="plans/$TARGET"
mkdir -p "$OUT_DIR"

echo "== rendering daily card for $TARGET =="
field-os daily-card "$TARGET" > "$OUT_DIR/daily_card.md"

# Practice IDs with next_committed_visit == TARGET. We derive them from
# practices.json using a one-liner so print_today stays shell-only.
python - "$TARGET" "$OUT_DIR" <<'PY'
import json, sys
from pathlib import Path
target, out_dir = sys.argv[1], Path(sys.argv[2])
practices = json.loads(Path("state/practices.json").read_text() or "[]")
ids = [p["practice_id"] for p in practices if p.get("next_committed_visit") == target]
(out_dir / "_planned_ids.txt").write_text("\n".join(ids))
print(f"   {len(ids)} planned visit(s) for {target}")
PY

while IFS= read -r pid; do
    [[ -z "$pid" ]] && continue
    field-os brief "$pid" > "$OUT_DIR/brief_${pid}.md"
done < "$OUT_DIR/_planned_ids.txt"

cat "$OUT_DIR"/daily_card.md "$OUT_DIR"/brief_*.md > "$OUT_DIR/today.md" 2>/dev/null || true

echo "Wrote $OUT_DIR/"
