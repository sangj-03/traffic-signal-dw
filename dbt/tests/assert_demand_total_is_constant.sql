-- 같은 교통량 세트를 쓴 실행은 전체 차량 수(들어온 차량 + 못 들어온 차량)가 같아야 한다.
-- 다르면 서로 다른 교통량이 한 세트로 묶였다는 뜻이고, 짝 비교가 성립하지 않는다.

select
    demand_set_id,
    count(distinct demand_vehicles)     as n_distinct_totals,
    min(demand_vehicles)                as min_total,
    max(demand_vehicles)                as max_total
from {{ ref('fct_eval_run') }}
group by demand_set_id
having count(distinct demand_vehicles) > 1
