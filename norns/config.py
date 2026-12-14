"""Configuration of one simulation: every parameter, including the seed.

A hash of the configuration is part of the name of the run's output
directory, so two runs share a directory only if they are identical, and
changing any parameter produces a new one.
"""

from __future__ import annotations

import dataclasses
import hashlib
import json
from dataclasses import dataclass, field


GB = 1024 ** 3


@dataclass(frozen=True)
class SimConfig:
    # Workload: the corpus whose object sizes and lifetimes are simulated
    trace: str = "google"                  # google | onedrive
    trace_path: str = "data/google/object_deletion_events.csv"
    corpus_id: str = "A"
    days: int = 1000                       # simulated days (1 GC epoch = 1 day)
    horizon_days: int = 1500               # horizon H of the survival estimate
    arrivals_per_pack: int = 1000          # objects created per packing round
    seed: int = 42

    packs_per_epoch: int = 2               # packing rounds per GC epoch (every 12h)

    # GC policy: norns_w (NORNS) | threshold. gc_params holds the
    # IO-storage-cost-ratio for NORNS, e.g. {"ratio": 10}, or the GC threshold
    # for threshold-based GC, e.g. {"tau": 0.10}.
    gc_policy: str = "norns_w"
    gc_params: dict = field(default_factory=dict)
    packing: str = "fcfs"                  # fcfs | cohort (lifetime-aware, §5.6)
    packing_params: dict = field(default_factory=dict)
    # Changes of the IO-storage-cost-ratio during the run (§5.5):
    # ((epoch, new ratio), ...), each applied at the start of its epoch.
    ratio_schedule: tuple = ()

    # Survival estimate given to NORNS. "same" = the one the workload is
    # generated from, as in the paper. Otherwise "trace:corpus", e.g.
    # "google:B", to make NORNS decide with another corpus's estimate.
    policy_model: str = "same"
    # OneDrive only: survival beyond the ~90 days the trace observes.
    # constant_hazard extrapolates the deletion rate of its final two weeks
    # (§5.1); immortal assumes no further deletions.
    tail_model: str = "immortal"

    # Per-epoch GC IO budget (§5.7)
    io_budget_shape: str = "fixed"    # fixed | weekly
    io_budget_amp: float = 0.0        # weekly: budget_e = mean * (1 + amp*sin(2*pi*e/7))
    io_budget_bytes: float =  0.0  # mean budget per epoch; 0 = no budget

    # System
    container_bytes: int = GB              # objects are packed in 1 GB containers
    check_invariants: bool = False

    def hash(self) -> str:
        blob = json.dumps(dataclasses.asdict(self), sort_keys=True)
        return hashlib.sha256(blob.encode()).hexdigest()[:12]

    def run_name(self) -> str:
        p = self.gc_params
        knob = f"tau{p['tau']}" if "tau" in p else f"r{p.get('ratio', '')}"
        return (f"{self.gc_policy}_{self.corpus_id}_{self.days}d_{knob}"
                f"_s{self.seed}_{self.hash()}")

    def to_json(self) -> str:
        return json.dumps(dataclasses.asdict(self), indent=2, sort_keys=True)
