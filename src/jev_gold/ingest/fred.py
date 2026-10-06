"""FRED levels for the live loop and historical replays."""
from __future__ import annotations

from datetime import date

import requests

FRED_OBS = "https://api.stlouisfed.org/fred/series/observations"
SERIES = {"real_yield_10y": "DFII10", "dollar_index": "DTWEXBGS"}


def _observations(series_id: str, api_key: str, as_of: date | None) -> list[float]:
    params = {
        "series_id": series_id,
        "api_key": api_key,
        "file_type": "json",
        "sort_order": "desc",
        "limit": "60",
    }
    if as_of:
        # An observation date alone still permits revisions published later.
        stamp = as_of.isoformat()
        params.update(realtime_start=stamp, realtime_end=stamp, observation_end=stamp)
    resp = requests.get(FRED_OBS, params=params, timeout=20)
    resp.raise_for_status()
    return [
        float(obs["value"])
        for obs in resp.json()["observations"]
        if obs.get("value") not in (None, ".")
    ]


def macro_snapshot(
    api_key: str | None, as_of: date | None = None, *, include_changes: bool = False
) -> dict[str, float | None]:
    out: dict[str, float | None] = {}
    for name, sid in SERIES.items():
        try:
            values = _observations(sid, api_key, as_of) if api_key else []
        except (requests.RequestException, ValueError, KeyError, TypeError):
            # Request exceptions can contain a URL with the FRED API key.
            if as_of:
                raise RuntimeError(f"FRED {sid} unavailable for {as_of}") from None
            values = []
        if as_of and api_key and not values:
            raise RuntimeError(f"FRED {sid} returned no observations for {as_of}")
        out[name] = values[0] if values else None
        if include_changes:
            out[f"{name}_chg_20d"] = round(values[0] - values[20], 4) if len(values) > 20 else None
    return out
