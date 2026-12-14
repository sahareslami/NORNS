"""Metrics of a simulation, and the GC metrics of §3.1 derived from them.

Three outputs per run: per-day byte counts (daily.csv), one row per collected
container (collections.parquet), and the composition of each collected
container (composition.parquet).

Only raw byte counts are stored. The GC metrics are derived from them:

    storage overhead = garbage bytes / live bytes
    IO overhead      = (bytes written + bytes rewritten by GC)
                       / bytes written in a system without GC
    GC cost          = garbage byte-days + ratio * bytes rewritten by GC

The IO-storage-cost-ratio enters only through the last formula, so the GC
cost of a threshold run can be computed for every ratio at analysis time.

Each file is written once, at the end of the run, through a temporary file,
and a DONE marker is written last, so a sweep can tell a finished run from an
interrupted one.
"""

from __future__ import annotations

import os
import pathlib

import numpy as np
import pandas as pd


class Metrics:
    # One value per GC epoch (= day). Bytes that moved during the epoch:
    #   incoming_bytes   bytes of the objects created
    #   deaths_bytes     bytes of the objects deleted
    #   reclaimed_bytes  garbage bytes reclaimed by GC
    #   rewritten_bytes  live bytes rewritten by GC (the IO of GC)
    #   new_bytes        bytes of new objects written to containers
    # State at the end of the epoch:
    #   live_bytes, garbage_bytes, containers_alive
    # Under an IO budget (§5.7):
    #   io_budget        the budget of the epoch
    #   gc_io_spent      live bytes copied by GC within the budget
    #   queue_depth, queue_bytes   containers deferred to the next epoch, and
    #                              the garbage they hold
    FIELDS = (
        "incoming_bytes",
        "deaths_bytes",
        "reclaimed_bytes",
        "rewritten_bytes",
        "new_bytes",
        "containers_created",
        "containers_collected",
        "containers_alive",
        "live_bytes",
        "garbage_bytes",
        "gc_io_spent",
        "queue_depth",
        "queue_bytes",
        "io_budget",
    )

    COLLECTION_COLUMNS = (
        "container_id", "collect_epoch", "birth_epoch", "live_bytes",
        "garbage_bytes", "storage_cost", "obsolete_percentage", "n_cohorts",
    )
    COMPOSITION_COLUMNS = (
        "container_id", "collect_epoch", "bucket", "birth_epoch", "live_bytes",
    )

    def __init__(self, epochs: int):
        self.epochs = epochs
        for f in self.FIELDS:
            setattr(self, f, np.zeros(epochs))
        self.wall_seconds = 0.0
        self.collections: pd.DataFrame | None = None
        self.composition: pd.DataFrame | None = None

    # ------------------------------------------------------------------ #

    def record_epoch(self, e: int, state) -> None:
        self.incoming_bytes[e] = state.ep_incoming
        self.new_bytes[e] = state.ep_new
        self.rewritten_bytes[e] = state.ep_rewrite
        self.reclaimed_bytes[e] = state.ep_reclaimed
        self.containers_created[e] = state.ep_created
        self.containers_collected[e] = state.ep_collected
        live, garbage, alive = state.totals()
        self.live_bytes[e] = live
        self.garbage_bytes[e] = garbage
        self.containers_alive[e] = alive
        self.gc_io_spent[e] = getattr(state, "ep_io_spent", 0.0)
        self.queue_depth[e] = getattr(state, "ep_queue_depth", 0)
        self.queue_bytes[e] = getattr(state, "ep_queue_bytes", 0.0)
        self.io_budget[e] = getattr(state, "ep_io_budget", 0.0)

    def finalise(self, state) -> None:
        self.collections = pd.DataFrame(
            state.collection_log, columns=list(self.COLLECTION_COLUMNS))
        self.composition = pd.DataFrame(
            state.composition_log, columns=list(self.COMPOSITION_COLUMNS))

    # ------------------------------------------------------------------ #

    def daily_frame(self) -> pd.DataFrame:
        d = {"epoch": np.arange(self.epochs)}
        d.update({f: getattr(self, f) for f in self.FIELDS})
        return pd.DataFrame(d)

    def storage_byte_epochs(self) -> float:
        """Storage cost of GC: the garbage held over the run, in byte-epochs."""
        return float(self.garbage_bytes.sum())

    def gc_cost(self, ratio: float) -> float:
        """GC cost: storage cost of the garbage + IO cost of collecting it,
        with IO priced at the IO-storage-cost-ratio."""
        return self.storage_byte_epochs() + ratio * float(self.rewritten_bytes.sum())

    def storage_overhead(self) -> np.ndarray:
        """Storage overhead per epoch: garbage bytes / live bytes."""
        with np.errstate(divide="ignore", invalid="ignore"):
            return np.where(self.live_bytes > 0,
                            self.garbage_bytes / self.live_bytes, 0.0)

    def io_overhead(self) -> float:
        """IO overhead: total bytes written / bytes written in a system
        without GC, where each object is written exactly once."""
        base = float(self.new_bytes.sum())
        if base <= 0:
            return 0.0
        return (base + float(self.rewritten_bytes.sum())) / base

    # ------------------------------------------------------------------ #

    def write(self, outdir: pathlib.Path) -> None:
        outdir.mkdir(parents=True, exist_ok=True)
        _atomic(outdir / "daily.csv",
                lambda p: self.daily_frame().to_csv(p, index=False))
        if self.collections is not None and len(self.collections):
            _atomic(outdir / "collections.parquet",
                    lambda p: self.collections.to_parquet(p, index=False))
        if self.composition is not None and len(self.composition):
            _atomic(outdir / "composition.parquet",
                    lambda p: self.composition.to_parquet(p, index=False))


def _atomic(path: pathlib.Path, write_fn) -> None:
    """Write via a temp file then rename, so a crash never leaves a truncated
    file that reads as complete."""
    tmp = path.with_suffix(path.suffix + ".tmp")
    write_fn(tmp)
    os.replace(tmp, path)


def mark_done(outdir: pathlib.Path) -> None:
    """Mark the run as finished. Written last: sweeps skip a run only if
    this marker exists."""
    (outdir / "DONE").write_text("ok\n")
