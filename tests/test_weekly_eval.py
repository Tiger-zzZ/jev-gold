"""v2 周频评测：标签口径、基线、Wilson 区间、mock 全链路 smoke。不打真实 Jev。"""
from __future__ import annotations

import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr
from datetime import date
from pathlib import Path
from unittest.mock import patch

import pandas as pd

from jev_gold import checkpoint
from jev_gold.config import Config
from jev_gold.weekly_eval import (
    N_COMPARISONS,
    _hit,
    _label,
    _slice_mask,
    baseline_always_up,
    baseline_momentum_5d,
    matched_counts,
    run,
    wednesdays,
    wilson,
)


class LabelTests(unittest.TestCase):
    def test_flat_band(self):
        self.assertEqual(_label(1.5), "up")
        self.assertEqual(_label(-1.5), "down")
        self.assertEqual(_label(0.99), "flat")
        self.assertEqual(_label(1.0), "flat")
        self.assertIsNone(_label(None))

    def test_hit_passthrough(self):
        self.assertIsNone(_hit(None, "up"))
        self.assertIsNone(_hit("up", None))
        self.assertTrue(_hit("up", "up"))
        self.assertFalse(_hit("up", "down"))


class WednesdayTests(unittest.TestCase):
    def test_all_wednesdays_in_range(self):
        days = wednesdays()
        self.assertTrue(all(d.weekday() == 2 for d in days))
        self.assertEqual(days[0], date(2022, 1, 5))
        self.assertEqual(days[-1], date(2026, 9, 16))
        self.assertGreater(len(days), 200)


class BaselineTests(unittest.TestCase):
    def test_always_up(self):
        self.assertEqual(baseline_always_up({}), "up")

    def test_momentum_uses_past_return(self):
        self.assertEqual(baseline_momentum_5d({"ret_5d": 2.0}), "up")
        self.assertEqual(baseline_momentum_5d({"ret_5d": -2.0}), "down")
        self.assertEqual(baseline_momentum_5d({"ret_5d": 0.3}), "flat")
        self.assertIsNone(baseline_momentum_5d({"ret_5d": None}))


    def test_missing_momentum_excludes_that_row_from_both_counts(self):
        rows = [
            {"pred_5d": "down", "label_5d": "down", "ret_5d": None},
            {"pred_5d": "up", "label_5d": "down", "ret_5d": -1.2},
        ]
        self.assertEqual(matched_counts(rows, "5d", "momentum_5d"), (0, 1, 1))


class WilsonTests(unittest.TestCase):
    def test_known_value(self):
        lo, hi = wilson(5, 10)
        self.assertAlmostEqual(lo, 0.2366, places=2)
        self.assertAlmostEqual(hi, 0.7635, places=2)

    def test_zero_n(self):
        self.assertIsNone(wilson(0, 0))


class SliceTests(unittest.TestCase):
    def test_masks(self):
        rows = [
            {"conf_5d": 0.7, "pulse_conflict_share": 0.2, "risk": 3, "macro_real_yield_10y_chg_20d": 0.1},
            {"conf_5d": 0.3, "pulse_conflict_share": 0.1, "risk": 1, "macro_real_yield_10y_chg_20d": -0.1},
        ]
        self.assertEqual(len(_slice_mask("conf_ge_0.6", rows, 0.15)), 1)
        self.assertEqual(len(_slice_mask("high_conflict", rows, 0.15)), 1)
        self.assertEqual(len(_slice_mask("risk_ge_2", rows, 0.15)), 1)
        self.assertEqual(len(_slice_mask("real_yield_rising", rows, 0.15)), 1)
        self.assertEqual(len(_slice_mask("all", rows, 0.15)), 2)
        rows[1]["conf_1d"] = 0.8
        self.assertEqual(_slice_mask("conf_ge_0.6", rows, 0.15, "1d"), [rows[1]])


