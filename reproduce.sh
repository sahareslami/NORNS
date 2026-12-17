#!/usr/bin/env bash
# Reproduce the evaluation of the NORNS paper: run the simulations, then plot.
# The top-level README.md has a quick start; experiments/README.md explains
# each step.

set -uo pipefail
cd "$(dirname "$0")"

ALL_FIGURES="fig1,fig3,fig4,fig5,fig6,fig7,fig8,fig9,fig10"

SCALE=""            # set below: full, or one-corpus when -c is given
ONE_CORPUS=""
FIGURES="$ALL_FIGURES"
JOBS="${JOBS:-8}"
RESULTS="results"
PLOT_ONLY=0

# The Microsoft OneDrive trace is optional: when this file is absent, the
# OneDrive corpus is skipped and every figure is drawn from the Google
# corpuses alone.
ONEDRIVE_TRACE="data/microsoft/onedrive_events.csv"
GOOGLE_TRACE="data/google/object_deletion_events.csv"
GOOGLE_CORPUSES="A B C D"

usage() {
    cat <<'USAGE'
reproduce.sh [--scale SCALE] [--corpus A|B|C|D|onedrive] [--figures LIST]
             [--jobs N] [--out DIR] [--plot-only]

  -s, --scale SCALE   how much to simulate (default: full)
        full            every corpus, as in the paper. About 10.5 hours.
        fewer-objects   the four Google corpuses with 600 objects per day instead
                        of 2000 and a shorter survival horizon; gives the trends
                        of the paper, not its exact numbers. About 1h45.
        one-corpus      one corpus with the simulation parameters of the
                        paper; gives the paper's numbers for that corpus, for
                        every figure except Fig. 8. About 17 minutes for Corpus C.
  -c, --corpus X      the corpus of the one-corpus scale: A, B, C or D of the
                      Google trace, or onedrive (default: C, by far the fastest
                      to simulate); without -s, selects that scale. onedrive
                      produces Fig. 1, 4, 5, 6, 7 and 9 only: Fig. 3, 8 and 10
                      are drawn from the Google corpuses.
  -f, --figures LIST  comma-separated figures to produce (default: all)
        fig1    GC cost of threshold-based GC vs NORNS, all corpuses
        fig3    optimal GC threshold vs cost ratio, and over time
        fig4    survival functions of object lifetimes
        fig5    IO overhead vs storage overhead
        fig6    GC cost per corpus and cost ratio
        fig7    garbage percentage of containers when they are collected
        fig8    the cost ratio changes from 5 to 15 mid-run
        fig9    GC cost under lifetime-aware packing
        fig10   GC cost under fixed and weekly-varying IO budgets
  -j, --jobs N        simulations to run in parallel (default: 8)
  -o, --out DIR       where runs, logs and figures go (default: results)
      --plot-only     redraw the figures from the runs already in DIR
  -h, --help          show this message

Figure names are the figure numbers of the paper.
USAGE
}

die() { echo "reproduce.sh: $1" >&2; echo "Try 'reproduce.sh --help'." >&2; exit 2; }

while (( $# )); do
    case "$1" in
        --plot-only)  PLOT_ONLY=1; shift; continue ;;
        -h|--help)    usage; exit 0 ;;
    esac
    (( $# >= 2 )) || die "'$1' is not an option, or is missing its value"
    case "$1" in
        -s|--scale)   SCALE="$2" ;;
        -c|--corpus)  ONE_CORPUS="$2" ;;
        -f|--figures) FIGURES="$2" ;;
        -j|--jobs)    JOBS="$2" ;;
        -o|--out)     RESULTS="$2" ;;
        *)            die "unrecognized argument '$1'" ;;
    esac
    shift 2
done

# The default scale is full; -c alone asks for the one-corpus scale.
if [[ -z "$SCALE" ]]; then
    if [[ -n "$ONE_CORPUS" ]]; then SCALE="one-corpus"; else SCALE="full"; fi
