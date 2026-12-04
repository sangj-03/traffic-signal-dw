-- 사실 표: 실행 1회 × 차량 1대의 대기시간(초).
-- vehicle_no는 원본 배열 안의 순번이다(차량 식별자가 아니다).
-- 평균 대기시간은 맵에 들어온 차량만 센다. 못 들어온 차량은 fct_eval_run.vehicles_not_inserted에 있다.

{{ config(indexes=[{'columns': ['eval_run_id']}]) }}

select
    waits.eval_run_id,
    vehicle.ordinality::integer as vehicle_no,
    vehicle.waiting_s
from {{ ref('stg_team_eval__vehicle_waits') }} as waits
cross join lateral unnest(waits.waits) with ordinality as vehicle (waiting_s, ordinality)
