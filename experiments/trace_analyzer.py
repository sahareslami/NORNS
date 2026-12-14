"""Analyze the Google object survival trace (data/README.md describes it).

    python3 experiments/trace_analyzer.py                 # tables and figures
    python3 experiments/trace_analyzer.py --format png --out DIR

Prints, for each corpus (A, B, C, D):
  * a summary: size buckets, oldest object, share of objects still alive at a
    few ages;
  * the object-size distribution, by objects, by bytes and by deleted bytes;
  * the statements of §4.1 of the paper that are read off the trace.

Writes four figures to <out>/:
  * survival_functions       survival function of each corpus, and of each
                             size bucket within a corpus (Fig. 4 of the paper)
  * survival_objects_vs_bytes  share of objects vs share of bytes still alive
  * hazard_functions         probability of deletion per day and per week
  * size_distribution        share of objects, bytes and deleted bytes per
                             size bucket

The survival function is estimated as in norns/lifetime.py: the trace reports,
per object age, the objects that arrive under observation, those that depart
(deleted, or still alive when the observation ends) and those that are deleted.
The objects observed at age a are the running sum of arrivals - departures;
the deletion rate (hazard) at age a is deaths(a) divided by that number; and
the survival function S(a) is the product of (1 - hazard) up to age a.
"""

from __future__ import annotations

import argparse
import pathlib

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.colors import to_rgb
from matplotlib.lines import Line2D
from matplotlib.patches import Patch

REPO = pathlib.Path(__file__).resolve().parent.parent
TRACE = REPO / "data" / "google" / "object_deletion_events.csv"

CORPUSES = ("A", "B", "C", "D")
CORPUS_COLORS = {"A": "#1F77B4", "B": "#D62728", "C": "#9467BD", "D": "goldenrod"}
BUCKET_MARKERS = ["o", "s", "D", "^", "v", "P", "X", ">", "<"]
SUMMARY_AGES = (7, 30, 90, 365, 1000)          # days
DPI = 150

STYLE = {
    "font.family": "serif",
    "font.size": 14,
    "axes.titlesize": 17,
    "axes.titleweight": "bold",
    "axes.labelsize": 17,
    "xtick.labelsize": 13,
    "ytick.labelsize": 13,
    "legend.fontsize": 13,
    "legend.frameon": False,
    "lines.linewidth": 2.2,
    "axes.grid": True,
    "grid.linestyle": "--",
    "grid.alpha": 0.3,
}


# ============================================================
# The trace
# ============================================================
def load_trace(path) -> pd.DataFrame:
    df = pd.read_csv(path)
    need = {"corpus_id", "size_bucket_bytes", "age_days", "deaths", "arrivals",
            "departures", "weighted_deaths", "weighted_arrivals",
            "weighted_departures"}
    missing = need - set(df.columns)
    if missing:
        raise SystemExit(f"{path}: missing columns {sorted(missing)}")
    unknown = sorted(set(df["corpus_id"]) - set(CORPUSES))
    if unknown:
        raise SystemExit(f"{path}: unknown corpus ids {unknown}; expected "
                         f"{list(CORPUSES)} (see data/README.md)")
    return df


def human_bytes(n: float) -> str:
    n = float(n)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024:
            return f"{n:g} {unit}"
        n /= 1024
    return f"{n:g} PB"


def bucket_labels(edges) -> dict:
    """Upper edge of a size bucket -> its range, e.g. '4 KB–1 MB'."""
    labels, prev = {}, None
    for edge in sorted(edges):
        labels[edge] = (f"≤ {human_bytes(edge)}" if prev is None
                        else f"{human_bytes(prev)}–{human_bytes(edge)}")
        prev = edge
    return labels


