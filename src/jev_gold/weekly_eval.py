"""Weekly direction forecasts and descriptive comparisons for GLD."""
from __future__ import annotations

import argparse
import sys
import time
from datetime import date, timedelta
from pathlib import Path
from statistics import median
from typing import Any

from .backtest import _fwd_return, _gold_history, _price_at
from . import checkpoint
from .config import Config
from .ingest import fred, gdelt
from .judge import QUESTIONS_V2, JevAccessError, make_judge
from .loop import _load_dotenv
from .state import _days_to_next_fomc

START = date(2022, 1, 5)       # 2022 年第一个周三
END = date(2026, 9, 16)        # 最后一个有完整 1d 标签的周三
FLAT_BAND_PCT = 1.0
DOWNLOAD_POLITE_S = 0.5

# Each slice is a descriptive view, not a separate significance test.
SLICES = ("all", "conf_ge_0.6", "high_conflict", "risk_ge_2", "real_yield_rising")
N_COMPARISONS = 2 * len(SLICES)
CLASSES = ("up", "down", "flat")


def wednesdays(start: date = START, end: date = END) -> list[date]:
    days = []
    d = start
    while d <= end:
        days.append(d)
        d += timedelta(days=7)
    return days


def _label(ret: float | None) -> str | None:
    if ret is None:
        return None
    if ret > FLAT_BAND_PCT:
        return "up"
    if ret < -FLAT_BAND_PCT:
        return "down"
    return "flat"


def _hit(choice: str | None, label: str | None) -> bool | None:
    if choice is None or label is None:
        return None
    return choice == label


def baseline_always_up(_row: dict[str, Any]) -> str:
    return "up"


def baseline_momentum_5d(row: dict[str, Any]) -> str | None:
    return row.get("momentum_5d", _label(row.get("ret_5d")))


def baseline_momentum_20d(row: dict[str, Any]) -> str | None:
    return row.get("momentum_20d", _label(row.get("ret_20d")))


BASELINES = {
    "always_up": baseline_always_up,
    "always_flat": lambda row: "flat",
    "always_down": lambda row: "down",
    "momentum_5d": baseline_momentum_5d,
    "momentum_20d": baseline_momentum_20d,
}


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float] | None:
    """二项比例 Wilson 区间；n=0 返回 None。"""
    if n == 0:
        return None
    p = k / n
    denom = 1 + z * z / n
    center = (p + z * z / (2 * n)) / denom
    margin = z * ((p * (1 - p) + z * z / (4 * n)) / n) ** 0.5 / denom
    return round(center - margin, 4), round(center + margin, 4)


def _pct(a: float | None, b: float | None) -> float | None:
    if a is None or b in (None, 0):
        return None
    return round((a / b - 1.0) * 100.0, 3)


def _build_state(day: date, closes, pos: int, macro: dict[str, float | None]) -> dict[str, Any]:
    last = float(closes.iloc[pos])

    def back(n: int) -> float | None:
        return float(closes.iloc[pos - n]) if pos - n >= 0 else None

    return {
        "as_of": f"{day.isoformat()}T23:59:00+00:00",
        "asset": "GLD ETF (USD), proxy for gold spot price",
        "gld_last": round(last, 2),
        "price_date": closes.index[pos].date().isoformat(),
        "recent_gld_returns_pct": {
            "1d": _pct(last, back(1)),
            "5d": _pct(last, back(5)),
            "20d": _pct(last, back(20)),
        },
        "macro": {**macro, "days_to_next_fomc": _days_to_next_fomc(day)},
    }


