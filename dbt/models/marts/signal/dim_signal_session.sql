-- 차원 표: 기록 구간(session) 1개 = 끊기지 않고 이어진 수집 한 번.
-- 수집이 제대로 됐는지 보는 값(호출 수 · 간격 · 지연 · 빠진 교차로)을 함께 둔다.
-- session_no는 전체 호출을 시간순으로 세어 붙인 번호다. 이 표와 구간 · 주기 표는 매번 전체를 다시 만들므로 서로 맞는다.

with fetches as (

    select * from {{ ref('fct_signal_fetch') }}

),

files as (

    select file_id, rel_path
    from {{ source('ops', 'load_file') }}

),

sessions as (

    select
        session_no,
        min(fetched_at)                                                 as started_at,
        max(fetched_at)                                                 as ended_at,
        min(file_id)                                                    as first_file_id,
        count(distinct file_id)                                         as n_files,
        count(*)                                                        as n_fetches,
        round(avg(gap_s), 2)                                            as avg_gap_s,
        max(gap_s)                                                      as max_gap_s,
        sum(n_messages)                                                 as n_messages,
        sum(n_new_messages)                                             as n_new_messages,
        count(*) filter (where n_messages <> {{ var('signal_intersections') }}) as n_incomplete_fetches,
        round(sum(avg_delay_s * n_messages) / nullif(sum(n_messages), 0), 2) as avg_delay_s,
        max(max_delay_s)                                                as max_delay_s
    from fetches
    group by session_no

)

select
    sessions.session_no,
    sessions.started_at,
    sessions.ended_at,
    (sessions.started_at at time zone 'Asia/Seoul')::date               as session_date,
    extract(hour from sessions.started_at at time zone 'Asia/Seoul')::integer as start_hour,
    round(extract(epoch from sessions.ended_at - sessions.started_at)::numeric / 60.0, 1) as session_minutes,
    -- 수집기가 정해진 시각에 받은 것(collector)인지, 그전에 손으로 남긴 기록(recording)인지
    case when files.rel_path like 'lake/%' then 'collector' else 'recording' end as origin,
    sessions.n_files,
    sessions.n_fetches,
    case
        when files.rel_path like 'lake/%'
            then round(100.0 * sessions.n_fetches / {{ var('planned_fetches_per_window') }}, 1)
    end                                                                 as fetches_vs_plan_pct,
    sessions.avg_gap_s,
    sessions.max_gap_s,
    sessions.n_messages,
    sessions.n_new_messages,
    round(100.0 * (sessions.n_messages - sessions.n_new_messages) / nullif(sessions.n_messages, 0), 1) as repeat_pct,
    sessions.n_incomplete_fetches,
    sessions.avg_delay_s,
    sessions.max_delay_s
from sessions
left join files on files.file_id = sessions.first_file_id
