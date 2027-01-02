"""Cross-cutting HTTP behaviour: envelope, errors, headers, CORS, docs."""

from __future__ import annotations

from .conftest import API, err, ok


def test_request_id_is_generated_or_reused_when_safe(client):
    generated = client.get(f"{API}/health").headers["x-request-id"]
    assert generated.startswith("req_")
    supplied = client.get(f"{API}/health", headers={"X-Request-ID": "trace-12345678"})
    assert supplied.headers["x-request-id"] == "trace-12345678"
    unsafe = client.get(f"{API}/health", headers={"X-Request-ID": "bad id<script>"})
    assert unsafe.headers["x-request-id"].startswith("req_")


def test_unknown_route_wrong_method_and_bad_json_use_the_envelope(client):
    err(client.get(f"{API}/nope"), 404, "ROUTE_NOT_FOUND")
    err(client.put(f"{API}/cases"), 405, "METHOD_NOT_ALLOWED")
    err(
        client.post(f"{API}/sessions", content=b"{bad", headers={"content-type": "application/json"}),
        400,
        "INVALID_JSON",
    )


def test_oversized_body_is_refused(client):
    body = b'{"case_id": "' + b"x" * 20_000 + b'"}'
    err(
        client.post(f"{API}/sessions", content=body, headers={"content-type": "application/json"}),
        413,
        "PAYLOAD_TOO_LARGE",
    )


def test_unexpected_exception_is_a_safe_500(client, monkeypatch):
    registry = client.app.state.container.registry

    def boom():
        raise RuntimeError("secret internal detail")

    monkeypatch.setattr(registry, "all", boom)
    response = client.get(f"{API}/cases")
    err(response, 500, "INTERNAL_ERROR")
    assert "secret internal detail" not in response.text


def test_security_and_cache_headers(client):
    response = client.get(f"{API}/health")
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["x-content-type-options"] == "nosniff"


def test_cors_only_for_configured_origins(client):
    allowed = client.get(f"{API}/health", headers={"Origin": "http://frontend.test"})
    assert allowed.headers["access-control-allow-origin"] == "http://frontend.test"
    denied = client.get(f"{API}/health", headers={"Origin": "http://evil.test"})
    assert "access-control-allow-origin" not in denied.headers
    error = client.get(f"{API}/nope", headers={"Origin": "http://frontend.test"})
    assert error.headers["access-control-allow-origin"] == "http://frontend.test"


def test_openapi_lists_every_endpoint_and_can_be_disabled(client, make_client):
    paths = set(ok_paths(client))
    expected = {
        "/health", "/health/ready", "/cases", "/cases/{case_id}", "/cases/{case_id}/facts",
        "/cases/{case_id}/motive-options",
        "/cases/{case_id}/suspects", "/cases/{case_id}/timeline", "/cases/{case_id}/clues",
        "/cases/{case_id}/motive-options",
        "/sessions", "/sessions/{session_id}", "/sessions/{session_id}/history",
        "/sessions/{session_id}/suspects",
        "/sessions/{session_id}/progress", "/sessions/{session_id}/clues",
        "/sessions/{session_id}/clues/{clue_id}/discover", "/sessions/{session_id}/evidence",
        "/sessions/{session_id}/dialogue", "/sessions/{session_id}/dialogue/stream",
        "/sessions/{session_id}/progression",
        "/sessions/{session_id}/unlocks",
        "/sessions/{session_id}/interviews/{suspect_id}/complete",
        "/sessions/{session_id}/notes", "/sessions/{session_id}/board", "/sessions/{session_id}/accuse",
        "/sessions/{session_id}/resolution",
    }
    assert {API + p for p in expected} == paths

    no_docs = make_client(enable_docs=False)
    err(no_docs.get(f"{API}/openapi.json"), 404, "ROUTE_NOT_FOUND")


def ok_paths(client):
    response = client.get(f"{API}/openapi.json")
    assert response.status_code == 200
    return response.json()["paths"].keys()


def test_session_state_hides_internal_fields(client):
    sid = ok(client.post(f"{API}/sessions", json={"case_id": "case_001"}), 201)["session_id"]
    state = ok(client.get(f"{API}/sessions/{sid}"))
    for internal in ("completed_objective_ids", "dialogue_session_ids", "schema_version"):
        assert internal not in state
