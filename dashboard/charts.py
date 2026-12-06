"""그림. 자료(DataFrame)를 받아 Altair 그림을 돌려준다. 화면(Streamlit)을 모른다.

양식은 논문 그림 관례를 따른다: 흰 바탕, 상자 틀, 옅은 격자, 범례, 표준 마커.
그림 안에는 설명 문장을 넣지 않는다. 읽는 법은 그림 아래 설명에 쓴다.

색은 제어 방식의 계열마다 하나로 고정한다. 화면에서 무엇을 고르든 같은 방식은 같은 색이다.
같은 계열 안의 변형(판단 간격, 학습한 맵)은 선 모양으로 가르고, 계열은 마커 모양으로도 갈라
색만으로 구분하지 않는다. 색 묶음은 색각 이상 구분 검사를 통과한 것이다(docs/dashboard.md).
"""

from __future__ import annotations

from collections.abc import Iterable

import altair as alt
import pandas as pd

from .labels import (
    DAY_TYPE_LABEL,
    DAY_TYPE_ORDER,
    FORECAST_MODEL_LABEL,
    FORECAST_MODEL_ORDER,
    SIGNAL_STATE_LABEL,
    SIGNAL_STATE_ORDER,
    UTURN_RULE_ORDER,
    UTURN_RULE_SHORT,
)

# ───────── 바탕 ─────────
SURFACE = "#ffffff"
INK = "#191919"
INK_MUTED = "#666666"
GRID = "#e7e7e7"
AXIS = "#c2c2c2"
FRAME = "#8c8c8c"
FONT = "Pretendard, 'Noto Sans KR', 'Noto Sans CJK KR', 'Apple SD Gothic Neo', 'Malgun Gothic', sans-serif"

# ───────── 제어 방식의 색 · 마커 · 선 모양(고정) ─────────
FAMILY_ORDER = ["colight", "twohop_colight", "max_pressure", "fixed_time", "observed_program"]
FAMILY_COLOR = {
    "colight": "#257de0",
    "twohop_colight": "#f2a600",
    "max_pressure": "#00b894",
    "fixed_time": "#ec4647",
    "observed_program": "#008a17",
}
FAMILY_SHAPE = {
    "colight": "circle",
    "twohop_colight": "square",
    "max_pressure": "triangle-up",
    "fixed_time": "diamond",
    "observed_program": "cross",
}
SOLID = [1, 0]
# 학습한 방식: 어느 맵에서 학습했는가
TRAINED_DASH = {"6x6": SOLID, "ny28x7": [6, 3]}
TRAINED_ORDER = {"6x6": 1, "ny28x7": 2}
# MaxPressure: 판단 간격(초). 모든 맵에서 돌린 20초가 실선이다.
MAX_PRESSURE_DASH = {20: SOLID, 10: [6, 3], 15: [2, 2], 5: [8, 3, 2, 3]}
OTHER_DASH = [1, 3]

# 계열이 둘뿐인 그림(평균과 최대, 직진과 좌회전)에 쓰는 색 · 마커
PAIR_COLORS = ["#257de0", "#f47230"]
PAIR_SHAPES = ["circle", "triangle-up"]
SINGLE_COLOR = "#257de0"

# 폭만 놓인 자리에 맞추고 높이는 그림이 정한다. 이렇게 두지 않으면 화면이 범례까지 넣어 높이를 맞추느라
# 범례가 여러 줄인 그림의 그림 칸이 눌린다.
FIT_WIDTH = alt.AutoSizeParams(type="fit-x", contains="padding")

# 신호 상태의 색. 적색은 가는 띠로 그려 색을 못 가려도 진행과 정지가 갈린다.
SIGNAL_STATE_COLOR = {"green": "#008a17", "permissive": "#257de0", "yellow": "#f2a600", "red": "#ec4647"}
GO_BAND_PX = 14
STOP_BAND_PX = 3


@alt.theme.register("paper", enable=True)
def paper_theme() -> alt.theme.ThemeConfig:
    """논문 그림 양식: 상자 틀, 옅은 격자, 보통 굵기 글자."""
    return {
        "config": {
            "background": SURFACE,
            "font": FONT,
            "padding": {"left": 6, "right": 14, "top": 8, "bottom": 6},
            "view": {"stroke": FRAME, "strokeWidth": 0.8},
            "axis": {
                "grid": True,
                "gridColor": GRID,
                "gridWidth": 0.7,
                "domain": False,
                "tickColor": AXIS,
                "tickSize": 4,
                "labelColor": INK_MUTED,
                "labelFontSize": 12,
                "titleColor": INK,
                "titleFontSize": 12,
                "titleFontWeight": "normal",
                "titlePadding": 8,
            },
            "axisBand": {"grid": False},
            "legend": {
                "labelColor": INK,
                "labelFontSize": 12,
                "titleColor": INK_MUTED,
                "titleFontSize": 12,
                "titleFontWeight": "normal",
                "symbolStrokeWidth": 2,
                "symbolSize": 90,
                "rowPadding": 4,
                "columnPadding": 18,
            },
            "header": {"labelColor": INK, "labelFontSize": 12, "titleColor": INK_MUTED, "titleFontSize": 12},
            "line": {"strokeWidth": 2},
            "rule": {"color": INK},
        }
    }


