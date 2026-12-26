"""AI Brief-to-Task Generator.

Converts a plain-English business request into a structured plan
(milestones, tasks, priorities, acceptance criteria).

Strategy:
  1. If LLM_API_KEY is configured, call an OpenAI-compatible chat API
     with JSON mode and a strict prompt; validate with Pydantic.
  2. Otherwise (or on failure) fall back to a deterministic rule-based
     keyword analyzer so the feature always works — including offline.

Human approval is REQUIRED before any tasks are created (see api/requests.py).
"""
import json
import re
import urllib.request

from app.core.config import settings
from app.schemas import PlanOut, TaskPlanItem

KEYWORD_FEATURES: list[tuple[tuple[str, ...], str, str, str, float]] = [
    # (keywords, task title, acceptance criteria, milestone, hours)
    (("website", "site", "landing", "web page", "homepage"),
     "Design & build marketing website",
     "Responsive pages, brand colors, SEO meta tags, Lighthouse score > 90.",
     "Foundation", 24),
    (("reservation", "booking", "book"),
     "Implement online reservation system",
     "Customers can reserve a slot; double-booking prevented; confirmation email sent.",
     "Core Features", 32),
    (("notification", "email", "sms", "reminder", "whatsapp"),
     "Customer notification pipeline",
     "Transactional emails/SMS triggered by events; delivery logs visible to admins.",
     "Core Features", 16),
    (("admin", "dashboard", "panel", "back office", "cms"),
     "Build admin panel with role-based access",
     "Staff can log in, manage content/orders; permissions enforced server-side.",
     "Admin & Ops", 28),
    (("payment", "checkout", "order", "ecommerce", "e-commerce", "shop", "cart"),
     "Payment & checkout integration",
     "Secure card processing via PSP; refunds supported; receipts emailed.",
     "Core Features", 32),
    (("menu", "catalog", "product", "inventory"),
     "Content/catalog management module",
     "Items CRUD with images, categories and availability toggles.",
     "Core Features", 20),
    (("mobile", "app", "responsive", "pwa"),
     "Mobile experience pass",
     "Touch-friendly UI; key flows usable on 360px screens.",
     "Polish", 16),
    (("auth", "login", "signup", "account", "register"),
     "User accounts & authentication",
     "Email/password signup, password reset, session security headers.",
     "Foundation", 20),
    (("seo", "analytics", "tracking", "marketing"),
     "SEO baseline & analytics",
     "Sitemap, robots.txt, GA4 events for conversion points.",
     "Launch", 8),
    (("design", "brand", "logo", "ui"),
     "Visual design system",
     "Component library, typography/color tokens, Figma handoff.",
     "Foundation", 16),
]

ALWAYS_TASKS: list[tuple[str, str, str, float, str]] = [
    ("Project discovery & requirements sign-off",
     "Documented scope agreed with client; open questions resolved.",
     "Planning", 8, "high"),
    ("QA & regression testing",
     "All acceptance criteria verified on staging; critical bugs at zero.",
     "Launch", 16, "high"),
    ("Deployment & handover",
     "Production deploy, environment docs, client training session completed.",
     "Launch", 12, "medium"),
]


def _rule_based_plan(description: str) -> dict:
    text = description.lower()
    matched = []
    for keywords, title, ac, milestone, hours in KEYWORD_FEATURES:
        if any(k in text for k in keywords):
            priority = "high" if keywords[0] in ("website", "reservation", "payment") else "medium"
            matched.append(TaskPlanItem(
                title=title, description=f"Derived from requirement keywords: {', '.join(keywords[:3])}.",
                acceptance_criteria=ac, priority=priority, milestone=milestone, estimate_hours=hours,
            ))
    if not matched:
        matched.append(TaskPlanItem(
            title="Requirements workshop & solution proposal",
            description="Schedule a call to clarify scope before estimating.",
            acceptance_criteria="Written proposal delivered to client.",
            priority="high", milestone="Planning", estimate_hours=8,
        ))
    for title, ac, milestone, hours, prio in ALWAYS_TASKS:
        matched.append(TaskPlanItem(title=title, description="", acceptance_criteria=ac,
                                    priority=prio, milestone=milestone, estimate_hours=hours))
    milestones = list(dict.fromkeys([t.milestone for t in matched]))
    summary_bits = ["Generated a phased plan from the brief."]
    if matched:
        summary_bits.append(f"{len(matched)} tasks across {len(milestones)} milestones.")
    return {
        "summary": " ".join(summary_bits),
        "model_used": "rule-based-v1",
        "milestones": milestones,
        "tasks": [t.model_dump() for t in matched],
    }


def _llm_plan(description: str) -> dict | None:
    """Call an OpenAI-compatible endpoint with JSON output; None on any failure."""
    prompt = (
        "You are a senior software project manager. Convert the client brief below into a "
        "delivery plan. Return STRICT JSON with keys: summary (string), milestones (array of "
        "strings), tasks (array of objects with keys title, description, acceptance_criteria, "
        "priority one of low|medium|high|critical, milestone, estimate_hours number). "
        "5-15 tasks. Brief:\n\n" + description[:6000]
    )
    body = json.dumps({
        "model": settings.LLM_MODEL,
        "messages": [{"role": "user", "content": prompt}],
        "temperature": 0.2,
        "response_format": {"type": "json_object"},
    }).encode()
    req = urllib.request.Request(
        settings.LLM_BASE_URL.rstrip("/") + "/chat/completions",
        data=body, method="POST",
        headers={"Content-Type": "application/json",
                 "Authorization": f"Bearer {settings.LLM_API_KEY}"},
    )
    try:
        with urllib.request.urlopen(req, timeout=45) as resp:
            data = json.loads(resp.read())
        content = json.loads(data["choices"][0]["message"]["content"])
        plan = PlanOut(summary=content["summary"], model_used=f"llm:{settings.LLM_MODEL}",
                       approved=False, milestones=content["milestones"],
                       tasks=[TaskPlanItem(**t) for t in content["tasks"]])
        return plan.model_dump()
    except Exception:
        return None


def generate_plan(description: str) -> dict:
    """Entry point: LLM when configured, deterministic fallback otherwise."""
    if settings.LLM_API_KEY:
        result = _llm_plan(description)
        if result:
            return result
    return _rule_based_plan(description)
