"""개요: 이 창고에 무엇이 얼마나 들어 있는가."""

from __future__ import annotations

import streamlit as st

from dashboard import prepare, ui

st.title("교통 신호 제어 실험 데이터 웨어하우스")
st.write(
    "강화학습 교통 신호 제어 실험의 결과(시뮬레이션 평가, 학습 기록, 강남 맵 진단)와 "
    "서울시가 공개하는 실시간 신호 정보를 한 창고에 모아, 검사를 통과한 표로 만든 것입니다. "
    "이 화면들은 그 표(마트)만 읽습니다."
)

st.subheader("자료가 흐르는 길")
st.markdown(
    """
| 층 | 하는 일 | 만드는 것 |
|---|---|---|
| 수집 | 실시간 신호 API를 하루 세 번, 15분씩 받아 파일로 남긴다 | Airflow가 정해진 시각에 실행 |
| raw | 원본 파일을 고치지 않고 그대로 넣는다. 같은 파일은 두 번 들어가지 않는다 | 파이썬 적재기 |
| staging | 형을 맞추고 이름을 정리한다 | dbt 뷰 |
| marts | 분석에 쓰는 사실 표 · 차원 표 · 요약 표 | dbt 표, 검사 통과 후 공개 |
| ml | 받은 기록 구간마다, 그보다 먼저 받은 자료만으로 신호를 예측해 채점한다(성적은 다시 marts로) | 파이썬 채점기, 수집 뒤 Airflow가 실행 |
"""
)

st.subheader("표와 줄 수")
counts = ui.load("table_counts")
ui.show_table(ui.table(counts, {"table_name": "표", "grain": "한 줄의 뜻", "n_rows": "줄 수"}))
st.caption("사실 표(fct_)는 잰 값을, 차원 표(dim_)는 그 값을 가르는 기준을 담습니다. 줄 수는 지금 창고에 든 값입니다.")

st.subheader("원본 종류별 적재")
inventory = prepare.to_kst(ui.load("load_inventory"), ["last_loaded_at"])
inventory["last_loaded_at"] = inventory["last_loaded_at"].dt.strftime("%Y-%m-%d %H:%M")
ui.show_table(
    ui.table(
        inventory,
        {
            "source_label": "원본",
            "n_files": "파일 수",
            "n_rows": "줄 수",
            "size_mb": "원본 크기(MB)",
            "last_loaded_at": "마지막 적재(한국 시간)",
        },
    )
)

sessions = prepare.sessions(ui.load("sessions"))
if not sessions.empty:
    last = sessions.sort_values("started_at").iloc[-1]
    st.subheader("가장 최근에 받은 실시간 신호")
    st.write(
        f"{last['started_at']:%Y-%m-%d %H:%M}부터 {last['session_minutes']:.0f}분 동안 "
        f"{int(last['n_fetches']):,}번 받았습니다({last['origin_label']}). "
        "기록 구간마다의 상태는 '수집 상태' 화면에 있습니다."
    )
