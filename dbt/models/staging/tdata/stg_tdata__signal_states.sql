-- 신호 메시지 1개 × 방향 × 동작 = 신호 상태 관측 1건.
-- 원본은 "etStsgStatNm", "etStsgRmdrCs"처럼 방향(et)·동작(St)·항목이 열 이름에 붙은 넓은 꼴이고,
-- 교차로마다 있는 열이 다르다. 열 이름을 쪼개 긴 꼴로 바꾼다.
--   방향  nt/et/st/wt/ne/se/sw/nw = 차가 들어오는 쪽(진입로)
--   동작  St 직진, Lt 좌회전, Pd 보행, Bc 자전거 등
--   항목  StatNm 상태, RmdrCs 남은 시간(0.1초 단위, 36001 = 모름)

with messages as (

    select message_id, fetch_id, file_id, itst_id, fetched_at, transmitted_at, is_repeat, message
    from {{ ref('stg_tdata__signal_messages') }}

),

fields as (

    select
        messages.message_id,
        messages.fetch_id,
        messages.file_id,
        messages.itst_id,
        messages.fetched_at,
        messages.transmitted_at,
        messages.is_repeat,
        field.value,
        regexp_match(field.key, '^([a-z]{2})([A-Z][a-z])sg(StatNm|RmdrCs)$') as name_parts
    from messages
    cross join lateral jsonb_each(messages.message) as field (key, value)

),

pivoted as (

    select
        message_id,
        fetch_id,
        file_id,
        itst_id,
        fetched_at,
        transmitted_at,
        is_repeat,
        name_parts[1]                                                           as direction_code,
        name_parts[2]                                                           as movement_code,
        max(value #>> '{}') filter (where name_parts[3] = 'StatNm')             as status_name,
        max((value #>> '{}')::numeric) filter (where name_parts[3] = 'RmdrCs')  as remaining_ds
    from fields
    where name_parts is not null
    group by 1, 2, 3, 4, 5, 6, 7, 8, 9

)

select
    {{ surrogate_key(['message_id', 'direction_code', 'movement_code']) }}      as state_obs_id,
    message_id,
    fetch_id,
    file_id,
    itst_id,
    direction_code,
    movement_code,
    fetched_at,
    transmitted_at,
    is_repeat,
    status_name,
    case status_name
        when 'protected-Movement-Allowed' then 'green'
        when 'permissive-Movement-Allowed' then 'permissive'
        when 'protected-clearance' then 'yellow'
        when 'permissive-clearance' then 'yellow'
        when 'stop-And-Remain' then 'red'
        when 'stop-Then-Proceed' then 'flashing_red'
        when 'caution-Conflicting-Traffic' then 'flashing_yellow'
    end                                                                         as signal_state,
    remaining_ds >= 36001                                                       as is_remaining_unknown,
    case when remaining_ds < 36001 then remaining_ds / 10.0 end                 as remaining_s
from pivoted
