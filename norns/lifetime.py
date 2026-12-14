"""Survival functions of object lifetimes, one per size bucket (§4.5).

NORNS partitions objects into size buckets and estimates one empirical
survival curve S_b(a) per bucket b: the probability that an object of the
bucket survives beyond age a (Figure 4). From the survival counts of a trace,
for each bucket:

    deletion rate(a) = deaths(a) / objects alive at age a
    S_b(a)           = product over a' <= a of (1 - deletion rate(a'))
    pdf(a)           = deletion rate(a) * S_b(a), normalised

where the objects alive at age a are the running sum of arrivals - departures.
The estimate is truncated at the horizon H: pdf[0:H] is the probability of
deletion at ages 0..H-1 (in epochs) and pdf[H] the probability of surviving
beyond the horizon.

Two details of the estimate:
  * The deletion rate is clamped to [0, 1), because the trace has a few
    (bucket, age) rows where deaths exceed the estimate of objects alive.
  * A bucket with no arrivals in the trace is given no deletions at all.

The model is used twice: by the Workload, to draw the lifetime of every
simulated object, and by NORNS, to estimate future deletions. The two may be
given different models; see SimConfig.policy_model.
"""

from __future__ import annotations

import numpy as np


class LifetimeModel:
    """Lifetime distribution and survival curve S_b(a) of every size bucket,
    for ages a = 0..H in epochs."""

    def __init__(self, pdf: np.ndarray, bucket_edges: np.ndarray,
                 bucket_arrival_prob: np.ndarray):
        """
        Args:
            pdf: (n_buckets, H+1). Columns 0..H-1: probability of deletion at
                age a; column H: probability of surviving beyond the horizon.
                Rows sum to 1.
            bucket_edges: (n_buckets,) upper edge in bytes of each bucket.
            bucket_arrival_prob: (n_buckets,) share of created objects that
                fall in each bucket.
        """
        self.pdf = np.ascontiguousarray(pdf, dtype=np.float64)
        self.n_buckets, hp1 = self.pdf.shape
        self.horizon = hp1 - 1
        self.bucket_edges = np.asarray(bucket_edges, dtype=np.int64)
        self.bucket_arrival_prob = np.asarray(bucket_arrival_prob, dtype=np.float64)

        # survival[b, a] = S_b(a) = P(lifetime > a). Objects that survive
        # beyond the horizon are included, so S_b(H) is their share.
        deaths = self.pdf[:, : self.horizon]
        immortal = self.pdf[:, self.horizon]
        tail = np.cumsum(deaths[:, ::-1], axis=1)[:, ::-1]     # sum_{j>=a}
        S = np.empty_like(self.pdf)
        S[:, : self.horizon] = tail - deaths                   # sum_{j>a}
        S[:, self.horizon] = 0.0
        S += immortal[:, None]
        self.survival = np.clip(S, 0.0, 1.0)

    # ------------------------------------------------------------------ #

    @classmethod
    def from_survival_counts(cls, table, horizon: int) -> "LifetimeModel":
        """Estimate the survival curves from the survival counts of one corpus
        (the format of the Google trace).

        Args:
            table: pandas DataFrame with columns age_days, deaths, arrivals,
                departures, size_bucket_bytes (already filtered to one corpus).
            horizon: the horizon H of the estimate, in epochs (= days).
        """
        eps = 1e-12
        buckets = np.sort(table["size_bucket_bytes"].unique())
        n = len(buckets)
        pdf = np.zeros((n, horizon + 1), dtype=np.float64)

        arrivals = (table.groupby("size_bucket_bytes")["arrivals"].sum()
                    .reindex(buckets, fill_value=0.0).to_numpy())
        total = arrivals.sum()
        bucket_prob = arrivals / total if total > 0 else np.full(n, 1.0 / n)

        for i, b in enumerate(buckets):
            g = (table[table["size_bucket_bytes"] == b]
                 .set_index("age_days").sort_index())
            if len(g) == 0 or g["arrivals"].sum() <= 0:
                pdf[i, horizon] = 1.0
                continue

            at_risk = (g["arrivals"] - g["departures"]).cumsum()
            hazard = (g["deaths"] / at_risk).to_numpy()
            hazard = np.clip(np.nan_to_num(hazard, nan=0.0), 0.0, 1.0 - eps)

            survival = np.exp(np.cumsum(np.log1p(-hazard)))
            density = hazard * survival
            total_d = density.sum()
            if total_d <= 0:
                pdf[i, horizon] = 1.0
                continue
            density /= total_d

            head = density[:horizon]
            pdf[i, : len(head)] = head
            pdf[i, horizon] = density[horizon:].sum()
            pdf[i] /= pdf[i].sum()

        return cls(pdf, buckets, bucket_prob)

    # ------------------------------------------------------------------ #

    def sample_bucket_and_lifetime(self, n: int, rng: np.random.Generator):
        """Draw n (bucket_index, lifetime_epochs) pairs.

        A lifetime equal to `horizon` means the object survives beyond the
        horizon.
        """
        buckets = rng.choice(self.n_buckets, size=n, p=self.bucket_arrival_prob)
        lifetimes = np.empty(n, dtype=np.int64)
        for b in np.unique(buckets):
            idx = np.nonzero(buckets == b)[0]
            lifetimes[idx] = rng.choice(self.horizon + 1, size=len(idx),
                                        p=self.pdf[b])
        return buckets.astype(np.int64), lifetimes

    def sample_size_within_bucket(self, buckets: np.ndarray,
                                  rng: np.random.Generator) -> np.ndarray:
        """Draw each object's size uniformly within its size bucket."""
        lo = np.empty(len(buckets))
        hi = np.empty(len(buckets))
        lower_edges = np.concatenate(([1], self.bucket_edges[:-1]))
        lo = lower_edges[buckets]
        hi = self.bucket_edges[buckets]
        return rng.uniform(lo, hi)
