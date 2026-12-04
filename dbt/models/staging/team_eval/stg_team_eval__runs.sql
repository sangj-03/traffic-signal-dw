-- 평가 결과표의 한 줄 = 시뮬레이션 실행 1회.
-- 평가 묶음(eval_set_key)은 파일 경로에서, 나머지는 CSV 열에서 온다.

with source as (

    select
        runs.file_id,
        runs.row_no,
        runs.payload,
        files.rel_path
    from {{ source('raw', 'team_eval_runs') }} as runs
    inner join {{ source('ops', 'load_file') }} as files using (file_id)

),

renamed as (

    select
        file_id,
        row_no,
        -- team_eval/<평가 묶음>/runs.csv
        regexp_replace(rel_path, '^team_eval/(.+)/runs\.csv$', '\1')  as eval_set_key,
        payload ->> 'method'                                          as method_key,
        payload ->> 'name'                                            as method_label,
        payload ->> 'demand'                                          as demand_name,
        nullif(payload ->> 'train_seed', '')::integer                 as train_seed,
        nullif(payload ->> 'round', '')::integer                      as train_round,
        nullif(payload ->> 'offset_seed', '')::integer                as offset_seed,
        nullif(payload ->> 'checkpoint', '')                          as checkpoint_path,
        (payload ->> 'avg_waiting_time_s')::numeric                   as avg_waiting_time_s,
        (payload ->> 'avg_travel_speed_kmh')::numeric                 as avg_travel_speed_kmh,
        (payload ->> 'avg_travel_time_s')::numeric                    as avg_travel_time_s,
        (payload ->> 'paper_travel_time_s')::numeric                  as paper_travel_time_s,
        (payload ->> 'vehicles_inserted')::integer                    as vehicles_inserted,
        (payload ->> 'vehicles_finished')::integer                    as vehicles_finished,
        (payload ->> 'vehicles_not_inserted')::integer                as vehicles_not_inserted
    from source

)

select
    {{ surrogate_key(["'team_eval'", 'eval_set_key', 'method_key', 'demand_name', 'train_seed', 'train_round', 'offset_seed']) }} as eval_run_id,
    *
from renamed
