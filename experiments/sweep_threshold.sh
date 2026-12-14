#!/usr/bin/env bash
# Threshold sweep: one run per (corpus, threshold). The cheapest threshold of
# a sweep, picked at analysis time, is THRESHOLD-ORACLE.
#
# The IO-storage-cost-ratio is NOT a simulation dimension here (the threshold
# policy never reads it), so one run per (corpus, threshold) serves every
# ratio at analysis time.
#
# Configured through environment variables (defaults = the paper's main
# experiment). OUT must be the directory the matching sweep_norns.sh writes
# to, and both must be given the same settings, so that threshold-based GC and
# NORNS are compared on the same workload:
#
#   OUT=results/runs/main ./experiments/sweep_threshold.sh
#   OUT=results/runs/packing PACKING=cohort ARRIVALS=1500 ./experiments/sweep_threshold.sh
#
# Safe to interrupt and re-run: completed runs are skipped via the DONE marker.

set -uo pipefail
cd "$(dirname "$0")/.."

CORPUSES="${CORPUSES:-A B C D}"
TAUS="${TAUS:-$(python3 -c "print(' '.join(str(i/100) for i in range(1, 100)))")}"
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
  local corpus="$1" tau="$2"
  # tau must be rendered exactly as Python's str(float) does (0.1, not 0.10)
  # for this glob to match the run directory name.
  if compgen -G "${OUT}/threshold_${corpus}_${DAYS}d_tau${tau}_s${SEED}_*/DONE" > /dev/null; then
    echo "skip  ${corpus} tau=${tau} (already done)"
    return 0
  fi

  local log="${LOGDIR}/threshold_${corpus}_${DAYS}d_tau${tau}_s${SEED}.log"
  local start
  start=$(date +%s)
  if python3 run.py \
        --policy threshold --tau "$tau" \
        --corpus "$corpus" \
        --days "$DAYS" --horizon-days "$HORIZON" \
        --arrivals "$ARRIVALS" --packs-per-epoch "$PACKS" \
        --packing "$PACKING" \
        --trace "$TRACE" --trace-path "$TRACE_PATH" --tail "$TAIL" \
        --io-budget-gb "$BUDGET" --io-budget-shape "$SHAPE" --io-budget-amp "$AMP" \
        --seed "$SEED" \
        --out "$OUT" > "$log" 2>&1; then
    echo "ok    ${corpus} tau=${tau}  $(( $(date +%s) - start ))s"
  else
    echo "FAIL  ${corpus} tau=${tau}  see ${log}" >&2
    return 1
  fi
}
export -f run_one
export OUT LOGDIR DAYS HORIZON ARRIVALS PACKS SEED PACKING BUDGET SHAPE AMP TRACE TRACE_PATH TAIL

# Shuffled so the slow low-threshold runs spread across workers.
job_list=$(mktemp)
trap 'rm -f "$job_list"' EXIT
for corpus in $CORPUSES; do
  for tau in $TAUS; do
    echo "$corpus $tau"
  done
done | shuf > "$job_list"

echo "=== threshold sweep: $(wc -l < "$job_list") runs, ${JOBS} parallel -> ${OUT}/"
started=$(date +%s)
xargs -a "$job_list" -P "$JOBS" -n 2 bash -c 'run_one "$0" "$1"'
status=$?
echo "=== finished in $(( $(date +%s) - started ))s"
if [ "$status" -ne 0 ]; then
  echo "some runs failed; see FAIL lines above, or re-run this script to retry" >&2
fi
exit "$status"