# ============================================================
# Survival analysis
# ============================================================
def life_table(rows: pd.DataFrame, by_bytes: bool = False,
               age: str = "age_days") -> pd.DataFrame:
    """Hazard and survival function per age for the given rows of the trace.

    Rows of several size buckets are pooled. With by_bytes, the byte-weighted
    columns are used: the result is the share of bytes, not of objects, that
    survive. Returns a table indexed by age with columns hazard and survival.
    """
    prefix = "weighted_" if by_bytes else ""
    g = (rows.groupby(age)[[prefix + "deaths", prefix + "arrivals",
                            prefix + "departures"]].sum().sort_index())
    observed = (g[prefix + "arrivals"] - g[prefix + "departures"]).cumsum()
    with np.errstate(divide="ignore", invalid="ignore"):
        hazard = (g[prefix + "deaths"] / observed).to_numpy()
    # A few ages have more deletions than observed objects, or none observed.
    hazard = np.clip(np.nan_to_num(hazard, nan=0.0, posinf=0.0, neginf=0.0),
                     0.0, 1.0 - 1e-9)
    return pd.DataFrame({"hazard": hazard,
                         "survival": np.cumprod(1.0 - hazard)}, index=g.index)


def survival_curve(rows: pd.DataFrame, max_age: int,
                   by_bytes: bool = False) -> np.ndarray:
    """S(a) for a = 0..max_age. Ages without a row in the trace have no
    deletions, so the curve stays flat across them."""
    table = life_table(rows, by_bytes)
    curve = table["survival"].reindex(range(0, max_age + 1)).ffill()
    return curve.fillna(1.0).to_numpy()


# ============================================================
# Tables
# ============================================================
def print_summary(df: pd.DataFrame) -> None:
    rows = {}
    for c in CORPUSES:
        g = df[df.corpus_id == c]
        curve = survival_curve(g, max(SUMMARY_AGES))
        row = {
            "size buckets": g["size_bucket_bytes"].nunique(),
            "oldest object (days)": int(g["age_days"].max()),
            "oldest deletion (days)": int(g.loc[g.deaths > 0, "age_days"].max()),
            "deleted while observed (%)": 100 * g["deaths"].sum() / g["arrivals"].sum(),
        }
        for a in SUMMARY_AGES:
            row[f"alive after {a} days (%)"] = 100 * curve[a]
        rows[f"Corpus {c}"] = row
    print("=== Summary ===")
    print(pd.DataFrame(rows).round(2).to_string())


def size_distribution(df: pd.DataFrame, column: str) -> pd.DataFrame:
    """Share (%) of a column per size bucket (rows) and corpus (columns)."""
    t = df.pivot_table(index="size_bucket_bytes", columns="corpus_id",
                       values=column, aggfunc="sum", fill_value=0.0)
    return 100 * t[list(CORPUSES)] / t[list(CORPUSES)].sum()


def print_size_distribution(df: pd.DataFrame) -> None:
    labels = bucket_labels(df["size_bucket_bytes"].unique())
    for title, column in (("objects", "arrivals"),
                          ("bytes", "weighted_arrivals"),
                          ("deleted bytes", "weighted_deaths")):
        t = size_distribution(df, column)
        t.index = [labels[b] for b in t.index]
        t.columns = [f"Corpus {c}" for c in t.columns]
        print(f"\n=== Size distribution: % of {title} per size bucket ===")
        print(t.round(2).to_string())


def print_paper_statements(df: pd.DataFrame) -> None:
    """The statements of §4.1 of the paper that describe the trace."""
    def curve(corpus, bucket=None):
        g = df[df.corpus_id == corpus]
        if bucket is not None:
            g = g[g.size_bucket_bytes == bucket]
        return survival_curve(g, 1000)

    big, small = curve("D", 268435456), curve("D", 4096)
    rows = [
        ("Corpus B, deleted within three months", 1 - curve("B")[90], "75%"),
        ("Corpus C, alive after 1000 days", curve("C")[1000], "90%"),
        ("Corpus D, 64 MB–256 MB, deleted within two months", 1 - big[60], "75%"),
        ("Corpus D, ≤ 4 KB, deleted within two months", 1 - small[60], "10%"),
    ]
    print("\n=== Statements of the paper (§4.1): share of objects ===")
    for what, value, paper in rows:
        print(f"{what:<52} {100 * value:5.1f}%   (paper: {paper})")


