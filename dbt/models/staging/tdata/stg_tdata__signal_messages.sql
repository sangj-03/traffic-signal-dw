-- API 호출 1회 × 교차로 1곳 = 신호 메시지 1개.
-- 받은 시각(fetched_at)과 제어기가 보낸 시각(transmitted_at)을 둘 다 남긴다. 그 차이가 지연이다.
-- 신호는 약 2초마다 바뀌는데 호출 간격이 그보다 짧으면 같은 메시지를 또 받는다(is_repeat).
--
-- is_repeat은 같은 파일(= 수집 한 번) 안에서만 판정한다. 그래야 "이 파일만"이라는 조건이
-- 아래 창 함수를 지나 원본 표의 색인까지 내려가서, 증분 모델이 새 파일만 읽는다.
-- 서로 다른 파일에 같은 메시지가 걸친 드문 경우는 fct_signal_state_obs가 거른다.

with fetches as (

    select file_id, line_no, fetch_ms, payload
    from {{ source('raw', 'tdata_signal_fetches') }}

),

messages as (

    select
        fetches.file_id,
        fetches.line_no,
        fetches.fetch_ms,
        message.ordinality::integer as message_no,
        message.value               as message
    from fetches
    cross join lateral jsonb_array_elements(fetches.payload) with ordinality as message (value, ordinality)

),

renamed as (

    select
        {{ surrogate_key(['file_id', 'line_no']) }}                         as fetch_id,
        {{ surrogate_key(['file_id', 'line_no', 'message_no']) }}           as message_id,
        file_id,
        line_no,
        to_timestamp(fetch_ms / 1000.0)                                     as fetched_at,
        (message ->> 'itstId')::integer                                     as itst_id,
        message ->> 'dataId'                                                as data_id,
        message ->> 'eqmnId'                                                as equipment_id,
        to_timestamp((message ->> 'trsmUtcTime')::numeric / 1000.0)         as transmitted_at,
        round((fetch_ms - (message ->> 'trsmUtcTime')::numeric) / 1000.0, 3) as delay_s,
        message
    from messages

)

select
    *,
    row_number() over (
        partition by file_id, itst_id, transmitted_at
        order by fetched_at, line_no
    ) > 1 as is_repeat
from renamed
