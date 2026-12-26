"""FastAPI application entrypoint for LaunchDesk."""
import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import admin, auth, projects, public, requests as req_router, demo
from app.core.config import settings
from app.db import Base, engine
from app.services import webhook_worker

logging.basicConfig(level=logging.INFO)


@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(bind=engine)
    stop = asyncio.Event()
    task = asyncio.create_task(webhook_worker.worker_loop(stop))
    yield
    stop.set()
    await asyncio.wait_for(task, timeout=2)


app = FastAPI(
    title=settings.APP_NAME,
    version="1.0.0",
    description=(
        "AI-assisted business request & workflow management platform.\n\n"
        "**Flow:** client brief → intake → AI brief-to-task plan → human approval → "
        "project + Kanban tasks → webhooks + audit log → dashboard stats."
    ),
    lifespan=lifespan,
    docs_url="/docs",
    redoc_url="/redoc",
)

# Browsers never send credentials with a wildcard origin; avoid the invalid
# combination and keep it explicit instead.
_wildcard = "*" in settings.cors_origin_list
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=not _wildcard,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router)
app.include_router(public.router)
app.include_router(req_router.router)
app.include_router(projects.router)
app.include_router(admin.router)
app.include_router(demo.router)


@app.get("/api/health", tags=["meta"])
def health():
    return {"status": "ok", "app": settings.APP_NAME, "env": settings.ENV}
