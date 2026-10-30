"""SQLite 四表 roundtrip。"""
from __future__ import annotations

import io
import unittest
from contextlib import redirect_stderr
from unittest.mock import patch

from jev_gold import db, loop
from jev_gold.config import Config
from jev_gold.judge import JevAccessError


class DbTests(unittest.TestCase):
    def test_forever_stops_after_gateway_access_denial(self):
        with patch("sys.argv", ["loop", "--forever"]), patch("jev_gold.loop._load_dotenv"), \
             patch.object(Config, "from_env"), patch.object(loop, "run_once", side_effect=JevAccessError(403)) as run, \
             patch.object(loop.time, "sleep", side_effect=AssertionError("unexpected retry")), \
             redirect_stderr(io.StringIO()) as stderr:
            self.assertEqual(loop.main(), 1)
            self.assertIn("Jev HTTP 403", stderr.getvalue())
            run.assert_called_once()

    @patch("jev_gold.loop.make_judge")
    @patch("jev_gold.loop.price.gold_snapshot", return_value={"last": None})
    @patch("jev_gold.loop.gdelt.gold_headlines", return_value=[])
    @patch("jev_gold.loop.gdelt.conflict_pulse", return_value={"events_total": 10})
    def test_missing_price_records_hold_without_a_model_call(self, pulse, headlines, price, judge):
        conn = db.connect(":memory:")
        self.addCleanup(conn.close)
        loop._run_once(Config(None, None, None, "test", ":memory:", "mock"), conn)
        judge.assert_not_called()
        row = conn.execute("SELECT judge, gated_action FROM decisions").fetchone()
        self.assertEqual(tuple(row), ("skipped", "hold"))
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM positions").fetchone()[0], 0)

    def test_snapshot_decision_position_price(self):
        conn = db.connect(":memory:")
        sid = db.insert_snapshot(conn, "2022-02-24T18:00:00+00:00", {"k": 1})
        did = db.insert_decision(
            conn,
            "2022-02-24T18:00:00+00:00",
            sid,
            "mock",
            {"answers": {}},
            3,
            "bullish_gold",
            0.65,
            0.39,
            "hold",
            "low conf",
        )
        self.assertGreater(sid, 0)
        self.assertGreater(did, 0)
        self.assertEqual(db.current_position(conn), "flat")
        db.insert_position(conn, "2022-02-24T18:00:00+00:00", "long", 177.14, "test")
        self.assertEqual(db.current_position(conn), "long")
        db.insert_price(conn, "2022-02-24T18:00:00+00:00", "GLD", 177.14)
        n = conn.execute("SELECT COUNT(*) AS n FROM prices").fetchone()["n"]
        self.assertEqual(n, 1)


if __name__ == "__main__":
    unittest.main()
