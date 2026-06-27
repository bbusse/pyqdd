#!/usr/bin/env python3
"""List Datadog incidents with counter, status, name, and time range."""

from __future__ import annotations

import argparse
import sys
from datetime import datetime
from typing import Any

from _common import missing_dependency_error, require_datadog_keys

try:
    from datadog_api_client import ApiClient, Configuration
    from datadog_api_client.v2.api.incidents_api import IncidentsApi
except ModuleNotFoundError as exc:  # pragma: no cover
    ApiClient = None  # type: ignore[assignment]
    Configuration = None  # type: ignore[assignment]
    IncidentsApi = None  # type: ignore[assignment]
    _IMPORT_ERROR = exc
else:
    _IMPORT_ERROR = None


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="List Datadog incidents with date range and title."
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=30,
        help="Maximum number of incidents to print (default: 30).",
    )
    return parser.parse_args()


def _get_attr(obj: Any, *names: str) -> Any:
    for name in names:
        value = getattr(obj, name, None)
        if value is not None:
            return value
    return None


def _parse_datetime(value: Any) -> datetime | None:
    """Parse various datetime formats into a datetime object."""
    if value is None:
        return None
    if isinstance(value, datetime):
        return value
    if isinstance(value, str):
        try:
            # Support common RFC3339 values ending with 'Z'.
            return datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None
    return None


def _format_time_human(value: Any) -> str:
    """Format datetime as human-readable with weekday, e.g. 'Mon 2026-06-05 14:30:45'."""
    dt = _parse_datetime(value)
    if dt is None:
        return "n/a"
    # Format: Wed 2026-06-05 14:30:45
    return dt.strftime("%a %Y-%m-%d %H:%M:%S")


def _format_duration(start: Any, end: Any) -> str:
    """Format duration between start and end times, e.g. '2h 15m'."""
    start_dt = _parse_datetime(start)
    end_dt = _parse_datetime(end)
    
    if start_dt is None or end_dt is None:
        return "n/a"
    
    delta = end_dt - start_dt
    total_seconds = int(delta.total_seconds())
    
    if total_seconds < 0:
        return "n/a"
    
    days = total_seconds // 86400
    hours = (total_seconds % 86400) // 3600
    minutes = (total_seconds % 3600) // 60
    seconds = total_seconds % 60
    
    parts = []
    if days > 0:
        parts.append(f"{days}d")
    if hours > 0:
        parts.append(f"{hours}h")
    if minutes > 0:
        parts.append(f"{minutes}m")
    if seconds > 0 and not parts:
        parts.append(f"{seconds}s")
    
    return " ".join(parts) if parts else "0s"


def _incident_title(incident: Any, attrs: Any) -> str:
    title = _get_attr(attrs, "title", "name")
    if title:
        return str(title)
    return str(getattr(incident, "id", "unknown"))


def _incident_raw_times(attrs: Any) -> tuple[Any, Any]:
    """Extract raw start and end times from incident attributes."""
    start = _get_attr(
        attrs,
        "customer_impact_start",
        "detected",
        "created",
        "created_at",
    )
    end = _get_attr(
        attrs,
        "customer_impact_end",
        "resolved",
        "modified",
        "updated_at",
    )
    return start, end


def _incident_range(attrs: Any) -> tuple[str, str, str]:
    """Return formatted start time, end time, and duration."""
    start, end = _incident_raw_times(attrs)
    start_fmt = _format_time_human(start)
    end_fmt = _format_time_human(end)
    duration = _format_duration(start, end)
    return start_fmt, end_fmt, duration


def _to_epoch(value: Any) -> float:
    dt = _parse_datetime(value)
    if dt is not None:
        return dt.timestamp()
    return 0.0


def _incident_sort_key(attrs: Any) -> float:
    newest = _get_attr(
        attrs,
        "modified",
        "updated_at",
        "resolved",
        "customer_impact_end",
        "detected",
        "created",
        "created_at",
    )
    return _to_epoch(newest)


def _incident_counter(incident: Any, attrs: Any) -> str:
    internal = _get_attr(
        attrs,
        "public_id",
        "incident_id",
        "number",
        "seq_id",
    )
    if internal is not None:
        return str(internal)
    return str(getattr(incident, "id", "unknown"))


def _incident_status(attrs: Any) -> str:
    status = _get_attr(
        attrs,
        "state",
        "status",
        "incident_type",
    )
    if status is None:
        return "unknown"
    return str(status)


def iter_incidents(limit: int):
    configuration = Configuration()
    configuration.unstable_operations["list_incidents"] = True

    with ApiClient(configuration) as api_client:
        api_instance = IncidentsApi(api_client)
        rows = []
        for incident in api_instance.list_incidents_with_pagination():
            attrs = getattr(incident, "attributes", None)
            counter = _incident_counter(incident, attrs)
            status = _incident_status(attrs)
            title = _incident_title(incident, attrs)
            start, end, duration = _incident_range(attrs)
            sort_key = _incident_sort_key(attrs)

            rows.append((sort_key, counter, status, title, start, end, duration))

    rows.sort(key=lambda row: row[0], reverse=True)

    for row in rows[:limit]:
        _, counter, status, title, start, end, duration = row
        yield counter, status, title, start, end, duration


def main() -> int:
    args = parse_args()

    if _IMPORT_ERROR is not None:
        return missing_dependency_error()

    require_datadog_keys()

    if args.limit <= 0:
        print("--limit must be > 0", file=sys.stderr)
        return 2

    try:
        incidents = list(iter_incidents(args.limit))
        if incidents:
            counter_width = max(len(counter) for counter, _, _, _, _, _ in incidents)
            status_width = max(len(status) for _, status, _, _, _, _ in incidents)
            title_width = max(len(title) for _, _, title, _, _, _ in incidents)
            duration_width = max(len(duration) for _, _, _, _, _, duration in incidents)

            for counter, status, title, start, end, duration in incidents:
                print(
                    f"{counter:<{counter_width}}  {status:<{status_width}}  "
                    f"{title:<{title_width}}  {start} -> {end}  {duration:>{duration_width}}"
                )
    except Exception as exc:
        print(f"Query failed: {exc}", file=sys.stderr)
        return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
