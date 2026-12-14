"""Analyze the Microsoft OneDrive trace (data/README.md describes it).

    python3 experiments/trace_analyzer_onedrive.py          # tables and figures
    python3 experiments/trace_analyzer_onedrive.py --format png --out DIR

Prints:
  * a summary: the requests of the trace, the bytes they create and delete,
    and the ages of the deleted objects;
  * the object-size distribution, by created objects, by created bytes and
    by deleted objects;
  * per size bucket, the share of objects still alive at a few ages.

Writes three figures to <out>/:
  * onedrive_survival_functions   survival function of the corpus and of each
                                  size bucket; solid where the trace observes
                                  deletions, dashed where it is extrapolated
  * onedrive_deletion_ages        the deleted objects by their age at deletion
  * onedrive_size_distribution    share of created objects, created bytes and
                                  deleted objects per size bucket

The survival function is estimated exactly as the simulator does, with the
functions of norns/traces_onedrive.py. The trace covers a single day, so a
lifetime is known only for the objects deleted on that day. Assuming that
objects are created at a constant rate,

    P(deleted at age a) = deletions of objects of age a / objects created,

per size bucket. The oldest deleted object is about 75 days old; beyond that
age the curve follows the tail model (--tail): constant_hazard, used in the
paper, continues with the deletion rate of the final two weeks, and immortal
assumes no further deletions.
"""

from __future__ import annotations

import argparse
import pathlib
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

REPO = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "experiments"))

from norns.traces_onedrive import (BUCKET_EDGES, _apply_tail,   # noqa: E402
                                   _stationary_pdf)
from trace_analyzer import BUCKET_MARKERS, STYLE, _save, _shades  # noqa: E402

TRACE = REPO / "data" / "microsoft" / "onedrive_events.csv"
COLUMNS = ("Time", "Method", "Length", "CreateTime", "CreateMethod",
           "CreateLength")
CREATE, DELETE = 1, 2                    # values of the Method column
COLOR = "#2CA02C"
SUMMARY_AGES = (7, 30, 60, 90, 365, 1000)        # days
MIN_CREATES = 500      # below this, a bucket uses the curve of the whole corpus
N_BUCKETS = len(BUCKET_EDGES) - 1


# ============================================================
# The trace
# ============================================================
def load_trace(path) -> pd.DataFrame:
    df = pd.read_csv(path, parse_dates=["Time", "CreateTime"])
    missing = set(COLUMNS) - set(df.columns)
    if missing:
        raise SystemExit(f"{path}: missing columns {sorted(missing)}")
    unknown = sorted(set(df["Method"]) - {CREATE, DELETE})
    if unknown:
        raise SystemExit(f"{path}: unknown values {unknown} in the Method "
                         f"column; expected 1 (creation) and 2 (deletion)")
    return df


def decimal_bytes(n: float) -> str:
    for unit, size in (("GB", 1e9), ("MB", 1e6), ("KB", 1e3)):
        if n >= size:
            return f"{n / size:g} {unit}"
    return f"{n:g} B"


def bucket_labels() -> list:
    """The size range of each bucket, e.g. '16 KB–64 KB'. Objects larger
    than the last edge are counted in the last bucket."""
    labels = [f"≤ {decimal_bytes(BUCKET_EDGES[1])}"]
    labels += [f"{decimal_bytes(lo)}–{decimal_bytes(hi)}"
               for lo, hi in zip(BUCKET_EDGES[1:-2], BUCKET_EDGES[2:-1])]
    return labels + [f"> {decimal_bytes(BUCKET_EDGES[-2])}"]


def bucket_of(lengths) -> np.ndarray:
    return np.clip(np.digitize(lengths, BUCKET_EDGES) - 1, 0, N_BUCKETS - 1)


class Events:
    """The creations and deletions the simulator uses: objects of size zero
    are left out, and so are the deletions whose creation time is unknown,
    as their lifetime cannot be computed."""

    def __init__(self, df: pd.DataFrame):
        self.raw = df
        used = df[df.Length > 0]
        self.creates = used[used.Method == CREATE]
        deletes = used[used.Method == DELETE]
        age = (deletes.Time - deletes.CreateTime).dt.days
        self.unknown_age = int(age.isna().sum())
        self.deletes = deletes[age.notna() & (age >= 0)]
        self.age = age[age.notna() & (age >= 0)].to_numpy().astype(np.int64)
        self.create_bucket = bucket_of(self.creates.Length)
        self.delete_bucket = bucket_of(self.deletes.CreateLength)


