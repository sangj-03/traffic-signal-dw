"""학습 곡선: 라운드별 검증 대기시간과 고른 라운드."""

from __future__ import annotations

import streamlit as st

from dashboard import charts, ui

st.title("학습 곡선")
st.write(
    "학습한 방식(CoLight, 2-hop CoLight)은 라운드마다 검증용 교통량으로 한 번씩 평가했고, "
    "그 값이 가장 낮았던 라운드의 가중치를 평가에 썼습니다."
)

rounds = ui.load("train_rounds")
styles = ui.styles()
if rounds.empty:
    st.info("학습 기록이 없습니다.")
    st.stop()

labels = styles[["family", "family_label"]].drop_duplicates("family")
runs = (
    rounds.merge(labels, on="family", how="left")
    .groupby(["trained_on_label", "family_label", "train_seed"], as_index=False)
    .agg(
        n_rounds=("round_no", "count"),
        selected_round=("selected_round", "first"),
        best_valid_waiting_time_s=("best_valid_waiting_time_s", "first"),
        median_valid_waiting_time_s=("valid_avg_waiting_time_s", "median"),
        total_hours=("elapsed_hours", "max"),
    )
)
ui.figure(
    charts.training_curves(rounds, styles),
    ui.table(
        runs,
        {
            "trained_on_label": "학습한 맵",
            "family_label": "방식",
            "train_seed": "학습 시드",
            "n_rounds": "라운드 수",
            "selected_round": "고른 라운드",
            "best_valid_waiting_time_s": "그 라운드의 검증 대기시간(초)",
            "median_valid_waiting_time_s": "전체 라운드의 중앙값(초)",
            "total_hours": "학습 시간(시간)",
        },
        digits={"best_valid_waiting_time_s": 2},
    ),
    "그림 1. 학습 라운드별 검증 평균 대기시간(로그 눈금). 칸은 학습한 맵, 색은 방식, 선 모양은 학습 시드입니다. "
    "마커는 평가에 쓴 라운드(검증 값이 가장 낮았던 라운드)입니다.",
    key="training_curves",
    stretch=False,
)
st.caption(
    "고른 라운드의 값만 보면 방식 사이의 차이가 작아 보입니다. 표의 '전체 라운드의 중앙값'은 학습 도중 값이 얼마나 자주 "
    "튀었는지를 함께 보여 줍니다."
)
