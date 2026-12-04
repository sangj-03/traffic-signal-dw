"""제어 방식 비교: 같은 맵 · 같은 교통량에서 방식만 바꾼 평균 대기시간."""
from __future__ import annotations

import streamlit as st

from dashboard import charts, ui

st.title("제어 방식 비교")
st.write(
    "같은 맵, 같은 교통량에서 제어 방식만 바꿔 돌린 결과입니다. "
    "표본 하나는 교통량 세트 하나이고, 같은 방식을 여러 번 돌린 실행은 세트 안에서 먼저 평균을 냈습니다."
)

summary = ui.load("controller_summary")
styles = ui.styles()
scope = ui.pick_scope(summary, key="compare")
rows = scope.of(summary)
n_sets = int(rows["n_demand_sets"].max())
spread = rows["mean_waiting_time_s"].max() / rows["mean_waiting_time_s"].min()
log_scale = st.toggle(
    "로그 눈금",
    value=bool(spread >= 8),
    key=f"compare_log_{scope.key}",
    help="방식 사이의 값이 여러 배 차이 날 때 작은 값들의 차이가 보이게 합니다.",
)

# ───────── 그림 1: 평균과 흩어짐 ─────────
st.subheader("평균 대기시간")
if n_sets >= 5:
    interval, interval_note = "ci95", f"가로 선은 교통량 세트 {n_sets}개로 낸 평균의 95% 신뢰 구간입니다."
elif n_sets >= 2:
    interval = "range"
    interval_note = f"교통량 세트가 {n_sets}개뿐이라 신뢰 구간 대신 세트별 값의 최소~최대를 가로 선으로 그렸습니다."
else:
    interval, interval_note = "none", "교통량 세트가 하나뿐이라 흩어짐은 그리지 않았습니다."
ui.figure(
    charts.controller_means(rows, styles, interval=interval, log_scale=log_scale),
    ui.table(
        rows.sort_values("mean_waiting_time_s"),
        {
            "controller_label": "제어 방식",
            "mean_waiting_time_s": "평균 대기시간(초)",
            "sd_waiting_time_s": "세트 사이 표준편차(초)",
            "ci95_low_s": "95% 신뢰 구간 아래(초)",
            "ci95_high_s": "95% 신뢰 구간 위(초)",
            "min_waiting_time_s": "세트 최소(초)",
            "max_waiting_time_s": "세트 최대(초)",
            "mean_p95_waiting_s": "상위 5% 차량의 대기(초)",
            "mean_travel_speed_kmh": "평균 속도(km/h)",
            "mean_finished_share": "도착 비율(%)",
            "mean_not_inserted_share": "못 들어온 차량(%)",
            "n_demand_sets": "교통량 세트 수",
            "n_runs": "실행 수",
        },
        digits={"mean_waiting_time_s": 2, "sd_waiting_time_s": 2, "ci95_low_s": 2, "ci95_high_s": 2},
        percent=["mean_finished_share", "mean_not_inserted_share"],
    ),
    f"그림 1. {scope.map_label}에서 제어 방식별 평균 대기시간. {interval_note}",
    key=f"compare_means_{scope.key}",
)
st.caption(
    "평균 대기시간은 맵에 들어온 차량만 셉니다. 도착 비율이 낮거나 못 들어온 차량이 많은 방식은 "
    "표의 그 열과 함께 보아야 합니다."
)

# ───────── 그림 2: 교통량 세트별 값 ─────────
if n_sets >= 3:
    st.subheader("교통량 세트별 값")
    by_demand = scope.of(ui.load("controller_by_demand"))
    ui.figure(
        charts.waiting_by_demand(by_demand, styles, log_scale=log_scale),
        ui.table(
            by_demand.sort_values(["demand_vehicles", "mean_waiting_time_s"]),
            {
                "demand_name": "교통량 세트",
                "demand_vehicles": "차량 수(대)",
                "controller_label": "제어 방식",
                "mean_waiting_time_s": "평균 대기시간(초)",
                "n_runs": "평균 낸 실행 수",
            },
            digits={"mean_waiting_time_s": 2},
        ),
        "그림 2. 교통량 세트 하나가 점 하나입니다. 가로축은 그 세트의 차량 수, 마커 모양은 방식의 계열입니다. "
        "방식 사이의 순서가 세트가 바뀌어도 유지되는지 봅니다.",
        key=f"compare_by_demand_{scope.key}",
    )

# ───────── 그림 3: 짝 비교 ─────────
if n_sets >= 2:
    st.subheader("기준 방식과의 차이")
    ordered = rows.sort_values("mean_waiting_time_s")["controller_label"].tolist()
    baseline = st.selectbox(
        "기준 방식",
        ordered,
        key=f"compare_baseline_{scope.key}",
        help="처음에는 평균 대기시간이 가장 짧은 방식이 기준입니다.",
    )
    pairs = scope.of(ui.load("paired_comparison"))
    pairs = pairs[pairs["controller_b_label"] == baseline]
    ui.figure(
        charts.paired_differences(pairs, styles, symlog=log_scale),
        ui.table(
            pairs.sort_values("mean_diff_s"),
            {
                "controller_a_label": "제어 방식",
                "mean_diff_s": "차이의 평균(초)",
                "ci95_low_s": "95% 신뢰 구간 아래(초)",
                "ci95_high_s": "95% 신뢰 구간 위(초)",
                "diff_pct_of_b": "기준 대비(%)",
                "n_demand_sets": "교통량 세트 수",
                "n_sets_a_longer": "기준보다 길었던 세트",
                "n_sets_a_shorter": "기준보다 짧았던 세트",
            },
            digits={"mean_diff_s": 2, "ci95_low_s": 2, "ci95_high_s": 2},
        ),
        f"그림 3. 각 방식의 대기시간에서 기준({baseline})의 대기시간을 뺀 값. 같은 교통량 세트끼리 뺀 뒤 평균을 냈고, "
        "가로 선은 그 차이의 95% 신뢰 구간(짝 t)입니다. 세트마다 다른 혼잡도가 상쇄되어, 두 평균을 따로 비교할 때보다 구간이 좁습니다.",
        key=f"compare_paired_{scope.key}_{baseline}",
    )
else:
    st.caption("이 조건은 교통량 세트가 하나뿐이라 세트별 값과 짝 비교를 낼 수 없습니다.")