# ───────── 제어 방식의 모양 표 ─────────
def controller_styles(controllers: pd.DataFrame) -> pd.DataFrame:
    """제어 방식마다 고정된 색 · 선 모양 · 마커와 범례 순서.

    controllers: dim_controller의 열(controller_label, family, family_label, trained_on_map, decision_interval_s).
    """
    rows = []
    for row in controllers.itertuples(index=False):
        family = row.family
        family_rank = FAMILY_ORDER.index(family) if family in FAMILY_ORDER else len(FAMILY_ORDER)
        if family == "max_pressure" and pd.notna(row.decision_interval_s):
            interval = int(row.decision_interval_s)
            dash, variant_rank = MAX_PRESSURE_DASH.get(interval, OTHER_DASH), interval
        elif isinstance(row.trained_on_map, str) and row.trained_on_map:
            dash = TRAINED_DASH.get(row.trained_on_map, OTHER_DASH)
            variant_rank = TRAINED_ORDER.get(row.trained_on_map, 9)
        else:
            dash, variant_rank = SOLID, 0
        rows.append(
            {
                "controller_label": row.controller_label,
                "family": family,
                "family_label": row.family_label,
                "color": FAMILY_COLOR.get(family, INK_MUTED),
                "shape": FAMILY_SHAPE.get(family, "circle"),
                "dash": dash,
                "order": family_rank * 100 + variant_rank,
            }
        )
    return pd.DataFrame(rows).sort_values("order").reset_index(drop=True)


def _legend(columns: int, title: str | None = None, **more) -> alt.Legend:
    return alt.Legend(title=title, orient="bottom", direction="horizontal", columns=columns, labelLimit=420, **more)


def _line_encodings(labels: Iterable[str], styles: pd.DataFrame, *, columns: int = 2):
    """선 하나가 제어 방식 하나인 그림. 범례는 선의 색과 모양(실선 · 파선)을 보여 준다.

    마커는 계열을 한 번 더 가르는 표시라 범례에 넣지 않는다. 마커를 계열(family) 열에 묶는 까닭:
    방식 이름에 묶으면 범례 없이 두어도 같은 범례로 합쳐져, 범례의 선 표시가 마커로 바뀐다.
    """
    present = styles[styles["controller_label"].isin(set(labels))]
    domain = present["controller_label"].tolist()
    families = present.drop_duplicates("family")
    legend = _legend(columns, symbolType="stroke", symbolSize=520, symbolStrokeWidth=2)
    color = alt.Color("controller_label:N", scale=alt.Scale(domain=domain, range=present["color"].tolist()), legend=legend)
    dash = alt.StrokeDash("controller_label:N", scale=alt.Scale(domain=domain, range=present["dash"].tolist()), legend=legend)
    shape = alt.Shape("family:N", scale=alt.Scale(domain=families["family"].tolist(), range=families["shape"].tolist()), legend=None)
    return color, dash, shape


def _marker_encodings(labels: Iterable[str], styles: pd.DataFrame, *, columns: int = 2):
    """계열마다 제어 방식이 하나뿐인 그림. 범례는 색과 마커를 보여 준다."""
    present = styles[styles["controller_label"].isin(set(labels))]
    domain = present["controller_label"].tolist()
    legend = _legend(columns)
    color = alt.Color("controller_label:N", scale=alt.Scale(domain=domain, range=present["color"].tolist()), legend=legend)
    shape = alt.Shape("controller_label:N", scale=alt.Scale(domain=domain, range=present["shape"].tolist()), legend=legend)
    return color, shape


def _family_encodings(families: Iterable[str], styles: pd.DataFrame, *, title: str | None = None):
    """제어 방식의 이름이 축에 있는 그림. 범례는 계열의 색과 마커를 보여 준다."""
    present = styles[styles["family"].isin(set(families))].drop_duplicates("family")
    domain = present["family_label"].tolist()
    legend = _legend(len(domain), title)
    color = alt.Color("family_label:N", scale=alt.Scale(domain=domain, range=present["color"].tolist()), legend=legend)
    shape = alt.Shape("family_label:N", scale=alt.Scale(domain=domain, range=present["shape"].tolist()), legend=legend)
    return color, shape


def _waiting_scale(values: pd.Series, log_scale: bool) -> alt.Scale:
    """대기시간 축. 로그 눈금은 값의 범위에 맞춘다(10의 거듭제곱까지 넓히면 빈 자리가 커진다)."""
    if not log_scale:
        return alt.Scale(zero=True, nice=True)
    positive = values[values > 0]
    return alt.Scale(type="log", domain=[float(positive.min()) / 1.4, float(positive.max()) * 1.4], nice=False)


def _waiting_title(text: str, log_scale: bool) -> str:
    return f"{text}(초, 로그 눈금)" if log_scale else f"{text}(초)"


def _symlog_ticks(low: float, high: float) -> list[float]:
    """대칭 로그 눈금에 찍을 값: 0과 ±1 · 3 · 10 · 30 · … 가운데 범위 안의 것."""
    steps = [magnitude * 10**power for power in range(0, 6) for magnitude in (1, 3)]
    return sorted({0.0, *[float(v) for v in steps if v <= high], *[-float(v) for v in steps if -v >= low]})


# 차이를 보이는 축의 눈금 글자: 부호를 붙이되 0은 그냥 0
SIGNED_LABEL = "datum.value == 0 ? '0' : format(datum.value, '+,.0f')"


def _hover_points(base: alt.Chart, tooltip: list) -> alt.Chart:
    """가장 가까운 점을 짚어 값을 보여 주는 층. 짚을 자리가 점보다 넓다."""
    hover = alt.selection_point(on="pointerover", nearest=True, empty=False, clear="pointerout")
    return (
        base.mark_point(filled=True, size=80, stroke=SURFACE, strokeWidth=1.5)
        .encode(opacity=alt.condition(hover, alt.value(1), alt.value(0)), tooltip=tooltip)
        .add_params(hover)
    )


