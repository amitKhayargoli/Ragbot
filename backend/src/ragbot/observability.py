from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest

REQUESTS = Counter("ragbot_http_requests_total", "HTTP requests", ["method", "path", "status"])
REQUEST_DURATION = Histogram(
    "ragbot_http_request_duration_seconds", "HTTP request duration", ["method", "path"]
)


def metrics_payload() -> tuple[bytes, str]:
    return generate_latest(), CONTENT_TYPE_LATEST
