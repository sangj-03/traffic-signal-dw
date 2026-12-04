-- 강남 맵 신호의 (진입로, 동작) 1개와 실시간 신호 API 칸의 짝.
-- 맵의 진입로 각도와 API 방향 접두어를 1:1로 맞춘 결과다.

with source as (

    select payload
    from {{ source('raw', 'gangnam_tl_links') }}

)

select
    payload ->> 'tl_id'                                         as tl_id,
    (payload ->> 'itstId')::integer                             as itst_id,
    payload ->> 'itstNm'                                        as itst_name,
    (payload ->> 'match_dist_m')::numeric                       as match_dist_m,
    payload ->> 'from_edge'                                     as from_edge,
    (payload ->> 'approach_from_deg')::numeric                  as approach_from_deg,
    payload ->> 'api_dir'                                       as direction_code,
    payload ->> 'api_dir_ko'                                    as direction_label,
    (payload ->> 'angle_diff_deg')::numeric                     as angle_diff_deg,
    payload ->> 'movement'                                      as movement_label,
    case payload ->> 'movement'
        when '직진' then 'St'
        when '좌회전' then 'Lt'
    end                                                         as movement_code,
    string_to_array(payload ->> 'linkIndex', ' ')::integer[]    as link_indexes,
    string_to_array(payload ->> 'from_lanes', ' ')::integer[]   as from_lanes,
    payload ->> 'api_status_field'                              as api_status_field,
    payload ->> 'api_remain_field'                              as api_remain_field,
    (payload ->> 'api_field_seen') = 'Y'                        as is_seen_in_api
from source