fi
ONE_CORPUS="${ONE_CORPUS:-C}"

case "$SCALE" in
    one-corpus|fewer-objects|full) ;;
    *) die "--scale must be one-corpus, fewer-objects or full, not '$SCALE'" ;;
esac
[[ "$ONE_CORPUS" =~ ^([ABCD]|onedrive)$ ]] || die "--corpus must be A, B, C, D or onedrive, not '$ONE_CORPUS'"
[[ "$JOBS" =~ ^[1-9][0-9]*$ ]] || die "--jobs must be a positive number, not '$JOBS'"
[[ -n "$RESULTS" ]] || die "--out needs a directory"
for fig in ${FIGURES//,/ }; do
    [[ ",$ALL_FIGURES," == *",$fig,"* ]] || die "no such figure '$fig' (choose from $ALL_FIGURES)"
done
[[ -n "$FIGURES" ]] || die "--figures needs at least one figure"

if ! python3 -c "import numpy, pandas, pyarrow, matplotlib" 2> /dev/null; then
    echo "Missing Python dependencies. Install them with:  pip install -r requirements.txt"
    exit 1
fi

# ---------------------------------------------------------------- scale ----
# All scales simulate 1000 days, as the simulated storage system needs to
# reach steady state:
#   one-corpus     keeps the parameters of the paper and covers a single
#                  corpus. Corpus C is by far the cheapest one to simulate.
#   fewer-objects  covers the four Google corpuses with fewer objects. Its
#                  survival horizon ends shortly after the run instead of
#                  500 days after it.
#   full           is the paper.
# ARRIVALS is objects per packing round; there are two rounds per day.
DAYS=1000
CHANGE_DAY=$((DAYS / 2))
if [[ "$SCALE" == "fewer-objects" ]]; then
    HORIZON=1050
    ARRIVALS_MAIN=300           # main and ratio-change experiments
    ARRIVALS_LARGE=450          # packing and IO-budget experiments
    TAUS=$(python3 -c "print(' '.join(str(i/100) for i in range(1, 61)))")
else
    HORIZON=1500
    ARRIVALS_MAIN=1000
    ARRIVALS_LARGE=1500
    TAUS=$(python3 -c "print(' '.join(str(i/100) for i in range(1, 100)))")
fi
# The OneDrive corpus is part of the full scale, where it is skipped when its
# trace is absent, and is the whole of the one-corpus scale under -c onedrive.
RUN_ONEDRIVE=0
if [[ "$SCALE" == "full" ]]; then
    RUN_ONEDRIVE=1
elif [[ "$SCALE" == "one-corpus" && "$ONE_CORPUS" == "onedrive" ]]; then
    RUN_ONEDRIVE=1
    GOOGLE_CORPUSES=""
    [[ -f "$ONEDRIVE_TRACE" || "$PLOT_ONLY" -eq 1 ]] || die "--corpus onedrive needs $ONEDRIVE_TRACE, which was not found"
    # Fig. 3, 8 and 10 are drawn from the Google corpuses.
    kept=""
    for fig in ${FIGURES//,/ }; do
        case "$fig" in
            fig3|fig8|fig10) echo "$fig is drawn from the Google corpuses and is not produced with --corpus onedrive; skipping it." ;;
            *)               kept="${kept:+$kept,}$fig" ;;
        esac
    done
    FIGURES="$kept"
    [[ -n "$FIGURES" ]] || exit 0
elif [[ "$SCALE" == "one-corpus" ]]; then
    GOOGLE_CORPUSES="$ONE_CORPUS"
fi
# Daily GC IO budgets (GB) of the paper, set at 1.5x each corpus's
# unconstrained mean GC IO; they scale with the arrival rate.
declare -A IO_BUDGET_GB=( [A]=6.3 [B]=70.5 [C]=11.4 [D]=22.4 )
BUDGET_SCALE=$(python3 -c "print($ARRIVALS_LARGE / 1500)")

RUNS="$RESULTS/runs"
LOGS="$RESULTS/logs"
export JOBS DAYS HORIZON TAUS
FAILED=0

