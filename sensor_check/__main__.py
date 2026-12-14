"""Interactive CLI, ASCII sparkline renderer, and stdio MCP server."""

from __future__ import annotations

import argparse
import csv
import json
import math
import sys
from pathlib import Path
from typing import Any

from .core import convert_unit, diagnose_stream, record_audit, to_otel_span

_SPARK = " .:-=+*#%@"


def _sparkline(values: list[float]) -> str:
    lo, hi = min(values), max(values)
    span = (hi - lo) or 1.0
    return "".join(_SPARK[min(len(_SPARK) - 1, int((v - lo) / span * (len(_SPARK) - 1)))] for v in values)


def _load_samples(path: Path) -> list[dict[str, Any]]:
    text = path.read_text(encoding="utf-8").strip()
    if path.suffix.lower() == ".csv":
        return [{k: float(v) for k, v in row.items()} for row in csv.DictReader(text.splitlines())]
    return [json.loads(line) for line in text.splitlines() if line.strip()]


def _demo_samples() -> list[dict[str, Any]]:
    rows = []
    for i in range(20):
        ts = i * 0.1 + (0.18 if i == 12 else 0.0)
        base = 24.0 + math.sin(i * 0.35) * 1.4
        primary = 24.5 if 5 <= i <= 7 else round(base, 3)
        secondary = round(base + (4.2 if i == 15 else 0.05), 3)
        rows.append({"ts": round(ts, 3), "primary": primary, "secondary": secondary})
    return rows


def _run_mcp() -> int:
    for raw in sys.stdin:
        line = raw.strip()
        if not line:
            continue
        req = json.loads(line)
        req_id = req.get("id")
        method = req.get("method", "")
        params = req.get("params", {})
        if method == "tools/list":
            res: Any = {
                "tools": [
                    {"name": "check_units", "description": "Convert SI/NIST units with uncertainty"},
                    {"name": "diagnose_stream", "description": "Diagnose edge telemetry stream"},
                ]
            }
        elif method == "tools/call":
            name = params.get("name")
            args = params.get("arguments", {})
            if name == "check_units":
                res = convert_unit(
                    float(args["value"]),
                    str(args["from_unit"]),
                    str(args["to_unit"]),
                    float(args.get("uncertainty", 0.0)),
                )
            elif name == "diagnose_stream":
                res = diagnose_stream(list(args["samples"]))
            else:
                res = {"error": f"unknown tool: {name}"}
        else:
            res = {"ok": True}
        sys.stdout.write(json.dumps({"jsonrpc": "2.0", "id": req_id, "result": res}) + "\n")
        sys.stdout.flush()
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="sensor-check", description="Edge telemetry & fusion CLI")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_demo = sub.add_parser("demo", help="Run interactive edge sensor-fusion simulation")
    p_demo.add_argument("--db", default=":memory:", help="SQLite audit DB path")

    p_chk = sub.add_parser("check", help="Diagnose a JSONL or CSV telemetry file")
    p_chk.add_argument("file", type=Path)
    p_chk.add_argument("--hz", type=float, default=10.0)
    p_chk.add_argument("--db", default="", help="Optional SQLite audit DB path")
    p_chk.add_argument("--otel", action="store_true", help="Print OpenTelemetry span JSON")

    p_unit = sub.add_parser("units", help="Convert SI/NIST units with uncertainty")
    p_unit.add_argument("value", type=float)
    p_unit.add_argument("from_unit")
    p_unit.add_argument("to_unit")
    p_unit.add_argument("--uncertainty", type=float, default=0.0)

    sub.add_parser("mcp", help="Run stdio MCP JSON-RPC server")
    args = parser.parse_args(argv)

    if args.cmd == "units":
        print(json.dumps(convert_unit(args.value, args.from_unit, args.to_unit, args.uncertainty), indent=2))
        return 0
    if args.cmd == "mcp":
        return _run_mcp()
    if args.cmd == "demo":
        report = diagnose_stream(_demo_samples(), expected_hz=10.0)
        row_id = record_audit(args.db, "demo-coldchain-node", report)
        conv = convert_unit(report["fused_series"][-1], "C", "K", 0.15)
        print(f"[sensor-check demo] status={report['status']} samples={report['count']} drops={report['packet_drops']} jitter={report['jitter_ms']}ms")
        print(f"Fused trend : {_sparkline(report['fused_series'])}")
        print(f"Latest temp : {report['fused_series'][-1]} C -> {conv['value']} {conv['unit']} (+/- {conv['uncertainty']})")
        print(f"Anomalies   : {len(report['anomalies'])} | SQLite audit row #{row_id}")
        print(json.dumps(to_otel_span("demo-coldchain-node", report), indent=2))
        return 0

    report = diagnose_stream(_load_samples(args.file), expected_hz=args.hz)
    if args.db:
        record_audit(args.db, str(args.file), report)
    payload = to_otel_span(str(args.file), report) if args.otel else report
    print(json.dumps(payload, indent=2))
    return 0 if report["status"] == "OK" else 2


if __name__ == "__main__":
    raise SystemExit(main())
