"""Generate the figures of the paper from simulation runs.

    python3 experiments/plot.py                       # every figure
    python3 experiments/plot.py -f fig1 fig5          # a subset
    python3 experiments/plot.py --results DIR --format png

Reads   <results>/runs/{main,packing,ratio_change,io_budget}/
Writes  <results>/figures/<name>_(Fig_N).<format>

Figures are numbered to match the paper. Figure 2 and Table 1 are not
experimental and have no script.
"""

from __future__ import annotations

import argparse
import json
import pathlib
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.colors import to_rgba
from matplotlib.ticker import FormatStrFormatter, MaxNLocator

REPO = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "experiments"))

import results as R                      # noqa: E402
import trace_analyzer as TA              # noqa: E402
from results import title_for            # noqa: E402

# ============================================================
# Global style
# ============================================================
DPI = 150

plt.rcParams.update({
    "font.family": "serif",
    "font.serif": ["DejaVu Serif"],
    "figure.figsize": (10, 6),
    "figure.dpi": DPI,
    "font.size": 15,
    "axes.titlesize": 25,
    "axes.titleweight": "bold",
    "axes.labelsize": 25,
    "xtick.labelsize": 20,
    "ytick.labelsize": 20,
    "legend.fontsize": 20,
    "legend.frameon": True,
    "legend.framealpha": 0.9,
    "legend.fancybox": True,
    "lines.linewidth": 2.5,
    "lines.markersize": 7,
    "axes.edgecolor": "black",
    "axes.linewidth": 1.3,
    "axes.grid": True,
    "grid.linestyle": "--",
    "grid.alpha": 0.3,
})

X_LABEL_DAY = "Day"
X_LABEL_THRESHOLD = "GC Threshold (%)"
Y_LABEL_COST_N = "Normalized GC Cost"
Y_LABEL_STORAGE = "Storage Overhead (%)"
Y_LABEL_IO = "IO Overhead (X)"
RATIO_LABEL = "IO-storage-cost-ratio"

THRESHOLD_LABEL = "Threshold-based"
PRACTICAL_LABEL = "Practical Threshold"      # garbage-limiting-threshold, 5-10%
ORACLE_LABEL = "Threshold_Oracle"
NORNS_LABEL = "Norns"

COLOR_PRACTICAL = to_rgba("darkgrey", alpha=0.8)
COLOR_ORACLE = to_rgba("darkorange", alpha=0.8)
COLOR_NORNS = to_rgba("darkgreen", alpha=0.8)
# darker shade = the storage share of a cost bar
COLOR_PRACTICAL_ST = to_rgba("#7f7f7f", alpha=0.8)
COLOR_ORACLE_ST = to_rgba(COLOR_ORACLE, alpha=1)
COLOR_NORNS_ST = to_rgba(COLOR_NORNS, alpha=1)

CORPUS_COLORS = ["#1F77B4", "#D62728", "#9467BD", "goldenrod", "#17BECF"]

# Garbage-limiting thresholds used in production-like deployments (%).
PRACTICAL_MIN, PRACTICAL_MAX = 5, 10

RESULTS = REPO / "results"
FORMAT = "pdf"
GOOGLE_TRACE = REPO / "data" / "google" / "object_deletion_events.csv"


def _save(fig, name: str) -> None:
    out = RESULTS / "figures"
    out.mkdir(parents=True, exist_ok=True)
    path = out / f"{name}.{FORMAT}"
    fig.savefig(path, dpi=DPI, bbox_inches="tight")
    plt.close(fig)
    print(f"  wrote {path}")


_cache: dict = {}


def _runs(world: str) -> R.RunData:
    if world not in _cache:
        _cache[world] = R.load_runs(RESULTS / "runs" / world)
    return _cache[world]


def _two_line(corpus: str) -> str:
    return title_for(corpus).replace(" Corpus ", "\nCorpus ")


def _practical_keys(thr_keys):
    return [t for t in thr_keys if PRACTICAL_MIN <= float(t) <= PRACTICAL_MAX]


