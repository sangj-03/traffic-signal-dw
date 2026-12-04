-- 분석 표: 교차로 1곳 × 모델 1개의 성적(지금 판의 채점 전체). 마지막으로 채점한 구간의 오차를 함께 두어
-- 어느 교차로가 최근에 빗나가기 시작했는지(신호 계획이 바뀌었는지) 볼 수 있게 한다.

with greens as (

    select * from {{ ref('fct_forecast_green') }}
    where is_predicted

),

overall as (

    select
        model_name,
        itst_id,
        count(distinct session_no)                                          as n_sessions,
        count(*)                                                            as n_greens_predicted,
        percentile_cont(0.5) within group (order by abs_error_s)            as median_abs_error_s,
        percentile_cont(0.9) within group (order by abs_error_s)            as p90_abs_error_s,
        avg((abs_error_s <= 2)::int)                                        as share_within_2s,
        max(session_no)                                                     as last_session_no
    from greens
    group by model_name, itst_id

),

last_session as (

    select
        greens.model_name,
        greens.itst_id,
        percentile_cont(0.5) within group (order by greens.abs_error_s)     as last_median_abs_error_s
    from greens
    inner join overall
        on overall.model_name = greens.model_name
        and overall.itst_id = greens.itst_id
        and overall.last_session_no = greens.session_no
    group by greens.model_name, greens.itst_id

),

states as (

    select
        runs.model_name,
        scores.itst_id,
        sum(scores.n_correct)::numeric / nullif(sum(scores.n_obs), 0)       as share_state_match
    from {{ source('ml', 'forecast_state_score') }} as scores
    inner join {{ source('ml', 'forecast_run') }} as runs using (run_id)
    where runs.model_version = '{{ var("forecast_model_version") }}'
      and scores.basis <> 'none'
    group by runs.model_name, scores.itst_id

)

select
    overall.model_name,
    overall.itst_id,
    intersections.itst_name,
    overall.n_sessions,
    overall.n_greens_predicted,
    round(overall.median_abs_error_s::numeric, 2)               as median_abs_error_s,
    round(overall.p90_abs_error_s::numeric, 2)                  as p90_abs_error_s,
    round(100.0 * overall.share_within_2s, 1)                   as within_2s_pct,
    round(100.0 * states.share_state_match, 1)                  as state_match_pct,
    overall.last_session_no,
    round(last_session.last_median_abs_error_s::numeric, 2)     as last_median_abs_error_s
from overall
left join last_session using (model_name, itst_id)
left join states using (model_name, itst_id)
left join {{ ref('dim_intersection') }} as intersections
    on intersections.map_key = 'realmap_fix'
    and intersections.itst_id = overall.itst_id
