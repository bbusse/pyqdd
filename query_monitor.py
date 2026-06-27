#!/usr/bin/env python3
"""Query Datadog for monitors that triggered in the last N minutes."""

from __future__ import annotations

import argparse
import sys
from datetime import datetime, timezone

from _common import missing_dependency_error, require_datadog_keys

try:
    from datadog_api_client import ApiClient, Configuration
    from datadog_api_client.v1.api.monitors_api import MonitorsApi
except ModuleNotFoundError as exc:  # pragma: no cover
    ApiClient = None  # type: ignore[assignment]
    Configuration = None  # type: ignore[assignment]
    MonitorsApi = None  # type: ignore[assignment]
    _IMPORT_ERROR = exc
else:
    _IMPORT_ERROR = None

ALL_PRIORITIES = ["p1", "p2", "p3", "p4", "p5"]


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="List alerts that triggered in the last N minutes."
    )
    parser.add_argument(
        "--minutes",
        type=int,
        default=60,
        help="Look back this many minutes (default: 60).",
    )
    parser.add_argument(
        "--priority",
        nargs="+",
        choices=ALL_PRIORITIES,
        default=None,
        help="Filter by priority level(s), e.g. --priority p1 p2 (default: all).",
    )
    return parser.parse_args()


def query_alerts(minutes: int, priorities: list[str]) -> list[dict]:
    cutoff_ts = int(datetime.now(timezone.utc).timestamp()) - (minutes * 60)

    configuration = Configuration()
    with ApiClient(configuration) as api_client:
        api = MonitorsApi(api_client)

        results = []
        for prio in priorities:
            page = 0
            per_page = 100

            while True:
                resp = api.search_monitors(
                    query=f"priority:{prio}",
                    per_page=per_page,
                    page=page,
                )

                if not resp.monitors:
                    break

                for m in resp.monitors:
                    d = m.to_dict()
                    last_triggered = d.get("last_triggered_ts")

                    if last_triggered is None or last_triggered < cutoff_ts:
                        continue

                    results.append(d)

                if len(resp.monitors) < per_page:
                    break
                page += 1

    results.sort(key=lambda x: x.get("last_triggered_ts", 0))
    return results


def main() -> int:
    args = parse_args()

    if _IMPORT_ERROR is not None:
        return missing_dependency_error()

    require_datadog_keys()

    if args.minutes <= 0:
        print("--minutes must be > 0", file=sys.stderr)
        return 2

    priorities = args.priority if args.priority else ALL_PRIORITIES

    try:
        alerts = query_alerts(args.minutes, priorities)
    except Exception as exc:
        print(f"Query failed: {exc}", file=sys.stderr)
        return 1

    prio_label = ", ".join(p.upper() for p in priorities)
    if not alerts:
        print(f"No alerts ({prio_label}) in the last {args.minutes} minutes.")
        return 0

    print(f"Alerts ({prio_label}) in the last {args.minutes} minutes: {len(alerts)}\n")
    for alert in alerts:
        triggered = datetime.fromtimestamp(
            alert["last_triggered_ts"], tz=timezone.utc
        ).strftime("%Y-%m-%d %H:%M UTC")
        status = alert.get("status", "Unknown")
        prio = f"P{alert.get('priority', '?')}"
        print(f"  [{triggered}] ({status}) [{prio}] {alert['name']}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
