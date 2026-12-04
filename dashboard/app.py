"""대시보드의 진입 파일: streamlit run dashboard/app.py (프로젝트 폴더에서, 또는 make dashboard)

화면은 dashboard/views/ 아래에 하나씩 있다. 자료는 창고의 마트만 읽는다(dashboard/queries.py).
"""

from __future__ import annotations

import sys
from pathlib import Path

# streamlit은 이 파일의 폴더만 모듈 경로에 넣는다. 화면들이 `dashboard` 패키지를 부를 수 있게 프로젝트 폴더를 더한다.
PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import streamlit as st  # noqa: E402

from dashboard import data, ui  # noqa: E402

VIEWS = Path(__file__).resolve().parent / "views"

st.set_page_config(page_title="교통 신호 제어 실험 데이터 웨어하우스", layout="centered")

try:
    ui.load("controllers")
except Exception as error:  # 자료가 없으면 어느 화면도 그릴 수 없다. 까닭과 할 일을 보여 주고 멈춘다
    st.title("자료를 읽지 못했습니다")
    st.write("창고(DB)가 떠 있는지 확인하거나(`make up`), DB 없이 보려면 내보낸 파일을 먼저 만듭니다(`make export`).")
    st.code(f"{type(error).__name__}: {error}")
    st.stop()

page = st.navigation(
    {
        "창고": [
            st.Page(VIEWS / "overview.py", title="개요", default=True),
            st.Page(VIEWS / "collection.py", title="수집 상태", url_path="collection"),
        ],
        "실험 결과": [
            st.Page(VIEWS / "compare.py", title="제어 방식 비교", url_path="compare"),
            st.Page(VIEWS / "distribution.py", title="대기시간 분포", url_path="distribution"),
            st.Page(VIEWS / "gangnam.py", title="강남 맵 진단", url_path="gangnam"),
            st.Page(VIEWS / "training.py", title="학습 곡선", url_path="training"),
        ],
        "실측 신호": [
            st.Page(VIEWS / "signal.py", title="신호 계획", url_path="signal"),
            st.Page(VIEWS / "forecast.py", title="신호 예측", url_path="forecast"),
        ],
    }
)

if data.is_sample():
    st.warning("예시 자료로 띄운 화면입니다. 값은 모두 지어낸 것이고 실제 실험 결과가 아닙니다.")
ui.status_banner()

with st.sidebar:
    st.caption(ui.source_note())
    if st.button("자료 다시 읽기"):
        st.cache_data.clear()
        st.rerun()

page.run()
