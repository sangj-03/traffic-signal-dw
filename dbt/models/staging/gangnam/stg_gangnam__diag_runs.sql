-- 강남 맵 진단 실행 1회. 조건(유턴 규칙, 결정 간격, 입력 상한 등)이 결과와 같은 줄에 있다.
-- 같은 실행(tag)이 결과표 두 곳에 적힌 경우가 있어 하나만 남긴다
-- (값이 서로 같은지는 tests/assert_gangnam_duplicate_tags_agree.sql이 확인한다).

with source as (

    select
        runs.file_id,
        runs.row_no,
        runs.payload,
        regexp_replace(files.rel_path, '^.*/([^/]+)\.csv$', '\1') as source_table
    from {{ source('raw', 'gangnam_diag_runs') }} as runs
    inner join {{ source('ops', 'load_file') }} as files using (file_id)

),

renamed as (

    select
        payload ->> 'tag'                                       as run_tag,
        source_table,
        case source_table
            when 'phaseops' then 'phase_dump'
            when 'sanity_check' then 'sanity_check'
            else 'diagnostic'
        end                                                     as run_purpose,
        payload ->> 'method'                                    as method,
        payload ->> 'uturn'                                     as uturn_rule,
        (payload ->> 'keep')::boolean                           as keeps_empty_phase_slots,
        nullif(payload ->> 'clip', '')::numeric                 as input_clip,
        (payload ->> 'no2hop')::boolean                         as drops_twohop_neighbors,
        (payload ->> 'seed')::integer                           as sumo_seed,
        (payload ->> 'phases4')::integer                        as n_four_phase_signals,
        nullif(payload ->> 'weights', '')                       as weights_ref,
        coalesce(nullif(payload ->> 'route', ''), 'seed_0001.rou.xml') as route_file,
        (regexp_match(payload ->> 'tag', '_mp([0-9]+)$'))[1]::integer as mp_interval_in_tag,
        (payload ->> 'waiting')::numeric                        as avg_waiting_time_s,
        (payload ->> 'speed')::numeric                          as avg_travel_speed_kmh,
        (payload ->> 'vehicles')::integer                       as vehicles_inserted,
        (payload ->> 'finished')::integer                       as vehicles_finished,
        (payload ->> 'not_inserted')::integer                   as vehicles_not_inserted,
        split_part(payload ->> 'ut_fin', '/', 1)::integer       as uturn_vehicles_finished,
        split_part(payload ->> 'ut_fin', '/', 2)::integer       as uturn_vehicles,
        split_part(payload ->> 'other_fin', '/', 1)::integer    as other_vehicles_finished,
        split_part(payload ->> 'other_fin', '/', 2)::integer    as other_vehicles,
        nullif(payload ->> 'halt_end', '')::integer             as halted_at_end,
        nullif(payload ->> 'halt_ut_end', '')::integer          as halted_on_uturn_lanes_at_end,
        nullif(payload ->> 'qmax', '')::numeric                 as max_model_input,
        (payload ->> 'sec')::numeric                            as wall_seconds,
        row_number() over (
            partition by payload ->> 'tag'
            order by source_table, row_no
        )                                                       as copy_no
    from source

),

final as (

    select
        {{ surrogate_key(["'gangnam_diag'", 'run_tag']) }}      as eval_run_id,
        run_tag,
        source_table,
        run_purpose,
        method,
        case method
            when 'maxpressure' then 'max_pressure'
            when 'colight' then 'colight'
            when 'twohop' then 'twohop_colight'
        end                                                     as family,
        case
            when method = 'maxpressure' then null
            when weights_ref ~ 'run_ny/weights' then 'ny28x7'
            else '6x6'
        end                                                     as trained_on_map,
        case
            when method = 'maxpressure' then null
            else coalesce((regexp_match(weights_ref, 'seed([0-9]+)'))[1]::integer, 0)
        end                                                     as train_seed,
        case
            when method = 'maxpressure' then coalesce(mp_interval_in_tag, 20)
        end                                                     as mp_interval_s,
        uturn_rule,
        keeps_empty_phase_slots,
        input_clip,
        drops_twohop_neighbors,
        sumo_seed,
        n_four_phase_signals,
        -- 가중치 칸이 비었거나 경로가 아닌 이름표(team_6x6_seed0)면, 진단 코드의 기본값인
        -- 팀 6×6 학습 모델(시드 0)로 돌린 것이다.
        case
            when method = 'maxpressure' then null
            when weights_ref like '%/%' then weights_ref
            when method = 'colight' then 'team_eval/run_team/weights/average_queue/seed0/best.pt'
            when method = 'twohop' then 'team_eval/run_team/weights/ave_twohop/seed0/best.pt'
        end                                                     as checkpoint_path,
        route_file,
        avg_waiting_time_s,
        avg_travel_speed_kmh,
        vehicles_inserted,
        vehicles_finished,
        vehicles_not_inserted,
        uturn_vehicles,
        uturn_vehicles_finished,
        other_vehicles,
        other_vehicles_finished,
        halted_at_end,
        halted_on_uturn_lanes_at_end,
        max_model_input,
        wall_seconds
    from renamed
    where copy_no = 1

)

select * from final