class RunSmokeTests(unittest.TestCase):
    def test_resume_preserves_successes_after_a_gap_and_rejects_other_runs(self):
        cfg = Config(None, None, None, "test", ":memory:", "mock")
        days = [date(2022, 2, 16), date(2022, 2, 23)]
        closes = pd.Series(range(100, 160), index=pd.date_range("2022-01-03", periods=60, freq="B"))
        later = {"date": days[1].isoformat(), "judge_ok": True, "run": checkpoint.run_info(cfg)}
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "weekly_eval.json"
            path.write_text(json.dumps([later]))
            with patch("jev_gold.weekly_eval.wednesdays", return_value=days), \
                 patch("jev_gold.weekly_eval._gold_history", return_value=("GLD", closes)), \
                 patch("jev_gold.weekly_eval.gdelt.conflict_pulse_for_date", return_value={}), \
                 patch("jev_gold.weekly_eval.time.sleep"):
                run(cfg, Path(td), resume=True)
            rows = json.loads(path.read_text())
            self.assertEqual([r["date"] for r in rows], [d.isoformat() for d in days])
            self.assertEqual(rows[1], later)
            real = Config(None, "test", None, "test", ":memory:", "jev")
            with self.assertRaisesRegex(ValueError, "Incompatible checkpoint"):
                run(real, Path(td), resume=True)
            path.write_text('[{"date": "2022-02-23", "jev_ok": true}]')
            with self.assertRaisesRegex(ValueError, "Incompatible checkpoint"):
                run(cfg, Path(td), resume=True)

    @patch("jev_gold.judge.requests.post")
    def test_forbidden_preserves_prior_success_and_stops(self, post):
        cfg = Config(None, "test", None, "test", ":memory:", "jev")
        post.return_value.status_code = 403
        days = [date(2022, 2, 9), date(2022, 2, 16), date(2022, 2, 23)]
        first = {"date": days[0].isoformat(), "judge_ok": True, "run": checkpoint.run_info(cfg)}
        closes = pd.Series(range(100, 160), index=pd.date_range("2022-01-03", periods=60, freq="B"))
        with tempfile.TemporaryDirectory() as td, \
             patch("jev_gold.weekly_eval._gold_history", return_value=("GLD", closes)) as history, \
             patch("jev_gold.weekly_eval.gdelt.conflict_pulse_for_date", return_value={}), \
             patch("jev_gold.weekly_eval.time.sleep"), redirect_stderr(io.StringIO()) as stderr:
            path = Path(td) / "weekly_eval.json"
            path.write_text(json.dumps([first]))
            with patch("jev_gold.weekly_eval.wednesdays", return_value=days):
                self.assertEqual(run(cfg, Path(td), resume=True), 1)
            self.assertIn("Jev HTTP 403", stderr.getvalue())
            self.assertEqual(json.loads(path.read_text()), [first])
            with patch("jev_gold.weekly_eval.wednesdays", return_value=days[:1]):
                self.assertEqual(run(cfg, Path(td), resume=True), 0)
            post.assert_called_once()
            history.assert_called_once()

    def test_failed_checkpoint_write_leaves_existing_file_intact(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "weekly_eval.json"
            path.write_text("[]")
            with self.assertRaises(ValueError):
                checkpoint.save(path, {"day": {"date": "2022-02-23", "bad": float("nan")}})
            self.assertEqual(path.read_text(), "[]")
            self.assertEqual(list(path.parent.iterdir()), [path])

    def test_mock_end_to_end(self):
        idx = pd.date_range("2022-01-03", periods=60, freq="B")
        closes = pd.Series([100.0 + i for i in range(60)], index=idx)
        pulse = {
            "events_total": 1000, "conflict_share": 0.19,
            "goldstein_mean_conflict": -7.5, "avgtone_mean_all": -2.0,
        }
        cfg = Config(
            fred_api_key=None, jev_api_key=None, jev_base_url=None,
            jev_model="mock", db_path=":memory:", judge_backend="mock",
        )
        with tempfile.TemporaryDirectory() as td:
            with patch("jev_gold.weekly_eval.wednesdays", return_value=[date(2022, 2, 23)]), \
                 patch("jev_gold.weekly_eval._gold_history", return_value=("GLD", closes)), \
                 patch("jev_gold.weekly_eval.gdelt.conflict_pulse_for_date", return_value=pulse) as fetch, \
                 patch("jev_gold.weekly_eval.time.sleep"):
                run(cfg, Path(td), resume=False)
            rows = json.loads((Path(td) / "weekly_eval.json").read_text())
            md = (Path(td) / "weekly_eval.md").read_text()
        fetch.assert_called_once_with(date(2022, 2, 22))
        self.assertEqual(len(rows), 1)
        row = rows[0]
        self.assertTrue(row["judge_ok"])
        self.assertIn(row["pred_5d"], {"up", "down", "flat"})
        self.assertEqual(row["label_5d"], "up")  # 合成价格单调上涨
        self.assertIsNotNone(row["hit_5d"])
        self.assertIn(f"{N_COMPARISONS} rows", md)


if __name__ == "__main__":
    unittest.main()
