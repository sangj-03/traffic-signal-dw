-- 평가 코드가 직접 쓴 요약(summary.json)과, 사실 표에서 다시 낸 값이 같아야 한다.
-- 적재 · 정제 · 합치기 · 차원 연결을 거치는 동안 줄이 빠지거나 불어나면 여기서 걸린다.

with recomputed as (

    select
        eval_set_key,
        source_method_key                   as method_key,
        count(*)                            as n_runs,
        count(distinct demand_set_id)       as n_demands,
        avg(avg_waiting_time_s)             as avg_waiting_time_s,
        avg(avg_travel_speed_kmh)           as avg_travel_speed_kmh
    from {{ ref('fct_eval_run') }}
    where suite = 'team_eval'
    group by eval_set_key, source_method_key

)

select
    summaries.eval_set_key,
    summaries.method_key,
    summaries.n_runs                as summary_n_runs,
    recomputed.n_runs               as fact_n_runs,
    summaries.avg_waiting_time_s    as summary_waiting_s,
    recomputed.avg_waiting_time_s   as fact_waiting_s
from {{ ref('stg_team_eval__summaries') }} as summaries
left join recomputed using (eval_set_key, method_key)
where recomputed.eval_set_key is null
   or summaries.n_runs <> recomputed.n_runs
   or summaries.n_demands <> recomputed.n_demands
   or abs(summaries.avg_waiting_time_s - recomputed.avg_waiting_time_s) > 0.001
   or abs(summaries.avg_travel_speed_kmh - recomputed.avg_travel_speed_kmh) > 0.001
