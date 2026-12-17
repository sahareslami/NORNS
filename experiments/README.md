# Reproducing the Evaluation Step by Step
`reproduce.sh` is a thin wrapper: it launches the simulations and then plots
the figures of the paper. This guide walks through the same steps one at a
time, for readers who want to run only part of the evaluation, change a
parameter, or find out where a run went wrong. It is not needed to reproduce
the results. Every command is run from the root of the repository.

The guide has four steps, followed by a reference section:

1. [Set up and check](#step-1-set-up-and-check)
2. [Run the simulations](#step-2-run-the-simulations)
3. [Draw the figures](#step-3-draw-the-figures)
4. [Check the numbers](#step-4-check-the-numbers)

## Before You Start
`reproduce.sh` runs at one of three scales, selected with `-s`; without it,
the `full` scale runs. They differ
in how much they simulate and therefore in how long they take:

| Scale | Command | Time on 8 cores | CPU time |
| --- | --- | --- | --- |
| `full` (default) | `bash reproduce.sh` | about 10.5 hours | about 46 CPU-hours |
| `fewer-objects` | `bash reproduce.sh -s fewer-objects` | about 105 minutes | about 9.5 CPU-hours |
| `one-corpus`, Corpus C | `bash reproduce.sh -s one-corpus` | about 17 minutes | about 95 CPU-minutes |
| `one-corpus`, Corpus A, B or D | `bash reproduce.sh -c A` | about 3 hours for A or D, about 4 hours for B | 10 to 14 CPU-hours |
| `one-corpus`, OneDrive | `bash reproduce.sh -c onedrive` | about 3.5 hours | about 11 CPU-hours |

A full-scale threshold run takes from 15 seconds to a few minutes, with rare
runs at very low thresholds taking up to 40 minutes; a full-scale NORNS run
takes from 3 minutes (Corpus C) to about 70 minutes. Most of the time of the
full evaluation goes to the main and packing experiments, and no experiment
can finish faster than its slowest run.

Each full-scale simulation uses up to about 4GB of RAM, which bounds how far
`-j` can be raised. The `full` scale needs a machine with 8 or more cores and
32GB of RAM. The `one-corpus` evaluation saves about 80MB.

[What each scale changes](#what-each-scale-changes) lists the parameters of
the three scales.

## Step 1: Set Up and Check
The simulator is pure Python and needs no build step. Install the
dependencies:
```bash
pip install -r requirements.txt
```
Optionally, check the installation with the test suite (a few seconds) and a
short simulation (about a minute):
```bash
python3 -m pytest tests/ -q
bash examples/single_run.sh
```

## Step 2: Run the Simulations
Every simulation is one invocation of `run.py`, which writes one directory per
run. There are two kinds of runs:
- **threshold** runs (`--policy threshold --tau T`) collect a container once
  its garbage fraction reaches the threshold T. A sweep over thresholds
  1%–99% provides both baselines: the runs at 5%–10% are the
  garbage-limiting-thresholds, and the cheapest run of the sweep for a given
  IO-storage-cost-ratio is THRESHOLD-ORACLE.
- **NORNS** runs (`--policy norns_w`), one per IO-storage-cost-ratio.

The storage and IO halves of the GC cost are recorded separately, so one
threshold run serves every ratio: the cost is computed at plotting time. The
[GC policies](#gc-policies) and the [options of `run.py`](#options-of-runpy)
are described in the reference section.

`reproduce.sh` runs four experiments. All use a 1000-day run, a 1500-day
lifetime-model horizon, two packing rounds per day and seed 42.

| Experiment | Output directory | Runs | Used by |
|---|---|---|---|
| Main: FCFS packing, 1000 objects per packing round, every corpus | `runs/main` | 99 thresholds + 3 ratios per corpus | Fig. 1, 3, 5, 6, 7 |
| Lifetime-aware (cohort) packing, 1500 objects per round, every corpus | `runs/packing` | 99 thresholds + 3 ratios per corpus | Fig. 9 |
| Ratio change: the ratio goes from 5 to 15 at day 500, Corpus A and B | `runs/ratio_change` | 2 per corpus | Fig. 8 |
| IO budget: daily GC IO cap, fixed and swinging ±30% over the week, 1500 objects per round, Google corpuses | `runs/io_budget` | 4 per corpus | Fig. 10 |

Figure 4 is drawn from the trace alone and needs no simulation.

The main and packing experiments use the two sweep scripts,
`experiments/sweep_threshold.sh` and `experiments/sweep_norns.sh`, which are
configured through environment variables. Both run `JOBS` simulations in
parallel (default 8), write one log per run under `results/logs`, and skip the
runs that already finished, so they are safe to interrupt and re-run.

### 2.1 Main
FCFS packing with 1000 objects per packing round, on every corpus. It feeds
Fig. 1, 3, 5, 6 and 7, and the ratio-change and IO-budget experiments read
THRESHOLD-ORACLE's thresholds from it, so it runs first.

The defaults of the sweep scripts are this experiment on the Google corpuses:
```bash
bash experiments/sweep_threshold.sh       # 396 runs -> results/runs/main
bash experiments/sweep_norns.sh           #  12 runs -> results/runs/main
```
The OneDrive corpus is added to the same directory. Its lifetimes are observed
for 75 days only, so the trace is extrapolated with the deletion rate of
its final two weeks (`TAIL=constant_hazard`):
```bash
OD="CORPUSES=onedrive TRACE=onedrive TRACE_PATH=data/microsoft/onedrive_events.csv TAIL=constant_hazard"
env $OD bash experiments/sweep_threshold.sh
env $OD bash experiments/sweep_norns.sh
```

### 2.2 Lifetime-aware packing
Lifetime-aware (cohort) packing with 1500 objects per packing round, on every
corpus. It feeds Fig. 9.

It repeats the four commands of the main experiment with three more
variables:
```bash
P="OUT=results/runs/packing PACKING=cohort ARRIVALS=1500"
env $P bash experiments/sweep_threshold.sh
env $P bash experiments/sweep_norns.sh
env $P $OD bash experiments/sweep_threshold.sh
env $P $OD bash experiments/sweep_norns.sh
```

### 2.3 Ratio change
The IO-storage-cost-ratio goes from 5 to 15 at day 500, on Corpus A and B. It
feeds Fig. 8 and needs the main experiment.

NORNS starts at ratio 5 and is told about the new ratio on day 500. The
threshold-based baseline keeps the threshold that was optimal for ratio 5, which
`reproduce.sh` reads from the main sweep:
```bash
tau=$(python3 experiments/results.py oracle-tau --runs results/runs/main --corpus A --ratio 5)
C="--corpus A --days 1000 --horizon-days 1500 --arrivals 1000 --out results/runs/ratio_change"
python3 run.py --policy norns_w --ratio 5 --ratio-at 500:15 $C
python3 run.py --policy threshold --tau $tau $C
```
and likewise for Corpus B: 2 runs per corpus.

### 2.4 IO budget
A cap on the daily GC IO, with 1500 objects per packing round, on the Google
corpuses. It feeds Fig. 10 and needs the main experiment.

Each Google corpus gets a daily GC IO budget of 1.5× its unconstrained mean GC
IO: 6.3, 70.5, 11.4 and 22.4 GB per day for Corpus A, B, C and D. Both policies
run under that budget, once fixed (`--io-budget-amp 0`) and once swinging ±30%
over the week around the same mean (`--io-budget-amp 0.3`). The threshold-based baseline
uses THRESHOLD-ORACLE's threshold for ratio 10 from the main sweep:
```bash
tau=$(python3 experiments/results.py oracle-tau --runs results/runs/main --corpus A --ratio 10)
C="--corpus A --days 1000 --horizon-days 1500 --arrivals 1500 --io-budget-gb 6.3 --io-budget-shape weekly --io-budget-amp 0.3 --out results/runs/io_budget/A_amp0.3"
python3 run.py --policy norns_w --ratio 10 $C
python3 run.py --policy threshold --tau $tau $C
```
That is 4 runs per corpus: two policies, each under the fixed and the
weekly-varying budget.

## Step 3: Draw the Figures
Once the simulations are done, the figures are drawn with
```bash
python3 experiments/plot.py
```
which reads `results/runs` and writes one pdf per figure to
`results/figures` (`--format png` for images, `-f` for a subset). It also prints the numbers quoted in the text: NORNS's cost reduction
per corpus and ratio, and the median garbage percentage at GC.

| Figure | File | Experiment |
| --- | --- | --- |
| 1 | `gc_cost_overview_(Fig_1).pdf` | main |
| 3 | `optimal_threshold_vs_ratio_(Fig_3_top).pdf`, `optimal_threshold_over_time_(Fig_3_bottom).pdf` | main |
| 4 | `survival_functions_(Fig_4).pdf` | none (trace only) |
| 5 | `io_vs_storage_tradeoff_(Fig_5).pdf` | main |
| 6 | `gc_cost_(Fig_6).pdf` | main |
| 7 | `garbage_at_gc_(Fig_7).pdf` | main |
| 8 | `ratio_change_(Fig_8).pdf` | ratio change |
| 9 | `gc_cost_lifetime_aware_packing_(Fig_9).pdf` | packing |
| 10 | `gc_cost_io_budget_(Fig_10).pdf` | IO budget |

Figure 2 and Table 1 of the paper are not experimental.

## Step 4: Check the Numbers
The simulator is deterministic: the same seed gives identical output. The
`one-corpus` and `full` scales therefore give the numbers of the paper
exactly, and the `fewer-objects` scale gives its trends. The numbers below are
among those `plot.py` prints.

### The one-corpus scale
The numbers are those of the paper for the corpus that was run. For Corpus C,
the default corpus of this scale:

| Result | NORNS vs THRESHOLD-ORACLE, Corpus C |
| --- | --- |
| GC cost at ratio 5, 10, 15 (Fig. 6) | 15.7%, 7.5%, 2.7% lower (8.6% on average) |
| With lifetime-aware packing (Fig. 9) | 16.0%, 11.6%, 5.4% lower (11.0% on average) |
| Under a fixed / weekly-varying IO budget, ratio 10 (Fig. 10) | 12.9% / 12.3% lower |

THRESHOLD-ORACLE's thresholds are 2%, 4% and 6% (Fig. 3). The ratio-change
experiment (Fig. 8) uses Corpus A and B and is not part of the one-corpus scale.

`bash reproduce.sh -c onedrive` runs the OneDrive corpus alone: the main and
packing experiments, for Fig. 1, 4, 5, 6, 7 and 9. Fig. 3, 8 and 10 are drawn
from the Google corpuses and are skipped.

### The fewer-objects scale
NORNS's improvement over THRESHOLD-ORACLE grows with the number of objects,
so at this scale it is somewhat smaller than in the paper:

| NORNS vs THRESHOLD-ORACLE | Corpus A | Corpus B | Corpus C | Corpus D |
| --- | --- | --- | --- | --- |
| GC cost, average over ratios 5, 10, 15 (Fig. 6) | 2.2% lower | 19.5% lower | 7.6% lower | 4.2% lower |
| The same in the paper | 3.7% | 19.7% | 8.6% | 6.2% |
| With lifetime-aware packing, average (Fig. 9) | 2.1% lower | 18.9% lower | 6.1% lower | 5.4% lower |
| Under a fixed IO budget, ratio 10 (Fig. 10) | 1.7% lower | 21.1% lower | 13.2% lower | 2.9% lower |
| Under a weekly-varying IO budget, ratio 10 (Fig. 10) | 1.8% lower | 20.5% lower | 11.0% lower | 3.4% lower |

THRESHOLD-ORACLE's thresholds in the main experiment are within two points of
the paper's.

### The full scale
The numbers are those of the paper for every corpus. Averaged over ratios 5,
10 and 15, NORNS's GC cost is 3.7%, 19.7%, 8.6%, 6.2% and 6.0% lower than
THRESHOLD-ORACLE's on Corpus A, B, C, D and OneDrive (Fig. 6). The
[claims](../README.md#claims) in the main README list the expected result of
every other figure.

## Reference
### GC policies
The evaluation compares three GC policies (§5.1 of the paper). GC cost is the
storage cost of retaining garbage plus the IO cost of collecting it, with IO
priced at the IO-storage-cost-ratio.

- **NORNS**: the GC scheme of the paper (§4); per container, it collects now or defers to the epoch that minimizes the GC cost.
- **Garbage-limiting-threshold**: threshold-based GC as deployed today, collecting a container at a fixed garbage fraction of 5% to 10%.
- **THRESHOLD-ORACLE**: threshold-based GC with the cheapest threshold for each corpus and ratio, picked after the fact; unattainable in practice.

The figures label these policies "Norns", "Practical Threshold" and
"Threshold_Oracle".

### Options of `run.py`
`run.py` runs one simulation. Its defaults are the parameters of the main
experiment of the paper.

| Option | Default | Meaning |
| --- | --- | --- |
| `--policy` | `norns_w` | GC policy: `norns_w` (NORNS) or `threshold` |
| `--tau` | none | GC threshold as a garbage fraction (`threshold` policy only) |
| `--ratio` | 10 | IO-storage-cost-ratio (the paper uses 5, 10 and 15) |
| `--ratio-at` | none | change the ratio mid-run, e.g. `500:15` (day:new ratio) |
| `--corpus` | `A` | `A`, `B`, `C` or `D` of the Google trace, or `onedrive` |
| `--days` | 1000 | simulated days; one GC epoch is one day |
| `--horizon-days` | 1500 | horizon H of the survival estimates, in days |
| `--window` | 0 | NORNS lookahead in epochs; 0 means up to the horizon |
| `--arrivals` | 1000 | objects created per packing round |
| `--packs-per-epoch` | 2 | packing rounds per day |
| `--packing` | `fcfs` | `fcfs`, or `cohort` for lifetime-aware packing |
| `--io-budget-gb` | 0 | mean GC IO allowed per day, in GB; 0 means no budget |
| `--io-budget-shape` | `fixed` | `fixed`, or `weekly` for a budget varying over the week |
| `--io-budget-amp` | 0 | size of the weekly variation; 0.3 means ±30% |
| `--trace` | `google` | trace format: `google` or `onedrive` |
| `--trace-path` | Google | the trace file |
| `--tail` | `immortal` | OneDrive only: survival beyond the observed ages |
| `--seed` | 42 | random seed; the same seed gives identical output |
| `--out` | `runs` | directory in which the run directory is created |
| `--check-invariants` | off | verify the simulation state every day (slow) |

### What each scale changes
All scales simulate 1000 days with seed 42, and the ratio change is always on
day 500.

| | `one-corpus` | `fewer-objects` | `full` |
| --- | --- | --- | --- |
| Corpuses | one corpus: C unless `-c` selects another Google corpus or `onedrive` | the four Google corpuses | every corpus |
| Experiments | main, packing and IO budget (no IO budget with `-c onedrive`) | all four | all four |
| Objects per packing round, main and ratio change | 1000 | 300 | 1000 |
| Objects per packing round, packing and IO budget | 1500 | 450 | 1500 |
| IO budgets | as in the paper | scaled down by the same factor as the objects | as in the paper |
| Survival horizon | 1500 days | 1050 days | 1500 days |
| Threshold sweep | 1%–99% | 1%–60% | 1%–99% |

### Output
Everything is saved in the `results` folder (or the one given with `-o`):
```
results/
    figures/                      the figures listed above
    logs/<experiment>/            the terminal output of every simulation
    runs/<experiment>/<run>/      the data of every simulation
```
The experiments are `main`, `packing`, `ratio_change` and `io_budget`. A run
directory is named after its policy, corpus, length, threshold or ratio, and
seed, followed by a hash of its full configuration, e.g.
`threshold_C_1000d_tau0.05_s42_30b88e415358`. It holds:

| File | Content |
| --- | --- |
| `manifest.json` | the full configuration of the run and the git commit of the code |
| `summary.json` | totals of the run: GC cost, IO overhead, mean storage overhead, containers collected |
| `daily.csv` | one row per day: bytes written, deleted, rewritten and reclaimed, live and garbage bytes, containers, GC IO spent |
| `collections.parquet` | one row per collected container: when it was created and collected, and its live and garbage bytes at collection |
| `composition.parquet` | the live bytes of each collected container, per size bucket and day of creation |
| `DONE` | written last; marks the run as finished, so that it is skipped when the evaluation is re-run |

The figures are drawn from these files only. The storage and IO parts of the
GC cost are saved separately, so the cost of a run can be computed for any
IO-storage-cost-ratio without re-running it.
