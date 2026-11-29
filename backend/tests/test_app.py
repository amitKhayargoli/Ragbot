from fastapi.testclient import TestClient

from ragbot.main import app


def test_liveness_returns_ok() -> None:
    response = TestClient(app).get("/api/v1/health/live")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
    assert response.headers["x-request-id"]


def test_request_id_is_preserved() -> None:
    response = TestClient(app).get("/api/v1/health/live", headers={"x-request-id": "test-request"})
    assert response.headers["x-request-id"] == "test-request"


def test_metrics_endpoint_is_available() -> None:
    response = TestClient(app).get("/metrics")
    assert response.status_code == 200
    assert "ragbot_http_requests_total" in response.text