function wants() {      # wants fig1 fig5 ... -> true if any was requested
    for f in "$@"; do
        if [[ ",$FIGURES," == *",$f,"* ]]; then return 0; fi
    done
    return 1
}

function have_onedrive() { [[ -f "$ONEDRIVE_TRACE" ]]; }

# Threshold sweep + NORNS runs for every corpus, into one directory.
#   run_sweeps <name> <arrivals> <packing>
function run_sweeps() {
    local name="$1" arrivals="$2" packing="$3"
    local common=(OUT="$RUNS/$name" LOGDIR="$LOGS/$name" ARRIVALS="$arrivals" PACKING="$packing")

    if [[ -n "$GOOGLE_CORPUSES" ]]; then
        echo "### $name: Google corpuses ($GOOGLE_CORPUSES)"
        env "${common[@]}" CORPUSES="$GOOGLE_CORPUSES" TRACE=google TRACE_PATH="$GOOGLE_TRACE" \
            bash experiments/sweep_threshold.sh || FAILED=1
        env "${common[@]}" CORPUSES="$GOOGLE_CORPUSES" TRACE=google TRACE_PATH="$GOOGLE_TRACE" \
            bash experiments/sweep_norns.sh || FAILED=1
    fi

    if [[ "$RUN_ONEDRIVE" -eq 0 ]]; then
        :
    elif have_onedrive; then
        # Lifetimes are observed for ~90 days only; beyond that the trace is
        # extrapolated with the deletion rate of its final two weeks.
        echo "### $name: OneDrive corpus"
        env "${common[@]}" CORPUSES=onedrive TRACE=onedrive TRACE_PATH="$ONEDRIVE_TRACE" TAIL=constant_hazard \
            bash experiments/sweep_threshold.sh || FAILED=1
        env "${common[@]}" CORPUSES=onedrive TRACE=onedrive TRACE_PATH="$ONEDRIVE_TRACE" TAIL=constant_hazard \
            bash experiments/sweep_norns.sh || FAILED=1
    else
        echo "### $name: $ONEDRIVE_TRACE not found, skipping the OneDrive corpus"
    fi
}

# Run the command lines of a file in parallel, skipping finished runs.
#   run_jobs <file with one "<done-glob>|<log>|<run.py arguments>" per line>
function run_jobs() {
    xargs -a "$1" -P "$JOBS" -d '\n' -n 1 bash -c '
        IFS="|" read -r done_glob log args <<< "$0"
        if compgen -G "$done_glob" > /dev/null; then echo "skip  $args"; exit 0; fi
        mkdir -p "$(dirname "$log")"
        if python3 run.py $args > "$log" 2>&1; then echo "ok    $args"
        else echo "FAIL  $args  see $log" >&2; exit 1; fi' || FAILED=1
}

# THRESHOLD-ORACLE's threshold for a corpus at a ratio, from the main sweep.
function oracle_tau() {
    python3 experiments/results.py oracle-tau --runs "$RUNS/main" --corpus "$1" --ratio "$2"
}

# Fig. 8: NORNS is told about the new ratio at CHANGE_DAY; threshold-based GC
# keeps the threshold that was optimal for the old ratio (§5.5).
function ratio_change() {
    local out="$RUNS/ratio_change" jobs
    jobs=$(mktemp)
    local common="--days $DAYS --horizon-days $HORIZON --arrivals $ARRIVALS_MAIN --packs-per-epoch 2 --packing fcfs --seed 42 --trace-path $GOOGLE_TRACE --out $out"
    for c in A B; do
        local tau
        tau=$(oracle_tau "$c" 5) || { echo "FAIL  no main sweep for $c" >&2; FAILED=1; continue; }
        echo "${out}/norns_w_${c}_${DAYS}d_r5.0_s42_*/DONE|$LOGS/ratio_change/norns_w_${c}.log|--policy norns_w --ratio 5 --ratio-at ${CHANGE_DAY}:15 --corpus $c $common" >> "$jobs"
        echo "${out}/threshold_${c}_${DAYS}d_tau${tau}_s42_*/DONE|$LOGS/ratio_change/threshold_${c}.log|--policy threshold --tau $tau --corpus $c $common" >> "$jobs"
    done
    echo "### ratio_change: ratio 5 -> 15 at day $CHANGE_DAY, Corpus A and B"
    run_jobs "$jobs"; rm -f "$jobs"
}

