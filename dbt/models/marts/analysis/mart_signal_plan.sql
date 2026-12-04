-- 기록 구간 × 교차로별 실제 신호 계획: 주기와 동작별 녹색 시간(중앙값).
-- 주기는 한 번이라도 온전히 관측한 녹색 간격으로만 구한다.

with cycles as (

    select *
    from {{ ref('fct_signal_cycle') }}
    where cycle_s is not null

),

sessions as (

    select
        session_no,
        started_at          as session_start_at,
        session_minutes
    from {{ ref('dim_signal_session') }}

),

by_intersection as (

    select
        session_no,
        itst_id,
        count(*)                                                        as n_cycles,
        count(distinct (direction_code, movement_code))                 as n_movements,
        percentile_cont(0.5) within group (order by cycle_s)            as median_cycle_s,
        percentile_cont(0.1) within group (order by cycle_s)            as p10_cycle_s,
        percentile_cont(0.9) within group (order by cycle_s)            as p90_cycle_s,
        percentile_cont(0.5) within group (order by green_s) filter (where movement_code = 'St') as median_through_green_s,
        percentile_cont(0.5) within group (order by green_s) filter (where movement_code = 'Lt') as median_left_green_s
    from cycles
    group by session_no, itst_id

)

select
    by_intersection.session_no,
    sessions.session_start_at,
    sessions.session_minutes,
    by_intersection.itst_id,
    intersections.itst_name,
    by_intersection.n_cycles,
    by_intersection.n_movements,
    round(by_intersection.median_cycle_s::numeric, 1)           as median_cycle_s,
    round(by_intersection.p10_cycle_s::numeric, 1)              as p10_cycle_s,
    round(by_intersection.p90_cycle_s::numeric, 1)              as p90_cycle_s,
    round(by_intersection.median_through_green_s::numeric, 1)   as median_through_green_s,
    round(by_intersection.median_left_green_s::numeric, 1)      as median_left_green_s
from by_intersection
inner join sessions using (session_no)
left join {{ ref('dim_intersection') }} as intersections
    on intersections.map_key = 'realmap_fix'
    and intersections.itst_id = by_intersection.itst_id
