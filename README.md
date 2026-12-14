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
Garbage in Cloud Object Storage Systems*.

## Traces
The evaluation is driven by object survival statistics of four production
corpuses at Google (Corpus A to D in the paper), in
`data/google/object_deletion_events.csv`. The
[trace README](data/README.md) describes how the trace was collected and
what its columns mean. `python3 experiments/trace_analyzer.py` prints its
statistics and draws its survival functions and size distributions.

The paper also uses a trace of Microsoft OneDrive (OrgY in the paper), in
`data/microsoft/onedrive_events.csv`: the object creation and deletion
requests of one day. The [trace README](data/README.md) describes it as well,
and `python3 experiments/trace_analyzer_onedrive.py` prints its statistics and
draws its survival functions and size distribution.

## Reproducibility
### Quick start
```bash
git clone https://github.com/sahareslami/NORNS.git
cd NORNS
pip install -r requirements.txt
bash reproduce.sh
```
This runs the full evaluation. It takes about 12 hours on 8 cores to
reproduce the results of the paper, creating a directory `results` with the
figures in `results/figures`. The figures are numbered to match the paper; the
[step-by-step guide](experiments/README.md#output) describes everything else
that is saved. To check the code faster, two smaller scales are provided.

Requirements: Python 3.10 or newer, and Bash with GNU coreutils and
findutils. The package versions are pinned in `requirements.txt`.

### Scales
`reproduce.sh` runs at one of three scales, selected with `-s`:

| Scale | Flag | What it runs | Time (8 cores) |
| --- | --- | --- | --- |
| `full` (default) | `-s full`, or no flag | Every corpus, as in the paper. | about 12 hours |
| `fewer-objects` | `-s fewer-objects` | The four Google corpuses with fewer objects per day. Reproduces the trends of every figure; NORNS's improvement is somewhat smaller than in the paper. | about 1 hour 45 minutes |
| `one-corpus` | `-s one-corpus` | One corpus with the parameters of the paper. Corpus C is the default; `-c A\|B\|D\|onedrive` selects another. Reproduces the paper's numbers for that corpus, for every figure except Fig. 8. | about 17 minutes for Corpus C; 3 to 4 hours for A, B or D |

Corpus C is the default of the `one-corpus` scale because it is by far the
fastest to simulate: about 17 minutes are enough to test the code and
reproduce the paper's numbers for one corpus, with
`bash reproduce.sh -s one-corpus`. The other corpuses run the same way, e.g.
`bash reproduce.sh -c A`, but take longer: about 3 hours for Corpus A or D
and about 4 hours for Corpus B. `bash reproduce.sh -c onedrive` runs the
OneDrive corpus alone and produces Fig. 1, 4, 5, 6, 7 and 9: Fig. 3, 8 and 10
are drawn from the Google corpuses.

All scales simulate 1000 days, as the simulated storage system needs to reach
steady state. Simulations are deterministic, so the `one-corpus` and `full`
scales reproduce the numbers of the paper exactly; the numbers to expect at
each scale are in the [step-by-step guide](experiments/README.md). The `full`
scale needs a machine with 8 or more cores and 32GB of RAM.

`bash reproduce.sh --help` lists every option. An interrupted evaluation can
be resumed: running the same command again skips the simulations that
finished. The
[step-by-step guide](experiments/README.md) explains what `reproduce.sh`
does, which experiment produces which figure, and how to run each step
manually.

### With Docker
The same evaluation runs in a container, with the results written to a
`results` folder on the host:
```bash
docker build -t norns .
mkdir -p results
docker run --rm --user "$(id -u):$(id -g)" -v "$(pwd)/results:/norns/results" norns
```
`mkdir` and `--user` make the results belong to you instead of root. Anything
after the image name goes to `reproduce.sh`, e.g. `norns -s one-corpus`.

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
data/                    the traces
    README.md            how the traces were collected and their format
examples/                a minimal simulation
tests/                   the test suite
```

## License
MIT; see [LICENSE](LICENSE).
