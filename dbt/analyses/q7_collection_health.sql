-- 질문 7. 수집은 제대로 되고 있는가? (운영 점검)
--
-- 기록 구간마다 호출 수 · 간격 · 같은 메시지를 다시 받은 비율 · 지연 · 남은 시간을 모르는 관측의 비율을 본다.
-- 수집기가 받은 구간(origin = collector)은 계획한 호출 수 대비 몇 %를 받았는지도 나온다.

with sessions as (

    select * from {{ ref('dim_signal_session') }}

),

observations as (

    select
        fetches.session_no,
        count(*)                                                    as n_observations,
        round(100.0 * avg(obs.is_remaining_unknown::integer), 1)    as unknown_remaining_pct
    from {{ ref('fct_signal_state_obs') }} as obs
    inner join {{ ref('fct_signal_fetch') }} as fetches using (fetch_id)
    group by fetches.session_no

),

intervals as (

    select
        session_no,
        count(*) filter (where is_complete)                         as n_complete_intervals,
        round(100.0 * avg((start_source = 'announced')::integer) filter (where start_source is not null), 1) as announced_start_pct,
        max(start_window_s)                                         as widest_window_s
    from {{ ref('fct_signal_interval') }}
    group by session_no

)

select
    to_char(sessions.started_at at time zone 'Asia/Seoul', 'MM-DD HH24:MI') as "기록 시작",
    sessions.origin                                                         as "출처",
    sessions.n_fetches                                                      as "호출",
    sessions.fetches_vs_plan_pct                                            as "계획 대비(%)",
    sessions.avg_gap_s                                                      as "평균 간격(초)",
    sessions.max_gap_s                                                      as "최대 간격(초)",
    sessions.repeat_pct                                                     as "다시 받은 메시지(%)",
    sessions.n_incomplete_fetches                                           as "교차로가 빠진 호출",
    sessions.avg_delay_s                                                    as "평균 지연(초)",
    sessions.max_delay_s                                                    as "최대 지연(초)",
    observations.unknown_remaining_pct                                      as "남은 시간 모름(%)",
    intervals.n_complete_intervals                                          as "온전한 구간",
    intervals.announced_start_pct                                           as "남은 시간으로 추정(%)",
    intervals.widest_window_s                                               as "가장 넓은 창(초)"
from sessions
left join observations using (session_no)
left join intervals using (session_no)
order by sessions.started_at
