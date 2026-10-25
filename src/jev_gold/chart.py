"""Plot the event judgments and their recorded outcomes without downloading prices."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from .gate import CONFIDENCE_THRESHOLD

COLORS = {"bullish_gold": "#08776D", "bearish_gold": "#BD5129", "neutral": "#717F93"}
NAMES = {"bullish_gold": "Bullish", "bearish_gold": "Bearish", "neutral": "Neutral"}


def main() -> int:
    parser = argparse.ArgumentParser(description="Plot event judgments and subsequent returns")
    parser.add_argument("--study", default="docs/study/event_study.json")
    parser.add_argument("--out", default="docs/event_chart.png")
    args = parser.parse_args()

    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.ticker import PercentFormatter

    rows = [
        row for row in json.loads(Path(args.study).read_text())
        if row.get("judge_ok", row.get("jev_ok", True)) and row.get("direction") in COLORS
    ]
    if not rows:
        parser.error("No successful event judgments to plot.")

    fig, (calls, returns) = plt.subplots(1, 2, figsize=(11, max(4.5, 2.4 + len(rows) * 0.24)), sharey=True)
    fig.subplots_adjust(left=0.14, right=0.96, top=0.82, bottom=0.12, wspace=0.12)
    fig.text(0.04, 0.94, "Event study   /   News direction and subsequent GLD returns",
             size=16, weight="bold", color="#182941")
    fig.text(0.04, 0.9, f"{len(rows)} events   •   The dashed line marks the {CONFIDENCE_THRESHOLD:.0%} "
             "directional confidence threshold.", size=10, color="#526079")

    ys = list(range(len(rows)))
    calls.set_yticks(ys, [r["date"] for r in rows])
    calls.set_ylim(len(rows) - 0.5, -0.5)
    for ax in (calls, returns):
        ax.set_axisbelow(True)
        ax.grid(axis="x", color="#E6EBF0")
        ax.spines[:].set_visible(False)
        ax.tick_params(length=0, labelsize=9, pad=7, colors="#44516A")
        for y in ys[::2]:
            ax.axhspan(y - 0.5, y + 0.5, color="#F6F8FB", zorder=-2)

    calls.axvline(CONFIDENCE_THRESHOLD, color="#465468", lw=1.2, ls="--")
    calls.set_xlim(0, 1)
    calls.xaxis.set_major_formatter(PercentFormatter(1, decimals=0))
    calls.set_xlabel("Confidence in the news judgment", labelpad=9)
    for direction, color in COLORS.items():
        selected = [i for i in ys if rows[i]["direction"] == direction]
        values = [rows[i]["direction_conf"] for i in selected]
        calls.hlines(selected, 0, values, color=color, alpha=0.55, lw=2)
        calls.scatter(values, selected, label=NAMES[direction], color=color, s=32, zorder=3)

    returns.axvline(0, color="#8A96A9", lw=1)
    returns.xaxis.set_major_formatter(PercentFormatter(100, decimals=0))
    returns.set_xlabel("Return from the recorded reference close", labelpad=9)
    for horizon, color, marker in (("1d", "#2466B2", "o"), ("5d", "#9352A4", "D")):
        key = f"fwd_{horizon}_pct"
        selected = [i for i in ys if rows[i].get(key) is not None]
        values = [rows[i][key] for i in selected]
        returns.scatter(values, selected, label=f"{horizon} return", marker=marker, s=34,
                        color=color, edgecolors="white", linewidths=0.6, zorder=3)
    for ax in (calls, returns):
        ax.legend(loc="lower left", bbox_to_anchor=(0, 1), frameon=False,
                  ncol=3, fontsize=9, borderaxespad=0, handlelength=1.1)

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out, dpi=150, bbox_inches="tight")
    plt.close(fig)
    print(f"wrote {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
