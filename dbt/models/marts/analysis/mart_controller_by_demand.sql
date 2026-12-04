-- 비교의 기본 단위: (교통량 세트, 유턴 규칙) 안에서 제어 방식 1개의 평균.
-- 같은 방식을 여러 번 돌린 것(학습 시드, 오프셋 시드, 시뮬레이터 시드)은 먼저 평균을 내서,
-- 교통량 세트 하나가 표본 하나가 되게 한다. 반복 횟수가 많은 방식이 더 큰 무게를 갖지 않게 하려는 것이다.
-- 모델 입력이나 신호 구성을 일부러 바꾼 진단 실행은 넣지 않는다.

with runs as (

    select *
    from {{ ref('fct_eval_run') }}
    where run_purpose in ('evaluation', 'diagnostic')
      and is_unmodified

),

distributions as (

    select eval_run_id, p95_waiting_s, share_over_120s
    from {{ ref('fct_eval_run_wait_dist') }}

)

select
    runs.map_key,
    runs.demand_set_id,
    coalesce(runs.uturn_rule, 'none')                       as uturn_rule,
    runs.controller_id,
    count(*)::integer                                       as n_runs,
    round(avg(runs.avg_waiting_time_s), 3)                  as mean_waiting_time_s,
    round(avg(runs.avg_travel_speed_kmh), 3)                as mean_travel_speed_kmh,
    round(avg(runs.finished_share), 4)                      as mean_finished_share,
    round(avg(runs.not_inserted_share), 4)                  as mean_not_inserted_share,
    round(avg(distributions.p95_waiting_s), 1)              as mean_p95_waiting_s,
    round(avg(distributions.share_over_120s), 4)            as mean_share_over_120s
from runs
left join distributions using (eval_run_id)
group by runs.map_key, runs.demand_set_id, coalesce(runs.uturn_rule, 'none'), runs.controller_id
