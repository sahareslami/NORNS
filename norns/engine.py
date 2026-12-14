"""The simulator: the full object lifecycle, from creation through deletion
and GC (§5.1), one GC epoch (= one day) at a time.

Each epoch: objects deleted that day turn into garbage; the GC policy picks
containers to collect among the candidates; newly created objects and the
live objects copied out by GC are packed into new containers.
"""

from __future__ import annotations

import time as _time

import numpy as np
import pandas as pd

from .config import SimConfig
from .lifetime import LifetimeModel
from .state import SimState
from .metrics import Metrics
from .traces import load_google
from .workload import Workload
from . import policies as _policies
from . import packing as _packing


def check_invariants(state: SimState) -> None:
    """Debug mode: every container's live bytes agree with its fragments and
    its composition, and no container is over capacity."""
    for cid in range(len(state.cont_birth)):
        if not state.cont_alive[cid]:
            continue
        live = sum(state.frag_bytes[f] for f in state.cont_frags[cid]
                   if state.frag_alive[f])
        assert abs(live - state.cont_live[cid]) < 1e-3, cid
        comp_sum = sum(state.cont_comp[cid].values())
        assert abs(comp_sum - state.cont_live[cid]) < 1e-3, cid
        total = state.cont_live[cid] + state.cont_garbage[cid]
        assert total <= state.container_bytes * (1 + 1e-9), cid


def run(cfg: SimConfig, log=print) -> tuple[Metrics, SimState]:
    """Simulate cfg.days GC epochs; returns the metrics and the final state."""
    t0 = _time.time()

    # --- setup: survival estimates, workload, policies --------------------
    def _load(trace, corpus):
        if trace == "onedrive":
            # Imported lazily: the Microsoft OneDrive loader is optional and
            # lives entirely in traces_onedrive.py.
            from .traces_onedrive import load_onedrive
            return load_onedrive(cfg.trace_path, cfg.horizon_days, cfg.tail_model)
        if trace == "google":
            return load_google(cfg.trace_path, corpus, cfg.horizon_days)
        raise ValueError(f"unknown trace {trace!r}")

    # workload_model generates object lifetimes; policy_model is the survival
    # estimate NORNS decides with. The paper uses the same one for both.
    workload_model = _load(cfg.trace, cfg.corpus_id)
    if cfg.policy_model == "same":
        policy_model = workload_model
    else:
        trace, corpus = cfg.policy_model.split(":")
        policy_model = _load(trace, corpus)

    w = Workload.sampled(workload_model, cfg)
    state = SimState(w, cfg.container_bytes)
    state.set_birth_epochs(w.birth // cfg.packs_per_epoch)

    policy = _policies.REGISTRY[cfg.gc_policy](
        policy_model, cfg.container_bytes, **cfg.gc_params)
    packer = _packing.REGISTRY[cfg.packing](
        cfg.container_bytes, **cfg.packing_params)

    metrics = Metrics(cfg.days)
    next_check: dict[int, int] = {}     # container -> epoch of its appointment
    gc_queue: list[int] = []            # approved for GC, waiting for IO budget

    # --- one iteration per GC epoch ---------------------------------------
    for e in range(cfg.days):
        state.reset_epoch_counters()

        # 0. IO budget available to GC in this epoch (§5.7): fixed, or
        #    varying over a weekly cycle around the same mean.
        if cfg.io_budget_bytes > 0 and cfg.io_budget_shape == "weekly":
            budget_e = cfg.io_budget_bytes * (
                1.0 + cfg.io_budget_amp * np.sin(2.0 * np.pi * e / 7.0))
        else:
            budget_e = cfg.io_budget_bytes



        # 1. Deletions: the objects deleted in this epoch become garbage.
        dead = w.deaths_by_epoch[e] if e < len(w.deaths_by_epoch) else np.empty(0, int)
        metrics.deaths_bytes[e] = float(w.size[dead].sum()) if len(dead) else 0.0
        state.touched = set()
        state.apply_deaths(dead, e)


        # 2. GC. The candidates are the containers with a deletion in this
        #    epoch or with an appointment at it (Algorithm 1, line 2). Without
        #    appointments, a container that sees no more deletions would never
        #    be examined again and would hold its garbage indefinitely.

        # The IO-storage-cost-ratio changes at this epoch (§5.5): the policy
        # is given the new ratio, the appointments computed under the old one
        # are dropped, and every container is examined once.
        for when, new_rho in cfg.ratio_schedule:
            if when == e:
                policy.set_ratio(new_rho)
                next_check.clear()
                state.touched |= {c for c in range(len(state.cont_alive))
                                  if state.cont_alive[c]}

        due = [cid for cid, when in next_check.items()
               if when <= e and state.cont_alive[cid]]
        for cid in due:
            del next_check[cid]
        candidates = sorted({c for c in state.touched if state.cont_alive[c]}
                            | set(due))
        io_spent, q_depth, q_bytes = 0.0, 0, 0.0
        if candidates or gc_queue:
            chosen, revisit = ([], {}) if not candidates else policy.select(state, candidates, e)

            if cfg.io_budget_bytes <= 0:
                # no IO budget: collect every container the policy chose
                for cid in chosen:
                    state.collect(cid, e)
                    next_check.pop(cid, None)

            else:
                # Under an IO budget (§5.7) the chosen containers are queued
                # and collected until the budget is exhausted; the remainder
                # is deferred to the next epoch. The queue first drops the
                # containers that no longer need GC.
                pending = [c for c in gc_queue
                        if state.cont_alive[c] and state.cont_garbage[c] > 0]
                pending += [c for c in chosen if c not in set(pending)]
                # drained the same way for every policy: the container with
                # the most accumulated garbage first
                pending.sort(key=lambda c: -state.cont_garbage[c])
                gc_queue, io_spent = [], 0.0
                for cid in pending:
                    cost = state.cont_live[cid]          # IO: the live bytes to copy
                    if cost > 0 and io_spent + cost > budget_e:
                        gc_queue.append(cid)             # deferred to the next epoch
                        continue
                    state.collect(cid, e)
                    io_spent += cost
                    next_check.pop(cid, None)
                q_depth, q_bytes = len(gc_queue), sum(state.cont_garbage[c] for c in gc_queue)

            next_check.update(revisit)

        # 3. Packing: the objects created in this epoch and the live objects
        #    copied out by GC are packed into new containers.
        for p in range(e * cfg.packs_per_epoch, (e + 1) * cfg.packs_per_epoch):
            if p < len(w.arrivals_by_pack):
                for oid in w.arrivals_by_pack[p]:
                    nbytes = float(w.size[oid])
                    state.ep_incoming += nbytes
                    state.pool_add(int(oid), nbytes)
            packer.assign(state, e)

        # 4. Metrics of the epoch.
        state.ep_io_spent = io_spent
        state.ep_queue_depth = q_depth
        state.ep_queue_bytes = q_bytes
        state.ep_io_budget = budget_e
        metrics.record_epoch(e, state)
        if cfg.check_invariants:
            check_invariants(state)

        if e % 100 == 0 or e == cfg.days - 1:
            log(f"  epoch {e:>4}  elapsed {_time.time()-t0:7.1f}s  "
                f"containers {metrics.containers_alive[e]:>6.0f}  "
                f"live {metrics.live_bytes[e]/1e12:.2f}TB  "
                f"garbage {metrics.garbage_bytes[e]/1e12:.3f}TB")

    state.finalise(cfg.days)
    metrics.finalise(state)
    metrics.wall_seconds = _time.time() - t0
    return metrics, state