# ============================================================
# Figure 1: GC cost at ratio 10, all corpuses
# ============================================================
def fig1() -> None:
    D = _runs("main")
    ratio = 10
    rlab = f"cost_for_{ratio}"
    corpuses = [c for c in D.both() if ratio in D.norns[c]]

    fig, ax = plt.subplots(figsize=(2.5 * len(corpuses), 4.5))
    bar_width, top = 0.22, 0.0
    for i, corpus in enumerate(corpuses):
        thr, norns = D.thr[corpus], D.norns[corpus]
        day = R.last_common_day(thr, norns)
        keys = sorted(thr)
        costs = np.array([thr[t].at[day, rlab] for t in keys], float)
        oracle = float(np.nanmin(costs))
        prac = np.array([thr[t].at[day, rlab] for t in _practical_keys(keys)],
                        float)
        # garbage-limiting thresholds: mean, with error bars from the
        # cheapest to the most expensive of them
        p_mean = float(np.nanmean(prac)) / oracle if len(prac) else np.nan
        p_lo = float(np.nanmin(prac)) / oracle if len(prac) else p_mean
        p_hi = float(np.nanmax(prac)) / oracle if len(prac) else p_mean
        p_err = [[p_mean - p_lo], [p_hi - p_mean]]
        n = float(norns[ratio].at[day, rlab]) / oracle
        top = max(top, np.nanmax([p_hi, 1.0, n]))

        ax.bar(i - bar_width, p_mean, width=bar_width, color=COLOR_PRACTICAL,
               label=PRACTICAL_LABEL if i == 0 else None)
        ax.errorbar(i - bar_width, p_mean, yerr=p_err, fmt="none",
                    ecolor="black", elinewidth=2.0, capsize=5)
        ax.bar(i, 1.0, width=bar_width, color=COLOR_ORACLE,
               label=ORACLE_LABEL if i == 0 else None)
        ax.bar(i + bar_width, n, width=bar_width, color=COLOR_NORNS,
               label=NORNS_LABEL if i == 0 else None)

    ax.set_xticks(np.arange(len(corpuses)))
    ax.set_xticklabels([_two_line(c) for c in corpuses])
    ax.set_ylabel("Normalized GC cost \n (lower is better)")
    ax.set_ylim(0, top / 0.72)          # room for the legend above the bars
    ax.legend(loc="upper center", fontsize=17, ncol=3, columnspacing=1.0,
              handlelength=1.5, handletextpad=0.5)
    ax.grid(True, axis="y", alpha=0.3)
    fig.tight_layout()
    _save(fig, "gc_cost_overview_(Fig_1)")


# ============================================================
# Figure 3: optimal threshold vs ratio (top) and over time (bottom)
# ============================================================
HEATMAP_CMAP = "YlOrBr"
HEATMAP_VMAX = 20.0          # % cost increase at which the colour saturates
HEATMAP_MAX_THRESHOLD = 60   # thresholds above this are not shown (top row)


def _regret(cost):
    """% cost increase over the best row, per column; clipped for display."""
    opt = np.argmin(cost, axis=0)
    best = cost[opt, np.arange(cost.shape[1])]
    denom = np.where(best == 0.0, np.nan, best)
    raw = (cost - denom) / denom * 100.0
    finite = raw[np.isfinite(raw)]
    peak = float(finite.max()) if finite.size else 0.0
    shown = np.clip(np.nan_to_num(raw, nan=0.0, posinf=HEATMAP_VMAX), 0.0,
                    HEATMAP_VMAX)
    return opt, shown, peak


def _heatmap_colorbar(fig, im, clipped):
    fig.subplots_adjust(right=0.90, wspace=0.05)
    cbar = fig.colorbar(im, cax=fig.add_axes([0.91, 0.20, 0.02, 0.60]))
    cbar.set_label("Cost increase vs opt. threshold (%)", fontsize=22.5)
    cbar.ax.tick_params(labelsize=20)
    if clipped:
        ticks = cbar.get_ticks()
        labels = [f"{t:.0f}" for t in ticks]
        labels[-1] = f">{HEATMAP_VMAX:.0f}"
        cbar.set_ticks(ticks)
        cbar.set_ticklabels(labels)


def _threshold_ticks(ax, thresholds, labelled):
    n = len(thresholds)
    idxs = np.linspace(0, n - 1, 8, dtype=int) if n > 8 else np.arange(n)
    ax.set_yticks(idxs)
    ax.set_yticklabels([f"{thresholds[i]:g}" for i in idxs] if labelled else [])


