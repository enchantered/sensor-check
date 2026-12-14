# sensor-check

Deterministic, zero-dependency edge telemetry and sensor-fusion diagnostic CLI for workshops, solar/cold-chain nodes, and Physical AI pipelines (Modbus, SocketCAN, MAVLink, ROS2 JSONL/CSV).

## Why sensor-check?

Edge sensors fail silently: unit mismatches (Celsius vs Kelvin, kPa vs bar), frozen readings, timestamp jitter, and drifting fusion estimates corrupt downstream automation before anyone notices. `sensor-check` catches these issues locally in milliseconds with Python 3.11+ stdlib only.

## Features

- **SI/NIST Unit Verification**: Exact conversions (`C`/`K`/`F`, `kPa`/`bar`/`psi`, `m/s`/`km/h`, `rad`/`deg`) with uncertainty propagation.
- **Telemetry & Fusion Diagnostics**: Detects stale streaks, timestamp jitter, and 1D Kalman residual outliers across dual-sensor streams.
- **Standards Built In**: Local-first SQLite audit log, OpenTelemetry-compatible JSON span/metric output, and a lightweight stdio MCP server (`mcp` subcommand).
- **Interactive Demo**: Visual ASCII sparkline and fault report in one command.

## Quick Start

Run the 1-command interactive demo:

```bash
python3 -m sensor_check demo
```

Run the test suite:

```bash
python3 -m unittest discover -s tests -v
```

## CLI Usage

```bash
# Convert and verify units with uncertainty
python3 -m sensor_check units 25.0 C K --uncertainty 0.2

# Diagnose a JSONL or CSV sensor log and export OpenTelemetry JSON
python3 -m sensor_check check readings.jsonl --otel --db audit.db

# Start stdio MCP JSON-RPC server (tools: check_units, diagnose_stream)
python3 -m sensor_check mcp
```

## License

Apache-2.0
