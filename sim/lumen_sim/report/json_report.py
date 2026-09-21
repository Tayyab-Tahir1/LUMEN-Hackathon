"""`ReportData` -> a JSON-serialisable dict. The `.json` and `.pdf` report endpoints render the
exact same `ReportData` (`report.build.build_report_data`), so they can never show different
numbers for the same run.
"""

from __future__ import annotations

from dataclasses import asdict
from typing import Any

from lumen_sim.report.build import ReportData


def build_json(data: ReportData) -> dict[str, Any]:
    payload = asdict(data)
    payload["generated_at"] = data.generated_at.isoformat()
    return payload
