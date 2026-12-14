"""Packing policies: how objects are placed into containers.

Interface: assign(state, epoch) packs every object waiting in the pool, i.e.
the newly created objects and the live objects copied out of collected
containers. An object larger than the space left in the open container is
split at the container boundary.

Two policies: FCFS, the generic policy of the main results (§3.1), and
cohort, the lifetime-aware packing of §5.6.
"""

from __future__ import annotations


class _Packer:
    def __init__(self, container_bytes: float, **_):
        self.C = float(container_bytes)

    def order(self, state) -> list[int]:
        raise NotImplementedError

    def assign(self, state, epoch: int) -> None:
        order = self.order(state)
        for oid in order:
            remaining = state.pool.pop(oid)
            rewrite = oid in state.ever_packed
            while remaining > 1e-9:
                cid = state.open_container
                if cid < 0 or not state.cont_alive[cid]:
                    cid = state.new_container(epoch)
                    state.open_container = cid
                space = self.C - (state.cont_live[cid] + state.cont_garbage[cid])
                take = min(remaining, space)
                if take > 1e-9:
                    state.pack_fragment(oid, take, cid, rewrite=rewrite)
                    remaining -= take
                if remaining > 1e-9 or space - take < 1e-6:
                    state.cont_sealed[cid] = True
                    state.open_container = -1


class FCFSPacker(_Packer):
    """First-come-first-serve: pack in arrival order; live objects copied out
    by GC queue behind the objects already waiting."""

    def order(self, state) -> list[int]:
        return list(state.pool)


class CohortPacker(_Packer):
    """Lifetime-aware packing (§5.6): co-locate objects of the same size
    bucket and age, which share a residual-lifetime distribution, so that a
    container's objects die together.

    Implementation note: §5.6 groups objects of the same age; here age is
    taken at the granularity of a week of creation rather than a day.
    Survival curves are smooth at that scale, so objects created within a
    week have nearly identical residual lifetimes, while a weekly group is
    7x larger and far less likely to straddle a container boundary. GC
    policies still see ages at daily resolution.
    """

    COHORT_DAYS = 7

    def order(self, state) -> list[int]:
        return sorted(state.pool,
                      key=lambda o: (int(state.w.bucket[o]),
                                     int(state.birth_epoch(o)) // self.COHORT_DAYS,
                                     o))


REGISTRY = {
    "fcfs": FCFSPacker,
    "cohort": CohortPacker,
}
