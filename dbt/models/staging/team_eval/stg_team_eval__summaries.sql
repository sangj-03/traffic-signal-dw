-- 평가 코드가 직접 쓴 요약(summary.json)을 방식별 한 줄로 편다.
-- 마트에서 다시 계산한 평균이 이 값과 같은지 대조하는 기준으로만 쓴다.

with source as (

    select
        summaries.payload,
        regexp_replace(files.rel_path, '^team_eval/(.+)/summary\.json$', '\1') as eval_set_key
    from {{ source('raw', 'team_eval_summaries') }} as summaries
    inner join {{ source('ops', 'load_file') }} as files using (file_id)

)

select
    source.eval_set_key,
    methods.key                                             as method_key,
    methods.value ->> 'name'                                as summary_label,
    (methods.value ->> 'episodes')::integer                 as n_runs,
    (methods.value ->> 'demands')::integer                  as n_demands,
    (methods.value ->> 'train_seeds')::integer              as n_train_seeds,
    (methods.value ->> 'avg_waiting_time_s')::numeric       as avg_waiting_time_s,
    (methods.value ->> 'avg_travel_speed_kmh')::numeric     as avg_travel_speed_kmh
from source
cross join lateral jsonb_each(source.payload -> 'summary') as methods (key, value)
