-- 신호 교차로 1곳(맵별). 시뮬레이션의 신호 이름(tl_id)과 실제 교차로 번호(itst_id)를 잇는 표다.
-- 실제 교차로 정보는 강남 맵에만 있다.

with networks as (

    select
        map_key,
        signals
    from {{ ref('stg_maps__networks') }}

),

signals as (

    select
        networks.map_key,
        signal.value ->> 'tl_id' as tl_id,
        (signal.value ->> 'n_in_edges')::integer as n_approaches,
        (signal.value ->> 'n_in_lanes')::integer as n_incoming_lanes,
        (signal.value ->> 'n_links')::integer as n_controlled_links
    from networks
    cross join lateral jsonb_array_elements(networks.signals) as signal (value)

),

matched as (

    select distinct
        tl_id,
        itst_id,
        itst_name,
        match_dist_m
    from {{ ref('stg_gangnam__tl_links') }}

),

crossroads as (

    select * from {{ ref('stg_tdata__crossroads') }}

)

select
    {{ surrogate_key(['signals.map_key', 'signals.tl_id']) }} as intersection_id,
    signals.map_key,
    signals.tl_id,
    signals.n_approaches,
    signals.n_incoming_lanes,
    signals.n_controlled_links,
    matched.itst_id,
    matched.itst_name,
    matched.match_dist_m,
    crossroads.latitude,
    crossroads.longitude,
    crossroads.speed_limit_max_kmh,
    crossroads.speed_limit_min_kmh,
    crossroads.lane_width_m
from signals
left join matched
    on
        signals.map_key = 'realmap_fix'
        and signals.tl_id = matched.tl_id
left join crossroads using (itst_id)
