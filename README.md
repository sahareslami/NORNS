# NORNS

<p align="center">
NORNS is a self-tuning garbage collection (GC) scheme for cloud object storage
systems. It uses object lifetime distributions to decide, per container, when
collecting it minimizes the total GC cost: the storage cost of retaining
garbage plus the IO cost of cleaning it.
</p>

This repository contains the trace-driven GC simulator, the NORNS
implementation, the threshold-based baselines, the traces, and the scripts
that reproduce the evaluation of the paper *NORNS: Reducing the Cost of
Garbage in Cloud Object Storage Systems* (FAST '27). The accepted submission is
included as [paper/norns_fast27_submission.pdf](paper/norns_fast27_submission.pdf);
section and figure numbers in this repository refer to it.

## Traces
The evaluation is driven by object survival statistics from four production
corpuses at Google (OrgX in the submitted paper; Corpora A to D), stored in
`data/google/object_deletion_events.csv`.

The paper also uses a one-day trace of object creation and deletion requests
from Microsoft OneDrive (OrgY in the submitted paper), stored in
`data/microsoft/onedrive_events.csv`.

The [trace README](data/README.md) describes how both traces were collected
and what their columns mean.

## Getting Started Instructions
These steps check that the artifact works. They take less than 30 minutes on a
machine with 8 cores.

Requirements: Python 3.10 or newer, and Bash with GNU coreutils and findutils.
The package versions are pinned in `requirements.txt`. To use Docker instead,
see [With Docker](#with-docker).

**1. Install** (about a minute):
```bash
git clone https://github.com/sahareslami/NORNS.git
cd NORNS
pip install -r requirements.txt
```

**2. Run the tests and a small example** (less than a minute):
```bash
python3 -m pytest tests/ -q
bash examples/single_run.sh
```
All 9 tests should pass. The example runs one short simulation per policy and
ends with their GC costs: `6.485e+11` for NORNS (`norns_w`) and `1.023e+12` for
a 10% threshold.

**3. Reproduce the results of one corpus** (about 17 minutes):
```bash
bash reproduce.sh -s one-corpus
```
This runs Corpus C, the fastest corpus, with the parameters of the paper and
draws every figure except Fig. 8 in `results/figures`. In the output under
`fig6`, NORNS's GC cost should be 15.7%, 7.5% and 2.7% lower than
THRESHOLD-ORACLE's at IO-storage-cost-ratios 5, 10 and 15.

## Detailed Instructions
### Full evaluation
```bash
bash reproduce.sh
```
This reproduces all the results of the paper. It takes about 10.5 hours and
needs a machine with 8 or more cores and 32GB of RAM. The figures are saved in
`results/figures`, numbered to match the paper, and the numbers behind them are
printed at the end of the run. The
[step-by-step guide](experiments/README.md#output) describes everything else
that is saved.

An interrupted evaluation can be resumed: running the same command again skips
the simulations that finished. `bash reproduce.sh --help` lists every option.

### Claims
The simulator is deterministic, so the full evaluation should give exactly the
numbers below. "Lower" compares the GC cost of NORNS with that of
THRESHOLD-ORACLE, averaged over the IO-storage-cost-ratios 5, 10 and 15 unless
a ratio is given.

| Claim | Where | Expected result |
| --- | --- | --- |
| **C1.** NORNS improves both IO and storage overhead over any static threshold. | §5.2, Fig. 5 | The NORNS points lie to the lower left of the threshold curve in every corpus. |
| **C2.** NORNS has a lower GC cost than the best static threshold. | §5.4, Fig. 1 and 6 | 8.8% lower on average: 3.7% (A), 19.7% (B), 8.6% (C), 6.2% (D), 6.0% (OneDrive). |
| **C3.** NORNS has a lower GC cost than the thresholds used in practice (5% to 10%). | §5.4, Fig. 1 and 6 | From about 22% lower (C) to 56% lower (OneDrive). |
| **C4.** No single threshold suits every corpus and ratio. | §3.2 and §5.3, Fig. 3 | The best threshold ranges from 2% (C) to 32% (B). |
| **C5.** NORNS collects containers at different garbage levels instead of at one threshold. | §5.4, Fig. 7 | The distribution of NORNS is spread out, most clearly in Corpus B; that of THRESHOLD-ORACLE peaks at its threshold. |
| **C6.** NORNS adapts to a change of the ratio without tuning. | §5.5, Fig. 8 | When the ratio rises from 5 to 15 on day 500, the storage overhead of NORNS rises from about 7% to 12% (A) and 8% to 13% (B), and its GC cost stays below that of THRESHOLD-ORACLE. |
| **C7.** NORNS keeps its advantage under lifetime-aware packing. | §5.6, Fig. 9 | 9.7% lower on average: 3.3% (A), 20.9% (B), 11.0% (C), 8.2% (D), 4.8% (OneDrive). |
| **C8.** NORNS keeps its advantage under a limited IO budget. | §5.7, Fig. 10 | At ratio 10, 10.5% lower on average with a fixed budget (A 3.5%, B 21.4%, C 12.9%, D 4.3%) and 10.2% lower with a varying one (A 3.4%, B 20.9%, C 12.3%, D 4.3%). |

Two notes for comparing the artifact with the paper:
- The overhead of NORNS (§5.8) is an analytical argument, so no experiment
  corresponds to it.
- The submitted paper says that the OneDrive trace observes lifetimes of up to
  roughly 90 days. The oldest deleted object in the trace is 75 days old.

### Scales
The full evaluation can be replaced by a shorter one. `reproduce.sh` runs at one
of three scales, selected with `-s`:

| Scale | Flag | What it runs | Time (8 cores) |
| --- | --- | --- | --- |
| `full` (default) | `-s full`, or no flag | Every corpus, the four Google corpuses and OneDrive, as in the paper. | about 10.5 hours |
| `fewer-objects` | `-s fewer-objects` | The four Google corpuses with fewer objects per day. Reproduces the trends of every figure; NORNS's improvement is somewhat smaller than in the paper. | about 1 hour 45 minutes |
| `one-corpus` | `-s one-corpus` | One corpus with the parameters of the paper. Corpus C is the default; `-c A\|B\|D\|onedrive` selects another. Reproduces the paper's numbers for that corpus, for every figure except Fig. 8. | about 17 minutes for Corpus C; 3 to 4 hours for A, B, D or OneDrive |

The other corpuses of the `one-corpus` scale are selected with `-c`, e.g.
`bash reproduce.sh -c A`. `bash reproduce.sh -c onedrive` produces Fig. 1, 4, 5,
6, 7 and 9 only: Fig. 3, 8 and 10 are drawn from the Google corpuses.

To keep the results of several runs apart, give each its own folder with
`-o`, e.g. `bash reproduce.sh -c A -o results_A`.

### Step by step
The [step-by-step guide](experiments/README.md) explains what `reproduce.sh`
does, which experiment produces which figure, and how to run each step
manually. It also lists the numbers to expect at the smaller scales.

### With Docker
The same evaluation runs in a container, with the results written to a
`results` folder on the host:
```bash
docker build -t norns .
mkdir -p results
docker run --rm --user "$(id -u):$(id -g)" -v "$(pwd)/results:/norns/results" norns
```
`mkdir` and `--user` make the results belong to you instead of root. Anything
after the image name goes to `reproduce.sh`: without arguments the full
evaluation runs, and `norns -s one-corpus` runs step 3 of the
[Getting Started Instructions](#getting-started-instructions). Step 2 is:
```bash
docker run --rm --entrypoint python3 norns -m pytest tests/ -q
docker run --rm --entrypoint bash norns examples/single_run.sh
```

## Nomenclature
Some names in the code differ from the terms of the paper:

| In the code | In the paper |
| --- | --- |
| `--policy norns_w` | NORNS |
| `--policy threshold`, `--tau` | threshold-based GC, the GC threshold |
| `--ratio` | the IO-storage-cost-ratio |
| `ContinuationTable`, `W` | the legacy cost table, L_b(a) (Eq. 3) |
| `--window` | the lookahead |
| `--packing cohort` | lifetime-aware packing (§5.6) |
| corpus `onedrive` | OrgY |

## Using the Simulator
`run.py` runs a single simulation:
```bash
python3 run.py --policy norns_w   --corpus A --days 1000 --ratio 10
python3 run.py --policy threshold --corpus A --days 1000 --tau 0.10 --ratio 10
```
The output lands in `runs/<run name>/`: `manifest.json` (the full
configuration and seed), `daily.csv` (per-day flows and levels),
`collections.parquet` (one row per collected container) and `summary.json`.
`python3 run.py -h` lists every option. The `examples/single_run.sh` script
runs one short simulation per policy and prints their GC cost.

The tests are run with
```bash
python3 -m pytest tests/ -q
```
They cover determinism (same seed, identical output), byte conservation, the
threshold policy's invariant, and the NORNS dynamic program against
brute-force schedule enumeration.

## Layout
```
reproduce.sh             reproduces the evaluation: simulations, then figures
run.py                   runs one simulation
norns/                   the simulator
    config.py            SimConfig: every knob of a run; its hash names the run
    lifetime.py          per-size-bucket lifetime model fitted from a trace
    traces.py            Google trace loader
    traces_onedrive.py   Microsoft OneDrive trace loader
    workload.py          frozen arrival/death stream, identical for all policies
    state.py             objects, containers and their composition
    policies/            GC policies: threshold, norns_w (NORNS)
    packing/             packing policies: fcfs, cohort (lifetime-aware)
    engine.py            the simulation loop
    metrics.py           per-day metrics and the collection log
experiments/             sweep scripts, analysis and plotting
    README.md            what reproduce.sh does, and how to do it step by step
    trace_analyzer.py    statistics and figures of the Google trace
    trace_analyzer_onedrive.py
                         the same for the OneDrive trace
paper/                   the accepted submission
data/                    the traces
    README.md            how the traces were collected and their format
examples/                a minimal simulation
tests/                   the test suite
```

## License
MIT; see [LICENSE](LICENSE).
