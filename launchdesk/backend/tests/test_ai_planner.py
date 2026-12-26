"""Unit tests for the brief-to-task generator (deterministic fallback path)."""
from app.schemas import TaskPlanItem
from app.services.ai_planner import _rule_based_plan, generate_plan


def test_restaurant_brief_produces_structured_plan():
    plan = _rule_based_plan(
        "I need a website for my restaurant with online reservations, an admin panel "
        "and customer notifications."
    )
    assert plan["model_used"] == "rule-based-v1"
    titles = " ".join(t["title"].lower() for t in plan["tasks"])
    assert "reservation" in titles
    assert "admin" in titles
    assert "notification" in titles
    # every task is schema-valid
    for t in plan["tasks"]:
        item = TaskPlanItem(**t)
        assert item.priority in ("low", "medium", "high", "critical")
        assert 0.5 <= item.estimate_hours <= 200
    # milestones are unique and cover all tasks
    assert plan["milestones"] == list(dict.fromkeys(plan["milestones"]))
    assert set(t["milestone"] for t in plan["tasks"]) <= set(plan["milestones"])


def test_vague_brief_falls_back_to_discovery_task():
    plan = _rule_based_plan("We would like some kind of help with our business idea.")
    assert any("discovery" in t["title"].lower() for t in plan["tasks"])
    assert len(plan["tasks"]) >= 3  # discovery + always-tasks


def test_generate_plan_without_llm_key_is_deterministic():
    """With no LLM_API_KEY configured, output must be stable across calls."""
    brief = "An e-commerce shop with checkout, payments and inventory management."
    a, b = generate_plan(brief), generate_plan(brief)
    assert a == b


def test_empty_description_still_returns_valid_plan():
    plan = _rule_based_plan("")
    assert plan["tasks"]
    assert all(t["title"] for t in plan["tasks"])
