-- 사실 표: 차량 동작(직진·좌회전)의 녹색 한 번.
-- 주기 = 이번 녹색 시작 − 같은 동작의 직전 녹색 시작.

with greens as (

    select *
    from {{ ref('fct_signal_interval') }}
    where signal_state = 'green'
      and movement_code in ('St', 'Lt')
      and start_at is not null

)

select
    signal_interval_id,
    session_no,
    itst_id,
    direction_code,
    movement_code,
    start_at                                                        as green_start_at,
    extract(hour from start_at at time zone 'Asia/Seoul')::integer  as green_start_hour,
    duration_s                                                      as green_s,
    round(extract(epoch from start_at - lag(start_at) over (
        partition by session_no, itst_id, direction_code, movement_code
        order by start_at
    ))::numeric, 1)                                                 as cycle_s
from greens