def _fig3_ratio(D, corpuses):
    ratios = np.arange(5, 16, 1)
    fig, axes = plt.subplots(1, len(corpuses), figsize=(6 * len(corpuses), 6),
                             squeeze=False)
    im, peak_all = None, 0.0
    for k, corpus in enumerate(corpuses):
        ax, thr = axes[0, k], D.thr[corpus]
        day = R.last_common_day(thr)
        thresholds = np.array([t for t in sorted(thr)
                               if t <= HEATMAP_MAX_THRESHOLD])
        cost = np.array([[r * thr[t].at[day, "rewritten_size"]
                          + thr[t].at[day, "obsolete_cost_so_far"]
                          for r in ratios] for t in thresholds], float)
        opt, shown, peak = _regret(cost)
        peak_all = max(peak_all, peak)

        im = ax.imshow(shown, aspect="auto", origin="lower", cmap=HEATMAP_CMAP,
                       vmin=0.0, vmax=HEATMAP_VMAX,
                       extent=[ratios[0] - 0.5, ratios[-1] + 0.5,
                               -0.5, len(thresholds) - 0.5])
        ax.plot(ratios, opt, color="black", linewidth=2.0, alpha=0.9)
        ax.plot(ratios, opt, color="white", linewidth=1.0,
                label="Optimal threshold")
        ax.set_xlim(ratios[0], ratios[-1])
        ax.set_xticks(ratios)
        ax.set_xticklabels([f"{v:g}" for v in ratios])
        ax.tick_params(axis="x", labelsize=15)
        ax.set_ylim(-0.5, len(thresholds) - 0.5)
        ax.set_title(title_for(corpus), pad=10)
        ax.set_xlabel(RATIO_LABEL)
        _threshold_ticks(ax, thresholds, labelled=(k == 0))
        if k == 0:
            ax.set_ylabel(X_LABEL_THRESHOLD)
        for t in ax.legend(loc="upper right", frameon=False).get_texts():
            t.set_color("white")
    _heatmap_colorbar(fig, im, peak_all > HEATMAP_VMAX)
    _save(fig, "optimal_threshold_vs_ratio_(Fig_3_top)")


def _fig3_time(D, corpuses, ratio=10):
    fig, axes = plt.subplots(1, len(corpuses), figsize=(6 * len(corpuses), 6),
                             squeeze=False)
    im, peak_all = None, 0.0
    for k, corpus in enumerate(corpuses):
        ax, thr = axes[0, k], D.thr[corpus]
        thresholds = sorted(thr)
        days = np.arange(R.last_common_day(thr) + 1)
        # cumulative cost of each threshold up to each day; the optimum is
        # re-derived for every prefix of the run
        cost = np.vstack([thr[t][f"cost_for_{ratio}"].reindex(days).ffill()
                          .fillna(0.0).to_numpy() for t in thresholds])
        opt, shown, peak = _regret(cost)
        peak_all = max(peak_all, peak)

        im = ax.imshow(shown, aspect="auto", origin="lower", cmap=HEATMAP_CMAP,
                       vmin=0.0, vmax=HEATMAP_VMAX,
                       extent=[days[0], days[-1] + 1,
                               -0.5, len(thresholds) - 0.5])
        ax.plot(days, opt, color="black", linewidth=2.0, alpha=0.9)
        ax.plot(days, opt, color="white", linewidth=1.0, alpha=0.95,
                label="Optimal threshold")
        ax.set_title(title_for(corpus), fontsize=27, fontweight="bold")
        ax.set_xlabel(X_LABEL_DAY)
        if k == 0:
            ax.set_ylabel(X_LABEL_THRESHOLD)
            _threshold_ticks(ax, thresholds, labelled=True)
        else:
            ax.set_yticks([])
        for t in ax.legend(loc="upper right", frameon=False).get_texts():
            t.set_color("white")
    _heatmap_colorbar(fig, im, peak_all > HEATMAP_VMAX)
    _save(fig, "optimal_threshold_over_time_(Fig_3_bottom)")


def fig3() -> None:
    D = _runs("main")
    corpuses = [c for c in D.corpuses if c in D.thr and c in R.GOOGLE_CORPUSES]
    _fig3_ratio(D, corpuses)
    _fig3_time(D, corpuses)


# ============================================================
# Figure 4: survival functions (from the trace; no simulation)
# ============================================================
def fig4(horizon: int = 1000) -> None:
    """Drawn by the trace analyzer, from the trace alone."""
    with plt.rc_context(TA.STYLE):
        TA.plot_survival(TA.load_trace(GOOGLE_TRACE), RESULTS / "figures",
                         FORMAT, horizon, name="survival_functions_(Fig_4)")


