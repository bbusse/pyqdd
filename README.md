# python-datadog

## Requirements
- Python 3.10+
- Datadog API client

Install dependency:

```bash
pip install datadog-api-client
```

Set credentials:

```bash
export DD_API_KEY="<your-api-key>"
export DD_APP_KEY="<your-app-key>"
```

## Metric Query Usage

```bash
python query_metric.py --query 'avg:system.load.1{*}'
```

Optional time window (seconds):

```bash
python query_metric.py --query 'avg:system.load.1{*}' --window-seconds 900
```

The script prints the latest non-null value from the first returned timeseries.

## Incident Query Usage

```bash
python query_incidents.py
```

Limit number of incidents:

```bash
python query_incidents.py --limit 50
```

Default output shows the last 30 incidents.

Output format:

```text
<counter>  <status>  <incident title>  <start time> -> <end time>  <duration>
```

Example output:

```text
3     open    API degradation  Mon 2026-06-05 14:30:45 -> Mon 2026-06-05 15:45:30  1h 15m
2     resolved Database error   Sat 2026-06-01 02:15:20 -> Sat 2026-06-01 03:22:10  1h 7m
```

## Monitor Subscription Usage

```bash
python subscribe-monitors.py
```

Single poll and exit:

```bash
python subscribe-monitors.py --once
```

Custom interval:

```bash
python subscribe-monitors.py --poll-interval 15
```

Disable notifications/sound:

```bash
python subscribe-monitors.py --no-notify --no-sound
```

Output format:

```text
2026-06-05 10:15:07 | critical | id=123456 | priority=1 | Database latency high
2026-06-05 10:15:07 | summary  | critical=1 medium=0 buffer=7
```

## Resources
