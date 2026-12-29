import os
os.environ["DATABASE_URL"] = "sqlite:///./test.db"
os.environ["JWT_SECRET"] = "test-secret-key"
os.environ["AI_MODE"] = "mock"
from fastapi.testclient import TestClient
from app.main import app

client = TestClient(app)

def test_health():
    assert client.get("/health").json() == {"status": "ok"}

def test_seeded_login_and_rbac():
    response = client.post("/api/auth/login", json={"email":"viewer@opspilot.local","password":"ViewerDemo!2026"})
    assert response.status_code == 200
    token = response.json()["access_token"]
    denied = client.post("/api/services", headers={"Authorization":f"Bearer {token}"}, json={"name":"Nope Service","owner":"QA","environment":"test","health_status":"healthy"})
    assert denied.status_code == 403
