-- 물리적으로 그럴듯한 범위를 벗어난 값이 생기면 알린다(막지는 않는다).
--   황색 15초 초과: 상태가 바뀐 것을 놓쳤을 가능성
--   주기 30초 미만 · 400초 초과: 녹색 하나를 통째로 놓쳤거나 점멸 운영
-- 새로 수집한 날에 이 검사가 경고를 내면 그날의 수집 간격과 지연을 먼저 본다.
-- 원인을 확인하고 기록한 구간(seeds/acknowledged_issues.csv의 signal_timing)은 뺀다. 그 구간에 걸친 값만 빠지고,
-- 같은 교차로라도 다른 시각에 생긴 것은 그대로 알린다.

{{ config(severity='warn') }}

with acknowledged as (

    select
        itst_id,
        starts_at,
        ends_at
    from {{ ref('acknowledged_issues') }}
    where check_name = 'signal_timing'

),

flagged as (

    select
        'yellow' as check_name,
        signal_interval_id,
        itst_id,
        start_at as span_from,
        end_at as span_to,
        duration_s as value_s
    from {{ ref('fct_signal_interval') }}
    where
        is_complete
        and signal_state = 'yellow'
        and duration_s > 15

    union all

    select
        'cycle' as check_name,
        signal_interval_id,
        itst_id,
        green_start_at - make_interval(secs => cycle_s::double precision) as span_from,
        green_start_at as span_to,
        cycle_s as value_s
    from {{ ref('fct_signal_cycle') }}
    where
        cycle_s < 30
        or cycle_s > 400

)

select
    flagged.check_name,
    flagged.signal_interval_id,
    flagged.itst_id,
    flagged.value_s
from flagged
where not exists (
    select 1
    from acknowledged
    where
        acknowledged.itst_id = flagged.itst_id
        and flagged.span_from < acknowledged.ends_at
        and flagged.span_to > acknowledged.starts_at
)
