"""Run one simulation of GC on a corpus, with NORNS or threshold-based GC.

Each run writes one directory, <out>/<run name>/, holding its configuration
(manifest.json), per-day metrics (daily.csv), one row per collected container
(collections.parquet) and a summary (summary.json).

Examples:
    python3 run.py --policy norns_w   --corpus A --days 1000 --ratio 10
    python3 run.py --policy threshold --corpus A --days 1000 --tau 0.10 --ratio 10
"""

import argparse
import json
import pathlib
import subprocess
import sys

from norns.config import SimConfig
from norns.engine import run
from norns.metrics import mark_done


def git_commit() -> str:
    """Commit of the code that produced the run, recorded in its manifest."""
    try:
        return subprocess.check_output(
            ["git", "rev-parse", "--short", "HEAD"],
            stderr=subprocess.DEVNULL).decode().strip()
    except Exception:
        return "unknown"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--policy", default="norns_w",
                    choices=["norns_w", "threshold"],
                    help="GC policy: norns_w = NORNS, threshold = threshold-based GC")
    ap.add_argument("--corpus", default="A",
                    help="corpus: A, B, C or D of the Google trace, or onedrive")
    ap.add_argument("--days", type=int, default=1000,
                    help="simulated days; one GC epoch is one day")
    ap.add_argument("--horizon-days", type=int, default=1500,
                    help="horizon H of the survival estimate, in days")
    ap.add_argument("--ratio", type=float, default=10.0,
                    help="IO-storage-cost-ratio: the cost of copying a byte "
                         "relative to storing it for a day")
    ap.add_argument("--tau", type=float, default=None,
                    help="GC threshold: garbage fraction at which a container "
                         "is collected (threshold policy only)")
    ap.add_argument("--window", type=int, default=0,
                    help="NORNS lookahead in epochs; 0 = up to the horizon")
    ap.add_argument("--arrivals", type=int, default=1000,
                    help="objects created per packing round")
    ap.add_argument("--packs-per-epoch", type=int, default=2,
                    help="packing rounds per GC epoch")
    ap.add_argument("--packing", default="fcfs",
                    choices=["fcfs", "cohort"],
                    help="packing policy: fcfs, or cohort = lifetime-aware packing")
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--check-invariants", action="store_true",
                    help="verify the simulation state after every epoch (slow)")
    ap.add_argument("--out", default="runs",
                    help="directory in which the run directory is created")
    ap.add_argument("--trace", default="google", choices=["google", "onedrive"])
    ap.add_argument("--trace-path", default="data/google/object_deletion_events.csv",
                    help="path to the trace file")
    ap.add_argument("--tail", default="immortal",
                    choices=["immortal", "constant_hazard"],
                    help="survival beyond the ages the trace observes (onedrive "
                         "only): constant_hazard extrapolates the final deletion "
                         "rate, immortal assumes no further deletions")
    ap.add_argument("--io-budget-gb", type=float, default=0.0,
                    help="mean GC IO budget per epoch, in GB; 0 = no budget")
    ap.add_argument("--io-budget-shape", default="fixed",
                    choices=["fixed", "weekly"],
                    help="fixed budget, or one varying over a weekly cycle: "
                         "mean * (1 + amp*sin(2*pi*epoch/7))")
    ap.add_argument("--io-budget-amp", type=float, default=0.0,
                    help="relative amplitude of the weekly variation, e.g. 0.3")
    ap.add_argument("--ratio-at", default="",
                    help="change the IO-storage-cost-ratio during the run, e.g. "
                         "'500:15' (epoch:new ratio, comma-separated)")
    args = ap.parse_args()

    gc_params = {}
    if args.policy == "threshold":
        if args.tau is None:
            ap.error("--tau is required for the threshold policy")
        gc_params["tau"] = args.tau
    else:
        gc_params["ratio"] = args.ratio
        if args.window:
            gc_params["window"] = args.window

    ratio_schedule_=tuple((int(a), float(b)) for a, b in
                            (s.split(":") for s in args.ratio_at.split(",") if s))
    cfg = SimConfig(
        trace_path=args.trace_path, corpus_id=args.corpus, days=args.days,
        horizon_days=args.horizon_days, arrivals_per_pack=args.arrivals, 
        seed=args.seed, gc_policy=args.policy, 
        gc_params=gc_params, packing=args.packing, 
        check_invariants=args.check_invariants, trace=args.trace, tail_model=args.tail, 
        io_budget_bytes=args.io_budget_gb * 1e9, io_budget_shape=args.io_budget_shape,
        io_budget_amp=args.io_budget_amp, ratio_schedule = ratio_schedule_,

    )

    outdir = pathlib.Path(args.out) / cfg.run_name()
    outdir.mkdir(parents=True, exist_ok=True)
    (outdir / "manifest.json").write_text(json.dumps(
        {"config": json.loads(cfg.to_json()), "git": git_commit()}, indent=2))

    print(f"run: {cfg.run_name()}")
    metrics, state = run(cfg)
    metrics.write(outdir)

    summary = {
        "wall_seconds": round(metrics.wall_seconds, 1),
        "gc_cost_at_ratio": metrics.gc_cost(args.ratio),
        "storage_byte_epochs": metrics.storage_byte_epochs(),
        "incoming_bytes": float(metrics.incoming_bytes.sum()),
        "new_bytes": float(metrics.new_bytes.sum()),
        "rewritten_bytes": float(metrics.rewritten_bytes.sum()),
        "reclaimed_bytes": float(metrics.reclaimed_bytes.sum()),
        "io_overhead": metrics.io_overhead(),
        "mean_storage_overhead": float(metrics.storage_overhead().mean()),
        "containers_created": int(metrics.containers_created.sum()),
        "containers_collected": int(metrics.containers_collected.sum()),
        "n_collection_rows": int(len(metrics.collections)),
        "n_composition_rows": int(len(metrics.composition)),
    }
    (outdir / "summary.json").write_text(json.dumps(summary, indent=2))
    mark_done(outdir)
    print(json.dumps(summary, indent=2))
    print(f"-> {outdir}/")


if __name__ == "__main__":
    sys.exit(main())
