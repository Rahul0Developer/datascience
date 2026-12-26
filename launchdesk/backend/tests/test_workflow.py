"""End-to-end workflow: brief -> AI plan -> approval -> project -> kanban -> audit."""
from tests.conftest import auth

BRIEF = ("I need a website for my restaurant with online reservations, an admin panel "
         "and customer notifications.")


def _new_request(client, token) -> int:
    r = client.post("/api/requests", headers=auth(token), json={
        "client_name": "Sofia Marino", "client_email": "sofia@example.com",
        "company": "Bella Vista", "budget_range": "$5k-$10k", "description": BRIEF})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def test_intake_validation(client, admin_token):
    # too-short description rejected
    r = client.post("/api/requests", headers=auth(admin_token), json={
        "client_name": "X Y", "client_email": "x@e.com", "description": "short"})
    assert r.status_code == 422
    # invalid email rejected
    r = client.post("/api/requests", headers=auth(admin_token), json={
        "client_name": "XY", "client_email": "not-an-email", "description": BRIEF})
    assert r.status_code == 422


def test_full_workflow(client, admin_token):
    rid = _new_request(client, admin_token)

    # Plan generation produces structured tasks
    plan = client.post(f"/api/requests/{rid}/generate-plan", headers=auth(admin_token)).json()
    assert len(plan["tasks"]) >= 5
    assert plan["approved"] is False
    titles = " ".join(t["title"].lower() for t in plan["tasks"])
    assert "reservation" in titles and "admin" in titles and "notification" in titles
    for t in plan["tasks"]:
        assert t["priority"] in ("low", "medium", "high", "critical")
        assert t["acceptance_criteria"]

    # Cannot approve without a plan? (covered below) — now approve as admin
    r = client.post(f"/api/requests/{rid}/approve", headers=auth(admin_token))
    assert r.status_code == 200
    pid = r.json()["project_id"]
    assert r.json()["tasks_created"] == len(plan["tasks"])

    # Double approval blocked
    assert client.post(f"/api/requests/{rid}/approve", headers=auth(admin_token)).status_code == 409

    # Project exists with milestones + tasks
    proj = client.get(f"/api/projects/{pid}", headers=auth(admin_token)).json()
    assert len(proj["milestones"]) >= 2
    assert len(proj["tasks"]) == len(plan["tasks"])

    # Kanban move: backlog -> in_progress -> done
    tid = proj["tasks"][0]["id"]
    r = client.patch(f"/api/tasks/{tid}", headers=auth(admin_token), json={"status": "in_progress"})
    assert r.json()["status"] == "in_progress"
    client.patch(f"/api/tasks/{tid}", headers=auth(admin_token), json={"status": "done"})

    # Progress recomputed
    proj = client.get(f"/api/projects/{pid}", headers=auth(admin_token)).json()
    assert proj["project"]["progress"] > 0

    # Audit trail recorded status change
    logs = client.get("/api/audit", headers=auth(admin_token)).json()
    actions = [l["action"] for l in logs]
    assert "task.status_changed" in actions
    assert "request.approved" in actions


def test_member_cannot_approve_plan(client, member_token, admin_token):
    rid = _new_request(client, admin_token)
    client.post(f"/api/requests/{rid}/generate-plan", headers=auth(admin_token))
    r = client.post(f"/api/requests/{rid}/approve", headers=auth(member_token))
    assert r.status_code == 403


def test_approve_without_plan_fails(client, admin_token):
    rid = _new_request(client, admin_token)
    assert client.post(f"/api/requests/{rid}/approve", headers=auth(admin_token)).status_code == 422


def test_comments_and_task_crud(client, admin_token):
    rid = _new_request(client, admin_token)
    client.post(f"/api/requests/{rid}/generate-plan", headers=auth(admin_token))
    pid = client.post(f"/api/requests/{rid}/approve", headers=auth(admin_token)).json()["project_id"]

    t = client.post(f"/api/projects/{pid}/tasks", headers=auth(admin_token), json={
        "title": "Manual QA task", "estimate_hours": 3, "priority": "high"}).json()
    assert t["status"] == "backlog"

    c = client.post(f"/api/tasks/{t['id']}/comments", headers=auth(admin_token),
                    json={"body": "Looks good to me!"}).json()
    assert c["body"] == "Looks good to me!"
    assert len(client.get(f"/api/tasks/{t['id']}/comments", headers=auth(admin_token)).json()) == 1

    assert client.delete(f"/api/tasks/{t['id']}", headers=auth(admin_token)).status_code == 204


def test_dashboard_stats(client, admin_token):
    s = client.get("/api/dashboard/stats", headers=auth(admin_token)).json()
    assert s["total_projects"] >= 1
    assert s["total_tasks"] >= 1
    assert set(s["status_breakdown"]) == {"backlog", "todo", "in_progress", "review", "done"}
    assert 0 <= s["completion_rate"] <= 100
