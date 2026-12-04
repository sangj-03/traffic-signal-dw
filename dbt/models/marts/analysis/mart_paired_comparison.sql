-- 두 제어 방식의 짝 비교: 같은 교통량 세트에서의 대기시간 차이(A − B).
-- 세트마다 차이를 구한 뒤 그 차이들의 평균과 95% 신뢰 구간(짝 t)을 낸다.
-- 같은 세트끼리 빼므로 세트마다 다른 혼잡도는 상쇄된다.
-- 세트가 1개뿐이면(강남) 구간을 낼 수 없어 빈 값으로 둔다.

with by_demand as (

    select * from {{ ref('mart_controller_by_demand') }}

),

demand_sets as (

    select demand_set_id, demand_kind from {{ ref('dim_demand_set') }}

),

pairs as (

    select
        a.map_key,
        demand_sets.demand_kind,
        a.uturn_rule,
        a.controller_id                                     as controller_a_id,
        b.controller_id                                     as controller_b_id,
        a.demand_set_id,
        a.mean_waiting_time_s                               as waiting_a_s,
        b.mean_waiting_time_s                               as waiting_b_s,
        a.mean_waiting_time_s - b.mean_waiting_time_s       as diff_s
    from by_demand as a
    inner join by_demand as b
        on a.demand_set_id = b.demand_set_id
        and a.uturn_rule = b.uturn_rule
        and a.controller_id <> b.controller_id
    inner join demand_sets
        on demand_sets.demand_set_id = a.demand_set_id

),

summarized as (

    select
        map_key,
        demand_kind,
        uturn_rule,
        controller_a_id,
        controller_b_id,
        count(*)::integer                                   as n_demand_sets,
        avg(waiting_a_s)                                    as mean_waiting_a_s,
        avg(waiting_b_s)                                    as mean_waiting_b_s,
        avg(diff_s)                                         as mean_diff_s,
        stddev_samp(diff_s)                                 as sd_diff_s,
        (count(*) filter (where diff_s > 0))::integer       as n_sets_a_longer,
        (count(*) filter (where diff_s < 0))::integer       as n_sets_a_shorter
    from pairs
    group by map_key, demand_kind, uturn_rule, controller_a_id, controller_b_id

)

select
    summarized.map_key,
    summarized.demand_kind,
    summarized.uturn_rule,
    summarized.controller_a_id,
    controller_a.controller_label                           as controller_a_label,
    summarized.controller_b_id,
    controller_b.controller_label                           as controller_b_label,
    summarized.n_demand_sets,
    round(summarized.mean_waiting_a_s, 2)                   as mean_waiting_a_s,
    round(summarized.mean_waiting_b_s, 2)                   as mean_waiting_b_s,
    round(summarized.mean_diff_s, 2)                        as mean_diff_s,
    round(100.0 * summarized.mean_diff_s / nullif(summarized.mean_waiting_b_s, 0), 1) as diff_pct_of_b,
    round(summarized.mean_diff_s
        - t.t_975::numeric * summarized.sd_diff_s / sqrt(summarized.n_demand_sets::numeric), 2) as ci95_low_s,
    round(summarized.mean_diff_s
        + t.t_975::numeric * summarized.sd_diff_s / sqrt(summarized.n_demand_sets::numeric), 2) as ci95_high_s,
    summarized.n_sets_a_longer,
    summarized.n_sets_a_shorter
from summarized
inner join {{ ref('dim_controller') }} as controller_a
    on controller_a.controller_id = summarized.controller_a_id
inner join {{ ref('dim_controller') }} as controller_b
    on controller_b.controller_id = summarized.controller_b_id
-- 자유도 = 세트 수 − 1. 세트가 1개면 짝이 없어 구간이 빈 값이 된다.
left join {{ ref('t_critical_95') }} as t
    on t.df = summarized.n_demand_sets - 1
