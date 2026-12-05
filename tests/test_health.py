"""
Test API Health & Core Service Initialization
"""
import pytest
from fastapi.testclient import TestClient
from api.main import app

client = TestClient(app)

def test_api_health():
    response = client.get("/api/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "healthy"
    assert "JobRadar" in data["service"]

def test_dev_login():
    response = client.post("/api/auth/dev-login", json={"email": "boobesh2509@gmail.com"})
    assert response.status_code == 200
    data = response.json()
    assert data["email"] == "boobesh2509@gmail.com"
    assert "token" in data

    sess_res = client.get("/api/auth/session", headers={"Authorization": f"Bearer {data['token']}"})
    assert sess_res.status_code == 200
    assert sess_res.json()["email"] == "boobesh2509@gmail.com"


def test_masked_api_key_status():
    login_res = client.post("/api/auth/dev-login", json={"email": "boobesh2509@gmail.com"})
    token = login_res.json()["token"]
    headers = {"Authorization": f"Bearer {token}"}

    set_res = client.post(
        "/api/user/api-key",
        json={"api_key": "gsk_SuperSecretTestValue1234", "llm_endpoint": "https://api.groq.com/openai/v1", "provider": "groq"},
        headers=headers,
    )
    assert set_res.status_code == 200

    stat_res = client.get("/api/user/api-key", headers=headers)
    assert stat_res.status_code == 200
    st_json = stat_res.json()
    assert st_json["has_api_key"] is True
    assert st_json["provider"] == "Groq"
    assert "SuperSecret" not in st_json["masked_api_key"]
    assert st_json["masked_api_key"].startswith("gsk_")
    assert st_json["masked_api_key"].endswith("1234")

    del_res = client.delete("/api/user/api-key", headers=headers)
    assert del_res.status_code == 200
    assert del_res.json()["has_api_key"] is False
