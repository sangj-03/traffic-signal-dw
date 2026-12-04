-- 교차로 위치 API의 교차로 1곳(서울 전체). 단위는 표준 규약 값이라 사람이 읽는 단위로 바꾼다.
--   laneWidth  cm
--   limitSped  0.02 m/s 단위(833 = 16.66 m/s = 60 km/h). 쉼표로 여러 값이 올 수 있다.
--
-- 좌표: 일부 교차로는 자릿수가 틀린 값으로 온다(위도 0.3757, 경도 12.70 등).
-- 고쳐 쓰지 않고 빈 값으로 두며 has_valid_coordinates에 표시한다. 받은 값은 raw에 그대로 있다.
-- 몇 곳인지는 tests/assert_crossroad_coordinates_are_in_seoul.sql이 알린다.

with source as (

    select payload
    from {{ source('raw', 'tdata_crossroads') }}

),

typed as (

    select
        (payload ->> 'itstId')::integer                                 as itst_id,
        payload ->> 'itstNm'                                            as itst_name,
        (payload ->> 'mapCtptIntLat')::double precision                 as reported_latitude,
        (payload ->> 'mapCtptIntLot')::double precision                 as reported_longitude,
        round((payload ->> 'laneWidth')::numeric / 100.0, 2)            as lane_width_m,
        -- 진입로마다 제한속도가 다른 교차로는 "555, 833"처럼 값이 여러 개다. 가장 높은 값과 낮은 값을 따로 둔다.
        (
            select max(round(trim(speed)::numeric * 0.02 * 3.6)::integer)
            from unnest(string_to_array(payload ->> 'limitSped', ',')) as speed
            where trim(speed) <> ''
        )                                                               as speed_limit_max_kmh,
        (
            select min(round(trim(speed)::numeric * 0.02 * 3.6)::integer)
            from unnest(string_to_array(payload ->> 'limitSped', ',')) as speed
            where trim(speed) <> ''
        )                                                               as speed_limit_min_kmh,
        (payload ->> 'regDt')::timestamptz                              as registered_at
    from source

),

checked as (

    select
        *,
        -- 서울을 넉넉히 감싸는 범위
        coalesce(
            reported_latitude between 37.3 and 37.8
            and reported_longitude between 126.7 and 127.3,
            false
        ) as has_valid_coordinates
    from typed

)

select
    itst_id,
    itst_name,
    case when has_valid_coordinates then reported_latitude end      as latitude,
    case when has_valid_coordinates then reported_longitude end     as longitude,
    has_valid_coordinates,
    lane_width_m,
    speed_limit_max_kmh,
    speed_limit_min_kmh,
    registered_at
from checked
