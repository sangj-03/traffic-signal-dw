-- 사실 표: 한 동작의 신호가 같은 상태로 이어진 구간 1개(예: 동쪽 진입 직진의 녹색 한 번).
--
-- 관측은 몇 초 간격의 점이라 상태가 바뀐 정확한 시각은 모른다. 두 가지로 추정한다.
--   announced  앞 구간의 마지막 관측이 알려 준 "남은 시간"으로 계산한 시각.
--              그 값이 (앞 구간 마지막 관측, 이 구간 첫 관측) 사이에 들어올 때만 쓴다.
--   midpoint   그렇지 않으면 두 관측의 가운데. 오차는 최대 start_window_s의 절반이다.
-- 기록 구간의 처음과 끝에 걸친 구간은 시작이나 끝을 모르므로 is_complete = false다.

{{ config(indexes=[{'columns': ['itst_id', 'direction_code', 'movement_code', 'start_at']}]) }}

with observations as (

    -- 기록 구간 번호는 호출 표에서 가져온다. 관측 표는 증분이라 번호를 저장하지 않는다
    -- (번호는 전체 호출을 시간순으로 세어 붙이는 값이라, 다시 셀 때마다 맞춰져야 한다).
    select
        obs.*,
        fetches.session_no
    from {{ ref('fct_signal_state_obs') }} as obs
    inner join {{ ref('fct_signal_fetch') }} as fetches using (fetch_id)

),

marked as (

    select
        *,
        case
            when signal_state is distinct from lag(signal_state) over (
                partition by session_no, itst_id, direction_code, movement_code
                order by transmitted_at
            ) then 1
            else 0
        end as is_change
    from observations

),

numbered as (

    select
        *,
        sum(is_change) over (
            partition by session_no, itst_id, direction_code, movement_code
            order by transmitted_at
        ) as interval_no
    from marked

),

intervals as (

    select
        session_no,
        itst_id,
        direction_code,
        movement_code,
        interval_no,
        signal_state,
        min(transmitted_at)     as first_seen_at,
        max(transmitted_at)     as last_seen_at,
        count(*)                as n_observations,
        -- 이 구간의 마지막 관측이 알려 준 끝 시각. 남은 시간을 모르거나 0이면 빈 값으로 둔다
        -- (황색 동안 0만 보내는 제어기가 있어서, 0은 "곧 끝난다"는 뜻으로만 읽힌다).
        (array_agg(
            case when remaining_s > 0 then transmitted_at + remaining_s * interval '1 second' end
            order by transmitted_at desc
        ))[1]                   as announced_end_at
    from numbered
    group by session_no, itst_id, direction_code, movement_code, interval_no, signal_state

),

with_previous as (

    select
        *,
        lag(last_seen_at) over movement         as previous_last_seen_at,
        lag(announced_end_at) over movement     as previous_announced_end_at
    from intervals
    window movement as (
        partition by session_no, itst_id, direction_code, movement_code
        order by interval_no
    )

),

with_start as (

    select
        *,
        case
            when previous_last_seen_at is null then null
            when previous_announced_end_at between previous_last_seen_at and first_seen_at then previous_announced_end_at
            else previous_last_seen_at + (first_seen_at - previous_last_seen_at) / 2
        end as start_at,
        case
            when previous_last_seen_at is null then null
            when previous_announced_end_at between previous_last_seen_at and first_seen_at then 'announced'
            else 'midpoint'
        end as start_source,
        round(extract(epoch from first_seen_at - previous_last_seen_at)::numeric, 3) as start_window_s
    from with_previous

),

with_end as (

    select
        *,
        lead(start_at) over (
            partition by session_no, itst_id, direction_code, movement_code
            order by interval_no
        ) as end_at
    from with_start

)

select
    {{ surrogate_key(['session_no', 'itst_id', 'direction_code', 'movement_code', 'interval_no']) }} as signal_interval_id,
    session_no,
    itst_id,
    direction_code,
    movement_code,
    interval_no,
    signal_state,
    start_at,
    end_at,
    round(extract(epoch from end_at - start_at)::numeric, 1)    as duration_s,
    start_at is not null and end_at is not null                 as is_complete,
    start_source,
    start_window_s,
    -- 끝 시각(= 다음 구간의 시작)을 추정한 방법과 그 창
    lead(start_source) over (
        partition by session_no, itst_id, direction_code, movement_code
        order by interval_no
    )                                                           as end_source,
    lead(start_window_s) over (
        partition by session_no, itst_id, direction_code, movement_code
        order by interval_no
    )                                                           as end_window_s,
    first_seen_at,
    last_seen_at,
    n_observations
from with_end
