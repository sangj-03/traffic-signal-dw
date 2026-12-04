-- 실행 1회의 대기시간 분포. 평균만으로는 안 보이는 꼬리(오래 기다린 차량)를 본다.

{{ config(indexes=[{'columns': ['eval_run_id'], 'unique': true}]) }}

select
    eval_run_id,
    count(*)::integer                                               as n_vehicles,
    round(avg(waiting_s)::numeric, 3)                               as mean_waiting_s,
    round(percentile_cont(0.50) within group (order by waiting_s)::numeric, 1) as p50_waiting_s,
    round(percentile_cont(0.90) within group (order by waiting_s)::numeric, 1) as p90_waiting_s,
    round(percentile_cont(0.95) within group (order by waiting_s)::numeric, 1) as p95_waiting_s,
    round(percentile_cont(0.99) within group (order by waiting_s)::numeric, 1) as p99_waiting_s,
    round(max(waiting_s)::numeric, 1)                               as max_waiting_s,
    round(avg((waiting_s = 0)::integer)::numeric, 4)                as share_no_wait,
    round(avg((waiting_s > 120)::integer)::numeric, 4)              as share_over_120s,
    round(avg((waiting_s > 600)::integer)::numeric, 4)              as share_over_600s
from {{ ref('fct_vehicle_wait') }}
group by eval_run_id
