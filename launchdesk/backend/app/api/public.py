"""Public intake endpoint — no authentication required.

This is the form a small business can embed/link for its clients:
"Tell us about your project". Rate limiting is intentionally simple
(in-process sliding window) to avoid extra dependencies; put a reverse
proxy limiter in front for production traffic.
"""
import time
from collections import deque

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import BusinessRequest
from app.schemas import RequestCreateIn, RequestOut
from app.services.events import audit, enqueue_webhooks

router = APIRouter(prefix="/api/public", tags=["public"])

_WINDOW_SECONDS = 60
_MAX_PER_WINDOW = 5
_hits: dict[str, deque[float]] = {}


def _rate_limit(request: Request) -> None:
    ip = request.client.host if request.client else "unknown"
    now = time.monotonic()
    q = _hits.setdefault(ip, deque(maxlen=_MAX_PER_WINDOW * 2))
    while q and now - q[0] > _WINDOW_SECONDS:
        q.popleft()
    if len(q) >= _MAX_PER_WINDOW:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS,
                            "Too many submissions, please try again in a minute")
    q.append(now)


@router.post("/requests", response_model=RequestOut, status_code=201)
def public_create_request(
    body: RequestCreateIn,
    request: Request,
    db: Session = Depends(get_db),
):
    """Create a business request from the public intake form."""
    _rate_limit(request)
    req = BusinessRequest(**body.model_dump())
    db.add(req)
    db.flush()
    audit(db, None, "request.created_public", "request", req.id, body.client_name)
    enqueue_webhooks(db, "request.created", {"request_id": req.id, "client": body.client_name})
    db.commit()
    return RequestOut.model_validate(req)
