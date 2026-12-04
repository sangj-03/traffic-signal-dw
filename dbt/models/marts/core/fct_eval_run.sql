-- 사실 표: 시뮬레이션 실행 1회.
-- 결과(대기시간 등)와 그 결과가 나온 조건(맵, 교통량 세트, 제어 방식, 유턴 규칙, 시드)이 같은 줄에 있다.

{{ config(indexes=[{'columns': ['eval_run_id'], 'unique': true}, {'columns': ['demand_set_id']}, {'columns': ['controller_id']}]) }}

with runs as (

    select * from {{ ref('int_eval_runs_unioned') }}

)

select
    runs.eval_run_id,
    runs.suite,
    runs.run_purpose,
    runs.eval_set_key,
    runs.source_method_key,

    -- 차원
    runs.map_key,
    {{ surrogate_key(['runs.map_key', 'runs.demand_kind', 'runs.demand_name']) }}                  as demand_set_id,
    {{ surrogate_key(['runs.family', 'runs.trained_on_map', 'runs.decision_interval_s']) }}        as controller_id,

    -- 실행 조건
    runs.train_seed,
    runs.train_round,
    runs.checkpoint_path,
    runs.offset_seed,
    runs.sumo_seed,
    runs.uturn_rule,
    runs.keeps_empty_phase_slots,
    runs.input_clip,
    runs.drops_twohop_neighbors,
    -- 모델 입력이나 신호 구성을 일부러 바꾸지 않은 실행
    (not runs.keeps_empty_phase_slots
        and runs.input_clip is null
        and not runs.drops_twohop_neighbors)                    as is_unmodified,

    -- 결과
    runs.avg_waiting_time_s,
    runs.avg_travel_speed_kmh,
    runs.avg_travel_time_s,
    runs.vehicles_inserted,
    runs.vehicles_finished,
    runs.vehicles_not_inserted,
    runs.vehicles_inserted + runs.vehicles_not_inserted         as demand_vehicles,
    round(runs.vehicles_finished::numeric
        / nullif(runs.vehicles_inserted + runs.vehicles_not_inserted, 0), 4) as finished_share,
    round(runs.vehicles_not_inserted::numeric
        / nullif(runs.vehicles_inserted + runs.vehicles_not_inserted, 0), 4) as not_inserted_share
from runs
