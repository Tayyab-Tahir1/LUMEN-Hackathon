"""M2: every REST route must declare a `response_model` and an explicit `operation_id`, so
openapi-typescript (a later session's TS codegen) gets stable, readable client function names
instead of FastAPI's auto-generated ones. WebSocket routes are exempt: FastAPI's
`APIRouter.websocket()` has no `operation_id` parameter at all and WebSocket endpoints are not part
of the OpenAPI schema in the first place -- there is nothing for a TS codegen tool to name there.
"""

from __future__ import annotations

from fastapi.routing import APIRoute

from lumen_sim.api.app import app


def _api_routes() -> list[APIRoute]:
    return [r for r in app.routes if isinstance(r, APIRoute)]


def test_every_rest_route_has_an_explicit_operation_id():
    missing = [f"{sorted(r.methods)} {r.path}" for r in _api_routes() if not r.operation_id]
    assert not missing, f"routes missing operation_id: {missing}"


def test_operation_ids_are_unique():
    ids = [r.operation_id for r in _api_routes()]
    duplicates = {i for i in ids if ids.count(i) > 1}
    assert not duplicates, f"duplicate operation_ids: {duplicates}"


def test_every_rest_route_has_a_response_model():
    # response_model defaults to None on APIRoute when the decorator didn't set one *and* the
    # endpoint's return annotation isn't usable as one. A 204 No Content route (DELETE /runs/{id})
    # is the one documented exception: it returns no body at all, so there is nothing to model.
    missing = [
        f"{sorted(r.methods)} {r.path}"
        for r in _api_routes()
        if r.response_model is None and r.status_code != 204
    ]
    assert not missing, f"routes missing response_model: {missing}"


def test_operation_ids_are_short_snake_case():
    for route in _api_routes():
        assert route.operation_id == route.operation_id.lower()
        assert " " not in route.operation_id
        assert len(route.operation_id) <= 40
