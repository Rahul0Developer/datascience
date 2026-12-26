"""Dashboard stats, audit log listing, webhook management."""
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.deps import AdminUser, TeamUser
from app.core.security import hash_password
from app.db import get_db
from app.models import (
    AuditLog, BusinessRequest, Project, RequestStatus, Task, TaskStatus, User,
    WebhookDelivery, WebhookEndpoint,
)
from app.schemas import AuditOut, DashboardStats, DeliveryOut, WebhookIn, WebhookOut
from app.services.events import audit

router = APIRouter(prefix="/api", tags=["dashboard, audit & webhooks"])


# ---------- dashboard ----------
@router.get("/dashboard/stats", response_model=DashboardStats)
def dashboard_stats(db: Session = Depends(get_db), user: TeamUser = None):
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    total_projects = db.query(Project).count()
    active_projects = db.query(Project).filter(Project.progress < 100).count()
    pending_requests = db.query(BusinessRequest).filter(
        BusinessRequest.status.in_([RequestStatus.new, RequestStatus.under_review, RequestStatus.planned])
    ).count()
    total_tasks = db.query(Task).count()
    done_tasks = db.query(Task).filter(Task.status == TaskStatus.done).count()
    overdue = db.query(Task).filter(
        Task.status != TaskStatus.done, Task.due_date.isnot(None), Task.due_date < now).count()
    breakdown = dict(db.query(Task.status, func.count(Task.id)).group_by(Task.status).all())
    breakdown = {k.value if hasattr(k, "value") else k: v for k, v in breakdown.items()}

    workload = []
    for u in db.query(User).filter(User.role != "demo").all():
        open_tasks = db.query(func.count(Task.id)).filter(
            Task.assignee_id == u.id, Task.status != TaskStatus.done).scalar() or 0
        hours = db.query(func.sum(Task.estimate_hours)).filter(
            Task.assignee_id == u.id, Task.status != TaskStatus.done).scalar() or 0
        workload.append({"user": u.name, "email": u.email,
                         "open_tasks": open_tasks, "open_hours": round(float(hours), 1)})

    recent = db.query(AuditLog).order_by(AuditLog.created_at.desc()).limit(15).all()
    return DashboardStats(
        total_projects=total_projects, active_projects=active_projects,
        pending_requests=pending_requests, total_tasks=total_tasks, done_tasks=done_tasks,
        overdue_tasks=overdue,
        completion_rate=round(done_tasks / total_tasks * 100, 1) if total_tasks else 0.0,
        workload=workload,
        status_breakdown={s: breakdown.get(s, 0) for s in
                          ["backlog", "todo", "in_progress", "review", "done"]},
        recent_activity=[AuditOut.model_validate(a) for a in recent],
    )


# ---------- audit ----------
@router.get("/audit", response_model=list[AuditOut])
def list_audit(limit: int = Query(100, ge=1, le=500), db: Session = Depends(get_db), user: AdminUser = None):
    return [AuditOut.model_validate(a) for a in
            db.query(AuditLog).order_by(AuditLog.created_at.desc()).limit(limit).all()]


# ---------- webhooks ----------
@router.get("/webhooks", response_model=list[WebhookOut])
def list_webhooks(db: Session = Depends(get_db), user: AdminUser = None):
    return [WebhookOut.model_validate(w) for w in db.query(WebhookEndpoint).all()]


@router.post("/webhooks", response_model=WebhookOut, status_code=201)
def create_webhook(body: WebhookIn, db: Session = Depends(get_db), user: AdminUser = None):
    import secrets
    if db.query(WebhookEndpoint).filter_by(url=body.url).first():
        raise HTTPException(status.HTTP_409_CONFLICT, "Endpoint already exists")
    ep = WebhookEndpoint(url=body.url, events=body.events, secret=secrets.token_hex(24))
    db.add(ep)
    db.flush()
    audit(db, user, "webhook.created", "webhook", ep.id, ep.url)
    db.commit()
    return WebhookOut.model_validate(ep)


@router.delete("/webhooks/{endpoint_id}", status_code=204)
def delete_webhook(endpoint_id: int, db: Session = Depends(get_db), user: AdminUser = None):
    ep = db.get(WebhookEndpoint, endpoint_id)
    if not ep:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Endpoint not found")
    audit(db, user, "webhook.deleted", "webhook", endpoint_id, ep.url)
    db.delete(ep)
    db.commit()


@router.get("/webhooks/deliveries", response_model=list[DeliveryOut])
def list_deliveries(limit: int = Query(100, ge=1, le=500), db: Session = Depends(get_db), user: AdminUser = None):
    return [DeliveryOut.model_validate(d) for d in
            db.query(WebhookDelivery).order_by(WebhookDelivery.created_at.desc()).limit(limit).all()]


@router.post("/webhooks/deliveries/{delivery_id}/retry", response_model=DeliveryOut)
def retry_delivery(delivery_id: int, db: Session = Depends(get_db), user: AdminUser = None):
    d = db.get(WebhookDelivery, delivery_id)
    if not d:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Delivery not found")
    d.state = "pending"
    d.attempt = 0
    d.next_retry_at = datetime.now(timezone.utc)
    audit(db, user, "webhook.retried", "delivery", d.id)
    db.commit()
    return DeliveryOut.model_validate(d)
