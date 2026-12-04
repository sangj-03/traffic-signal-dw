-- 사실 표: 학습 실행 1회 × 라운드 1개.

with rounds as (

    select * from {{ ref('stg_training__rounds') }}

),

runs as (

    select train_run_id, selected_round from {{ ref('dim_train_run') }}

)

select
    rounds.train_run_id,
    rounds.round_no,
    rounds.round_no = runs.selected_round                           as is_selected_round,
    rounds.epsilon,
    rounds.fit_epochs,
    rounds.fit_val_loss,
    rounds.replay_memory_size,
    rounds.wall_seconds,
    round(sum(rounds.wall_seconds) over (
        partition by rounds.train_run_id order by rounds.round_no
    ) / 3600.0, 3)                                                  as elapsed_hours,
    rounds.train_travel_time_s,
    rounds.valid_demand,
    rounds.valid_avg_waiting_time_s,
    -- 지금까지의 검증 최저값. 학습이 나아지다 멈추는 지점을 보는 데 쓴다.
    min(rounds.valid_avg_waiting_time_s) over (
        partition by rounds.train_run_id order by rounds.round_no
    )                                                               as best_valid_waiting_so_far_s,
    rounds.valid_avg_travel_speed_kmh,
    rounds.valid_travel_time_s,
    rounds.valid_reward,
    rounds.valid_vehicles_inserted,
    rounds.valid_vehicles_finished,
    rounds.valid_vehicles_not_inserted
from rounds
inner join runs using (train_run_id)
