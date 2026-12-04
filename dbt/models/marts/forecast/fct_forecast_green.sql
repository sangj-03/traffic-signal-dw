-- 사실 표: 채점한 녹색 시작 1번(모델별). 지금 판(var forecast_model_version)의 채점만 둔다.
-- 오차 = 실제 녹색 시작 − 가장 가까운 예측(초). 예측이 없으면(범위 밖) 비어 있다.

with runs as (

    select *
    from {{ source('ml', 'forecast_run') }}
    where model_version = '{{ var("forecast_model_version") }}'

),

errors as (

    select * from {{ source('ml', 'forecast_green_error') }}

),

sessions as (

    select session_no, started_at, session_date, start_hour, origin
    from {{ ref('dim_signal_session') }}

)

select
    {{ surrogate_key(['runs.run_id', 'errors.itst_id', 'errors.direction_code', 'errors.movement_code', 'errors.green_start_at']) }} as forecast_green_id,
    runs.run_id,
    runs.model_name,
    sessions.session_no,
    runs.test_session_start                                         as session_start_at,
    sessions.session_date,
    sessions.start_hour,
    {{ forecast_day_type('sessions.session_date') }}                as day_type,
    sessions.origin,
    runs.n_train_sessions,
    runs.train_until,
    errors.itst_id,
    errors.direction_code,
    errors.movement_code,
    errors.green_start_at,
    errors.start_source,
    errors.basis,
    errors.basis <> 'none'                                          as is_predicted,
    errors.plan_cycle_s,
    errors.plan_source_date,
    sessions.session_date - errors.plan_source_date                 as plan_age_days,
    errors.error_s,
    abs(errors.error_s)                                             as abs_error_s
from errors
inner join runs using (run_id)
inner join sessions on sessions.started_at = runs.test_session_start
