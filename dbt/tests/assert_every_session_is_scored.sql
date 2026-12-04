-- 기록 구간마다 세 모델의 채점이 있어야 한다(지금 판). 없으면 수집 뒤의 채점(python -m predict score)이 돌지 않은 것이다.
-- 채점 전에 dbt build를 돌리는 순서(예: 처음 만들 때)에서는 당연히 비므로 경고로 둔다.
{{ config(severity='warn', tags=['forecast']) }}

select
    sessions.session_no,
    sessions.started_at,
    models.model_name
from {{ ref('dim_signal_session') }} as sessions
cross join (values ('tod_plan'), ('last_plan'), ('pooled_plan')) as models (model_name)
left join {{ source('ml', 'forecast_run') }} as runs
    on
        sessions.started_at = runs.test_session_start
        and models.model_name = runs.model_name
        and runs.model_version = '{{ var("forecast_model_version") }}'
where runs.run_id is null