# Fig. 10: both policies under a daily GC IO budget, fixed (amplitude 0) and
# swinging +-30% over the week (amplitude 0.3) around the same mean.
function io_budget() {
    local jobs
    jobs=$(mktemp)
    for c in $GOOGLE_CORPUSES; do
        local tau budget
        tau=$(oracle_tau "$c" 10) || { echo "FAIL  no main sweep for $c" >&2; FAILED=1; continue; }
        budget=$(python3 -c "print(round(${IO_BUDGET_GB[$c]} * $BUDGET_SCALE, 4))")
        for amp in 0 0.3; do
            local out="$RUNS/io_budget/${c}_amp${amp}"
            local common="--corpus $c --days $DAYS --horizon-days $HORIZON --arrivals $ARRIVALS_LARGE --packs-per-epoch 2 --packing fcfs --seed 42 --trace-path $GOOGLE_TRACE --io-budget-gb $budget --io-budget-shape weekly --io-budget-amp $amp --out $out"
            echo "${out}/norns_w_*/DONE|$LOGS/io_budget/norns_w_${c}_amp${amp}.log|--policy norns_w --ratio 10 $common" >> "$jobs"
            echo "${out}/threshold_*/DONE|$LOGS/io_budget/threshold_${c}_amp${amp}.log|--policy threshold --tau $tau $common" >> "$jobs"
        done
    done
    echo "### io_budget: fixed and weekly-varying GC IO budgets, Google corpuses"
    run_jobs "$jobs"; rm -f "$jobs"
}

# ----------------------------------------------------------- experiments ----
if [[ "$PLOT_ONLY" -eq 0 ]]; then
    echo "Scale: $SCALE (corpuses: $(echo $GOOGLE_CORPUSES $([[ "$RUN_ONEDRIVE" -eq 1 ]] && have_onedrive && echo onedrive)); $DAYS days, $((2 * ARRIVALS_MAIN)) objects/day, $(wc -w <<< "$TAUS") thresholds), $JOBS parallel jobs"
    started=$(date +%s)
    # The ratio-change and IO-budget experiments take THRESHOLD-ORACLE's
    # threshold from the main sweep, so they need it as well.
    if wants fig1 fig3 fig5 fig6 fig7 fig8 fig10; then
        run_sweeps main "$ARRIVALS_MAIN" fcfs
    fi
    if wants fig9; then
        run_sweeps packing "$ARRIVALS_LARGE" cohort
    fi
    if wants fig8 && [[ "$SCALE" != "one-corpus" ]]; then
        ratio_change
    fi
    if wants fig10; then
        io_budget
    fi
    echo "Simulations finished in $(( $(date +%s) - started ))s"
    if [[ "$FAILED" -ne 0 ]]; then
        echo "Some simulations failed (see the FAIL lines above and $LOGS/)."
        echo "Re-run the same command to retry them; finished runs are skipped."
        exit 1
    fi
fi

# ---------------------------------------------------------------- plots ----
if wants fig8 && [[ ! -d "$RUNS/ratio_change" ]]; then
    echo "Fig. 8 needs Corpus A and B and is not produced at the one-corpus scale; skipping it."
    FIGURES=$(sed 's/fig8//; s/,,/,/; s/^,//; s/,$//' <<< "$FIGURES")
    [[ -z "$FIGURES" ]] && exit 0
fi
python3 experiments/plot.py --results "$RESULTS" -f ${FIGURES//,/ } || exit 1
echo "Figures are in $RESULTS/figures/"
