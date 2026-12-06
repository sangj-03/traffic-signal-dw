-- 기록 구간마다 네 모델의 채점이 있어야 한다(지금 판). 없으면 수집 뒤의 채점(python -m predict score)이 돌지 않은 것이다.
-- dow_plan은 모델을 정한 뒤에 시작한 구간만 채점하므로(vars.forecast_dow_plan_first_test_from) 그 전 구간은 묻지 않는다.
-- 채점 전에 dbt build를 돌리는 순서(예: 처음 만들 때)에서는 당연히 비므로 경고로 둔다.
{{ config(severity='warn', tags=['forecast']) }}

select
    sessions.session_no,
    sessions.started_at,
    models.model_name
from {{ ref('dim_signal_session') }} as sessions
cross join (values ('tod_plan'), ('last_plan'), ('pooled_plan'), ('dow_plan')) as models (model_name)
left join {{ source('ml', 'forecast_run') }} as runs
    on
        sessions.started_at = runs.test_session_start
        and models.model_name = runs.model_name
        and runs.model_version = '{{ var("forecast_model_version") }}'
where
    runs.run_id is null
    and not (
        models.model_name = 'dow_plan'
        and sessions.started_at < '{{ var("forecast_dow_plan_first_test_from") }}'::timestamptz
    )
