"""Pilot integration endpoints (docs/briefs/S8-lumen-pilot.md deliverables 3 & 4): bring-your-data
CSV import (validate -> merge over the OSM baseline -> diff) and the exercise/after-action report
(PDF + JSON) for a completed run. This is the one new router the brief adds; it is registered in
`api.app`. `routes_misc.py`'s `/cities`, `/weather/{city}` etc. now discover every committed city
pack (`data.loaders.available_city_ids`, fix round 1 Phase B item 13) rather than gating on a
hardcoded tuple, so Helsinki/Valencia are listed there too, not just importable here.
"""

from __future__ import annotations

import tempfile
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse, Response

from lumen_sim.api.rate_limit import rate_limit
from lumen_sim.api.routes_runs import manager as run_manager
from lumen_sim.data.loaders import load_city
from lumen_sim.domain import City
from lumen_sim.imports import MAX_UPLOAD_BYTES, import_history, merge_rows, parse_csv
from lumen_sim.imports.models import ROW_MODELS
from lumen_sim.report import build_json, build_report_data, render_pdf

router = APIRouter(tags=["pilot"])

TEMPLATES_DIR = Path(__file__).resolve().parents[2] / "data" / "templates"


def _require_city(city_id: str) -> City:
    try:
        return load_city(city_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


def _require_known_kind(kind: str) -> None:
    if kind not in ROW_MODELS:
        raise HTTPException(
            status_code=404, detail=f"unknown import kind '{kind}'; known kinds: {sorted(ROW_MODELS)}"
        )


async def _read_bounded_csv_body(request: Request) -> bytes:
    """Async dependency: rejects on a too-large `Content-Length` before reading anything, then
    streams the body with a running total so a chunked-encoded request with no (or a lying)
    `Content-Length` header still can't force buffering an unbounded amount of memory (fix round 1
    item 5 -- the previous version called `await request.body()` first and only checked its length
    afterward, i.e. after Starlette had already buffered the whole thing).

    Reading the ASGI body is unavoidably async; keeping that in its own dependency (rather than in
    the path function) is what lets `import_city_data` itself be a plain sync `def` -- its own
    work (CSV parsing, file-system merge) is blocking, and a sync `def` endpoint runs in FastAPI's
    threadpool instead of blocking the event loop for every other in-flight request.
    """
    content_type = request.headers.get("content-type", "")
    if not content_type.startswith("text/csv"):
        raise HTTPException(
            status_code=415, detail=f"expected Content-Type: text/csv, got '{content_type or '(none)'}'"
        )

    content_length = request.headers.get("content-length")
    if content_length is not None and content_length.isdigit() and int(content_length) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail=f"upload exceeds the {MAX_UPLOAD_BYTES} byte cap")

    chunks: list[bytes] = []
    total = 0
    async for chunk in request.stream():
        total += len(chunk)
        if total > MAX_UPLOAD_BYTES:
            raise HTTPException(status_code=413, detail=f"upload exceeds the {MAX_UPLOAD_BYTES} byte cap")
        chunks.append(chunk)
    return b"".join(chunks)


@router.get("/templates/{kind}", operation_id="get_import_template")
def get_import_template(kind: str) -> Response:
    _require_known_kind(kind)
    path = TEMPLATES_DIR / f"{kind}.csv"
    if not path.exists():
        raise HTTPException(status_code=404, detail=f"no template file for '{kind}'")
    return Response(
        content=path.read_bytes(),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{kind}.csv"'},
    )


@router.post(
    "/cities/{city_id}/imports/{kind}", dependencies=[Depends(rate_limit)], operation_id="import_city_data"
)
def import_city_data(city_id: str, kind: str, content: bytes = Depends(_read_bounded_csv_body)) -> dict:
    """Validates and merges an uploaded CSV (docs/DATA.md / sim/data/templates/README.md). A
    row-level validation failure returns 422 with every bad row's error, not just the first --
    the caller fixes and re-uploads the whole file, nothing is partially merged on a 422.

    Takes the CSV as the raw request body (`Content-Type: text/csv`, e.g. `curl --data-binary
    @file.csv`) rather than a multipart form field: `python-multipart` (FastAPI's `UploadFile`
    dependency) is not installed and the brief asks not to add a dependency without checking
    first -- see docs/INTEGRATION.md for the one-line multipart upgrade if that's added later.
    Content-Type/size checks and the async body read happen in `_read_bounded_csv_body` (a
    `Depends`, necessarily async); this function itself is a plain sync `def` so its own blocking
    work (CSV parsing, the file-system merge) runs in FastAPI's threadpool, not the event loop.
    """
    city = _require_city(city_id)
    _require_known_kind(kind)

    result = parse_csv(kind, content)
    if not result.ok:
        return JSONResponse(
            status_code=422,
            content={
                "ok": False,
                "kind": kind,
                "errors": [{"row": e.row, "message": e.message} for e in result.errors],
            },
        )

    diff = merge_rows(city_id, kind, result.valid_rows, city=city)
    return {
        "ok": True,
        "kind": kind,
        "rows_imported": len(result.valid_rows),
        "added": diff.added,
        "retiered": diff.retiered,
        "unmatched": diff.unmatched,
    }


@router.get("/cities/{city_id}/imports", operation_id="get_city_import_history")
def get_city_import_history(city_id: str, limit: int = 50) -> dict:
    _require_city(city_id)
    return {"city_id": city_id, "history": import_history(city_id, limit=limit)}


def _completed_run(run_id: str):
    run = run_manager.get(run_id)
    if run is None:
        raise HTTPException(status_code=404, detail=f"no run {run_id}")
    if run.status != "completed":
        raise HTTPException(
            status_code=409, detail=f"run '{run_id}' is not completed yet (status={run.status})"
        )
    return run


@router.get(
    "/runs/{run_id}/report.json", dependencies=[Depends(rate_limit)], operation_id="get_run_report_json"
)
def get_run_report_json(run_id: str) -> dict:
    run = _completed_run(run_id)
    try:
        return build_json(build_report_data(run))
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.get(
    "/runs/{run_id}/report.pdf", dependencies=[Depends(rate_limit)], operation_id="get_run_report_pdf"
)
def get_run_report_pdf(run_id: str) -> Response:
    run = _completed_run(run_id)
    try:
        data = build_report_data(run)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc

    with tempfile.TemporaryDirectory() as tmp_dir:
        out_path = render_pdf(data, Path(tmp_dir) / f"report-{run_id}.pdf")
        pdf_bytes = out_path.read_bytes()

    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="report-{run_id}.pdf"'},
    )
