"""대기시간 분포: 평균에 가려지는 꼬리(오래 기다린 차량)를 본다."""

from __future__ import annotations

import streamlit as st

from dashboard import charts, ui

THRESHOLDS_S = [60, 120, 300, 600]

st.title("대기시간 분포")
st.write(
    "평균이 비슷해도 오래 기다린 차량의 수는 다를 수 있습니다. 차량 한 대 한 대의 대기시간을 20초 구간으로 묶어 두고, "
    "어떤 시간보다 오래 기다린 차량이 얼마나 되는지를 봅니다."
)

summary = ui.load("controller_summary")
styles = ui.styles()
scope = ui.pick_scope(summary, key="distribution")
rows = scope.of(ui.load("wait_histogram"))
if rows.empty:
    st.info("이 조건에는 차량별 대기시간 기록이 없습니다.")
    st.stop()

present = set(rows["controller_label"])
labels = [label for label in styles["controller_label"] if label in present]

marks = rows[rows["bucket_end_s"].isin(THRESHOLDS_S)]
wide = marks.pivot(index="controller_label", columns="bucket_end_s", values="share_waiting_longer") * 100
wide = wide.reindex(labels)
wide.columns = [f"{int(seconds)}초 넘게 기다린 차량(%)" for seconds in wide.columns]
totals = rows.groupby("controller_label").agg(n_vehicles=("n_vehicles", "sum"), n_runs=("n_runs", "max"))
wide = wide.join(totals.rename(columns={"n_vehicles": "차량 수(대)", "n_runs": "모은 실행 수"}))
wide = wide.reset_index().rename(columns={"controller_label": "제어 방식"})

ui.figure(
    charts.waiting_tail(rows, styles),
    ui.formatted(wide, default_digits=3),
    f"그림 1. {scope.map_label}에서 가로축의 시간보다 오래 기다린 차량의 비율. 세로축은 로그 눈금이라 한 칸이 10배입니다. "
    "선이 아래에 있을수록 오래 기다린 차량이 적습니다. 같은 방식을 여러 번 돌린 실행의 차량은 한데 모았습니다.",
    key=f"distribution_tail_{scope.key}",
)
