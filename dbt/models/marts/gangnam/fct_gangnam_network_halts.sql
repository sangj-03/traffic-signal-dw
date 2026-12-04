-- 사실 표: 강남 진단 실행 1회 × 1분 스냅샷의 맵 전체 정지 차량 수.
-- 유턴 차로에 멈춘 차량 수를 함께 둬서, 정체가 유턴 차로에서 시작해 퍼지는지 볼 수 있다.

with signal_halts as (

    select * from {{ ref('fct_gangnam_signal_halts') }}

),

uturn_lanes as (

    -- 유턴 차로 값은 스냅샷마다 하나다(교차로별 줄에 같은 값이 반복돼 있다).
    select
        eval_run_id,
        snapshot_no,
        max(halted_on_uturn_lanes) as halted_on_uturn_lanes
    from {{ ref('stg_gangnam__diag_halts') }}
    group by eval_run_id, snapshot_no

)

select
    signal_halts.eval_run_id,
    signal_halts.snapshot_no,
    min(signal_halts.sim_time_s)                as sim_time_s,
    sum(signal_halts.halted_vehicles)::integer  as halted_vehicles,
    max(signal_halts.halted_vehicles)           as max_halted_at_one_signal,
    max(uturn_lanes.halted_on_uturn_lanes)      as halted_on_uturn_lanes
from signal_halts
inner join uturn_lanes using (eval_run_id, snapshot_no)
group by signal_halts.eval_run_id, signal_halts.snapshot_no
