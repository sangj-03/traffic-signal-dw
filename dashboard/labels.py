"""창고의 코드 값을 화면에 보일 말로 바꾸는 표."""

from __future__ import annotations

# 강남 맵에서 유턴 연결을 다루는 규칙(fct_eval_run.uturn_rule). 순서는 그림의 가로축 순서다.
UTURN_RULE_ORDER = ["env", "left", "follow", "always", "as_programmed"]
UTURN_RULE_LABEL = {
    "none": "유턴 연결 없음",
    "env": "항상 적색(팀 환경 그대로)",
    "left": "좌회전 신호 때 진행",
    "follow": "같은 진입로 직진을 따라감",
    "always": "항상 진행(양보)",
    "as_programmed": "관측 프로그램대로",
}
UTURN_RULE_SHORT = {
    "env": "항상 적색",
    "left": "좌회전 때",
    "follow": "직진 따라",
    "always": "항상 진행",
    "as_programmed": "관측 프로그램",
}

# 실시간 신호를 받은 경로(dim_signal_session.origin)
ORIGIN_LABEL = {"recording": "이전 녹화", "collector": "수집기"}

# 신호 상태(fct_signal_interval.signal_state). 순서는 범례 순서다.
SIGNAL_STATE_ORDER = ["green", "permissive", "yellow", "red"]
SIGNAL_STATE_LABEL = {
    "green": "녹색(보호 진행)",
    "permissive": "비보호 진행",
    "yellow": "황색",
    "red": "적색",
}

# 구간의 시작 · 끝 시각을 어떻게 정했는가(fct_signal_interval.start_source / end_source)
BOUNDARY_SOURCE_LABEL = {
    "announced": "남은 시간 값으로 계산",
    "midpoint": "앞뒤 관측의 가운데",
}

# 신호 예측의 모델(mart_forecast_session.model_name). 순서는 범례 순서다.
# 그림은 앞의 둘만 그린다. pooled_plan · dow_plan은 비교 모델이라 표(모델 비교 · 불확실성)에만 나온다.
FORECAST_MODEL_ORDER = ["tod_plan", "last_plan"]
FORECAST_MODEL_LABEL = {
    "tod_plan": "시간대 계획표",
    "last_plan": "직전 계획 그대로(비교 기준)",
    "pooled_plan": "여러 날 모은 계획표(비교 모델)",
    "dow_plan": "요일 세 갈래 계획표(비교 모델)",
}
FORECAST_METRIC_LABEL = {
    "mae_s": "평균 절대 오차(초)",
    "within_2s_pct": "2초 안에 맞힌 비율(%)",
    "mae_diff_s": "평균 절대 오차의 차이(초, 앞 − 뒤)",
}

# 요일 종류(토 · 일 · 공휴일은 주말)
DAY_TYPE_ORDER = ["weekday", "weekend"]
DAY_TYPE_LABEL = {"weekday": "평일", "weekend": "주말 · 공휴일"}
