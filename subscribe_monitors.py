#!/usr/bin/env python3
"""Subscribe to Datadog monitor events and notify on new critical events.

Environment:
    DD_API_KEY
    DD_APP_KEY

Example:
    python subscribe_monitors.py --poll-interval 30
"""

from __future__ import annotations

import argparse
import platform
import subprocess
import sys
import time
from datetime import datetime
from typing import Any

from _common import missing_dependency_error, require_datadog_keys

try:
    from datadog_api_client import ApiClient, Configuration
    from datadog_api_client.v2.api.events_api import EventsApi
except ModuleNotFoundError as exc:  # pragma: no cover
    ApiClient = None  # type: ignore[assignment]
    Configuration = None  # type: ignore[assignment]
    EventsApi = None  # type: ignore[assignment]
    _IMPORT_ERROR = exc
else:
    _IMPORT_ERROR = None


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Subscribe to Datadog monitor events and print new events."
    )
    parser.add_argument(
        "--poll-interval",
        type=int,
        default=30,
        help="Seconds between polls (default: 30).",
    )
    parser.add_argument(
        "--once",
        action="store_true",
        help="Fetch and process events once, then exit.",
    )
    parser.add_argument(
        "--no-notify",
        action="store_true",
        help="Disable OS notifications.",
    )
    parser.add_argument(
        "--no-sound",
        action="store_true",
        help="Disable notification sound.",
    )
    parser.add_argument(
        "--sound-file",
        default="/System/Library/Sounds/Ping.aiff",
        help="Sound file for macOS notifications.",
    )
    return parser.parse_args()


def _obj_get(value: Any, name: str, default: Any = None) -> Any:
    if value is None:
        return default
    if isinstance(value, dict):
        return value.get(name, default)
    return getattr(value, name, default)


def _as_event_list(response: Any) -> list[Any]:
    data = _obj_get(response, "data", [])
    if isinstance(data, list):
        return data
    return []


def _event_info(event: Any) -> dict[str, Any] | None:
    attrs = _obj_get(event, "attributes", {})
    nested = _obj_get(attrs, "attributes", {})

    monitor = _obj_get(nested, "monitor")
    if monitor is None:
        return None

    evt = _obj_get(nested, "evt", {})
    event_id = _obj_get(evt, "id") or _obj_get(event, "id")
    title = _obj_get(nested, "title") or _obj_get(evt, "title") or "untitled"
    priority = _obj_get(monitor, "priority")

    if event_id is None:
        return None

    return {
        "id": str(event_id),
        "title": str(title),
        "priority": priority,
    }


def _escape_applescript_text(value: str) -> str:
    return value.replace("\\", "\\\\").replace('"', '\\"')


def _send_notification(title: str, message: str) -> None:
    if platform.system() != "Darwin":
        return
    safe_title = _escape_applescript_text(title)
    safe_message = _escape_applescript_text(message)
    osascript = f'display notification "{safe_message}" with title "{safe_title}"'
    subprocess.run(["osascript", "-e", osascript], capture_output=False, text=True)


def _play_notification_sound(sound_file: str) -> None:
    if platform.system() != "Darwin":
        return
    subprocess.run(["afplay", sound_file], capture_output=False, text=True)


class MonitorSubscriber:
    def __init__(
        self,
        poll_interval: int,
        show_notification: bool,
        play_notification_sound: bool,
        notification_sound_file: str,
    ) -> None:
        self.poll_interval = poll_interval
        self.show_notification = show_notification
        self.play_notification_sound = play_notification_sound
        self.notification_sound_file = notification_sound_file
        self.event_ids_shown: list[str] = []

    def _fetch_events(self, attempts: int = 3) -> list[Any]:
        configuration = Configuration()

        for attempt in range(1, attempts + 1):
            try:
                with ApiClient(configuration) as api_client:
                    api = EventsApi(api_client)
                    response = api.list_events()
                return _as_event_list(response)
            except Exception as exc:
                if attempt == attempts:
                    raise RuntimeError("All attempts to fetch events failed") from exc
                time.sleep(5)

        return []

    def _print_event(self, severity: str, event_id: str, priority: Any, title: str) -> None:
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        print(f"{now} | {severity:<8} | id={event_id} | priority={priority} | {title}")

    def poll_once(self) -> None:
        events = self._fetch_events()
        event_ids_current: list[str] = []
        num_critical = 0
        num_medium = 0

        for event in events:
            info = _event_info(event)
            if info is None:
                continue

            event_id = info["id"]
            title = info["title"]
            priority = info["priority"]
            event_ids_current.append(event_id)

            if event_id in self.event_ids_shown:
                continue

            self.event_ids_shown.append(event_id)

            is_critical = isinstance(priority, (int, float)) and priority < 2
            if is_critical:
                severity = "critical"
                num_critical += 1
            else:
                severity = "medium"
                num_medium += 1

            self._print_event(severity, event_id, priority, title)

            if is_critical and self.show_notification:
                _send_notification("Critical", title)
            if is_critical and self.play_notification_sound:
                _play_notification_sound(self.notification_sound_file)

        self.event_ids_shown = [eid for eid in self.event_ids_shown if eid in event_ids_current]

        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        print(
            f"{now} | summary  | critical={num_critical} medium={num_medium} "
            f"buffer={len(self.event_ids_shown)}"
        )

    def run(self, once: bool) -> None:
        while True:
            self.poll_once()
            if once:
                return
            time.sleep(self.poll_interval)


def main() -> int:
    args = parse_args()

    if _IMPORT_ERROR is not None:
        return missing_dependency_error()

    require_datadog_keys()

    if args.poll_interval <= 0:
        print("--poll-interval must be > 0", file=sys.stderr)
        return 2

    subscriber = MonitorSubscriber(
        poll_interval=args.poll_interval,
        show_notification=not args.no_notify,
        play_notification_sound=not args.no_sound,
        notification_sound_file=args.sound_file,
    )

    try:
        subscriber.run(once=args.once)
    except KeyboardInterrupt:
        print("\nStopped.")
    except Exception as exc:
        print(f"Subscription failed: {exc}", file=sys.stderr)
        return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
