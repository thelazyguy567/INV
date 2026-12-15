import pytest
from fastapi.testclient import TestClient
from app.main import app
from app.api.dependencies import JWT_SECRET, JWT_ALGORITHM
import jwt
from datetime import datetime, timedelta

client = TestClient(app, base_url="http://localhost")

def test_unauthenticated_ingestion_routes():
    # C4: Ensure status, file, and get_invoice routes return 401/403 when unauthenticated
    response = client.get("/api/v1/invoices/some-uuid/status")
    assert response.status_code in (401, 403)

    response = client.get("/api/v1/invoices/some-uuid/file")
    assert response.status_code in (401, 403)

    response = client.get("/api/v1/invoices/some-uuid")
    assert response.status_code in (401, 403)

    response = client.post("/api/v1/invoices/some-uuid/reprocess")
    assert response.status_code in (401, 403)

def test_jwt_exp_claim_validation():
    # C1: Ensure expired JWT tokens are rejected
    expired_payload = {
        "sub": "test-user-id",
        "email": "test@example.com",
        "role": "operator",
        "iat": datetime.utcnow() - timedelta(minutes=30),
        "exp": datetime.utcnow() - timedelta(minutes=15),
    }
    expired_token = jwt.encode(expired_payload, JWT_SECRET, algorithm=JWT_ALGORITHM)
    
    headers = {"Authorization": f"Bearer {expired_token}"}
    response = client.get("/api/v1/invoices/some-uuid/status", headers=headers)
    assert response.status_code == 401
    assert "Invalid or expired token" in response.json()["detail"]

def test_login_invalid_credentials_does_not_register():
    # C2: Ensure login endpoint does not register new users
    response = client.post("/api/v1/auth/login", json={
        "email": "nonexistent_user@example.com",
        "password": "somepassword"
    })
    assert response.status_code == 401
    assert response.json()["detail"] == "Invalid credentials"

def test_registration_password_strength_and_role_forcing():
    import uuid
    unique_email_1 = f"test_{uuid.uuid4()}@example.com"
    unique_email_2 = f"test_{uuid.uuid4()}@example.com"
    
    # H3: Ensure password strength rules are enforced
    response = client.post("/api/v1/auth/register", json={
        "email": unique_email_1,
        "password": "weak",
        "full_name": "Test User"
    })
    assert response.status_code == 422 # Pydantic validation error
    
    # C3: Ensure registration forces role to "operator" and ignores role field
    response = client.post("/api/v1/auth/register", json={
        "email": unique_email_2,
        "password": "password123",
        "full_name": "Test User",
        "role": "super_admin"  # Attempting privilege escalation
    })
    assert response.status_code == 200
    
    # Verify the created user has role: operator
    from app.api.dependencies import db_instance
    created_user_id = response.json()["user_id"]
    user_record = db_instance.users[created_user_id]
    assert user_record["role"] == "operator"

def test_health_check_endpoint():
    # E7: Verify database connectivity is checked and returned
    response = client.get("/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] in ("healthy", "unhealthy")
    assert "database" in data["dependencies"]
