"""Business request intake + AI plan generation + human approval workflow."""
import json

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.core.deps import AdminUser, CurrentUser, TeamUser
from app.db import get_db
from app.models import (
    AiPlan, BusinessRequest, Milestone, Project, RequestStatus, Task, TaskStatus,
)
from app.schemas import PlanOut, RequestCreateIn, RequestOut, TaskPlanItem
from app.services.ai_planner import generate_plan
from app.services.events import audit, enqueue_webhooks

router = APIRouter(prefix="/api/requests", tags=["requests"])


def _to_out(db: Session, r: BusinessRequest) -> RequestOut:
    out = RequestOut.model_validate(r)
    out.has_plan = r.ai_plan is not None
    if r.project:
        out.project_id = r.project.id
    return out


@router.post("", response_model=RequestOut, status_code=201)
def create_request(body: RequestCreateIn, user: CurrentUser, db: Session = Depends(get_db)):
    """Public intake endpoint (also usable by team). Creates a new request."""
    req = BusinessRequest(**body.model_dump())
    db.add(req)
    db.flush()
    audit(db, user, "request.created", "request", req.id, body.client_name)
    enqueue_webhooks(db, "request.created", {"request_id": req.id, "client": body.client_name})
    db.commit()
    return _to_out(db, req)


@router.get("", response_model=list[RequestOut])
def list_requests(db: Session = Depends(get_db), user: TeamUser = None):
    rows = db.query(BusinessRequest).order_by(BusinessRequest.created_at.desc()).all()
    return [_to_out(db, r) for r in rows]


@router.get("/{request_id}", response_model=RequestOut)
def get_request(request_id: int, db: Session = Depends(get_db), user: TeamUser = None):
    req = db.get(BusinessRequest, request_id)
    if not req:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Request not found")
    return _to_out(db, req)


@router.post("/{request_id}/generate-plan", response_model=PlanOut)
def create_plan(request_id: int, db: Session = Depends(get_db), user: TeamUser = None):
    """Run the AI brief-to-task generator. Requires human approval afterwards."""
    req = db.get(BusinessRequest, request_id)
    if not req:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Request not found")
    plan_data = generate_plan(req.description)
    plan = req.ai_plan
    if plan:
        plan.summary = plan_data["summary"]
        plan.plan_json = json.dumps(plan_data)
        plan.model_used = plan_data["model_used"]
        plan.approved = False
    else:
        plan = AiPlan(request_id=req.id, summary=plan_data["summary"],
                      plan_json=json.dumps(plan_data), model_used=plan_data["model_used"])
        db.add(plan)
    req.status = RequestStatus.planned
    audit(db, user, "request.plan_generated", "request", req.id, plan.model_used)
    enqueue_webhooks(db, "request.plan_generated", {"request_id": req.id})
    db.commit()
    return PlanOut(approved=plan.approved, **plan_data)


@router.get("/{request_id}/plan", response_model=PlanOut)
def read_plan(request_id: int, db: Session = Depends(get_db), user: TeamUser = None):
    req = db.get(BusinessRequest, request_id)
    if not req or not req.ai_plan:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No plan generated yet")
    return PlanOut(approved=req.ai_plan.approved, **json.loads(req.ai_plan.plan_json))


@router.post("/{request_id}/approve", response_model=dict)
def approve_plan(request_id: int, db: Session = Depends(get_db), user: AdminUser = None):
    """Admin-only: convert the approved AI plan into a project with milestones & tasks."""
    req = db.get(BusinessRequest, request_id)
    if not req:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Request not found")
    if not req.ai_plan:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Generate a plan first")
    if req.ai_plan.approved:
        raise HTTPException(status.HTTP_409_CONFLICT, "Plan already approved")

    plan_data = json.loads(req.ai_plan.plan_json)
    project = Project(name=f"{req.company or req.client_name} — Delivery",
                      description=req.description[:4000], client=req.client_name,
                      request_id=req.id, owner_id=user.id)
    db.add(project)
    db.flush()

    ms_map: dict[str, Milestone] = {}
    for i, name in enumerate(plan_data.get("milestones", [])):
        m = Milestone(project_id=project.id, name=name, order_index=i)
        db.add(m)
        ms_map[name] = m
    db.flush()

    for i, raw in enumerate(plan_data["tasks"]):
        item = TaskPlanItem(**raw)
        ms = ms_map.get(item.milestone)
        db.add(Task(project_id=project.id, milestone_id=ms.id if ms else None,
                    title=item.title, description=item.description,
                    acceptance_criteria=item.acceptance_criteria,
                    priority=item.priority, estimate_hours=item.estimate_hours,
                    status=TaskStatus.backlog, order_index=i))

    req.ai_plan.approved = True
    req.ai_plan.approved_by = user.id
    req.status = RequestStatus.approved
    audit(db, user, "request.approved", "request", req.id, f"project={project.id}")
    enqueue_webhooks(db, "project.created", {"project_id": project.id, "request_id": req.id})
    db.commit()
    return {"project_id": project.id, "tasks_created": len(plan_data["tasks"])}


@router.post("/{request_id}/reject", response_model=RequestOut)
def reject_request(request_id: int, db: Session = Depends(get_db), user: AdminUser = None):
    req = db.get(BusinessRequest, request_id)
    if not req:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Request not found")
    req.status = RequestStatus.rejected
    audit(db, user, "request.rejected", "request", req.id)
    db.commit()
    return _to_out(db, req)
