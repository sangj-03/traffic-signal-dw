-- 학습 실행 1회: 설정과, 라운드 기록에서 뽑은 요약(걸린 시간, 고른 라운드).

with runs as (

    select * from {{ ref('stg_training__runs') }}

),

rounds as (

    select
        train_run_id,
        count(*)                                                        as n_rounds,
        round(sum(wall_seconds) / 3600.0, 2)                            as total_hours,
        min(valid_avg_waiting_time_s)                                   as best_valid_waiting_time_s,
        -- 검증 대기시간이 가장 낮은 라운드. 평가에는 이 라운드의 가중치를 쓴다.
        (array_agg(round_no order by valid_avg_waiting_time_s, round_no))[1] as selected_round
    from {{ ref('stg_training__rounds') }}
    group by train_run_id

)

select
    runs.train_run_id,
    runs.train_run_key,
    runs.family,
    runs.model_key,
    runs.trained_on_map,
    runs.train_seed,
    runs.started_at,
    runs.planned_rounds,
    rounds.n_rounds,
    rounds.total_hours,
    rounds.selected_round,
    rounds.best_valid_waiting_time_s,
    runs.generators_per_round,
    runs.episode_length_s,
    runs.decision_interval_s,
    runs.yellow_time_s,
    runs.n_agents,
    runs.n_actions,
    runs.feature_dim,
    runs.n_attention_heads,
    runs.weights_dir
from runs
left join rounds using (train_run_id)
