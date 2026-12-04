"""실측 신호 계획: 받은 신호 상태에서 되짚은 주기와 녹색 시간."""

from __future__ import annotations

import streamlit as st

from dashboard import charts, prepare, ui

st.title("실측 신호 계획")
st.write(
    "실시간 신호 정보는 '지금 어떤 상태이고 몇 초 남았는가'만 알려 줍니다. 몇 초 간격으로 받은 값을 이어 붙여 "
    "상태가 바뀐 시각을 되짚고, 거기서 교차로의 주기와 녹색 시간을 구했습니다."
)

sessions = prepare.sessions(ui.load("sessions"))
plan = ui.load("signal_plan")
intervals = prepare.intervals(ui.load("signal_intervals"))
if sessions.empty:
    st.info("받은 실시간 신호가 없습니다.")
    st.stop()

# 처음 고르는 구간: 주기를 잴 만큼 길었던 것 가운데 가장 최근
sessions = sessions.sort_values("started_at", ascending=False).set_index("session_no")
with_plan = [number for number in sessions.index if number in set(plan["session_no"])]
session_no = st.selectbox(
    "기록 구간",
    list(sessions.index),
    index=list(sessions.index).index(with_plan[0]) if with_plan else 0,
    format_func=lambda number: sessions.loc[number, "session_label"],
    key="signal_session",
)

# ───────── 그림 1 · 2: 주기와 녹색 시간 ─────────
plan_one = plan[plan["session_no"] == session_no]
st.subheader("교차로별 주기")
if plan_one.empty:
    st.info("이 구간은 주기를 재기에 짧습니다(녹색이 두 번 시작해야 주기 하나를 잽니다). 아래의 신호 흐름은 볼 수 있습니다.")
else:
    plan_table = ui.table(
        plan_one.sort_values("itst_name"),
        {
            "itst_name": "교차로",
            "median_cycle_s": "주기 중앙값(초)",
            "p10_cycle_s": "주기 10% 지점(초)",
            "p90_cycle_s": "주기 90% 지점(초)",
            "median_through_green_s": "직진 녹색 중앙값(초)",
            "median_left_green_s": "좌회전 녹색 중앙값(초)",
            "n_cycles": "잰 주기 수",
            "n_movements": "잰 동작 수",
        },
    )
    ui.figure(
        charts.cycle_by_intersection(plan_one),
        plan_table,
        "그림 1. 교차로별 신호 주기(같은 동작의 녹색이 다시 시작하기까지의 시간). 점은 중앙값, 가로 선은 10~90% 범위입니다. "
        "범위는 주기가 흔들린 것과 상태가 바뀐 시각을 몇 초 단위로만 아는 것이 함께 만든 폭입니다.",
        key=f"signal_cycle_{session_no}",
    )
    st.subheader("교차로별 녹색 시간")
    ui.figure(
        charts.green_by_intersection(plan_one),
        plan_table,
        "그림 2. 교차로별 직진 · 좌회전 녹색 시간의 중앙값. 교차로 순서는 그림 1과 같습니다.",
        key=f"signal_green_{session_no}",
    )

# ───────── 그림 3: 신호 흐름 ─────────
st.subheader("교차로 한 곳의 신호 흐름")
one_session = intervals[intervals["session_no"] == session_no]
if one_session.empty:
    st.info("신호 흐름은 최근 기록 구간 8개까지만 보여 줍니다. 더 최근의 구간을 고릅니다.")
    st.stop()
names = one_session[["itst_id", "itst_name"]].drop_duplicates("itst_id").sort_values("itst_name").set_index("itst_id")
col_name, col_minutes = st.columns([2, 1])
itst_id = col_name.selectbox(
    "교차로",
    list(names.index),
    format_func=lambda number: names.loc[number, "itst_name"],
    key="signal_intersection",
)
session_minutes = float(sessions.loc[session_no, "session_minutes"])
minutes = col_minutes.slider(
    "보일 길이(분)",
    min_value=2,
    max_value=max(3, int(session_minutes) + 1),
    value=min(10, max(2, int(session_minutes) + 1)),
    key=f"signal_minutes_{session_no}",
)
shown = prepare.first_minutes(one_session[one_session["itst_id"] == itst_id], minutes)
timeline_table = ui.table(
    shown.assign(
        row_label=shown["direction_label"] + " " + shown["movement_label"],
        start=shown["shown_start_at"].dt.strftime("%H:%M:%S"),
        end=shown["shown_end_at"].dt.strftime("%H:%M:%S"),
    ).sort_values(["direction_code", "movement_code", "interval_no"]),
    {
        "row_label": "방향 · 동작",
        "signal_state": "상태",
        "start": "시작",
        "end": "끝",
        "duration_s": "길이(초)",
        "boundary_note": "경계 시각을 정한 방법",
    },
)
ui.figure(
    charts.signal_timeline(shown),
    timeline_table,
    f"그림 3. {names.loc[itst_id, 'itst_name']}의 진입 방향 · 동작별 신호 흐름(기록의 처음 {minutes}분). "
    "굵은 띠는 진행(녹색 · 비보호 · 황색), 가는 띠는 적색입니다. 띠의 경계는 남은 시간 값으로 계산했고, "
    "그 값이 없을 때는 앞뒤 관측의 가운데로 두었습니다.",
    key=f"signal_timeline_{session_no}_{itst_id}_{minutes}",
)
