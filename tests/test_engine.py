"""Tests of the simulator. Run: python3 -m pytest tests/ -q"""

import numpy as np
import pytest

from norns.config import SimConfig
from norns.engine import run, Metrics
from norns.policies import ContinuationTable

TRACE = "data/google/object_deletion_events.csv"


def small_cfg(**kw):
    base = dict(trace_path=TRACE, corpus_id="A", days=40,
                arrivals_per_pack=60, seed=7,
                gc_policy="threshold", gc_params={"tau": 0.10},
                check_invariants=True)
    base.update(kw)
    return SimConfig(**base)


def test_determinism():
    """The same configuration and seed give identical metrics."""
    m1, _ = run(small_cfg(), log=lambda *_: None)
    m2, _ = run(small_cfg(), log=lambda *_: None)
    for f in Metrics.FIELDS:
        assert np.array_equal(getattr(m1, f), getattr(m2, f)), f


def test_conservation():
    """Every byte written is accounted for exactly."""
    cfg = small_cfg()
    m, state = run(cfg, log=lambda *_: None)
    live, garbage, _ = state.totals()

    written = state.packed_new_bytes + state.packed_rewrite_bytes
    reclaimed = state.reclaimed_bytes          # garbage bytes reclaimed by GC
    relocated = state.gc_read_bytes            # live bytes read by GC
    pool = sum(state.pool.values())            # read by GC, not yet repacked

    # bytes in containers + everything GC took out of containers
    # + what is waiting to be repacked == everything ever written
    assert abs((live + garbage + reclaimed + relocated + pool) - written) < 1e-3

    # the bytes rewritten by GC are exactly the live bytes it read
    assert abs(state.packed_rewrite_bytes + pool - relocated) < 1e-3

    # the per-day metrics agree with the totals of the run
    assert abs(m.new_bytes.sum() - state.packed_new_bytes) < 1e-3
    assert abs(m.rewritten_bytes.sum() - state.packed_rewrite_bytes) < 1e-3
    assert abs(m.reclaimed_bytes.sum() - reclaimed) < 1e-3


@pytest.mark.parametrize("tau", [0.05, 0.20, 0.50])
def test_threshold_collects_only_at_or_above_tau(tau):
    """Threshold-based GC collects a container only once its garbage fraction
    has reached the GC threshold.

    A high threshold may collect nothing on a run this short, which is
    correct; the low thresholds are the ones that exercise the check.
    """
    cfg = small_cfg(days=60, gc_params={"tau": tau})
    m, state = run(cfg, log=lambda *_: None)
    frac = m.collections.obsolete_percentage / 100.0
    assert (frac >= tau - 1e-9).all()
    if tau <= 0.20:
        assert len(m.collections) > 0, "expected collections at low tau"


def test_collection_log_matches_daily_counts():
    """One row is logged per collected container, in the epoch of its GC."""
    cfg = small_cfg(days=60, gc_params={"tau": 0.10})
    m, state = run(cfg, log=lambda *_: None)
    assert len(m.collections) == int(m.containers_collected.sum())
    per_epoch = m.collections.groupby("collect_epoch").size()
    for e, n in per_epoch.items():
        assert m.containers_collected[e] == n


def test_composition_sums_to_live_at_collection():
    """The composition of a collected container adds up to its live bytes."""
    cfg = small_cfg(days=60, gc_params={"tau": 0.10})
    m, state = run(cfg, log=lambda *_: None)
    got = m.composition.groupby(["container_id", "collect_epoch"]).live_bytes.sum()
    want = m.collections.set_index(["container_id", "collect_epoch"]).live_bytes
    joined = want.to_frame("want").join(got.to_frame("got"), how="left").fillna(0.0)
    assert (abs(joined.want - joined.got) < 1e-3).all()


def test_norns_policy_runs():
    """NORNS runs end to end with the state checks enabled."""
    cfg = small_cfg(gc_policy="norns_w", gc_params={"ratio": 10, "window": 60})
    m, _ = run(cfg, log=lambda *_: None)
    assert m.rewritten_bytes.sum() >= 0


def test_continuation_dp_matches_bruteforce():
    """The legacy cost table of Eq. (3) equals the minimum found by trying
    every schedule of future collections, on small random lifetimes."""
    import itertools
    rng = np.random.default_rng(0)
    H = 8
    for _ in range(4):
        pdf = rng.dirichlet(np.ones(H + 1)).reshape(1, -1)
        ct = ContinuationTable(pdf, ratio=2.0)
        S = ct.S[0]
        best = np.inf
        for n in range(0, H):
            for sched in itertools.combinations(range(1, H), n):
                Ts, cost, prev = list(sched), 0.0, 0
                for T in Ts + [H]:
                    cost += float(np.sum(S[prev] - S[prev:T + 1]))
                    if T < H:
                        cost += ct.c_w * S[T]
                    prev = T
                best = min(best, cost)
        assert abs(ct.W[0, 0] * S[0] - best) < 1e-9
