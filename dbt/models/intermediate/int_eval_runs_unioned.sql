-- 두 갈래의 실행 결과(격자·공개 맵 평가, 강남 진단)를 같은 열로 맞춰 합친다.
-- 차원 표와 사실 표가 모두 이 모델에서 갈라져 나가므로, 조건을 붙이는 규칙은 여기 한 곳에만 둔다.

with team_eval as (

    select
        runs.eval_run_id,
        'team_eval'                                             as suite,
        'evaluation'                                            as run_purpose,
        runs.eval_set_key,
        runs.method_key                                         as source_method_key,
        eval_sets.map_key,
        eval_sets.demand_kind,
        runs.demand_name,
        controllers.family,
        controllers.trained_on_map,
        case
            when controllers.family = 'max_pressure' then eval_sets.mp_interval_s
            when controllers.family in ('colight', 'twohop_colight') then 5
        end                                                     as decision_interval_s,
        runs.train_seed,
        runs.train_round,
        runs.checkpoint_path,
        runs.offset_seed,
        null::integer                                           as sumo_seed,
        -- 강남 맵에서 팀 환경은 유턴 연결을 어느 신호에도 넣지 않는다(항상 적색).
        -- 관측 프로그램은 프로그램에 적힌 대로 움직인다.
        case
            when eval_sets.map_key <> 'realmap_fix' then null
            when controllers.family = 'observed_program' then 'as_programmed'
            else 'env'
        end                                                     as uturn_rule,
        false                                                   as keeps_empty_phase_slots,
        null::numeric                                           as input_clip,
        false                                                   as drops_twohop_neighbors,
        runs.avg_waiting_time_s,
        runs.avg_travel_speed_kmh,
        runs.avg_travel_time_s,
        runs.vehicles_inserted,
        runs.vehicles_finished,
        runs.vehicles_not_inserted
    from {{ ref('stg_team_eval__runs') }} as runs
    inner join {{ ref('eval_set_catalog') }} as eval_sets using (eval_set_key)
    inner join {{ ref('controller_catalog') }} as controllers using (method_key)

),

gangnam_diag as (

    select
        eval_run_id,
        'gangnam_diag'                                          as suite,
        run_purpose,
        'gangnam_diag'                                          as eval_set_key,
        method                                                  as source_method_key,
        'realmap_fix'                                           as map_key,
        'team'                                                  as demand_kind,
        regexp_replace(route_file, '\.rou\.xml$', '')           as demand_name,
        family,
        trained_on_map,
        case
            when family = 'max_pressure' then mp_interval_s
            else 5
        end                                                     as decision_interval_s,
        train_seed,
        null::integer                                           as train_round,
        checkpoint_path,
        null::integer                                           as offset_seed,
        sumo_seed,
        uturn_rule,
        keeps_empty_phase_slots,
        input_clip,
        drops_twohop_neighbors,
        avg_waiting_time_s,
        avg_travel_speed_kmh,
        null::numeric                                           as avg_travel_time_s,
        vehicles_inserted,
        vehicles_finished,
        vehicles_not_inserted
    from {{ ref('stg_gangnam__diag_runs') }}

)

select * from team_eval
union all
select * from gangnam_diag