# ============================================================
# Figure 5: IO overhead vs storage overhead
# ============================================================
def fig5(oracle_pad: int = 2) -> None:
    D = _runs("main")
    corpuses = D.both()
    fig, axes = plt.subplots(1, len(corpuses), figsize=(6 * len(corpuses), 4.5),
                             constrained_layout=True, squeeze=False)
    axes = axes[0]
    norns_color = to_rgba(COLOR_NORNS, alpha=0.85)

    for i, corpus in enumerate(corpuses):
        ax, thr, norns = axes[i], D.thr[corpus], D.norns[corpus]
        day = R.last_common_day(thr, norns)
        tk, nk = sorted(thr), sorted(norns)
        s_thr = [thr[t].at[day, "storage_overhead"] * 100 for t in tk]
        io_thr = [thr[t].at[day, "IO_overhead"] for t in tk]
        s_n = [norns[r].at[day, "storage_overhead"] * 100 for r in nk]
        io_n = [norns[r].at[day, "IO_overhead"] for r in nk]

        # THRESHOLD-ORACLE for each ratio; zoom on the sweep around them
        oracles = sorted({tk.index(R.oracle_threshold(thr, r, day))
                          for r in R.COST_RATIOS})
        sel = list(range(max(0, oracles[0] - oracle_pad),
                         min(len(tk) - 1, oracles[-1] + oracle_pad) + 1))

        l1, = ax.plot([s_thr[j] for j in sel], [io_thr[j] for j in sel],
                      marker="o", markersize=10, linewidth=3.5, color="black",
                      label=THRESHOLD_LABEL)
        l2, = ax.plot(s_n, io_n, marker="s", markersize=10, linestyle="--",
                      linewidth=3.5, color=norns_color, label=NORNS_LABEL)
        for j in oracles:
            ax.plot(s_thr[j], io_thr[j], marker="*", markersize=22,
                    color=COLOR_ORACLE, markeredgecolor="black",
                    markeredgewidth=0.8, linestyle="None", zorder=5)
            ax.annotate(f"{tk[j]:g}", (s_thr[j], io_thr[j]),
                        textcoords="offset points", xytext=(0, 14),
                        ha="center", va="bottom", fontsize=16,
                        fontweight="bold", color="#CC5500", zorder=6)
        for j in (sel[0], sel[-1]):
            if j not in oracles:
                ax.annotate(f"{tk[j]:g}", (s_thr[j], io_thr[j]),
                            textcoords="offset points", xytext=(0, 14),
                            ha="center", va="bottom", fontsize=16,
                            fontweight="bold", color="black")
        for j, r in enumerate(nk):
            ax.annotate(f"{r:g}", (s_n[j], io_n[j]), textcoords="offset points",
                        xytext=(0, -22), ha="center", va="top", fontsize=16,
                        fontweight="bold", color=norns_color)

        ax.set_xlim(0, max([s_thr[j] for j in sel] + s_n) * 1.10)
        ax.set_ylim(0, max([io_thr[j] for j in sel] + io_n) * 1.20)
        ax.set_title(title_for(corpus), pad=10)
        ax.set_xlabel(Y_LABEL_STORAGE)
        ax.set_ylabel(Y_LABEL_IO if i == 0 else "")
        ax.tick_params(axis="both", which="both", width=1.3, length=6,
                       direction="in", top=False, right=False)
        ax.grid(True, alpha=0.35)
        if i == 0:
            star, = ax.plot([], [], marker="*", linestyle="None", markersize=16,
                            color=COLOR_ORACLE, markeredgecolor="black",
                            markeredgewidth=0.8, label=ORACLE_LABEL)
            ax.legend(handles=[l1, l2, star], loc="lower left",
                      bbox_to_anchor=(0.02, 0.02))
    _save(fig, "io_vs_storage_tradeoff_(Fig_5)")


