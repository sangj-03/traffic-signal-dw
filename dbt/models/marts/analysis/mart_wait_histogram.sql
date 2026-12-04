-- 맵 × 교통량 종류 × 유턴 규칙 × 제어 방식의 차량 대기시간 분포: 20초 구간별 차량 수.
--
-- 차량 266만 대의 값을 구간으로 묶어 둔 표다. 대시보드와 내보내기는 이 표만 읽으므로
-- 차량 한 대 한 대의 값은 창고 밖으로 나가지 않는다.
-- 비교에 넣는 실행의 기준은 mart_controller_by_demand와 같다(입력이나 신호 구성을 바꾼 진단 실행 제외).
-- 같은 방식을 여러 번 돌린 실행의 차량은 한데 모은다. 600초 이상은 마지막 구간 하나로 묶는다.
-- 차량이 한 대도 없는 구간도 0으로 둔다. 줄이 없는 것과 "그만큼 기다린 차량이 없다"를 구분하기 위해서다.

{% set bucket_s = 20 %}
{% set last_bucket_s = 600 %}

with runs as (

    select
        runs.eval_run_id,
        runs.map_key,
        demand_sets.demand_kind,
        coalesce(runs.uturn_rule, 'none') as uturn_rule,
        runs.controller_id
    from {{ ref('fct_eval_run') }} as runs
    inner join {{ ref('dim_demand_set') }} as demand_sets using (demand_set_id)
    where runs.run_purpose in ('evaluation', 'diagnostic')
      and runs.is_unmodified

),

bucketed as (

    select
        runs.map_key,
        runs.demand_kind,
        runs.uturn_rule,
        runs.controller_id,
        least(floor(waits.waiting_s / {{ bucket_s }})::integer * {{ bucket_s }}, {{ last_bucket_s }}) as bucket_start_s,
        count(*)                            as n_vehicles,
        count(distinct runs.eval_run_id)    as n_runs_in_bucket
    from {{ ref('fct_vehicle_wait') }} as waits
    inner join runs using (eval_run_id)
    group by 1, 2, 3, 4, 5

),

run_counts as (

    select map_key, demand_kind, uturn_rule, controller_id, count(*)::integer as n_runs
    from runs
    where eval_run_id in (select eval_run_id from {{ ref('fct_eval_run_wait_dist') }})
    group by 1, 2, 3, 4

),

groups as (

    select map_key, demand_kind, uturn_rule, controller_id, sum(n_vehicles) as n_vehicles_total
    from bucketed
    group by 1, 2, 3, 4

),

buckets as (

    select generate_series(0, {{ last_bucket_s }}, {{ bucket_s }}) as bucket_start_s

),

filled as (

    select
        groups.map_key,
        groups.demand_kind,
        groups.uturn_rule,
        groups.controller_id,
        buckets.bucket_start_s,
        coalesce(bucketed.n_vehicles, 0) as n_vehicles,
        groups.n_vehicles_total
    from groups
    cross join buckets
    left join bucketed using (map_key, demand_kind, uturn_rule, controller_id, bucket_start_s)

)

select
    filled.map_key,
    filled.demand_kind,
    filled.uturn_rule,
    filled.controller_id,
    run_counts.n_runs,
    filled.bucket_start_s,
    case when filled.bucket_start_s < {{ last_bucket_s }} then filled.bucket_start_s + {{ bucket_s }} end as bucket_end_s,
    filled.n_vehicles::integer                                                  as n_vehicles,
    round(filled.n_vehicles / filled.n_vehicles_total, 6)                       as vehicle_share,
    -- 이 구간의 끝보다 오래 기다린 차량의 비율(오른쪽 꼬리)
    round(1 - sum(filled.n_vehicles) over (
        partition by filled.map_key, filled.demand_kind, filled.uturn_rule, filled.controller_id
        order by filled.bucket_start_s
    ) / filled.n_vehicles_total, 6)                                             as share_waiting_longer
from filled
inner join run_counts using (map_key, demand_kind, uturn_rule, controller_id)