# ───────── 제어 방식 비교 ─────────
def controller_means(summary: pd.DataFrame, styles: pd.DataFrame, *, interval: str, log_scale: bool) -> alt.LayerChart:
    """제어 방식별 평균 대기시간(점)과 그 흩어짐(가로 선).

    interval: "ci95" = 평균의 95% 신뢰 구간, "range" = 교통량 세트별 값의 최소~최대, "none" = 선 없음.
    """
    frame = summary.sort_values("mean_waiting_time_s").copy()
    if interval == "ci95":
        frame["low_s"], frame["high_s"] = frame["ci95_low_s"], frame["ci95_high_s"]
    elif interval == "range":
        frame["low_s"], frame["high_s"] = frame["min_waiting_time_s"], frame["max_waiting_time_s"]
    else:
        frame["low_s"], frame["high_s"] = float("nan"), float("nan")
    if log_scale:
        frame["low_s"] = frame["low_s"].clip(lower=frame["mean_waiting_time_s"].min() * 0.5)
    interval_title = {"ci95": "95% 신뢰 구간", "range": "세트별 최소~최대"}.get(interval, "구간")

    color, shape = _family_encodings(frame["family"], styles)
    title = _waiting_title("평균 대기시간", log_scale)
    scale = _waiting_scale(pd.concat([frame["mean_waiting_time_s"], frame["low_s"], frame["high_s"]]).dropna(), log_scale)
    base = alt.Chart(frame).encode(
        y=alt.Y("controller_label:N", sort=frame["controller_label"].tolist(), title=None, axis=alt.Axis(labelLimit=320))
    )
    whiskers = (
        base.transform_filter("isValid(datum.low_s) && isValid(datum.high_s)")
        .mark_rule(strokeWidth=1.3, color=INK)
        .encode(x=alt.X("low_s:Q", title=title, scale=scale), x2="high_s:Q")
    )
    points = base.mark_point(filled=True, size=120, opacity=1, stroke=SURFACE, strokeWidth=1.5).encode(
        x=alt.X("mean_waiting_time_s:Q", title=title, scale=scale),
        color=color,
        shape=shape,
        tooltip=[
            alt.Tooltip("controller_label:N", title="제어 방식"),
            alt.Tooltip("mean_waiting_time_s:Q", title="평균 대기시간(초)", format=",.1f"),
            alt.Tooltip("low_s:Q", title=f"{interval_title} 아래(초)", format=",.1f"),
            alt.Tooltip("high_s:Q", title=f"{interval_title} 위(초)", format=",.1f"),
            alt.Tooltip("n_demand_sets:Q", title="교통량 세트 수"),
            alt.Tooltip("n_runs:Q", title="실행 수"),
            alt.Tooltip("mean_finished_share:Q", title="도착 비율", format=".1%"),
        ],
    )
    return alt.layer(whiskers, points).properties(autosize=FIT_WIDTH, height=alt.Step(32))


def waiting_by_demand(by_demand: pd.DataFrame, styles: pd.DataFrame, *, log_scale: bool) -> alt.LayerChart:
    """교통량 세트 하나가 점 하나. 가로축은 그 세트의 차량 수다."""
    frame = by_demand.sort_values(["controller_label", "demand_vehicles"])
    color, dash, shape = _line_encodings(frame["controller_label"], styles)
    base = alt.Chart(frame).encode(
        x=alt.X(
            "demand_vehicles:Q", title="교통량 세트의 차량 수(대)", scale=alt.Scale(zero=False, nice=True), axis=alt.Axis(format=",.0f")
        ),
        y=alt.Y(
            "mean_waiting_time_s:Q",
            title=_waiting_title("평균 대기시간", log_scale),
            scale=_waiting_scale(frame["mean_waiting_time_s"], log_scale),
        ),
        color=color,
    )
    lines = base.mark_line(strokeWidth=1.5).encode(strokeDash=dash)
    points = base.mark_point(filled=True, size=60, opacity=1, stroke=SURFACE, strokeWidth=1).encode(
        shape=shape,
        tooltip=[
            alt.Tooltip("controller_label:N", title="제어 방식"),
            alt.Tooltip("demand_name:N", title="교통량 세트"),
            alt.Tooltip("demand_vehicles:Q", title="차량 수(대)", format=",.0f"),
            alt.Tooltip("mean_waiting_time_s:Q", title="평균 대기시간(초)", format=",.1f"),
            alt.Tooltip("n_runs:Q", title="평균 낸 실행 수"),
        ],
    )
    return alt.layer(lines, points).properties(autosize=FIT_WIDTH, height=320)


