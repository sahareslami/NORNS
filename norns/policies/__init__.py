"""GC policies: threshold-based GC and NORNS (§4 of the paper).

Interface: select(state, candidates, epoch) -> (containers to collect,
{container: epoch of its appointment}). The candidates of a GC epoch are the
containers with a deletion since the previous epoch or with an appointment at
this one (Algorithm 1, line 2).

Notation follows the paper: a is an age in epochs, b a size bucket, H the
horizon of the survival estimate, S_b(a) the survival curve of bucket b,
alpha the IO-storage-cost-ratio (`ratio` in the code) and L_b(a) the legacy
cost. Storing one byte for one epoch costs 1; copying one byte costs alpha.
"""

from __future__ import annotations

import numpy as np

from ..lifetime import LifetimeModel


class ThresholdPolicy:
    """Threshold-based GC: collect a container once the fraction of its bytes
    that is garbage reaches the GC threshold `tau`.

    Thresholds of 5%-10% are the garbage-limiting-thresholds of the paper;
    THRESHOLD-ORACLE is the threshold with the lowest GC cost, picked after
    running every threshold (see experiments/results.py).
    """

    def __init__(self, model: LifetimeModel, container_bytes: float,
                 tau: float, **_):
        self.tau = float(tau)

    def select(self, state, candidates, epoch: int) -> list[int]:
        out = []
        for cid in candidates:
            total = state.cont_live[cid] + state.cont_garbage[cid]
            if total > 0 and state.cont_garbage[cid] / total >= self.tau:
                out.append(cid)
        return out, {}

    def set_ratio(self, new_ratio: float) -> None:
        """A fixed threshold ignores the IO-storage-cost-ratio."""
        pass


class _NornsBase:
    """Projection of a container's live bytes and the search for its
    appointment, both from the survival curves of its live objects."""

    def __init__(self, model: LifetimeModel, container_bytes: float,
                 ratio: float, window: int = 0, **_):
        self.model = model
        self.C = float(container_bytes)
        self.ratio = float(ratio)
        self.H = model.horizon
        # Lookahead: how far ahead a collection time is searched for.
        # 0 = up to the horizon H, as in the paper.
        self.window = int(window) if window else self.H
        self.S = model.survival          # (n_buckets, H+1)

    def _cells(self, state, cid, epoch):
        """The container's live bytes as arrays (size bucket b, age a, bytes
        w), one entry per (size bucket, birth epoch) present in it. Objects of
        the same bucket and age share a survival curve, so they are summed."""
        comp = state.cont_comp[cid]
        if not comp:
            return None
        n = len(comp)
        b = np.empty(n, dtype=np.int64)
        a = np.empty(n, dtype=np.int64)
        w = np.empty(n, dtype=np.float64)
        for i, ((bucket, birth), nbytes) in enumerate(comp.items()):
            b[i] = bucket
            a[i] = min(epoch - birth, self.H)
            w[i] = nbytes
        return b, a, w

    def _expected_live(self, b, a, w, T):
        """Eq. (4): expected live bytes t epochs from now, for t = 0..T. Each
        entry survives a further t epochs with the residual survival
        S_b(a + t | a) = S_b(a + t) / S_b(a)."""
        t = np.arange(T + 1)
        idx = np.minimum(a[:, None] + t[None, :], self.H)
        Sa = self.S[b, a]
        cond = np.where(Sa[:, None] > 0, self.S[b[:, None], idx] / np.maximum(Sa, 1e-300)[:, None], 0.0)
        return (w[:, None] * cond).sum(axis=0), idx

    def set_ratio(self, new_ratio: float) -> None:
        self.ratio = float(new_ratio)

    def _revisit(self, b, a, w, garbage_now) -> int:
        """Eq. (6): tau, the number of epochs until the container's
        appointment, searched along the no-deletion path.

        The appointment is reached only if no deletion arrives in the
        meantime, since any deletion returns the container to the candidate
        set for a fresh decision. On that path the container k epochs from now
        holds the same live bytes and the same garbage, with every age
        advanced by k, so its cost curve is the present one re-anchored at
        a + k. tau is the first k at which collecting is no more expensive
        than waiting further.

        Optimization: Algorithm 1 tests every k from 1 to H - a. Here k is
        probed at 1, 2, 4, ... up to the lookahead, which cuts the search
        from O(H) to O(log H) cost curves per container. An appointment set
        slightly late or early is harmless: the container is examined again
        at the appointment, or sooner if a deletion reaches it.
        """
        T = max(1, min(self.window, self.H))
        k = 1
        while k < T:
            ak = np.minimum(a + k, self.H)
            ck, ws_k = self._cost_curve(b, ak, w, garbage_now)
            if not (ck[1:] < ck[0]).any() and ck[0] < self._hold_price(ak, w, ws_k):
                return k
            k *= 2
        return T

    def _hold_price(self, a, w, wait_storage):
        """Expected cost of never collecting the container within the horizon
        (tau = infinity): the storage cost of the garbage it would hold.

        The legacy cost L_b(a) prices a byte's future only up to the horizon,
        i.e. over H - a epochs. Pricing the garbage held over the whole
        lookahead would overcharge this option by the container's age and bias
        old containers toward early collection, so it is priced over H minus
        the byte-weighted mean age of the live bytes: the same residual
        horizon the legacy cost sees.
        """
        a_bar = int(np.round(np.average(a, weights=w)))
        return float(wait_storage[min(len(wait_storage) - 1,
                                      max(1, self.H - a_bar))])


