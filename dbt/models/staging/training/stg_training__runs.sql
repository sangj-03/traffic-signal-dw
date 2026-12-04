-- 학습 실행 1회의 설정. 학습한 맵은 설정에 적힌 시나리오 경로에서 읽는다.

with source as (

    select
        runs.payload,
        regexp_replace(files.rel_path, '^team_eval/(.+)/run\.json$', '\1') as train_run_key
    from {{ source('raw', 'train_runs') }} as runs
    inner join {{ source('ops', 'load_file') }} as files using (file_id)

)

select
    {{ surrogate_key(['train_run_key']) }}                          as train_run_id,
    train_run_key,
    payload ->> 'model'                                             as model_key,
    case payload ->> 'model'
        when 'average_queue' then 'colight'
        when 'ave_twohop' then 'twohop_colight'
    end                                                             as family,
    (regexp_match(payload ->> 'sumocfg', 'scenario/([^/]+)/'))[1]   as trained_on_map,
    (payload ->> 'seed')::integer                                   as train_seed,
    (payload ->> 'rounds')::integer                                 as planned_rounds,
    (payload ->> 'generators')::integer                             as generators_per_round,
    (payload ->> 'episode_length')::integer                         as episode_length_s,
    (payload ->> 'delta_time')::integer                             as decision_interval_s,
    (payload ->> 'yellow_time')::integer                            as yellow_time_s,
    (payload ->> 'num_agents')::integer                             as n_agents,
    (payload ->> 'num_actions')::integer                            as n_actions,
    (payload ->> 'feature_dim')::integer                            as feature_dim,
    (payload ->> 'n_heads')::integer                                as n_attention_heads,
    (payload ->> 'max_lane_num')::integer                           as max_lane_num,
    payload ->> 'phases'                                            as phase_scheme,
    (payload ->> 'started')::timestamp at time zone 'Asia/Seoul'    as started_at,
    payload ->> 'weights_dir'                                       as weights_dir
from source
