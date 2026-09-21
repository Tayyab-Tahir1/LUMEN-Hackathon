"""CSV -> validated rows, with row-level errors instead of a single failure for the whole file.

Pydantic's lax mode already coerces numeric-looking CSV strings (`"900"` -> `900.0`) and common
boolean spellings (`"true"`/`"1"`/`"yes"`) for free; the only preprocessing needed here is turning
a blank CSV cell (`""`) into `None` so an optional field is actually treated as absent rather than
failing float/bool coercion on an empty string.
"""

from __future__ import annotations

import csv
import io
from dataclasses import dataclass, field
from typing import Any

from pydantic import BaseModel, ValidationError

from lumen_sim.imports.models import ROW_MODELS

MAX_UPLOAD_BYTES = 2 * 1024 * 1024  # 2 MB, matches the brief's upload size cap
MAX_ROWS_PER_IMPORT = 5_000
MAX_ERRORS_REPORTED = 200


@dataclass(frozen=True)
class RowError:
    row: int  # 1-indexed, matching a spreadsheet's row number (header is row 1)
    message: str


@dataclass(frozen=True)
class ValidationResult:
    kind: str
    valid_rows: list[BaseModel] = field(default_factory=list)
    errors: list[RowError] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.errors


def _blank_to_none(row: dict[str, str]) -> dict[str, Any]:
    return {key: (value.strip() if value and value.strip() else None) for key, value in row.items()}


def _extra_column_count(raw_row: dict) -> int:
    """`csv.DictReader` puts a row's extra values (more fields than the header) under key `None`
    as a list (its `restkey` default) rather than raising -- `_blank_to_none`'s `value.strip()`
    would then crash with `AttributeError: 'list' object has no attribute 'strip'`. Returns 0 for
    a normal row so the caller can branch on truthiness."""
    overflow = raw_row.get(None)
    return len(overflow) if isinstance(overflow, list) else 0


def parse_csv(kind: str, content: bytes) -> ValidationResult:
    """Parses `content` (raw CSV bytes) as `kind` (one of `imports.models.ROW_MODELS`).

    Every row is validated independently: one bad row does not stop the rest from being read, so
    the caller can report exactly which rows need fixing rather than rejecting the whole file.
    """
    if kind not in ROW_MODELS:
        raise KeyError(f"unknown import kind '{kind}'; known kinds: {sorted(ROW_MODELS)}")
    row_model = ROW_MODELS[kind]

    if len(content) > MAX_UPLOAD_BYTES:
        return ValidationResult(
            kind=kind,
            errors=[RowError(row=0, message=f"file exceeds the {MAX_UPLOAD_BYTES} byte upload cap")],
        )

    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError:
        return ValidationResult(kind=kind, errors=[RowError(row=0, message="file is not valid UTF-8")])

    reader = csv.DictReader(io.StringIO(text))
    if reader.fieldnames is None:
        return ValidationResult(kind=kind, errors=[RowError(row=0, message="file has no header row")])

    valid_rows: list[BaseModel] = []
    errors: list[RowError] = []
    seen_ids: dict[str, int] = {}  # explicit row id -> the line number it first appeared on
    total_data_rows = 0
    total_errors = 0

    for line_number, raw_row in enumerate(reader, start=2):  # row 1 is the header
        total_data_rows += 1
        if total_data_rows > MAX_ROWS_PER_IMPORT:
            return ValidationResult(
                kind=kind,
                errors=[
                    RowError(
                        row=0,
                        message=f"file has more than {MAX_ROWS_PER_IMPORT} data rows; split it and "
                        "re-upload in batches",
                    )
                ],
            )

        extra_columns = _extra_column_count(raw_row)
        if extra_columns:
            total_errors += 1
            if total_errors <= MAX_ERRORS_REPORTED:
                errors.append(
                    RowError(
                        row=line_number,
                        message=f"row has {extra_columns} more column(s) than the header "
                        f"({len(reader.fieldnames)})",
                    )
                )
            continue

        row_id = (raw_row.get("id") or "").strip()
        if row_id and row_id in seen_ids:
            total_errors += 1
            if total_errors <= MAX_ERRORS_REPORTED:
                errors.append(
                    RowError(
                        row=line_number,
                        message=f"duplicate id '{row_id}' (first seen on row {seen_ids[row_id]})",
                    )
                )
            continue
        if row_id:
            seen_ids[row_id] = line_number

        try:
            valid_rows.append(row_model.model_validate(_blank_to_none(raw_row)))
        except ValidationError as exc:
            for err in exc.errors():
                total_errors += 1
                if total_errors <= MAX_ERRORS_REPORTED:
                    field_path = ".".join(str(p) for p in err["loc"]) or "<row>"
                    errors.append(RowError(row=line_number, message=f"{field_path}: {err['msg']}"))

    if total_errors > MAX_ERRORS_REPORTED:
        errors.append(
            RowError(row=0, message=f"... and {total_errors - MAX_ERRORS_REPORTED} more row(s) failed")
        )

    return ValidationResult(kind=kind, valid_rows=valid_rows, errors=errors)
