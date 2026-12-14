"""Core SI unit verification, sensor fusion diagnostics, SQLite audit, and OTel export."""

from __future__ import annotations

import math
import sqlite3
import statistics
import time
from typing import Any

# Exact SI/NIST conversion factors to canonical base units (K, Pa, m/s, rad)
_LINEAR_UNITS: dict[str, tuple[str, float]] = {
    "Pa": ("pressure", 1.0),
    "kPa": ("pressure", 1000.0),
    "bar": ("pressure", 100000.0),
    "psi": ("pressure", 6894.757293168361),
    "m/s": ("speed", 1.0),
    "km/h": ("speed", 1.0 / 3.6),
    "mph": ("speed", 0.44704),
    "rad": ("angle", 1.0),
    "deg": ("angle", math.pi / 180.0),
}


def convert_unit(
    value: float, from_unit: str, to_unit: str, uncertainty: float = 0.0
) -> dict[str, Any]:
    """Convert value between supported SI/NIST units with uncertainty propagation."""
    if uncertainty < 0:
        raise ValueError("uncertainty must be non-negative")
    temp_units = {"K", "C", "F"}
    if from_unit in temp_units and to_unit in temp_units:
        kelvin = (
            value
            if from_unit == "K"
            else (value + 273.15 if from_unit == "C" else (value - 32.0) * 5.0 / 9.0 + 273.15)
        )
        out = (
            kelvin
            if to_unit == "K"
            else (kelvin - 273.15 if to_unit == "C" else (kelvin - 273.15) * 9.0 / 5.0 + 32.0)
        )
        scale_in = 5.0 / 9.0 if from_unit == "F" else 1.0
        scale_out = 9.0 / 5.0 if to_unit == "F" else 1.0
        out_unc = uncertainty * scale_in * scale_out
        return {
            "value": round(out, 9),
            "unit": to_unit,
            "uncertainty": round(out_unc, 9),
            "standard": "SI/NIST",
        }
    if from_unit not in _LINEAR_UNITS or to_unit not in _LINEAR_UNITS:
        raise ValueError(f"Unsupported unit conversion: {from_unit} -> {to_unit}")
    dim_a, fac_a = _LINEAR_UNITS[from_unit]
    dim_b, fac_b = _LINEAR_UNITS[to_unit]
    if dim_a != dim_b:
        raise ValueError(f"Incompatible dimensions: {dim_a} vs {dim_b}")
    ratio = fac_a / fac_b
    return {
        "value": round(value * ratio, 9),
        "unit": to_unit,
        "uncertainty": round(uncertainty * ratio, 9),
        "standard": "SI/NIST",
    }


def diagnose_stream(
    samples: list[dict[str, Any]],
    *,
    expected_hz: float = 10.0,
    stale_limit: int = 3,
    residual_sigma: float = 3.0,
) -> dict[str, Any]:
    """Run deterministic jitter, stale-sensor, and 1D Kalman fusion diagnostics."""
    if not samples:
        raise ValueError("samples must not be empty")
    ordered = sorted(samples, key=lambda r: float(r["ts"]))
    ts_list = [float(r["ts"]) for r in ordered]
    deltas = [ts_list[i] - ts_list[i - 1] for i in range(1, len(ts_list))]
    expected_dt = 1.0 / expected_hz
    jitter_ms = (statistics.pstdev(deltas) * 1000.0) if len(deltas) > 1 else 0.0
    drops = sum(1 for d in deltas if d > expected_dt * 1.75)

    # 1D Kalman fusion over primary and secondary channels
    est = float(ordered[0]["primary"])
    var = 1.0
    q_proc, r_prim, r_sec = 0.05, 0.25, 0.35
    fused: list[float] = []
    residuals: list[float] = []
    stale_run = 0
    max_stale = 0
    prev_prim: float | None = None
    anomalies: list[dict[str, Any]] = []

    for idx, row in enumerate(ordered):
        p_val = float(row["primary"])
        s_val = float(row.get("secondary", p_val))
        if prev_prim is not None and p_val == prev_prim:
            stale_run += 1
        else:
            stale_run = 1
        max_stale = max(max_stale, stale_run)
        prev_prim = p_val

        var += q_proc
        for meas, r_noise in ((p_val, r_prim), (s_val, r_sec)):
            gain = var / (var + r_noise)
            est = est + gain * (meas - est)
            var = (1.0 - gain) * var
        res = abs(p_val - s_val)
        residuals.append(res)
        fused.append(round(est, 4))
        if stale_run >= stale_limit:
            anomalies.append({"index": idx, "type": "stale_primary", "value": p_val})

    res_std = statistics.pstdev(residuals) if len(residuals) > 1 else 0.0
    res_mean = statistics.mean(residuals)
    for idx, res in enumerate(residuals):
        if res_std > 0 and res > res_mean + residual_sigma * res_std:
            anomalies.append({"index": idx, "type": "fusion_divergence", "delta": round(res, 4)})

    status = "CRITICAL" if (max_stale >= stale_limit or drops > 0 or anomalies) else "OK"
    return {
        "status": status,
        "count": len(ordered),
        "jitter_ms": round(jitter_ms, 3),
        "packet_drops": drops,
        "max_stale_run": max_stale,
        "fused_series": fused,
        "anomalies": anomalies,
    }


def record_audit(db_path: str, source: str, report: dict[str, Any]) -> int:
    """Persist diagnostic summary into local-first SQLite audit log."""
    conn = sqlite3.connect(db_path)
    try:
        conn.execute(
            "CREATE TABLE IF NOT EXISTS audits ("
            "id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, source TEXT, "
            "status TEXT, count INTEGER, drops INTEGER, jitter_ms REAL)"
        )
        cur = conn.execute(
            "INSERT INTO audits (ts, source, status, count, drops, jitter_ms) VALUES (?, ?, ?, ?, ?, ?)",
            (
                time.time(),
                source,
                report["status"],
                report["count"],
                report["packet_drops"],
                report["jitter_ms"],
            ),
        )
        conn.commit()
        return int(cur.lastrowid or 0)
    finally:
        conn.close()


def to_otel_span(source: str, report: dict[str, Any]) -> dict[str, Any]:
    """Format diagnostic result as an OpenTelemetry-compatible span object."""
    return {
        "name": "sensor_check.diagnose_stream",
        "kind": "INTERNAL",
        "status": {"code": "OK" if report["status"] == "OK" else "ERROR"},
        "attributes": {
            "edge.source": source,
            "edge.sample_count": report["count"],
            "edge.jitter_ms": report["jitter_ms"],
            "edge.packet_drops": report["packet_drops"],
            "edge.anomaly_count": len(report["anomalies"]),
        },
    }
