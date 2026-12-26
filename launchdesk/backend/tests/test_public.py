def test_public_intake_no_auth_and_rate_limit(client):
    """Public form works without a token; repeat abuse gets 429."""
    from app.api import public as public_mod

    public_mod._hits.clear()  # isolate from other tests sharing the module state
    payload = {
        "client_name": "Rosa Delgado",
        "client_email": "rosa@tacomia.example",
        "company": "Taco Mia",
        "budget_range": "$3k-$6k",
        "description": (
            "We need an online ordering page for our taco restaurant with delivery "
            "zones, card payments and WhatsApp order confirmations to the kitchen."
        ),
    }
    r = client.post("/api/public/requests", json=payload)
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["status"] == "new"
    assert body["has_plan"] is False

    # validation still applies
    bad = client.post("/api/public/requests", json={**payload, "client_email": "not-an-email"})
    assert bad.status_code == 422

    # sliding-window rate limit: 5 per minute per IP
    ok = 0
    for _ in range(10):
        rr = client.post("/api/public/requests", json=payload)
        if rr.status_code == 201:
            ok += 1
        else:
            assert rr.status_code == 429
    assert ok <= public_mod._MAX_PER_WINDOW - 1  # one already consumed above
    public_mod._hits.clear()
