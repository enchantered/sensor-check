"""Unit tests for sensor-check."""

from __future__ import annotations

import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from sensor_check import convert_unit, diagnose_stream, record_audit, to_otel_span
from sensor_check.__main__ import main


class SensorCheckTests(unittest.TestCase):
    def test_si_unit_conversions(self) -> None:
        kelvin = convert_unit(25.0, "C", "K", uncertainty=0.2)
        self.assertAlmostEqual(kelvin["value"], 298.15, places=6)
        self.assertAlmostEqual(kelvin["uncertainty"], 0.2, places=6)
        press = convert_unit(1.0, "bar", "kPa")
        self.assertAlmostEqual(press["value"], 100.0, places=6)
        with self.assertRaises(ValueError):
            convert_unit(10.0, "bar", "m/s")

    def test_diagnose_healthy_and_faulty_streams(self) -> None:
        healthy = [{"ts": i * 0.1, "primary": 20.0 + i * 0.1, "secondary": 20.05 + i * 0.1} for i in range(6)]
        ok = diagnose_stream(healthy, expected_hz=10.0)
        self.assertEqual(ok["status"], "OK")
        self.assertEqual(ok["packet_drops"], 0)

        faulty = list(healthy)
        faulty.extend([
            {"ts": 0.6, "primary": 20.5, "secondary": 20.5},
            {"ts": 0.7, "primary": 20.5, "secondary": 20.5},
            {"ts": 0.8, "primary": 20.5, "secondary": 20.5},
            {"ts": 1.2, "primary": 20.6, "secondary": 31.0},
        ])
        bad = diagnose_stream(faulty, expected_hz=10.0)
        self.assertEqual(bad["status"], "CRITICAL")
        self.assertGreaterEqual(bad["packet_drops"], 1)
        self.assertTrue(any(a["type"] == "stale_primary" for a in bad["anomalies"]))

    def test_sqlite_audit_and_otel_span(self) -> None:
        report = diagnose_stream([{"ts": 0.0, "primary": 1.0, "secondary": 1.0}, {"ts": 0.1, "primary": 1.1, "secondary": 1.1}])
        with tempfile.TemporaryDirectory() as tmp:
            db = str(Path(tmp) / "audit.db")
            row_id = record_audit(db, "test-node", report)
            self.assertEqual(row_id, 1)
        span = to_otel_span("test-node", report)
        self.assertEqual(span["status"]["code"], "OK")
        self.assertEqual(span["attributes"]["edge.sample_count"], 2)

    def test_cli_demo_and_units(self) -> None:
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = main(["demo"])
        self.assertEqual(rc, 0)
        self.assertIn("[sensor-check demo]", buf.getvalue())
        self.assertIn("sensor_check.diagnose_stream", buf.getvalue())

        buf2 = io.StringIO()
        with redirect_stdout(buf2):
            rc2 = main(["units", "180", "deg", "rad"])
        self.assertEqual(rc2, 0)
        parsed = json.loads(buf2.getvalue())
        self.assertAlmostEqual(parsed["value"], 3.141592654, places=6)


if __name__ == "__main__":
    unittest.main()
