-- 사실 표: 실시간 신호 API 호출 1회. 수집이 끊긴 자리와 지연을 보는 운영용 표다.
-- 앞 호출과 30초 넘게 벌어지면 새 기록 구간(session)으로 본다.

with messages as (

    select * from {{ ref('stg_tdata__signal_messages') }}

),

fetches as (

    select
        fetch_id,
        min(file_id)                                as file_id,
        min(fetched_at)                             as fetched_at,
        count(*)                                    as n_messages,
        count(*) filter (where not is_repeat)       as n_new_messages,
        round(avg(delay_s), 3)                      as avg_delay_s,
        max(delay_s)                                as max_delay_s
    from messages
    group by fetch_id

),

with_previous as (

    select
        *,
        lag(fetched_at) over (order by fetched_at) as previous_fetched_at
    from fetches

),

marked as (

    select
        *,
        (previous_fetched_at is null
            or fetched_at - previous_fetched_at > interval '30 seconds') as is_session_start
    from with_previous

)

select
    fetch_id,
    file_id,
    fetched_at,
    (fetched_at at time zone 'Asia/Seoul')::date                    as fetched_date,
    extract(hour from fetched_at at time zone 'Asia/Seoul')::integer as fetched_hour,
    sum(is_session_start::integer) over (order by fetched_at)       as session_no,
    is_session_start,
    -- 같은 기록 구간 안에서 앞 호출과의 간격. 구간의 첫 호출은 빈 값이다.
    case
        when not is_session_start
            then round(extract(epoch from fetched_at - previous_fetched_at)::numeric, 3)
    end                                                             as gap_s,
    n_messages,
    n_new_messages,
    avg_delay_s,
    max_delay_s
from marked