class NornsWPolicy(_NornsBase):
    """NORNS (§4): collect a container at the earliest epoch for which no
    later epoch offers a lower expected GC cost.

    The cost curve of a container is its GcCost of Eq. (1), projected to
    future epochs: garbage cost + IO cost + legacy cost. Every byte that is
    still live at collection time is charged alpha for the copy plus its
    legacy cost L_b(age), read from the ContinuationTable below.
    """

    def __init__(self, model, container_bytes, ratio, window: int = 0,
                 terminal_cost: float = 0.0, **kw):
        super().__init__(model, container_bytes, ratio, window, **kw)
        self.table = ContinuationTable(model.pdf, ratio=ratio,
                                       terminal_cost=terminal_cost)
        self.terminal_cost = float(terminal_cost)

    def _cost_curve(self, b, a, w, garbage_now):
        """Expected GC cost of collecting t epochs from now, for t = 0..T.

        Returns (cost, wait_storage). wait_storage[t] is the garbage cost of
        waiting t epochs: the garbage byte-epochs held from now until then,
        Eq. (2) with the projected live bytes of Eq. (4). The garbage cost
        already accrued is common to every t and is left out, since only
        differences along the curve matter. The remaining terms are the IO
        cost and the legacy cost of the bytes expected to be live at t.
        """
        T = min(self.window, self.H)
        ell, idx = self._expected_live(b, a, w, T)
        Sa = np.maximum(self.S[b, a], 1e-300)
        cond = self.S[b[:, None], idx] / Sa[:, None]
        # per live byte: alpha for the copy + legacy cost at its advanced age
        unit = self.table.c_w + self.table.W[b[:, None], idx]
        reloc = np.einsum("i,it,it->t", w, cond, unit)
        garbage_t = garbage_now + (ell[0] - ell)
        wait_storage = np.concatenate(([0.0], np.cumsum(garbage_t[1:])))
        return wait_storage + reloc, wait_storage

    def select(self, state, candidates, epoch: int):
        """Algorithm 1: collect or defer every candidate container."""
        out, revisit = [], {}
        for cid in candidates:
            if state.cont_garbage[cid] <= 0:
                continue
            cells = self._cells(state, cid, epoch)
            if cells is None:                      # no live bytes: nothing to copy
                out.append(cid)
                continue
            b, a, w = cells
            garbage_now = state.cont_garbage[cid]
            cost, wait_storage = self._cost_curve(b, a, w, garbage_now)
            hold = self._hold_price(a, w, wait_storage)
            defer_best = cost[1:].min() if cost.size > 1 else np.inf
            if cost[0] <= defer_best and cost[0] < hold:
                # Collect, Eq. (5): no later epoch is cheaper.
                out.append(cid)
            elif hold <= defer_best:
                # tau = infinity in Eq. (6): keeping the garbage for the rest
                # of the horizon is cheaper than collecting at any epoch, so
                # no appointment is made and the container is examined again
                # only when a deletion reaches it. (With a lookahead shorter
                # than the horizon, it is re-examined when the lookahead ends.)
                if self.window < self.H:
                    revisit[cid] = epoch + (cost.size - 1)
            else:
                # Defer: schedule an appointment tau epochs from now, Eq. (6).
                revisit[cid] = epoch + self._revisit(b, a, w, garbage_now)
        return out, revisit

    def set_ratio(self, new_ratio: float) -> None:
        """The legacy cost depends on alpha, so its table is recomputed."""
        super().set_ratio(new_ratio)
        self.table = ContinuationTable(self.model.pdf, ratio=new_ratio,
                                       terminal_cost=self.terminal_cost)


