-- 질문 3. 한 맵에서 학습한 모델을 다른 맵에 그대로 써도 되는가?
--
-- 학습한 맵(줄) × 평가한 맵(칸)의 평균 대기시간. 같은 칸의 MaxPressure(학습 없음)를 기준으로 둔다.
-- 조건별 값을 한 줄에 펴는 데 FILTER를 쓴다.

with learned as (

    select
        controllers.family_label,
        trained.map_label                   as trained_on,
        summary.map_key,
        summary.demand_kind,
        summary.mean_waiting_time_s
    from {{ ref('mart_controller_summary') }} as summary
    inner join {{ ref('dim_controller') }} as controllers using (controller_id)
    inner join {{ ref('dim_map') }} as trained on trained.map_key = controllers.trained_on_map
    where controllers.is_learned
      and summary.uturn_rule = 'none'

),

baseline as (

    select
        summary.map_key,
        summary.demand_kind,
        summary.mean_waiting_time_s
    from {{ ref('mart_controller_summary') }} as summary
    inner join {{ ref('dim_controller') }} as controllers using (controller_id)
    where controllers.family = 'max_pressure'
      and controllers.decision_interval_s = 20
      and summary.uturn_rule = 'none'

)

select
    '학습: ' || family_label || ' · ' || trained_on     as "모델",
    max(mean_waiting_time_s) filter (where map_key = '6x6' and demand_kind = 'random')      as "6×6",
    max(mean_waiting_time_s) filter (where map_key = '12x12' and demand_kind = 'random')    as "12×12",
    max(mean_waiting_time_s) filter (where map_key = 'ny28x7' and demand_kind = 'random')   as "뉴욕 28×7 무작위",
    max(mean_waiting_time_s) filter (where map_key = 'hz4x4')                               as "항저우",
    max(mean_waiting_time_s) filter (where map_key = 'jinan3x4')                            as "지난"
from learned
group by family_label, trained_on

union all

select
    '기준: MaxPressure 20초',
    max(mean_waiting_time_s) filter (where map_key = '6x6' and demand_kind = 'random'),
    max(mean_waiting_time_s) filter (where map_key = '12x12' and demand_kind = 'random'),
    max(mean_waiting_time_s) filter (where map_key = 'ny28x7' and demand_kind = 'random'),
    max(mean_waiting_time_s) filter (where map_key = 'hz4x4'),
    max(mean_waiting_time_s) filter (where map_key = 'jinan3x4')
from baseline

order by 1