def paired_differences(pairs: pd.DataFrame, styles: pd.DataFrame, *, symlog: bool) -> alt.LayerChart:
    """기준 방식과의 짝 비교: 같은 교통량 세트끼리 뺀 차이의 평균과 95% 신뢰 구간."""
    frame = pairs.sort_values("mean_diff_s").merge(
        styles[["family", "family_label"]].drop_duplicates("family"), left_on="family_a", right_on="family", how="left"
    )
    color, shape = _family_encodings(frame["family_a"], styles)
    values = pd.concat([frame["mean_diff_s"], frame["ci95_low_s"], frame["ci95_high_s"]]).dropna()
    low, high = min(0.0, float(values.min())), max(0.0, float(values.max()))
    if symlog:
        scale = alt.Scale(type="symlog", constant=1, domain=[low * 1.5, high * 1.5], nice=False)
        axis = alt.Axis(values=_symlog_ticks(low * 1.5, high * 1.5), labelExpr=SIGNED_LABEL)
        title = "기준 방식과의 대기시간 차이(초, 대칭 로그 눈금)"
    else:
        scale, axis = alt.Scale(nice=True), alt.Axis(labelExpr=SIGNED_LABEL)
        title = "기준 방식과의 대기시간 차이(초)"
    base = alt.Chart(frame).encode(
        y=alt.Y("controller_a_label:N", sort=frame["controller_a_label"].tolist(), title=None, axis=alt.Axis(labelLimit=320))
    )
    zero = (
        alt.Chart(pd.DataFrame({"zero": [0.0]}))
        .mark_rule(color=FRAME, strokeWidth=1)
        .encode(x=alt.X("zero:Q", title=title, scale=scale, axis=axis))
    )
    whiskers = (
        base.transform_filter("isValid(datum.ci95_low_s) && isValid(datum.ci95_high_s)")
        .mark_rule(strokeWidth=1.3, color=INK)
        .encode(x=alt.X("ci95_low_s:Q", title=title, scale=scale, axis=axis), x2="ci95_high_s:Q")
    )
    points = base.mark_point(filled=True, size=120, opacity=1, stroke=SURFACE, strokeWidth=1.5).encode(
        x=alt.X("mean_diff_s:Q", title=title, scale=scale, axis=axis),
        color=color,
        shape=shape,
        tooltip=[
            alt.Tooltip("controller_a_label:N", title="제어 방식"),
            alt.Tooltip("controller_b_label:N", title="기준 방식"),
            alt.Tooltip("mean_diff_s:Q", title="차이의 평균(초)", format="+,.2f"),
            alt.Tooltip("ci95_low_s:Q", title="95% 신뢰 구간 아래(초)", format="+,.2f"),
            alt.Tooltip("ci95_high_s:Q", title="95% 신뢰 구간 위(초)", format="+,.2f"),
            alt.Tooltip("diff_pct_of_b:Q", title="기준 대비(%)", format="+,.1f"),
            alt.Tooltip("n_demand_sets:Q", title="교통량 세트 수"),
            alt.Tooltip("n_sets_a_shorter:Q", title="기준보다 짧았던 세트 수"),
        ],
    )
    return alt.layer(zero, whiskers, points).properties(autosize=FIT_WIDTH, height=alt.Step(32))


# ───────── 대기시간 분포 ─────────
def waiting_tail(histogram: pd.DataFrame, styles: pd.DataFrame) -> alt.LayerChart:
    """대기시간의 꼬리: 가로축의 시간보다 오래 기다린 차량의 비율."""
    frame = histogram[histogram["bucket_end_s"].notna() & (histogram["share_waiting_longer"] > 0)]
    color, dash, _ = _line_encodings(frame["controller_label"], styles)
    decades = [10.0**-power for power in range(0, 7) if 10.0**-power >= float(frame["share_waiting_longer"].min())]
    base = alt.Chart(frame).encode(
        x=alt.X("bucket_end_s:Q", title="대기시간(초)", scale=alt.Scale(domain=[0, 600], nice=False)),
        y=alt.Y(
            "share_waiting_longer:Q",
            title="이보다 오래 기다린 차량의 비율(로그 눈금)",
            scale=alt.Scale(type="log", domain=[float(frame["share_waiting_longer"].min()) / 1.5, 1.0], nice=False),
            axis=alt.Axis(format="~%", values=decades),
        ),
        color=color,
    )
    lines = base.mark_line().encode(strokeDash=dash)
    hover = _hover_points(
        base,
        [
            alt.Tooltip("controller_label:N", title="제어 방식"),
            alt.Tooltip("bucket_end_s:Q", title="대기시간(초)", format=",.0f"),
            alt.Tooltip("share_waiting_longer:Q", title="이보다 오래 기다린 비율", format=".3%"),
            alt.Tooltip("n_runs:Q", title="모은 실행 수"),
        ],
    )
    return alt.layer(lines, hover).properties(autosize=FIT_WIDTH, height=340)


# ───────── 강남 진단 ─────────
def controllers_across_rules(summary: pd.DataFrame) -> pd.DataFrame:
    """유턴 규칙 그림에 넣을 줄: 두 가지 넘는 규칙에서 돌린 방식과, 그런 방식이 없는 계열의 방식."""
    frame = summary[summary["uturn_rule"].isin(UTURN_RULE_ORDER)]
    n_rules = frame.groupby("controller_label")["uturn_rule"].nunique()
    across = set(n_rules[n_rules >= 2].index)
    families_across = set(frame.loc[frame["controller_label"].isin(across), "family"])
    keep = frame["controller_label"].isin(across) | ~frame["family"].isin(families_across)
    return frame[keep]


