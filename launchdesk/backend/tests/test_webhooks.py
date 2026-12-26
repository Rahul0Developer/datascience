"""Webhook queueing, signing and retry-state tests."""
from datetime import datetime, timedelta, timezone

from app.core.security import sign_payload
from app.db import SessionLocal
from app.models import WebhookDelivery, WebhookEndpoint
from app.services.events import backoff_delay
from app.services import webhook_worker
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


def test_backoff_is_exponential():
    assert backoff_delay(1) == timedelta(seconds=30)
    assert backoff_delay(2) == timedelta(minutes=2)
    assert backoff_delay(3) == timedelta(minutes=8)


def test_worker_marks_dead_after_max_attempts(monkeypatch):
    """Integration: a failing endpoint retries with backoff then goes dead."""
    db = SessionLocal()
    try:
        ep = WebhookEndpoint(url="https://dead.example.com/hook", secret="s" * 24, events="*")
        db.add(ep); db.flush()
        d = WebhookDelivery(endpoint_id=ep.id, event="task.created",
                            payload='{"event": "task.created", "data": {}}',
                            state="pending", attempt=webhook_worker.MAX_ATTEMPTS - 1,
                            next_retry_at=datetime.now(timezone.utc))
        db.add(d); db.commit()
        did = d.id
        monkeypatch.setattr(webhook_worker, "deliver_once",
                            lambda delivery, endpoint: (500, False))
        webhook_worker._process_due()
        d = db.get(WebhookDelivery, did)
        assert d.state == "dead"
        assert d.attempt == webhook_worker.MAX_ATTEMPTS
        assert d.status_code == 500
    finally:
        db.rollback()
        db.query(WebhookDelivery).filter_by(endpoint_id=ep.id if 'ep' in dir() else -1).delete()
        db.close()


def test_worker_reschedules_failed_delivery(monkeypatch):
    db = SessionLocal()
    try:
        ep = WebhookEndpoint(url="https://flaky.example.com/hook", secret="t" * 24, events="*")
        db.add(ep); db.flush()
        d = WebhookDelivery(endpoint_id=ep.id, event="project.created",
                            payload='{"event": "project.created", "data": {}}',
                            state="pending", attempt=0,
                            next_retry_at=datetime.now(timezone.utc))
        db.add(d); db.commit()
        did, eid = d.id, ep.id
        monkeypatch.setattr(webhook_worker, "deliver_once",
                            lambda delivery, endpoint: (None, False))
        webhook_worker._process_due()
        d = db.get(WebhookDelivery, did)
        assert d.state == "failed"
        assert d.attempt == 1
        assert d.next_retry_at > datetime.now(timezone.utc)  # backed off
        # cleanup so other tests don't keep retrying this endpoint
        db.query(WebhookDelivery).filter_by(endpoint_id=eid).delete()
        db.query(WebhookEndpoint).filter_by(id=eid).delete()
        db.commit()
    finally:
        db.close()
