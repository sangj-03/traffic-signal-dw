-- 맵 × 교통량 종류 × 유턴 규칙 × 제어 방식의 요약. 표본은 교통량 세트다.
-- 평균 대기시간만 보지 않도록 도착 완료율·진입 못 한 비율·상위 5% 대기를 함께 둔다.

with by_demand as (

    select * from {{ ref('mart_controller_by_demand') }}

),

demand_sets as (

    select demand_set_id, demand_kind from {{ ref('dim_demand_set') }}

)

select
    by_demand.map_key,
    demand_sets.demand_kind,
    by_demand.uturn_rule,
    by_demand.controller_id,
    controllers.controller_label,
    count(*)::integer                                       as n_demand_sets,
    sum(by_demand.n_runs)::integer                          as n_runs,
    round(avg(by_demand.mean_waiting_time_s), 2)            as mean_waiting_time_s,
    round(stddev_samp(by_demand.mean_waiting_time_s), 2)    as sd_waiting_time_s,
    round(min(by_demand.mean_waiting_time_s), 2)            as min_waiting_time_s,
    round(max(by_demand.mean_waiting_time_s), 2)            as max_waiting_time_s,
    round(avg(by_demand.mean_travel_speed_kmh), 2)          as mean_travel_speed_kmh,
    round(avg(by_demand.mean_finished_share), 4)            as mean_finished_share,
    round(avg(by_demand.mean_not_inserted_share), 4)        as mean_not_inserted_share,
    round(avg(by_demand.mean_p95_waiting_s), 1)             as mean_p95_waiting_s
from by_demand
inner join demand_sets using (demand_set_id)
inner join {{ ref('dim_controller') }} as controllers using (controller_id)
group by
    by_demand.map_key,
    demand_sets.demand_kind,
    by_demand.uturn_rule,
    by_demand.controller_id,
    controllers.controller_label