# ============================================================
# Figures 6 and 9: GC cost per corpus and ratio
# ============================================================
def _cost_bars(D: R.RunData, name: str) -> None:
    corpuses = D.both()
    if not corpuses:
        raise SystemExit("no corpus has both a threshold sweep and Norns runs")
    fig, axes = plt.subplots(1, len(corpuses), figsize=(6 * len(corpuses), 6),
                             sharey=True, squeeze=False)
    axes = axes[0]
    bar_width, ymax, rows = 0.8, 0.0, []

    for i, corpus in enumerate(corpuses):
        ax, thr, norns = axes[i], D.thr[corpus], D.norns[corpus]
        day = R.last_common_day(thr, norns)
        keys = sorted(thr)
        prac_keys = _practical_keys(keys)
        ratios = [r for r in R.COST_RATIOS if r in norns]

        best, oracle, oracle_st, nr, nr_st, pm, plo, phi, pst = ([] for _ in range(9))
        for r in ratios:
            rlab = f"cost_for_{r}"
            t = R.oracle_threshold(thr, r, day)
            best.append(t)
            oracle.append(float(thr[t].at[day, rlab]))
            oracle_st.append(float(thr[t].at[day, "obsolete_cost_so_far"]))
            nr.append(float(norns[r].at[day, rlab]))
            nr_st.append(float(norns[r].at[day, "obsolete_cost_so_far"]))
            pc = np.array([thr[k].at[day, rlab] for k in prac_keys], float)
            psc = np.array([thr[k].at[day, "obsolete_cost_so_far"]
                            for k in prac_keys], float)
            pm.append(np.nanmean(pc) if len(pc) else np.nan)
            plo.append(np.nanmin(pc) if len(pc) else np.nan)
            phi.append(np.nanmax(pc) if len(pc) else np.nan)
            pst.append(np.nanmean(psc) if len(psc) else np.nan)
            rows.append(dict(corpus=title_for(corpus), ratio=r, oracle_tau=t,
                             norns_vs_oracle_pct=(1 - nr[-1] / oracle[-1]) * 100,
                             norns_vs_practical_pct=(1 - nr[-1] / pm[-1]) * 100))

        oracle = np.array(oracle)
        norns_bar = np.array(nr) / oracle
        # garbage-limiting thresholds: mean, with error bars from the
        # cheapest to the most expensive of them
        prac_bar = np.array(pm) / oracle
        prac_top = np.array(phi) / oracle
        prac_err = np.vstack([prac_bar - np.array(plo) / oracle,
                              prac_top - prac_bar])
        x = np.arange(len(ratios)) * 3.0

        ax.bar(x - bar_width, prac_bar, width=bar_width, label=PRACTICAL_LABEL,
               color=COLOR_PRACTICAL, yerr=prac_err, capsize=5, ecolor="black")
        ax.bar(x - bar_width, np.array(pst) / oracle, width=bar_width,
               color=COLOR_PRACTICAL_ST)
        ax.bar(x, np.ones(len(x)), width=bar_width, label=ORACLE_LABEL,
               color=COLOR_ORACLE)
        ax.bar(x, np.array(oracle_st) / oracle, width=bar_width,
               color=COLOR_ORACLE_ST)
        ax.bar(x + bar_width, norns_bar, width=bar_width, label=NORNS_LABEL,
               color=COLOR_NORNS)
        ax.bar(x + bar_width, np.array(nr_st) / oracle, width=bar_width,
               color=COLOR_NORNS_ST)
        for j, t in enumerate(best):      # the oracle's threshold, above its bar
            ax.text(x[j], 1.02, f"{t:g}", ha="center", va="bottom",
                    fontsize=20, fontweight="bold", color="#CC5500")
        for xpos in x[:-1]:
            ax.axvline(x=xpos + 1.5 * bar_width, color="gray", linestyle="--",
                       linewidth=1)

        vs_prac = float(np.nanmean((prac_bar - norns_bar) / prac_bar) * 100)
        vs_oracle = float(np.nanmean(1.0 - norns_bar) * 100)
        ax.text(0.5, 0.90, f"Avg. improv. vs Practical: {vs_prac:.1f}%",
                fontsize=17, color="#333333", fontweight="bold", ha="center",
                transform=ax.transAxes)
        ax.text(0.5, 0.82, f"Avg. improv. vs Oracle: {vs_oracle:.1f}%",
                fontsize=17, color="#CC5500", fontweight="bold", ha="center",
                transform=ax.transAxes)

        ax.set_title(title_for(corpus), pad=10)
        ax.set_xlabel(RATIO_LABEL)
        ax.set_xticks(x)
        ax.set_xticklabels([f"{r:g}" for r in ratios])
        if i == 0:
            ax.set_ylabel(Y_LABEL_COST_N)
        else:
            ax.tick_params(labelleft=False)
        ax.tick_params(axis="both", width=1.3, length=6, direction="in")
        for side in ax.spines.values():
            side.set_linewidth(1.6)
        ymax = max(ymax, float(np.nanmax(np.concatenate(
            [prac_top, np.ones(len(x)), norns_bar]))))

    for ax in axes:
        ax.set_ylim(0, ymax / (1.0 - 0.28))     # top band holds the text
    h, l = axes[0].get_legend_handles_labels()
    fig.legend(h, l, loc="upper center", ncol=3, fontsize=22)
    fig.tight_layout(rect=[0, 0, 1, 0.88])
    fig.subplots_adjust(wspace=0.05)
    _save(fig, name)

    table = pd.DataFrame(rows)
    print("  Norns cost reduction (%), positive = Norns is cheaper:")
    print(table.round(1).to_string(index=False).replace("\n", "\n  "))


def fig6() -> None:
    _cost_bars(_runs("main"), "gc_cost_(Fig_6)")


def fig9() -> None:
    _cost_bars(_runs("packing"), "gc_cost_lifetime_aware_packing_(Fig_9)")