class ContinuationTable:
    """The legacy cost table of the paper: L_b(a) of Eq. (3), for every size
    bucket b and age a. (The legacy cost is the continuation value of the
    optimal stopping problem of §4.2, hence the name of the class.)

    L_b(a) is the expected storage and IO cost that a live byte of bucket b
    and age a generates after it is copied into a new container: the garbage
    it leaves behind if it is deleted before that container is collected at
    age T, and another copy plus L_b(T) if it survives until then, minimized
    over T. The table is filled once by backward dynamic programming, in
    O(H^2) per bucket, and read in O(1) at decision time; it is recomputed
    only when the survival curves or alpha change.

    Attributes: W[b, a] = L_b(a); c_w = alpha. A byte that reaches the
    horizon H has no projected future, so L_b(H) = terminal_cost = 0.
    """

    def __init__(self, pdf: np.ndarray, ratio: float, terminal_cost: float = 0.0):
        pdf = np.asarray(pdf, dtype=np.float64)
        self.n_buckets, hp1 = pdf.shape
        self.H = hp1 - 1
        self.c_w = float(ratio)

        deaths = pdf[:, : self.H]
        immortal = pdf[:, self.H]
        tail = np.cumsum(deaths[:, ::-1], axis=1)[:, ::-1]
        S = np.empty_like(pdf)
        S[:, : self.H] = tail - deaths
        S[:, self.H] = 0.0
        S += immortal[:, None]
        self.S = np.clip(S, 0.0, 1.0)

        H = self.H
        self.W = np.zeros((self.n_buckets, H + 1))
        ages = np.arange(H + 1, dtype=np.float64)
        for b in range(self.n_buckets):
            S_b = self.S[b]
            # V[a] = S_b(a) * L_b(a): the recursion without conditioning on
            # survival to a. C[a] = sum of S_b(u) for u = 1..a, so the garbage
            # storage between a and T is S_b(a) * (T - a) - (C[T] - C[a]).
            C = np.concatenate(([0.0], np.cumsum(S_b[1:])))
            V = np.full(H + 1, np.inf)
            V[H] = terminal_cost * S_b[H]
            F = np.full(H + 1, np.inf)
            F[H] = -C[H] + V[H]              # no copy is charged at the horizon
            for a in range(H - 1, -1, -1):
                cand = S_b[a] * (ages[a + 1:] - a) + F[a + 1:]
                V[a] = cand.min() + C[a]
                F[a] = -C[a] + self.c_w * S_b[a] + V[a]
            with np.errstate(divide="ignore", invalid="ignore"):
                self.W[b] = np.where(S_b > 0, V / np.where(S_b > 0, S_b, 1.0), 0.0)


REGISTRY = {
    "threshold": ThresholdPolicy,
    "norns_w": NornsWPolicy,
}
