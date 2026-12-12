"""Workspace settings must echo the same value that subsequent reads show."""
import pytest
from fastapi.testclient import TestClient

from samanvaya.main import create_app
from samanvaya.product.access import store


@pytest.fixture
def owner(monkeypatch):
    monkeypatch.setenv("SAMANVAYA_LOCAL", "1")
    monkeypatch.delenv("K_SERVICE", raising=False)
    store.reset()
    with TestClient(create_app(), headers={"Authorization": "Bearer local"}) as client:
        yield client
    store.reset()


PROFILE = "/api/v1/workspaces/local/profile"


@pytest.mark.parametrize("name", ["研究", "Blue  Studio", "A" * 64])
def test_rename_returns_persisted_name(owner, name):
    result = owner.put(PROFILE, json={"name": f"  {name}\t "})
    assert result.status_code == 200
    assert result.json() == {"name": name}
    assert owner.get("/api/v1/me").json()["workspace_name"] == name


@pytest.mark.parametrize("name", ["   ", " a ", "a" * 65])
def test_invalid_name_does_not_replace_saved_name(owner, name):
    assert owner.put(PROFILE, json={"name": "Original"}).status_code == 200
    assert owner.put(PROFILE, json={"name": name}).status_code == 422
    assert owner.get("/api/v1/me").json()["workspace_name"] == "Original"
