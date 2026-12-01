from fastapi.testclient import TestClient

from ks_api.api.internal.app import make_internal_app


def test_warmup_routes_are_registered_in_real_internal_app() -> None:
    app = make_internal_app()
    with TestClient(app) as client:
        response = client.get("/openapi.json")
        assert response.status_code == 200
        paths = response.json()["paths"]

    assert "/v3/warmup/programs/enroll" in paths
    assert "/v3/warmup/programs/evaluate" in paths
    assert "/v3/warmup/programs/handoff/begin" in paths
    assert "/v3/warmup/programs/handoff/drain" in paths
    assert "/v3/warmup/programs/handoff/complete" in paths
    assert "/v3/warmup/programs/detach" in paths
    assert "/v3/warmup/episodes/due" in paths
    assert "/v3/warmup/episodes/plan" in paths
    assert "/v3/warmup/episodes/actions/admit" in paths
    assert "/v3/warmup/episodes/actions/submitted" in paths
    assert "/v3/warmup/episodes/actions/outcome" in paths
    assert "/v3/warmup/targets" in paths
    assert "/v3/warmup/knowledge/approved" in paths
    assert "/v3/warmup/programs/models" in paths
    assert "/v3/warmup/programs/{account_id}/models" in paths
    assert "/v3/warmup/episodes/incoming" in paths
    assert "/v3/warmup/conversations/one-shot" in paths
    assert "/v3/warmup/episodes/noop" in paths
    assert "/v3/warmup/actions/unknown" in paths
    assert "/v3/warmup/actions/reconcile" in paths
    assert "/v3/warmup/targets/observations" in paths
