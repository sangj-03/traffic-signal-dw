-- 분석 표: 요일 종류(평일 · 주말) × 시(0~23)마다 실시간 신호를 며칠 · 몇 분 받았나, 그리고 그 시간대의 계획표가 있나.
-- 수집 시각이 12일 주기로 돌므로(airflow/dags/collect_times.py) 날이 갈수록 빈칸이 채워진다.
-- 한 시간 안에서 1분(호출 20번) 넘게 받은 날만 센다.

with hours as (

    select generate_series(0, 23) as hour

),

day_types as (

    select unnest(array['weekday', 'weekend']) as day_type

),

fetches as (

    select
        fetched_date,
        fetched_hour,
        {{ forecast_day_type('fetched_date') }}                     as day_type,
        count(*)                                                    as n_fetches,
        extract(epoch from max(fetched_at) - min(fetched_at)) / 60.0 as minutes
    from {{ ref('fct_signal_fetch') }}
    group by fetched_date, fetched_hour
    having count(*) >= 20

),

observed as (

    select
        day_type,
        fetched_hour                                                as hour,
        count(*)                                                    as n_days,
        round(sum(minutes)::numeric, 1)                             as observed_minutes,
        min(fetched_date)                                           as first_date,
        max(fetched_date)                                           as last_date
    from fetches
    group by day_type, fetched_hour

),

plans as (

    select
        day_type,
        hour,
        count(*)                                                    as n_plan_movements,
        count(distinct itst_id)                                     as n_plan_intersections
    from {{ source('ml', 'signal_plan') }}
    where model_version = '{{ var("forecast_model_version") }}'
    group by day_type, hour

)

select
    day_types.day_type,
    hours.hour,
    coalesce(observed.n_days, 0)                                    as n_days,
    coalesce(observed.observed_minutes, 0)                          as observed_minutes,
    observed.first_date,
    observed.last_date,
    coalesce(plans.n_plan_movements, 0)                             as n_plan_movements,
    coalesce(plans.n_plan_intersections, 0)                         as n_plan_intersections
from day_types
cross join hours
left join observed using (day_type, hour)
left join plans using (day_type, hour)
