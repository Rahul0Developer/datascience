"""Background webhook delivery worker with HMAC signing + exponential retries.

Runs inside the FastAPI app as an asyncio task. Deliveries that fail are
rescheduled up to MAX_ATTEMPTS, after which they are marked 'dead'.
"""
import asyncio
import json
import logging
import urllib.error
import urllib.request
from datetime import datetime, timezone

from app.core.security import sign_payload
from app.db import SessionLocal
from app.models import WebhookDelivery, WebhookEndpoint
from app.services.events import backoff_delay

log = logging.getLogger("launchdesk.webhooks")

MAX_ATTEMPTS = 5
POLL_SECONDS = 10


def deliver_once(delivery: WebhookDelivery, endpoint: WebhookEndpoint) -> tuple[int | None, bool]:
    """POST the payload; returns (status_code, ok)."""
    body = delivery.payload.encode()
    req = urllib.request.Request(
        endpoint.url, data=body, method="POST",
        headers={
            "Content-Type": "application/json",
            "X-LaunchDesk-Event": delivery.event,
            "X-LaunchDesk-Signature": sign_payload(json.loads(delivery.payload), endpoint.secret),
            "User-Agent": "LaunchDesk-Webhooks/1.0",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            return resp.status, 200 <= resp.status < 300
    except urllib.error.HTTPError as e:
        return e.code, False
    except Exception:
        return None, False


async def worker_loop(stop: asyncio.Event) -> None:
    log.info("webhook worker started")
    while not stop.is_set():
        try:
            _process_due()
        except Exception:  # never let the loop die
            log.exception("webhook cycle failed")
        try:
            await asyncio.wait_for(stop.wait(), timeout=POLL_SECONDS)
        except asyncio.TimeoutError:
            pass
    log.info("webhook worker stopped")


def _process_due(db=None) -> None:
    """One delivery cycle. `db` may be injected for testing."""
    now = datetime.now(timezone.utc)
    owns_session = db is None
    if owns_session:
        db = SessionLocal()
    try:
        due = (
            db.query(WebhookDelivery)
            .filter(WebhookDelivery.state.in_(["pending", "failed"]))
            .filter(WebhookDelivery.next_retry_at <= now)
            .filter(WebhookDelivery.attempt < MAX_ATTEMPTS)
            .limit(20)
            .all()
        )
        for d in due:
            ep = db.get(WebhookEndpoint, d.endpoint_id)
            if not ep or not ep.active:
                d.state = "dead"
                continue
            status_code, ok = deliver_once(d, ep)
            d.status_code = status_code
            d.attempt += 1
            if ok:
                d.state = "success"
                d.next_retry_at = None
            elif d.attempt >= MAX_ATTEMPTS:
                d.state = "dead"
            else:
                d.state = "failed"
                d.next_retry_at = now + backoff_delay(d.attempt)
        db.commit()
    finally:
        if owns_session:
            db.close()
