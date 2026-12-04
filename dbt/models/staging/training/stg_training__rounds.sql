-- 학습 라운드 1개: 그 라운드의 학습 지표와, 라운드 끝에 검증용 교통량으로 돌린 결과.

with source as (

    select
        rounds.row_no,
        rounds.payload,
        regexp_replace(files.rel_path, '^team_eval/(.+)/log\.json$', '\1') as train_run_key
    from {{ source('raw', 'train_rounds') }} as rounds
    inner join {{ source('ops', 'load_file') }} as files using (file_id)

)

select
    {{ surrogate_key(['train_run_key']) }}                          as train_run_id,
    train_run_key,
    (payload ->> 'round')::integer                                  as round_no,
    (payload ->> 'epsilon')::numeric                                as epsilon,
    (payload ->> 'epochs')::integer                                 as fit_epochs,
    (payload ->> 'memory')::integer                                 as replay_memory_size,
    (payload ->> 'val_loss')::double precision                      as fit_val_loss,
    (payload ->> 'seconds')::numeric                                as wall_seconds,
    (payload ->> 'train_travel_time')::numeric                      as train_travel_time_s,
    payload ->> 'train_demands'                                     as train_demands,
    payload ->> 'test_demand'                                       as valid_demand,
    (payload ->> 'test_travel_time')::numeric                       as valid_travel_time_s,
    (payload ->> 'test_avg_waiting_time_s')::numeric                as valid_avg_waiting_time_s,
    (payload ->> 'test_avg_travel_speed_kmh')::numeric              as valid_avg_travel_speed_kmh,
    (payload ->> 'test_reward')::numeric                            as valid_reward,
    (payload ->> 'test_vehicles')::integer                          as valid_vehicles_inserted,
    (payload ->> 'test_finished')::integer                          as valid_vehicles_finished,
    (payload ->> 'test_vehicles_not_inserted')::integer             as valid_vehicles_not_inserted
from source
