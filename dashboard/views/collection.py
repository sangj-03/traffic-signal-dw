"""수집 상태: 실시간 신호를 받은 기록 구간마다의 품질."""
from __future__ import annotations

import streamlit as st

from dashboard import charts, prepare, ui

st.title("수집 상태")
st.write(
    "실시간 신호는 하루 세 번(08시는 매일, 나머지 두 번은 12일 주기로 24시간을 돌며), 15분 동안 3초 간격으로 받습니다. "
    "끊기지 않고 이어진 수집 한 번을 기록 구간이라 하고, 구간마다 제대로 받았는지를 값으로 남깁니다."
)

sessions = prepare.sessions(ui.load("sessions"))
if sessions.empty:
    st.info("받은 실시간 신호가 없습니다.")
    st.stop()

shown = sessions.sort_values("started_at", ascending=False)
shown = shown.assign(started=shown["started_at"].dt.strftime("%Y-%m-%d %H:%M"))
st.subheader("기록 구간")
ui.show_table(
    ui.table(
        shown,
        {
            "started": "시작(한국 시간)",
            "origin_label": "받은 경로",
            "session_minutes": "길이(분)",
            "n_fetches": "호출 수",
            "fetches_vs_plan_pct": "계획 대비 호출(%)",
            "repeat_pct": "다시 받은 메시지(%)",
            "n_incomplete_fetches": "교차로가 빠진 호출",
        },
    )
)
st.caption(
    "계획 대비 호출은 15분 · 3초 간격(300번)을 기준으로 한 값이라, 손으로 짧게 돌린 시험 수집은 낮게 나옵니다. "
    "'이전 녹화'는 수집기를 만들기 전에 남긴 기록입니다(계획이 없어 빈 값). "
    "교차로가 빠진 호출이 구간의 5%를 넘으면 검사가 실패합니다. 지연과 호출 간격은 아래 그림과 그 표에 있습니다."
)

st.subheader("지연")
ui.figure(
    charts.session_series(sessions, {"평균": "avg_delay_s", "최대": "max_delay_s"}, y_title="보낸 뒤 받기까지의 시간(초)"),
    ui.table(
        shown,
        {"started": "시작(한국 시간)", "origin_label": "받은 경로", "avg_delay_s": "지연 평균(초)", "max_delay_s": "지연 최대(초)"},
        digits={"avg_delay_s": 2},
    ),
    "그림 1. 기록 구간별 지연(제어기가 보낸 시각과 받은 시각의 차이). "
    "지연이 길수록 상태가 바뀐 시각의 추정이 거칠어집니다.",
    key="collection_delay",
)

st.subheader("호출 간격")
ui.figure(
    charts.session_series(sessions, {"평균": "avg_gap_s", "최대": "max_gap_s"}, y_title="호출 간격(초)"),
    ui.table(
        shown,
        {"started": "시작(한국 시간)", "origin_label": "받은 경로", "avg_gap_s": "호출 간격 평균(초)", "max_gap_s": "호출 간격 최대(초)"},
        digits={"avg_gap_s": 2, "max_gap_s": 2},
    ),
    "그림 2. 기록 구간별 호출 간격. 평균이 정한 간격(수집기 3초, 이전 녹화 2초)에서 벗어나거나 최대가 크면 "
    "응답이 느렸거나 도중에 끊긴 것입니다.",
    key="collection_gap",
)
