"""RED metrics (rate, errors, duration) plus the few saturation gauges services need."""

from __future__ import annotations

from prometheus_client import Counter, Gauge, Histogram

BUCKETS = (0.005, 0.01, 0.025, 0.05, 0.1, 0.2, 0.3, 0.4, 0.5, 0.75, 1, 2, 3, 5, 10)

HTTP_REQUESTS = Counter(
    "http_requests_total", "HTTP requests", ["service", "route", "method", "status"]
)
HTTP_DURATION = Histogram(
    "http_request_duration_seconds",
    "HTTP request duration",
    ["service", "route", "method"],
    buckets=BUCKETS,
)
DEPENDENCY_DURATION = Histogram(
    "dependency_request_duration_seconds",
    "Duration of calls to a dependency",
    ["service", "dependency", "outcome"],
    buckets=BUCKETS,
)
DB_POOL_SIZE = Gauge("db_pool_max_size", "Configured database pool size", ["service"])
DB_POOL_IN_USE = Gauge("db_pool_in_use", "Database connections in use", ["service"])
DB_POOL_WAITING = Gauge("db_pool_waiting", "Requests waiting for a connection", ["service"])
