from fastapi.testclient import TestClient
from samanvaya.main import create_app


def test_health_and_contract(tmp_path):
    client = TestClient(create_app(tmp_path))
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
    assert client.get("/api/v1/ping").json()["contract_version"] == "1"


def test_authentication_is_not_faked(tmp_path):
    client = TestClient(create_app(tmp_path))
    assert client.get("/api/v1/me").status_code == 401
    assert client.get("/api/v1/workspaces/demo/catalogue").status_code == 401


def test_web_routes_do_not_swallow_api_routes_or_files(tmp_path):
    (tmp_path / "index.html").write_text("<h1>Build starter</h1>")
    client = TestClient(create_app(tmp_path))
    assert client.get("/buyer").status_code == 200
    assert client.get("/supplier").status_code == 200
    assert client.get("/api/v1/unknown").status_code == 404
    assert client.get("/private.env").status_code == 404


def test_missing_web_build_is_reported(tmp_path):
    assert TestClient(create_app(tmp_path)).get("/").status_code == 503
