-- 사실 표: 강남 진단 실행 1회 × 신호 교차로 1곳의 요약.
-- 정지 차량(1분 스냅샷의 평균·최대)과, 학습 모델이면 한 신호를 가장 오래 유지한 시간을 둔다.

with signals as (

    select * from {{ ref('stg_gangnam__diag_signals') }}

),

halts as (

    select
        eval_run_id,
        intersection_id,
        count(*)::integer                               as n_snapshots,
        round(avg(halted_vehicles), 1)                  as mean_halted_vehicles,
        max(halted_vehicles)                            as max_halted_vehicles,
        -- 마지막 10분 평균. 전체 평균보다 크면 끝까지 쌓이고 있었다는 뜻이다.
        round(avg(halted_vehicles) filter (where sim_time_s > 3000), 1) as mean_halted_last_10min
    from {{ ref('fct_gangnam_signal_halts') }}
    group by eval_run_id, intersection_id

)

select
    signals.eval_run_id,
    {{ surrogate_key(["'realmap_fix'", 'signals.tl_id']) }}         as intersection_id,
    cardinality(string_to_array(signals.phase_names, ','))          as n_phases,
    signals.phase_names,
    signals.longest_hold_s,
    halts.n_snapshots,
    halts.mean_halted_vehicles,
    halts.max_halted_vehicles,
    halts.mean_halted_last_10min
from signals
left join halts
    on halts.eval_run_id = signals.eval_run_id
    and halts.intersection_id = {{ surrogate_key(["'realmap_fix'", 'signals.tl_id']) }}
