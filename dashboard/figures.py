"""대시보드의 그림을 파일(PNG)로 낸다: python -m dashboard.figures [폴더]

README와 문서에 넣는 그림을 화면과 같은 코드(dashboard/charts.py)로 만든다.
기본 폴더는 docs/img. 자료는 대시보드와 같은 곳(DB 또는 내보낸 파일)에서 읽는다.
"""

from __future__ import annotations

import sys
from pathlib import Path

import altair as alt
import pandas as pd

from . import charts, data, prepare

WIDTH = 660


def build_all() -> dict[str, alt.TopLevelMixin]:
    styles = charts.controller_styles(data.read("controllers"))
    summary = data.read("controller_summary")
    by_demand = data.read("controller_by_demand")
    pairs = data.read("paired_comparison")
    histogram = data.read("wait_histogram")
    halts = data.read("gangnam_halts")
    sessions = prepare.sessions(data.read("sessions"))
    plan = data.read("signal_plan")
    intervals = prepare.intervals(data.read("signal_intervals"))
    rounds = data.read("train_rounds")

    def pick(frame: pd.DataFrame, map_key: str, demand_kind: str, uturn_rule: str = "none") -> pd.DataFrame:
        return frame[(frame["map_key"] == map_key) & (frame["demand_kind"] == demand_kind) & (frame["uturn_rule"] == uturn_rule)]

    figures: dict[str, alt.TopLevelMixin] = {}
    grid = pick(summary, "12x12", "random")
    figures["compare_means_12x12"] = charts.controller_means(grid, styles, interval="ci95", log_scale=True)
    figures["compare_by_demand_12x12"] = charts.waiting_by_demand(pick(by_demand, "12x12", "random"), styles, log_scale=True)
    baseline = grid.loc[grid["family"] == "colight", "controller_label"].iloc[0]  # noqa: F841 (아래 query 문자열의 @baseline이 읽는다)
    figures["compare_paired_12x12"] = charts.paired_differences(
        pick(pairs, "12x12", "random").query("controller_b_label == @baseline"), styles, symlog=True
    )
    figures["wait_tail_12x12"] = charts.waiting_tail(pick(histogram, "12x12", "random"), styles)
    gangnam = summary[summary["map_key"] == "realmap_fix"]
    figures["gangnam_by_rule"] = charts.waiting_by_uturn_rule(charts.controllers_across_rules(gangnam), styles)
    figures["gangnam_halts_env"] = charts.halts_over_time(
        halts[halts["uturn_rule"] == "env"], styles, column="halted_vehicles", y_title="멈춰 있는 차량(대)"
    )
    longest = sessions.sort_values("session_minutes").iloc[-1]["session_no"]
    plan_one = plan[plan["session_no"] == longest]
    if not plan_one.empty:
        figures["signal_cycle"] = charts.cycle_by_intersection(plan_one)
        figures["signal_green"] = charts.green_by_intersection(plan_one)
    one = intervals[intervals["session_no"] == longest]
    if not one.empty:
        first = one.sort_values("itst_name")["itst_id"].iloc[0]
        figures["signal_timeline"] = charts.signal_timeline(prepare.first_minutes(one[one["itst_id"] == first], 12))
    figures["collection_delay"] = charts.session_series(
        sessions, {"평균": "avg_delay_s", "최대": "max_delay_s"}, y_title="보낸 뒤 받기까지의 시간(초)"
    )
    figures["training_curves"] = charts.training_curves(rounds, styles, panel_width=WIDTH // 2 - 40)
    scores = prepare.to_kst(data.read("forecast_sessions"), ["session_start_at"])
    if scores["median_abs_error_s"].notna().any():
        figures["forecast_sessions"] = charts.forecast_by_session(scores)
    itst = data.read("forecast_itst")
    itst = itst[(itst["model_name"] == "tod_plan") & itst["median_abs_error_s"].notna()].copy()
    if not itst.empty:
        itst["itst_name"] = itst["itst_name"].fillna(itst["itst_id"].astype(str))
        figures["forecast_itst"] = charts.forecast_by_intersection(itst)
    figures["hour_coverage"] = charts.hour_coverage(data.read("hour_coverage"))
    return figures


def save_all(out_dir: Path) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    written = []
    for name, chart in build_all().items():
        if not isinstance(chart, alt.FacetChart):
            chart = chart.properties(width=WIDTH)
        path = out_dir / f"{name}.png"
        chart.save(str(path), scale_factor=2)
        written.append(path)
    return written


if __name__ == "__main__":
    target = Path(sys.argv[1]) if len(sys.argv) > 1 else data.PROJECT_ROOT / "docs" / "img"
    for path in save_all(target):
        print(path)
