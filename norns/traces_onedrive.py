"""Microsoft OneDrive trace (§5.1): the creation (Method=1) and deletion
(Method=2) requests of a single day, each with a timestamp and a size. Every
deletion also carries the creation time of its object, hence its lifetime.

Lifetimes are observed only for the objects deleted that day, so the survival
curve of a size bucket is estimated as

    P(deleted at age a) = deletions of objects of age a / objects created,

which assumes that objects are created at a constant rate. The oldest deleted
object bounds the horizon at roughly 90 days; beyond it the curve follows the
tail model: constant_hazard extrapolates the deletion rate of the final two
weeks, immortal assumes no further deletions.
"""
import numpy as np
import pandas as pd
from .lifetime import LifetimeModel

BUCKET_EDGES = np.array([1, 16e3, 64e3, 256e3, 1e6, 4e6, 16e6, 64e6, 2.2e9])  # bytes


def _stationary_pdf(death_age, n_creates, horizon):
    """Survival curve and the oldest observed age, from the ages at deletion
    and the number of objects created during the trace.

    P(deleted at age a) = deletions at age a / objects created. This holds
    when objects are created at a constant rate. Every deletion is used,
    including those of objects created before the trace began: with a
    one-day trace, that is where the lifetime information is."""
    d = np.bincount(np.clip(death_age, 0, horizon - 1), minlength=horizon)
    f = d / max(n_creates, 1)
    total = f.sum()
    if total > 1.0:                       # more deletions than creations: renormalise
        print(f"  warning: deaths/creates = {total:.2f} > 1; renormalising")
        f /= total
    L = int(np.max(death_age)) if len(death_age) else 0
    S = np.concatenate(([1.0], 1.0 - np.cumsum(f)))     # survival curve
    return np.clip(S, 0.0, 1.0), min(L, horizon - 1)


def load_onedrive(path, horizon, tail="immortal", verbose=True):
    """Survival curves of the OneDrive corpus, one per size bucket. A bucket
    with fewer than 500 created objects uses the curve of the whole corpus."""
    df = pd.read_csv(path, parse_dates=["Time", "CreateTime"])
    df = df[df.Length > 0]
    t0, t1 = df.Time.min(), df.Time.max()
    creates = df[df.Method == 1]
    deaths = df[df.Method == 2]
    nb = len(BUCKET_EDGES) - 1
    cb = np.clip(np.digitize(creates.Length, BUCKET_EDGES) - 1, 0, nb - 1)
    db = np.clip(np.digitize(deaths.CreateLength, BUCKET_EDGES) - 1, 0, nb - 1)
    death_age = (deaths.Time - deaths.CreateTime).dt.days.to_numpy()
    bad = ~np.isfinite(death_age) | (death_age < 0)
    if bad.any():
        print(f"  dropping {int(bad.sum())} deletions with missing/negative age")
        death_age, db = death_age[~bad], db[~bad]
    death_age = death_age.astype(np.int64)
    arrival_prob = np.bincount(cb, minlength=nb) / len(cb)
    pdf = np.zeros((nb, horizon + 1))
    S_pool, L_pool = _stationary_pdf(death_age, len(creates), horizon)
    for b in range(nb):
        nc, md = int((cb == b).sum()), db == b
        if nc >= 500:
            S, L = _stationary_pdf(death_age[md], nc, horizon)
        else:
            S, L = S_pool.copy(), L_pool
        S = _apply_tail(S, L, horizon, tail)
        pdf[b, :horizon] = S[:horizon] - S[1:horizon + 1]
        pdf[b, horizon] = S[horizon]
        if verbose:
            print(f"  bucket {b}: creates={nc:>7} deaths={int(md.sum()):>7} "
                  f"L_obs={L:>3}d S(L)={S[L]:.3f} arrival_prob={arrival_prob[b]:.3f}")
    if verbose:
        print(f"onedrive: window {(t1 - t0).days}d, {len(creates)} creates, "
              f"{len(deaths)} deaths, tail={tail}")
    return LifetimeModel(pdf, BUCKET_EDGES, arrival_prob)


def _apply_tail(S, L, horizon, tail):
    """Extend the survival curve beyond L, the oldest observed age."""
    if tail == "immortal":
        S[L:] = S[L]
    elif tail == "constant_hazard":
        lo = max(1, L - 14)
        h = 1.0 - (S[L] / S[lo]) ** (1.0 / (L - lo)) if S[lo] > 0 else 0.0
        for a in range(L, horizon):
            S[a + 1] = S[a] * (1.0 - h)
    else:
        raise ValueError(f"unknown tail model {tail!r}")
    return S