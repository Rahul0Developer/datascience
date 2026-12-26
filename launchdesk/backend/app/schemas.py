"""Pydantic v2 schemas (input validation + output serialization)."""
from datetime import datetime
from typing import Literal, Optional
from urllib.parse import urlparse

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator
from typing import Annotated

EmailStr = Annotated[str, StringConstraints(pattern=r"^[^@\s]+@[^@\s]+\.[A-Za-z]{2,}$")]

PriorityLit = Literal["low", "medium", "high", "critical"]
TaskStatusLit = Literal["backlog", "todo", "in_progress", "review", "done"]
RequestStatusLit = Literal["new", "under_review", "planned", "approved", "rejected"]


class ORMModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# ---------- auth ----------
class RegisterIn(BaseModel):
    email: EmailStr
    name: str = Field(min_length=2, max_length=120)
    password: str = Field(min_length=8, max_length=128)

    @field_validator("password")
    @classmethod
    def strong_password(cls, v: str) -> str:
        if not any(c.isdigit() for c in v):
            raise ValueError("password must contain at least one digit")
        return v


class LoginIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class UserOut(ORMModel):
    id: int
    email: EmailStr
    name: str
    role: str
    created_at: datetime


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut


# ---------- requests ----------
class RequestCreateIn(BaseModel):
    client_name: str = Field(min_length=2, max_length=160)
    client_email: EmailStr
    company: str = Field(default="", max_length=160)
    budget_range: str = Field(default="", max_length=80)
    description: str = Field(min_length=20, max_length=8000)


class TaskPlanItem(BaseModel):
    title: str = Field(min_length=3, max_length=255)
    description: str = Field(default="", max_length=4000)
    acceptance_criteria: str = Field(default="", max_length=4000)
    priority: PriorityLit = "medium"
    milestone: str = Field(default="Delivery", max_length=200)
    estimate_hours: float = Field(default=4, ge=0.5, le=200)


class PlanOut(BaseModel):
    summary: str
    model_used: str
    approved: bool
    milestones: list[str]
    tasks: list[TaskPlanItem]


class RequestOut(ORMModel):
    id: int
    client_name: str
    client_email: EmailStr
    company: str
    budget_range: str
    description: str
    status: RequestStatusLit
    created_at: datetime
    has_plan: bool = False
    project_id: Optional[int] = None


# ---------- projects / tasks ----------
class ProjectCreateIn(BaseModel):
    name: str = Field(min_length=2, max_length=200)
    description: str = Field(default="", max_length=8000)
    client: str = Field(default="", max_length=160)


class ProjectOut(ORMModel):
    id: int
    name: str
    description: str
    client: str
    progress: float
    created_at: datetime
    task_count: int = 0
    done_count: int = 0


class MilestoneIn(BaseModel):
    name: str = Field(min_length=2, max_length=200)


class MilestoneOut(ORMModel):
    id: int
    name: str
    order_index: int
    completed: bool


class TaskCreateIn(BaseModel):
    title: str = Field(min_length=3, max_length=255)
    description: str = Field(default="", max_length=4000)
    acceptance_criteria: str = Field(default="", max_length=4000)
    priority: PriorityLit = "medium"
    milestone_id: Optional[int] = None
    assignee_id: Optional[int] = None
    estimate_hours: float = Field(default=4, ge=0.5, le=200)
    due_date: Optional[datetime] = None


class TaskUpdateIn(BaseModel):
    title: Optional[str] = Field(default=None, min_length=3, max_length=255)
    description: Optional[str] = Field(default=None, max_length=4000)
    acceptance_criteria: Optional[str] = Field(default=None, max_length=4000)
    status: Optional[TaskStatusLit] = None
    priority: Optional[PriorityLit] = None
    assignee_id: Optional[int] = None
    estimate_hours: Optional[float] = Field(default=None, ge=0.5, le=200)
    due_date: Optional[datetime] = None
    order_index: Optional[int] = None


class TaskOut(ORMModel):
    id: int
    project_id: int
    milestone_id: Optional[int]
    title: str
    description: str
    acceptance_criteria: str
    status: TaskStatusLit
    priority: PriorityLit
    assignee_id: Optional[int]
    estimate_hours: float
    due_date: Optional[datetime]
    order_index: int
    updated_at: datetime


class CommentIn(BaseModel):
    body: str = Field(min_length=1, max_length=4000)


class CommentOut(ORMModel):
    id: int
    task_id: int
    author_id: int
    body: str
    created_at: datetime


# ---------- webhooks ----------
class WebhookIn(BaseModel):
    url: str = Field(min_length=10, max_length=500)
    events: str = Field(default="*", max_length=500)

    @field_validator("url")
    @classmethod
    def valid_http_url(cls, v: str) -> str:
        parsed = urlparse(v)
        if parsed.scheme not in ("http", "https") or not parsed.hostname:
            raise ValueError("url must be a valid http(s) URL with a host")
        return v


class WebhookOut(ORMModel):
    id: int
    url: str
    events: str
    active: bool
    secret: str
    created_at: datetime


class DeliveryOut(ORMModel):
    id: int
    endpoint_id: int
    event: str
    attempt: int
    status_code: Optional[int]
    state: str
    created_at: datetime


# ---------- audit ----------
class AuditOut(ORMModel):
    id: int
    actor_email: str
    action: str
    entity_type: str
    entity_id: Optional[int]
    detail: str
    created_at: datetime


# ---------- dashboard ----------
class DashboardStats(BaseModel):
    total_projects: int
    active_projects: int
    pending_requests: int
    total_tasks: int
    done_tasks: int
    overdue_tasks: int
    completion_rate: float
    workload: list[dict]
    status_breakdown: dict[str, int]
    recent_activity: list[AuditOut]