# ============================================================
# Figure 7: garbage % of containers at the time of their GC
# ============================================================
def _kde(x, grid, bw):
    """Gaussian KDE with one fixed bandwidth, so peaks are comparable."""
    diff = (grid[:, None] - np.asarray(x, float)[None, :]) / bw
    return np.exp(-0.5 * diff * diff).sum(axis=1) / (np.sqrt(2 * np.pi) * bw * len(x))


def fig7(ratio: int = 10, bw: float = 1.5) -> None:
    D = _runs("main")
    corpuses = [c for c in D.both() if ratio in D.norns[c]]
    oracle = {c: R.oracle_threshold(D.thr[c], ratio,
                                    R.last_common_day(D.thr[c], D.norns[c]))
              for c in corpuses}
    samples = R.load_collections(
        D, [(c, "norns", ratio) for c in corpuses]
        + [(c, "threshold", oracle[c]) for c in corpuses])
    if not samples:
        raise SystemExit("no collections.parquet found for the selected runs")

    grid = np.linspace(0.0, 100.0, 400)
    color = {c: CORPUS_COLORS[i % len(CORPUS_COLORS)]
             for i, c in enumerate(corpuses)}
    label = {c: title_for(c).replace("Google ", "") for c in corpuses}

    fig, (ax_n, ax_o) = plt.subplots(1, 2, figsize=(12, 6), sharex=True,
                                     sharey=True)
    peak = 0.0
    print("  median garbage % at GC:")
    for c in corpuses:
        vn = samples.get((c, "norns", ratio))
        vo = samples.get((c, "threshold", oracle[c]))
        if vn is not None and len(vn):
            dens = _kde(vn, grid, bw)
            peak = max(peak, dens.max())
            ax_n.plot(grid, dens, color=color[c], label=label[c])
        if vo is not None and len(vo):
            dens = _kde(vo, grid, bw)
            peak = max(peak, dens.max())
            ax_o.plot(grid, dens, color=color[c],
                      label=f"{label[c]} - {oracle[c]:g}%")
        med = lambda v: f"{np.median(v):.1f}" if v is not None and len(v) else "--"
        print(f"    {label[c]:<10} norns {med(vn):>6}   oracle {med(vo):>6}")

    for ax in (ax_n, ax_o):
        ax.yaxis.set_major_locator(MaxNLocator(nbins=5))
        ax.yaxis.set_major_formatter(FormatStrFormatter("%.2f"))
        ax.set_xlim(0, 100)
        ax.set_ylim(0, 1.08 * peak)
        ax.set_xlabel("Garbage % at GC", fontsize=22)
        ax.tick_params(axis="both", labelsize=18)
        ax.legend(loc="upper right", fontsize=21)
    ax_n.set_title(NORNS_LABEL)
    ax_o.set_title(ORACLE_LABEL)
    ax_n.set_ylabel("Density of GC events", fontsize=24)
    fig.subplots_adjust(left=0.06, right=0.98, top=0.90, bottom=0.10, wspace=0.15)
    _save(fig, "garbage_at_gc_(Fig_7)")


