"""Demo mode: seed realistic sample data and provide a read-only demo login.

Recruiters can log in with demo@launchdesk.dev / demo123456 and explore
without touching real data (the demo role is blocked from all mutations).
All routes are disabled unless DEMO_MODE=true.
"""
import json
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import create_token, hash_password
from app.db import get_db
from app.models import (
    AiPlan, BusinessRequest, Comment, Milestone, Priority, Project, RequestStatus,
    Task, TaskStatus, User, UserRole,
)
from app.schemas import LoginIn, TokenOut, UserOut
from app.services.ai_planner import generate_plan
from app.services.events import audit

router = APIRouter(prefix="/api/demo", tags=["demo"])


def _demo_enabled() -> None:
    if not settings.DEMO_MODE:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found")

DEMO_EMAIL = "demo@launchdesk.dev"
DEMO_PASSWORD = "demo123456"

BRIEFS = [
    {
        "client_name": "Sofia Marino", "client_email": "sofia@bellavista.example",
        "company": "Bella Vista Restaurant", "budget_range": "$5k–$10k",
        "description": (
            "I need a website for my restaurant with online reservations, an admin panel "
            "for the menu, and customer notifications for booking confirmations and reminders. "
            "Should look great on mobile."
        ),
    },
    {
        "client_name": "James Okafor", "client_email": "james@greenleaf.example",
        "company": "GreenLeaf Organics", "budget_range": "$10k–$25k",
        "description": (
            "We want an e-commerce shop to sell organic products with checkout and payment, "
            "inventory management, order emails to customers, and an admin dashboard for staff."
        ),
    },
    {
        "client_name": "Priya Nair", "client_email": "priya@fitloop.example",
        "company": "FitLoop Studio", "budget_range": "$2k–$5k",
        "description": (
            "Landing page for our fitness studio with class booking, member accounts and login, "
            "and marketing analytics so we can track signups."
        ),
    },
]

STATUS_PLAN = {
    0: ([TaskStatus.done, TaskStatus.done, TaskStatus.review, TaskStatus.in_progress, TaskStatus.todo], 1),
    1: ([TaskStatus.done, TaskStatus.in_progress, TaskStatus.todo, TaskStatus.backlog], 1),
    2: ([TaskStatus.todo, TaskStatus.backlog, TaskStatus.backlog], 0),
}


def seed(db: Session) -> dict:
    """Idempotent seeding of demo users, requests, plans, projects and tasks."""
    created = {"users": 0, "requests": 0, "projects": 0, "tasks": 0}
    now = datetime.now(timezone.utc)

    users = {}
    for email, name, role, pwd in [
        ("admin@launchdesk.dev", "Ava Admin", UserRole.admin, "admin12345"),
        ("dev@launchdesk.dev", "Devon Member", UserRole.member, "member12345"),
        (DEMO_EMAIL, "Demo Viewer", UserRole.demo, DEMO_PASSWORD),
    ]:
        u = db.query(User).filter(User.email == email).first()
        if not u:
            u = User(email=email, name=name, role=role, password_hash=hash_password(pwd))
            db.add(u)
            db.flush()
            created["users"] += 1
        users[email] = u

    if db.query(BusinessRequest).count() == 0:
        for i, brief in enumerate(BRIEFS):
            req = BusinessRequest(**brief)
            db.add(req)
            db.flush()
            created["requests"] += 1
            plan_data = generate_plan(brief["description"])
            plan = AiPlan(request_id=req.id, summary=plan_data["summary"],
                          plan_json=json.dumps(plan_data), model_used=plan_data["model_used"],
                          approved=True, approved_by=users["admin@launchdesk.dev"].id)
            db.add(plan)
            req.status = RequestStatus.approved

            project = Project(name=f"{brief['company']} — Delivery",
                              description=brief["description"], client=brief["client_name"],
                              request_id=req.id, owner_id=users["admin@launchdesk.dev"].id,
                              due_date=now + timedelta(days=45 - i * 10))
            db.add(project)
            db.flush()
            created["projects"] += 1

            ms_map = {}
            for mi, mname in enumerate(plan_data["milestones"]):
                m = Milestone(project_id=project.id, name=mname, order_index=mi)
                db.add(m)
                ms_map[mname] = m
            db.flush()

            statuses, done_target = STATUS_PLAN[i]
            assignees = [users["admin@launchdesk.dev"], users["dev@launchdesk.dev"]]
            for ti, raw in enumerate(plan_data["tasks"][:7]):
                st = statuses[ti % len(statuses)]
                due = now + timedelta(days=(ti - 1) * 5)  # some overdue
                t = Task(
                    project_id=project.id, milestone_id=ms_map.get(raw["milestone"]).id,
                    title=raw["title"], description=raw["description"],
                    acceptance_criteria=raw["acceptance_criteria"],
                    priority=Priority(raw["priority"]), status=st,
                    assignee_id=assignees[ti % 2].id, estimate_hours=raw["estimate_hours"],
                    due_date=due, order_index=ti,
                )
                db.add(t)
                db.flush()
                created["tasks"] += 1
                if ti == 0:
                    db.add(Comment(task_id=t.id, author_id=assignees[0].id,
                                   body="Kickoff complete — scope confirmed with client."))
            project.progress = round(
                sum(1 for x in project.tasks if x.status == TaskStatus.done) /
                max(len(project.tasks), 1) * 100, 1)
            audit(db, users["admin@launchdesk.dev"], "demo.seed", "project", project.id, project.name)
        db.commit()

    return created


@router.post("/login", response_model=TokenOut)
def demo_login(body: LoginIn, db: Session = Depends(get_db)):
    """Seed data if needed, then log in as the read-only demo user."""
    _demo_enabled()
    seed(db)
    user = db.query(User).filter(User.email == DEMO_EMAIL).first()
    if not user:
        raise HTTPException(status.HTTP_500_INTERNAL_SERVER_ERROR, "Demo seed failed")
    audit(db, user, "demo.login", "user", user.id)
    db.commit()
    return TokenOut(access_token=create_token(user.id, user.role.value), user=UserOut.model_validate(user))


@router.post("/seed")
def reseed(db: Session = Depends(get_db)):
    """Development helper: ensure demo data exists."""
    _demo_enabled()
    return {"seeded": seed(db)}
