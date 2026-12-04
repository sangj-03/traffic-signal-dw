"""신호 예측: 시간대 계획표로 API를 부르지 않은 시각의 신호를 맞히고, 수집할 때마다 채점한 결과."""
from __future__ import annotations

import pandas as pd
import streamlit as st

from dashboard import charts, prepare, ui
from dashboard.labels import DAY_TYPE_LABEL, FORECAST_MODEL_LABEL

st.title("신호 예측")
st.write(
    "실시간 신호 API는 하루 1,000번까지만 부를 수 있어서, 하루의 대부분은 신호를 받지 못합니다. "
    "그런데 서울의 신호는 시간대마다 정해진 계획(주기 · 녹색 시간 · 녹색이 켜지는 때)대로 돌아서, "
    "같은 시각이면 날이 달라도 녹색이 거의 같은 순간에 켜집니다. 그래서 교차로 · 진입 방향 · 동작마다, "
    "요일 종류(평일 · 주말)와 시(0~23시)마다 그 시간대를 가장 최근에 본 날의 계획을 기억해 두고(시간대 계획표), "
    "그것으로 다른 날 같은 시간대의 신호를 예측합니다."
)
st.write(
    "수집이 끝날 때마다 그 기록 구간을 **그보다 먼저 끝난 자료만으로** 예측해 보고, 실제와 비교해 채점합니다. "
    "비교 기준은 시간대를 가리지 않고 직전 기록 구간의 계획을 그대로 쓰는 방법입니다."
)

scores = prepare.to_kst(ui.load("forecast_sessions"), ["session_start_at"])
if scores.empty:
    st.info("채점한 기록 구간이 없습니다. 수집이 끝나면 채점(`python -m predict score`)이 돌고 여기에 보입니다.")
    st.stop()

overall = ui.load("forecast_overall").iloc[0]
st.subheader("지금까지의 결과")
if pd.isna(overall["tod_median_s"]):
    st.write(
        "아직 시간대 계획표가 예측한 기록 구간이 없습니다. 같은 시간대를 한 번 더 받으면 그때부터 예측합니다"
        "(08시는 매일 받으므로 이튿날부터)."
    )
else:
    st.write(
        f"시간대 계획표는 녹색 시작 {int(overall['n_greens']):,}번 가운데 {int(overall['n_greens_predicted']):,}번을 "
        f"예측했습니다(나머지는 그 시간대를 전에 본 적이 없어 범위 밖). 그 가운데 비교 기준도 예측한 "
        f"{int(overall['n_greens_paired']):,}번(기록 구간 {int(overall['n_sessions_paired'])}개)에서 견주면:"
    )
    ui.show_table(
        ui.table(
            pd.DataFrame(
                {
                    "model": [FORECAST_MODEL_LABEL["tod_plan"], FORECAST_MODEL_LABEL["last_plan"]],
                    "median": [overall["tod_median_s"], overall["last_median_s"]],
                    "p90": [overall["tod_p90_s"], overall["last_p90_s"]],
                    "within": [overall["tod_within_2s_pct"], overall["last_within_2s_pct"]],
                }
            ),
            {
                "model": "모델",
                "median": "오차 중앙값(초)",
                "p90": "오차 90번째 백분위수(초)",
                "within": "2초 안에 맞힌 비율(%)",
            },
            digits={"median": 2, "p90": 2},
        )
    )
    st.caption(
        "오차는 실제로 녹색이 켜진 때와 가장 가까운 예측의 차이입니다. 중앙값은 절반이 이보다 작게 틀렸다는 뜻이고, "
        "90번째 백분위수는 열에 아홉이 이 안이라는 뜻입니다. 아무렇게나 찍으면 160초 주기에서 평균 40초 틀립니다."
    )