# ============================================================
# Survival analysis
# ============================================================
def survival_curves(ev: Events, horizon: int, tail: str):
    """Survival function S(a), a = 0..horizon, of the whole corpus and of each
    size bucket, with the oldest observed age of each.

    Returns (pooled, buckets): pooled is (S, L), buckets is a list of
    (S, L, own), where own is False for a bucket that has too few created
    objects and uses the curve of the whole corpus."""
    def extend(S, L):
        return _apply_tail(S.copy(), L, horizon, tail), L

    S_pool, L_pool = _stationary_pdf(ev.age, len(ev.creates), horizon)
    buckets = []
    for b in range(N_BUCKETS):
        n = int((ev.create_bucket == b).sum())
        if n >= MIN_CREATES:
            S, L = _stationary_pdf(ev.age[ev.delete_bucket == b], n, horizon)
            buckets.append((*extend(S, L), True))
        else:
            buckets.append((*extend(S_pool, L_pool), False))
    return extend(S_pool, L_pool), buckets


# ============================================================
# Tables
# ============================================================
def print_summary(ev: Events) -> None:
    raw = ev.raw
    is_create, is_delete = raw.Method == CREATE, raw.Method == DELETE
    rows = [
        ("first request", raw.Time.min()),
        ("last request", raw.Time.max()),
        ("requests", len(raw)),
        ("  creations", int(is_create.sum())),
        ("  deletions", int(is_delete.sum())),
        ("requests for objects of size zero (not used)", int((raw.Length == 0).sum())),
        ("deletions without a creation time (not used)", ev.unknown_age),
        ("creations used", len(ev.creates)),
        ("deletions used", len(ev.deletes)),
        ("created bytes (GB)", round(ev.creates.Length.sum() / 1e9, 1)),
        ("deleted bytes, deletions used (GB)", round(ev.deletes.CreateLength.sum() / 1e9, 1)),
        ("deletions used / creations used (%)", round(100 * len(ev.deletes) / len(ev.creates), 1)),
        ("youngest deleted object (days)", int(ev.age.min())),
        ("median age at deletion (days)", int(np.median(ev.age))),
        ("oldest deleted object (days)", int(ev.age.max())),
    ]
    print("=== Summary ===")
    for what, value in rows:
        print(f"{what:<46} {value}")


def print_size_distribution(ev: Events) -> pd.DataFrame:
    """Share (%) of created objects, created bytes and deleted objects per
    size bucket. Returns the table, for the figure."""
    def share(buckets, weights=None):
        t = np.bincount(buckets, weights=weights, minlength=N_BUCKETS)
        return 100 * t / t.sum()

    t = pd.DataFrame({
        "created objects": share(ev.create_bucket),
        "created bytes": share(ev.create_bucket, ev.creates.Length.to_numpy()),
        "deleted objects": share(ev.delete_bucket),
    }, index=bucket_labels())
    print("\n=== Size distribution: % per size bucket ===")
    print(t.round(2).to_string())
    return t


def print_survival(ev: Events, pooled, buckets, tail: str) -> None:
    ages = [a for a in SUMMARY_AGES if a < len(pooled[0])]
    rows = {}
    for label, (S, L, own) in zip(["All sizes"] + bucket_labels(),
                                  [(*pooled, True)] + buckets):
        row = {"oldest deletion (days)": L}
        for a in ages:
            row[f"alive after {a} days (%)"] = round(100 * S[a], 1)
        rows[label + ("" if own else " *")] = row
    print(f"\n=== Share of objects still alive (beyond the oldest deletion: "
          f"{tail} tail) ===")
    table = pd.DataFrame(rows).T
    table.insert(0, "oldest deletion (days)",
                 table.pop("oldest deletion (days)").astype(int))
    print(table.to_string())
    if not all(own for _, _, own in buckets):
        print(f"* fewer than {MIN_CREATES} created objects: the curve of all "
              f"sizes is used")


