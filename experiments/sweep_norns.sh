#!/usr/bin/env bash
# NORNS sweep: one run per (corpus, IO-storage-cost-ratio).
#
# Unlike the threshold policy, NORNS reads the ratio when deciding, so each
# ratio needs its own run.
#
# Configured through environment variables (defaults = the paper's main
# experiment); OUT must be the same directory the matching
# sweep_threshold.sh writes to:
#
#   OUT=results/runs/main ./experiments/sweep_norns.sh
#   OUT=results/runs/packing PACKING=cohort ARRIVALS=1500 ./experiments/sweep_norns.sh
#
# Safe to interrupt and re-run: completed runs are skipped via the DONE marker.

set -uo pipefail
cd "$(dirname "$0")/.."

CORPUSES="${CORPUSES:-A B C D}"
RATIOS="${RATIOS:-5 10 15}"
POLICY="${POLICY:-norns_w}"
DAYS="${DAYS:-1000}"
HORIZON="${HORIZON:-1500}"       # lifetime-model grid, in days
ARRIVALS="${ARRIVALS:-1000}"     # objects per packing round
PACKS="${PACKS:-2}"              # packing rounds per day
SEED="${SEED:-42}"
PACKING="${PACKING:-fcfs}"
BUDGET="${BUDGET:-0}"            # GC IO cap in GB per day; 0 = unlimited
SHAPE="${SHAPE:-fixed}"          # fixed | weekly
AMP="${AMP:-0}"                  # weekly amplitude, e.g. 0.3
TRACE="${TRACE:-google}"
TRACE_PATH="${TRACE_PATH:-data/google/object_deletion_events.csv}"
TAIL="${TAIL:-immortal}"
JOBS="${JOBS:-8}"
OUT="${OUT:-results/runs/main}"
LOGDIR="${LOGDIR:-results/logs/$(basename "$OUT")}"

mkdir -p "$LOGDIR" "$OUT"

run_one() {
  local corpus="$1" ratio="$2"
  local rname
  rname=$(python3 -c "print(f'r{float(\"$ratio\")}')")
  if compgen -G "${OUT}/${POLICY}_${corpus}_${DAYS}d_${rname}_s${SEED}_*/DONE" > /dev/null; then
    echo "skip  ${POLICY} ${corpus} ratio=${ratio} (already done)"
    return 0
  fi

  local log="${LOGDIR}/${POLICY}_${corpus}_${DAYS}d_r${ratio}_s${SEED}.log"
  local start
  start=$(date +%s)
  if python3 run.py \
        --policy "$POLICY" --ratio "$ratio" \
        --corpus "$corpus" \
        --days "$DAYS" --horizon-days "$HORIZON" \
        --arrivals "$ARRIVALS" --packs-per-epoch "$PACKS" \
        --packing "$PACKING" \
        --trace "$TRACE" --trace-path "$TRACE_PATH" --tail "$TAIL" \
        --io-budget-gb "$BUDGET" --io-budget-shape "$SHAPE" --io-budget-amp "$AMP" \
        --seed "$SEED" \
        --out "$OUT" > "$log" 2>&1; then
    echo "ok    ${POLICY} ${corpus} ratio=${ratio}  $(( $(date +%s) - start ))s"
  else
    echo "FAIL  ${POLICY} ${corpus} ratio=${ratio}  see ${log}" >&2
    return 1
  fi
}
export -f run_one
export OUT LOGDIR POLICY DAYS HORIZON ARRIVALS PACKS SEED PACKING BUDGET SHAPE AMP TRACE TRACE_PATH TAIL

job_list=$(mktemp)
trap 'rm -f "$job_list"' EXIT
for corpus in $CORPUSES; do
  for ratio in $RATIOS; do
    echo "$corpus $ratio"
  done
done > "$job_list"

echo "=== ${POLICY} sweep: $(wc -l < "$job_list") runs, ${JOBS} parallel -> ${OUT}/"
started=$(date +%s)
xargs -a "$job_list" -P "$JOBS" -n 2 bash -c 'run_one "$0" "$1"'
status=$?
echo "=== finished in $(( $(date +%s) - started ))s"
if [ "$status" -ne 0 ]; then
  echo "some runs failed; see FAIL lines above, or re-run this script to retry" >&2
fi
exit "$status"
