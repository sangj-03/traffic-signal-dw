"""신호 예측: 시간대 계획표로 API를 부르지 않은 시각의 신호를 맞히고, 수집할 때마다 채점한 결과."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from dashboard import charts, prepare, ui
from dashboard.labels import DAY_TYPE_LABEL, FORECAST_METRIC_LABEL, FORECAST_MODEL_LABEL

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
    "비교 기준은 시간대를 가리지 않고 직전 기록 구간의 계획을 그대로 쓰는 방법입니다. "
    "두 번째 비교 모델은 같은 시간대를 본 **여러 날을 모아** 쓰는 계획표로, 가장 최근 날 하나만 쓰는 선택이 맞는지 확인하려는 것입니다"
    "(날이 하나뿐인 칸에서는 시간대 계획표와 같습니다)."
)
st.write(
    "세 번째 비교 모델은 요일을 **평일 · 토요일 · 일요일(공휴일 포함)** 세 갈래로 나눈 계획표입니다. "
    "12/6(일) 08시를 전날(토) 08시 계획으로 예측했더니 오차 중앙값이 27초였고, 교차로 16곳 모두 토요일과 일요일의 주기가 달랐습니다. "
    "그 결과를 보고 정한 모델이라 그 뒤(12/6 15시 이후)에 시작한 기록 구간만 채점하고, 시간대 계획표와는 같은 녹색끼리만 견줍니다"
    "(아래 '모델 비교와 불확실성'). 같은 갈래를 본 적이 없으면 시간대 계획표와 똑같이 예측합니다."
)


def _subject_label(subject: str) -> str:
    """모델 이름, 또는 "기준 − 비교"를 화면 이름으로."""
    parts = subject.split(" − ")
    return " − ".join(FORECAST_MODEL_LABEL.get(part, part) for part in parts)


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
    prefixes = {"tod_plan": "tod", "last_plan": "last", "pooled_plan": "pooled"}
    shown_models = [m for m, p in prefixes.items() if f"{p}_median_s" in overall.index and pd.notna(overall[f"{p}_median_s"])]
    ui.show_table(
        ui.table(
            pd.DataFrame(
                {
                    "model": [FORECAST_MODEL_LABEL[m] for m in shown_models],
                    "median": [overall[f"{prefixes[m]}_median_s"] for m in shown_models],
                    "p90": [overall[f"{prefixes[m]}_p90_s"] for m in shown_models],
                    "within": [overall[f"{prefixes[m]}_within_2s_pct"] for m in shown_models],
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

# ───────── 모델 비교와 불확실성 ─────────
uncertainty = ui.load_optional("forecast_uncertainty")
if uncertainty is not None and not uncertainty.empty:
    st.subheader("모델 비교와 불확실성")
    ui.show_table(
        ui.table(
            uncertainty.assign(
                subject_label=uncertainty["subject"].map(_subject_label),
                metric_label=uncertainty["metric"].map(FORECAST_METRIC_LABEL),
            ),
            {
                "subject_label": "모델 · 견주기(앞 − 뒤)",
                "metric_label": "지표",
                "estimate": "값",
                "ci_low": "95% 구간 아래",
                "ci_high": "95% 구간 위",
                "n_days": "날 수",
                "n_greens": "녹색 시작 수",
                "note": "비고",
            },
            digits={"estimate": 2, "ci_low": 2, "ci_high": 2, "n_greens": 0},
        )
    )
    st.caption(
        "같은 날의 녹색 시작들은 같은 계획과 같은 제어기 상태를 나눠 쓰므로 서로 독립이 아닙니다. 그래서 신뢰구간은 녹색 시작이 아니라 "
        "날을 단위로 다시 뽑아(날 블록 붓스트랩 2,000번) 구하고, 날이 5일보다 적으면 내지 않습니다. "
        "'앞 − 뒤' 줄은 두 모델이 모두 예측한 녹색 시작만 써서 평균 절대 오차를 뺀 값으로, 양수면 뒤 모델이 더 정확합니다. "
        "위 표의 중앙값과 달리 평균을 쓰는 것은 날 단위로 다시 뽑기 쉬워서입니다."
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

# ───────── 칸별 성적 ─────────
cells = ui.load_optional("forecast_cells")
if cells is not None and not cells.empty:
    st.subheader("칸별 성적(시간대 계획표)")
    cells = cells.assign(
        itst_name=cells["itst_name"].fillna(cells["itst_id"].astype(str)),
        day_type_label=cells["day_type"].map(DAY_TYPE_LABEL),
    )
    ui.show_table(
        ui.table(
            cells,
            {
                "itst_name": "교차로",
                "day_type_label": "요일 종류",
                "hour": "시",
                "n_days_predicted": "맞혀 본 날",
                "n_predicted": "예측한 녹색 시작",
                "median_abs_error_s": "오차 중앙값(초)",
                "p90_abs_error_s": "오차 90번째 백분위수(초)",
                "within_2s_pct": "2초 안(%)",
                "median_signed_error_s": "부호 있는 오차 중앙값(초)",
                "last_session_date": "마지막 날",
            },
            digits={"median_abs_error_s": 2, "p90_abs_error_s": 2, "median_signed_error_s": 2},
        )
    )
    st.caption(
        "칸은 교차로 × 요일 종류 × 시이고, 많이 틀린 칸부터 보입니다. 부호 있는 오차가 0에서 멀면 그 칸의 녹색이 예측보다 늘 한쪽으로 "
        "늦거나 이르게 켜졌다는 뜻이라, 예측에 쓴 날과 신호 계획이 달라졌을 가능성이 큽니다(양수면 실제가 늦음). "
        "맞혀 본 날이 1이면 아직 한 번뿐이라 성적을 믿기 이릅니다."
    )

# ───────── 신호 규칙성 ─────────
regularity = ui.load_optional("signal_regularity")
if regularity is not None and not regularity.empty:
    st.subheader("신호가 얼마나 규칙적인가")
    ui.show_table(
        ui.table(
            regularity.assign(itst_name=regularity["itst_name"].fillna(regularity["itst_id"].astype(str))),
            {
                "itst_name": "교차로",
                "n_cells": "센 칸",
                "n_fixed_cells": "고정 계획 칸",
                "fixed_pct": "고정 계획 비율(%)",
                "worst_cycle_iqr_s": "주기 IQR 최대(초)",
                "avg_green_iqr_s": "녹색 시간 IQR 평균(초)",
            },
            digits={"fixed_pct": 1, "worst_cycle_iqr_s": 1, "avg_green_iqr_s": 1},
        )
    )
    st.caption(
        "칸(교차로 × 방향 × 동작 × 날 × 시)마다 하루 안에서 주기의 사분위 범위(IQR, 가운데 절반이 퍼진 폭)를 보고, 2초 안이면 정해진 "
        "계획대로 도는 칸(고정 계획)으로 셉니다. 주기를 5번 넘게 본 칸만 셉니다. 고정 계획 비율이 낮은 교차로는 차량을 감지해 "
        "신호를 바꾸는 곳이거나, 기록 중에 메시지가 멈춘 곳입니다. "
        "날 사이에 계획이 바뀐 것은 여기서 세지 않고 칸별 성적의 부호 있는 오차로 봅니다. "
        "시간대 계획표는 고정 계획인 칸에서만 잘 맞을 수 있습니다."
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