def waiting_by_uturn_rule(summary: pd.DataFrame, styles: pd.DataFrame) -> alt.LayerChart:
    """유턴 규칙만 바꿨을 때 방식별 평균 대기시간이 어떻게 달라지는가.

    summary: controllers_across_rules()로 고른 줄(계열마다 방식 하나).
    """
    frame = summary.copy()
    frame["rule_label"] = frame["uturn_rule"].map(UTURN_RULE_SHORT)
    rule_order = [UTURN_RULE_SHORT[rule] for rule in UTURN_RULE_ORDER if rule in set(frame["uturn_rule"])]
    color, shape = _marker_encodings(frame["controller_label"], styles)
    base = alt.Chart(frame).encode(
        x=alt.X("rule_label:N", sort=rule_order, title="유턴 연결을 다루는 규칙", axis=alt.Axis(labelAngle=0)),
        y=alt.Y(
            "mean_waiting_time_s:Q",
            title=_waiting_title("평균 대기시간", True),
            scale=_waiting_scale(frame["mean_waiting_time_s"], True),
        ),
        color=color,
    )
    lines = base.mark_line(strokeWidth=1.5)
    points = base.mark_point(filled=True, size=100, opacity=1, stroke=SURFACE, strokeWidth=1.5).encode(
        shape=shape,
        tooltip=[
            alt.Tooltip("controller_label:N", title="제어 방식"),
            alt.Tooltip("rule_label:N", title="유턴 규칙"),
            alt.Tooltip("mean_waiting_time_s:Q", title="평균 대기시간(초)", format=",.1f"),
            alt.Tooltip("n_runs:Q", title="실행 수"),
            alt.Tooltip("mean_finished_share:Q", title="도착 비율", format=".1%"),
        ],
    )
    return alt.layer(lines, points).properties(autosize=FIT_WIDTH, height=340)


def halts_over_time(halts: pd.DataFrame, styles: pd.DataFrame, *, column: str, y_title: str) -> alt.LayerChart:
    """시뮬레이션 1시간 동안 1분마다 센 멈춘 차량 수."""
    color, dash, _ = _line_encodings(halts["controller_label"], styles)
    base = alt.Chart(halts).encode(
        x=alt.X("minute_no:Q", title="시뮬레이션 시간(분)", scale=alt.Scale(domain=[0, 60], nice=False)),
        y=alt.Y(f"{column}:Q", title=y_title, scale=alt.Scale(zero=True, nice=True), axis=alt.Axis(format=",.0f")),
        color=color,
    )
    lines = base.mark_line().encode(strokeDash=dash)
    hover = _hover_points(
        base,
        [
            alt.Tooltip("controller_label:N", title="제어 방식"),
            alt.Tooltip("minute_no:Q", title="시간(분)"),
            alt.Tooltip(f"{column}:Q", title=y_title, format=",.1f"),
            alt.Tooltip("n_runs:Q", title="평균 낸 실행 수"),
        ],
    )
    return alt.layer(lines, hover).properties(autosize=FIT_WIDTH, height=320)


# ───────── 실측 신호 ─────────
def cycle_by_intersection(plan: pd.DataFrame) -> alt.LayerChart:
    """교차로별 신호 주기: 중앙값(점)과 10~90% 범위(가로 선)."""
    frame = plan.sort_values(["median_cycle_s", "itst_name"], ascending=[False, True])
    low = float(min(frame["p10_cycle_s"].min(), frame["median_cycle_s"].min()))
    high = float(max(frame["p90_cycle_s"].max(), frame["median_cycle_s"].max()))
    pad = max(5.0, (high - low) * 0.1)
    scale = alt.Scale(domain=[low - pad, high + pad], nice=True)
    base = alt.Chart(frame).encode(y=alt.Y("itst_name:N", sort=frame["itst_name"].tolist(), title=None, axis=alt.Axis(labelLimit=200)))
    axis = alt.Axis(labelOverlap="greedy", tickMinStep=1, tickCount=10)  # 범위가 넓으면 눈금을 성기게(양끝 글자가 겹치지 않게)
    whiskers = base.mark_rule(strokeWidth=1.3, color=INK).encode(
        x=alt.X("p10_cycle_s:Q", title="신호 주기(초)", scale=scale, axis=axis), x2="p90_cycle_s:Q"
    )
    points = base.mark_point(filled=True, size=90, opacity=1, color=SINGLE_COLOR, stroke=SURFACE, strokeWidth=1.5).encode(
        x=alt.X("median_cycle_s:Q", title="신호 주기(초)", scale=scale, axis=axis),
        tooltip=[
            alt.Tooltip("itst_name:N", title="교차로"),
            alt.Tooltip("median_cycle_s:Q", title="주기 중앙값(초)", format=",.1f"),
            alt.Tooltip("p10_cycle_s:Q", title="10% 지점(초)", format=",.1f"),
            alt.Tooltip("p90_cycle_s:Q", title="90% 지점(초)", format=",.1f"),
            alt.Tooltip("n_cycles:Q", title="잰 주기 수"),
        ],
    )
    return alt.layer(whiskers, points).properties(autosize=FIT_WIDTH, height=alt.Step(24))


def green_by_intersection(plan: pd.DataFrame) -> alt.Chart:
    """교차로별 녹색 시간의 중앙값: 직진과 좌회전."""
    order = plan.sort_values(["median_cycle_s", "itst_name"], ascending=[False, True])["itst_name"].tolist()
    frame = plan.melt(
        id_vars=["itst_name", "n_cycles"],
        value_vars=["median_through_green_s", "median_left_green_s"],
        var_name="movement",
        value_name="green_s",
    ).dropna(subset=["green_s"])
    names = {"median_through_green_s": "직진", "median_left_green_s": "좌회전"}
    frame["movement"] = frame["movement"].map(names)
    domain = list(names.values())
    legend = _legend(2)
    return (
        alt.Chart(frame)
        .mark_point(filled=True, size=90, opacity=1, stroke=SURFACE, strokeWidth=1.5)
        .encode(
            y=alt.Y("itst_name:N", sort=order, title=None, axis=alt.Axis(labelLimit=200)),
            x=alt.X("green_s:Q", title="녹색 시간의 중앙값(초)", scale=alt.Scale(zero=True, nice=True)),
            color=alt.Color("movement:N", scale=alt.Scale(domain=domain, range=PAIR_COLORS), legend=legend),
            shape=alt.Shape("movement:N", scale=alt.Scale(domain=domain, range=PAIR_SHAPES), legend=legend),
            tooltip=[
                alt.Tooltip("itst_name:N", title="교차로"),
                alt.Tooltip("movement:N", title="동작"),
                alt.Tooltip("green_s:Q", title="녹색 시간 중앙값(초)", format=",.1f"),
            ],
        )
        .properties(autosize=FIT_WIDTH, height=alt.Step(24))
    )


