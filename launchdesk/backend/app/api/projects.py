"""Projects, milestones, tasks (Kanban) and comments."""
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.core.deps import AdminUser, TeamUser
from app.db import get_db
from app.models import Comment, Milestone, Project, Task, TaskStatus, User
from app.schemas import (
    CommentIn, CommentOut, MilestoneIn, MilestoneOut, ProjectCreateIn, ProjectOut,
    TaskCreateIn, TaskOut, TaskUpdateIn,
)
from app.services.events import audit, enqueue_webhooks

router = APIRouter(prefix="/api", tags=["projects & tasks"])


def _demo_readonly(user) -> None:
    if getattr(user, "role", None) is not None and user.role.value == "demo":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Demo account is read-only")


def recompute_progress(db: Session, project_id: int) -> float:
    tasks = db.query(Task).filter(Task.project_id == project_id).all()
    if not tasks:
        return 0.0
    done = sum(1 for t in tasks if t.status == TaskStatus.done)
    return round(done / len(tasks) * 100, 1)


# ---------- projects ----------
@router.get("/projects", response_model=list[ProjectOut])
def list_projects(db: Session = Depends(get_db), user: TeamUser = None):
    out = []
    for p in db.query(Project).order_by(Project.created_at.desc()).all():
        row = ProjectOut.model_validate(p)
        row.task_count = len(p.tasks)
        row.done_count = sum(1 for t in p.tasks if t.status == TaskStatus.done)
        out.append(row)
    return out


@router.post("/projects", response_model=ProjectOut, status_code=201)
def create_project(body: ProjectCreateIn, db: Session = Depends(get_db), user: AdminUser = None):
    _demo_readonly(user)
    p = Project(**body.model_dump(), owner_id=user.id)
    db.add(p)
    db.flush()
    audit(db, user, "project.created", "project", p.id, p.name)
    enqueue_webhooks(db, "project.created", {"project_id": p.id, "name": p.name})
    db.commit()
    return ProjectOut.model_validate(p)


@router.get("/projects/{project_id}", response_model=dict)
def get_project(project_id: int, db: Session = Depends(get_db), user: TeamUser = None):
    p = db.get(Project, project_id)
    if not p:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Project not found")
    return {
        "project": ProjectOut.model_validate(p).model_dump(),
        "milestones": [MilestoneOut.model_validate(m).model_dump()
                       for m in sorted(p.milestones, key=lambda m: m.order_index)],
        "tasks": [TaskOut.model_validate(t).model_dump()
                  for t in sorted(p.tasks, key=lambda t: (t.order_index, t.id))],
    }


@router.delete("/projects/{project_id}", status_code=204)
def delete_project(project_id: int, db: Session = Depends(get_db), user: AdminUser = None):
    _demo_readonly(user)
    p = db.get(Project, project_id)
    if not p:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Project not found")
    audit(db, user, "project.deleted", "project", project_id, p.name)
    db.delete(p)
    db.commit()


# ---------- milestones ----------
@router.post("/projects/{project_id}/milestones", response_model=MilestoneOut, status_code=201)
def add_milestone(project_id: int, body: MilestoneIn, db: Session = Depends(get_db), user: AdminUser = None):
    _demo_readonly(user)
    if not db.get(Project, project_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Project not found")
    m = Milestone(project_id=project_id, name=body.name.strip(),
                  order_index=len(db.query(Milestone).filter_by(project_id=project_id).all()))
    db.add(m)
    db.commit()
    return MilestoneOut.model_validate(m)


# ---------- tasks ----------
@router.get("/projects/{project_id}/tasks", response_model=list[TaskOut])
def list_tasks(project_id: int, db: Session = Depends(get_db), user: TeamUser = None):
    return [TaskOut.model_validate(t) for t in
            db.query(Task).filter(Task.project_id == project_id).order_by(Task.order_index, Task.id).all()]


@router.post("/projects/{project_id}/tasks", response_model=TaskOut, status_code=201)
def create_task(project_id: int, body: TaskCreateIn, db: Session = Depends(get_db), user: AdminUser = None):
    _demo_readonly(user)
    if not db.get(Project, project_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Project not found")
    t = Task(project_id=project_id, **body.model_dump())
    db.add(t)
    db.flush()
    audit(db, user, "task.created", "task", t.id, t.title)
    enqueue_webhooks(db, "task.created", {"task_id": t.id, "project_id": project_id})
    p = db.get(Project, project_id)
    p.progress = recompute_progress(db, project_id)
    db.commit()
    return TaskOut.model_validate(t)


@router.patch("/tasks/{task_id}", response_model=TaskOut)
def update_task(task_id: int, body: TaskUpdateIn, db: Session = Depends(get_db), user: TeamUser = None):
    _demo_readonly(user)
    t = db.get(Task, task_id)
    if not t:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Task not found")
    changes = body.model_dump(exclude_unset=True)
    if "assignee_id" in changes and changes["assignee_id"] is not None:
        if not db.get(User, changes["assignee_id"]):
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Assignee does not exist")
    old_status = t.status
    for k, v in changes.items():
        setattr(t, k, TaskStatus(v) if k == "status" else v)
    t.updated_at = datetime.now(timezone.utc)
    if "status" in changes and changes["status"] != old_status.value:
        audit(db, user, "task.status_changed", "task", t.id, f"{old_status.value} -> {changes['status']}")
        enqueue_webhooks(db, "task.status_changed",
                         {"task_id": t.id, "project_id": t.project_id,
                          "from": old_status.value, "to": changes["status"], "title": t.title})
    elif changes:
        audit(db, user, "task.updated", "task", t.id, ",".join(changes))
    db.get(Project, t.project_id).progress = recompute_progress(db, t.project_id)
    db.commit()
    return TaskOut.model_validate(t)


@router.delete("/tasks/{task_id}", status_code=204)
def delete_task(task_id: int, db: Session = Depends(get_db), user: AdminUser = None):
    _demo_readonly(user)
    t = db.get(Task, task_id)
    if not t:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Task not found")
    pid = t.project_id
    audit(db, user, "task.deleted", "task", task_id, t.title)
    db.delete(t)
    db.flush()
    db.get(Project, pid).progress = recompute_progress(db, pid)
    db.commit()


# ---------- comments ----------
@router.get("/tasks/{task_id}/comments", response_model=list[CommentOut])
def list_comments(task_id: int, db: Session = Depends(get_db), user: TeamUser = None):
    return [CommentOut.model_validate(c) for c in
            db.query(Comment).filter(Comment.task_id == task_id).order_by(Comment.created_at).all()]


@router.post("/tasks/{task_id}/comments", response_model=CommentOut, status_code=201)
def add_comment(task_id: int, body: CommentIn, db: Session = Depends(get_db), user: TeamUser = None):
    _demo_readonly(user)
    if not db.get(Task, task_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Task not found")
    c = Comment(task_id=task_id, author_id=user.id, body=body.body.strip())
    db.add(c)
    audit(db, user, "comment.added", "task", task_id)
    db.commit()
    return CommentOut.model_validate(c)
