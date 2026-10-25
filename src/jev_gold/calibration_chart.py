"""Plot reliability and directional accuracy from saved weekly scoring rows."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from .weekly_eval import CLASSES, hit_rates, scored_rows, wilson

NAMES = {"up": "Up", "down": "Down", "flat": "Flat"}
COLORS = {"up": "#08776D", "down": "#BD5129", "flat": "#5D6E89"}
EDGES = [0.0, 0.2, 0.4, 0.6, 0.8, 1.01]
MIN_N = 10  # 少于这个数不画点，避免两三个样本撑出一个假趋势


def bucket_series(rows: list[dict[str, Any]], cls: str) -> list[tuple[float, int, float, float, float]]:
    """按 Jev 自报的 P(cls) 分桶。

    返回 [(平均报的概率, n, 实际频率, Wilson 下界, Wilson 上界), ...]，样本不足的桶丢掉。
    """
    rows = [r for r in scored_rows(rows, "5d") if r.get("probs_5d")]
    out = []
    for lo_edge, hi_edge in zip(EDGES, EDGES[1:]):
        sel = [r for r in rows if lo_edge <= r["probs_5d"].get(cls, -1.0) < hi_edge]
        if len(sel) < MIN_N:
            continue
        avg = sum(r["probs_5d"][cls] for r in sel) / len(sel)
        hits = sum(1 for r in sel if r["label_5d"] == cls)
        ci = wilson(hits, len(sel))
        out.append((avg, len(sel), hits / len(sel), ci[0], ci[1]))
    return out


def base_rate(rows: list[dict[str, Any]], cls: str, horizon: str) -> float:
    labels = [r[f"label_{horizon}"] for r in rows if r.get(f"label_{horizon}")]
    return sum(1 for x in labels if x == cls) / len(labels)


def main() -> int:
    parser = argparse.ArgumentParser(description="Plot five-session calibration and directional accuracy")
    parser.add_argument("--report", default="docs/study/weekly_eval.json")
    parser.add_argument("--out", default="docs/calibration_chart.png")
    args = parser.parse_args()

    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.ticker import PercentFormatter

    rows = json.loads(Path(args.report).read_text())
    five = scored_rows(rows, "5d")
    if not five:
        parser.error("No labeled five-session predictions to plot.")
    model = rows[0].get("run", {}).get("judge", "jev" if args.report == "docs/study/weekly_eval.json" else "Model")
    model = "Jev" if model == "jev" else model
    fig = plt.figure(figsize=(12, 7.6))
    grid = fig.add_gridspec(2, 6, left=0.09, right=0.97, top=0.84, bottom=0.095,
                            wspace=0.85, hspace=0.63)
    fig.text(0.035, 0.945, f"Weekly GLD forecasts   /   {model}", size=17, weight="bold", color="#182941")
    fig.text(0.035, 0.9, f"Five-session calibration   •   {len(five)} labeled forecasts   •   "
             "Diagonal = perfect calibration   •   Dotted line = class frequency", color="#526079", size=10)

    for i, cls in enumerate(CLASSES):
        ax = fig.add_subplot(grid[0, i * 2:i * 2 + 2])
        color = COLORS[cls]
        series = bucket_series(five, cls)
        ax.plot([0, 1], [0, 1], ls="--", lw=1, color="#94A0B2")
        br = base_rate(five, cls, "5d")
        ax.axhline(br, color=color, ls=":", lw=1.2)
        ax.set_title(f"{NAMES[cls]}   /   {br:.1%} of outcomes", color=color, loc="left", size=11, weight="bold")
        if series:
            xs, ns, ys, lower, upper = zip(*series)
            err = [[y - lo for y, lo in zip(ys, lower)], [hi - y for y, hi in zip(ys, upper)]]
            ax.errorbar(xs, ys, yerr=err, color=color, lw=1.7, marker="o", ms=5, capsize=3, elinewidth=1)
            for x, n, hi in zip(xs, ns, upper):
                ax.annotate(f"n={n}", (x, hi), xytext=(0, 6), textcoords="offset points",
                            ha="center", fontsize=8, color=color,
                            bbox={"facecolor": "white", "edgecolor": "none", "pad": 0.5})
        for axis in (ax.xaxis, ax.yaxis):
            axis.set_major_formatter(PercentFormatter(1, decimals=0))
        ax.set_xlim(0, 1)
        ax.set_ylim(0, 1)
        ax.set_xlabel("Mean forecast probability", fontsize=9)
        if i == 0:
            ax.set_ylabel("Observed frequency", fontsize=9)

    bottom = grid[1, :].subgridspec(1, 2, wspace=0.32)
    labels = [model, "Always up", "Always flat", "Always down", "5d momentum", "20d momentum"]
    for i, horizon in enumerate(("1d", "5d")):
        ax = fig.add_subplot(bottom[0, i])
        rates = hit_rates(rows, horizon)
        ax.set_title(f"{horizon} directional accuracy", loc="left", size=11, weight="bold", color="#182941")
        for y, (_, hits, n, ci) in enumerate(rates):
            if not n:
                continue
            rate = hits / n
            ax.barh(y, rate, height=0.58, color="#2466B2" if y == 0 else "#B4C3D6")
            if ci:
                ax.plot(ci, [y, y], color="#182941", lw=1.2)
            ax.text(1.0, y, f"{rate:.1%}   ({hits}/{n})", ha="right", va="center",
                    transform=ax.get_yaxis_transform(), color="#24314B", fontsize=9)
        ax.set_yticks(range(len(rates)), labels)
        ax.invert_yaxis()
        ax.set_xlim(0, 1.42)
        ax.set_xticks([0, 0.25, 0.5, 0.75, 1])
        ax.xaxis.set_major_formatter(PercentFormatter(1, decimals=0))

    for ax in fig.axes:
        ax.set_axisbelow(True)
        ax.grid(axis="x", color="#E6EBF0", lw=0.7)
        ax.spines[:].set_visible(False)
        ax.tick_params(length=0, labelsize=8.5, pad=6, colors="#44516A")
    fig.text(0.035, 0.02, f"Whiskers show 95% Wilson intervals. Calibration bins with fewer than {MIN_N} "
             "observations are omitted. Momentum requires a full lookback.", size=9, color="#526079")

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out, dpi=150, bbox_inches="tight")
    plt.close(fig)
    print(f"wrote {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
