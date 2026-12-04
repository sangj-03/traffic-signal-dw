-- 교차로 위치 API에는 좌표 자릿수가 틀린 교차로가 있다(처음 적재 때 2,779곳 중 20곳, 강남 16곳은 해당 없음).
-- 정제 층은 그 좌표를 빈 값으로 둔다. 이 검사는 그런 교차로가 몇 곳인지 계속 알린다.
--   1곳 이상이면 경고(알려진 원본 결함), 50곳을 넘으면 실패(원본이 크게 바뀐 것).

{{ config(severity='error', warn_if='>0', error_if='>50') }}

select
    itst_id,
    itst_name
from {{ ref('stg_tdata__crossroads') }}
where not has_valid_coordinates
