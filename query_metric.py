#!/usr/bin/env python3
"""Datadog metric query.

Usage:
    export DD_API_KEY="..."
    export DD_APP_KEY="..."
    python query_metric.py --query 'avg:system.load.1{*}'
"""

from __future__ import annotations

import argparse
import sys
from datetime import datetime
from typing import Any

from _common import missing_dependency_error, require_datadog_keys

try:
    from datadog_api_client import ApiClient, Configuration
    from datadog_api_client.v1.api.metrics_api import MetricsApi
except ModuleNotFoundError as exc:  # pragma: no cover
    ApiClient = None  # type: ignore[assignment]
    Configuration = None  # type: ignore[assignment]
    MetricsApi = None  # type: ignore[assignment]
    _IMPORT_ERROR = exc
else:
    _IMPORT_ERROR = None


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Query a Datadog metric. By default, prints one value per time bucket. "
            "Use --aggregate to print a single reduced value."
        )
    )
    parser.add_argument(
        "--query",
        required=True,
        help="Datadog query string (for example: 'avg:system.load.1{*}').",
    )
    parser.add_argument(
        "--window-seconds",
        type=int,
        default=300,
        help="Time range to query in seconds (default: 300).",
    )
    parser.add_argument(
        "--aggregate",
        action="store_true",
        help="Aggregate values into a single output number.",
    )
    parser.add_argument(
        "--average",
        action="store_true",
        help="With --aggregate, output the average instead of the sum.",
    )
    parser.add_argument(
        "--latest",
        action="store_true",
        help="Return only the latest point per series (reduced to one value unless --latest-by-series is used).",
    )
    parser.add_argument(
        "--latest-by-series",
        action="store_true",
        help="Print latest value per returned series as '<series>\t<value>' lines.",
    )
    parser.add_argument(
        "--timeseries-total",
        action="store_true",
        help=(
            "Print one value per time bucket (all series summed) for the full window. "
            "Output is one number per line, oldest to newest."
        ),
    )
    return parser.parse_args()


def _extract_point_value(point: Any) -> float | None:
    def _coerce_number(candidate: Any) -> float | None:
        if candidate is None:
            return None

        if isinstance(candidate, (int, float)):
            return float(candidate)

        if isinstance(candidate, str):
            try:
                return float(candidate)
            except ValueError:
                return None

        return None

    if point is None:
        return None

    # Most Datadog responses expose points as [timestamp_ms, value].
    if isinstance(point, (list, tuple)):
        if len(point) < 2:
            return None
        return _coerce_number(point[1])

    # Point objects expose .value as [timestamp, value].
    value_attr = getattr(point, "value", None)
    if isinstance(value_attr, (list, tuple)) and len(value_attr) >= 2:
        return _coerce_number(value_attr[1])

    return None


def latest_value_from_pointlist(pointlist: list[Any]) -> float | None:
    # Take the newest non-null value from the returned points.
    for point in reversed(pointlist):
        value = _extract_point_value(point)
        if value is not None:
            return value
    return None


def sum_all_points(pointlist: list[Any]) -> float:
    # Sum all numeric values from the points.
    total = 0.0
    for point in pointlist:
        value = _extract_point_value(point)
        if value is not None:
            total += value
    return total


def query_metric_value(
    query: str,
    window_seconds: int,
    sum_points: bool = True,
    average_points: bool = False,
) -> float:
    now = int(datetime.now().timestamp())
    t_from = now - window_seconds

    configuration = Configuration()
    with ApiClient(configuration) as api_client:
        api = MetricsApi(api_client)
        response = api.query_metrics(query=query, _from=t_from, to=now)

    if response.status != "ok":
        raise RuntimeError(f"Datadog API returned non-ok status: {response.status}")
    if not response.series:
        return 0.0

    total = 0.0
    count = 0
    for series in response.series:
        if sum_points:
            for point in series.pointlist or []:
                value = _extract_point_value(point)
                if value is None:
                    continue
                total += value
                count += 1
        else:
            value = latest_value_from_pointlist(series.pointlist or [])
            if value is not None:
                total += value
                count += 1

    if average_points:
        return total / count if count > 0 else 0.0

    return total