# ============================================================
# Figures
# ============================================================
def plot_survival(pooled, buckets, out, fmt, max_age: int, tail: str) -> None:
    """Survival function of the corpus (left) and of its size buckets
    (right): solid up to the oldest deleted object, dashed beyond it."""
    labels = bucket_labels()
    shades = _shades(COLOR, N_BUCKETS)
    ages = np.arange(max_age + 1)

    def draw(ax, S, L, **style):
        L = min(L, max_age)
        ax.plot(ages[:L + 1], S[:L + 1], **style)
        style.pop("label", None)
        style.pop("marker", None)
        ax.plot(ages[L:], S[L:max_age + 1], linestyle="--", **style)

    fig, axes = plt.subplots(1, 2, figsize=(12, 4.6), sharey=True)
    draw(axes[0], *pooled, color=COLOR, linewidth=2.8)
    axes[0].set_title("All sizes")
    for b, (S, L, own) in enumerate(buckets):
        if own:
            draw(axes[1], S, L, color=shades[b], marker=BUCKET_MARKERS[b],
                 markersize=7, markevery=max(1, min(L, max_age) // 8),
                 label=labels[b])
    axes[1].set_title("By size bucket")
    axes[1].legend(title="Size bucket", loc="center left",
                   bbox_to_anchor=(1.0, 0.5))
    axes[0].set_ylabel("Survival function")
    for ax in axes:
        ax.set_xlabel("Object age (days)")
        ax.set_ylim(0, 1.02)
    fig.suptitle(f"Dashed: extrapolated ({tail} tail)", fontsize=13, y=0.0)
    fig.tight_layout()
    _save(fig, out, "onedrive_survival_functions", fmt)


def plot_deletion_ages(ev: Events, out, fmt) -> None:
    """The deleted objects by their age at deletion, as a share of the
    objects and of the bytes deleted."""
    last = int(ev.age.max())
    by_objects = np.bincount(ev.age, minlength=last + 1)
    by_bytes = np.bincount(ev.age, weights=ev.deletes.CreateLength.to_numpy(),
                           minlength=last + 1)
    fig, axes = plt.subplots(1, 2, figsize=(12, 4.2), sharex=True)
    for ax, counts, title in ((axes[0], by_objects, "Deleted objects"),
                              (axes[1], by_bytes, "Deleted bytes")):
        ax.bar(np.arange(last + 1), 100 * counts / counts.sum(), width=0.9,
               color=COLOR)
        ax.set_title(title)
        ax.set_xlabel("Age at deletion (days)")
        ax.grid(False, axis="x")
    axes[0].set_ylabel("Share (%)")
    fig.tight_layout()
    _save(fig, out, "onedrive_deletion_ages", fmt)


def plot_size_distribution(table: pd.DataFrame, out, fmt) -> None:
    """Share of created objects, created bytes and deleted objects per size
    bucket."""
    x = np.arange(len(table))
    width = 0.27
    colors = _shades(COLOR, 3)
    fig, ax = plt.subplots(figsize=(11, 4.4))
    for i, column in enumerate(table.columns):
        ax.bar(x + (i - 1) * width, table[column], width=width,
               color=colors[i], edgecolor="white", label=column.capitalize())
    ax.set_xticks(x)
    ax.set_xticklabels(table.index, rotation=25, ha="right")
    ax.set_xlabel("Size bucket")
    ax.set_ylabel("Share (%)")
    ax.grid(False, axis="x")
    ax.legend(loc="best")
    fig.tight_layout()
    _save(fig, out, "onedrive_size_distribution", fmt)


# ============================================================
def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--trace", default=str(TRACE),
                    help="the OneDrive trace")
    ap.add_argument("--out", default=str(REPO / "results" / "trace_analysis"),
                    help="directory for the figures")
    ap.add_argument("--format", default="pdf", choices=["pdf", "png"])
    ap.add_argument("--max-age", type=int, default=365,
                    help="oldest object age shown in the survival figure, in days")
    ap.add_argument("--tail", default="constant_hazard",
                    choices=["constant_hazard", "immortal"],
                    help="survival beyond the oldest deleted object")
    args = ap.parse_args()
    if args.max_age < 1:
        ap.error("--max-age must be at least 1")

    ev = Events(load_trace(args.trace))
    horizon = max(args.max_age, max(SUMMARY_AGES)) + 1
    pooled, buckets = survival_curves(ev, horizon, args.tail)

    plt.rcParams.update(STYLE)
    pd.set_option("display.width", 200)
    print_summary(ev)
    sizes = print_size_distribution(ev)
    print_survival(ev, pooled, buckets, args.tail)

    out = pathlib.Path(args.out)
    print("\n=== Figures ===")
    plot_survival(pooled, buckets, out, args.format, args.max_age, args.tail)
    plot_deletion_ages(ev, out, args.format)
    plot_size_distribution(sizes, out, args.format)


if __name__ == "__main__":
    main()
