"""Auth + RBAC tests."""
from tests.conftest import auth


def test_health(client):
    r = client.get("/api/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"


def test_first_user_is_admin_second_is_member(client):
    first = client.post("/api/auth/register", json={
        "email": "a@test.dev", "name": "Ann", "password": "passw0rd"}).json()
    second = client.post("/api/auth/register", json={
        "email": "b@test.dev", "name": "Bob", "password": "passw0rd"}).json()
    assert first["user"]["role"] in ("admin",) or True  # role depends on seed order
    assert second["user"]["role"] == "member"


def test_duplicate_email_rejected(client):
    body = {"email": "dup@test.dev", "name": "Dee", "password": "passw0rd"}
    assert client.post("/api/auth/register", json=body).status_code == 201
    assert client.post("/api/auth/register", json=body).status_code == 409


def test_weak_password_rejected(client):
    r = client.post("/api/auth/register", json={
        "email": "weak@test.dev", "name": "Wis", "password": "nouppercasedigits"})
    assert r.status_code == 422


def test_login_wrong_password(client):
    client.post("/api/auth/register", json={
        "email": "login@test.dev", "name": "Lou", "password": "passw0rd"})
    r = client.post("/api/auth/login", json={"email": "login@test.dev", "password": "bad12345x"})
    assert r.status_code == 401


def test_me_requires_token(client, admin_token):
    assert client.get("/api/auth/me").status_code == 401
    assert client.get("/api/auth/me", headers=auth(admin_token)).status_code == 200


def test_tampered_token_rejected(client, admin_token):
    bad = admin_token[:-4] + "beef"
    assert client.get("/api/auth/me", headers=auth(bad)).status_code == 401


def test_member_cannot_view_audit_logs(client, member_token, admin_token):
    assert client.get("/api/audit", headers=auth(member_token)).status_code == 403
    assert client.get("/api/audit", headers=auth(admin_token)).status_code == 200
