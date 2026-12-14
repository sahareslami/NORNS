"""Trace loaders.

The Google trace (§5.1) reports object survival counts per corpus, object age
(days) and size bucket; it is turned into the per-bucket survival curves of a
LifetimeModel.
"""

from __future__ import annotations

import pandas as pd

from .lifetime import LifetimeModel


def load_google(path: str, corpus_id: str, horizon: int) -> LifetimeModel:
    """Survival curves of one Google corpus, up to the given horizon."""
    df = pd.read_csv(path)
    got = df[df["corpus_id"] == corpus_id]
    if len(got) == 0:
        known = sorted(df["corpus_id"].unique())
        raise ValueError(f"corpus_id {corpus_id!r} not in trace; have {known}")
    return LifetimeModel.from_survival_counts(got, horizon)
