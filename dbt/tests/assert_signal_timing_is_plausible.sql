-- 물리적으로 그럴듯한 범위를 벗어난 값이 생기면 알린다(막지는 않는다).
--   황색 15초 초과: 상태가 바뀐 것을 놓쳤을 가능성
--   주기 30초 미만 · 400초 초과: 녹색 하나를 통째로 놓쳤거나 점멸 운영
-- 새로 수집한 날에 이 검사가 경고를 내면 그날의 수집 간격과 지연을 먼저 본다.

{{ config(severity='warn') }}

select
    'yellow'                    as check_name,
    signal_interval_id,
    duration_s                  as value_s
from {{ ref('fct_signal_interval') }}
where is_complete
  and signal_state = 'yellow'
  and duration_s > 15

union all

select
    'cycle'                     as check_name,
    signal_interval_id,
    cycle_s                     as value_s
from {{ ref('fct_signal_cycle') }}
where cycle_s < 30
   or cycle_s > 400