def run(cfg: Config, out_dir: Path, resume: bool) -> int:
    out_dir.mkdir(parents=True, exist_ok=True)
    json_path = out_dir / "weekly_eval.json"
    info = checkpoint.run_info(cfg)
    existing = checkpoint.load(json_path, "date", info) if resume else {}

    closes = None
    judge = make_judge(
        cfg.judge_backend,
        api_key=cfg.jev_api_key,
        base_url=cfg.jev_base_url,
        model=cfg.jev_model,
    )

    days = wednesdays()
    rows: list[dict[str, Any]] = []
    for i, day in enumerate(days):
        key = day.isoformat()
        if key in existing:
            rows.append(existing[key])
            continue
        if closes is None:
            _, closes = _gold_history()
        _, px_ts = _price_at(closes, day)
        if px_ts is None:
            print(f"[{key}] 无价格，跳过", flush=True)
            continue
        yesterday = day - timedelta(days=1)
        try:
            pulse = gdelt.conflict_pulse_for_date(yesterday)
            time.sleep(DOWNLOAD_POLITE_S)
        except Exception as exc:
            print(f"[{key}] GDELT 失败，跳过 Jev：{exc}", file=sys.stderr, flush=True)
            continue
        macro = fred.macro_snapshot(cfg.fred_api_key, as_of=yesterday, include_changes=True)
        state = _build_state(day, closes, closes.index.get_loc(px_ts), macro)
        state["conflict_news_pulse"] = {
            "date": yesterday.isoformat(),
            "events_total": pulse.get("events_total"),
            "conflict_share": pulse.get("conflict_share"),
            "goldstein_mean_conflict": pulse.get("goldstein_mean_conflict"),
            "avgtone_mean_all": pulse.get("avgtone_mean_all"),
        }

        fwd_1d = _fwd_return(closes, px_ts, 1)
        fwd_5d = _fwd_return(closes, px_ts, 5)

        try:
            answers = judge.ask(state, QUESTIONS_V2)
            judge_ok = True
        except JevAccessError as exc:
            print(exc, file=sys.stderr)
            return 1
        except Exception as exc:
            print(f"[{key}] Jev 失败：{exc}", file=sys.stderr, flush=True)
            answers, judge_ok = {}, False

        d1 = answers.get("fwd_1d_direction", {})
        d5 = answers.get("fwd_5d_direction", {})
        risk = answers.get("geopolitical_risk", {})
        score = risk.get("score")
        row = {
            "run": info,
            "date": key,
            "judge_ok": judge_ok,
            "ret_1d": state["recent_gld_returns_pct"]["1d"],
            "ret_5d": state["recent_gld_returns_pct"]["5d"],
            "ret_20d": state["recent_gld_returns_pct"]["20d"],
            "gld_last": state["gld_last"],
            "price_date": state["price_date"],
            **{f"macro_{k}": v for k, v in state["macro"].items()},
            **{f"pulse_{k}": v for k, v in state["conflict_news_pulse"].items()},
            "risk": None if score is None else int(round(float(score))),
            "pred_1d": d1.get("choice"),
            "conf_1d": d1.get("confidence"),
            "pred_5d": d5.get("choice"),
            "conf_5d": d5.get("confidence"),
            "probs_5d": d5.get("probabilities"),
            "fwd_1d_pct": fwd_1d,
            "fwd_5d_pct": fwd_5d,
            "label_1d": _label(fwd_1d),
            "label_5d": _label(fwd_5d),
            "hit_1d": _hit(d1.get("choice"), _label(fwd_1d)),
            "hit_5d": _hit(d5.get("choice"), _label(fwd_5d)),
        }
        rows.append(row)
        print(f"[{i + 1}/{len(days)}] {key} jev={'ok' if judge_ok else 'FAIL'} "
              f"pred5d={row['pred_5d']}({row['conf_5d']}) label5d={row['label_5d']}", flush=True)
        existing[row["date"]] = row
        checkpoint.save(json_path, existing)

    checkpoint.save(json_path, existing)
    md_path = out_dir / "weekly_eval.md"
    _write_md(md_path, rows, judge.name)
    print(f"wrote {json_path}\nwrote {md_path}", flush=True)
    return 0


def scored_rows(rows: list[dict[str, Any]], horizon: str) -> list[dict[str, Any]]:
    return [
        r for r in rows if r.get("judge_ok", r.get("jev_ok", True))
        and r.get(f"pred_{horizon}") in CLASSES and r.get(f"label_{horizon}") in CLASSES
    ]


def _slice_mask(
    name: str, rows: list[dict[str, Any]], median_conflict: float, horizon: str = "5d"
) -> list[dict[str, Any]]:
    if name == "all":
        return rows
    if name == "conf_ge_0.6":
        return [r for r in rows if (r.get(f"conf_{horizon}") or 0) >= 0.6]
    if name == "high_conflict":
        # The public scoring records retain only the derived slice flags.
        return [r for r in rows if r.get(name, r.get("pulse_conflict_share") is not None
                                         and r["pulse_conflict_share"] >= median_conflict)]
    if name == "risk_ge_2":
        return [r for r in rows if (r.get("risk") or 0) >= 2]
    if name == "real_yield_rising":
        return [r for r in rows if r.get(name, (r.get("macro_real_yield_10y_chg_20d") or 0) > 0)]
    raise ValueError(name)


