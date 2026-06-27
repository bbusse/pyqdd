#!/usr/bin/env python3
"""Shared helpers for Datadog CLI scripts."""

from __future__ import annotations

import os
import sys


def require_datadog_keys() -> None:
    missing = [name for name in ("DD_API_KEY", "DD_APP_KEY") if not os.getenv(name)]
    if missing:
        print(
            "Missing Datadog credentials in environment: " + ", ".join(missing),
            file=sys.stderr,
        )
        sys.exit(2)


def missing_dependency_error() -> int:
    print(
        "Missing dependency 'datadog-api-client'. Install it with: "
        "pip install datadog-api-client",
        file=sys.stderr,
    )
    return 2
