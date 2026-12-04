-- 신호 동작 1개 = (교차로, 방향, 동작). 실측 신호에 나온 동작 전부와, 그중 강남 맵에 짝이 있는지를 담는다.

with observed as (

    select distinct itst_id, direction_code, movement_code
    from {{ ref('fct_signal_state_obs') }}

),

links as (

    select * from {{ ref('stg_gangnam__tl_links') }}

)

select
    {{ surrogate_key(['observed.itst_id', 'observed.direction_code', 'observed.movement_code']) }} as signal_movement_id,
    observed.itst_id,
    observed.direction_code,
    case observed.direction_code
        when 'nt' then '북'
        when 'et' then '동'
        when 'st' then '남'
        when 'wt' then '서'
        when 'ne' then '북동'
        when 'se' then '남동'
        when 'sw' then '남서'
        when 'nw' then '북서'
    end                                                     as direction_label,
    observed.movement_code,
    case observed.movement_code
        when 'St' then '직진'
        when 'Lt' then '좌회전'
        when 'Pd' then '보행'
        when 'Bc' then '자전거'
        when 'Bs' then '버스'
        when 'Ut' then '유턴'
    end                                                     as movement_label,
    observed.movement_code in ('St', 'Lt', 'Ut')            as is_vehicle_movement,
    links.tl_id is not null                                 as is_in_map,
    links.tl_id,
    links.from_edge,
    links.approach_from_deg,
    links.link_indexes
from observed
left join links
    on links.itst_id = observed.itst_id
    and links.direction_code = observed.direction_code
    and links.movement_code = observed.movement_code
