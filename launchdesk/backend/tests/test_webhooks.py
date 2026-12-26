"""Webhook queueing, signing and retry-state tests."""
from app.core.security import sign_payload
from app.models import WebhookDelivery, WebhookEndpoint
from app.db import SessionLocal
from tests.conftest import auth


def test_webhook_endpoint_crud_admin_only(client, admin_token, member_token):
    assert client.post("/api/webhooks", headers=auth(member_token),
                       json={"url": "https://example.com/hook"}).status_code == 403
    r = client.post("/api/webhooks", headers=auth(admin_token), json={
        "url": "https://example.com/hook", "events": "task.status_changed"})
    assert r.status_code == 201
    body = r.json()
    assert len(body["secret"]) == 48  # generated HMAC secret
    wid = body["id"]
    assert any(w["id"] == wid for w in client.get("/api/webhooks", headers=auth(admin_token)).json())
    assert client.delete(f"/api/webhooks/{wid}", headers=auth(admin_token)).status_code == 204


def test_invalid_webhook_url_rejected(client, admin_token):
    r = client.post("/api/webhooks", headers=auth(admin_token),
                    json={"url": "ftp://nope", "events": "*"})
    assert r.status_code == 422


def test_status_change_queues_signed_delivery(client, admin_token):
    # create webhook endpoint
    ep = client.post("/api/webhooks", headers=auth(admin_token), json={
        "url": "https://sink.example.com/collect", "events": "*"}).json()

    # create project + task and move it
    pid = client.post("/api/projects", headers=auth(admin_token),
                      json={"name": "Hook Test Co", "client": "T"}).json()["id"]
    tid = client.post(f"/api/projects/{pid}/tasks", headers=auth(admin_token),
                      json={"title": "Trigger a webhook event"}).json()["id"]
    client.patch(f"/api/tasks/{tid}", headers=auth(admin_token), json={"status": "in_progress"})

    deliveries = client.get("/api/webhooks/deliveries", headers=auth(admin_token)).json()
    queued = [d for d in deliveries if d["endpoint_id"] == ep["id"]]
    assert queued, "expected queued deliveries"
    assert any(d["event"] == "task.status_changed" for d in queued)
    assert all(d["state"] in ("pending", "failed", "success", "dead") for d in queued)

    # signature scheme is deterministic HMAC of canonical JSON
    db = SessionLocal()
    try:
        d = db.query(WebhookDelivery).filter_by(endpoint_id=ep["id"]).order_by(
            WebhookDelivery.id.desc()).first()
        import json as j
        payload = j.loads(d.payload)
        sig = sign_payload(payload, ep["secret"])
        assert len(sig) == 64 and sig == sign_payload(payload, ep["secret"])
    finally:
        db.close()


def test_manual_retry_resets_state(client, admin_token):
    ep = client.post("/api/webhooks", headers=auth(admin_token), json={
        "url": "https://retry.example.com/hook", "events": "*"}).json()
    pid = client.post("/api/projects", headers=auth(admin_token),
                      json={"name": "Retry Corp", "client": "R"}).json()["id"]
    tid = client.post(f"/api/projects/{pid}/tasks", headers=auth(admin_token),
                      json={"title": "Retry me eventually"}).json()["id"]
    client.patch(f"/api/tasks/{tid}", headers=auth(admin_token), json={"status": "review"})
    deliveries = client.get("/api/webhooks/deliveries", headers=auth(admin_token)).json()
    d = next(x for x in deliveries if x["endpoint_id"] == ep["id"])
    r = client.post(f"/api/webhooks/deliveries/{d['id']}/retry", headers=auth(admin_token))
    assert r.status_code == 200
    assert r.json()["state"] == "pending"
    assert r.json()["attempt"] == 0