# ============================================================
# Figures
# ============================================================
def _save(fig, out: pathlib.Path, name: str, fmt: str) -> None:
    out.mkdir(parents=True, exist_ok=True)
    path = out / f"{name}.{fmt}"
    fig.savefig(path, dpi=DPI, bbox_inches="tight")
    plt.close(fig)
    print(f"  wrote {path}")


def _shades(color, n: int) -> list:
    """n shades of a colour, from light to full."""
    base = np.array(to_rgb(color))
    return [t * base + (1 - t) * np.ones(3) for t in np.linspace(0.4, 1.0, n)]


def plot_survival(df, out, fmt, max_age: int,
                  name: str = "survival_functions") -> None:
    """Survival function of each corpus (left), and of each of its size
    buckets (one panel per corpus). The panels have different y-ranges."""
    buckets = sorted(df["size_bucket_bytes"].unique())
    labels = bucket_labels(buckets)
    marker = dict(zip(buckets, BUCKET_MARKERS))
    ages = np.arange(max_age + 1)

    fig, axes = plt.subplots(1, 1 + len(CORPUSES),
                             figsize=(4.6 * (1 + len(CORPUSES)), 4.4))
    for c, ax in zip(CORPUSES, axes[1:]):
        g = df[df.corpus_id == c]
        axes[0].plot(ages, survival_curve(g, max_age), color=CORPUS_COLORS[c],
                     linewidth=2.8, label=c)
        shade = dict(zip(buckets, _shades(CORPUS_COLORS[c], len(buckets))))
        for b in sorted(g["size_bucket_bytes"].unique()):
            ax.plot(ages, survival_curve(g[g.size_bucket_bytes == b], max_age),
                    color=shade[b], marker=marker[b], markersize=7,
                    markevery=max(1, max_age // 20))
        ax.set_title(f"Corpus {c}")
        ax.set_xlabel("Object age (days)")

    axes[0].set_title("All corpuses")
    axes[0].set_xlabel("Object age (days)")
    axes[0].set_ylabel("Survival function")
    axes[0].legend(ncol=2, loc="best")
    handles = [Line2D([], [], color="black", marker=marker[b], linestyle="None",
                      markersize=9, label=labels[b]) for b in buckets]
    fig.legend(handles=handles, title="Size bucket", loc="lower center",
               ncol=len(buckets), bbox_to_anchor=(0.5, -0.13),
               columnspacing=1.2, handletextpad=0.2)
    fig.tight_layout()
    _save(fig, out, name, fmt)


def plot_objects_vs_bytes(df, out, fmt, max_age: int) -> None:
    """Share of objects and share of bytes that survive, per corpus."""
    ages = np.arange(max_age + 1)
    fig, axes = plt.subplots(1, 2, figsize=(11, 4.2), sharey=True)
    for ax, by_bytes, title in ((axes[0], False, "Objects"),
                                (axes[1], True, "Bytes")):
        for c in CORPUSES:
            ax.plot(ages, survival_curve(df[df.corpus_id == c], max_age, by_bytes),
                    color=CORPUS_COLORS[c], label=f"Corpus {c}")
        ax.set_title(title)
        ax.set_xlabel("Object age (days)")
    axes[0].set_ylabel("Share still alive")
    axes[1].legend(loc="best")
    fig.tight_layout()
    _save(fig, out, "survival_objects_vs_bytes", fmt)


def plot_hazard(df, out, fmt, max_age: int) -> None:
    """Probability that an object of a given age is deleted, per day and per
    week of age."""
    fig, axes = plt.subplots(1, 2, figsize=(12, 4.4))
    for c in CORPUSES:
        g = df[df.corpus_id == c]
        daily = life_table(g)["hazard"].loc[:max_age]
        weekly = life_table(g.assign(age_weeks=g["age_days"] // 7),
                            age="age_weeks")["hazard"].loc[:max_age // 7]
        for ax, hazard, width in ((axes[0], daily, 1.2), (axes[1], weekly, 2.2)):
            hazard = hazard[hazard > 0]             # log axis
            ax.plot(hazard.index, hazard, color=CORPUS_COLORS[c],
                    linewidth=width, label=f"Corpus {c}")
    axes[0].set_xlabel("Object age (days)")
    axes[0].set_ylabel("Deletion probability per day")
    axes[1].set_xlabel("Object age (weeks)")
    axes[1].set_ylabel("Deletion probability per week")
    for ax in axes:
        ax.set_yscale("log")
    handles, names = axes[1].get_legend_handles_labels()
    fig.legend(handles, names, loc="lower center", ncol=len(CORPUSES),
               bbox_to_anchor=(0.5, 0.98))
    fig.tight_layout()
    _save(fig, out, "hazard_functions", fmt)


def plot_size_distribution(df, out, fmt) -> None:
    """Share of objects, of bytes and of deleted bytes per size bucket."""
    buckets = sorted(df["size_bucket_bytes"].unique())
    labels = bucket_labels(buckets)
    # size is ordered, so the buckets take one hue from light to dark
    color = dict(zip(buckets, plt.cm.Blues(np.linspace(0.15, 0.95, len(buckets)))))
    x = np.arange(len(CORPUSES))

    fig, axes = plt.subplots(1, 3, figsize=(13, 4.4), sharey=True)
    for ax, (title, column) in zip(axes, (("Objects", "arrivals"),
                                          ("Bytes", "weighted_arrivals"),
                                          ("Deleted bytes", "weighted_deaths"))):
        share = size_distribution(df, column).reindex(buckets, fill_value=0.0)
        bottom = np.zeros(len(CORPUSES))
        for b in buckets:
            ax.bar(x, share.loc[b], bottom=bottom, width=0.62, color=color[b],
                   edgecolor="white", linewidth=1.2)
            bottom += share.loc[b].to_numpy()
        ax.set_title(title)
        ax.set_xticks(x)
        ax.set_xticklabels(CORPUSES)
        ax.set_xlabel("Corpus")
        ax.grid(False, axis="x")
    axes[0].set_ylabel("Share (%)")
    axes[0].set_ylim(0, 100)
    handles = [Patch(facecolor=color[b], edgecolor="white", label=labels[b])
               for b in reversed(buckets)]
    fig.legend(handles=handles, title="Size bucket", loc="center left",
               bbox_to_anchor=(1.0, 0.5))
    fig.tight_layout()
    _save(fig, out, "size_distribution", fmt)


# ============================================================
def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--trace", default=str(TRACE),
                    help="the Google object survival trace")
    ap.add_argument("--out", default=str(REPO / "results" / "trace_analysis"),
                    help="directory for the figures")
    ap.add_argument("--format", default="pdf", choices=["pdf", "png"])
    ap.add_argument("--max-age", type=int, default=1000,
                    help="oldest object age shown in the figures, in days")
    args = ap.parse_args()

    df = load_trace(args.trace)
    plt.rcParams.update(STYLE)
    pd.set_option("display.width", 200)
    print_summary(df)
    print_size_distribution(df)
    print_paper_statements(df)

    out = pathlib.Path(args.out)
    print("\n=== Figures ===")
    plot_survival(df, out, args.format, args.max_age)
    plot_objects_vs_bytes(df, out, args.format, args.max_age)
    plot_hazard(df, out, args.format, args.max_age)
    plot_size_distribution(df, out, args.format)


if __name__ == "__main__":
    main()
