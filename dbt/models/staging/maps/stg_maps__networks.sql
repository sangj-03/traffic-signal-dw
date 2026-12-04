-- 도로망 파일 1개에서 센 값.

with source as (

    select
        stats.payload,
        (regexp_match(files.rel_path, 'scenario/([^/]+)/net\.net\.xml$'))[1] as map_key
    from {{ source('raw', 'map_stats') }} as stats
    inner join {{ source('ops', 'load_file') }} as files using (file_id)

)

select
    map_key,
    (payload ->> 'n_signals')::integer                              as n_signals,
    (payload ->> 'n_edges')::integer                                as n_edges,
    (payload ->> 'n_lanes')::integer                                as n_lanes,
    round((payload ->> 'lane_length_m')::numeric / 1000.0, 2)       as lane_length_km,
    payload -> 'lane_speeds_mps'                                    as lane_speeds_mps,
    payload -> 'signals'                                            as signals
from source
