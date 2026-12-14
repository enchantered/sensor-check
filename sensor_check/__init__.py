"""Deterministic edge telemetry and sensor-fusion diagnostic toolkit."""

from .core import convert_unit, diagnose_stream, record_audit, to_otel_span

__all__ = ["convert_unit", "diagnose_stream", "record_audit", "to_otel_span"]
__version__ = "0.1.0"
