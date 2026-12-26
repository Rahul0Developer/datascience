# 🚀 LaunchDesk

**AI-Assisted Business Request & Workflow Management Platform** — a full-stack SaaS
for small agencies: clients submit project requests through a public form, AI turns
plain-English briefs into structured tasks/milestones (with human approval), and the
team delivers through a Kanban board with signed webhooks, retries and audit logs.

| Layer | Tech |
| --- | --- |
| Frontend | Next.js 14 (App Router) · React · TypeScript · Tailwind CSS |
| Backend | Python · FastAPI · SQLAlchemy 2 · Pydantic v2 |
| Database | SQLite (dev) · PostgreSQL / Supabase (prod) |
| Auth | JWT bearer tokens · admin / member / demo roles (RBAC) |
| AI | Optional OpenAI-compatible LLM → structured JSON plan; heuristic fallback |
| Testing | pytest (26 tests) · GitHub Actions CI |

## Feature pillars

1. **Business dashboard** — stats, overdue work, team workload, activity feed.
2. **Projects & tasks** — Kanban drag-and-drop, milestones, priorities, due dates, comments, acceptance criteria.
3. **AI brief-to-task generator** — `POST /api/requests/{id}/generate-plan` produces validated, structured JSON; **an admin must approve** before tasks/project are created (`/approve`).
4. **Webhooks** — HMAC-SHA256 signed events (`X-LaunchDesk-Signature`), exponential-backoff retries (max 5), delivery log with manual retry, dead-letter state.
5. **Security & audit** — bcrypt-hashed passwords, short-lived JWTs, role checks on every mutation, server-side input validation, full audit trail (`/api/audit`), SSRF guard on webhook URLs, rate-limited public intake endpoint.

## Demo mode

Recruiters can explore without registering: click **“Try the live demo”** on the login
page (or `POST /api/demo/login`) → `demo@launchdesk.dev / demo123456`. The demo role is
**read-only** — all mutations are rejected server-side with 403. Seeded data includes
realistic requests, approved plans, projects and tasks.

## Run locally

```bash
# Backend  (http://localhost:8000/docs  → Swagger UI)
cd launchdesk/backend
cp .env.example .env
pip install -r requirements.txt
python -m pytest            # 26 tests
uvicorn app.main:app --reload

# Frontend (http://localhost:3000)
cd launchdesk/frontend
cp .env.example .env.local   # set NEXT_PUBLIC_API_URL
npm install
npm run dev
```

## Architecture

```
 Client ──▶ /intake (public form, rate-limited)
                    │ POST /api/public/requests
                    ▼
 Next.js (Vercel) ──▶ FastAPI (Render) ──▶ PostgreSQL (Supabase)
   dashboard          auth · RBAC · audit      ▲
   kanban             AI planner (LLM or      │
   admin/webhooks     heuristic fallback)     │
                     └─▶ webhook worker ──▶ customer endpoints
                          (HMAC-signed, retries w/ backoff)
```

## API

Interactive docs at `/docs` (Swagger) and `/redoc`. Key routes:

- `POST /api/auth/register|login`, `GET /api/auth/me`
- `POST /api/public/requests` — unauthenticated intake (rate-limited)
- `GET/POST /api/requests`, `POST /api/requests/{id}/generate-plan|approve|reject`
- `GET/POST /api/projects`, `PATCH/DELETE /api/tasks/{id}`, comments
- `GET /api/dashboard/stats`, `GET /api/audit`
- `GET/POST/DELETE /api/webhooks`, `GET /api/webhooks/deliveries`, `POST …/{id}/retry`
- `POST /api/demo/login`, `POST /api/demo/seed`

## Deployment (free tier)

1. **Database** — create a Supabase project, copy the *session pooler* URI into `DATABASE_URL` as `postgresql+psycopg://…` (`pip install psycopg[binary]` is included in that extra; tables auto-create on first boot).
2. **Backend** — push to GitHub, “New → Web Service” on Render using [`render.yaml`](./render.yaml); set `ENV=production`, a strong `SECRET_KEY`, real `DATABASE_URL`, and your Vercel URL in `CORS_ORIGINS`.
3. **Frontend** — import `launchdesk/frontend` into Vercel; set `NEXT_PUBLIC_API_URL` to the Render URL.
4. Free-tier notes: Render sleeps after 15 min (~1 min cold start); Supabase DB pauses after a week of inactivity — fine for a portfolio demo.

## Testing & CI

`pytest` covers auth/RBAC, workflow (request→plan→approve→kanban), AI planner validation,
webhook signing/backoff/dead-letter and the public intake rate limiter. GitHub Actions
([`.github/workflows/ci.yml`](../.github/workflows/ci.yml)) runs the backend suite plus
`tsc --noEmit` and `next build` on every push.

## Security notes / known limitations

- Secrets come only from environment variables; production boot fails if `SECRET_KEY` is default.
- JWTs are stored in localStorage (documented trade-off vs XSS; acceptable for this demo scope).
- Public-intake rate limiting is per-process in-memory; put a proxy/edge limiter in front in production.
- Webhook worker runs in-process; a dedicated queue (e.g. Redis + RQ) would be the next step at scale.
