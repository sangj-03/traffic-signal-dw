-- 교통량 세트 1개 = (맵, 종류, 이름). 같은 세트를 쓴 실행끼리 짝지어 비교하는 기준이다.
-- 전체 차량 수는 실행 결과의 (들어온 차량 + 못 들어온 차량)에서 구한다.
-- 한 세트 안에서 이 합이 실행마다 같은지는 tests/assert_demand_total_is_constant.sql이 확인한다.

with runs as (

    select
        map_key,
        demand_kind,
        demand_name,
        vehicles_inserted + vehicles_not_inserted as demand_vehicles
    from {{ ref('int_eval_runs_unioned') }}

)

select
    {{ surrogate_key(['map_key', 'demand_kind', 'demand_name']) }} as demand_set_id,
    map_key,
    demand_kind,
    case demand_kind
        when 'random' then '무작위 생성'
        when 'real' then '공개 데이터셋'
        when 'team' then '팀 작성'
    end                                                     as demand_kind_label,
    demand_name,
    max(demand_vehicles)                                    as demand_vehicles
from runs
group by map_key, demand_kind, demand_name