def signal_timeline(intervals: pd.DataFrame) -> alt.LayerChart:
    """교차로 한 곳의 신호 흐름: 진입 방향 · 동작마다 한 줄, 가로는 시각.

    진행(녹색 · 비보호 · 황색)은 굵은 띠, 정지(적색)는 가는 띠다.
    """
    frame = intervals.copy()
    frame["row_label"] = frame["direction_label"] + " " + frame["movement_label"]
    frame["state_label"] = frame["signal_state"].map(SIGNAL_STATE_LABEL)
    states = [state for state in SIGNAL_STATE_ORDER if state in set(frame["signal_state"])]
    domain = [SIGNAL_STATE_LABEL[state] for state in states]
    rows = frame.sort_values(["direction_code", "movement_code"])["row_label"].drop_duplicates().tolist()
    base = alt.Chart(frame).encode(
        y=alt.Y("row_label:N", sort=rows, title=None, axis=alt.Axis(labelLimit=160)),
        x=alt.X("shown_start_at:T", title="시각(한국 시간)", axis=alt.Axis(format="%H:%M", grid=False)),
        x2="shown_end_at:T",
        color=alt.Color(
            "state_label:N",
            scale=alt.Scale(domain=domain, range=[SIGNAL_STATE_COLOR[state] for state in states]),
            legend=_legend(len(domain), symbolType="square"),
        ),
        tooltip=[
            alt.Tooltip("row_label:N", title="방향 · 동작"),
            alt.Tooltip("state_label:N", title="상태"),
            alt.Tooltip("shown_start_at:T", title="시작", format="%H:%M:%S"),
            alt.Tooltip("shown_end_at:T", title="끝", format="%H:%M:%S"),
            alt.Tooltip("duration_s:Q", title="길이(초)", format=",.1f"),
            alt.Tooltip("boundary_note:N", title="경계 시각"),
        ],
    )
    stop = base.transform_filter("datum.signal_state == 'red'").mark_bar(size=STOP_BAND_PX)
    go = base.transform_filter("datum.signal_state != 'red'").mark_bar(size=GO_BAND_PX)
    return alt.layer(stop, go).properties(autosize=FIT_WIDTH, height=alt.Step(26))


# ───────── 수집 상태 ─────────
def session_series(sessions: pd.DataFrame, columns: dict[str, str], *, y_title: str) -> alt.Chart:
    """기록 구간마다 점 하나. columns = {범례 이름: 열 이름} (둘까지).

    구간은 띄엄띄엄 있는 사건이라 선으로 잇지 않는다(며칠 떨어진 두 점을 이으면 그 사이를 잰 것처럼 보인다).
    """
    frame = sessions.melt(
        id_vars=["session_no", "started_at", "origin_label", "session_minutes", "n_fetches"],
        value_vars=list(columns.values()),
        var_name="series",
        value_name="value",
    ).dropna(subset=["value"])
    names = {column: label for label, column in columns.items()}
    frame["series"] = frame["series"].map(names)
    domain = list(columns.keys())
    legend = _legend(len(domain))
    return (
        alt.Chart(frame.sort_values("started_at"))
        .mark_point(filled=True, size=90, opacity=1, stroke=SURFACE, strokeWidth=1.5)
        .encode(
            x=alt.X(
                "started_at:T",
                title="기록 시작(한국 시간)",
                scale=alt.Scale(padding=24),
                axis=alt.Axis(format="%m-%d %H:%M", labelOverlap=True),
            ),
            y=alt.Y("value:Q", title=y_title, scale=alt.Scale(zero=True, nice=True)),
            color=alt.Color("series:N", scale=alt.Scale(domain=domain, range=PAIR_COLORS[: len(domain)]), legend=legend),
            shape=alt.Shape("series:N", scale=alt.Scale(domain=domain, range=PAIR_SHAPES[: len(domain)]), legend=legend),
            tooltip=[
                alt.Tooltip("started_at:T", title="기록 시작", format="%Y-%m-%d %H:%M"),
                alt.Tooltip("origin_label:N", title="받은 경로"),
                alt.Tooltip("series:N", title="값"),
                alt.Tooltip("value:Q", title=y_title, format=",.2f"),
                alt.Tooltip("session_minutes:Q", title="길이(분)", format=",.1f"),
                alt.Tooltip("n_fetches:Q", title="호출 수", format=",.0f"),
            ],
        )
        .properties(autosize=FIT_WIDTH, height=260)
    )


# ───────── 신호 예측 ─────────
# 받은 날 수(순차 값)는 파랑 한 가지의 밝기로, 아직 못 받은 칸은 옅은 회색으로 둔다.
COVERAGE_RAMP = ["#a9cbf3", "#0b4ea2"]
EMPTY_CELL = "#efefef"


