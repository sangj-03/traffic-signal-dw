-- 분석 표: 기록 구간 1개 × 모델 1개의 성적.
--   범위       녹색 시작 가운데 예측이 있었던 비율(같은 시간대를 전에 본 적이 있어야 예측한다)
--   오차       예측이 있었던 녹색 시작의 |실제 − 예측| 중앙값 · 90번째 백분위수(열에 아홉은 이 안)
--   색 맞힘    관측된 순간마다 예측한 색(녹색 · 황색 · 적색)이 맞은 비율(예측이 있었던 관측만)
--   빗나간 교차로  오차 중앙값이 5초를 넘은 교차로 수. 같은 시간대를 맞히던 모델이 갑자기 빗나가면 신호 계획이 바뀐 것이다.

with greens as (

    select * from {{ ref('fct_forecast_green') }}

),

runs as (

    select run_id, model_name, test_session_start, n_train_sessions, n_plan_entries
    from {{ source('ml', 'forecast_run') }}
    where model_version = '{{ var("forecast_model_version") }}'

),

states as (

    select
        run_id,
        sum(n_obs)                                          as n_obs,
        sum(n_obs) filter (where basis <> 'none')           as n_obs_predicted,
        sum(n_correct)                                      as n_obs_correct
    from {{ source('ml', 'forecast_state_score') }}
    group by run_id

),

by_itst as (

    select
        run_id,
        itst_id,
        percentile_cont(0.5) within group (order by abs_error_s) as median_abs_error_s
    from greens
    where is_predicted
    group by run_id, itst_id

),

itst_flags as (

    select
        run_id,
        count(*)                                            as n_itst_predicted,
        count(*) filter (where median_abs_error_s > 5)      as n_itst_off
    from by_itst
    group by run_id

),

by_run as (

    select
        run_id,
        count(*)                                            as n_greens,
        count(*) filter (where is_predicted)                as n_greens_predicted,
        percentile_cont(0.5) within group (order by abs_error_s) filter (where is_predicted) as median_abs_error_s,
        percentile_cont(0.9) within group (order by abs_error_s) filter (where is_predicted) as p90_abs_error_s,
        avg((abs_error_s <= 2)::int) filter (where is_predicted) as share_within_2s,
        percentile_cont(0.5) within group (order by plan_age_days) filter (where is_predicted) as median_plan_age_days,
        count(*) filter (where basis = 'other_day_type')    as n_greens_other_day_type
    from greens
    group by run_id

),

sessions as (

    select * from {{ ref('dim_signal_session') }}

)

select
    runs.run_id,
    runs.model_name,
    sessions.session_no,
    sessions.started_at                                                 as session_start_at,
    sessions.session_date,
    sessions.start_hour,
    {{ forecast_day_type('sessions.session_date') }}                    as day_type,
    sessions.origin,
    sessions.session_minutes,
    runs.n_train_sessions,
    runs.n_plan_entries,
    coalesce(by_run.n_greens, 0)                                        as n_greens,
    coalesce(by_run.n_greens_predicted, 0)                              as n_greens_predicted,
    round(100.0 * by_run.n_greens_predicted / nullif(by_run.n_greens, 0), 1) as coverage_pct,
    round(by_run.median_abs_error_s::numeric, 2)                        as median_abs_error_s,
    round(by_run.p90_abs_error_s::numeric, 2)                           as p90_abs_error_s,
    round(100.0 * by_run.share_within_2s, 1)                            as within_2s_pct,
    by_run.median_plan_age_days,
    coalesce(by_run.n_greens_other_day_type, 0)                         as n_greens_other_day_type,
    coalesce(states.n_obs, 0)                                           as n_obs,
    coalesce(states.n_obs_predicted, 0)                                 as n_obs_predicted,
    round(100.0 * states.n_obs_correct / nullif(states.n_obs_predicted, 0), 1) as state_match_pct,
    coalesce(itst_flags.n_itst_predicted, 0)                            as n_itst_predicted,
    coalesce(itst_flags.n_itst_off, 0)                                  as n_itst_off
from runs
inner join sessions on sessions.started_at = runs.test_session_start
left join by_run using (run_id)
left join states using (run_id)
left join itst_flags using (run_id)
