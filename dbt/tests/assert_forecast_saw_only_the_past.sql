-- 채점에 쓴 모델은 채점한 기록 구간이 시작되기 전에 끝난 자료만 봐야 한다.
-- ml.forecast_run의 CHECK가 train_until을 막고, 여기서는 예측에 쓴 계획의 날짜까지 한 번 더 본다.
{{ config(tags=['forecast']) }}
select
    forecast_green_id,
    session_no,
    model_name,
    train_until,
    session_start_at,
    plan_source_date,
    session_date
from {{ ref('fct_forecast_green') }}
where
    train_until >= session_start_at
    or plan_source_date > session_date
    or (n_train_sessions = 0 and is_predicted)