def matched_counts(rows: list[dict[str, Any]], horizon: str, name: str) -> tuple[int, int, int]:
    """Model hits, baseline hits and count on windows where both can predict."""
    model_hits = baseline_hits = n = 0
    for row in rows:
        prediction = BASELINES[name](row)
        if prediction is None:
            continue
        label = row[f"label_{horizon}"]
        model_hits += row[f"pred_{horizon}"] == label
        baseline_hits += prediction == label
        n += 1
    return model_hits, baseline_hits, n


def _model_rate(labeled: list[dict[str, Any]], horizon: str) -> tuple[int, int, tuple[float, float] | None]:
    k = sum(r[f"pred_{horizon}"] == r[f"label_{horizon}"] for r in labeled)
    return k, len(labeled), wilson(k, len(labeled))


def hit_rates(rows: list[dict[str, Any]], horizon: str) -> list[tuple[str, int, int, tuple[float, float] | None]]:
    labeled = scored_rows(rows, horizon)
    out = [("Jev", *_model_rate(labeled, horizon))]
    for name in BASELINES:
        _, hits, n = matched_counts(labeled, horizon, name)
        out.append((name, hits, n, None))
    return out


def _rate(hits: int, n: int) -> str:
    return f"{hits}/{n} ({hits / n:.1%})" if n else "—"


def _write_md(path: Path, rows: list[dict[str, Any]], judge: str) -> None:
    ok = [r for r in rows if r.get("judge_ok", r.get("jev_ok", True))]
    shares = [r["pulse_conflict_share"] for r in ok if r.get("pulse_conflict_share") is not None]
    cutoff = median(shares) if shares else 0.0
    name = "Jev" if judge == "jev" else judge
    lines = [
        "# Weekly GLD forecasts",
        "",
        f"{name} returned {len(ok)} successful forecasts across {len(rows)} saved windows. "
        f"Returns within ±{FLAT_BAND_PCT:g}% count as flat.",
        "",
        f"The {N_COMPARISONS} rows cover two horizons and five overlapping groups. "
        "Confidence refers to the forecast at that horizon. High conflict means at or above "
        "the median conflict share across all successful forecasts.",
        "",
        "Momentum columns use only windows with sufficient history. "
        "The value in brackets is the model's score on those same windows.",
        "",
    ]
    for horizon in ("1d", "5d"):
        scored = scored_rows(ok, horizon)
        lines += [
            f"## {horizon} direction",
            "",
            f"| Group | {name} | Wilson 95% | Always up | Always flat | Always down | 5d momentum | 20d momentum |",
            "|---|---|---|---|---|---|---|---|",
        ]
        for group in SLICES:
            sub = _slice_mask(group, scored, cutoff, horizon)
            hits, n, ci = _model_rate(sub, horizon)
            cells = [group, _rate(hits, n), f"{ci[0]:.1%}–{ci[1]:.1%}" if ci else "—"]
            for baseline in BASELINES:
                model_hits, baseline_hits, paired = matched_counts(sub, horizon, baseline)
                cell = _rate(baseline_hits, paired)
                if paired and baseline.startswith("momentum"):
                    cell += f" [{model_hits}/{paired}]"
                cells.append(cell)
            lines.append("| " + " | ".join(cells) + " |")
        lines.append("")
    lines += [
        "## Five-session confidence",
        "",
        "Confidence is the model's separate confidence score for its chosen direction.",
        "",
        "| Confidence | Hits |",
        "|---|---|",
    ]
    for low, high, label in ((0, 0.4, "Below 40%"), (0.4, 0.6, "40% to <60%"), (0.6, 1.01, "60% and above")):
        bucket = [r for r in scored_rows(ok, "5d") if low <= r["conf_5d"] < high]
        hits, n, _ = _model_rate(bucket, "5d")
        lines.append(f"| {label} | {_rate(hits, n)} |")
    lines += [
        "",
        "Wilson intervals describe individual hit rates under independent sampling. "
        "Weeks can be dependent and five-session returns can overlap around market holidays. "
        "These intervals do not test differences between forecasters.",
    ]
    path.write_text("\n".join(lines) + "\n")


def main() -> int:
    parser = argparse.ArgumentParser(description="Jev weekly direction-prediction eval (v2)")
    parser.add_argument("--out", default="reports", help="output directory")
    parser.add_argument("--resume", action="store_true", help="reuse judge_ok rows")
    args = parser.parse_args()
    _load_dotenv()
    cfg = Config.from_env()
    return run(cfg, Path(args.out), resume=args.resume)


if __name__ == "__main__":
    raise SystemExit(main())
