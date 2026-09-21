"""Tests for `lumen_sim.report.pdf` / `json_report.build_json`: both must render without error for
a real `ReportData` and agree on the same underlying numbers. Also covers fix round 1 item 4: no
`pyplot` (thread safety) and every text artist's bounding box stays within the page (the pre-fix
narrative ran ~2.3x past the right edge)."""

import re
from types import SimpleNamespace

from lumen_sim.report.build import build_report_data
from lumen_sim.report.json_report import build_json
from lumen_sim.report.pdf import (
    _build_findings_figure,
    _build_summary_figure,
    render_pdf,
    text_bboxes_in_figure_fraction,
)
from tests.test_report_build import _fake_run


def test_render_pdf_writes_a_nonempty_pdf_file(tmp_path):
    data = build_report_data(_fake_run())
    out_path = tmp_path / "report.pdf"
    result_path = render_pdf(data, out_path)

    assert result_path == out_path
    assert out_path.exists()
    assert out_path.stat().st_size > 0
    assert out_path.read_bytes().startswith(b"%PDF-")


def test_build_json_matches_report_data():
    data = build_report_data(_fake_run())
    payload = build_json(data)

    assert payload["run_id"] == data.run_id
    assert payload["survival_hours_by_tier"] == data.survival_hours_by_tier
    assert payload["compare"]["baseline_name"] == data.compare.baseline_name
    assert isinstance(payload["generated_at"], str)  # datetime serialised, not left as an object


def test_summary_page_text_stays_within_the_page():
    data = build_report_data(_fake_run())
    fig = _build_summary_figure(data)
    boxes = text_bboxes_in_figure_fraction(fig)
    assert boxes
    for box in boxes:
        assert box["x0"] >= -0.01, box
        assert box["x1"] <= 1.01, box


def test_a_survival_number_appears_on_the_summary_page():
    data = build_report_data(_fake_run())
    fig = _build_summary_figure(data)
    all_text = "\n".join(a.get_text() for ax in fig.axes for a in ax.texts)
    t0_hours = data.survival_hours_by_tier["T0"]
    assert re.search(rf"T0:\s*{t0_hours:.1f}\s*h", all_text)


def test_no_compare_note_appears_when_compare_is_none():
    data = build_report_data(_fake_run(controller_name="tallinn_line_rotation"))
    assert data.compare is None
    fig = _build_summary_figure(data)
    all_text = "\n".join(a.get_text() for ax in fig.axes for a in ax.texts)
    assert "No current-practice comparison available" in all_text


def test_findings_page_notes_truncated_top_gaps():
    data = build_report_data(_fake_run())
    truncated = SimpleNamespace(**{**data.__dict__, "top_gaps_total": len(data.top_gaps) + 3})
    fig = _build_findings_figure(truncated)
    all_text = "\n".join(a.get_text() for ax in fig.axes for a in ax.texts)
    assert "... and 3 more" in all_text


def test_findings_page_text_stays_within_the_page():
    data = build_report_data(_fake_run())
    fig = _build_findings_figure(data)
    assert fig is not None
    for box in text_bboxes_in_figure_fraction(fig):
        assert box["x0"] >= -0.01, box
        assert box["x1"] <= 1.01, box