def _error_scale(high: float) -> tuple[alt.Scale, list[float]]:
    """오차 축: 대칭 로그 눈금. 1초 안팎과 수십 초가 한 그림에서 함께 읽힌다.
    축의 끝은 가장 큰 값보다 큰 다음 눈금(3 · 10 · 30 · 100 …)으로 잡아 맨 위에도 눈금 글자가 있게 한다."""
    top = next((float(v) for v in _symlog_ticks(0, 10**6) if v >= max(3.0, high * 1.05)), high * 1.15)
    return alt.Scale(type="symlog", constant=1, domain=[0, top], nice=False), _symlog_ticks(0, top)


def forecast_by_session(scores: pd.DataFrame) -> alt.LayerChart:
    """기록 구간마다 모델별 녹색 시작 오차: 중앙값(속 찬 점)과 90번째 백분위수(속 빈 점).

    구간은 띄엄띄엄 있는 사건이라 선으로 잇지 않는다. 예측이 없던 구간(범위 밖)은 점이 없다.
    """
    columns = ["session_start_at", "model_name", "coverage_pct", "median_abs_error_s", "p90_abs_error_s", "state_match_pct", "n_itst_off"]
    frame = scores.dropna(subset=["median_abs_error_s"])[columns].copy()  # 그림에 쓰는 열만(날짜 열은 PNG로 바꿀 때 못 읽는다)
    frame = frame[frame["model_name"].isin(FORECAST_MODEL_ORDER)]  # 비교 모델(pooled_plan · dow_plan)은 표에만
    frame["model_label"] = frame["model_name"].map(FORECAST_MODEL_LABEL)
    domain = [FORECAST_MODEL_LABEL[name] for name in FORECAST_MODEL_ORDER]
    high = float(frame[["median_abs_error_s", "p90_abs_error_s"]].max().max()) if not frame.empty else 3.0
    scale, ticks = _error_scale(high)
    legend = _legend(2)
    base = alt.Chart(frame).encode(
        x=alt.X(
            "session_start_at:T",
            title="기록 시작(한국 시간)",
            scale=alt.Scale(padding=24),
            axis=alt.Axis(format="%m-%d %H:%M", labelOverlap="greedy", tickCount=5),
        ),
        color=alt.Color("model_label:N", scale=alt.Scale(domain=domain, range=PAIR_COLORS), legend=legend),
        shape=alt.Shape("model_label:N", scale=alt.Scale(domain=domain, range=PAIR_SHAPES), legend=legend),
        tooltip=[
            alt.Tooltip("session_start_at:T", title="기록 시작", format="%Y-%m-%d %H:%M"),
            alt.Tooltip("model_label:N", title="모델"),
            alt.Tooltip("coverage_pct:Q", title="범위(%)", format=",.1f"),
            alt.Tooltip("median_abs_error_s:Q", title="오차 중앙값(초)", format=",.2f"),
            alt.Tooltip("p90_abs_error_s:Q", title="오차 90번째 백분위수(초)", format=",.2f"),
            alt.Tooltip("state_match_pct:Q", title="신호 색 맞힘(%)", format=",.1f"),
            alt.Tooltip("n_itst_off:Q", title="빗나간 교차로"),
        ],
    )
    y_title = "녹색 시작 오차(초, 대칭 로그 눈금)"
    p90 = base.mark_point(filled=False, size=90, opacity=1, strokeWidth=1.6).encode(
        y=alt.Y("p90_abs_error_s:Q", title=y_title, scale=scale, axis=alt.Axis(values=ticks))
    )
    # 속 찬 점은 바탕색 테두리만큼 작아 보이므로 속 빈 점보다 크게 그린다
    medians = base.mark_point(filled=True, size=130, opacity=1, stroke=SURFACE, strokeWidth=1.5).encode(
        y=alt.Y("median_abs_error_s:Q", title=y_title, scale=scale, axis=alt.Axis(values=ticks))
    )
    return alt.layer(p90, medians).properties(autosize=FIT_WIDTH, height=280)


def forecast_by_intersection(itst: pd.DataFrame) -> alt.LayerChart:
    """교차로별 녹색 시작 오차: 중앙값(점)에서 90번째 백분위수까지(가로 선)."""
    columns = ["itst_name", "median_abs_error_s", "p90_abs_error_s", "within_2s_pct", "n_greens_predicted", "n_sessions"]
    frame = itst.dropna(subset=["median_abs_error_s"])[columns].sort_values(["median_abs_error_s", "itst_name"], ascending=[False, True])
    high = float(frame["p90_abs_error_s"].max()) if not frame.empty else 3.0
    scale, ticks = _error_scale(high)
    x_title = "녹색 시작 오차(초, 대칭 로그 눈금)"
    base = alt.Chart(frame).encode(y=alt.Y("itst_name:N", sort=frame["itst_name"].tolist(), title=None, axis=alt.Axis(labelLimit=200)))
    whiskers = base.mark_rule(strokeWidth=1.3, color=INK).encode(
        x=alt.X("median_abs_error_s:Q", title=x_title, scale=scale, axis=alt.Axis(values=ticks)), x2="p90_abs_error_s:Q"
    )
    points = base.mark_point(filled=True, size=90, opacity=1, color=SINGLE_COLOR, stroke=SURFACE, strokeWidth=1.5).encode(
        x=alt.X("median_abs_error_s:Q", title=x_title, scale=scale, axis=alt.Axis(values=ticks)),
        tooltip=[
            alt.Tooltip("itst_name:N", title="교차로"),
            alt.Tooltip("median_abs_error_s:Q", title="오차 중앙값(초)", format=",.2f"),
            alt.Tooltip("p90_abs_error_s:Q", title="오차 90번째 백분위수(초)", format=",.2f"),
            alt.Tooltip("within_2s_pct:Q", title="2초 안(%)", format=",.1f"),
            alt.Tooltip("n_greens_predicted:Q", title="예측한 녹색 시작", format=",.0f"),
            alt.Tooltip("n_sessions:Q", title="채점한 기록 구간"),
        ],
    )
    return alt.layer(whiskers, points).properties(autosize=FIT_WIDTH, height=alt.Step(24))


