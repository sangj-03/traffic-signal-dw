"""강남 맵 진단: 유턴 연결을 다루는 규칙만 바꿔 다시 돌린 실행."""
from __future__ import annotations

import pandas as pd
import streamlit as st

from dashboard import charts, ui
from dashboard.labels import UTURN_RULE_LABEL, UTURN_RULE_ORDER, UTURN_RULE_SHORT

st.title("강남 맵 진단")
st.write(
    "실제 도로망(강남 16개 교차로)의 결과는 유턴 연결을 어떻게 다루느냐에 따라 크게 달라집니다. "
    "다른 조건은 그대로 두고 이 규칙만 바꿔 다시 돌린 진단 실행을 방식 × 규칙으로 폅니다."
)

summary = ui.load("controller_summary")
styles = ui.styles()
gangnam = summary[(summary["map_key"] == "realmap_fix") & summary["uturn_rule"].isin(UTURN_RULE_ORDER)]
if gangnam.empty:
    st.info("강남 맵의 실행이 없습니다.")
    st.stop()
rules = [rule for rule in UTURN_RULE_ORDER if rule in set(gangnam["uturn_rule"])]

st.markdown(
    "| 규칙 | 뜻 |\n|---|---|\n"
    + "\n".join(f"| {UTURN_RULE_SHORT[rule]} | {UTURN_RULE_LABEL[rule]} |" for rule in rules)
)

# ───────── 그림 1: 규칙 × 방식 ─────────
st.subheader("규칙에 따른 평균 대기시간")
wide = gangnam.pivot(index="controller_label", columns="uturn_rule", values="mean_waiting_time_s")
wide = wide.reindex([label for label in styles["controller_label"] if label in wide.index])[rules]
wide.columns = [f"{UTURN_RULE_SHORT[rule]}(초)" for rule in wide.columns]
wide = wide.reset_index().rename(columns={"controller_label": "제어 방식"})
ui.figure(
    charts.waiting_by_uturn_rule(charts.controllers_across_rules(gangnam), styles),
    ui.formatted(wide),
    "그림 1. 유턴 규칙에 따른 방식별 평균 대기시간(로그 눈금). 두 가지 넘는 규칙에서 돌린 방식을 선으로 이었고, "
    "한 규칙에서만 돌린 고정 주기와 실제 신호는 점으로 두었습니다. 같은 계열의 다른 변형은 표에 있습니다.",
    key="gangnam_by_rule",
)

# ───────── 그림 2: 시간에 따른 정지 차량 ─────────
st.subheader("시간에 따른 정지 차량")
halts = ui.load("gangnam_halts")
halt_rules = [rule for rule in rules if rule in set(halts["uturn_rule"])]
if not halt_rules:
    st.info("정지 차량을 기록한 진단 실행이 없습니다.")
    st.stop()
col_rule, col_measure = st.columns(2)
rule = col_rule.selectbox(
    "유턴 연결을 다루는 규칙",
    halt_rules,
    format_func=lambda r: UTURN_RULE_LABEL.get(r, r),
    key="gangnam_halt_rule",
)
measures = {
    "교차로 진입 차로 전체": ("halted_vehicles", "멈춰 있는 차량(대)"),
    "유턴 차로만": ("halted_on_uturn_lanes", "유턴 차로에 멈춘 차량(대)"),
}
measure = col_measure.radio("세는 범위", list(measures), horizontal=True, key="gangnam_halt_measure")
column, y_title = measures[measure]
one_rule = halts[halts["uturn_rule"] == rule]
present = set(one_rule["controller_label"])
labels = [label for label in styles["controller_label"] if label in present]

at_minutes = one_rule[one_rule["minute_no"].isin([15, 30, 45])]
halt_table = at_minutes.pivot(index="controller_label", columns="minute_no", values=column).reindex(labels)
halt_table.columns = [f"{int(minute)}분(대)" for minute in halt_table.columns]
# 실행마다 마지막 스냅샷의 시각이 1분 다를 수 있어, 끝 값은 방식마다 마지막으로 센 값을 쓴다
last = one_rule.sort_values("minute_no").groupby("controller_label")[column].last().rename("끝(대)")
runs = one_rule.groupby("controller_label")["n_runs"].max().rename("평균 낸 실행 수")
halt_table = pd.concat([halt_table, last, runs], axis=1).reindex(labels)
halt_table = halt_table.reset_index().rename(columns={"controller_label": "제어 방식", "index": "제어 방식"})
ui.figure(
    charts.halts_over_time(one_rule, styles, column=column, y_title=y_title),
    ui.formatted(halt_table),
    f"그림 2. 시뮬레이션 1시간 동안 1분마다 센, 신호 교차로 16곳의 진입 차로에 멈춰 있던 차량 수"
    f"({measure}, 규칙: {UTURN_RULE_LABEL.get(rule, rule)}). 선이 계속 오르면 들어오는 차량을 빼내지 못하고 쌓이는 것입니다.",
    key=f"gangnam_halts_{rule}_{column}",
)
