-- 구간으로 묶는 동안 차량이 빠지거나 두 번 세어지지 않았는가.
-- 분포 표의 차량 수 합이, 비교에 넣는 실행들의 차량 수 합과 같아야 한다.

with histogram as (

    select sum(n_vehicles) as n_vehicles
    from {{ ref('mart_wait_histogram') }}

),

source as (

    select count(*) as n_vehicles
    from {{ ref('fct_vehicle_wait') }}
    inner join {{ ref('fct_eval_run') }} as runs using (eval_run_id)
    where
        runs.run_purpose in ('evaluation', 'diagnostic')
        and runs.is_unmodified

)

select
    histogram.n_vehicles as in_histogram,
    source.n_vehicles as in_source
from histogram
cross join source
where histogram.n_vehicles is distinct from source.n_vehicles
