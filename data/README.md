# Traces

## Google object survival trace
File: `google/object_deletion_events.csv`

This repository contains a sample of object survival events for 4 internal data
object corpus, collected over an observation window of 7 days around November
2024. During this observation window, we monitored a sample of objects in the
system, as well as a sample of object creation and deletion events. The
aggregated and normalized tally is included in this dataset. Specifically, it
includes:

 * Arrivals:
   - Objects created before the beginning of the observation window have an
     arrival age of `N>0` days. In survival analysis this is referred to as
     “left truncation”.
   - Objects created within the observation window have an arrival age of `N=0`
     days.
 * Departures:
   - Objects deleted within the observation window have a departure age of
     `arrival_age+lifetime` days.
   - Non-deleted objects have a departure age corresponding to their age at the
     end of the observation window. In survival analysis this is referred to as
     “right censoring”.

The table in the dataset contains the following columns:
 * `corpus_id`: Identifies which of the four internal data object corpus is the
   row referencing.
 * `size_bucket_bytes`: Upper limit of the object size bucket, which is one of
   the following: 4K, 1M, 8M, 64M, 256M, 1G, 10G, 100G, +inf.
 * `age_days`: Object age in days.
 * `deaths`: Distribution of deaths (object deletions) of this age observed
   within the observation window (normalized between 0 and 1).
 * `arrivals`: Distribution of the number of object arrivals (normalized between
   0 and 1). Birth within the window is also an object arrival at age = 0.
 * `departures`: Distribution of the number object departures (both deletions and
   right-censoring events, normalized between 0 and 1).
 * `weighted_deaths`: Distribution of byte-weighted deaths (normalized between 0
   and 1).
 * `weighted_arrivals`: Distribution of byte-weighted arrivals (normalized
   between 0 and 1).
 * `weighted_departures`: Distribution of byte-weighted departures (normalized
   between 0 and 1).

### Corpus names
In this repository the four corpuses are named `A`, `B`, `C` and `D`, as in the
paper. The `corpus_id` column originally held the identifiers below; they were
renamed for readability and the file is otherwise unchanged.

| `corpus_id` in this repository | Original `corpus_id` |
| --- | --- |
| `A` | `5a9a6` |
| `B` | `ae296` |
| `C` | `c4ebd` |
| `D` | `262ec` |

### Analysis
`python3 experiments/trace_analyzer.py` summarizes the trace: per corpus, the
share of objects still alive at several ages and the distribution of objects
and bytes over the size buckets. It also draws the survival functions (per
corpus and per size bucket, Fig. 4 of the paper), the deletion probability by
object age, and the size distributions.

| Parameter | Default | Meaning |
| --- | --- | --- |
| `--trace FILE` | `data/google/object_deletion_events.csv` | The trace to analyze. It must have the columns described above and the corpus names A, B, C and D. |
| `--out DIR` | `results/trace_analysis` | The directory the figures are written to. It is created if it does not exist. The tables are printed to the terminal, not saved. |
| `--format pdf\|png` | `pdf` | The file format of the figures. |
| `--max-age DAYS` | `1000` | The oldest object age shown on the x-axis of the survival and deletion-probability figures. The trace goes beyond 2700 days for every corpus; 1000 days is the length of the simulations in the paper. It does not change the printed tables. |

For example, to draw the figures as images over the first three years of
object age:
```bash
python3 experiments/trace_analyzer.py --format png --max-age 1095 --out /tmp/trace
```
