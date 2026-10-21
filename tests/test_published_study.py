"""Verify the September scoring records without credentials, downloads or local reports."""
from __future__ import annotations

import json
import math
import tempfile
import unittest
from datetime import date
from pathlib import Path

from jev_gold.backtest import EVENTS, _direction_hit
from jev_gold.calibration_chart import bucket_series
from jev_gold.gate import decide
from jev_gold.judge import JudgeResult
from jev_gold.state import _days_to_next_fomc
from jev_gold.weekly_eval import CLASSES, _write_md, hit_rates, wednesdays

STUDY = Path(__file__).resolve().parents[1] / "docs" / "study"
EVENT_KEYS = {
    "id", "date", "days_to_next_fomc", "risk", "direction", "direction_conf",
    "gate", "fwd_1d_pct", "fwd_5d_pct",
}
WEEKLY_KEYS = {
    "date", "pred_1d", "conf_1d", "label_1d", "pred_5d", "conf_5d", "label_5d",
    "risk", "probs_5d", "momentum_5d", "momentum_20d", "high_conflict", "real_yield_rising",
}


class PublishedStudyTests(unittest.TestCase):
    def test_event_scores_and_gates(self):
        rows = json.loads((STUDY / "event_study.json").read_text())
        self.assertEqual([(r["id"], r["date"]) for r in rows], [(e["id"], e["date"]) for e in EVENTS])
        for row in rows:
            self.assertEqual(row.keys(), EVENT_KEYS)
            self.assertEqual(row["days_to_next_fomc"], _days_to_next_fomc(date.fromisoformat(row["date"])))
            self.assertIn(row["direction"], {"bullish_gold", "bearish_gold", "neutral"})
            self.assertIn(row["risk"], range(4))
            self.assertTrue(0 <= row["direction_conf"] <= 1)
            result = JudgeResult({}, row["risk"], None, row["direction"], row["direction_conf"])
            self.assertEqual(decide(result)[0], row["gate"])
            self.assertEqual(row["gate"], "hold")
            for field in ("fwd_1d_pct", "fwd_5d_pct"):
                if row[field] is not None:
                    self.assertTrue(math.isfinite(row[field]))
        for horizon, hits, misses in (("1d", 2, 7), ("5d", 6, 2)):
            scores = [_direction_hit(r["direction"], r[f"fwd_{horizon}_pct"]) for r in rows]
            self.assertEqual((scores.count("hit"), scores.count("miss")), (hits, misses))

    def test_weekly_scores_and_report(self):
        rows = json.loads((STUDY / "weekly_eval.json").read_text())
        missing = {"2025-06-18", "2025-06-25"}
        self.assertEqual([r["date"] for r in rows], [d.isoformat() for d in wednesdays() if d.isoformat() not in missing])
        for row in rows:
            self.assertEqual(row.keys(), WEEKLY_KEYS)
            self.assertIn(row["risk"], range(4))
            self.assertIsInstance(row["high_conflict"], bool)
            self.assertIsInstance(row["real_yield_rising"], bool)
            for field in ("pred_1d", "pred_5d", "label_1d"):
                self.assertIn(row[field], CLASSES)
            for field in ("momentum_5d", "momentum_20d", "label_5d"):
                self.assertIn(row[field], (*CLASSES, None))
            self.assertEqual(row["probs_5d"].keys(), set(CLASSES))
            self.assertAlmostEqual(sum(row["probs_5d"].values()), 1)
            for p in (*row["probs_5d"].values(), row["conf_1d"], row["conf_5d"]):
                self.assertTrue(0 <= p <= 1)
        self.assertEqual(hit_rates(rows, "1d")[0][1:3], (145, 244))
        self.assertEqual(hit_rates(rows, "5d")[0][1:3], (87, 243))
        avg, n, freq, *_ = bucket_series(rows, "down")[-1]
        self.assertAlmostEqual(avg, 0.9025)
        self.assertEqual((n, freq), (40, 9 / 40))
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "weekly_eval.md"
            _write_md(path, rows, "jev")
            self.assertEqual(path.read_text(), (STUDY / path.name).read_text())


if __name__ == "__main__":
    unittest.main()
