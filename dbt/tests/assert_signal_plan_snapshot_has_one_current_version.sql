-- 스냅숏에서 칸마다 지금 쓰는 판(dbt_valid_to가 빈 것)은 많아야 하나다. 둘 이상이면 고유 키 설정이 원본과 어긋난 것이다.
{{ config(tags=['forecast']) }}

select
    model_version,
    day_type,
    hour,
    itst_id,
    direction_code,
    movement_code,
    count(*) as n_current
from {{ ref('snap_signal_plan') }}
where dbt_valid_to is null
group by model_version, day_type, hour, itst_id, direction_code, movement_code
having count(*) > 1
