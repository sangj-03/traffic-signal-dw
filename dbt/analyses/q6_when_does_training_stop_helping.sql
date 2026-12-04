-- 질문 6. 학습을 100라운드까지 돌릴 필요가 있었는가?
--
-- 학습 실행마다 "최종 최저값의 5% 안에 처음 들어온 라운드"와 그때까지 걸린 시간을 본다.
-- 누적 최저값(창 함수)으로 라운드별 진행을 만들고, 조건을 처음 만족한 줄을 고른다.

with progress as (

    select
        rounds.train_run_id,
        rounds.round_no,
        rounds.elapsed_hours,
        rounds.best_valid_waiting_so_far_s,
        train_runs.best_valid_waiting_time_s,
        train_runs.total_hours
    from {{ ref('fct_train_round') }} as rounds
    inner join {{ ref('dim_train_run') }} as train_runs using (train_run_id)

),

first_close as (

    select distinct on (train_run_id)
        train_run_id,
        round_no        as round_within_5pct,
        elapsed_hours   as hours_within_5pct
    from progress
    where best_valid_waiting_so_far_s <= best_valid_waiting_time_s * 1.05
    order by train_run_id, round_no

)

select
    case train_runs.family when 'colight' then 'CoLight' else '2-hop CoLight' end   as "모델",
    maps.map_label                                                                  as "학습 맵",
    train_runs.train_seed                                                           as "시드",
    train_runs.n_agents                                                             as "교차로",
    train_runs.selected_round                                                       as "고른 라운드",
    train_runs.best_valid_waiting_time_s                                            as "검증 최저(초)",
    first_close.round_within_5pct                                                   as "5% 안에 든 라운드",
    first_close.hours_within_5pct                                                   as "그때까지(시간)",
    train_runs.total_hours                                                          as "전체(시간)"
from {{ ref('dim_train_run') }} as train_runs
inner join first_close using (train_run_id)
inner join {{ ref('dim_map') }} as maps on maps.map_key = train_runs.trained_on_map
order by maps.map_label, train_runs.family, train_runs.train_seed
