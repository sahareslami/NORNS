"""The workload: the creation time, size, size bucket and deletion time of
every object, drawn before the simulation starts.

When objects are created and deleted does not depend on GC or packing, so the
whole stream can be fixed up front. Every GC policy and every threshold then
sees exactly the same objects, and the differences between runs are due to
the policies alone.
"""

from __future__ import annotations

import numpy as np

from .config import SimConfig
from .lifetime import LifetimeModel


class Workload:
    __slots__ = ("n_objects", "size", "bucket", "birth", "death",
                 "arrivals_by_pack", "deaths_by_epoch", "horizon")

    def __init__(self, size, bucket, birth, death, horizon: int,
                 packs_total: int):
        self.n_objects = len(size)
        self.size = np.ascontiguousarray(size, dtype=np.float64)
        self.bucket = np.ascontiguousarray(bucket, dtype=np.int64)
        self.birth = np.ascontiguousarray(birth, dtype=np.int64)     # packing round
        self.death = np.ascontiguousarray(death, dtype=np.int64)     # GC epoch
        self.horizon = horizon

        order = np.argsort(self.birth, kind="stable")
        # objects created in each packing round
        split_at = np.searchsorted(self.birth[order],
                                   np.arange(1, packs_total))
        self.arrivals_by_pack = np.split(order, split_at)

        # objects deleted in each epoch; an object whose deletion falls at or
        # beyond the end of the run is never deleted
        mortal = np.nonzero(self.death < horizon)[0]
        dorder = mortal[np.argsort(self.death[mortal], kind="stable")]
        dsplit = np.searchsorted(self.death[dorder], np.arange(1, horizon))
        self.deaths_by_epoch = np.split(dorder, dsplit)

    # ------------------------------------------------------------------ #

    @classmethod
    def sampled(cls, model: LifetimeModel, cfg: SimConfig) -> "Workload":
        """Draw the objects of a corpus from its lifetime model.

        cfg.arrivals_per_pack objects are created in each packing round. Each
        object draws a size bucket, a size within it, and a lifetime from the
        bucket's distribution; it is deleted at its creation epoch + lifetime.
        """
        rng = np.random.default_rng(cfg.seed)
        packs_total = cfg.days * cfg.packs_per_epoch
        n = packs_total * cfg.arrivals_per_pack

        bucket, lifetime = model.sample_bucket_and_lifetime(n, rng)
        size = model.sample_size_within_bucket(bucket, rng)

        birth_pack = np.repeat(np.arange(packs_total), cfg.arrivals_per_pack)
        birth_epoch = birth_pack // cfg.packs_per_epoch
        death = np.minimum(birth_epoch + lifetime, cfg.days)

        return cls(size, bucket, birth_pack, death,
                   horizon=cfg.days, packs_total=packs_total)
