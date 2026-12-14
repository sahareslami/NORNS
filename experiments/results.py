"""Load simulation runs and derive the metrics the paper reports.

A run directory holds manifest.json (the full SimConfig), daily.csv (raw
per-epoch flows and levels), collections.parquet (one row per collected
container) and a DONE marker. Costs are derived here, at analysis time:

    gc_cost(ratio) = garbage byte-days + ratio * rewritten bytes

so one threshold run serves every IO-storage-cost-ratio.

Command line (used by reproduce.sh to pick THRESHOLD-ORACLE's threshold):

    python3 experiments/results.py oracle-tau --runs DIR --corpus ID --ratio R
"""

from __future__ import annotations

import argparse
import json
import pathlib
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

# Corpus id in the trace -> short label. This is also the plot order.
CORPUSES = {
    "A": "A",
    "B": "B",
    "C": "C",
    "D": "D",
    "onedrive": "OneDrive",       # Microsoft OneDrive trace (optional)
}

# The Google corpuses were originally identified by these ids (see
# data/README.md); runs made with them are still recognised.
ORIGINAL_IDS = {"5a9a6": "A", "ae296": "B", "c4ebd": "C", "262ec": "D"}


def corpus_label(corpus_id: str) -> str:
    cid = ORIGINAL_IDS.get(str(corpus_id), str(corpus_id))
    return CORPUSES.get(cid, cid)


# Short label -> name used in figure titles.
DISPLAY_NAME = {
    "A": "Google Corpus A",
    "B": "Google Corpus B",
    "C": "Google Corpus C",
    "D": "Google Corpus D",
    "OneDrive": "OneDrive",
}

GOOGLE_CORPUSES = ("A", "B", "C", "D")

# IO-storage-cost-ratios materialised as cost_for_<r> columns.
COST_RATIOS = (5, 10, 15)

THRESHOLD_POLICY = "threshold"
NORNS_POLICY = "norns_w"


def title_for(corpus: str) -> str:
    return DISPLAY_NAME.get(corpus, str(corpus))


def as_percent(tau):
    """0.05 -> 5, 0.075 -> 7.5."""
    if tau is None:
        return None
    pct = float(tau) * 100.0
    return int(round(pct)) if abs(pct - round(pct)) < 1e-9 else round(pct, 6)


def cumulative_metrics(daily: pd.DataFrame) -> pd.DataFrame:
    """Per-day cumulative metrics for one run, indexed by day."""
    d = daily.sort_values("epoch").reset_index(drop=True)
    incoming = d["incoming_bytes"].cumsum()
    deleted = d["deaths_bytes"].cumsum()
    reclaimed = d["reclaimed_bytes"].cumsum()
    rewritten = d["rewritten_bytes"].cumsum()

    out = pd.DataFrame()
    # live + garbage bytes stored at the start of each day, and its running sum
    out["storage_cost_per_day"] = incoming - deleted.shift(fill_value=0)
    out["storage_cost_so_far"] = out["storage_cost_per_day"].cumsum()
    # garbage bytes held each day, and garbage byte-days so far
    out["obsolete_cost_per_day"] = deleted - reclaimed
    out["obsolete_cost_so_far"] = out["obsolete_cost_per_day"].cumsum()
    out["storage_overhead"] = (out["obsolete_cost_so_far"]
                               / out["storage_cost_so_far"])
    out["rewritten_size"] = rewritten
    out["IO_overhead"] = (rewritten + incoming) / incoming
    for r in COST_RATIOS:
        out[f"cost_for_{r}"] = rewritten * r + out["obsolete_cost_so_far"]
    out.index = d["epoch"].rename("day")
    return out


@dataclass
class RunData:
    thr: dict = field(default_factory=dict)      # corpus -> {threshold % -> metrics}
    norns: dict = field(default_factory=dict)    # corpus -> {ratio -> metrics}
    corpuses: list = field(default_factory=list)  # plot order
    run_dirs: dict = field(default_factory=dict) # (corpus, kind, key) -> path

    def both(self):
        """Corpuses that have a threshold sweep and NORNS runs."""
        return [c for c in self.corpuses if c in self.thr and c in self.norns]