# ───────── 그림 1: 기록 구간마다 ─────────
st.subheader("기록 구간마다의 성적")
shown = scores.sort_values(["session_start_at", "model_name"], ascending=[False, True]).assign(
    started=lambda f: f["session_start_at"].dt.strftime("%Y-%m-%d %H:%M"),
    model_label=lambda f: f["model_name"].map(FORECAST_MODEL_LABEL),
    day_type_label=lambda f: f["day_type"].map(DAY_TYPE_LABEL),
)
ui.figure(
    charts.forecast_by_session(scores),
    ui.table(
        shown,
        {
            "started": "기록 시작(한국 시간)",
            "day_type_label": "요일 종류",
            "model_label": "모델",
            "coverage_pct": "범위(%)",
            "median_abs_error_s": "오차 중앙값(초)",
            "p90_abs_error_s": "오차 90번째 백분위수(초)",
            "within_2s_pct": "2초 안(%)",
            "state_match_pct": "신호 색 맞힘(%)",
            "n_itst_off": "빗나간 교차로",
            "n_train_sessions": "맞출 때 쓴 기록 구간",
        },
        digits={"median_abs_error_s": 2, "p90_abs_error_s": 2},
    ),
    "그림 1. 기록 구간마다 녹색 시작 오차. 속 찬 점은 중앙값, 속 빈 점은 90번째 백분위수입니다. "
    "점이 없는 구간은 그 시간대를 전에 본 적이 없어 예측하지 않은 것입니다(표의 범위가 0%). "
    "범위는 녹색 시작 가운데 예측이 있었던 비율, 신호 색 맞힘은 관측한 순간마다 녹색 · 황색 · 적색을 맞힌 비율, "
    "빗나간 교차로는 오차 중앙값이 5초를 넘은 교차로 수입니다. 맞히던 시간대에서 빗나간 교차로가 갑자기 생기면 "
    "그 교차로의 신호 계획이 바뀐 것입니다.",
    key="forecast_sessions",
)

# ───────── 그림 2: 교차로별 ─────────
st.subheader("교차로별 오차(시간대 계획표)")
itst = ui.load("forecast_itst")
itst = itst[itst["model_name"] == "tod_plan"].copy()
if itst.empty:
    st.info("시간대 계획표가 예측한 교차로가 아직 없습니다.")
else:
    itst["itst_name"] = itst["itst_name"].fillna(itst["itst_id"].astype(str))
    ui.figure(
        charts.forecast_by_intersection(itst),
        ui.table(
            itst,
            {
                "itst_name": "교차로",
                "n_sessions": "채점한 기록 구간",
                "n_greens_predicted": "예측한 녹색 시작",
                "median_abs_error_s": "오차 중앙값(초)",
                "p90_abs_error_s": "오차 90번째 백분위수(초)",
                "within_2s_pct": "2초 안(%)",
                "state_match_pct": "신호 색 맞힘(%)",
                "last_median_abs_error_s": "마지막 구간의 오차 중앙값(초)",
            },
            digits={"median_abs_error_s": 2, "p90_abs_error_s": 2, "last_median_abs_error_s": 2},
        ),
        "그림 2. 교차로별 녹색 시작 오차(지금까지 채점한 것 전부). 점은 중앙값, 가로 선은 90번째 백분위수까지입니다. "
        "오차가 큰 교차로는 그 시간대의 신호 계획이 예측에 쓴 날과 달랐던 곳입니다. 마지막 구간의 오차가 전체보다 크게 나쁘면 "
        "최근에 계획이 바뀐 것입니다.",
        key="forecast_itst",
    )

# ───────── 그림 3: 수집이 덮은 시간대 ─────────
st.subheader("수집이 덮은 시간대")
coverage = ui.load("hour_coverage")
coverage_table = coverage.assign(day_type_label=coverage["day_type"].map(DAY_TYPE_LABEL))
ui.figure(
    charts.hour_coverage(coverage),
    ui.table(
        coverage_table,
        {
            "day_type_label": "요일 종류",
            "hour": "시",
            "n_days": "받은 날 수",
            "observed_minutes": "받은 시간(분)",
            "n_plan_intersections": "계획표가 있는 교차로",
        },
    ),
    "그림 3. 요일 종류 × 시마다 실시간 신호를 받은 날 수(한 시간 안에서 1분 넘게 받은 날). "
    "08시는 매일 받고, 나머지 두 번은 12일 주기로 하루 24시간을 돌며 받습니다. 옅은 회색 칸은 아직 받지 못한 시간대로, "
    "그 시간대의 신호는 예측하지 않습니다.",
    key="forecast_coverage",
)
