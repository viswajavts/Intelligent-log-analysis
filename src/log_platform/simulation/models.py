"""Data model for the simulator's first structured log format."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime
from typing import Any


@dataclass(frozen=True)
class LogEvent:
    """One normalized-looking log record emitted by a simulated service.

    The simulator deliberately uses only JSON-compatible field values. Later parsing
    work will treat the rendered JSON line as input, rather than using this class.
    """

    timestamp: datetime
    level: str
    service: str
    event_type: str
    message: str
    request_id: str
    trace_id: str
    status_code: int | None = None
    duration_ms: int | None = None
    error_code: str | None = None

    def as_dict(self) -> dict[str, Any]:
        """Return the external JSON shape, omitting attributes that have no value."""
        values = asdict(self)
        values["timestamp"] = self.timestamp.isoformat().replace("+00:00", "Z")
        return {key: value for key, value in values.items() if value is not None}