def iter_runs(runs_dir):
    """Yield (path, config) for every completed run under runs_dir."""
    root = pathlib.Path(runs_dir)
    if not root.is_dir():
        raise SystemExit(f"{root} is not a directory -- run the experiment first")
    for d in sorted(p for p in root.iterdir() if p.is_dir()):
        if not ((d / "DONE").exists() and (d / "manifest.json").exists()
                and (d / "daily.csv").exists()):
            continue
        yield d, json.loads((d / "manifest.json").read_text())["config"]


def load_runs(runs_dir, verbose=True) -> RunData:
    """Scan a runs directory holding a threshold sweep and NORNS runs."""
    thr, norns, run_dirs = {}, {}, {}
    for d, cfg in iter_runs(runs_dir):
        cid = str(cfg["corpus_id"])
        corpus = corpus_label(cid)
        policy = cfg["gc_policy"]
        params = cfg.get("gc_params") or {}
        if policy == THRESHOLD_POLICY:
            key, bucket, kind = as_percent(params["tau"]), thr, "threshold"
        elif policy == NORNS_POLICY:
            r = float(params["ratio"])
            key, bucket, kind = (int(r) if r.is_integer() else r), norns, "norns"
        else:
            continue
        bucket.setdefault(corpus, {})[key] = cumulative_metrics(
            pd.read_csv(d / "daily.csv"))
        run_dirs[(corpus, kind, key)] = d

    if not thr and not norns:
        raise SystemExit(f"no completed runs under {runs_dir}/")

    seen = list(thr) + list(norns)
    order = [lab for lab in CORPUSES.values() if lab in seen]
    order += [c for c in dict.fromkeys(seen) if c not in order]

    D = RunData(
        thr={c: dict(sorted(thr[c].items())) for c in order if c in thr},
        norns={c: dict(sorted(norns[c].items())) for c in order if c in norns},
        corpuses=order, run_dirs=run_dirs)
    if verbose:
        print(f"loaded {len(run_dirs)} runs from {runs_dir}/")
        for c in order:
            print(f"  {title_for(c):<16} thresholds={len(D.thr.get(c, {})):>3}  "
                  f"norns ratios={sorted(D.norns.get(c, {}))}")
    return D


def last_common_day(*run_dicts) -> int:
    return int(min(df.index.max() for runs in run_dicts for df in runs.values()))


def oracle_threshold(thr_runs: dict, ratio, upto_day=None):
    """THRESHOLD-ORACLE: the threshold (%) with the lowest full-run GC cost."""
    keys = sorted(thr_runs)
    day = last_common_day(thr_runs) if upto_day is None else upto_day
    costs = [_cost_at(thr_runs[t], ratio, day) for t in keys]
    return keys[int(np.nanargmin(costs))]


def _cost_at(df, ratio, day):
    return (float(df.at[day, "obsolete_cost_so_far"])
            + ratio * float(df.at[day, "rewritten_size"]))


def load_collections(D: RunData, wanted) -> dict:
    """Garbage % at collection time for selected runs.

    wanted: iterable of (corpus, kind, key); returns {(corpus, kind, key): array}.
    """
    out = {}
    for sel in wanted:
        d = D.run_dirs.get(sel)
        if d is None or not (d / "collections.parquet").exists():
            continue
        col = pd.read_parquet(d / "collections.parquet",
                              columns=["obsolete_percentage"])
        out[sel] = col["obsolete_percentage"].dropna().to_numpy()
    return out


# --------------------------------------------------------------------------- #

def _main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    o = sub.add_parser("oracle-tau",
                       help="print THRESHOLD-ORACLE's threshold as a fraction")
    o.add_argument("--runs", required=True)
    o.add_argument("--corpus", required=True, help="corpus, e.g. A")
    o.add_argument("--ratio", type=float, required=True)
    args = ap.parse_args()

    D = load_runs(args.runs, verbose=False)
    corpus = corpus_label(args.corpus)
    if corpus not in D.thr:
        raise SystemExit(f"no threshold sweep for corpus {args.corpus} "
                         f"under {args.runs}/")
    # printed the way Python renders the float, e.g. 0.18, to match run names
    print(oracle_threshold(D.thr[corpus], args.ratio) / 100)


if __name__ == "__main__":
    _main()
