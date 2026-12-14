"""Simulation state: objects, containers and the garbage they hold.

Objects are described by the Workload arrays, which never change. This module
owns everything the simulation mutates: fragments (the bytes of one object
within one container), containers, each container's composition, and the pool
of objects waiting to be packed.

The composition of a container is the map {(size bucket, birth epoch): live
bytes}, updated in O(1) when an object is packed or deleted. It is all a GC
policy reads: NORNS needs the sizes and ages of a container's live objects
(Insights 1 and 2 of §4.1), not the objects themselves. Keying by birth epoch
means nothing is rewritten as time advances; an age is epoch - birth epoch,
computed at decision time.
"""

from __future__ import annotations

import numpy as np

from .workload import Workload


class SimState:
    def __init__(self, workload: Workload, container_bytes: float):
        self.w = workload
        self.container_bytes = float(container_bytes)

        # --- fragments (append-only; deleted ones are flagged, not removed) -
        self.frag_obj: list[int] = []
        self.frag_bytes: list[float] = []
        self.frag_container: list[int] = []
        self.frag_alive: list[bool] = []

        # object id -> its live fragments (objects in containers only)
        self.obj_frags: dict[int, list[int]] = {}

        # --- containers ----------------------------------------------------
        self.cont_birth: list[int] = []
        self.cont_live: list[float] = []
        self.cont_garbage: list[float] = []
        self.cont_alive: list[bool] = []
        self.cont_sealed: list[bool] = []
        self.cont_frags: list[list[int]] = []
        self.cont_comp: list[dict[tuple[int, int], float]] = []
        self.cont_storage_cost: list[float] = []   # garbage cost G: byte-epochs
        self.cont_last_accrued: list[int] = []

        self.open_container: int = -1      # the container currently being filled

        # --- pool: object id -> bytes waiting to be packed -------------------
        # A dict iterates in insertion order, which is arrival order, so FCFS
        # packing is plain iteration. Adding more bytes of an object already
        # in the pool keeps its position, which an object split across two
        # collected containers relies on.
        self.pool: dict[int, float] = {}

        # --- counters -------------------------------------------------------
        self.packed_new_bytes = 0.0        # bytes of new objects written
        self.packed_rewrite_bytes = 0.0    # live bytes rewritten by GC
        self.gc_read_bytes = 0.0           # live bytes read by GC
        self.died_in_pool_bytes = 0.0      # deleted while waiting to be packed
        self.containers_collected = 0
        self.containers_created = 0
        self.reclaimed_bytes = 0.0         # garbage bytes reclaimed by GC
        self.ever_packed: set[int] = set() # objects copied out by GC at least once

        # the same quantities for the current GC epoch, reset every epoch
        self.ep_incoming = 0.0
        self.ep_new = 0.0
        self.ep_rewrite = 0.0
        self.ep_read = 0.0
        self.ep_reclaimed = 0.0
        self.ep_created = 0
        self.ep_collected = 0

        # one row per collected container
        self.collection_log: list[tuple] = []
        # the composition of each collected container, one row per entry
        self.composition_log: list[tuple] = []

        # containers with a deletion in this epoch: the GC candidates
        self.touched: set[int] = set()

    # ------------------------------------------------------------------ #
    # pool

    def pool_add(self, obj_id: int, nbytes: float) -> None:
        self.pool[obj_id] = self.pool.get(obj_id, 0.0) + nbytes

    # ------------------------------------------------------------------ #
    # containers

    def new_container(self, epoch: int) -> int:
        cid = len(self.cont_birth)
        self.cont_birth.append(epoch)
        self.cont_live.append(0.0)
        self.cont_garbage.append(0.0)
        self.cont_alive.append(True)
        self.cont_sealed.append(False)
        self.cont_frags.append([])
        self.cont_comp.append({})
        self.cont_storage_cost.append(0.0)
        self.cont_last_accrued.append(epoch)
        self.containers_created += 1
        self.ep_created += 1
        return cid

    def accrue_storage(self, cid: int, epoch: int) -> None:
        """Add to the container's garbage cost the garbage it has held since
        it was last charged. Called before its garbage changes, and at the end
        of the run."""
        dt = epoch - self.cont_last_accrued[cid]
        if dt > 0:
            self.cont_storage_cost[cid] += self.cont_garbage[cid] * dt
            self.cont_last_accrued[cid] = epoch

    def pack_fragment(self, obj_id: int, nbytes: float, cid: int,
                      rewrite: bool) -> None:
        fid = len(self.frag_obj)
        self.frag_obj.append(obj_id)
        self.frag_bytes.append(nbytes)
        self.frag_container.append(cid)
        self.frag_alive.append(True)
        self.obj_frags.setdefault(obj_id, []).append(fid)
        self.cont_frags[cid].append(fid)
        self.cont_live[cid] += nbytes
        key = (int(self.w.bucket[obj_id]), int(self.birth_epoch(obj_id)))
        comp = self.cont_comp[cid]
        comp[key] = comp.get(key, 0.0) + nbytes
        if rewrite:
            self.packed_rewrite_bytes += nbytes
            self.ep_rewrite += nbytes
        else:
            self.packed_new_bytes += nbytes
            self.ep_new += nbytes

    def birth_epoch(self, obj_id: int) -> int:
        # The workload stores when an object is created as a packing round;
        # the engine converts it to a GC epoch once, up front.
        return self._birth_epoch[obj_id]

    def set_birth_epochs(self, birth_epoch: np.ndarray) -> None:
        self._birth_epoch = birth_epoch

    # ------------------------------------------------------------------ #
    # deletions

    def apply_deaths(self, obj_ids: np.ndarray, epoch: int) -> None:
        for oid in obj_ids:
            oid = int(oid)
            # bytes still waiting to be packed never become garbage
            if oid in self.pool:
                self.died_in_pool_bytes += self.pool.pop(oid)
            frags = self.obj_frags.pop(oid, None)
            if not frags:
                continue
            key_bucket = int(self.w.bucket[oid])
            key = (key_bucket, int(self._birth_epoch[oid]))
            for fid in frags:
                if not self.frag_alive[fid]:
                    continue
                self.frag_alive[fid] = False
                cid = self.frag_container[fid]
                nbytes = self.frag_bytes[fid]
                # charge the garbage held so far before the amount changes
                self.accrue_storage(cid, epoch)
                self.cont_live[cid] -= nbytes
                self.cont_garbage[cid] += nbytes
                comp = self.cont_comp[cid]
                left = comp.get(key, 0.0) - nbytes
                if left <= 1e-9:
                    comp.pop(key, None)
                else:
                    comp[key] = left
                if self.cont_alive[cid]:
                    self.touched.add(cid)

    # ------------------------------------------------------------------ #
    # collection

    def collect(self, cid: int, epoch: int) -> None:
        """GC one container: its live objects are read and go back to the pool
        to be repacked (rewritten) into new containers; its garbage is
        reclaimed."""
        assert self.cont_alive[cid]
        self.accrue_storage(cid, epoch)

        live = self.cont_live[cid]
        garbage = self.cont_garbage[cid]
        total = live + garbage
        self.collection_log.append((
            cid, epoch, self.cont_birth[cid], live, garbage,
            self.cont_storage_cost[cid],
            (garbage / total * 100.0) if total > 0 else 0.0,
            len(self.cont_comp[cid]),
        ))
        for (bucket, birth), nbytes in self.cont_comp[cid].items():
            self.composition_log.append((cid, epoch, bucket, birth, nbytes))

        self.gc_read_bytes += live
        self.ep_read += live
        self.reclaimed_bytes += garbage
        self.ep_reclaimed += garbage
        for fid in self.cont_frags[cid]:
            if not self.frag_alive[fid]:
                continue
            self.frag_alive[fid] = False
            oid = self.frag_obj[fid]
            lst = self.obj_frags.get(oid)
            if lst is not None:
                lst.remove(fid)
                if not lst:
                    del self.obj_frags[oid]
            self.ever_packed.add(oid)
            self.pool_add(oid, self.frag_bytes[fid])
        self.cont_alive[cid] = False
        self.cont_live[cid] = 0.0
        self.cont_garbage[cid] = 0.0
        self.cont_frags[cid] = []
        self.cont_comp[cid] = {}
        self.containers_collected += 1
        self.ep_collected += 1
        if cid == self.open_container:
            self.open_container = -1

    # ------------------------------------------------------------------ #
    # totals for the metrics

    def reset_epoch_counters(self) -> None:
        self.ep_incoming = self.ep_new = self.ep_rewrite = 0.0
        self.ep_read = self.ep_reclaimed = 0.0
        self.ep_created = self.ep_collected = 0

    def finalise(self, epoch: int) -> None:
        """Charge the garbage held by the containers that were never
        collected, up to the end of the run."""
        for cid in range(len(self.cont_birth)):
            if self.cont_alive[cid]:
                self.accrue_storage(cid, epoch)

    def totals(self) -> tuple[float, float, int]:
        alive = [i for i in range(len(self.cont_birth)) if self.cont_alive[i]]
        live = sum(self.cont_live[i] for i in alive)
        garbage = sum(self.cont_garbage[i] for i in alive)
        return live, garbage, len(alive)
