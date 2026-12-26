"""Cross-cutting service helpers: audit logging + webhook dispatch."""
import json
from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import Session

from app.models import AuditLog, WebhookDelivery, WebhookEndpoint


def audit(db: Session, actor, action: str, entity_type: str, entity_id: int | None, detail: str = "") -> None:
    db.add(AuditLog(
        actor_id=getattr(actor, "id", None),
        actor_email=getattr(actor, "email", "system"),
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        detail=detail[:2000],
    ))


def enqueue_webhooks(db: Session, event: str, payload: dict) -> int:
    """Queue signed webhook deliveries for all matching active endpoints."""
    count = 0
    for ep in db.query(WebhookEndpoint).filter_by(active=True).all():
        topics = [t.strip() for t in ep.events.split(",")]
        if "*" not in topics and event not in topics:
            continue
        db.add(WebhookDelivery(
            endpoint_id=ep.id,
            event=event,
            payload=json.dumps({"event": event, "data": payload}),
            state="pending",
            next_retry_at=datetime.now(timezone.utc),
        ))
        count += 1
    return count


def backoff_delay(attempt: int) -> timedelta:
    """Exponential backoff: 30s, 2m, 8m, 32m ..."""
    return timedelta(seconds=30 * (4 ** (attempt - 1)))