# ============================================================
# Figure 8: the IO-storage-cost-ratio changes mid-run
# ============================================================
def fig8() -> None:
    runs, schedule, days_cfg = {}, None, None
    for d, cfg in R.iter_runs(RESULTS / "runs" / "ratio_change"):
        corpus = R.corpus_label(cfg["corpus_id"])
        is_norns = cfg["gc_policy"] == R.NORNS_POLICY
        if is_norns:
            schedule = cfg["ratio_schedule"]
            pre_ratio = cfg["gc_params"]["ratio"]
            days_cfg = cfg["days"]
        runs[(corpus, NORNS_LABEL if is_norns else ORACLE_LABEL)] = (
            pd.read_csv(d / "daily.csv").sort_values("epoch").set_index("epoch"))
    if not schedule:
        raise SystemExit("no Norns run with a ratio schedule under ratio_change/")
    change_day, post_ratio = int(schedule[0][0]), float(schedule[0][1])

    for x in runs.values():
        # cost is piecewise: IO is priced at the ratio in force on that day
        rho = np.where(x.index.to_numpy() < change_day, pre_ratio, post_ratio)
        cost = x.garbage_bytes.cumsum() + (rho * x.rewritten_bytes).cumsum()
        x["cost_norm"] = cost / x.live_bytes.cumsum().replace(0, np.nan)
        x["storage_overhead"] = (x.garbage_bytes
                                 / x.live_bytes.replace(0, np.nan) * 100)
        new = x.new_bytes.cumsum()
        x["IO_overhead"] = ((new + x.rewritten_bytes.cumsum())
                            / new.replace(0, np.nan))

    corpuses = [c for c in R.CORPUSES.values() if (c, NORNS_LABEL) in runs]
    fig, axes = plt.subplots(3, len(corpuses), figsize=(6 * len(corpuses), 12),
                             sharex="col", sharey="row", squeeze=False,
                             constrained_layout=True)
    arms = ((ORACLE_LABEL, COLOR_ORACLE, "^"), (NORNS_LABEL, COLOR_NORNS, "s"))
    for j, corpus in enumerate(corpuses):
        for row, col in enumerate(("cost_norm", "storage_overhead",
                                   "IO_overhead")):
            ax = axes[row, j]
            for arm, color, mk in arms:
                x = runs.get((corpus, arm))
                if x is None:
                    continue
                days = x.index.to_numpy()
                ax.plot(days, x[col].to_numpy(float), color=color,
                        linewidth=2.6, marker=mk, markersize=7,
                        markeredgewidth=0.8,
                        markevery=max(1, len(days) // 20),
                        label=arm if (j == 0 and row == 0) else None)
            ax.axvline(change_day, color="0.35", lw=1.6, ls="--",
                       label=(f"ρ: {pre_ratio:g} → {post_ratio:g}"
                              if (j == 0 and row == 0) else None))
            ax.grid(alpha=0.3)
        axes[0, j].set_title(title_for(corpus))
        axes[2, j].set_xlabel(X_LABEL_DAY)
        axes[0, j].annotate(rf"$\rho$: {pre_ratio:g}$\to${post_ratio:g}",
                            xy=(change_day, 1.0),
                            xycoords=("data", "axes fraction"), xytext=(4, -4),
                            textcoords="offset points", fontsize=17,
                            color="0.25", ha="left", va="top")
    axes[0, 0].set_ylabel("GC cost per\nlive byte-day", fontsize=22)
    axes[1, 0].set_ylabel(Y_LABEL_STORAGE, fontsize=22)
    axes[2, 0].set_ylabel(Y_LABEL_IO, fontsize=22)

    # The callouts are placed in data coordinates of the paper-scale run
    # (1000 days, shock at day 500, Corpus A); skip them at any other scale.
    if days_cfg == 1000 and change_day == 500 and corpuses and corpuses[0] == "A":
        arrow = dict(arrowstyle="->", lw=1.2, color="0.25", shrinkA=2, shrinkB=4)
        kw = dict(textcoords="axes fraction", fontsize=17, color="0.25",
                  ha="left", va="bottom", linespacing=1.35)
        axes[0, 0].annotate("Norns' cost always \n stays below the \n oracle",
                            xy=(change_day + 10, 0.20), xytext=(0.52, 0.05),
                            arrowprops=arrow, **kw)
        axes[1, 0].annotate("Norns holds more\ngarbage once IO \nturns expensive",
                            xy=(change_day + 45, 13.2), xytext=(0.52, 0.10),
                            arrowprops=dict(arrow, connectionstyle="arc3,rad=-0.18"),
                            **kw)
        axes[2, 0].annotate("Norns' IO levels \n off while the \n oracle's keeps"
                            " \n climbing",
                            xy=(change_day + 220, 3.52), xytext=(0.52, 0.14),
                            arrowprops=arrow, **kw)

    h, l = axes[0, 0].get_legend_handles_labels()
    fig.legend(h, l, loc="upper center", ncol=3, bbox_to_anchor=(0.5, 1.07))
    _save(fig, "ratio_change_(Fig_8)")


# ============================================================
# Figure 10: GC cost under a fixed and a weekly-varying IO budget
# ============================================================
def fig10(ratio: int = 10) -> None:
    rows = []
    root = RESULTS / "runs" / "io_budget"
    if not root.is_dir():
        raise SystemExit(f"{root} is not a directory -- run the experiment first")
    for world in sorted(p for p in root.iterdir() if p.is_dir()):
        for d, cfg in R.iter_runs(world):
            m = R.cumulative_metrics(pd.read_csv(d / "daily.csv"))
            last = int(m.index.max())
            storage = float(m.at[last, "obsolete_cost_so_far"])
            io = ratio * float(m.at[last, "rewritten_size"])
            cid = str(cfg["corpus_id"])
            rows.append(dict(
                corpus=R.corpus_label(cid),
                amp=float(cfg["io_budget_amp"]),
                arm=(ORACLE_LABEL if cfg["gc_policy"] == R.THRESHOLD_POLICY
                     else NORNS_LABEL),
                storage=storage, cost=storage + io))
    t = pd.DataFrame(rows)
    if t.empty:
        raise SystemExit(f"no completed runs under {root}/")

    amps = sorted(t.amp.unique())
    shapes = [(a, "Fixed IO budget" if a == 0 else "Weekly-varying IO budget")
              for a in amps]
    order = [c for c in R.CORPUSES.values() if c in set(t.corpus)]
    short = lambda c: (title_for(c).split("Corpus")[-1].strip()
                       if "Corpus" in title_for(c) else title_for(c))

    fig, axes = plt.subplots(1, len(shapes), figsize=(5.0 * len(shapes) + 1.0, 6.0),
                             sharey=True, squeeze=False)
    axes = axes[0]
    bar_width, ymax = 0.8, 1.0
    print("  Norns vs Threshold_Oracle (negative = Norns is cheaper):")
    for i, (ax, (amp, shape_label)) in enumerate(zip(axes, shapes)):
        g = t[t.amp == amp]
        present = [c for c in order
                   if {ORACLE_LABEL, NORNS_LABEL} <= set(g[g.corpus == c].arm)]
        pick = lambda c, arm: g[(g.corpus == c) & (g.arm == arm)].iloc[0]
        o = np.array([pick(c, ORACLE_LABEL).cost for c in present])
        o_st = np.array([pick(c, ORACLE_LABEL).storage for c in present])
        n = np.array([pick(c, NORNS_LABEL).cost for c in present])
        n_st = np.array([pick(c, NORNS_LABEL).storage for c in present])

        x = np.arange(len(present)) * 2.5
        ax.bar(x - bar_width / 2, o / o, width=bar_width, label=ORACLE_LABEL,
               color=COLOR_ORACLE)
        ax.bar(x - bar_width / 2, o_st / o, width=bar_width,
               color=COLOR_ORACLE_ST)
        ax.bar(x + bar_width / 2, n / o, width=bar_width, label=NORNS_LABEL,
               color=COLOR_NORNS)
        ax.bar(x + bar_width / 2, n_st / o, width=bar_width,
               color=COLOR_NORNS_ST)
        ax.axhline(1.0, color="gray", linestyle=":", linewidth=1.2, zorder=0)
        for j, c in enumerate(present):
            change = (n[j] / o[j] - 1.0) * 100
            ax.text(x[j], 0.90, f"{change:+.1f}%",
                    transform=ax.get_xaxis_transform(), ha="center", va="top",
                    fontsize=15, fontweight="bold", color="black")
            print(f"    {shape_label:<26} {title_for(c):<16} {change:+.1f}%")
        for xpos in x[:-1]:
            ax.axvline(x=xpos + 1.25, color="gray", linestyle="--", linewidth=1)

        ax.set_title(shape_label, pad=10, fontsize=20)
        ax.set_box_aspect(1)
        if i == 0:
            ax.set_ylabel(Y_LABEL_COST_N)
        ax.set_xticks(x)
        ax.set_xticklabels([short(c) for c in present])
        ax.tick_params(axis="x", labelsize=24)
        ax.tick_params(axis="both", width=1.3, length=6, direction="in")
        for side in ax.spines.values():
            side.set_linewidth(1.6)
        ymax = max(ymax, float(np.nanmax(n / o)))

    for ax in axes:
        ax.set_ylim(0, ymax / (1.0 - 0.28))
    h, l = axes[0].get_legend_handles_labels()
    fig.legend(h, l, loc="upper center", ncol=2, fontsize=20,
               bbox_to_anchor=(0.5, 1.02))
    fig.subplots_adjust(left=0.12, right=0.98, top=0.82, bottom=0.12, wspace=0.0)
    _save(fig, "gc_cost_io_budget_(Fig_10)")


# --------------------------------------------------------------------------- #

FIGURES = {
    "fig1": fig1, "fig3": fig3, "fig4": fig4, "fig5": fig5, "fig6": fig6,
    "fig7": fig7, "fig8": fig8, "fig9": fig9, "fig10": fig10,
}


def main() -> None:
    global RESULTS, FORMAT
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("-f", "--figures", nargs="+", default=list(FIGURES),
                    choices=list(FIGURES), metavar="FIG",
                    help=f"figures to draw (default: all of {' '.join(FIGURES)})")
    ap.add_argument("--results", default=str(RESULTS),
                    help="results directory holding runs/ (default: results)")
    ap.add_argument("--format", default=FORMAT, choices=["pdf", "png"])
    args = ap.parse_args()
    RESULTS, FORMAT = pathlib.Path(args.results), args.format

    for name in args.figures:
        print(f"=== {name}")
        FIGURES[name]()


if __name__ == "__main__":
    main()
