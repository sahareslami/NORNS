#!/usr/bin/env bash
# One short simulation per policy on Google Corpus A: a quick check that the
# simulator works. Takes about a minute; output lands in
# results/runs/example/<run>/ (manifest.json, daily.csv, summary.json).
set -euo pipefail
cd "$(dirname "$0")/.."

OUT=results/runs/example
COMMON=(--corpus A --days 200 --horizon-days 300 --arrivals 100 --out "$OUT")

python3 run.py --policy norns_w   --ratio 10  "${COMMON[@]}"
python3 run.py --policy threshold --tau 0.10 --ratio 10 "${COMMON[@]}"

python3 - "$OUT" <<'PY'
import json, pathlib, sys
for d in sorted(pathlib.Path(sys.argv[1]).iterdir()):
    s = json.loads((d / "summary.json").read_text())
    print(f"{d.name:<48} GC cost at ratio 10 = {s['gc_cost_at_ratio']:.3e}   "
          f"IO overhead = {s['io_overhead']:.2f}x   "
          f"storage overhead = {100 * s['mean_storage_overhead']:.1f}%")
PY
