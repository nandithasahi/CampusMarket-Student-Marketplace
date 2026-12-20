from fastapi.testclient import TestClient


def test_health_endpoint_returns_ok_and_request_id(client: TestClient) -> None:
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "ok"}
    assert "X-Request-ID" in response.headers
    assert len(response.headers["X-Request-ID"]) > 0
