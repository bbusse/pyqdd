# Stage 1: install Python dependencies
FROM python:3.12-slim AS deps-builder

WORKDIR /build
COPY requirements.txt .
# --no-compile: skip .pyc generation (builder Python version != runtime version)
# Strip pip metadata and test directories that are not needed at runtime
RUN pip install --no-cache-dir --no-compile --target=/deps -r requirements.txt \
    && find /deps -type d -name '*.dist-info' -exec rm -rf {} + 2>/dev/null; \
       find /deps -type d -name '__pycache__' -exec rm -rf {} + 2>/dev/null; \
       find /deps -type d \( -name 'tests' -o -name 'test' \) -exec rm -rf {} + 2>/dev/null; true

# Stage 2: distroless Python runtime, runs as non-root (uid 65532)
FROM gcr.io/distroless/python3-debian12:nonroot

COPY --from=deps-builder /deps /deps

COPY _common.py            /app/
COPY query_metric.py       /app/
COPY query_incidents.py    /app/
COPY query_monitor.py      /app/
COPY subscribe_monitors.py /app/

# /deps holds the installed packages; /app is on sys.path for _common imports
ENV PYTHONPATH=/deps:/app

# Pass credentials at runtime:
#   podman run --rm \
#     -e DD_API_KEY=... \
#     -e DD_APP_KEY=... \
#     pyqdd:local /app/query_metric.py --query 'avg:system.load.1{*}'
#
# Override CMD to invoke a different script, e.g.:
#   podman run --rm ... pyqdd:local /app/query_incidents.py --help
ENTRYPOINT ["/usr/bin/python3"]
CMD ["/app/query_metric.py", "--help"]
