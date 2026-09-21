"""POST /compare and GET /compare/{id}: one scenario, every controller side by side."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from lumen_sim.api.compare import CompareManager
from lumen_sim.api.rate_limit import rate_limit
from lumen_sim.api.registry import CONTROLLER_NAMES
from lumen_sim.api.schemas import CompareCreatedResponse, CompareStatusResponse
from lumen_sim.data.loaders import InvalidCityIdError
from lumen_sim.scenarios.applicability import ApplicabilityError

router = APIRouter(tags=["compare"])
manager = CompareManager()


class CreateCompareRequest(BaseModel):
    scenario_id: str
    max_ticks: int | None = Field(default=None, ge=1)
    city_id: str = Field(default="tallinn", description="which committed city pack to run on")


@router.post("/compare", response_model=CompareCreatedResponse, dependencies=[Depends(rate_limit)],
             operation_id="create_compare")
def create_compare(body: CreateCompareRequest) -> CompareCreatedResponse:
    try:
        run = manager.create(body.scenario_id, body.max_ticks, city_id=body.city_id)
    except KeyError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except InvalidCityIdError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ApplicabilityError as exc:
        raise HTTPException(status_code=422, detail=exc.reason) from exc
    return CompareCreatedResponse(compare_id=run.id, status=run.status, controllers=list(CONTROLLER_NAMES))


@router.get("/compare/{compare_id}", response_model=CompareStatusResponse, operation_id="get_compare")
def get_compare(compare_id: str) -> CompareStatusResponse:
    run = manager.get(compare_id)
    if run is None:
        raise HTTPException(status_code=404, detail=f"no compare run {compare_id}")
    return CompareStatusResponse(
        compare_id=run.id, scenario_id=run.scenario_id, status=run.status, error=run.error,
        results=run.results or None,
    )
