"""Shared resume rules for both historical studies."""
from __future__ import annotations

import json
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Any

from .config import Config


def run_info(cfg: Config) -> dict[str, Any]:
    return {
        "protocol": "gld-eod-v1",
        "judge": cfg.judge_backend,
        "model": cfg.jev_model if cfg.judge_backend == "jev" else None,
        "fred": bool(cfg.fred_api_key),
    }


def load(path: Path, key: str, info: dict[str, Any]) -> dict[str, dict[str, Any]]:
    if not path.exists():
        return {}
    rows = json.loads(path.read_text())
    if any(row.get("run") != info for row in rows):
        raise ValueError(f"Incompatible checkpoint in {path}. Choose a different --out directory.")
    return {row[key]: row for row in rows if row["judge_ok"]}


def save(path: Path, rows: dict[str, dict[str, Any]]) -> None:
    # Keep completed windows beyond the current retry, even if a later call fails.
    ordered = sorted(rows.values(), key=lambda row: row["date"])
    tmp = NamedTemporaryFile("w", dir=path.parent, delete=False)
    tmp_path = Path(tmp.name)
    try:
        with tmp:
            json.dump(ordered, tmp, ensure_ascii=False, indent=2, allow_nan=False)
        tmp_path.replace(path)
    finally:
        tmp_path.unlink(missing_ok=True)
