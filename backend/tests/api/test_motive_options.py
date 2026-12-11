def test_motive_options_expose_only_choices(client):
    response = client.get("/api/v1/cases/case_001/motive-options")
    assert response.status_code == 200
    data = response.json()["data"]
    assert data["count"] == 4
    assert all(set(option) == {"motive_id", "text"} for option in data["items"])
    assert "accepted_motive_ids" not in str(data)
