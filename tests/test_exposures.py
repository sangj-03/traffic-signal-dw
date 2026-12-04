"""dbt exposure(대시보드가 읽는 표 목록)가 dashboard/queries.py와 같은지 본다. 화면에 표를 더하고 목록을 잊으면 실패한다."""

from __future__ import annotations

import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]


def test_dashboard_exposure_lists_exactly_what_the_dashboard_reads():
    queries = (ROOT / "dashboard" / "queries.py").read_text(encoding="utf-8")
    read = set(re.findall(r"\b(?:marts|reference)\.([a-z_0-9]+)", queries))

    exposures = yaml.safe_load((ROOT / "dbt" / "models" / "exposures.yml").read_text(encoding="utf-8"))["exposures"]
    dashboard = next(exposure for exposure in exposures if exposure["name"] == "streamlit_dashboard")
    declared = {re.fullmatch(r"ref\('([a-z_0-9]+)'\)", item).group(1) for item in dashboard["depends_on"]}

    assert declared == read, f"queries.py에만: {sorted(read - declared)} · exposures.yml에만: {sorted(declared - read)}"