def _series_name(series: Any) -> str:
    scope = getattr(series, "scope", None)
    if scope:
        return str(scope)

    metric = getattr(series, "metric", None)
    if metric:
        return str(metric)

    return "series"


def query_metric_latest_by_series(query: str, window_seconds: int) -> list[tuple[str, float]]:
    now = int(datetime.now().timestamp())
    t_from = now - window_seconds

    configuration = Configuration()
    with ApiClient(configuration) as api_client:
        api = MetricsApi(api_client)
        response = api.query_metrics(query=query, _from=t_from, to=now)

    if response.status != "ok":
        raise RuntimeError(f"Datadog API returned non-ok status: {response.status}")
    if not response.series:
        return []

    output: list[tuple[str, float]] = []
    for series in response.series:
        value = latest_value_from_pointlist(series.pointlist or [])
        if value is None:
            continue
        output.append((_series_name(series), value))

    output.sort(key=lambda item: item[0])
    return output


def query_metric_timeseries_total(query: str, window_seconds: int) -> list[float]:
    """Return one value per time bucket, all series summed, oldest to newest."""
    now = int(datetime.now().timestamp())
    t_from = now - window_seconds

    configuration = Configuration()
    with ApiClient(configuration) as api_client:
        api = MetricsApi(api_client)
        response = api.query_metrics(query=query, _from=t_from, to=now)

    if response.status != "ok":
        raise RuntimeError(f"Datadog API returned non-ok status: {response.status}")
    if not response.series:
        return []

    # Collect all (timestamp_ms -> total) across every series.
    totals: dict[float, float] = {}
    for series in response.series:
        for point in series.pointlist or []:
            if isinstance(point, (list, tuple)) and len(point) >= 2:
                ts = point[0]
                val = point[1]
            else:
                value_attr = getattr(point, "value", None)
                if not (isinstance(value_attr, (list, tuple)) and len(value_attr) >= 2):
                    continue
                ts, val = value_attr[0], value_attr[1]

            if ts is None or val is None:
                continue
            try:
                ts = float(ts)
                val = float(val)
            except (TypeError, ValueError):
                continue
            totals[ts] = totals.get(ts, 0.0) + val

    return [totals[ts] for ts in sorted(totals)]


def main() -> int:
    args = parse_args()

    if _IMPORT_ERROR is not None:
        return missing_dependency_error()

    require_datadog_keys()

    if args.window_seconds <= 0:
        print("--window-seconds must be > 0", file=sys.stderr)
        return 2

    if args.average and not args.aggregate:
        print("--average requires --aggregate", file=sys.stderr)
        return 2

    try:
        if args.timeseries_total:
            points = query_metric_timeseries_total(args.query, args.window_seconds)
            for v in points:
                if v == int(v):
                    print(int(v))
                else:
                    print(round(v, 2))
            return 0

        if args.latest_by_series:
            series_values = query_metric_latest_by_series(args.query, args.window_seconds)
            if not series_values:
                print("0")
                return 0

            for name, value in series_values:
                if value == int(value):
                    print(f"{name}\t{int(value)}")
                else:
                    print(f"{name}\t{round(value, 2)}")
            return 0

        if args.aggregate:
            value = query_metric_value(
                args.query,
                args.window_seconds,
                sum_points=not args.latest,
                average_points=args.average,
            )
            if value == int(value):
                print(int(value))
            else:
                print(round(value, 2))
            return 0

        if args.latest:
            value = query_metric_value(
                args.query,
                args.window_seconds,
                sum_points=False,
                average_points=False,
            )
            if value == int(value):
                print(int(value))
            else:
                print(round(value, 2))
            return 0

        points = query_metric_timeseries_total(args.query, args.window_seconds)
        for v in points:
            if v == int(v):
                print(int(v))
            else:
                print(round(v, 2))
        return 0
    except Exception as exc:
        print(f"Query failed: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
