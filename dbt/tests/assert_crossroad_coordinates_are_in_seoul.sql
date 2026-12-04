-- 교차로 위치 API에는 좌표 자릿수가 틀린 교차로가 있다(처음 적재 때 2,779곳 중 20곳, 강남 16곳은 해당 없음).
-- 정제 층은 그 좌표를 빈 값으로 둔다. 이미 확인한 20곳은 seeds/acknowledged_issues.csv(crossroad_coordinates)에 적어 두고 뺀다.
--   새로 틀린 교차로가 1곳 이상이면 경고, 50곳을 넘으면 실패(원본이 크게 바뀐 것).

{{ config(severity='error', warn_if='>0', error_if='>50') }}

select
    crossroads.itst_id,
    crossroads.itst_name
from {{ ref('stg_tdata__crossroads') }} as crossroads
where
    not crossroads.has_valid_coordinates
    and crossroads.itst_id not in (
        select acknowledged.itst_id
        from {{ ref('acknowledged_issues') }} as acknowledged
        where acknowledged.check_name = 'crossroad_coordinates'
    )