def hour_coverage(coverage: pd.DataFrame) -> alt.LayerChart:
    """요일 종류 × 시마다 실시간 신호를 받은 날 수. 빈칸(옅은 회색)은 아직 못 받은 시간대다."""
    frame = coverage[["day_type", "hour", "n_days", "observed_minutes", "n_plan_intersections"]].copy()  # 날짜 열은 빼고
    frame["day_type_label"] = frame["day_type"].map(DAY_TYPE_LABEL)
    top = max(2, int(frame["n_days"].max()) if not frame.empty else 2)
    base = alt.Chart(frame).encode(
        x=alt.X("hour:O", title="시(한국 시간)", axis=alt.Axis(labelAngle=0, grid=False)),
        y=alt.Y("day_type_label:N", sort=[DAY_TYPE_LABEL[d] for d in DAY_TYPE_ORDER], title=None, axis=alt.Axis(grid=False)),
        tooltip=[
            alt.Tooltip("day_type_label:N", title="요일 종류"),
            alt.Tooltip("hour:O", title="시"),
            alt.Tooltip("n_days:Q", title="받은 날 수"),
            alt.Tooltip("observed_minutes:Q", title="받은 시간(분)", format=",.1f"),
            alt.Tooltip("n_plan_intersections:Q", title="계획표가 있는 교차로"),
        ],
    )
    empty = base.transform_filter("datum.n_days == 0").mark_rect(color=EMPTY_CELL, stroke=SURFACE, strokeWidth=2)
    filled = (
        base.transform_filter("datum.n_days > 0")
        .mark_rect(stroke=SURFACE, strokeWidth=2)
        .encode(
            color=alt.Color(
                "n_days:Q",
                title="받은 날 수",
                scale=alt.Scale(domain=[1, top], range=COVERAGE_RAMP),
                legend=alt.Legend(
                    orient="bottom",
                    direction="horizontal",
                    gradientLength=180,
                    format="d",
                    values=list(range(1, top + 1)) if top <= 8 else alt.Undefined,  # 날 수는 정수라 정수 눈금만
                ),
            )
        )
    )
    return alt.layer(empty, filled).properties(autosize=FIT_WIDTH, height=alt.Step(30))


# ───────── 학습 ─────────
def training_curves(rounds: pd.DataFrame, styles: pd.DataFrame, *, panel_width: int = 300) -> alt.FacetChart:
    """학습 라운드별 검증 평균 대기시간. 학습한 맵마다 칸 하나, 고른 라운드에 마커."""
    frame = rounds.merge(styles[["family", "family_label"]].drop_duplicates("family"), on="family", how="left")
    frame["seed_label"] = "시드 " + frame["train_seed"].astype(int).astype(str)
    frame["panel"] = "학습한 맵: " + frame["trained_on_label"]
    frame["panel_rank"] = frame["trained_on_map"].map(TRAINED_ORDER).fillna(9)
    panels = frame.sort_values(["panel_rank", "panel"])["panel"].drop_duplicates().tolist()
    seeds = sorted(frame["seed_label"].unique())
    seed_dashes = [SOLID, [5, 3], [2, 2], [8, 3, 2, 3]][: len(seeds)]
    color, shape = _family_encodings(frame["family"], styles, title="방식")
    tooltip = [
        alt.Tooltip("family_label:N", title="방식"),
        alt.Tooltip("seed_label:N", title="학습 시드"),
        alt.Tooltip("round_no:Q", title="라운드"),
        alt.Tooltip("valid_avg_waiting_time_s:Q", title="검증 평균 대기시간(초)", format=",.1f"),
        alt.Tooltip("best_valid_waiting_so_far_s:Q", title="그때까지의 최저(초)", format=",.1f"),
        alt.Tooltip("elapsed_hours:Q", title="학습 시간(시간)", format=",.1f"),
    ]
    base = alt.Chart().encode(
        x=alt.X(
            "round_no:Q",
            title="학습 라운드",
            scale=alt.Scale(domain=[0, int(frame["round_no"].max()) + 1], nice=False),
            axis=alt.Axis(tickCount=5),
        ),
        y=alt.Y(
            "valid_avg_waiting_time_s:Q",
            title="검증 평균 대기시간(초, 로그 눈금)",
            scale=_waiting_scale(frame["valid_avg_waiting_time_s"], True),
        ),
        color=color,
        detail="train_run_id:N",
    )
    lines = base.mark_line(strokeWidth=1.5).encode(
        strokeDash=alt.StrokeDash(
            "seed_label:N",
            scale=alt.Scale(domain=seeds, range=seed_dashes),
            legend=_legend(len(seeds), "학습 시드", symbolType="stroke", symbolSize=520),
        )
    )
    hover = base.mark_point(filled=True, size=70, opacity=0).encode(tooltip=tooltip)
    chosen = (
        base.transform_filter("datum.is_selected_round")
        .mark_point(filled=True, size=110, opacity=1, stroke=SURFACE, strokeWidth=1.5)
        .encode(shape=shape, tooltip=tooltip)
    )
    return (
        alt.layer(lines, hover, chosen, data=frame)
        .properties(width=panel_width, height=280)
        .facet(column=alt.Column("panel:N", title=None, sort=panels))
        .resolve_scale(x="shared", y="shared")
    )
