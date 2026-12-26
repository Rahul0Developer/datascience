"""Shared pytest fixtures: isolated in-memory-ish SQLite DB per test session."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# Configure BEFORE importing app so engine binds to the test DB.
os.environ["DATABASE_URL"] = "sqlite:///./test_launchdesk.db"
os.environ["SECRET_KEY"] = "test-secret"
os.environ["LLM_API_KEY"] = ""  # force deterministic planner

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.db import Base, engine  # noqa: E402


@pytest.fixture(scope="session", autouse=True)
def _database():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    yield
    Base.metadata.drop_all(bind=engine)


@pytest.fixture()
def client():
    from app.main import app
    with TestClient(app) as c:
        yield c


@pytest.fixture()
def admin_token(client):
    # Deterministic admin: seed demo users if needed, then log in as seeded admin.
    r = client.post("/api/demo/seed")
    assert r.status_code == 200, r.text
    r = client.post("/api/auth/login", json={
        "email": "admin@launchdesk.dev", "password": "admin12345"})
    assert r.status_code == 200, r.text
    return r.json()["access_token"]


@pytest.fixture()
def member_token(client):
    r = client.post("/api/demo/seed")
    assert r.status_code == 200, r.text
    r = client.post("/api/auth/login", json={
        "email": "dev@launchdesk.dev", "password": "member12345"})
    assert r.status_code == 200, r.text
    return r.json()["access_token"]


def auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}
