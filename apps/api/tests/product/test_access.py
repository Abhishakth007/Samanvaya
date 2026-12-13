from fastapi.testclient import TestClient
import pytest
from samanvaya.main import create_app
from samanvaya.product import access


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("SAMANVAYA_LOCAL","1")
    monkeypatch.delenv("K_SERVICE",raising=False)
    access.store.reset()
    app = create_app()
    with TestClient(app, headers={"Authorization":"Bearer local"}) as http:
        yield http
    access.store.reset()


def test_owner_can_assign_and_revoke_without_cross_workspace_access(client):
    url="/api/v1/workspaces/local/members"
    assert client.get("/api/v1/me?workspace=elsewhere").status_code==403
    assert client.put(url,json={"uid":"otheruser","role":"admin"}).status_code==422
    assert client.put(url,json={"uid":"otheruser","role":"supplier","supplier_id":"mill"}).status_code==200
    client.app.dependency_overrides[access.principal]=lambda: {"uid":"otheruser","email":"other@example.test"}
    info=client.get("/api/v1/me?workspace=local").json()
    assert info["supplier_ids"]==["mill"] and info["roles"]==["supplier"]
    assert client.get(url).status_code==403
    assert client.get("/api/v1/workspaces/local/drafts").status_code==403
    client.app.dependency_overrides.clear()
    assert client.put(url,json={"uid":"otheruser","role":"remove"}).status_code==200
    client.app.dependency_overrides[access.principal]=lambda: {"uid":"otheruser","email":"other@example.test"}
    assert client.get("/api/v1/me?workspace=local").status_code==403


def test_supplier_role_change_does_not_turn_own_supply_into_a_match(client):
    url = "/api/v1/workspaces/local/members"
    person = {"uid": "supplier1", "role": "supplier"}
    assert client.put(url, json={**person, "supplier_id": "demo"}).status_code == 422
    assert client.put(url, json={**person, "supplier_id": "mill"}).status_code == 200
    for role in ("remove", "buyer"):
        assert client.put(url, json={**person, "role": role}).status_code == 200
    ctx = access.member_context("local", "supplier1")
    assert ctx.excluded_supplier_ids == {"mill"} and not ctx.supplier_ids
    assert "excluded_supplier_ids" not in client.get(url).json()[0]


def test_cloud_rejects_local_shortcut(client,monkeypatch):
    monkeypatch.setenv("K_SERVICE","cloud")
    monkeypatch.delenv("GOOGLE_CLOUD_PROJECT",raising=False)
    assert client.get("/api/v1/config").json()["local"] is False
    assert client.get("/api/v1/me").status_code==401


def test_global_daily_budget_stops_before_paid_call(client, monkeypatch):
    monkeypatch.setattr(access,"local_mode",lambda:False)
    monkeypatch.setenv("MAX_DAILY_VOICE","1")
    access.budget(None,"voice")
    with pytest.raises(access.HTTPException) as error:
        access.budget(None,"voice")
    assert error.value.status_code==429
